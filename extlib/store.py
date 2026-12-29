#!/usr/bin/env python3
"""extlib.store — 外部采集库的两张独立表（ext_std / ext_lit）。

与私有库的关系：**同一个 LanceDB 库，不同的表**。只调用 wiki_engine 的
get_db / get_model / chunk_text，不碰 documents 表，也不改它的任何代码。

几个关键决定：
- 去重按「source_url + sha256(正文)」两个条件同时成立才算重复。只看 URL 会把
  同一标准的新版本当重复吞掉；只看哈希又会让同文不同源的转载反复入库。
- 版本按 std_no 管：同一标准号来了更新的实施日期，旧行统一置
  status='superseded'，新行 'current'。superseded 行仍然留在库里（可追溯），
  但 search() 默认不外露；更早的版本进 'pending'，交人工决定要不要作废现版。
- 文献没有标准号，按 source_url 覆盖：草稿/勘误再版时旧块直接删掉，
  避免同一篇论文出现两个「当前版本」。
- 每个块一行，文档级 id 由 source_url+content_hash 派生，所有块共用；
  delete_doc 按 id 一次删干净。
- 外文条目的中文译述不另开表、不加列：译文作为「额外切片」追加到同一 doc_id，
   块的 meta 里标 kind='zh'。这样中文提问能命中英文库，原文一行不动，
   LanceDB 表结构也不用迁移（加列要重建表，风险远大于收益）。
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import rag_utils as ru
import wiki_engine as wiki
import extlib.config as cfg

# 落表字段与契约逐字对齐，顺序也照契约排：便于对拍与导出
FIELDS = ['id', 'cat', 'title', 'std_no', 'publisher', 'source_url', 'source_name',
          'pub_date', 'impl_date', 'version', 'status', 'chunk_idx', 'chunk_total',
          'text', 'vector', 'content_hash', 'ingested_at', 'meta']

STATUSES = ('current', 'superseded', 'pending')

# 文档级列表/统计只需要这些列（不拉 vector/text，十几万块时省内存）
DOC_COLUMNS = ['id', 'cat', 'title', 'std_no', 'publisher', 'source_url', 'source_name',
               'pub_date', 'impl_date', 'version', 'status', 'chunk_total', 'ingested_at',
               'content_hash', 'meta']

# 详情/编译只需要文本和元信息，不需要 1024 维向量（一篇几十块时差别很明显）
TEXT_COLUMNS = [c for c in FIELDS if c != 'vector']


# --------------------------------------------------------------------------
# 基础工具
# --------------------------------------------------------------------------
def _now() -> str:
    return datetime.now().isoformat(timespec='seconds')


def _q(value) -> str:
    """LanceDB where 子句的字符串字面量（复用仓库统一的转义）。"""
    return ru.sql_quote(value)


def _lock_path() -> str:
    """写锁放在 EXT_DIR 下：测试改 EXT_DIR 即自动隔离，不会锁到正式库。"""
    return os.path.join(cfg.EXT_DIR, '.extlib.write.lock')


def _table_name(cat: str) -> str:
    if cat not in cfg.CATEGORIES:
        raise ValueError(f'未知分类: {cat}，可选 {list(cfg.CATEGORIES)}')
    return cfg.CATEGORIES[cat]['table']


def _open(cat: str):
    """打开分类表；表还不存在返回 None（首次入库时才建表）。"""
    db = wiki.get_db()
    name = _table_name(cat)
    return db.open_table(name) if name in db.table_names() else None


def _py_filter(rows, where):
    """pandas 回退路径下的极简过滤：只覆盖本模块自己生成的几种 where。

    正常路径走 LanceDB 下推；这里只在 `.where()` 不可用（老版本/异常）时兜底，
    支持 `col = 'v'` 和 `(col = 'v') OR (col = 'v')` 两种写法，够本模块用。
    """
    if not where:
        return rows
    import re as _re
    clauses = _re.split(r'\s+OR\s+', where, flags=_re.I)
    conds = []
    for c in clauses:
        m = _re.search(r"([A-Za-z_][\w]*)\s*=\s*'((?:[^']|'')*)'", c)
        if m:
            conds.append((m.group(1), m.group(2).replace("''", "'")))
    if not conds:
        return rows
    out = []
    for r in rows:
        if any(str(r.get(col)) == val for col, val in conds):
            out.append(r)
    return out


def _scan(tbl, where=None, columns=None, limit=None):
    """扫表（可下推 where / 选列）。

    为什么不用 to_pandas()：整表带 1024 维向量，几十万块时一次几百 MB；
    `search().select().limit(None).to_arrow()` 只读需要的列（wiki_engine 同款做法）。
    """
    try:
        q = tbl.search()
        if where:
            q = q.where(where)
        if columns:
            q = q.select([c for c in columns])
        q = q.limit(limit) if limit is not None else q.limit(None)
        return q.to_arrow().to_pylist()
    except Exception as e:
        ru.log.warning('extlib 扫表失败，回退 pandas: %s', e)
        df = tbl.to_pandas()
        if columns:
            df = df[[c for c in columns if c in df.columns]]
        rows = df.to_dict('records')
        rows = _py_filter(rows, where)
        return rows[:limit] if limit is not None else rows


def _sha256(text: str) -> str:
    return hashlib.sha256((text or '').encode('utf-8')).hexdigest()


def _doc_id(source_url: str, content_hash: str) -> str:
    """文档级 id：同一 URL 同一内容永远得到同一个 id，方便增量与去重。"""
    return hashlib.md5(f'{source_url}|{content_hash}'.encode('utf-8')).hexdigest()[:16]


def _vec_list(v):
    return v.tolist() if hasattr(v, 'tolist') else list(v)


def _meta_dict(value) -> dict:
    """meta 列是「每行一份 JSON 字符串」，读出来统一成 dict，坏数据当空。"""
    if isinstance(value, dict):
        return dict(value)
    if not value:
        return {}
    try:
        data = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


# 公开别名：extlib 内部其他模块（kpage 等）也要按 kind 区分原文块/译文块
meta_dict = _meta_dict


# --------------------------------------------------------------------------
# 状态改写（update 优先，失败再走「读出-删除-回写」）
# --------------------------------------------------------------------------
def _rewrite_status(tbl, doc_id: str, status: str) -> int:
    """update 不可用时的兜底：整篇读出、删掉、改状态后写回（含向量）。"""
    rows = _scan(tbl, where=f"id = {_q(doc_id)}")
    if not rows:
        return 0
    tbl.delete(f"id = {_q(doc_id)}")
    for r in rows:
        r['status'] = status
    tbl.add(rows)
    return len(rows)


def _set_status_id(tbl, doc_id: str, status: str) -> int:
    """改一篇文档所有块的 status，返回影响块数。"""
    n = len(_scan(tbl, where=f"id = {_q(doc_id)}", columns=['id']))
    if n == 0:
        return 0
    try:
        tbl.update(where=f"id = {_q(doc_id)}", values={'status': status})
    except Exception as e:
        ru.log.warning('extlib update 失败，回退重写 %s: %s', doc_id, e)
        _rewrite_status(tbl, doc_id, status)
    return n


# --------------------------------------------------------------------------
# 入库
# --------------------------------------------------------------------------
def _existing_ids(tbl, where, columns=('id',)) -> list:
    return _scan(tbl, where=where, columns=list(columns))


def is_ingested(cat: str, source_url: str, text: str) -> bool:
    """增量判断：同 URL 且同正文哈希已入库 → True（采集器据此记 skipped）。"""
    if cat not in cfg.CATEGORIES or not source_url:
        return False
    tbl = _open(cat)
    if tbl is None:
        return False
    h = _sha256(text)
    rows = _scan(tbl, where=f"source_url = {_q(source_url)}",
                 columns=['id', 'content_hash'])
    return any((r.get('content_hash') or '') == h for r in rows)


def ingest_doc(cat: str, *,
               title: str, source_url: str, publisher: str, text: str,
               std_no: str = '', pub_date: str = '', impl_date: str = '',
               doc_type: str = 'pdf', version: str = '', source_name: str = '',
               meta: dict | None = None) -> dict:
    """入库一篇（切成多个块），返回契约结构。

    处理顺序刻意分成「锁外快速去重 → 编码 → 锁内复核+写」：
    编码一次要几百毫秒，重复文档不该白算；但真正写入必须在锁内复核一次，
    否则两轮采集并发时会各写一份。
    """
    out = {'ok': False, 'id': '', 'chunks': 0, 'duplicate': False, 'superseded': []}
    if cat not in cfg.CATEGORIES:
        out['error'] = f'未知分类: {cat}'
        return out
    text = (text or '').strip()
    if not text:
        out['error'] = '正文为空，丢弃'
        return out
    title = (title or '').strip()
    source_url = str(source_url or '').strip()
    content_hash = _sha256(text)
    doc_id = _doc_id(source_url, content_hash)
    meta_json = json.dumps(meta or {}, ensure_ascii=False)

    # 1) 锁外快速去重（同 URL 同内容直接返回，省掉一次向量编码）
    tbl = _open(cat)
    if tbl is not None and source_url:
        dup = [r for r in _scan(tbl, where=f"source_url = {_q(source_url)}",
                               columns=['id', 'content_hash'])
               if (r.get('content_hash') or '') == content_hash]
        if dup:
            return {'ok': True, 'id': dup[0]['id'], 'chunks': len(dup),
                    'duplicate': True, 'superseded': []}

    # 2) 切块 + 编码（与 wiki_engine.ingest 的调用方式一致）
    chunks = wiki.chunk_text(text)
    if not chunks:
        out['error'] = '切块结果为空，丢弃'
        return out
    model = wiki.get_model()
    vecs = model.encode(chunks, show_progress_bar=False)
    now = _now()
    status = 'current'
    superseded_ids: list[str] = []

    with ru.FileLock(_lock_path(), timeout=180):
        tbl = _open(cat)

        # 3) 锁内复核：并发时别写第二份
        if tbl is not None and source_url:
            dup = [r for r in _scan(tbl, where=f"source_url = {_q(source_url)}",
                                   columns=['id', 'content_hash'])
                   if (r.get('content_hash') or '') == content_hash]
            if dup:
                return {'ok': True, 'id': dup[0]['id'], 'chunks': len(dup),
                        'duplicate': True, 'superseded': []}

        # 4) 版本管理
        if tbl is not None and std_no:
            rows = _scan(tbl, where=f"std_no = {_q(std_no)}",
                         columns=['id', 'impl_date', 'status'])
            olds = {r.get('id') for r in rows
                    if r.get('id') and r.get('id') != doc_id
                    and r.get('status') in ('current', 'pending')}
            if olds:
                old_max = max(((r.get('impl_date') or '') for r in rows
                               if r.get('id') in olds), default='')
                if impl_date and old_max and str(impl_date) < str(old_max):
                    # 旧版本回流（例如补档）：不作废现版，先挂 pending 等人工确认
                    status = 'pending'
                else:
                    # 新版（或同日期修订版）：先作废旧版，再写新版，
                    # 保证任何时刻同一 std_no 只有一个 current
                    for oid in sorted(olds):
                        _set_status_id(tbl, oid, 'superseded')
                        superseded_ids.append(oid)
        elif tbl is not None and not std_no and source_url:
            # 文献/无编号文档按 source_url 覆盖：旧块直接删掉（不做版本堆叠）
            olds = _scan(tbl, where=f"source_url = {_q(source_url)}", columns=['id'])
            for oid in sorted({r.get('id') for r in olds if r.get('id')} - {doc_id}):
                try:
                    tbl.delete(f"id = {_q(oid)}")
                except Exception as e:
                    ru.log.warning('extlib 覆盖旧文献失败 %s: %s', oid, e)

        # 5) 组行写入
        rows = []
        for i, (chunk, vec) in enumerate(zip(chunks, vecs)):
            rows.append({
                'id': doc_id,
                'cat': cat,
                'title': title,
                'std_no': std_no or '',
                'publisher': publisher or '',
                'source_url': source_url,
                'source_name': source_name or '',
                'pub_date': pub_date or '',
                'impl_date': impl_date or '',
                'version': version or '',
                'status': status,
                'chunk_idx': i,
                'chunk_total': len(chunks),
                'text': chunk,
                'vector': _vec_list(vec),
                'content_hash': content_hash,
                'ingested_at': now,
                'meta': meta_json,
            })
        if tbl is None:
            wiki.get_db().create_table(_table_name(cat), data=rows)
        else:
            tbl.add(rows)

    out.update(ok=True, id=doc_id, chunks=len(rows), superseded=superseded_ids)
    return out


# --------------------------------------------------------------------------
# 追加切片 / 文档级 meta（外文译述用）
# --------------------------------------------------------------------------
def doc_rows(doc_id: str, cat: str | None = None, with_vector: bool = False):
    """按 doc_id 取回全部块，返回 ``(cat, rows)``，rows 按 chunk_idx 升序。

    为什么给一个「只认 id」的入口：前端详情页、知识页编译、补译接口手里只有
    doc_id（分库是后端的实现细节），让调用方再记库名迟早会传错库。
    """
    doc_id = str(doc_id or '').strip()
    if not doc_id:
        return None, []
    if cat and cat not in cfg.CATEGORIES:
        return None, []
    cats = [cat] if cat else list(cfg.CATEGORIES)
    columns = None if with_vector else TEXT_COLUMNS
    for c in cats:
        tbl = _open(c)
        if tbl is None:
            continue
        rows = _scan(tbl, where=f"id = {_q(doc_id)}", columns=columns)
        if rows:
            rows.sort(key=lambda r: int(r.get('chunk_idx') or 0))
            return c, rows
    return None, []


def _set_chunk_total(tbl, doc_id: str, total: int) -> int:
    """把一篇文档所有块的 chunk_total 改成真实总块数。

    chunk_total 是「这篇一共几块」的文档级口径，追加译文块后必须同步，
    否则页面上的块数与 anchor(#chunk=n) 都对不上。
    """
    try:
        tbl.update(where=f"id = {_q(doc_id)}", values={'chunk_total': int(total)})
        return int(total)
    except Exception as e:
        ru.log.warning('extlib 更新 chunk_total 失败，回退重写 %s: %s', doc_id, e)
        rows = _scan(tbl, where=f"id = {_q(doc_id)}")
        if not rows:
            return 0
        tbl.delete(f"id = {_q(doc_id)}")
        for r in rows:
            r['chunk_total'] = int(total)
        tbl.add(rows)
        return int(total)


def add_chunks(cat: str, doc_id: str, chunks, meta_patch: dict | None = None) -> dict:
    """给已有条目追加切片（中文译述等），返回 ``{ok, id, added, chunk_total}``。

    几个刻意的取舍：
    - 不新增列：LanceDB 表结构在 create_table 时固定，加列要迁移；额外信息一律
      并进 meta（每行一份 JSON），前端与检索按需解析。
    - 带 ``kind`` 的追加是「替换」而不是「再堆一份」：同一篇重译时先剔掉上次的
      同 kind 块再写，避免同一译文堆积多份、检索时同一段话反复命中。替换只重建
      这一篇的行，代价可接受。
    - chunk_idx 接着剩下的最大下标往后排，chunk_total 更新为真实总块数。
    """
    out = {'ok': False, 'id': str(doc_id or ''), 'added': 0, 'chunk_total': 0}
    if cat not in cfg.CATEGORIES:
        out['error'] = f'未知分类: {cat}'
        return out
    texts = [str(t).strip() for t in (chunks or []) if str(t or '').strip()]
    if not texts:
        out['error'] = '追加内容为空'
        return out
    doc_id = str(doc_id or '').strip()
    if not doc_id:
        out['error'] = '缺少 doc_id'
        return out
    patch = dict(meta_patch or {})
    kind = str(patch.get('kind') or '')

    with ru.FileLock(_lock_path(), timeout=120):
        tbl = _open(cat)
        if tbl is None:
            out['error'] = '条目不存在'
            return out
        _, rows = doc_rows(doc_id, cat=cat, with_vector=True)
        if not rows:
            out['error'] = '条目不存在'
            return out

        keep = [r for r in rows
                if not (kind and _meta_dict(r.get('meta')).get('kind') == kind)]
        replaced = len(keep) != len(rows)
        start = max((int(r.get('chunk_idx') or 0) for r in keep), default=-1) + 1

        parts: list[str] = []
        for text in texts:
            parts.extend(wiki.chunk_text(text))
        if not parts:
            out['error'] = '切块结果为空'
            return out
        vecs = wiki.get_model().encode(parts, show_progress_bar=False)
        total = len(keep) + len(parts)

        # 文档级字段从「原文块」取，避免拿译文块/全文块当模板
        base = next((r for r in rows
                     if _meta_dict(r.get('meta')).get('kind')
                     not in ('zh', 'zh_full', 'full')), rows[0])
        now = _now()
        new_rows = []
        for i, (chunk, vec) in enumerate(zip(parts, vecs)):
            meta = _meta_dict(base.get('meta'))
            meta.update(patch)
            new_rows.append({
                'id': doc_id,
                'cat': cat,
                'title': base.get('title') or '',
                'std_no': base.get('std_no') or '',
                'publisher': base.get('publisher') or '',
                'source_url': base.get('source_url') or '',
                'source_name': base.get('source_name') or '',
                'pub_date': base.get('pub_date') or '',
                'impl_date': base.get('impl_date') or '',
                'version': base.get('version') or '',
                'status': base.get('status') or 'current',
                'chunk_idx': start + i,
                'chunk_total': total,
                'text': chunk,
                'vector': _vec_list(vec),
                'content_hash': base.get('content_hash') or '',
                'ingested_at': now,
                'meta': json.dumps(meta, ensure_ascii=False),
            })

        if replaced:
            tbl.delete(f"id = {_q(doc_id)}")
            for r in keep:
                r['chunk_total'] = total
            tbl.add(keep + new_rows)
        else:
            tbl.add(new_rows)
            _set_chunk_total(tbl, doc_id, total)

    out.update(ok=True, added=len(new_rows), chunk_total=total)
    return out


def patch_meta(cat: str, doc_id: str, patch: dict) -> dict:
    """把文档级标记（lang / zh_error / zh_at）并进这篇文档的 meta。

    逐行合并自己那份 meta 而不是「一份 JSON 覆盖全篇」：译文块的 meta 里带着
    kind 与中文内容，覆盖式写入会把它们抹掉。只有合并后每行结果都一样时
    才走一次 update（快），否则整篇重建（正确优先）。
    """
    patch = dict(patch or {})
    if not patch:
        return {'ok': False, 'id': str(doc_id or ''), 'updated': 0,
                'error': '没有要写入的字段'}
    if cat not in cfg.CATEGORIES:
        return {'ok': False, 'id': str(doc_id or ''), 'updated': 0,
                'error': f'未知分类: {cat}'}
    doc_id = str(doc_id or '').strip()
    if not doc_id:
        return {'ok': False, 'id': '', 'updated': 0, 'error': '缺少 doc_id'}

    with ru.FileLock(_lock_path(), timeout=120):
        tbl = _open(cat)
        if tbl is None:
            return {'ok': False, 'id': doc_id, 'updated': 0, 'error': '条目不存在'}
        _, rows = doc_rows(doc_id, cat=cat, with_vector=True)
        if not rows:
            return {'ok': False, 'id': doc_id, 'updated': 0, 'error': '条目不存在'}
        metas = []
        for r in rows:
            meta = _meta_dict(r.get('meta'))
            meta.update(patch)
            metas.append(json.dumps(meta, ensure_ascii=False))
        # 各行 meta 相同（大多数情况）只需一次 update；不同（已有译文块）才整篇重建
        if len(set(metas)) == 1:
            try:
                tbl.update(where=f"id = {_q(doc_id)}", values={'meta': metas[0]})
            except Exception as e:
                ru.log.warning('extlib 更新 meta 失败，回退重写 %s: %s', doc_id, e)
                tbl.delete(f"id = {_q(doc_id)}")
                for r, m in zip(rows, metas):
                    r['meta'] = m
                tbl.add(rows)
        else:
            tbl.delete(f"id = {_q(doc_id)}")
            for r, m in zip(rows, metas):
                r['meta'] = m
            tbl.add(rows)
    return {'ok': True, 'id': doc_id, 'updated': len(rows)}


def doc_detail(doc_id: str, cat: str | None = None) -> dict:
    """条目详情：元信息 + 原文切片 + 中文译述（没有译述时 zh 为 None）。"""
    out = {'ok': False, 'id': str(doc_id or ''), 'doc': None,
           'original': [], 'zh': None}
    real_cat, rows = doc_rows(doc_id, cat=cat)
    if not rows:
        out['error'] = '条目不存在'
        return out
    original, zh = [], None
    base = rows[0]
    for r in rows:
        meta = _meta_dict(r.get('meta'))
        if meta.get('kind') == 'zh':
            if zh is None and isinstance(meta.get('zh'), dict):
                zh = meta['zh']
            continue
        # 中文全文（zh_full）单独走 /api/extlib/fulltext；英文全文（full）也在
        # fulltext/<doc_id>.json 里按段保存，不混进这里的「摘要原文」。
        if meta.get('kind') in ('zh_full', 'full'):
            continue
        original.append({'chunk_idx': int(r.get('chunk_idx') or 0),
                         'text': r.get('text') or ''})
    base_meta = _meta_dict(base.get('meta'))
    doc = {
        'id': base.get('id') or doc_id,
        'cat': real_cat,
        'title': base.get('title') or '',
        'std_no': base.get('std_no') or '',
        'publisher': base.get('publisher') or '',
        'source_url': base.get('source_url') or '',
        'source_name': base.get('source_name') or '',
        'pub_date': base.get('pub_date') or '',
        'impl_date': base.get('impl_date') or '',
        'version': base.get('version') or '',
        'status': base.get('status') or '',
        'chunk_total': int(base.get('chunk_total') or len(rows)),
        'ingested_at': base.get('ingested_at') or '',
        'content_hash': base.get('content_hash') or '',
        'lang': 'en' if (zh or base_meta.get('lang') == 'en'
                         or base_meta.get('zh_error')) else '',
        'zh_error': base_meta.get('zh_error') or '',
        'chars': sum(len(o['text']) for o in original),
    }
    out.update(ok=True, doc=doc, original=original, zh=zh)
    return out


# --------------------------------------------------------------------------
# 检索
# --------------------------------------------------------------------------
def _status_where(include_superseded=False):
    """默认只外露 current / pending；superseded 留在库里但不参与检索。"""
    if include_superseded:
        return None
    return "(status = 'current') OR (status = 'pending')"


def search(cat: str, query: str, top_k: int = 8,
           include_superseded: bool = False) -> list[dict]:
    """向量检索一个外部库，返回契约字段（anchor 形如 #chunk=3）。"""
    if cat not in cfg.CATEGORIES:
        return []
    if not isinstance(query, str) or not query.strip():
        return []
    top_k = max(1, min(int(top_k), 100))
    tbl = _open(cat)
    if tbl is None:
        return []
    model = wiki.get_model()
    qv = model.encode([query], show_progress_bar=False)[0]
    vec = _vec_list(qv)
    where = _status_where(include_superseded)

    try:
        q = tbl.search(vec)
        try:
            q = q.metric('cosine')      # 与编码器的归一化向量配套，score=1-distance
        except Exception:
            pass
        if where:
            q = q.where(where)
        rows = q.limit(top_k).to_list()
    except Exception as e:
        # where 语法在这个 LanceDB 版本上不认识时，退化成「多取后自己过滤」
        ru.log.warning('extlib 检索条件失败，退化为后置过滤 %s: %s', cat, e)
        try:
            rows = tbl.search(vec).metric('cosine').limit(top_k * 4).to_list()
        except Exception as e2:
            ru.log.warning('extlib 检索失败 %s: %s', cat, e2)
            return []
        if where:
            rows = [r for r in rows if r.get('status') in ('current', 'pending')]
        rows = rows[:top_k]

    out = []
    for r in rows:
        distance = float(r.get('_distance') or 0.0)
        out.append({
            'lib': cat,
            'title': r.get('title') or '',
            'std_no': r.get('std_no') or '',
            'publisher': r.get('publisher') or '',
            'source_url': r.get('source_url') or '',
            'source_name': r.get('source_name') or '',
            'impl_date': r.get('impl_date') or '',
            'status': r.get('status') or '',
            'text': r.get('text') or '',
            'anchor': '#chunk=%d' % int(r.get('chunk_idx') or 0),
            'score': round(1.0 - distance, 4),
            'id': r.get('id') or '',
            # meta 解析成 dict 再外露：调用方（问答/页面）要按 kind 区分
            # 「原文块」和「中文译述块」，字符串形式的 JSON 每次都得自己再解一遍。
            'meta': _meta_dict(r.get('meta')),
        })
    return out


# --------------------------------------------------------------------------
# 文档级操作
# --------------------------------------------------------------------------
def list_docs(cat: str | None = None, status: str | None = None,
              limit: int = 200) -> list[dict]:
    """按文档（不是按块）列出去重后的条目，最新入库的在前。"""
    cats = [cat] if cat else list(cfg.CATEGORIES)
    docs: dict[str, dict] = {}
    for c in cats:
        if c not in cfg.CATEGORIES:
            continue
        tbl = _open(c)
        if tbl is None:
            continue
        where = f"status = {_q(status)}" if status else None
        for r in _scan(tbl, where=where, columns=DOC_COLUMNS):
            did = r.get('id')
            if not did:
                continue
            node = docs.get(did)
            if node is None:
                docs[did] = {
                    'id': did,
                    'cat': c,
                    'title': r.get('title') or '',
                    'std_no': r.get('std_no') or '',
                    'publisher': r.get('publisher') or '',
                    'source_url': r.get('source_url') or '',
                    'source_name': r.get('source_name') or '',
                    'pub_date': r.get('pub_date') or '',
                    'impl_date': r.get('impl_date') or '',
                    'version': r.get('version') or '',
                    'status': r.get('status') or 'current',
                    'chunk_total': int(r.get('chunk_total') or 0),
                    'chunks': 1,
                    'ingested_at': r.get('ingested_at') or '',
                    'content_hash': r.get('content_hash') or '',
                    'lang': '',
                    'has_zh': False,
                    'zh_title': '',
                    'has_fulltext': False,
                }
                node = docs[did]
            else:
                node['chunks'] += 1

            # lang / has_zh 从每行 meta 累积：原文块可能只有 lang，
            # 译文块才有 kind='zh'（摘要译述）/ kind='zh_full'（全文译文）与
            # 中文标题，两者都得看一遍才能判准。
            meta = _meta_dict(r.get('meta'))
            if meta.get('kind') in ('zh', 'zh_full'):
                node['has_zh'] = True
                zh = meta.get('zh')
                if isinstance(zh, dict) and zh.get('zh_title'):
                    node['zh_title'] = str(zh.get('zh_title') or '')
                elif meta.get('zh_title'):
                    node['zh_title'] = str(meta.get('zh_title') or '')
            if meta.get('fulltext_at'):
                node['has_fulltext'] = True
            if meta.get('lang') == 'en' or node['has_zh']:
                node['lang'] = 'en'
    out = list(docs.values())
    out.sort(key=lambda d: (d.get('ingested_at') or '', d.get('id') or ''), reverse=True)
    return out[:max(1, int(limit))]


def delete_doc(doc_id: str) -> dict:
    """删掉一篇文档的所有块（审核页「不满意一键删」，删完不再被检索）。"""
    doc_id = str(doc_id or '').strip()
    if not doc_id:
        return {'ok': False, 'id': '', 'deleted': 0, 'error': '缺少 id'}
    deleted = 0
    with ru.FileLock(_lock_path(), timeout=120):
        for c in cfg.CATEGORIES:
            tbl = _open(c)
            if tbl is None:
                continue
            n = len(_scan(tbl, where=f"id = {_q(doc_id)}", columns=['id']))
            if not n:
                continue
            try:
                tbl.delete(f"id = {_q(doc_id)}")
                deleted += n
            except Exception as e:
                ru.log.warning('extlib 删除失败 %s: %s', doc_id, e)
    return {'ok': deleted > 0, 'id': doc_id, 'deleted': deleted}


def set_status(doc_id: str, status: str) -> dict:
    """改一篇文档的状态（审核通过 pending→current，或手动作废）。"""
    doc_id = str(doc_id or '').strip()
    if status not in STATUSES:
        return {'ok': False, 'id': doc_id, 'status': status, 'updated': 0,
                'error': f'非法状态: {status}，可选 {list(STATUSES)}'}
    if not doc_id:
        return {'ok': False, 'id': '', 'status': status, 'updated': 0,
                'error': '缺少 id'}
    updated = 0
    with ru.FileLock(_lock_path(), timeout=120):
        for c in cfg.CATEGORIES:
            tbl = _open(c)
            if tbl is None:
                continue
            n = _set_status_id(tbl, doc_id, status)
            if n:
                updated += n
    return {'ok': updated > 0, 'id': doc_id, 'status': status, 'updated': updated}


def stats() -> dict:
    """两个库的规模统计（文档数/块数/各状态文档数）。"""
    out = {}
    for c in cfg.CATEGORIES:
        tbl = _open(c)
        if tbl is None:
            out[c] = {'docs': 0, 'chunks': 0, 'current': 0, 'superseded': 0, 'pending': 0}
            continue
        rows = _scan(tbl, columns=['id', 'status'])
        doc_status: dict[str, str] = {}
        for r in rows:
            did = r.get('id')
            if did and did not in doc_status:
                doc_status[did] = r.get('status') or 'current'
        out[c] = {
            'docs': len(doc_status),
            'chunks': len(rows),
            'current': sum(1 for v in doc_status.values() if v == 'current'),
            'superseded': sum(1 for v in doc_status.values() if v == 'superseded'),
            'pending': sum(1 for v in doc_status.values() if v == 'pending'),
        }
    return out
