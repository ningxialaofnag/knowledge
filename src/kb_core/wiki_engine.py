# 由 scripts/extract_kb_core.py 从 rag-stack/wiki_engine.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""memory-wiki 知识库引擎 - LanceDB + BGE嵌入

并发写保护: 所有 ingest/delete 走跨进程文件锁; JSON/版本文件原子写。
"""
import hashlib
import json
import os
import re
import sys
import threading
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kb_core import config
from kb_core import rag_utils as ru

_model = None
_model_lock = threading.Lock()
_local = threading.local()
_stats_cache = {}
_stats_lock = threading.Lock()
_stats_compute_lock = threading.Lock()
STATS_TTL = 15.0

VERSION_FILE = os.path.join(config.KB_DATA_ROOT, '.ingest_version')
WRITE_LOCK = os.path.join(config.KB_DATA_ROOT, '.lancedb.write.lock')


def get_model():
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                # 查询编码器：默认用 ONNX（可与入库同一设备，见 embed_onnx.DEVICE）。
                # torch/SentenceTransformer 只在本机没有 ONNX 模型或初始化失败时兜底。
                # 实测（i3-N305）：同一段文本 ONNX-CPU 与 ST 的余弦为 1.0000000，
                # ONNX-iGPU 与 ST 为 0.9999950（差 5e-6，检索排序无可见差异）。
                # 默认 torch：ONNX 查询编码器本身不省内存（tokenizer 仍要 ST+torch），
                # 只有配上 iGPU 才有提速，而 GPU 会话会让常驻进程多占 300~600MB。
                # 要试可设 RAG_QUERY_ENCODER=onnx。
                backend = (os.environ.get('RAG_QUERY_ENCODER') or 'torch').strip().lower()
                if backend != 'torch':
                    try:
                        from kb_core.embedding import OnnxEncoder
                        _model = OnnxEncoder(config.KB_MODEL_PATH, config.KB_ONNX_MODEL_PATH,
                                             threads=2)
                        ru.log.info('查询编码器: ONNX (device=%s)', os.environ.get(
                            'RAG_EMBED_DEVICE', 'cpu'))
                        return _model
                    except Exception as e:      # noqa: BLE001
                        ru.log.warning('ONNX 查询编码器不可用，回退 torch: %s', e)
                try:
                    from sentence_transformers import SentenceTransformer
                except Exception as e:      # noqa: BLE001
                    # 没装 torch 的机器（macOS 桌面版）没有 ST 可回退，
                    # ONNX 是唯一路径；这里再试一次以免把「缺依赖」报成「模型坏了」。
                    ru.log.warning('没有 sentence-transformers，改用 ONNX 查询编码器: %s', e)
                    from kb_core.embedding import OnnxEncoder
                    _model = OnnxEncoder(config.KB_MODEL_PATH, config.KB_ONNX_MODEL_PATH,
                                         threads=2)
                    return _model
                _model = SentenceTransformer(config.KB_MODEL_PATH, device='cpu')

    return _model


def get_db():
    """每线程复用 LanceDB 连接, 避免每次请求重复建立连接。"""
    db = getattr(_local, 'db', None)
    if db is None:
        import lancedb
        os.makedirs(config.KB_DB_DIR, exist_ok=True)
        db = lancedb.connect(config.KB_DB_DIR)
        _local.db = db
    return db


def _split_long(p, max_len, overlap):
    """切超长段落：优先切在换行/句号处，别把一个表格行切成两半。

    实测（2020年网络安全和信息化项目汇总表）：表格被拉平成一整段后按字符盲切，
    「北仑公司 | 1806.6 | 1741.8」被从中间切开，检索到半行数字，答不准。
    """
    out, i, n = [], 0, len(p)
    while i < n:
        end = min(i + max_len, n)
        if end < n:
            # 在窗口内往回找最近的换行；没有换行再找句号；都没有才硬切
            nl = p.rfind('\n', i + max(1, max_len // 3), end)
            if nl > i:
                end = nl
            else:
                dot = max(p.rfind('。', i + max(1, max_len // 3), end),
                          p.rfind('；', i + max(1, max_len // 3), end))
                if dot > i:
                    end = dot + 1
        seg = p[i:end]
        if seg.strip():
            out.append(seg.strip())
        if end >= n:
            break
        i = max(end - overlap, i + 1)
    return out or [(p or '')[:max_len]]


def chunk_text(text, max_len=600, overlap=80):
    """按段落分块，保留语义边界"""
    paras = [p.strip() for p in re.split(r'\n\s*\n', text or '') if p.strip()]
    chunks, cur = [], ''
    for p in paras:
        if len(cur) + len(p) <= max_len:
            cur = (cur + '\n\n' + p).strip()
        else:
            if cur:
                chunks.append(cur)
            if len(p) <= max_len:
                cur = p
            else:
                chunks.extend(_split_long(p, max_len, overlap))
                cur = ''
    if cur:
        chunks.append(cur)
    return chunks or [(text or '')[:max_len]]


def make_id(source, idx):
    return hashlib.md5(f"{source}#{idx}".encode()).hexdigest()[:16]


def table_name():
    return 'documents'


def bump_version():
    """通知其他进程 BM25/统计缓存已失效。"""
    try:
        ru.write_text(VERSION_FILE, str(time.time_ns()))
    except OSError as e:
        ru.log.warning('写版本文件失败: %s', e)


def get_version():
    try:
        with open(VERSION_FILE, 'r', encoding='utf-8') as f:
            return f.read().strip()
    except OSError:
        return ''


def ingest(text, source, doc_type='md', meta=None):
    """入库单篇文档(同名覆盖, 整体加锁)。"""
    source = str(source)
    # 原文路径存「相对 BASE」而不是绝对路径：整个目录搬走、或者装到别人机器上，
    # 这条路径仍然成立。读取时由 _abs_meta() 还原成绝对路径，前端无感。
    if meta and isinstance(meta.get('original'), str):
        meta = dict(meta, original=config.to_rel(meta['original']))
    model = get_model()
    now = datetime.now().isoformat()
    chunks = chunk_text(text)
    vecs = model.encode(chunks, show_progress_bar=False)
    rows = [{
        'id': make_id(source, i),
        'source': source,
        'doc_type': doc_type,
        'chunk_idx': i,
        'chunk_total': len(chunks),
        'text': c,
        'vector': v.tolist(),
        'ingested_at': now,
        'meta': json.dumps(meta or {}, ensure_ascii=False),
    } for i, (c, v) in enumerate(zip(chunks, vecs))]

    with ru.FileLock(WRITE_LOCK, timeout=180):
        db = get_db()
        if table_name() in db.table_names():
            tbl = db.open_table(table_name())
            try:
                tbl.delete(f"source = {ru.sql_quote(source)}")
            except Exception as e:
                ru.log.warning('删除旧版本失败 %s: %s', source, e)
            tbl.add(rows)
        else:
            db.create_table(table_name(), data=rows)
    bump_version()
    _invalidate_stats()
    return {'source': source, 'chunks': len(rows), 'chars': len(text), 'ingested_at': now}


def delete_source(source):
    """删除某个来源的全部块(带锁)。"""
    with ru.FileLock(WRITE_LOCK, timeout=180):
        db = get_db()
        if table_name() not in db.table_names():
            return 0
        tbl = db.open_table(table_name())
        tbl.delete(f"source = {ru.sql_quote(source)}")
    bump_version()
    _invalidate_stats()
    return 1


def delete_sources_like(prefix):
    """按前缀删除来源(仅用于对话归档等受控命名)。"""
    with ru.FileLock(WRITE_LOCK, timeout=180):
        db = get_db()
        if table_name() not in db.table_names():
            return 0
        tbl = db.open_table(table_name())
        # 先枚举精确来源再逐条删除, 避免依赖 LIKE/ESCAPE 方言
        try:
            srcs = [s for s in tbl.to_pandas()['source'].dropna().unique().tolist()
                    if str(s).startswith(str(prefix))]
        except Exception:
            srcs = []
        for s in srcs:
            tbl.delete(f"source = {ru.sql_quote(s)}")
    bump_version()
    _invalidate_stats()
    return len(srcs)


def search(query, top_k=5):
    if not isinstance(query, str) or not query.strip():
        return []
    top_k = max(1, min(int(top_k), 100))
    db = get_db()
    if table_name() not in db.table_names():
        return []
    model = get_model()
    qv = model.encode([query], show_progress_bar=False)[0]
    tbl = db.open_table(table_name())
    res = tbl.search(qv.tolist()).limit(top_k).to_list()
    out = []
    for r in res:
        out.append({
            'source': r.get('source'),
            'text': r.get('text'),
            'score': float(r.get('_distance', 0)),
            'ingested_at': r.get('ingested_at'),
            'meta': _abs_meta(r.get('meta')),
        })
    return out


def _abs_meta(m):
    """把 meta.original 从「相对 BASE」还原成绝对路径。

    存储用相对路径是为了可移植（见 ingest）；对外的每一条出口都要经过这里，
    否则前端拿到的就是一个只有本机 cwd 才解释得了的路径。
    已是绝对路径的旧数据原样返回，不需要一次性洗库就能兼容。
    """
    if not m:
        return m
    try:
        d = dict(json.loads(m)) if isinstance(m, str) else dict(m)
    except (ValueError, TypeError):
        return m
    if not isinstance(d.get('original'), str):
        return m
    d['original'] = config.to_abs(d['original'])
    return json.dumps(d, ensure_ascii=False) if isinstance(m, str) else d


def _invalidate_stats():
    with _stats_lock:
        _stats_cache.clear()


def _scan_sources(tbl):
    """只扫 source 一列，取去重后的来源列表。

    为什么不用 `tbl.to_pandas()`：整表 13 万行、每行带 1024 维向量，实测 0.5s 且瞬时
    涨几百 MB 内存；而「只取 source 一列」只要 30ms。health 每两分钟被守护/看板调一次，
    这个差别直接决定守护进程会不会把一次慢查询误判成「主站无响应」（2026-12-05 复现：
    guard.log 里 19 次误报，都是 to_pandas 慢到超过 5s 超时）。
    """
    try:
        tb = tbl.search().select(['source']).limit(None).to_arrow()
        col = tb.column('source')
        try:
            import pyarrow.compute as pc
            vals = pc.unique(col).to_pylist()
        except Exception:
            vals = col.to_pylist()
        return sorted({str(v) for v in vals if v})
    except Exception:
        # 老版本 LanceDB 没有 select 下推：退回整表读取，至少结果正确
        df = tbl.to_pandas()
        if not len(df):
            return []
        return sorted(df['source'].dropna().unique().tolist())


def stats(fresh=False):
    """文档/块统计(15 秒缓存)。source_list 保持旧行为(最多50条)。

    并发首查只让一个线程真的扫表（single-flight），其余等它完成后读缓存；
    以前 5 秒过期 + 无 single-flight，首页每 3 秒轮询就能把向量库扫多次。
    """
    start = time.time()
    with _stats_lock:
        item = _stats_cache.get('stats')
        if item and ((not fresh and start - item[0] < STATS_TTL) or item[0] >= start):
            return item[1]
    with _stats_compute_lock:
        with _stats_lock:
            item = _stats_cache.get('stats')
            if item and ((not fresh and start - item[0] < STATS_TTL) or item[0] >= start):
                return item[1]
        db = get_db()
        if table_name() not in db.table_names():
            data = {'sources': 0, 'chunks': 0, 'source_list': []}
        else:
            tbl = db.open_table(table_name())
            try:
                n = int(tbl.count_rows())
            except Exception:
                df = tbl.to_pandas()      # count_rows 不可用时退回旧路径，宁可慢也不能报错
                n = int(len(df))
            if n == 0:
                data = {'sources': 0, 'chunks': 0, 'source_list': []}
            else:
                srcs = _scan_sources(tbl)
                data = {'sources': len(srcs), 'chunks': n, 'source_list': srcs[:50]}
                with _stats_lock:
                    _stats_cache['sources_all'] = (time.time(), srcs)
        with _stats_lock:
            _stats_cache['stats'] = (time.time(), data)
        return data


def chunk_count(exclude_prefixes=()):
    """向量块计数；可按来源前缀排除（如「对话/」「素材与成稿/」）。

    分类库要显示「本库自己的知识块」：以前直接拿全库 chunks，私有库会连
    对话/素材库的块一起算，看起来比真实规模大。LanceDB 的 count_rows 支持
    过滤，0.02s 级，不读整表；不支持过滤时退回 all_rows(只取 source)。
    """
    db = get_db()
    if table_name() not in db.table_names():
        return 0
    tbl = db.open_table(table_name())
    prefixes = [str(x) for x in (exclude_prefixes or ()) if str(x)]
    try:
        if not prefixes:
            return int(tbl.count_rows())
        where = ' AND '.join('source NOT LIKE ' + ru.sql_quote(x + '%') for x in prefixes)
        return int(tbl.count_rows(filter=where))
    except Exception as e:
        ru.log.warning('按前缀统计向量块失败，退回全表: %s', e)
        rows = all_rows(columns=['source'])
        return sum(1 for r in rows
                   if not any(str(r.get('source') or '').startswith(x) for x in prefixes))


def all_sources():
    """完整来源列表(不截断, 复用 5 秒统计缓存)。"""
    now = time.time()
    with _stats_lock:
        item = _stats_cache.get('sources_all')
        if item and now - item[0] < STATS_TTL:
            return list(item[1])
    stats(fresh=True)
    with _stats_lock:
        item = _stats_cache.get('sources_all')
        return list(item[1]) if item else []


def optimize():
    """合并小 fragment、清过期版本，恢复向量检索性能（大量增量入库后调用）。

    2026-12-06（Q-56）：实现收到 `tools/compact_db`，这里只做转接。原来这版只调
    `tbl.optimize()`、不带 `cleanup_older_than`，历史版本和它们引用的碎片文件永远
    不回收（实测 17890 个版本 / 4.4 GB / 8926 个碎片文件）；合并逻辑只留一份，
    两个入口（cron 的 `wiki_engine.py optimize`、`./kb.sh compact`）行为一致。
    """
    try:
        from kb_core.tools import compact_db as _cdb
        res = _cdb.compact()
        return {'ok': True, 'chunks': res['rows'], 'compact': _cdb.describe(res)}
    except Exception as e:
        ru.log.warning('LanceDB optimize 失败: %s', e)
        return {'ok': False, 'error': str(e)[:200]}


def all_rows(columns=None):
    """取全部块(不含向量列, 供 BM25 使用)。"""
    db = get_db()
    if table_name() not in db.table_names():
        return []
    tbl = db.open_table(table_name())
    cols = columns or ['id', 'source', 'doc_type', 'chunk_idx', 'text', 'ingested_at', 'meta']
    try:
        arrow = tbl.to_arrow()
        keep = [c for c in cols if c in arrow.column_names]
        return arrow.select(keep).to_pylist()
    except Exception as e:
        ru.log.warning('to_arrow 失败, 回退 pandas: %s', e)
        df = tbl.to_pandas()
        keep = [c for c in cols if c in df.columns]
        return df[keep].to_dict('records')


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'stats'
    if cmd == 'stats':
        print(json.dumps(stats(fresh=True), ensure_ascii=False, indent=2))
    elif cmd == 'search':
        q = sys.argv[2]
        for r in search(q, int(sys.argv[3]) if len(sys.argv) > 3 else 5):
            print(f"[{r['score']:.4f}] {r['source']}")
            print(r['text'][:300].replace('\n', ' '))
            print('-' * 60)
    elif cmd == 'optimize':
        print(json.dumps(optimize(), ensure_ascii=False))
