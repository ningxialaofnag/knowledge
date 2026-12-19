# 由 scripts/extract_kb_core.py 从 rag-stack/agent_materials.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""agent_materials.py — 知识问答「资料提供区」的会话级资料库。

用户为什么需要它：知识问答右侧原来只有一个「证据工作区」，那是**系统检索出来**的
结果；可现实是用户手里往往已经有材料（会议记录、上级通知、初稿、表格），
他要的是「把这些材料喂给它，让它综合着写/答」，而不是从 8 千篇里碰运气检索。

所以这里做的是「本次对话专属的补充资料」：
- 按会话隔离（sid），不写进私有文档库，不进知识图谱，用完可清；
- 支持直接粘贴文字，也支持上传 docx/pdf/xlsx/pptx/txt/md（复用 tools/doc_read 的解析）；
- 切片后按问题做关键词打分，命中最好的几片作为「你提供的资料」证据，
  与知识库检索结果一起进 LLM，编号排在前面（用户的材料优先被引用）。
"""
from __future__ import annotations

import hashlib
import os
import re
import time

from kb_core import config
from kb_core import rag_utils as ru

BASE_DIR = os.path.join(config.KB_DATA_ROOT, 'agent_materials')
MAX_ARCHIVE = 500                              # 档案最多留 500 份，超了淘汰最老的
SKIP_ARCHIVE_PREFIXES = ('test', 'apitest', 'uitest', 'uittest')   # 测试会话不进真实档案
MAX_ITEMS = 20                 # 一个会话最多挂 20 份资料
MAX_ITEM_CHARS = 400_000       # 单份最多 40 万字（再大就是整本书，不该走这条路）
MAX_TOTAL_CHARS = 800_000      # 一个会话总量上限
CHUNK_SIZE = 700
CHUNK_OVERLAP = 80

TEXT_EXT = {'.txt', '.md', '.markdown', '.csv', '.log', '.json'}
DOC_EXT = {'.docx', '.pdf', '.pptx', '.xlsx'}
ALLOWED_EXT = TEXT_EXT | DOC_EXT


# ---------------------------------------------------------------- 基础

def norm_sid(sid) -> str:
    """会话 id 只允许安全字符，防止 ../ 穿越到别的目录。"""
    s = re.sub(r'[^A-Za-z0-9_-]', '', str(sid or ''))[:48]
    return s or ('anon' + hashlib.sha1(str(time.time()).encode()).hexdigest()[:8])


def _dir(sid: str) -> str:
    d = os.path.join(BASE_DIR, norm_sid(sid))
    os.makedirs(os.path.join(d, 'files'), exist_ok=True)
    return d


def arch_dir() -> str:
    """跨会话资料档案目录（跟着 BASE_DIR 走，测试改了 BASE_DIR 也就隔离了）。"""
    return os.path.join(BASE_DIR, 'archive')


def arch_index() -> str:
    return os.path.join(arch_dir(), 'index.json')


def _index_path(sid: str) -> str:
    return os.path.join(_dir(sid), 'index.json')


def _load(sid: str) -> dict:
    d = ru.read_json(_index_path(sid), None)
    if not isinstance(d, dict) or 'items' not in d:
        d = {'sid': norm_sid(sid), 'items': [], 'updated': None}
    d.setdefault('items', [])
    return d


def _save(sid: str, d: dict) -> None:
    d['updated'] = time.strftime('%Y-%m-%d %H:%M:%S')
    ru.write_json(_index_path(sid), d)


def _new_id() -> str:
    return 'm' + str(int(time.time() * 1000))[-8:] + hashlib.sha1(
        str(time.time()).encode()).hexdigest()[:4]


def auto_name(text: str = '', fallback: str = '') -> str:
    """自动起名：取正文第一行（去掉 markdown 标记/编号），不超过 28 字。

    用户明确说过「起个名儿没必要，自动起就行」，所以这里必须给出**能认出来**的名字，
    而不是「粘贴材料 1」。文件名/首行里通常就有「××会议纪要」这种关键信息。
    """
    if fallback:
        return str(fallback).strip()[:80]
    for line in str(text or '').replace('\r', '').split('\n'):
        s = re.sub(r'^\s*(#{1,6}|[-*+>]|\d+[.、)]|[（(]?[一二三四五六七八九十]+[)）、.])\s*', '', line)
        s = re.sub(r'\s+', ' ', s).strip(' :：|')
        if len(s) >= 4:
            return s[:28] + ('…' if len(s) > 28 else '')
    return '粘贴材料 ' + time.strftime('%m-%d %H:%M')


# ---------------------------------------------------------------- 资料档案
#
# 用户的原话是「保存在知识库里边，作为这次回答问题或者解决问题的写文档的历史档案」。
# 做法：每份材料都留一份完整正文到 archive/，并记一条档案索引（跨会话、可回看、可再挂回来）。
# 但**不**写进私有文档库的检索池——否则用户上传的半成品初稿会混进正式文档的引用里，
# 污染「每条结论都有出处」这件事。档案是「存档可复用」，不是「混进知识库当依据」。

def _arch_load() -> dict:
    d = ru.read_json(arch_index(), None)
    if not isinstance(d, dict) or 'items' not in d:
        d = {'items': []}
    return d


def _arch_save(d: dict) -> None:
    ru.write_json(arch_index(), d)


def _archive(it: dict, text: str) -> None:
    """把一份材料存档：完整正文落盘 + 索引记一条。失败不影响主流程。"""
    if not _should_archive(it.get('sid') or ''):
        return
    try:
        os.makedirs(os.path.join(arch_dir(), 'texts'), exist_ok=True)
        aid = 'a' + it['id'][1:]
        tp = os.path.join(arch_dir(), 'texts', aid + '.txt')
        with open(tp, 'w', encoding='utf-8') as f:
            f.write(text)
        d = _arch_load()
        d['items'] = [x for x in d['items'] if x.get('id') != aid]
        d['items'].insert(0, {
            'id': aid, 'name': it.get('name') or '', 'kind': it.get('kind') or 'text',
            'ext': it.get('ext') or '', 'chars': len(text), 'sha': it.get('sha') or '',
            'created': it.get('created') or time.strftime('%Y-%m-%d %H:%M:%S'),
            'sid': it.get('sid') or '', 'text_path': tp,
        })
        d['items'] = d['items'][:MAX_ARCHIVE]
        _arch_save(d)
    except Exception as e:                       # noqa: BLE001
        ru.log.warning('资料存档失败 %s: %s', it.get('name'), e)


def _should_archive(sid: str) -> bool:
    """测试跑出来的材料不进真实档案（否则自测一遍就给用户攒一堆『接口测试』）。"""
    if os.environ.get('AGENT_MATERIALS_NO_ARCHIVE') == '1':
        return False
    return not norm_sid(sid).startswith(SKIP_ARCHIVE_PREFIXES)


def _to_worklib(name: str, text: str, sid: str, ext: str = '', origin: str = '') -> dict:
    """顺手把材料放进「素材与成稿」库（可检索）。失败不影响资料区可用。"""
    try:
        from kb_core import work_library as WL
        if not WL.enabled():
            return {}
        wid = work_id_of(sid)
        r = WL.add_material(name, text, work_id=wid, sid=norm_sid(sid),
                            ext=ext, origin=origin)
        ru.log.info('材料已进「素材与成稿」库: %s (%s 块)', name, r.get('chunks'))
        return r
    except Exception as e:                       # noqa: BLE001
        ru.log.warning('材料进素材库失败 %s: %s', name, e)
        return {}


def work_id_of(sid: str) -> str:
    """会话 ↔ work_id（一次对话 = 一次写作工作，材料与成稿用它串起来）。"""
    s = norm_sid(sid)
    try:
        from kb_core import work_library as WL
        return WL.work_id_of(s)
    except Exception:                            # noqa: BLE001
        return ''


def archive_list(limit: int = 200) -> list:
    d = _arch_load()
    out = []
    for it in d['items'][:max(1, int(limit))]:
        out.append({k: it.get(k) for k in ('id', 'name', 'kind', 'ext', 'chars', 'created')})
    return out


def archive_count() -> int:
    return len(_arch_load()['items'])


def archive_restore(sid: str, aid: str) -> dict:
    """把档案里的一份材料重新挂到当前对话（正文从档案正文读回）。"""
    d = _arch_load()
    hit = next((x for x in d['items'] if x.get('id') == aid), None)
    if not hit:
        raise ValueError('档案里没有这份材料')
    tp = hit.get('text_path') or ''
    if not os.path.isfile(tp):
        raise ValueError('档案正文已丢失，无法挂回')
    with open(tp, 'r', encoding='utf-8', errors='replace') as f:
        text = f.read()
    if not text.strip():
        raise ValueError('档案正文是空的')
    return add_text(sid, hit.get('name') or '', text, archive=False)


def archive_remove(aid: str) -> bool:
    d = _arch_load()
    hit = next((x for x in d['items'] if x.get('id') == aid), None)
    if not hit:
        return False
    d['items'] = [x for x in d['items'] if x.get('id') != aid]
    _arch_save(d)
    tp = hit.get('text_path') or ''
    if tp and os.path.isfile(tp):
        try:
            os.remove(tp)
        except OSError:
            pass
    return True


# ---------------------------------------------------------------- 切片 / 打分

def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list:
    """按段落聚合成 ~700 字的片，尽量不切断句子。"""
    text = re.sub(r'\r\n?', '\n', str(text or '')).strip()
    if not text:
        return []
    paras = [p.strip() for p in re.split(r'\n\s*\n', text) if p.strip()]
    if not paras:
        paras = [text]
    chunks, buf = [], ''
    for p in paras:
        if len(p) > size * 2:                     # 超长段自身再切
            for i in range(0, len(p), size - overlap):
                piece = p[i:i + size]
                if piece.strip():
                    chunks.append(piece.strip())
            continue
        if len(buf) + len(p) + 1 <= size:
            buf = (buf + '\n' + p) if buf else p
        else:
            if buf:
                chunks.append(buf)
            buf = p
    if buf:
        chunks.append(buf)
    return [c for c in chunks if c.strip()][:600]


_TERM_RE = re.compile(r'[\w\u4e00-\u9fa5]{2,}')
_STOP = set('的了着吗呢吧啊呀是多少几哪怎么如何请问一下这那些个我你他它和与及或')


def _terms(query: str, max_n: int = 4) -> set:
    out = set()
    for run in _TERM_RE.findall(str(query or '')):
        for n in range(2, min(max_n, len(run)) + 1):
            for i in range(len(run) - n + 1):
                frag = run[i:i + n]
                if all(ch in _STOP for ch in frag):
                    continue
                out.add(frag)
    return out


def _score(chunk: str, terms: set, name: str = '') -> float:
    if not terms:
        return 0.0
    s = 0.0
    for t in terms:
        c = chunk.count(t)
        if c:
            s += len(t) * (1 + (c - 1) * 0.25)
    if name:
        for t in terms:
            if t in name:
                s += len(t) * 1.5          # 命中文件名，权重更高
    return s / max(len(chunk) ** 0.5, 1) / 10


# ---------------------------------------------------------------- 解析上传文件

def classify(name: str) -> str:
    ext = os.path.splitext(str(name or ''))[1].lower()
    if ext in TEXT_EXT:
        return 'text'
    if ext in DOC_EXT:
        return 'doc'
    return 'unsupported'


def extract_text(path: str, ext: str) -> str:
    """复用 tools/doc_read 的解析（docx/pdf/pptx/xlsx/txt），失败返回空串。"""
    if ext in TEXT_EXT:
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                return f.read()
        except OSError as e:
            ru.log.warning('用户资料读取失败 %s: %s', path, e)
            return ''
    try:
        from kb_core.tools.doc_read import doc_read
        return doc_read(path, max_chars=MAX_ITEM_CHARS, max_pages=200) or ''
    except Exception as e:                       # noqa: BLE001
        ru.log.warning('用户资料解析失败 %s: %s', path, e)
        return ''


# ---------------------------------------------------------------- 对外：增删查

def add_text(sid: str, name: str, text: str, archive: bool = True) -> dict:
    text = str(text or '').strip()
    if not text:
        raise ValueError('内容不能为空')
    d = _load(sid)
    # 用户不填名字就自动起：取正文首行（会议记录/通知标题一眼能认出来）
    name = (str(name or '').strip() or auto_name(text))[:80]
    if len(text) > MAX_ITEM_CHARS:
        text = text[:MAX_ITEM_CHARS]
    it = {
        'id': _new_id(), 'name': name, 'kind': 'text', 'ext': '',
        'chars': len(text), 'created': time.strftime('%Y-%m-%d %H:%M:%S'),
        'enabled': True, 'chunks': chunk_text(text), 'sha': hashlib.sha1(
            text.encode()).hexdigest()[:12],
    }
    it['sid'] = norm_sid(sid)
    out = _insert(sid, d, it)
    if archive:
        _archive(it, text)
    if _should_archive(sid):
        _to_worklib(it['name'], text, sid, ext='', origin='upload-text')
    return out


def add_file(sid: str, filename: str = '', data: bytes | None = None, *,
             artifact_id: str = '', name: str = '', mime: str = '',
             text: str = '') -> dict:
    """加入一份用户资料。

    新产品调用方传入 ArtifactService 的引用：
        add_file(sid, artifact_id=..., name=..., mime=..., text=...)
    核心只保存文本、元数据与 artifact_id，不复制文件字节；文件字节由
    ProductFileService 管理。缺少 artifact_id 时直接拒绝，不退回本地拷贝。
    """
    if not artifact_id:
        raise ValueError('add_file 需要 artifact_id；文件字节由 ProductFileService 管理')
    filename = os.path.basename(str(name or filename or 'unnamed'))
    ext = os.path.splitext(filename)[1].lower()
    d = _load(sid)
    iid = _new_id()

    parsed = str(text or '').strip()
    if not parsed:
        raise ValueError('artifact %s 没有解析文本，无法加入资料区' % artifact_id)
    if len(parsed) > MAX_ITEM_CHARS:
        parsed = parsed[:MAX_ITEM_CHARS]
    it = {
        'id': iid, 'name': filename, 'kind': classify(filename), 'ext': ext,
        'chars': len(parsed), 'created': time.strftime('%Y-%m-%d %H:%M:%S'),
        'enabled': True, 'chunks': chunk_text(parsed),
        'path': 'artifact://' + artifact_id, 'artifact_id': artifact_id,
        'mime': mime or '', 'sha': hashlib.sha1(parsed.encode()).hexdigest()[:12],
    }
    it['sid'] = norm_sid(sid)
    out = _insert(sid, d, it)
    _archive(it, parsed)
    if _should_archive(sid):
        _to_worklib(it['name'], parsed, sid, ext=ext, origin='artifact')
    return out

def _insert(sid: str, d: dict, it: dict) -> dict:
    items = d['items']
    # 同名同内容视为重复上传：直接复用，不再堆一份
    for old in items:
        if old.get('name') == it['name'] and old.get('sha') == it['sha']:
            old['enabled'] = True
            _save(sid, d)
            return public(old)
    if len(items) >= MAX_ITEMS:
        raise ValueError('本次对话最多挂 %d 份资料，请先删掉一些' % MAX_ITEMS)
    total = sum(int(x.get('chars') or 0) for x in items)
    if total + it['chars'] > MAX_TOTAL_CHARS:
        raise ValueError('本次对话资料总量已达上限（约 %d 万字），请先删掉一些'
                         % (MAX_TOTAL_CHARS // 10000))
    items.insert(0, it)
    _save(sid, d)
    return public(it)


def public(it: dict) -> dict:
    out = {k: it.get(k) for k in ('id', 'name', 'kind', 'ext', 'chars', 'created',
                                  'enabled')}
    if it.get('artifact_id'):
        out['artifact_id'] = it['artifact_id']
        out['mime'] = it.get('mime') or ''
    return out


def list_items(sid: str) -> list:
    return [public(x) for x in _load(sid)['items']]


def summary(sid: str) -> dict:
    d = _load(sid)
    items = d['items']
    return {
        'sid': norm_sid(sid),
        'items': [public(x) for x in items],
        'count': len(items),
        'enabled': sum(1 for x in items if x.get('enabled')),
        'total_chars': sum(int(x.get('chars') or 0) for x in items),
        'chunks': sum(len(x.get('chunks') or []) for x in items if x.get('enabled')),
        'archive_count': archive_count(),
    }


def remove(sid: str, iid: str) -> bool:
    d = _load(sid)
    hit = None
    keep = []
    for it in d['items']:
        if it.get('id') == iid:
            hit = it
        else:
            keep.append(it)
    if not hit:
        return False
    d['items'] = keep
    _save(sid, d)
    p = hit.get('path')
    if p and os.path.exists(p):
        try:
            os.remove(p)
        except OSError:
            pass
    return True


def set_enabled(sid: str, iid: str, enabled: bool) -> bool:
    d = _load(sid)
    for it in d['items']:
        if it.get('id') == iid:
            it['enabled'] = bool(enabled)
            _save(sid, d)
            return True
    return False


def clear(sid: str) -> int:
    d = _load(sid)
    n = len(d['items'])
    for it in d['items']:
        p = it.get('path')
        if p and os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass
    d['items'] = []
    _save(sid, d)
    return n


# ---------------------------------------------------------------- 检索

def search(sid: str, query: str, k: int = 4, max_chars: int = 6000) -> list:
    """按问题挑出用户资料里最相关的几片。没有命中词时取最靠前（最新上传）的片。"""
    d = _load(sid)
    items = [x for x in d['items'] if x.get('enabled')]
    if not items:
        return []
    terms = _terms(query)
    scored = []
    for it in items:
        for ci, ch in enumerate(it.get('chunks') or []):
            scored.append((_score(ch, terms, it.get('name') or ''), it, ci, ch))
    scored.sort(key=lambda x: (-x[0], x[1].get('created') or ''))
    out, used_chars, seen = [], 0, set()
    for sc, it, ci, ch in scored:
        if len(out) >= k or used_chars >= max_chars:
            break
        key = (it['id'], ci)
        if key in seen:
            continue
        seen.add(key)
        take = ch[:max(max_chars - used_chars, 300)]
        used_chars += len(take)
        out.append({
            'text': take, 'item_id': it['id'], 'item_name': it.get('name') or '',
            'chunk_index': ci, 'score': round(float(sc), 4),
            'source': '用户资料/' + (it.get('name') or ''),
            'source_name': it.get('name') or '',
            'source_kind': 'provided',
            'similarity': min(99, int(60 + float(sc) * 40)) if terms else 90,
            'distance': 0.0,
        })
    return out


def as_evidence(sid: str, query: str, k: int = 4) -> list:
    """转成 qa_engine 认的证据结构（带 n 编号，由调用方重排编号）。"""
    out = []
    for i, r in enumerate(search(sid, query, k=k), 1):
        r = dict(r)
        r['n'] = i
        r['kpage'] = None
        out.append(r)
    return out


def context_block(sid: str, max_chars: int = 16000) -> str:
    """把本会话挂的素材拼成一段，塞进智能体的系统提示。

    为什么走系统提示而不是让模型自己调工具：文件是用户当面递的，每轮都该
    「记得」；放在工具里，模型要么想不起来调，要么重复读到超时。
    """
    d = _load(sid)
    items = [x for x in d['items'] if x.get('enabled')]
    if not items:
        return ''
    parts, used = [], 0
    for it in items:
        body = '\n'.join(it.get('chunks') or []).strip()
        if not body:
            continue
        take = body[:max(600, max_chars - used)]
        parts.append(f'【素材：{it.get("name") or "未命名"}】\n{take}')
        used += len(take)
        if used >= max_chars:
            break
    if not parts:
        return ''
    return ('下面是用户在本对话里亲手提供的资料（共 %d 份）。这是**用户给的材料**，'
            '比知识库检索结果优先引用；提到时说「你提供的《X》」，不要当成公司文档。\n\n'
            % len(items)) + '\n\n'.join(parts)


def move(from_sid: str, to_sid: str) -> int:
    """把资料从草稿会话搬到正式会话（先加素材、后建会话时用）。

    前端在还没有会话时用浏览器本地草稿名挂素材，第一条消息建好会话后
    调这里搬过来；不搬的话那几份材料就永远挂在草稿名下，模型看不见。
    """
    a, b = norm_sid(from_sid), norm_sid(to_sid)
    if a == b:
        return 0
    src = _load(a)
    if not src['items']:
        return 0
    dst = _load(b)
    moved = 0
    while src['items'] and len(dst['items']) < MAX_ITEMS:
        dst['items'].insert(0, src['items'].pop(0))
        moved += 1
    if moved:
        _save(b, dst)
        _save(a, src)
    return moved


def stats() -> dict:
    """看整体占用（给诊断/测试用）。"""
    n_sess = n_items = n_chars = 0
    if os.path.isdir(BASE_DIR):
        for name in os.listdir(BASE_DIR):
            p = os.path.join(BASE_DIR, name, 'index.json')
            if not os.path.isfile(p):
                continue
            d = ru.read_json(p, None) or {}
            items = d.get('items') or []
            n_sess += 1
            n_items += len(items)
            n_chars += sum(int(x.get('chars') or 0) for x in items)
    return {'sessions': n_sess, 'items': n_items, 'chars': n_chars}
