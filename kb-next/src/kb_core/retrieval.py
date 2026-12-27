# 由 scripts/extract_kb_core.py 从 rag-stack/hybrid_search.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""混合检索: 向量语义 + BM25关键词

性能与稳定性要点（2026-12 kbtool 优化）:
  * BM25 索引进程内构建并缓存, 服务启动时后台预热, 后续查询不再重建;
  * 向量库版本变化时后台异步刷新, 避免阻塞在线检索;
  * 查询结果 60 秒 TTL 缓存(默认), 相同 query/k 直接复用;
  * 低相关结果过滤, 无命中时返回空列表, 便于上层区分"没查到"和"查到弱相关";
  * 索引状态使用不可变快照, 避免重建期间读到新旧混用的 BM25/元数据。
"""
import hashlib
import os
import re
import subprocess
import sys
import threading
import time
from collections import OrderedDict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('HF_HUB_OFFLINE', '1')

import jieba
import numpy as np
from rank_bm25 import BM25Okapi

from kb_core import bm25 as bm25_fast
from kb_core import rag_utils as ru
from kb_core import wiki_engine as wiki


def _env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return float(default)


def _env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return int(default)


# ---- 检索相关性阈值(可用环境变量覆盖) ----
# 向量相似度: 1 - LanceDB cosine distance。领域文档命中通常在 0.30+,
# 无关查询通常在 0.20 以下; 关键词命中的结果单独放行。
MIN_VEC_SIM = _env_float('RAG_MIN_VEC_SIM', 0.20)
MIN_BM25 = _env_float('RAG_MIN_BM25', 8.0)

# ---- 查询缓存 ----
QUERY_CACHE_TTL = _env_float('RAG_SEARCH_CACHE_TTL', 60.0)
QUERY_CACHE_MAX = _env_int('RAG_SEARCH_CACHE_MAX', 256)
REBUILD_DEBOUNCE = _env_float('RAG_BM25_REBUILD_DEBOUNCE', 600.0)

# BM25 重建是纯 Python(jieba 切 8 万+块), 全程占着 GIL, 会把 Flask 的请求线程饿死
# (表现为入库后检索/健康检查超时)。因此只在夜间静默窗口内重建,
# 白天一律用旧索引(向量检索始终是最新的), 由夜间重建 + 次日重启加载来收敛。
QUIET_START = _env_int('RAG_BM25_QUIET_START', 2)
QUIET_END = _env_int('RAG_BM25_QUIET_END', 7)


def _in_quiet_window():
    h = time.localtime().tm_hour
    if QUIET_START <= QUIET_END:
        return QUIET_START <= h < QUIET_END
    return h >= QUIET_START or h < QUIET_END

# BM25 索引落盘缓存: 冷启动直接反序列化 token 列表, 跳过全表扫描+jieba 切词。
# 84k 块全量重建约 150s, 加载缓存只要几秒 —— 这是"崩溃后长时间不可用"的根治点。
from kb_core import config as _config

BM25_CACHE_FILE = os.path.join(_config.KB_DATA_ROOT, 'bm25_cache.pkl')
BM25_CACHE_ENABLED = os.environ.get('RAG_BM25_CACHE', '1').lower() not in ('0', 'false', 'no')
# 重建 BM25 需要把全表再拉一遍, 峰值叠加约 1.5-2GB。超过阈值就放弃本次重建,
# 继续用旧索引(检索结果略旧但服务不崩), 避免把进程推到 OOM。
BM25_MAX_RSS_MB = _env_int('RAG_BM25_MAX_RSS_MB', 7500)

# 全量重切放子进程做（2026-12-07 起默认开启）。
# 在 web 进程里重切，glibc 释放后不归还内核：实测 RSS 700MB -> 3.5GB 且常驻不降，
# 只有重启 kb-app 才收得回来。子进程构建完就退出，web 侧只 mmap 加载落盘索引。
BM25_SUBPROCESS = os.environ.get('RAG_BM25_SUBPROCESS', '1').lower() not in ('0', 'false', 'no')


def _rss_mb():
    try:
        with open('/proc/self/status', encoding='utf-8') as f:
            for line in f:
                if line.startswith('VmRSS:'):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError):
        pass
    return None

_INDEX_LOCK = threading.RLock()
_WARMING = False
_LAST_ERROR = None

# 不可变快照: 重建时整体替换, 搜索线程只读局部引用
_STATE = {'bm25': None, 'docs': [], 'meta': [], 'fingerprint': None, 'built_at': 0.0}

_CACHE = OrderedDict()
_CACHE_LOCK = threading.Lock()
_CACHE_STATS = {'hits': 0, 'misses': 0, 'evictions': 0, 'expired': 0,
                'stores': 0, 'bypass': 0}

# jieba 首次加载较慢, 预热一次
try:
    jieba.initialize()
except Exception:
    pass


def _text_sig(text):
    """文本摘要：块 id 只由 (来源, 序号) 决定，解析器改过之后同一 id 的文本会变，
    所以复用切词结果必须比对文本本身，不能只看 id。"""
    return hashlib.md5((text or '').encode('utf-8')).hexdigest()


def _tok(text):
    text = re.sub(r'\s+', ' ', text or '')
    return [w for w in jieba.cut(text) if w.strip()]


# 单字/虚词查询不是「找不到」，而是「不值得检」：直接返回空，别拿向量最近邻当答案。
_QUERY_STOP = set(
    '的 了 和 是 在 我 你 他 她 它 我们 你们 他们 这 那 就 都 而 及 与 或 一个 什么 怎么 为什么 可以 如何 哪些 哪个 是否 请 请问 '
    'a an the of to in is are and or for on with this that'.split()
)


def query_is_meaningful(query):
    """查询是否值得检索：至少两个有效字符，且至少一个非虚词 token。"""
    s = str(query or '').strip()
    if len(re.sub(r'[\W_]+', '', s)) < 2:
        return False
    toks = [t.strip().lower() for t in _tok(s)]
    return any(len(t) >= 2 and t not in _QUERY_STOP for t in toks)


def _current_fingerprint():
    # 只用版本文件, 避免每次搜索都触发 LanceDB 全表 pandas 统计
    return wiki.get_version()


def _load_cache(fp):
    """用磁盘缓存恢复 BM25。

    版本指纹不匹配也照样加载: 对话归档等 cron 每 3 分钟就会入库一次, 指纹一直在变,
    若要求精确匹配则缓存永远用不上、每次冷启动都要重切 3 分钟。
    这里先加载(检索立即可用), 由 _search_uncached 在防抖窗口后自动后台刷新。
    """
    if not BM25_CACHE_ENABLED:
        return None
    # 新格式优先：numpy 稀疏索引，加载 ~2s / 常驻 ~320MB。
    # 旧 pickle 是把 4021 万 token 展开成 Python str，实测 4131MB —— 小内存机器直接爆。
    global _STATE
    try:
        t0 = time.time()
        bm, meta = bm25_fast.load(_config.KB_DATA_ROOT)
        if bm is not None and meta:
            _STATE = {'bm25': bm, 'docs': [], 'meta': meta, 'tokens': {},
                      'fingerprint': fp, 'built_at': time.time()}
            ru.log.info('BM25 索引已加载(%d 块, %.1fs, 新格式)', len(bm), time.time() - t0)
            return len(bm)
    except Exception as e:                     # noqa: BLE001
        ru.log.warning('BM25 新格式索引加载失败(回退旧缓存): %s', e)
    try:
        import pickle
        t0 = time.time()
        with open(BM25_CACHE_FILE, 'rb') as f:
            obj = pickle.load(f)
        if not isinstance(obj, dict):
            return None
        docs = obj.get('docs') or []
        meta = obj.get('meta') or []
        if not docs:
            return None
        bm = BM25Okapi(docs)
        cached_fp = obj.get('fingerprint')
        _STATE = {'bm25': bm, 'docs': docs, 'meta': meta,
                  'tokens': obj.get('tokens') or {},
                  'fingerprint': cached_fp, 'built_at': time.time()}
        if cached_fp != fp:
            ru.log.info('BM25 缓存已加载(%d 块, %.1fs), 索引略旧, 后台将自动刷新',
                        len(docs), time.time() - t0)
        else:
            ru.log.info('BM25 缓存已加载: %d 块 (%.1fs)', len(docs), time.time() - t0)
        return len(docs)
    except Exception as e:
        ru.log.warning('BM25 缓存加载失败(将重建): %s', e)
        return None


def _save_cache(fp, docs, meta, tokens=None):
    """索引落盘。

    新格式（numpy 稀疏）：372MB 文件 / 加载后常驻约 320MB，优先写它。
    老 pickle 只作为回退路径保留 —— 它把 4021 万 token 存成 Python str，
    加载即占 3.5GB，小内存机器（Mac mini 4~8GB）根本起不来。
    """
    if not BM25_CACHE_ENABLED or not fp:
        return
    cur = _STATE.get('bm25')
    if isinstance(cur, bm25_fast.BM25Fast) and meta:
        try:
            t0 = time.time()
            bm25_fast.save(cur, meta, _config.KB_DATA_ROOT)
            ru.log.info('BM25 索引已保存: %d 块, %sMB (%.1fs)', len(cur),
                        bm25_fast.size_mb(_config.KB_DATA_ROOT), time.time() - t0)
        except Exception as e:            # noqa: BLE001
            ru.log.warning('BM25 新格式保存失败: %s', e)
        return
    if not docs:
        return
    try:
        import pickle
        os.makedirs(os.path.dirname(BM25_CACHE_FILE), exist_ok=True)
        tmp = BM25_CACHE_FILE + f'.tmp.{os.getpid()}'
        payload = {'fingerprint': fp, 'docs': docs, 'meta': meta}
        if tokens:
            payload['tokens'] = tokens
        with open(tmp, 'wb') as f:
            pickle.dump(payload, f, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, BM25_CACHE_FILE)
        ru.log.info('BM25 缓存已保存: %d 块', len(docs))
    except Exception as e:
        ru.log.warning('BM25 缓存保存失败: %s', e)


def build_index(force=False):
    """从向量库拉全部文本, 建 BM25 索引(进程内缓存)。"""
    global _STATE, _LAST_ERROR
    with _INDEX_LOCK:
        fp = _current_fingerprint()
        st = _STATE
        if not force and st.get('bm25') is not None and st.get('fingerprint') == fp:
            return len(st['bm25'])
        if not force:
            n = _load_cache(fp)
            if n:
                return n
        rss = _rss_mb()
        if st.get('bm25') is not None and rss and rss > BM25_MAX_RSS_MB:
            ru.log.warning('BM25 重建跳过: RSS %sMB > %sMB, 继续用旧索引',
                           rss, BM25_MAX_RSS_MB)
            return len(st['bm25'])
        t_build = time.time()
        try:
            fp_before = fp
            rows = wiki.all_rows(['id', 'source', 'text'])
            meta = []

            def _token_iter():
                # 边切边喂：不把 4021 万 token 同时留在内存里（旧版正是那样才吃到 4GB）。
                # meta 必须与文档严格一一对应 —— 空文本也占一位，否则下标错位、
                # 检索返回的文本会整体串行（这是静默错误，比报错更难查）。
                for r in rows:
                    t = r.get('text') or ''
                    meta.append({'source': r.get('source'), 'text': t,
                                 'id': r.get('id')})
                    yield _tok(t) if t.strip() else []

            if not rows:
                # 整体替换快照, 避免搜索线程看到半成品
                _STATE = {'bm25': None, 'docs': [], 'meta': [],
                          'fingerprint': _current_fingerprint(), 'built_at': time.time()}
                _LAST_ERROR = None
                return 0
            bm, meta = bm25_fast.build(_token_iter(), meta=meta)
            # 构建完成后再取一次版本, 避免构建期间有新写入导致下次立即重建
            new_state = {'bm25': bm, 'docs': [], 'meta': meta, 'tokens': {},
                         'fingerprint': _current_fingerprint(), 'built_at': time.time()}
            _STATE = new_state
            _LAST_ERROR = None
            try:
                import gc
                gc.collect()
            except Exception:
                pass
            # 重切过程申请的临时对象在此已释放，把空闲堆还给内核（RSS 可从 3.5GB 回落到 1GB 内）
            ru.malloc_trim()
            # 缓存按"读取时刻"的指纹落盘; 若构建期间又有入库, 这份缓存就是那一刻的
            # 快照, 加载后会被判为略旧并由后台自动刷新, 不会造成永久缺失。
            _save_cache(fp_before, [], meta, None)
            ru.log.info('BM25 索引已构建: %d 块 (%.1fs)', len(bm),
                        time.time() - t_build)
            return len(bm)
        except Exception as e:
            _LAST_ERROR = str(e)[:300]
            ru.log.warning('BM25 索引构建失败: %s', e)
            raise



def _heavy_job_running():
    """入库/OCR 正在跑时不要重切索引：两边抢 CPU，反而拖慢双方。"""
    try:
        r = subprocess.run(['pgrep', '-f', 'bulk_ingest.py'],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        return r.returncode == 0
    except Exception:      # noqa: BLE001
        return False


def build_via_subprocess(timeout: float = 2400.0) -> int:
    """在子进程里全量重切并落盘，然后把索引 mmap 回本进程。

    返回块数，0 表示失败/跳过（调用方继续用旧索引）。
    """
    global _STATE, _LAST_ERROR
    root = os.path.dirname(os.path.abspath(__file__))
    py = os.path.join(root, 'venv', 'bin', 'python')
    if not os.path.exists(py):
        py = sys.executable
    script = os.path.join(root, 'bm25_build.py')
    if not os.path.exists(script):
        return 0
    t0 = time.time()
    env = dict(os.environ)
    env['PYTHONUNBUFFERED'] = '1'
    try:
        proc = subprocess.run([py, script], cwd=root, env=env, timeout=timeout,
                              capture_output=True, text=True)
    except subprocess.TimeoutExpired:
        ru.log.warning('BM25 子进程构建超时(%ss)，继续用旧索引', int(timeout))
        return 0
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or '')[-500:]
        ru.log.warning('BM25 子进程构建失败(rc=%s): %s', proc.returncode, tail)
        return 0
    bm, meta = bm25_fast.load(_config.KB_DATA_ROOT)
    if bm is None or len(bm) == 0:
        ru.log.warning('BM25 子进程构建完成但索引加载失败，继续用旧索引')
        return 0
    with _INDEX_LOCK:
        _STATE = {'bm25': bm, 'docs': [], 'meta': meta, 'tokens': {},
                  'fingerprint': _current_fingerprint(), 'built_at': time.time()}
        _LAST_ERROR = None
    ru.log.info('BM25 索引已由子进程重建: %d 块 (子进程 %.1fs, 本进程 RSS %sMB)',
                len(bm), time.time() - t0, _rss_mb())
    return len(bm)


def maybe_refresh(min_age: float = 1800.0, force_build: bool = False) -> bool:
    """服务端定时调用：索引过期就增量重建（不在请求路径里做）。

    - min_age：距上次构建超过多久才考虑重建（默认 30 分钟）；
    - 机器忙（负载高）就跳过，别和入库/OCR 抢 CPU；
    - 没有 tokens 缓存的冷启动仍交给夜间静默窗口，避免一次 400 秒的全量重切。
    """
    try:
        st = _STATE
        if st.get('bm25') is None or st.get('fingerprint') == _current_fingerprint():
            return False
        if time.time() - (st.get('built_at') or 0) < min_age:
            return False
        # 新格式索引不再缓存切词结果（tokens 那 4021 万个 str 正是 3.5GB 的来源），
        # 所以刷新是"重切 + 重建"约 5 分钟。只在真正闲置时做，宁可索引旧一点。
        # 旧格式保留了 tokens 才走增量路径。
        if not isinstance(st.get('bm25'), bm25_fast.BM25Fast) and not st.get('tokens'):
            return False
        if _heavy_job_running():
            ru.log.info('BM25 刷新跳过: 入库/OCR 正在跑，等它结束再来')
            return False
        try:
            import os as _os
            if _os.getloadavg()[0] > max(2.0, (_os.cpu_count() or 4) * 0.5):
                return False
        except Exception:  # noqa: BLE001
            pass
        ru.log.info('BM25 定时刷新开始（索引已过期）')
        if BM25_SUBPROCESS and build_via_subprocess():
            return True
        build_index(force=True)
        return True
    except Exception as e:  # noqa: BLE001
        ru.log.warning('BM25 定时刷新失败: %s', e)
        return False


def warm_async(force=False):
    """后台构建索引, 避免首个搜索请求等待十几秒。"""
    global _WARMING
    with _INDEX_LOCK:
        if _WARMING:
            return False
        if _STATE.get('bm25') is not None and not force:
            return False
        _WARMING = True

    def _work():
        global _WARMING
        try:
            build_index(force=force)
        except Exception as e:
            ru.log.warning('BM25 预热失败: %s', e)
        finally:
            with _INDEX_LOCK:
                _WARMING = False

    threading.Thread(target=_work, name='bm25-warm', daemon=True).start()
    return True


def warm_sync(force=False):
    """同步构建(供脚本/测试使用, 在线服务请用 warm_async)。"""
    return build_index(force=force)


def index_info():
    st = _STATE
    bm = st.get('bm25')
    return {
        'ready': bm is not None,
        'warming': _WARMING,
        'chunks': len(bm) if bm is not None else len(st.get('docs') or []),
        'fingerprint': st.get('fingerprint'),
        'built_at': st.get('built_at') or 0,
        'age_s': round(time.time() - st.get('built_at', 0), 1) if st.get('built_at') else None,
        'error': _LAST_ERROR,
    }


# ---------------------------------------------------------------------------
# 查询缓存
# ---------------------------------------------------------------------------
def _cache_get(key):
    now = time.time()
    with _CACHE_LOCK:
        item = _CACHE.get(key)
        if item is None:
            _CACHE_STATS['misses'] += 1
            return False, None
        ts, results = item
        if now - ts >= QUERY_CACHE_TTL:
            _CACHE.pop(key, None)
            _CACHE_STATS['expired'] += 1
            _CACHE_STATS['misses'] += 1
            return False, None
        _CACHE.move_to_end(key)
        _CACHE_STATS['hits'] += 1
        # 浅拷贝, 防止调用方修改缓存中的 dict
        return True, [dict(r) for r in results]


def _cache_put(key, results):
    with _CACHE_LOCK:
        if key in _CACHE:
            _CACHE.pop(key, None)
        _CACHE[key] = (time.time(), [dict(r) for r in results])
        _CACHE_STATS['stores'] += 1
        while len(_CACHE) > QUERY_CACHE_MAX:
            _CACHE.popitem(last=False)
            _CACHE_STATS['evictions'] += 1


def clear_cache():
    with _CACHE_LOCK:
        n = len(_CACHE)
        _CACHE.clear()
    return n


def cache_stats():
    with _CACHE_LOCK:
        total = _CACHE_STATS['hits'] + _CACHE_STATS['misses']
        return {
            'entries': len(_CACHE),
            'max_entries': QUERY_CACHE_MAX,
            'ttl_s': QUERY_CACHE_TTL,
            'hits': _CACHE_STATS['hits'],
            'misses': _CACHE_STATS['misses'],
            'hit_rate': round(_CACHE_STATS['hits'] / total, 3) if total else 0.0,
            'evictions': _CACHE_STATS['evictions'],
            'expired': _CACHE_STATS['expired'],
            'stores': _CACHE_STATS['stores'],
            'bypass': _CACHE_STATS['bypass'],
        }


# ---------------------------------------------------------------------------
# 检索
# ---------------------------------------------------------------------------
def _normalize_limits(min_sim, min_bm25):
    if min_sim is None:
        min_sim = MIN_VEC_SIM
    if min_bm25 is None:
        min_bm25 = MIN_BM25
    try:
        min_sim = float(min_sim)
    except (TypeError, ValueError):
        min_sim = MIN_VEC_SIM
    try:
        min_bm25 = float(min_bm25)
    except (TypeError, ValueError):
        min_bm25 = MIN_BM25
    return max(-1.0, min(1.0, min_sim)), max(0.0, min_bm25)


def passes_relevance(vec_score, kw_score, min_sim=None, min_bm25=None):
    """判断单条结果是否足够相关。

    - 向量相似度达到阈值: 保留;
    - 仅靠关键词命中时, 要求 BM25 分数足够高且向量不排斥(>=0),
      避免"紫色大象"这类词被 jieba 拆开后误命中。
    """
    min_sim, min_bm25 = _normalize_limits(min_sim, min_bm25)
    try:
        vs = float(vec_score or 0)
    except (TypeError, ValueError):
        vs = 0.0
    try:
        ks = float(kw_score or 0)
    except (TypeError, ValueError):
        ks = 0.0
    if vs >= min_sim:
        return True
    if ks >= min_bm25 and vs >= 0.0:
        return True
    return False


def filter_vector_results(results, min_sim=None, min_bm25=None):
    """向量检索回退路径的结果过滤(score 为 distance, 1-distance 为相似度)。"""
    out = []
    for r in results or []:
        try:
            sim = 1.0 - float(r.get('score') or 0)
        except (TypeError, ValueError):
            sim = 0.0
        if passes_relevance(sim, 0.0, min_sim, min_bm25):
            item = dict(r)
            item['vec_score'] = round(sim, 4)
            item['kw_score'] = 0.0
            item['matched'] = '向量'
            out.append(item)
    return out


def _search_uncached(query, top_k, vec_weight, kw_weight, min_sim, min_bm25):
    fp = _current_fingerprint()
    st = _STATE
    if st.get('bm25') is None:
        # 首次检索且后台未预热: 同步构建一次(通常服务启动时已完成)
        if not _WARMING:
            try:
                build_index()
            except Exception as e:
                ru.log.warning('BM25 同步构建失败, 本次仅用向量检索: %s', e)
            st = _STATE
    elif st.get('fingerprint') != fp:
        # 索引过期：原先只允许夜间静默窗口重建（全量重切 ~400 秒，白天会饿死请求线程）。
        # 增量重建（复用 tokens，只切变化的块）实测 40 秒，还是不适合放在请求路径里：
        # 任何一次「恰好踩到过期」的搜索都会被拖慢 40 秒，测试进程也会因此超时。
        # 所以白天刷新交给服务端的定时线程 hybrid_search.maybe_refresh()，
        # 请求路径仍保持「夜间静默窗口才刷新」的原有行为。
        if _in_quiet_window() and time.time() - (st.get('built_at') or 0) > REBUILD_DEBOUNCE:
            warm_async(force=True)

    vec_results = wiki.search(query, top_k * 2)
    kw_results = []
    q_norm = re.sub(r'\s+', '', (query or '').strip())

    def _is_exact_hit(text):
        return len(q_norm) >= 2 and q_norm in re.sub(r'\s+', '', text or '')

    bm = st.get('bm25')
    meta = st.get('meta') or []
    if bm is not None:
        toks = _tok(query)
        if toks:
            scores = bm.get_scores(toks)
            # 147k 块的分数里只取前 2k 名：np.argpartition 是 O(n)，
            # 比 sorted(range(147k)) 快一个数量级，且结果完全相同（只是不保证顺序）。
            k = min(top_k * 2, len(scores))
            if k > 0:
                cand = np.argpartition(-scores, k - 1)[:k]
                idx = cand[np.argsort(-scores[cand])].tolist()
            else:
                idx = []
            for i in idx:
                if i < len(meta):
                    text = meta[i]['text'] or ''
                    # 两字中文词（如「蓝鲸」「巡检」）也可能是精确关键词；单字/虚词
                    # 已由 query_is_meaningful 挡在检索之前，这里不再额外排除两字词。
                    exact = _is_exact_hit(text)
                    # 单块语料的 BM25 IDF 全为负（S-709）；负分候选含查询原文时也要保留。
                    if scores[i] > 0 or exact:
                        kw_results.append({'source': meta[i]['source'], 'text': text,
                                           'bm25': float(scores[i]), 'exact': exact})

    # RRF 融合
    fused = {}
    for rank, r in enumerate(vec_results):
        key = (r.get('source', ''), (r.get('text') or '')[:80])
        e = fused.setdefault(key, {'source': r.get('source'), 'text': r.get('text'),
                                   'vec_score': 0, 'kw_score': 0, 'vec_rank': 999, 'kw_rank': 999})
        e['vec_rank'] = rank
        e['vec_score'] = float(1 - (r.get('score') or 0))
        e['exact'] = _is_exact_hit(r.get('text'))
    for rank, r in enumerate(kw_results):
        key = (r.get('source', ''), (r.get('text') or '')[:80])
        e = fused.setdefault(key, {'source': r.get('source'), 'text': r.get('text'),
                                   'vec_score': 0, 'kw_score': 0, 'vec_rank': 999, 'kw_rank': 999,
                                   'exact': False})
        e['kw_rank'] = rank
        e['kw_score'] = r.get('bm25', 0)
        e['exact'] = bool(e.get('exact') or r.get('exact'))

    k = 60
    out = []
    for e in fused.values():
        # 低相关结果直接丢弃; 全部丢弃时上层得到空结果。
        # 查询原句就在块里时，字面命中本身就是足够强的证据（S-133/S-707/S-709）：
        # 小块/小库的 BM25 绝对值可能低于全局阈值，单块语料甚至全为负；短关键词的
        # 向量分也可能为负。exact 同时覆盖向量候选和 BM25 候选，不能再依赖 kw_score>0。
        if not e.get('exact') and not passes_relevance(
                e['vec_score'], e['kw_score'], min_sim, min_bm25):
            continue
        rrf = 0
        if e['vec_rank'] < 999:
            rrf += vec_weight / (k + e['vec_rank'] + 1)
        if e['kw_rank'] < 999:
            rrf += kw_weight / (k + e['kw_rank'] + 1)
        # 查询原句就在块里：这是比「向量最近」更强的证据（S-133 的短查询）。
        # RRF 本身只反映名次，无法让第 2 名的关键词结果压过第 1 名的向量结果。
        if e.get('exact'):
            rrf += 0.05
        out.append({'source': e['source'], 'text': e['text'],
                    'score': -rrf,  # 保持与向量一致的排序方向
                    'vec_score': round(e['vec_score'], 4),
                    'kw_score': round(e['kw_score'], 2),
                    'matched': ('向量' if e['vec_rank'] < 999 else '') +
                               ('+关键词' if e['kw_rank'] < 999 else ''),
                    'exact': bool(e.get('exact'))})
    out.sort(key=lambda x: x['score'])
    return out[:top_k]


def search_hybrid_ex(query, top_k=8, vec_weight=0.6, kw_weight=0.4,
                     min_sim=None, min_bm25=None, use_cache=True):
    """混合检索并返回元信息: {'results', 'cached', 'bm25_ready', ...}。"""
    q = (query or '').strip() if isinstance(query, str) else ''
    try:
        top_k = max(1, min(int(top_k), 50))
    except (TypeError, ValueError):
        top_k = 8
    min_sim, min_bm25 = _normalize_limits(min_sim, min_bm25)
    info = index_info()
    if not q:
        return {'results': [], 'cached': False, 'bm25_ready': info['ready'],
                'index_size': info['chunks'], 'query': q}
    if not query_is_meaningful(q):
        return {'results': [], 'cached': False, 'bm25_ready': info['ready'],
                'index_size': info['chunks'], 'query': q,
                'reason': '查询太短或只有常见虚词，请输入更具体的词'}

    key = (q, top_k, round(float(vec_weight), 4), round(float(kw_weight), 4),
           round(min_sim, 4), round(min_bm25, 4))
    if use_cache:
        hit, cached = _cache_get(key)
        if hit:
            return {'results': cached, 'cached': True, 'bm25_ready': info['ready'],
                    'index_size': info['chunks'], 'query': q}
    else:
        with _CACHE_LOCK:
            _CACHE_STATS['bypass'] += 1

    results = _search_uncached(q, top_k, vec_weight, kw_weight, min_sim, min_bm25)
    if use_cache:
        _cache_put(key, results)
    info = index_info()
    return {'results': results, 'cached': False, 'bm25_ready': info['ready'],
            'index_size': info['chunks'], 'query': q}


def search_hybrid(query, top_k=8, vec_weight=0.6, kw_weight=0.4,
                  min_sim=None, min_bm25=None, use_cache=True):
    """混合检索: 向量 + BM25, RRF 融合。返回结果列表。"""
    return search_hybrid_ex(query, top_k=top_k, vec_weight=vec_weight,
                            kw_weight=kw_weight, min_sim=min_sim,
                            min_bm25=min_bm25, use_cache=use_cache)['results']


if __name__ == '__main__':
    q = sys.argv[1] if len(sys.argv) > 1 else '数据贯通'
    n = build_index()
    print(f'BM25索引: {n} 块 ({index_info()})')
    for r in search_hybrid(q, 5):
        print(f"[向量{r['vec_score']:.3f}/关键词{r['kw_score']:.1f}] {r['source']} ({r['matched']})")
        print(' ', (r['text'] or '')[:100].replace('\n', ' '))
    print('缓存:', cache_stats())
