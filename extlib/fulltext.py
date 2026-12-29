#!/usr/bin/env python3
"""extlib.fulltext — 外文文献全文获取与分段中英对照（2026-12-29 用户要求）。

为什么另起一层，而不是改 extlib.zh：
- extlib.zh 只做「摘要级中文译述」：约 300~600 字，适合快速知道这篇讲什么，
  但用户要的是能整篇读的中文全文 / 中英对照；
- arXiv 采集此前只存标题 + 摘要（不下载 PDF），全文翻译得先拿到 PDF 正文。

设计取舍（token 可控是硬约束）：
- 原文永远保留：全文原文存 ``<EXT_DIR>/fulltext/<doc_id>.json`` 的 en 段，
  译文存对应 zh 段，段落一一对齐；
- 中文全文按 ``kind='zh_full'`` 追加切片进所在库表，中文提问可以检索到；
- 跳过 References / Bibliography / Acknowledgments，图表公式占位片段只留原文；
- 每篇翻译字符上限 ``KB_FULLTEXT_MAX_CHARS``（默认 60000，可按需调）；
- 分批调用模型（每批英文约 4200 字符），每批成功就落盘，失败/中断可续译；
- 只有用户点「翻译全文」或新采集入库（后台队列，默认每次最多 10 篇）才会花
  token；存量文献不会因为升级被自动整库重译。
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import extlib.config as cfg
import rag_utils as ru
from extlib import store

MAX_CHARS = int(os.environ.get('KB_FULLTEXT_MAX_CHARS', '60000') or 60000)
BATCH_CHARS = int(os.environ.get('KB_FULLTEXT_BATCH_CHARS', '4200') or 4200)
AUTO_LIMIT = int(os.environ.get('KB_FULLTEXT_AUTO_LIMIT', '10') or 10)
AUTO_ENABLED = (os.environ.get('KB_FULLTEXT_AUTO', '1') or '1').strip().lower() not in (
    '0', 'false', 'off', 'no')
SEG_TARGET = 900
SEG_MAX = 1600
QUEUE_NAME = 'fulltext_queue.json'

_lock = threading.Lock()
_active: set[str] = set()
_worker_running = False

_ARXIV_RE = re.compile(
    r'^https?://(?:www\.|export\.)?arxiv\.org/(?:abs|pdf)/'
    r'([A-Za-z0-9._/\-]+?)(?:\.pdf)?/?$', re.IGNORECASE)

SYSTEM_PROMPT = '''你是电力/能源与信息领域的技术翻译。下面每个英文片段以 <<<编号>>> 单独起一行，
请逐段完整翻译成简体中文，不要漏段、不要合并、不要总结。

只输出严格 JSON（不要 markdown 代码块、不要任何解释），结构如下：
{"items": [{"i": 0, "zh": "第 0 段的完整中文译文"}, {"i": 1, "zh": "第 1 段的完整中文译文"}]}

要求：
- items 必须一一对应给出的每个编号，不遗漏、不重复；
- 逐句完整翻译，保留原文的信息量，不得省略、概括或添加原文没有的内容；
- 标题也要翻译；公式、变量、数字、引用编号如 [1]、上下标和无法辨认的符号原样保留；
- 专业术语首次出现时保留英文原文并加中文，例如 energy storage（储能）；
- 若给了术语表，全文统一使用术语表里的译名；
- 图形/表格占位文字可保留原意，不需要重排。'''


def _now() -> str:
    return datetime.now().isoformat(timespec='seconds')


def _lock_path() -> str:
    return os.path.join(cfg.ext_dir(), '.fulltext.lock')


def _dir() -> str:
    d = os.path.join(cfg.ext_dir(), 'fulltext')
    os.makedirs(d, exist_ok=True)
    return d


def path(doc_id: str) -> str:
    safe = re.sub(r'[^A-Za-z0-9_.-]+', '_', str(doc_id or ''))[:80]
    return os.path.join(_dir(), safe + '.json')


def _load(doc_id: str) -> dict | None:
    try:
        with open(path(doc_id), 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _save(doc_id: str, data: dict) -> None:
    p = path(doc_id)
    tmp = f'{p}.tmp.{threading.get_ident()}.{os.getpid()}'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, p)


def _is_active(doc_id: str) -> bool:
    with _lock:
        return doc_id in _active


def _raw_state(data: dict | None) -> str:
    if not data:
        return 'none'
    return str(data.get('state') or 'none')


def status(cat: str | None, doc_id: str) -> dict:
    """给详情接口的轻量状态（不含段落正文）。"""
    data = _load(doc_id)
    raw = _raw_state(data)
    state = raw
    if raw in ('fetching', 'translating') and not _is_active(doc_id):
        state = 'interrupted'
    out = {'exists': bool(data), 'state': state, 'done': 0, 'total': 0,
           'chars': 0, 'translatable_chars': 0, 'skipped': 0,
           'error': '', 'updated_at': '', 'fetched_at': ''}
    if data:
        segs = data.get('segments') or []
        out.update({
            'done': sum(1 for s in segs if s.get('zh')),
            'total': sum(1 for s in segs if not s.get('skip')),
            'chars': int(data.get('chars') or 0),
            'translatable_chars': int(data.get('translatable_chars') or 0),
            'skipped': sum(1 for s in segs if s.get('skip')),
            'error': data.get('error') or '',
            'updated_at': data.get('updated_at') or '',
            'fetched_at': data.get('fetched_at') or '',
        })
        if state in ('interrupted', 'queued'):
            out['error'] = out['error'] or (
                '上次翻译中断，可继续' if state == 'interrupted' else '已排队，等待后台翻译')
    return out


def full(cat: str | None, doc_id: str) -> dict | None:
    """详情接口用：带段落正文，状态校正为 interrupted/queued。"""
    data = _load(doc_id)
    if not data:
        return None
    st = status(cat, doc_id)
    out = dict(data)
    out['state'] = st['state']
    if not out.get('error') and st.get('error'):
        out['error'] = st['error']
    out['done'] = st['done']
    out['total'] = st['total']
    return out


def arxiv_pdf_url(source_url: str) -> str:
    """把 arXiv abs/pdf 地址换成 PDF 直链；其它 PDF 直链原样返回。"""
    u = str(source_url or '').strip()
    if not u:
        return ''
    m = _ARXIV_RE.match(u)
    if m:
        ident = m.group(1).strip('/')
        return 'https://arxiv.org/pdf/' + ident
    low = u.lower().split('?')[0]
    if low.endswith('.pdf'):
        return u
    return ''


def _clean_block(block: str) -> str:
    b = str(block or '')
    b = re.sub(r'(?m)^#{1,6}\s*', '', b)
    b = b.replace('**', '')
    b = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', b)
    b = re.sub(r'\s+', ' ', b).strip()
    return b


def _ws_ok(b: str) -> bool:
    if not b or len(b) < 2:
        return False
    if re.fullmatch(r'[-–—_\s=.*]+', b):
        return False
    if re.fullmatch(r'\d{1,4}', b):
        return False
    return not b.startswith(('arXiv:', 'http'))


def _extract_blocks(raw_pdf: bytes) -> list[str]:
    """PDF → 段落块。优先 PyMuPDF4LLM（带标题/公式结构），失败退回 PyMuPDF。"""
    fd, tmp = tempfile.mkstemp(prefix='kbfull_', suffix='.pdf')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(raw_pdf)
        md = ''
        try:
            import pymupdf4llm
            md = pymupdf4llm.to_markdown(tmp, show_progress=False) or ''
        except Exception as e:               # noqa: BLE001
            ru.log.warning('extlib 全文 PyMuPDF4LLM 失败，退回纯文本: %s', e)
        if not md.strip():
            import fitz
            doc = fitz.open(tmp)
            try:
                md = '\n\n'.join(p.get_text('text') for p in doc)
            finally:
                doc.close()
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    blocks = []
    for raw in re.split(r'\n\s*\n', md or ''):
        b = _clean_block(raw)
        if _ws_ok(b):
            blocks.append(b)
    return blocks


_REF_RE = re.compile(
    r'^(?:(?:\d+|[IVXLC]+|[A-Z])\.?\s+)?'
    r'(references|bibliography|acknowledg(?:e)?ments?)\b', re.IGNORECASE)
_LETTER_RE = re.compile(r'[A-Za-z]')


def _block_skip_reason(text: str, used_chars: int) -> str:
    if _REF_RE.match(text):
        return 'refs'
    letters = len(_LETTER_RE.findall(text))
    if letters < 12 or (len(text) >= 60 and letters / max(1, len(text)) < 0.30):
        return 'formula'
    if used_chars + len(text) > MAX_CHARS:
        return 'cap'
    return ''


def _build_segments(blocks: list[str]) -> list[dict]:
    """把块合成 900~1600 字的翻译段；参考文献/公式/超上限段标记 skip。"""
    segs: list[dict] = []
    buf: list[str] = []
    buf_reason = ''
    used = 0
    seen_refs = False

    def flush() -> None:
        nonlocal buf, buf_reason
        if not buf:
            return
        reason = buf_reason
        segs.append({'i': len(segs), 'en': '\n\n'.join(buf), 'zh': '',
                     'skip': bool(reason), 'reason': reason})
        buf = []
        buf_reason = ''

    for b in blocks:
        if _REF_RE.match(b):
            seen_refs = True
        if seen_refs:
            reason = 'refs'
        else:
            reason = _block_skip_reason(b, used)
        if not reason:
            used += len(b)
        if buf and (reason != buf_reason
                    or len('\n\n'.join(buf)) + len(b) > SEG_MAX
                    or (not reason and len('\n\n'.join(buf)) >= SEG_TARGET)):
            flush()
        if not buf:
            buf_reason = reason
        buf.append(b)
    flush()
    for i, s in enumerate(segs):
        s['i'] = i
    return segs


def _meta_of(row: dict) -> dict:
    try:
        meta = json.loads(row.get('meta') or '{}')
        return meta if isinstance(meta, dict) else {}
    except (TypeError, ValueError):
        return {}


def _row_info(cat: str | None, doc_id: str):
    real_cat, rows = store.doc_rows(doc_id, cat=cat)
    if not rows:
        return None, []
    base = rows[0]
    return {
        'cat': real_cat,
        'title': base.get('title') or '',
        'source_url': base.get('source_url') or '',
    }, rows


def fetch_fulltext(cat: str | None, doc_id: str) -> dict:
    """下载 PDF 并抽取全文段落，写 fulltext/<doc_id>.json；已有全文直接返回。"""
    data = _load(doc_id)
    if data and data.get('segments'):
        return data
    info, _ = _row_info(cat, doc_id)
    if not info:
        raise RuntimeError('条目不存在')
    pdf_url = arxiv_pdf_url(info['source_url'])
    if not pdf_url:
        raise RuntimeError('目前仅支持 arXiv 论文（abs 页）或 PDF 直链的全文获取')
    from extlib import fetcher
    r = fetcher.fetch(pdf_url, timeout=120, retries=1)
    raw = r.get('content') or b''
    if not r.get('ok') or not raw.startswith(b'%PDF'):
        raise RuntimeError('全文 PDF 下载失败：%s' % (
            r.get('error') or r.get('reason') or '返回的不是 PDF'))
    blocks = _extract_blocks(raw)
    segs = _build_segments(blocks)
    if not segs:
        raise RuntimeError('未抽取到正文（可能是扫描件或 PDF 无文本层）')
    now = _now()
    data = {
        'doc_id': str(doc_id),
        'cat': info['cat'],
        'title': info['title'],
        'source_url': info['source_url'],
        'pdf_url': pdf_url,
        'fetched_at': now,
        'updated_at': now,
        'state': 'pending',
        'chars': sum(len(s['en']) for s in segs),
        'translatable_chars': sum(len(s['en']) for s in segs if not s['skip']),
        'segments': segs,
        'error': '',
    }
    _save(doc_id, data)
    ru.log.info('extlib 全文已抽取 %s: %d 段 / %d 字（可译 %d 字，跳过 %d 段）',
                doc_id, len(segs), data['chars'], data['translatable_chars'],
                sum(1 for s in segs if s['skip']))
    return data


def _glossary(rows: list[dict]) -> str:
    terms: list[tuple[str, str]] = []
    seen = set()
    for r in rows:
        zh = _meta_of(r).get('zh')
        if not isinstance(zh, dict):
            continue
        for t in zh.get('terms') or []:
            if not isinstance(t, dict):
                continue
            en = str(t.get('en') or '').strip()
            cn = str(t.get('zh') or '').strip()
            if en and cn and en.lower() not in seen:
                seen.add(en.lower())
                terms.append((en, cn))
        if terms:
            break
    return '；'.join(f'{en}→{cn}' for en, cn in terms[:12])


def _batches(segs: list[dict], max_chars: int):
    batch: list[dict] = []
    size = 0
    for s in segs:
        n = len(s['en'])
        if batch and (size + n > max_chars or len(batch) >= 12):
            yield batch
            batch, size = [], 0
        batch.append(s)
        size += n
    if batch:
        yield batch


def _translate_batch(batch: list[dict], glossary: str) -> dict[int, str]:
    from extlib.kpage import chat_json
    body = '\n\n'.join(f"<<<{s['i']}>>>\n{s['en']}" for s in batch)
    if glossary:
        body = f'术语表（保持译名一致）：{glossary}\n\n{body}'
    need = int(sum(len(s['en']) for s in batch) * 1.5) + 800
    max_tokens = max(1200, min(16000, need))
    last = ''
    for _attempt in range(2):
        try:
            data = chat_json(SYSTEM_PROMPT, body, max_tokens=max_tokens,
                             temperature=0.15)
        except Exception as e:               # noqa: BLE001
            last = str(e)
            continue
        items = data.get('items') if isinstance(data, dict) else None
        if not isinstance(items, list):
            last = '模型输出缺少 items 数组'
            continue
        got: dict[int, str] = {}
        for it in items:
            if not isinstance(it, dict):
                continue
            try:
                idx = int(it.get('i'))
            except (TypeError, ValueError):
                continue
            zh = str(it.get('zh') or '').strip()
            if zh:
                got[idx] = zh
        missing = [s['i'] for s in batch if not got.get(s['i'])]
        if missing:
            last = f'模型漏译段落: {missing[:6]}'
            continue
        return {s['i']: got[s['i']] for s in batch}
    raise RuntimeError(last or '翻译失败')


def translate_fulltext(cat: str | None, doc_id: str) -> dict:
    """把已抽取的全文逐段翻译成中文；每批成功即落盘，可中断续译。"""
    data = fetch_fulltext(cat, doc_id)
    info, rows = _row_info(cat, doc_id)
    if not info:
        raise RuntimeError('条目不存在')
    cat = info['cat']
    data['cat'] = cat
    data['error'] = ''
    data['state'] = 'translating'
    data['updated_at'] = _now()
    _save(doc_id, data)
    glossary = _glossary(rows)
    zh_title = ''
    for r in rows:
        z = _meta_of(r).get('zh')
        if isinstance(z, dict) and z.get('zh_title'):
            zh_title = str(z.get('zh_title') or '')
            break
    segs = data.get('segments') or []
    todo = [s for s in segs if not s.get('skip') and not s.get('zh')]
    try:
        for batch in _batches(todo, BATCH_CHARS):
            got = _translate_batch(batch, glossary)
            for s in batch:
                s['zh'] = got[s['i']]
            data['updated_at'] = _now()
            _save(doc_id, data)
            ru.log.info('extlib 全文翻译 %s: %d/%d 段', doc_id,
                        sum(1 for x in segs if x.get('zh')),
                        sum(1 for x in segs if not x.get('skip')))
        data['state'] = 'done'
        data['updated_at'] = _now()
        _save(doc_id, data)
        zh_all = '\n\n'.join(s['zh'] for s in segs if s.get('zh'))
        if zh_all:
            out = store.add_chunks(cat, doc_id, [zh_all], meta_patch={
                'kind': 'zh_full', 'zh_title': zh_title})
            if not out.get('ok'):
                raise RuntimeError('中文全文切片写入失败：%s' % (out.get('error') or ''))
        store.patch_meta(cat, doc_id, {
            'fulltext_at': data.get('updated_at') or _now(),
            'fulltext_chars': int(data.get('chars') or 0),
        })
        return data
    except Exception as e:
        data['state'] = 'error'
        data['error'] = f'{type(e).__name__}: {str(e)[:300]}'
        data['updated_at'] = _now()
        _save(doc_id, data)
        raise


# --------------------------------------------------------------------------
# 后台队列：采集只登记 pending；翻译在本项目 web 进程内顺序消费
# --------------------------------------------------------------------------
def _queue_path() -> str:
    return os.path.join(cfg.ext_dir(), QUEUE_NAME)


def _read_queue() -> list[dict]:
    try:
        with open(_queue_path(), 'r', encoding='utf-8') as f:
            data = json.load(f)
        return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _write_queue(items: list[dict]) -> None:
    os.makedirs(os.path.dirname(_queue_path()), exist_ok=True)
    tmp = _queue_path() + f'.tmp.{os.getpid()}'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(items[-200:], f, ensure_ascii=False)
    os.replace(tmp, _queue_path())


def _queued_ids() -> set[str]:
    return {str(x.get('doc_id') or '') for x in _read_queue()}


def _is_queued(doc_id: str) -> bool:
    return str(doc_id) in _queued_ids()


def mark_pending(cat: str, doc_id: str) -> bool:
    """新采集的外文文献登记待翻译（幂等；已翻译完的不再入队）。"""
    if not cat or not doc_id:
        return False
    try:
        data = _load(doc_id)
        if data and data.get('state') == 'done':
            return False
        with ru.FileLock(_lock_path(), timeout=30):
            q = _read_queue()
            if any(x.get('doc_id') == doc_id for x in q):
                return False
            q.append({'cat': cat, 'doc_id': doc_id, 'queued_at': _now()})
            _write_queue(q)
        return True
    except Exception as e:                    # noqa: BLE001
        ru.log.warning('extlib 全文队列登记失败 %s: %s', doc_id, e)
        return False


def _enqueue_front(cat: str, doc_id: str) -> None:
    with ru.FileLock(_lock_path(), timeout=30):
        q = [x for x in _read_queue() if x.get('doc_id') != doc_id]
        q.insert(0, {'cat': cat, 'doc_id': doc_id, 'queued_at': _now()})
        _write_queue(q)


def _pop_queue() -> dict | None:
    with ru.FileLock(_lock_path(), timeout=30):
        q = _read_queue()
        if not q:
            return None
        item = q.pop(0)
        _write_queue(q)
        return item


def pending_count() -> int:
    return len(_read_queue())


def drain_async(limit: int | None = None) -> bool:
    """启动后台线程顺序消费队列；limit=0 表示消费到队尾。"""
    global _worker_running
    if limit is None:
        limit = AUTO_LIMIT if AUTO_ENABLED else 0
    with _lock:
        if _worker_running:
            return False
        _worker_running = True
    t = threading.Thread(target=_worker_loop, args=(int(limit or 0),),
                         name='extlib-fulltext', daemon=True)
    try:
        t.start()
    except Exception:
        with _lock:
            _worker_running = False
        raise
    return True


def _worker_loop(limit: int) -> None:
    global _worker_running
    done = 0
    try:
        while not limit or done < limit:
            item = _pop_queue()
            if not item:
                break
            cat = str(item.get('cat') or '')
            doc_id = str(item.get('doc_id') or '')
            if not cat or not doc_id:
                continue
            with _lock:
                _active.add(doc_id)
            try:
                data = _load(doc_id)
                if not data or not data.get('segments'):
                    data = fetch_fulltext(cat, doc_id)
                if data.get('state') != 'done':
                    translate_fulltext(cat, doc_id)
            except Exception as e:            # noqa: BLE001
                ru.log.warning('extlib 全文翻译失败 %s: %s', doc_id, e)
                data = _load(doc_id) or {
                    'doc_id': doc_id, 'cat': cat, 'title': '',
                    'source_url': '', 'pdf_url': '', 'fetched_at': _now(),
                    'segments': [], 'chars': 0, 'translatable_chars': 0,
                }
                data['state'] = 'error'
                data['error'] = f'{type(e).__name__}: {str(e)[:300]}'
                data['updated_at'] = _now()
                try:
                    _save(doc_id, data)
                except Exception as save_err:  # noqa: BLE001
                    ru.log.warning('extlib 全文失败状态落盘失败 %s: %s', doc_id, save_err)
            finally:
                with _lock:
                    _active.discard(doc_id)
            done += 1
    finally:
        with _lock:
            _worker_running = False


def start(cat: str | None, doc_id: str, refresh: bool = False) -> dict:
    """显式启动单篇全文翻译（后台执行，排队优先）。"""
    info, _rows = _row_info(cat, doc_id)
    if not info:
        return {'ok': False, 'error': '条目不存在'}
    cat = info['cat']
    if refresh:
        try:
            os.unlink(path(doc_id))
        except OSError:
            pass
    existing = _load(doc_id)
    if not refresh and existing and existing.get('state') == 'done':
        return {'ok': True, 'started': False, 'state': 'done'}
    _enqueue_front(cat, doc_id)
    started = drain_async(limit=1)
    return {'ok': True, 'started': started,
            'state': 'queued'}


def summary() -> dict:
    """给运维/测试的队列概况。"""
    return {'worker_running': bool(_worker_running), 'pending': pending_count(),
            'auto_enabled': AUTO_ENABLED, 'auto_limit': AUTO_LIMIT,
            'max_chars': MAX_CHARS, 'batch_chars': BATCH_CHARS}
