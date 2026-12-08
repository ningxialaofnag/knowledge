#!/usr/bin/env python3
"""extlib.kpage — 把外部采集条目编译成「知识页」（LLM 更新）。

为什么要落到 KPAGE_DIR 而不是另建一套目录：站内 Wiki、知识图谱、问答都只认
`config.KPAGE_DIR/*.json` 这一种结构。外部条目（标准/文献/法规/规范）原先只能
按原文片段被检索到，用户点开是几千字原文；把条目按同一 schema 编译一份知识页，
三处读取逻辑一行都不用改就能共用。

几个关键决定：
- 证据必须逐字来自原文：模型最容易「顺手总结」，所以每条的 evidence 都拿原文
  归一化后比对，找不到就丢掉这条要点；全丢光视为失败，**宁可没有知识页，
  也不写一份看似通顺但没依据的内容**。
- 幂等靠源内容 hash：状态文件里记 hash，hash 没变就不重编（LLM 很贵），
  内容变了才重新编译；force=True 时无条件重编。
- 状态文件与采集状态同目录（<EXT_DIR>/kpage_state.json）：测试改 EXT_DIR 就自动
  隔离，不会污染正式库；running 标记既给前端轮询，也用来防重复启动批量任务。
- 编译用的是「原文块」，自动排除 kind='zh' 的中文译述块：译文只能帮助检索，
  不能当证据来源（否则 evidence 会变成中文意译，与原文对不上）。
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import config as root_config          # 仓库根配置，只读复用（KPAGE_DIR 的默认值）
import llm_client
import rag_utils as ru
import extlib.config as cfg
import extlib.store as store

# 证据归一化与内部知识页共用一套规则（kpage_quality.norm）：两套匹配口径迟早会
# 出现「同一段原文在内部页能过、在外部页被判不存在」的怪事。
try:
    from kpage_quality import norm as _norm
except Exception:                     # 模块缺失时退回等价实现（不改变判定口径）
    import re as _re

    def _norm(s):
        # 与 kpage_quality.norm 的字符集一致：空白 + 中英文标点 + 括号 + 竖线
        return _re.sub(r'[\s，。、；：（）()【】\[\]|]+', '', s or '')


# 知识页目录：模块级变量，测试/部署可以整体指到临时目录；留空则读根配置。
KPAGE_DIR = root_config.KPAGE_DIR

STATE_NAME = 'kpage_state.json'
MAX_TEXT = 12000                       # 编译用的正文上限（再长只会烧 token）
MAX_POINTS = 8
BATCH_STALE_MIN = 30                   # running 超过这么久没更新，视为上次进程已死

# 库 key → 知识页 category（页面/图谱按这个分类归档；去掉「库」字更像分类名）
CATEGORY_NAMES = {'std': '行业标准', 'lit': '学术文献',
                  'law': '法律法规', 'spec': '技术规范'}

_state_lock = threading.Lock()

SYSTEM_PROMPT = '''你是知识工程师，负责把外部采集到的标准/文献/法规/规范编译成一条可检索的知识页。
只输出严格 JSON（不要 markdown 代码块、不要任何解释），结构如下：
{
  "title": "知识页标题（20 字内，概括这份文件讲什么）",
  "summary": "一句话摘要（60 字内）",
  "points": [
    {"text": "要点（40 字内，陈述文件明确写到的内容）",
     "evidence": "支撑这句话的原文片段（30-120 字，必须能在原文里逐字找到）"}
  ],
  "tags": ["标签1", "标签2", "标签3"]
}
要求：
- points 3-8 条，覆盖主要结论/条款，不要凑数、不要重复；
- evidence 必须逐字摘抄原文（标点也照抄），不得改写、不得翻译、不得编造；
- 原文没有的数字、结论一律不写；不确定的内容不写；
- text 用中文表述；外文原文的要点用中文概括，但 evidence 仍保留原文片段；
- tags 3-6 个，中文短词。'''


# --------------------------------------------------------------------------
# 小工具
# --------------------------------------------------------------------------
def _now() -> str:
    return datetime.now().isoformat(timespec='seconds')


def _kpage_dir() -> str:
    """编译产物目录。KPAGE_DIR 为空时回到根配置，便于部署期只改环境变量。"""
    return os.fspath(KPAGE_DIR or root_config.KPAGE_DIR)


def kpage_path(doc_id: str) -> str:
    """外部条目的知识页路径：ext_<doc_id 前 40 字符>.json。

    文件名带 ext_ 前缀是刻意的：内部文档编译出的知识页永远不带这个前缀，
    两类来源在目录里一眼可分，删/重编也不会误伤内部页。
    """
    return os.path.join(_kpage_dir(), 'ext_%s.json' % str(doc_id or '')[:40])


def page_id(doc_id: str) -> str:
    return 'ext_%s' % str(doc_id or '')[:40]


def category_name(cat: str) -> str:
    if cat in CATEGORY_NAMES:
        return CATEGORY_NAMES[cat]
    name = str((cfg.CATEGORIES.get(cat) or {}).get('name') or cat)
    return name[:-1] if name.endswith('库') else name


def extract_json(raw):
    """从模型输出里抠出第一个完整 JSON 对象，解析失败返回 None。

    为什么不直接 json.loads：网关/推理模型常在 JSON 外面裹 ```json 围栏或加一句
    「结果如下」。按括号配对扫描能稳定截出对象，也避免贪婪正则把后面的说明
    文字一起吃进去。
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    start = text.find('{')
    if start < 0:
        return None
    depth = 0
    in_str = False
    esc = False
    end = -1
    for i in range(start, len(text)):
        ch = text[i]
        if esc:
            esc = False
            continue
        if ch == '\\':
            esc = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end < 0:
        return None
    try:
        data = json.loads(text[start:end])
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def chat_json(system: str, user_text: str, *, max_tokens: int = 2000,
              temperature: float = 0.2) -> dict:
    """调模型并要求返回 JSON；任何失败都抛 RuntimeError（带可读原因）。

    统一关思考链：推理模型开着 thinking 会把 max_tokens 全烧在 reasoning 上，
    最终 content 为空——表现成「模型没返回」，很难排查。报价按失败处理，
    绝不给上层编一份内容。

    这个函数是公开的：extlib.zh 的中英对照翻译复用同一套「关思考链 + JSON 解析 +
    失败抛错」策略，避免两个模块各自实现一套、行为慢慢漂移。
    """
    try:
        raw = llm_client.chat(
            [{'role': 'system', 'content': system},
             {'role': 'user', 'content': user_text}],
            temperature=temperature,
            max_tokens=max_tokens,
            extra={'thinking': {'type': 'disabled'}},
        )
    except Exception as e:
        raise RuntimeError('LLM 调用失败: %s: %s' % (type(e).__name__, e))
    if not raw or not str(raw).strip():
        raise RuntimeError('LLM 返回空内容（可能是思考链吃满预算或被内容过滤）')
    data = extract_json(raw)
    if data is None:
        raise RuntimeError('LLM 输出不是合法 JSON')
    return data


def _str_list(value, limit: int) -> list[str]:
    """标签/要点的字符串列表归一：去空、去重、限个数。"""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    out, seen = [], set()
    for item in value:
        s = str(item or '').strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
        if len(out) >= limit:
            break
    return out


# --------------------------------------------------------------------------
# 状态文件
# --------------------------------------------------------------------------
def state_path() -> str:
    return os.path.join(cfg.EXT_DIR, STATE_NAME)


def default_state() -> dict:
    return {'running': False, 'started_at': None, 'updated_at': None,
            'items': {}, 'last_run': None}


def load_state() -> dict:
    raw = ru.read_json(state_path(), None)
    state = default_state()
    if isinstance(raw, dict):
        for key in ('running', 'started_at', 'updated_at', 'last_run'):
            if key in raw:
                state[key] = raw[key]
        if isinstance(raw.get('items'), dict):
            state['items'] = raw['items']
    return state


def _save_state(state: dict) -> None:
    state['updated_at'] = _now()
    ru.write_json(state_path(), state)


# 测试与运维偶发要手写状态（比如手工清 running），给一个公开别名
save_state = _save_state


def _mark_item(doc_id: str, status: str, *, ms: int = 0, hash_: str = '',
               error: str = '', kpage_id: str = '') -> None:
    """写单条结果。

    每次重新 load-modify-save 而不是在内存里攒一份：单条编译可能跑了 30 秒，
    期间页面轮询读到的必须是「当前真实状态」；running/started_at 也靠这种
    增量写保住，不会被单条结果覆盖掉。
    """
    with _state_lock:
        state = load_state()
        prev = state['items'].get(doc_id) or {}
        state['items'][doc_id] = {
            'status': status,
            'ms': int(ms),
            'at': _now(),
            'hash': hash_,
            'error': error,
            'kpage_id': kpage_id or prev.get('kpage_id') or '',
        }
        _save_state(state)


def _running_fresh(state: dict) -> bool:
    """running 是否还「有效」。

    进程被 kill 时 running 标记会留在盘上，如果只看 bool，页面会永远显示
    「编译中」并且批量接口永远拒绝启动。超过 BATCH_STALE_MIN 分钟没更新，
    就当作上次进程已死；下一次批量会直接接管。
    """
    if not state.get('running'):
        return False
    try:
        started = datetime.fromisoformat(str(state.get('started_at') or ''))
    except (TypeError, ValueError):
        return False
    age = (datetime.now() - started).total_seconds()
    return 0 <= age < BATCH_STALE_MIN * 60


def batch_running() -> bool:
    """批量任务是否真的在跑（供 API 判断能不能再启动一个）。"""
    return _running_fresh(load_state())


def claim_running() -> bool:
    """批量启动前置位 running 标记（检查 + 置位在同一把锁里）。

    为什么单独暴露这一步：POST 起后台线程后立即返回，如果等线程里的 batch()
    才置位，前端下一次轮询可能读到「还没开始」的瞬间状态，误以为已经跑完。
    先把标记写盘再起线程，页面轮询的行为就确定了。
    """
    with _state_lock:
        state = load_state()
        if _running_fresh(state):
            return False
        state['running'] = True
        state['started_at'] = _now()
        _save_state(state)
        return True


def abandon_running(error: str) -> dict:
    """线程没能启动、或批量在进入 try 前就炸了时，把 running 标记收回来。"""
    with _state_lock:
        state = load_state()
        state['running'] = False
        state['last_run'] = {
            'started_at': state.get('started_at'),
            'finished_at': _now(),
            'total': 0, 'ok': 0, 'skipped': 0, 'failed': 0, 'ms': 0,
            'error': str(error or '启动失败'),
        }
        _save_state(state)
    return {'ok': False, 'started': False, 'error': str(error or '启动失败')}


# --------------------------------------------------------------------------
# 正文 / 编译
# --------------------------------------------------------------------------
def doc_text(cat: str, doc_id: str, max_chars: int = MAX_TEXT) -> str:
    """按 chunk_idx 拼出条目原文（不含译文块），超上限截断。

    排除 kind='zh' 是必须的：译文是我们自己用模型写的，拿它当证据来源等于
    「模型验证模型」，而且 evidence 会变成中文意译，与原文对不上。
    """
    _, rows = store.doc_rows(doc_id, cat=cat or None)
    parts = []
    for r in rows:
        meta = store.meta_dict(r.get('meta'))
        if meta.get('kind') == 'zh':
            continue
        text = str(r.get('text') or '')
        if text:
            parts.append(text)
    joined = '\n\n'.join(parts)
    try:
        limit = max(1, int(max_chars))
    except (TypeError, ValueError):
        limit = MAX_TEXT
    return joined[:limit]


def _clean_points(raw_points, source_text: str) -> tuple[list[dict], int]:
    """过滤要点：evidence 在原文里找不到的直接丢，返回 (保留, 丢弃数)。"""
    norm_src = _norm(source_text)
    kept, dropped = [], 0
    for item in raw_points or []:
        if not isinstance(item, dict):
            dropped += 1
            continue
        text = str(item.get('text') or '').strip()
        evidence = str(item.get('evidence') or '').strip()
        if not text or len(evidence) < 4:
            dropped += 1
            continue
        if _norm(evidence) not in norm_src:
            dropped += 1
            continue
        kept.append({'text': text[:120], 'evidence': evidence[:200]})
        if len(kept) >= MAX_POINTS:
            break
    return kept, dropped


def _score(points: int, dropped: int) -> int:
    """简单质量分：证据命中率占 60 分，要点条数（6 条封顶）占 40 分。"""
    reported = points + dropped
    hit = (points / reported) if reported else 0.0
    count = min(points, 6) / 6.0
    return int(round(hit * 60 + count * 40))


def _doc_title(rows) -> str:
    return str((rows[0] or {}).get('title') or '').strip()


def compile_doc(cat: str | None, doc_id: str, force: bool = False) -> dict:
    """把一个外部条目编译成知识页，返回 ``{ok, id, kpage_path, ms, points, skipped}``。

    cat 允许传 None/''：详情页与批量都只有 doc_id，让这里自己去四个库找，
    比要求调用方记住库名可靠（传错库会静默编出空页）。
    """
    started = time.monotonic()
    doc_id = str(doc_id or '').strip()
    out = {'ok': False, 'id': '', 'doc_id': doc_id, 'cat': cat or '',
           'kpage_path': '', 'ms': 0, 'points': 0, 'dropped': 0, 'skipped': False}
    if not doc_id:
        out['error'] = '缺少 doc_id'
        return out

    real_cat, rows = store.doc_rows(doc_id, cat=cat or None)
    if not rows:
        out['error'] = '条目不存在'
        return out
    out['cat'] = real_cat
    text = doc_text(real_cat, doc_id)
    if not text.strip():
        out['error'] = '正文为空'
        return out
    content_hash = str(rows[0].get('content_hash') or '')
    pid = page_id(doc_id)
    path = kpage_path(doc_id)
    out['id'] = pid
    out['kpage_path'] = path

    prev = load_state()['items'].get(doc_id) or {}
    if (not force and prev.get('status') in ('ok', 'skipped')
            and prev.get('hash') == content_hash and os.path.exists(path)):
        old = ru.read_json(path, None)
        points = len((old or {}).get('points') or []) if isinstance(old, dict) else 0
        out.update(ok=True, skipped=True, points=points, ms=0)
        return out

    title = _doc_title(rows)
    try:
        data = chat_json(SYSTEM_PROMPT,
                         '文件标题：%s\n\n文件正文（可能截断）：\n%s' % (title, text))
    except RuntimeError as e:
        out['error'] = str(e)
        out['ms'] = int((time.monotonic() - started) * 1000)
        _mark_item(doc_id, 'failed', ms=out['ms'], hash_=content_hash,
                   error=out['error'], kpage_id=pid)
        return out

    raw_points = data.get('points')
    kept, dropped = _clean_points(raw_points if isinstance(raw_points, list) else [], text)
    page_title = str(data.get('title') or '').strip() or title
    summary = str(data.get('summary') or '').strip()
    if not summary:
        # 没摘要的知识页在站内列表里几乎不可用，按失败处理（不写半成品）
        out['error'] = 'LLM 未给出摘要'
        out['ms'] = int((time.monotonic() - started) * 1000)
        _mark_item(doc_id, 'failed', ms=out['ms'], hash_=content_hash,
                   error=out['error'], kpage_id=pid)
        return out
    if not kept:
        out['error'] = '要点证据全部不在原文中（已丢弃 %d 条），拒绝写入' % dropped
        out['ms'] = int((time.monotonic() - started) * 1000)
        _mark_item(doc_id, 'failed', ms=out['ms'], hash_=content_hash,
                   error=out['error'], kpage_id=pid)
        return out

    now = _now()
    page = {
        'id': pid,
        'title': page_title[:60],
        'summary': summary[:200],
        'points': kept,
        'tags': _str_list(data.get('tags'), 6),
        'category': category_name(real_cat),
        'source': str(rows[0].get('source_url') or ''),
        'source_name': title,
        'chars': len(text),
        'created': now,
        'quality': {'ok': True, 'score': _score(len(kept), dropped),
                    'issues': [], 'checked_at': now},
    }
    try:
        ru.write_json(path, page)
    except OSError as e:
        # 磁盘满/权限问题：不能让异常穿透到接口（会变成 500），如实报失败
        out['error'] = '写入知识页失败: %s' % e
        out['ms'] = int((time.monotonic() - started) * 1000)
        _mark_item(doc_id, 'failed', ms=out['ms'], hash_=content_hash,
                   error=out['error'], kpage_id=pid)
        return out
    ms = int((time.monotonic() - started) * 1000)
    _mark_item(doc_id, 'ok', ms=ms, hash_=content_hash, kpage_id=pid)
    out.update(ok=True, ms=ms, points=len(kept), dropped=dropped)
    return out


def delete_kpage(doc_id: str) -> dict:
    """删掉一个外部条目的知识页（删完可以重新编译）。"""
    doc_id = str(doc_id or '').strip()
    out = {'ok': False, 'id': doc_id, 'deleted': False}
    if not doc_id:
        out['error'] = '缺少 doc_id'
        return out
    path = kpage_path(doc_id)
    try:
        # 只允许删 KPAGE_DIR 里的文件：路径由 doc_id 拼出来，但入口是 HTTP，
        # 多一道越界检查不亏。
        safe = ru.ensure_under(path, _kpage_dir())
    except (ValueError, OSError):
        out['error'] = '路径越界'
        return out
    existed = os.path.isfile(safe)
    if existed:
        try:
            os.remove(safe)
        except OSError as e:
            out['error'] = '删除失败: %s' % e
            return out
    with _state_lock:
        state = load_state()
        state['items'].pop(doc_id, None)
        _save_state(state)
    out.update(ok=True, deleted=existed)
    return out


# --------------------------------------------------------------------------
# 批量
# --------------------------------------------------------------------------
def _rank(doc: dict, state: dict) -> int:
    """批量优先级：从未编译 > 上次失败 > 内容变了 > 已编译。

    这样「点一下 LLM 更新」总是先把最该编的编掉，而不是被一批已完成的条目
    占满 limit。
    """
    prev = (state.get('items') or {}).get(doc.get('id')) or {}
    if not prev:
        return 0
    if prev.get('status') == 'failed':
        return 1
    if prev.get('hash') != doc.get('content_hash'):
        return 2
    return 3


def batch(limit: int = 10, categories=None, force: bool = False,
          preclaimed: bool = False) -> dict:
    """批量编译，返回逐条结果汇总。

    running 标记的「检查 + 置位」在同一把锁里完成，避免两个请求同时通过检查
    各起一个批量（LLM 调用很贵，重复跑等于烧钱）。
    preclaimed=True 表示调用方（web_ext 的后台线程入口）已经用 claim_running()
    置过位——这样 POST 返回时前端立刻能读到「进行中」，不会出现「已开始但状态
    还是未运行」的空窗。
    """
    started = time.monotonic()
    try:
        limit = max(1, min(int(limit), 200))
    except (TypeError, ValueError):
        limit = 10
    cats = [c for c in (categories or list(cfg.CATEGORIES)) if c in cfg.CATEGORIES]
    if not cats:
        return {'ok': False, 'started': False, 'error': '没有可编译的库',
                'items': [], 'total': 0}

    if preclaimed:
        # 复核一次：拿到 running 的必须还是自己（防止两次 POST 都以为抢到了）
        if not load_state().get('running') and not claim_running():
            return {'ok': False, 'started': False, 'running': True,
                    'error': '批量编译已在运行', 'items': [], 'total': 0}
    elif not claim_running():
        return {'ok': False, 'started': False, 'running': True,
                'error': '批量编译已在运行', 'items': [], 'total': 0}

    results = []
    try:
        docs = [d for d in store.list_docs(limit=100000) if d.get('cat') in cats]
        state = load_state()
        targets = []
        for doc in docs:
            did = doc.get('id') or ''
            if not did:
                continue
            prev = (state.get('items') or {}).get(did) or {}
            if not force and (prev.get('status') in ('ok', 'skipped')
                              and prev.get('hash') == doc.get('content_hash')
                              and os.path.exists(kpage_path(did))):
                continue
            if str(doc.get('status') or '') == 'superseded':
                continue            # 被作废的版本不再编译（还在库里可追溯）
            targets.append(doc)
        targets.sort(key=lambda d: (_rank(d, state), d.get('ingested_at') or ''))
        todo = targets[:limit]

        for doc in todo:
            try:
                res = compile_doc(doc.get('cat'), doc.get('id'), force=force)
            except Exception as e:      # 单条炸了不能带走整批
                res = {'ok': False, 'doc_id': doc.get('id'), 'cat': doc.get('cat'),
                       'error': '%s: %s' % (type(e).__name__, e), 'ms': 0}
                try:
                    _mark_item(doc.get('id'), 'failed',
                               error=res['error'], hash_=doc.get('content_hash') or '')
                except Exception:
                    pass
            results.append({
                'doc_id': res.get('doc_id') or doc.get('id'),
                'cat': res.get('cat') or doc.get('cat'),
                'ok': bool(res.get('ok')),
                'skipped': bool(res.get('skipped')),
                'points': int(res.get('points') or 0),
                'ms': int(res.get('ms') or 0),
                'error': res.get('error') or '',
            })
    finally:
        summary = {
            'started_at': None,
            'finished_at': _now(),
            'total': len(results),
            'ok': sum(1 for r in results if r['ok'] and not r['skipped']),
            'skipped': sum(1 for r in results if r['skipped']),
            'failed': sum(1 for r in results if not r['ok']),
            'ms': int((time.monotonic() - started) * 1000),
        }
        with _state_lock:
            state = load_state()
            summary['started_at'] = state.get('started_at')
            state['running'] = False
            state['last_run'] = summary
            _save_state(state)

    return {'ok': True, 'started': True, 'running': False,
            'total': len(results), 'items': results,
            'summary': summary}


# --------------------------------------------------------------------------
# 汇总（页面轮询）
# --------------------------------------------------------------------------
def compiled_ids(docs) -> dict:
    """给文档列表标注「是否已编译」，hash 对不上就算没编译（内容变了要重编）。"""
    state = load_state()
    items = state.get('items') or {}
    out = {}
    for doc in docs or []:
        did = str(doc.get('id') or '')
        if not did:
            continue
        prev = items.get(did) or {}
        fresh = (prev.get('status') in ('ok', 'skipped')
                 and prev.get('hash') == doc.get('content_hash')
                 and os.path.exists(kpage_path(did)))
        out[did] = {'compiled': bool(fresh),
                    'kpage_id': prev.get('kpage_id') or ''}
    return out


def summary() -> dict:
    """状态 + 汇总：已编译 / 待编译 / 失败（页面工具条直接显示这三个数）。"""
    state = load_state()
    items = state.get('items') or {}
    compiled = pending = failed = 0
    for doc in store.list_docs(limit=100000):
        if str(doc.get('status') or '') == 'superseded':
            continue
        did = doc.get('id') or ''
        prev = items.get(did) or {}
        fresh = (prev.get('status') in ('ok', 'skipped')
                 and prev.get('hash') == doc.get('content_hash')
                 and os.path.exists(kpage_path(did)))
        if fresh:
            compiled += 1
        elif prev.get('status') == 'failed':
            failed += 1
        else:
            pending += 1
    return {
        'ok': True,
        'running': _running_fresh(state),
        'started_at': state.get('started_at'),
        'updated_at': state.get('updated_at'),
        'compiled': compiled,
        'pending': pending,
        'failed': failed,
        'total': compiled + pending + failed,
        'last_run': state.get('last_run'),
        'items': items,
    }
