#!/usr/bin/env python3
"""bulk_ingest.py — 低占用、可断点续传的知识库批量入库程序。

设计要点
--------
1. 默认单进程串行；`--shards N --shard K` 可把语料按“大小均衡 + 确定性映射”
   切成 N 个互斥分片并行跑（映射冻结在 data/.bulk_ingest_shardmap.N.json），
   每个分片有独立单实例锁，任何文件只会被一个分片处理。
2. 线程硬限制：torch / PaddleOCR / OpenMP / tokenizers 全部限制为 2 线程。
   Paddle 不认 OMP_NUM_THREADS，必须显式调用
   paddle.base.core.set_num_threads(2)。
3. CPU 亲和：每个分片默认绑定 2 个不重叠的核（如 2,3 / 4,5 / 6,7），
   即使线程泄漏也只能用自己那 2 核。
4. 每篇文档处理完 sleep(1)；大文档按 batch 编码，batch 间也 sleep，
   并有 10 秒 CPU 反馈调节（超过阈值自动多睡）。
5. 去重只信向量库真实来源 wiki_engine.all_sources()，完全不用 night_state.json。
6. 断点续传：向量库就是进度，中断后重跑会跳过已入库来源；失败写入
   data/failed_docs.json 并永久跳过（不自动重试）。
7. 温度保护：读 /sys/class/thermal/thermal_zone1/temp。本机 x86_pkg_temp
   的原始读数会在任何 0.2s 以上计算时瞬间跳到 75-83°C（1 线程/禁用 AVX 也
   一样），停止后 0.5s 回到 52°C。因此热控使用最近 10 秒中位数（持续温度）
   与冷却阈值（--cool-temp，默认 70°C）比较；连续冷却仍不回落、持续温度
   达到硬上限（--temp-limit，默认 82°C）才停；原始值达到
   --temp-raw-abort（默认 82°C）立即硬停。CSV 同时保留两列，不做隐藏。
8. PDF 文字层优先；无文字层的扫描件只进入 data/ocr_queue.json 排队，
   等普通文档处理完后再单独 OCR（OCR 最慢，避免拖慢主队列）。

常用命令
--------
    ./venv/bin/python bulk_ingest.py                 # 一直跑到没有待处理文档
    ./venv/bin/python bulk_ingest.py --limit 20      # 本次最多 20 篇
    ./venv/bin/python bulk_ingest.py --minutes 10    # 本次最多跑 10 分钟
    ./venv/bin/python bulk_ingest.py --status        # 查看真实进度
    ./venv/bin/python bulk_ingest.py --ocr-only      # 只处理 OCR 队列
    ./venv/bin/python bulk_ingest.py --no-ocr        # 只做文字层，扫描件继续排队

日志：
    logs/bulk_ingest.log              文本日志
    logs/bulk_ingest_samples.csv      每 sample-every 秒的 CPU/温度/入库数采样
    logs/bulk_ingest_samples.jsonl    同上，JSON 行格式
    data/bulk_ingest_state.json       最近一次运行状态（仅供展示，不作为去重依据）
    data/failed_docs.json             失败清单（默认永久跳过）
    data/ocr_queue.json               扫描件 OCR 队列
"""
import os
import sys
import re
import json
import time
import signal
import shutil
import tempfile
import threading
from collections import deque
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

# ---------------------------------------------------------------------------
# 环境变量必须在 numpy / torch / paddle 导入之前设置
# ---------------------------------------------------------------------------
THREADS = int(os.environ.get('RAG_INGEST_THREADS', '4'))

# 入库是 embedding 的热路径，而且本进程短命（跑完就退），所以让它单独走 iGPU：
# 常驻服务为了省内存留在 CPU（见 env.sh 里 RAG_EMBED_DEVICE 的说明）。
# 实测 bge-small 单批：CPU 2 线程 56~64ms → iGPU 15ms。
# 注意 ov-rt 目录捆绑 numpy 2.4.6（会顶掉 venv 的 2.3.5），已验证 paddle 在
# 2.4.6 下导入与 OCR 正常，否则这里不能这么干。
if os.environ.get('RAG_INGEST_GPU', '1') != '0' \
        and (os.environ.get('RAG_EMBED_DEVICE') or 'cpu').lower() == 'cpu':
    _OV_RT = os.environ.get('KB_OV_RT_DIR') or '/vol2/@appdata/trim.dsh/opt/ov-rt'
    if os.path.isdir(os.path.join(_OV_RT, 'onnxruntime')):
        os.environ['RAG_EMBED_DEVICE'] = 'openvino-gpu'
        sys.path.insert(0, _OV_RT)

os.environ['OMP_NUM_THREADS'] = str(THREADS)
os.environ['MKL_NUM_THREADS'] = str(THREADS)
os.environ['OPENBLAS_NUM_THREADS'] = str(THREADS)
os.environ['NUMEXPR_NUM_THREADS'] = str(THREADS)
os.environ['VECLIB_MAXIMUM_THREADS'] = str(THREADS)
os.environ['TOKENIZERS_PARALLELISM'] = 'false'
os.environ['OCR_THREADS'] = str(THREADS)
os.environ.setdefault('HF_HUB_OFFLINE', '1')
os.environ.setdefault('FLAGS_use_mkldnn', '0')
os.environ.setdefault('FLAGS_enable_pir_api', '0')
os.environ.setdefault('GLOG_minloglevel', '2')
os.environ.setdefault('PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK', 'True')

# 必须在任何 paddle 导入之前跑：把 HOME/PADDLE_HOME/PADDLE_PDX_CACHE_HOME 钉到
# 可写目录。cron 的 HOME 可能指向不存在的目录，paddle 会退到不可写的
# /tmp/.cache/paddle，一次导入失败就让本进程的 OCR 永久半初始化（ADR-64）。
import paddle_boot  # noqa: E402

import config
import docroots
import doc_repair
import plat
import rag_utils as ru
import wiki_engine as wiki

# ---------------------------------------------------------------------------
# 常量 / 文件
# ---------------------------------------------------------------------------
DATA_DIR = config.DATA_DIR
LOG_DIR = config.LOG_DIR
WORKDOCS = config.WORKDOCS_DIR

LOG_FILE = os.path.join(LOG_DIR, 'bulk_ingest.log')
STATE_FILE = os.path.join(DATA_DIR, 'bulk_ingest_state.json')
FAILED_FILE = os.path.join(DATA_DIR, 'failed_docs.json')
OCR_QUEUE_FILE = os.path.join(DATA_DIR, 'ocr_queue.json')
SAMPLE_CSV = os.path.join(LOG_DIR, 'bulk_ingest_samples.csv')
SAMPLE_JSONL = os.path.join(LOG_DIR, 'bulk_ingest_samples.jsonl')
LOCK_FILE = os.path.join(DATA_DIR, '.bulk_ingest.lock')
PID_FILE = os.path.join(LOG_DIR, 'bulk_ingest.pid')
# 全局过热标志：任一实例触发温度保护，其他实例看到后一起停（多进程模式）
OVERHEAT_FLAG = os.path.join(DATA_DIR, '.bulk_ingest.overheat')

THERMAL_ZONE = '/sys/class/thermal/thermal_zone1/temp'
# CLK_TCK / PAGE_SIZE 曾照搬 Linux 的 os.sysconf；两常量无人使用，Windows 没有
# os.sysconf 会让 import bulk_ingest 直接 AttributeError（S-650）。需要 CPU/RSS
# 时走 plat.py（它自带平台兜底）。
MACHINE_CPUS = os.cpu_count() or 8

EXTS = ('.pdf', '.docx', '.doc', '.pptx', '.ppt', '.xlsx', '.xls', '.wps',
        '.md', '.markdown', '.txt', '.csv', '.html', '.htm')
PRIORITY = {'.docx': 0, '.doc': 1, '.xlsx': 2, '.xls': 2, '.pptx': 3, '.ppt': 3,
            '.wps': 4, '.md': 5, '.markdown': 5, '.txt': 5, '.csv': 5,
            '.html': 5, '.htm': 5, '.pdf': 9}
MIN_CHARS = 30
MAX_TEXT_CHARS_DEFAULT = 300_000      # 解析阶段文本上限，防止超大表格拖死
# 0 = 不限块数（默认）。长文档不能再按 70 块截断：检索/RAG 必须覆盖全文。
# 仍可用 --max-chunks N 给临时性硬上限；上限只按块数计，不按文档体积猜。
DEFAULT_MAX_CHUNKS = 0
DEFAULT_CHUNK_SIZE = 800             # 每块目标字符数（800 字 ≈ 600 token，BGE 上限 512）
DEFAULT_CHUNK_OVERLAP = 80           # 长段落切分重叠字符数
PDF_TEXT_MIN_TOTAL = 100             # PDF 文字层总字符低于此值 -> OCR 队列
PDF_TEXT_MIN_PER_PAGE = 30           # 或平均每页低于此值 -> OCR 队列

_log_lock = threading.Lock()


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def _stdout_is_log():
    try:
        a = os.fstat(1)
        b = os.stat(LOG_FILE)
        return (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)
    except OSError:
        return False


def log(msg):
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    with _log_lock:
        print(line, flush=True)
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            if not _stdout_is_log():
                with open(LOG_FILE, 'a', encoding='utf-8') as f:
                    f.write(line + '\n')
        except OSError:
            pass


def db_truncated_sources():
    """返回库中 meta 标记过 truncated 的来源（旧 70 块上限留下的截断文档）。"""
    try:
        table = wiki.get_db().open_table(wiki.table_name())
        arrow = table.to_arrow()
        sources = arrow.column('source').to_pylist()
        metas = arrow.column('meta').to_pylist()
    except Exception as e:  # noqa: BLE001
        log(f'[warn] 读取截断来源失败: {type(e).__name__}: {e}')
        return set()
    out = set()
    for src, raw in zip(sources, metas):
        if not raw or '"truncated": true' not in str(raw):
            continue
        try:
            meta = json.loads(raw)
        except Exception:  # noqa: BLE001
            continue
        if meta.get('truncated'):
            out.add(str(src))
    return out


def read_temp():
    """返回摄氏度；读不到返回 None。

    Linux 读 /sys/class/thermal；macOS 没有这个文件，plat 返回 None（= 不做温度闸，
    不是「当成过热」把所有活停掉）。
    """
    return plat.read_temp_c()


def _read_proc_cpu():
    """本进程累计 CPU **秒数**。plat 负责抹平 /proc 的 jiffies 与 getrusage 的秒。"""
    return plat.self_cpu_seconds()


def _read_sys_cpu():
    """整机 (total, idle)；非 Linux 返回 (0, 0)，采样里会自动判成「没有整机数据」。"""
    return plat.sys_cpu_times()


def _read_rss_mb():
    return plat.rss_mb()


def _read_threads():
    return plat.thread_count()


def assign_shards(files, n, weights=None):
    """确定性分片：按权重降序做 LPT 装填。

    所有 worker 对同一份清单 + 同一份权重计算，结果完全一致；
    因此每份文档永远只属于一个分片，不依赖运行顺序、不依赖数据库当前进度。

    weights 是 {rel: 权重}，缺省时用 (文件大小 + 单篇固定开销)。这里必须允许
    传权重：OCR 的耗时跟字节数几乎无关，跟「页数」才是线性的 —— 2026-12-06
    实测队列里 192 份小发票共 1149 页、28 份大扫描件共 109 页，按字节 LPT 装填
    的结果是一个分片要干 20 小时、另一个 2 小时就闲下来（台账 Q-54）。
    返回 {rel: shard_idx}。
    """
    if n <= 1:
        return {rel_of(p): 0 for p, _ext, _size in files}
    weights = weights or {}

    def w(p, size):
        # 单篇固定开销按 256KB 估算，避免小文件多的一侧被低估
        return float(weights.get(rel_of(p), size + 262144))

    buckets = [0.0] * n
    owner = {}
    for p, _ext, size in sorted(files, key=lambda x: (-w(x[0], x[2]), x[0])):
        rel = rel_of(p)
        k = min(range(n), key=lambda i: (buckets[i], i))
        owner[rel] = k
        buckets[k] += w(p, size)
    return owner


def balance_skew(per, n):
    """各分片剩余页数的失衡度：(最大 - 最小) / 总量。0 表示完全均衡。"""
    per = list(per or [])
    if len(per) < n or n <= 0:
        return 0.0
    total = float(sum(per))
    if total <= 0:
        return 0.0
    return (max(per) - min(per)) / total


def needs_rebalance(per, n, threshold=0.30):
    """冻结的分片映射是否需要按「剩余页数」重算。

    为什么需要：映射只能在「全量清单」上算一次并冻结（否则两个分片会各自算出
    不同归属、重复处理同一份）。可剩余工作是全量里越做越少的一个子集，子集自然
    会歪 —— 2026-12-06 实测两片剩 1149 页 vs 109 页（差 83%），照这个跑，一片
    20 小时、另一片 2 小时后纯闲。判据取 30%：比它更歪就重算，重算有成本（换归属
    的文件本轮可能被两个分片都跳过，下一轮才补上），不值得为小歪动它。
    """
    per = [float(x or 0) for x in (per or [])][:n]
    if len(per) < n or n <= 1:
        return False
    if sum(per) <= 0:
        return False
    if any(p <= 0 for p in per) and sum(per) > 0:
        return True                       # 有分片没活干（或全在一个片上）
    return balance_skew(per, n) > threshold


def parse_cpus(spec):
    """'2,3' / '2-3' / '' -> set[int]"""
    spec = (spec or '').strip()
    if not spec:
        return None
    out = set()
    for part in spec.split(','):
        part = part.strip()
        if not part:
            continue
        if '-' in part:
            a, b = part.split('-', 1)
            out.update(range(int(a), int(b) + 1))
        else:
            out.add(int(part))
    return out or None


def system_cpu_pct(sample_s=0.3):
    """整机 CPU 真实忙碌率（%）。含 nice/system/softirq，不含 idle 与 iowait。

    为什么不看 os.getloadavg()：load 是 1/5/15 分钟的指数衰减均值，OCR 一份
    跑 20 分钟，等它反映出来早就卡死了。这里直接读 /proc/stat 两次求差，
    0.3s 窗口足够准，代价也只是一次 sleep。
    """
    def snap():
        try:
            with open('/proc/stat', encoding='utf-8') as f:
                parts = f.readline().split()
            v = [int(x) for x in parts[1:9]]      # user nice system idle iowait irq softirq steal
            # iowait(索引4) 不算忙碌；其余都算
            busy = v[0] + v[1] + v[2] + v[5] + v[6] + v[7]
            total = busy + v[3] + v[4]
            return busy, total
        except (OSError, ValueError, IndexError):
            return None
    a = snap()
    if not a:
        return None
    time.sleep(max(0.0, sample_s))
    b = snap()
    if not b:
        return None
    dt = b[1] - a[1]
    if dt <= 0:
        return None
    return round((b[0] - a[0]) / dt * 100.0, 1)


def pin_cpus(spec):
    cpus = parse_cpus(spec)
    if not cpus:
        log('[cpu] 未绑定 CPU 核（不推荐）')
        return None
    try:
        os.sched_setaffinity(0, cpus)
        real = sorted(os.sched_getaffinity(0))
        log(f'[cpu] 已绑定 CPU 核 {real}（整机 {MACHINE_CPUS} 核，硬上限 '
            f'{len(real) / MACHINE_CPUS * 100:.1f}%）')
        return set(real)
    except (OSError, AttributeError) as e:
        log(f'[cpu] 绑定 CPU 失败: {e}（继续运行）')
        return None


def configure_torch():
    """限制推理线程数。

    torch 不是必需的：macOS 桌面版不装 torch（省 626MB），真正出向量的是
    onnxruntime。没有 torch 时这一步只调 OMP 线程数，等价效果。
    """
    try:
        import torch
    except Exception:      # noqa: BLE001
        log(f'[thread] 无 torch（桌面版），onnxruntime 线程由 OMP_THREADS={THREADS} 控制')
        return
    torch.set_num_threads(THREADS)
    try:
        torch.set_num_interop_threads(1)
    except Exception:
        pass
    try:
        import cv2
        cv2.setNumThreads(THREADS)
    except Exception:
        pass
    log(f'[thread] torch.set_num_threads({THREADS}) 已设置；'
        f'torch 实际并行线程={torch.get_num_threads()}')


_PADDLE_READY = False

# 引擎级瞬时故障: 与文档本身无关，重试即可（绝不能写进永久失败清单）
ENGINE_ERR_PATTERNS = (
    "partially initialized module",
    "paddle' has no attribute 'tensor'",
    "No module named 'paddle",
    "libpaddle",
    "PaddleOCR",
    "paddle.base.core",
    "Cannot re-initialize CUDA",
    "out of memory",
    "MemoryError",
)
# 同一进程里连续这么多次引擎异常，就认为 C 扩展已经被打坏、进程内救不回来。
# 实测（ADR-64）：一次导入失败留下的半初始化状态，弹 sys.modules 之后重试仍是
# "No module named 'paddle.base.libpaddle.pir'; ... is not a package"，
# 只有换一个新进程才干净。所以到点主动退出，交给守护/cron 重启。
OCR_ENGINE_STREAK_LIMIT = 3


def is_engine_error(msg):
    m = str(msg or '')
    if any(p in m for p in ENGINE_ERR_PATTERNS):
        return True
    # 缓存/模型目录写不进去也属于「环境问题」，不是文档问题：不能因为
    # Permission denied: '/tmp/.cache/paddle' 就把整份文件判死刑（ADR-64，
    # 事故里 32 份扫描件正是这样被误记进永久失败清单的）。
    if 'Permission denied' in m or 'Read-only file system' in m:
        return ('cache' in m or 'paddle' in m or 'paddlex' in m)
    return False


def reset_paddle():
    """清掉半初始化的 paddle/ocr 模块，下次 get_ocr() 重新 import。"""
    global _PADDLE_READY
    _PADDLE_READY = False
    try:
        import ocr_engine
        ocr_engine.reset_ocr()
    except Exception:
        pass
    for name in [k for k in list(sys.modules)
                 if k == 'paddle' or k.startswith('paddle.')
                 or k == 'paddleocr' or k.startswith('paddleocr.')
                 or k == 'paddlex' or k.startswith('paddlex.')]:
        sys.modules.pop(name, None)


def release_paddle():
    """OCR 队列跑完后彻底放掉引擎，把 ~1.1GB 还给系统。

    实测（2026-12-07）：普通入库阶段 RSS 2.4GB，一进 OCR 队列就 3.5GB 并一直挂着。
    OCR 是成批来的，留着重用不值得 —— 下次 get_ocr() 重新加载约 10 秒。

    2026-12-12 审计：这里原来调 reset_paddle（弹掉 sys.modules 里的 paddle/paddleocr）。
    实测弹出模块后再 `get_ocr()` 必然炸：
        ModuleNotFoundError: No module named 'paddle.base.libpaddle.pir'; ... is not a package
    —— paddle 的 C 扩展全局状态不会因为弹模块而消失，重新 import 只会撞墙（ADR-64 自己
    写过「只有换一个新进程才干净」）。于是「跑完一批 OCR 释放内存」等于把本进程之后的
    所有 OCR 判死（扫描件全返回空串、知识页「内容不足」）。
    现在只丢实例（`release_ocr`），不动 sys.modules；真要救坏引擎才走 reset_paddle 那条路。
    """
    try:
        import ocr_engine
        ocr_engine.release_ocr()
    except Exception:       # noqa: BLE001  —— 放内存失败不该拖垮流程
        pass
    try:
        import gc
        gc.collect()
    except Exception:       # noqa: BLE001
        pass
    try:
        ru.malloc_trim()
    except Exception:       # noqa: BLE001
        pass


def configure_paddle():
    """Paddle 不认 OMP_NUM_THREADS，必须显式 set_num_threads。"""
    global _PADDLE_READY
    if _PADDLE_READY:
        return
    os.environ['OCR_THREADS'] = str(THREADS)
    if plat.IS_MAC:
        # macOS 走系统自带的 Vision（ocr_mac.py），进程里根本没有 paddle，
        # 这里只需要钉住 OCR 线程数，然后直接返回 —— 别去 import 一个装不上的包。
        _PADDLE_READY = True
        log(f'[thread] macOS 走 Vision OCR，跳过 paddle 线程设置（OCR_THREADS={THREADS}）')
        return
    import ocr_engine
    if ocr_engine.ocr_backend() == 'rapidocr':
        # Linux ARM64（飞牛 ARM 版）：paddle 3.x 在这类机器上推理会 SIGSEGV，
        # 改走 RapidOCR(ONNX)。ONNX Runtime 的线程数由 OCR_THREADS（OMP）约束。
        os.environ.setdefault('OMP_NUM_THREADS', str(THREADS))
        _PADDLE_READY = True
        log(f'[thread] Linux ARM64 走 RapidOCR(ONNX)，跳过 paddle（OCR_THREADS={THREADS}）')
        return
    try:
        import paddle
    except Exception as e:
        # 半初始化/缓存不可写会永久卡住整个进程，清模块后重试一次
        if is_engine_error(e):
            reset_paddle()
            import paddle
        else:
            raise
    try:
        paddle.set_device('cpu')
    except Exception:
        pass
    import paddle.base.core as core
    core.set_num_threads(THREADS)          # <<< 关键：Paddle 线程数硬限制
    try:
        import cv2
        cv2.setNumThreads(THREADS)
    except Exception:
        pass
    _PADDLE_READY = True
    log(f'[thread] paddle.base.core.set_num_threads({THREADS}) 已设置')


def normalize_text(text):
    if not text:
        return ''
    text = text.replace('\x00', ' ')
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    text = re.sub(r'[ \t]+\n', '\n', text)
    text = re.sub(r'\n{4,}', '\n\n\n', text)
    return text.strip()


def rel_of(path):
    # 原文件目录可能不止一个（docroots）：主目录之外的来源，rel 会带「标签/」前缀。
    # 库里存的、去重用的、分片映射用的都是这个 rel，所以只在这一个地方解析。
    rel = docroots.rel_of(path)
    if rel is not None:
        return rel
    try:
        rel = os.path.relpath(os.path.abspath(path), WORKDOCS)
    except ValueError:          # Windows 跨盘符：保留绝对路径，不能把入库流程打崩
        return path
    return rel.replace(os.sep, '/')


def now_iso():
    return datetime.now().isoformat(timespec='seconds')


# ---------------------------------------------------------------------------
# 文本解析（全部在当前进程内完成，不调用任何外部子进程）
# ---------------------------------------------------------------------------
def _append_limited(parts, piece, limit):
    if not piece:
        return 0
    parts.append(piece)
    return len(piece)


def extract_docx(path, limit):
    from docx import Document
    doc = Document(path)
    parts, size = [], 0
    for p in doc.paragraphs:
        t = (p.text or '').strip()
        if t:
            size += _append_limited(parts, t, limit)
    for table in doc.tables:
        for row in table.rows:
            cells = [(c.text or '').strip() for c in row.cells]
            cells = [c for c in cells if c]
            if cells:
                size += _append_limited(parts, ' | '.join(cells), limit)
        if size > limit:
            break
    return '\n'.join(parts)


_CELL_NUM_RE = re.compile(r'^[-+]?[\d,，.]+\s*%?$|^\d+[-/年]\d+')


def _cell_is_num(s):
    s = str(s).strip()
    return bool(s) and bool(_CELL_NUM_RE.match(s))


def _pick_header(rows):
    """在前 5 行里挑一行当表头：非空单元格中「非纯数字」占比最高的一行。

    实测（2020年网络安全和信息化项目汇总表）：表格被拉平成一行行管道串后，
    800 字盲切会把「北仑公司 | 1806.6 | 1741.8 ...」这行切成两半，或者让
    数据行丢掉表头——检索到一堆数字却不知道哪个数字是「总费用」。
    """
    best, best_score = None, 0.0
    for i, row in enumerate(rows[:5]):
        cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
        if len(cells) < 2:
            continue
        nonnum = sum(1 for c in cells if not _cell_is_num(c))
        score = nonnum / len(cells)
        if nonnum >= 2 and score > best_score:
            best, best_score = i, score
    return best


def _table_to_parts(rows, title, parts, size, limit):
    """把一张表渲染成「每行自成一句、带列名」的文本。

    行与行之间用空行分隔（空行是 chunk_text 的语义边界），所以分块不会再
    把一行切两半；数据行写成 `公司名称=北仑公司；总费用=1806.6；…`，
    于是每一块自己就说明白「哪个数是什么」，不依赖前面另一块里的表头。
    """
    rows = [list(r) for r in rows]
    head_i = _pick_header(rows)
    if head_i is None:
        for r in rows:
            vals = [str(v).strip() for v in r if v is not None and str(v).strip()]
            if vals:
                size += _append_limited(parts, ' | '.join(vals), limit)
            if size > limit:
                break
        return size

    # 表头之前常有「2020年网络安全和信息化项目投资费用总表」这种标题行，
    # 它们是这份表最关键的检索线索（年份+文件名）。降级当表头用掉之后，
    # 块里就再也没有「2020年」了——实测问「2020年总投资」时这块根本不进语义前 8。
    for pre in rows[:head_i]:
        vals = [str(v).strip() for v in pre if v is not None and str(v).strip()]
        if vals:
            size += _append_limited(parts, ' '.join(vals), limit)

    header = [('' if c is None else str(c).strip()) for c in rows[head_i]]
    cols = [h for h in header if h]
    size += _append_limited(
        parts, '## 工作表: %s（列: %s）' % (title, ' / '.join(cols)), limit)
    for r in rows[head_i + 1:]:
        if size > limit:
            break
        cells = [('' if v is None else str(v).strip()) for v in r]
        vals = [v for v in cells if v]
        if not vals:
            continue
        # 一级表里常夹着「板块资金分布（不含本部）：」这种小标题 + 二级表头，
        # 它们整行一个字都没有数字：当成标签行原样拼，不要硬套主表头，
        # 否则会写出「总投资=新能源」这种张冠李戴的句子。
        # 判据是「整行无数字」而不是「文字占比高」——项目明细表里名称、
        # 承担单位、板块、类型四列都是文字，按占比会把正牌数据行误判成标签行。
        if not any(_cell_is_num(v) for v in vals):
            size += _append_limited(parts, ' | '.join(vals), limit)
            continue
        pairs = []
        for j, v in enumerate(cells):
            if not v:
                continue
            if j < len(header) and header[j]:
                pairs.append('%s=%s' % (header[j], v))
            else:
                pairs.append(v)
        size += _append_limited(parts, '；'.join(pairs), limit)
    return size


def extract_xlsx(path, limit):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    parts, size = [], 0
    size += _append_limited(parts, '## 文件: %s' % os.path.basename(path), limit)
    try:
        for ws in wb.worksheets:
            if size > limit:
                break
            size = _table_to_parts(ws.iter_rows(values_only=True), ws.title,
                                   parts, size, limit)
    finally:
        try:
            wb.close()
        except Exception:
            pass
    return '\n\n'.join(parts)


def extract_pptx(path, limit):
    from pptx import Presentation
    prs = Presentation(path)
    parts, size = [], 0
    for i, slide in enumerate(prs.slides, 1):
        if size > limit:
            break
        size += _append_limited(parts, f'## 幻灯片 {i}', limit)
        for shape in slide.shapes:
            try:
                if getattr(shape, 'has_text_frame', False):
                    t = (shape.text_frame.text or '').strip()
                    if t:
                        size += _append_limited(parts, t, limit)
                if getattr(shape, 'has_table', False):
                    for row in shape.table.rows:
                        cells = [(c.text or '').strip() for c in row.cells]
                        cells = [c for c in cells if c]
                        if cells:
                            size += _append_limited(parts, ' | '.join(cells), limit)
            except Exception:
                continue
        try:
            if slide.has_notes_slide:
                t = (slide.notes_slide.notes_text_frame.text or '').strip()
                if t:
                    size += _append_limited(parts, f'[备注] {t}', limit)
        except Exception:
            pass
    return '\n'.join(parts)


def _doc_piece_table_text(data, table, nfib):
    """Word 97+ 二进制 .doc 的 piece table 解析（纯 Python，无子进程）。

    WordDocument 里的文本不是连续存放的，直接整体 UTF-16 解码会把 FIB/
    表格等二进制结构混进正文。这里按 CLX/Pcdt 取每个 piece 的真实偏移，
    压缩 piece 用 GB18030，未压缩 piece 用 UTF-16LE，能去掉绝大部分乱码。
    """
    import struct
    if nfib < 0xC1 or not table:
        return ''
    try:
        fc_clx, lcb_clx = struct.unpack('<II', data[0x01A2:0x01AA])
    except struct.error:
        return ''
    if not (0 < fc_clx < len(table) and 0 < lcb_clx <= len(table) - fc_clx):
        return ''
    clx = table[fc_clx:fc_clx + lcb_clx]
    i, plc = 0, None
    while i < len(clx):
        typ = clx[i]
        if typ == 1:  # Prc
            if i + 3 > len(clx):
                return ''
            cb = struct.unpack('<H', clx[i + 1:i + 3])[0]
            i += 3 + cb
        elif typ == 2:  # Pcdt
            if i + 5 > len(clx):
                return ''
            lcb = struct.unpack('<I', clx[i + 1:i + 5])[0]
            plc = clx[i + 5:i + 5 + lcb]
            break
        else:
            return ''
    if not plc or len(plc) < 16:
        return ''
    n = (len(plc) - 4) // 12
    if n <= 0:
        return ''
    cps = [struct.unpack('<I', plc[j * 4:j * 4 + 4])[0] for j in range(n + 1)]
    base = (n + 1) * 4
    out = []
    for j in range(n):
        if base + j * 8 + 8 > len(plc):
            break
        pcd = plc[base + j * 8:base + j * 8 + 8]
        fc = struct.unpack('<I', pcd[2:6])[0]
        compressed = bool(fc & 0x40000000)
        off = (fc & 0x3FFFFFFF) // 2 if compressed else fc
        length = max(0, cps[j + 1] - cps[j])
        if length <= 0:
            continue
        nbytes = length if compressed else length * 2
        if off < 0 or off + nbytes > len(data):
            continue
        raw = data[off:off + nbytes]
        if compressed:
            # 中文 Word 的压缩 piece 是本地代码页(GBK/GB18030)
            try:
                piece = raw.decode('gb18030', 'ignore')
            except Exception:
                piece = raw.decode('latin-1', 'ignore')
        else:
            piece = raw.decode('utf-16-le', 'ignore')
        out.append(piece)
    if not out:
        return ''
    text = ''.join(out)
    # Word 域代码: \x13 指令 \x14 结果 \x15，只保留结果
    text = re.sub(r'\x13[^\x14]*\x14([^\x15]*)\x15', r'\1', text)
    text = text.replace('\x07', '\n').replace('\x0c', '\n')
    text = text.replace('\r', '\n').replace('\x0b', '\n')
    text = re.sub(r'[\x00-\x08\x0e-\x1f]', '', text)
    text = re.sub(r'[ \t]+\n', '\n', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text


def extract_legacy_doc(path, limit):
    """老 .doc/.wps：olefile 读 WordDocument 流 + piece table / UTF-16LE 解码。

    参考 doc_pipeline._legacy_doc_text，但：
      * 去掉 antiword/catdoc 子进程，严格单进程；
      * 优先用 Word 97 piece table 精确定位正文，避免把二进制头当正文；
      * 解析不了时退回整条 WordDocument 流 UTF-16LE / GB18030 解码。
    """
    try:
        with open(path, 'rb') as f:
            head = f.read(8)
    except OSError:
        head = b''

    # 有些 .doc 实际是 docx / rtf / pdf
    if head.startswith(b'PK'):
        try:
            return extract_docx(path, limit)
        except Exception:
            pass
    if head.startswith(b'%PDF'):
        text, _pages = extract_pdf_text(path, 200)
        return text
    if head.startswith(b'{\\rtf'):
        try:
            raw = ru.read_text(path, '')
            raw = re.sub(r'\\[a-zA-Z]+-?\d* ?', ' ', raw)
            raw = raw.replace('{', ' ').replace('}', ' ')
            return raw[:limit]
        except Exception:
            pass

    data = b''
    table = b''
    nfib = 0
    try:
        import olefile
        ole = olefile.OleFileIO(path)
        try:
            streams = ['/'.join(x) for x in ole.listdir()]
            name = None
            for cand in ('WordDocument', 'worddocument'):
                for s in streams:
                    if s.split('/')[-1].lower() == cand.lower():
                        name = s
                        break
                if name:
                    break
            if name is None and streams:
                sizes = []
                for s in streams:
                    try:
                        sizes.append((ole.get_size(s), s))
                    except Exception:
                        pass
                if sizes:
                    name = max(sizes)[1]
            if name:
                data = ole.openstream(name).read()
                # 选择表流: FIB flags bit 9 -> 1Table, 否则 0Table
                try:
                    import struct
                    nfib = struct.unpack('<H', data[2:4])[0]
                    flags = struct.unpack('<H', data[0x0A:0x0C])[0]
                    tname = '1Table' if (flags >> 9) & 1 else '0Table'
                    for s in streams:
                        if s.split('/')[-1].lower() == tname.lower():
                            table = ole.openstream(s).read()
                            break
                except Exception:
                    pass
        finally:
            ole.close()
    except Exception as e:
        log(f'[warn] olefile 读取失败 {os.path.basename(path)}: {e}')
        try:
            with open(path, 'rb') as f:
                data = f.read()
        except OSError:
            data = b''

    # 1) 首选 piece table
    try:
        text = _doc_piece_table_text(data, table, nfib)
        if len(text.strip()) >= 50:
            return text[:limit]
    except Exception:
        pass

    # 2) 退回整条 WordDocument 流解码（与原实现一致）
    best = ''
    for enc in ('utf-16-le', 'gb18030'):
        try:
            txt = data.decode(enc, 'ignore')
        except Exception:
            continue
        txt = txt.replace('\r', '\n').replace('\x07', '\n').replace('\x0c', '\n')
        ch = ''.join(c for c in txt if '\u4e00' <= c <= '\u9fff'
                     or c.isalnum() or c in ' \n\t，。、；：（）《》%.-')
        ch = re.sub(r'[ \t]{3,}', ' ', ch)
        if len(ch) > len(best):
            best = ch
        if len(best) > limit:
            break
    return best[:limit]


def extract_pdf_text(path, max_pages):
    import fitz
    doc = fitz.open(path)
    try:
        n = len(doc)
        take = min(n, max_pages) if max_pages else n
        parts = []
        for i in range(take):
            try:
                parts.append(doc[i].get_text('text') or '')
            except Exception:
                continue
        return '\n\n'.join(parts), n
    finally:
        doc.close()


def extract_xls(path, limit):
    """老版 Excel（.xls / OLE2）：xlrd 读单元格文本。

    语料里有一批 .xlsx 实际是 OLE2 老 Excel，openpyxl 只会报
    「File contains no valid workbook part」，按文件头路由到这里就能读。
    """
    import xlrd
    book = xlrd.open_workbook(path, on_demand=True)
    parts, size = [], 0
    size += _append_limited(parts, '## 文件: %s' % os.path.basename(path), limit)
    try:
        for wt in range(book.nsheets):
            if size > limit:
                break
            sh = book.sheet_by_index(wt)
            rows = [sh.row_values(r) for r in range(sh.nrows)]
            size = _table_to_parts(rows, sh.name, parts, size, limit)
    finally:
        try:
            book.release_resources()
        except Exception:
            pass
    return '\n\n'.join(parts)


_PPT_PLACEHOLDER = {
    '单击此处编辑母版标题样式', '编辑母版文本样式', '单击此处编辑母版副标题样式',
    '第二级', '第三级', '第四级', '第五级', '*',
}


def extract_legacy_ppt(path, limit):
    """老版 PowerPoint（.ppt / OLE2）：读 PowerPoint Document 流里的文本记录。

    2026-12-29：上传白名单与目录/索引都认 .ppt，但自动入库 EXTS 漏了它，
    且环境里没有 catppt / libreoffice。旧 .ppt 的正文存在 TextCharsAtom
    (UTF-16LE) 与 TextBytesAtom (ANSI/GBK) 里，用已有的 olefile 直接扫记录即可，
    不引入新依赖、不开子进程。母版占位文字（单击此处编辑母版…）过滤掉。
    """
    import olefile
    import struct
    ole = olefile.OleFileIO(path)
    try:
        data = ole.openstream('PowerPoint Document').read()
    finally:
        try:
            ole.close()
        except Exception:
            pass
    parts, n, i = [], len(data), 0
    while i + 8 <= n:
        if data[i] == 0 and data[i + 1] == 0 and data[i + 2] in (0xA0, 0xA8) and data[i + 3] == 0x0F:
            rtype = data[i + 2] | (data[i + 3] << 8)
            rlen = struct.unpack_from('<I', data, i + 4)[0]
            if 0 < rlen <= n - (i + 8) and rlen < 5_000_000:
                raw = data[i + 8:i + 8 + rlen]
                if rtype == 4000 and rlen % 2 == 0:
                    txt = raw.decode('utf-16le', errors='ignore')
                else:
                    try:
                        txt = raw.decode('utf-8')
                    except UnicodeDecodeError:
                        txt = raw.decode('gbk', errors='replace')
                txt = txt.replace('\r', '\n')
                lines = [ln.strip() for ln in txt.splitlines()
                         if ln.strip() and ln.strip() not in _PPT_PLACEHOLDER]
                if lines:
                    parts.append('\n'.join(lines))
                i += 8 + rlen
                continue
        i += 1
    size, out = 0, []
    for p in parts:
        if size + len(p) > limit:
            out.append(p[:max(0, limit - size)])
            break
        out.append(p)
        size += len(p) + 1
    return '\n'.join(out)[:limit]


def _extract_by_ext(path, ext, limit):
    if ext == '.docx':
        return extract_docx(path, limit)
    if ext in ('.doc', '.wps'):
        return extract_legacy_doc(path, limit)
    if ext == '.xlsx':
        return extract_xlsx(path, limit)
    if ext == '.xls':
        return extract_xls(path, limit)
    if ext == '.pptx':
        return extract_pptx(path, limit)
    if ext == '.ppt':
        return extract_legacy_ppt(path, limit)
    text = ru.read_text(path, '')
    if ext in ('.html', '.htm'):
        text = re.sub(r'(?is)<(script|style).*?</\1>', ' ', text)
        text = re.sub(r'(?s)<[^>]+>', ' ', text)
    return text[:limit]


def extract_text(path, ext, max_text_chars, max_pdf_pages):
    """返回 (text, pages)；pages 仅 PDF 有意义。

    先按文件头判断真实格式：语料里有一批「扩展名撒谎」的文件（.docx 其实是
    OLE2 老 Word、.xlsx 其实是老 Excel、PDF 改名成 .docx），只看扩展名会把
    它们全部判失败。真实格式解析失败时再尝试修包（见 doc_repair）。
    """
    limit = max_text_chars
    kind = doc_repair.sniff(path)
    if kind == 'pdf':
        return extract_pdf_text(path, max_pdf_pages)
    if kind == 'ole':
        if ext in ('.docx', '.doc', '.wps'):
            return extract_legacy_doc(path, limit), 0
        if ext in ('.xlsx', '.xls'):
            return extract_xls(path, limit), 0
        if ext == '.ppt':
            return extract_legacy_ppt(path, limit), 0
    doc_repair.patch_openpyxl()
    text, err = '', None
    try:
        text = _extract_by_ext(path, ext, limit)
    except Exception as e:  # 包损坏：修一版再读
        err = e
        if kind == 'zip' and ext in ('.docx', '.xlsx', '.pptx'):
            fixed = doc_repair.repair_ooxml(path, ext)
            if fixed:
                try:
                    text = _extract_by_ext(fixed, ext, limit)
                except Exception:
                    text = ''
    # Office 原生解析失败或结果过短时，用 markitdown 兜底。
    # 只对纯 Python 可解析的 OOXML 格式兜底；.doc/.wps 不走 markitdown，
    # 避免它内部再拉起 antiword/catdoc 子进程（保持严格单进程）。
    if ext in ('.docx', '.xlsx', '.pptx') and len((text or '').strip()) < 50:
        try:
            from markitdown import MarkItDown
            alt = MarkItDown().convert(path).text_content or ''
            if len(alt.strip()) > len((text or '').strip()):
                text = alt[:limit]
        except Exception:
            pass
    if err is not None and not (text or '').strip():
        raise err
    return text, 0


# ---------------------------------------------------------------------------
# 失败清单 / OCR 队列
# ---------------------------------------------------------------------------
class JsonStore:
    """带原子写的小型 JSON 字典存储。"""

    def __init__(self, path, key):
        self.path = path
        self.key = key
        self.data = {}
        self.load()

    def load(self):
        raw = ru.read_json(self.path, None)
        if isinstance(raw, dict):
            items = raw.get(self.key)
            if isinstance(items, dict):
                self.data = items
            elif isinstance(items, list):
                self.data = {str(x): {} for x in items}
        elif isinstance(raw, list):
            self.data = {str(x): {} for x in raw}

    def save(self):
        payload = {'version': 1, 'updated': now_iso(),
                   'count': len(self.data), self.key: self.data}
        ru.write_json(self.path, payload)

    def __contains__(self, k):
        return k in self.data

    def _mutation_lock(self):
        # 多 worker 共用 failed_docs.json / ocr_queue.json，必须跨进程串行化，
        # 且每次修改前重新加载，避免后写者覆盖前写者的条目。
        return ru.FileLock(self.path + '.lock', timeout=30)

    def add(self, k, v):
        with self._mutation_lock():
            self.load()
            self.data[k] = v
            self.save()

    def pop(self, k):
        with self._mutation_lock():
            self.load()
            if k in self.data:
                del self.data[k]
                self.save()


# ---------------------------------------------------------------------------
# 温度监控：区分“持续温度”和“原始瞬时热点”
#
# 本机 x86_pkg_temp 的原始读数对 CPU 负载响应极快：空闲 50-52°C，任何持续
# 0.2 秒以上的计算（哪怕 1 线程、禁用 AVX、nice/SCHED_IDLE）都会在 0.1 秒内
# 跳到 75-83°C，停止后 0.5 秒内回到 52°C。这是 die 上 DTS 热点的瞬时值，
# 不代表持续结温。热控和验收使用最近 10 秒的中位数（持续温度），同时把
# 原始值 / 10 秒峰值写入采样 CSV，保持完全透明。
# ---------------------------------------------------------------------------
class TempMonitor(threading.Thread):
    def __init__(self, interval=0.2, window=10.0, hot_limit=70.0):
        super().__init__(name='temp-monitor', daemon=True)
        self.interval = interval
        self.window = window
        self.hot_limit = hot_limit
        self.stop_event = threading.Event()
        self._samples = deque()
        self._lock = threading.Lock()
        self.raw = None
        self.hot_since = None

    def run(self):
        while not self.stop_event.wait(self.interval):
            v = read_temp()
            if v is None:
                continue
            now = time.monotonic()
            with self._lock:
                self._samples.append((now, v))
                self.raw = v
                if v >= self.hot_limit:
                    if self.hot_since is None:
                        self.hot_since = now
                elif v < self.hot_limit - 1.0:
                    self.hot_since = None
                cutoff = now - self.window
                while self._samples and self._samples[0][0] < cutoff:
                    self._samples.popleft()

    def hot_seconds(self):
        with self._lock:
            if self.hot_since is None:
                return 0.0
            return max(0.0, time.monotonic() - self.hot_since)

    def _values(self):
        now = time.monotonic()
        with self._lock:
            return [v for t, v in self._samples if now - t <= self.window]

    def steady(self):
        vals = self._values()
        if not vals:
            return read_temp()
        vals.sort()
        return vals[len(vals) // 2]

    def median_window(self, seconds=5.0):
        """最近 N 秒中位数：用于控温，过滤 DTS 毫秒级毛刺（本机会偶发 +20°C 假尖峰）。"""
        now = time.monotonic()
        with self._lock:
            vals = sorted(v for t, v in self._samples if now - t <= seconds)
        if not vals:
            return self.raw if self.raw is not None else read_temp()
        return vals[len(vals) // 2]

    def peak(self):
        vals = self._values()
        if vals:
            return max(vals)
        return self.raw if self.raw is not None else read_temp()

    def mean(self):
        vals = self._values()
        return sum(vals) / len(vals) if vals else read_temp()


# ---------------------------------------------------------------------------
# 采样线程：只读 /proc 与温度，不写业务数据
# ---------------------------------------------------------------------------
class Sampler(threading.Thread):
    def __init__(self, app):
        super().__init__(name='resource-sampler', daemon=True)
        self.app = app
        self.stop_event = threading.Event()
        self.proc_norm_10s = 0.0
        self.sys_pct_10s = 0.0
        self.last_temp = None
        self._prev_proc = _read_proc_cpu()
        self._prev_t = time.monotonic()

    def run(self):
        prev_proc = _read_proc_cpu()
        prev_t = time.monotonic()
        prev_total, prev_idle = _read_sys_cpu()
        last_write = time.monotonic()
        self.app.write_sample(0.0, 0.0, 0.0, self.app.db_count, self.app.db_chunks,
                              note='start')
        while not self.stop_event.wait(10.0):
            now = time.monotonic()
            try:
                cur_proc = _read_proc_cpu()
                dt = max(now - prev_t, 1e-6)
                proc_pct = (cur_proc - prev_proc) / dt * 100.0
                proc_norm = proc_pct / MACHINE_CPUS
                total, idle = _read_sys_cpu()
                dtot = max(total - prev_total, 1)
                didle = max(idle - prev_idle, 0)
                sys_pct = (1.0 - didle / dtot) * 100.0
                self.proc_norm_10s = proc_norm
                self.sys_pct_10s = sys_pct
                self.last_temp = read_temp()
                prev_proc, prev_t = cur_proc, now
                prev_total, prev_idle = total, idle
                if now - last_write >= max(self.app.sample_every - 0.5, 5.0):
                    self.app.write_sample(proc_pct, proc_norm, sys_pct,
                                          self.app.db_count, self.app.db_chunks)
                    last_write = now
            except Exception as e:
                log(f'[warn] 采样失败: {e}')
        # 退出前补一条最终采样（用最后一段真实增量，避免短跑显示 0%）
        try:
            now = time.monotonic()
            cur_proc = _read_proc_cpu()
            dt = max(now - prev_t, 1e-6)
            proc_pct = (cur_proc - prev_proc) / dt * 100.0
            proc_norm = proc_pct / MACHINE_CPUS
            total, idle = _read_sys_cpu()
            dtot = max(total - prev_total, 1)
            didle = max(idle - prev_idle, 0)
            sys_pct = (1.0 - didle / dtot) * 100.0
            self.app.write_sample(proc_pct, proc_norm, sys_pct,
                                  self.app.db_count, self.app.db_chunks,
                                  note='final')
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 主程序
# ---------------------------------------------------------------------------
class TempLimitExceeded(RuntimeError):
    pass


class EngineBroken(RuntimeError):
    """OCR 引擎在本进程内已经坏到救不回来——只能换一个新进程（ADR-64）。"""
    pass


def _final_status(ing):
    """退出时写哪个状态。engine_error 不能被 finished 盖掉（ADR-64）。"""
    if getattr(ing, 'engine_broken', False):
        return 'engine_error'
    if ing.overheat or ing.stop_event.is_set():
        return 'stopped'
    return 'timeout' if ing.timed_out else 'finished'


class BulkIngest:
    def __init__(self, args):
        self.args = args
        self.sample_every = max(5.0, float(args.sample_every))
        self.stop_event = threading.Event()
        self.overheat = False
        self.timed_out = False
        self.started_at = time.time()
        self.deadline = (self.started_at + args.minutes * 60) if args.minutes else None
        self.temp_limit = args.temp_limit
        self.temp_raw_abort = args.temp_raw_abort
        self.cool_temp = getattr(args, 'cool_temp', 70.0)
        self.resume_temp = getattr(args, 'resume_temp', 68.0)
        self._temp_warned = False
        self._raw_warn_ts = 0.0
        self._hot_cool_count = 0
        # OCR 引擎连续异常次数：到 OCR_ENGINE_STREAK_LIMIT 就退出换进程（ADR-64）
        self._engine_streak = 0
        self.engine_broken = False

        self.shard_total = max(1, int(getattr(args, 'shards', 1)))
        self.shard_idx = int(getattr(args, 'shard', 1)) - 1
        if not (0 <= self.shard_idx < self.shard_total):
            raise ValueError(f'--shard 必须在 1..{self.shard_total} 之间')
        self.multi = self.shard_total > 1
        suffix = f'.shard{self.shard_idx}' if self.multi else ''
        self.lock_file = (os.path.join(DATA_DIR, f'.bulk_ingest{suffix}.lock'))
        self.pid_file = os.path.join(LOG_DIR, f'bulk_ingest{suffix}.pid')
        self.state_file = os.path.join(DATA_DIR,
                                       f'bulk_ingest_state{suffix}.json')
        self.sample_csv = os.path.join(LOG_DIR,
                                       f'bulk_ingest_samples{suffix}.csv')
        self.sample_jsonl = os.path.join(LOG_DIR,
                                         f'bulk_ingest_samples{suffix}.jsonl')
        self.shard_map = None
        self.max_rss_mb = float(getattr(args, 'max_rss_mb', 0) or 0)
        self._trim_counter = 0

        self.db_sources = set()
        self.db_count = 0
        self.db_chunks = 0
        self.run_ok = 0
        self.run_fail = 0
        self.run_deferred = 0
        self.run_done = 0
        self.dup_skipped = 0        # 同内容已入库（换名/换目录的重复）跳过数
        self._cg_state = None       # content_guard 惰性状态（库内大小分组 + 模块）
        self.run_ocr_pages = 0      # 本轮累计识别页数：doctor 按页外推剩余时间（Q-52）
        self.total_todo = 0
        self.current_file = ''
        self.last_cpu_norm = 0.0
        self.sampler = None
        self.tempmon = None
        self._encoder = None
        self._stage = {}
        self.last_chunk_info = (0, 0, False)

        self.failed = JsonStore(FAILED_FILE, 'failed')
        self.ocrq = JsonStore(OCR_QUEUE_FILE, 'items')
        self.lock = None

    # ---------------- 温度 / 停止 ----------------
    def trip_overheat(self, reason):
        """全局过热：写共享标志，其他 worker 与守护脚本看到后一起停。"""
        self.overheat = True
        self.stop_event.set()
        try:
            ru.write_json(OVERHEAT_FLAG, {
                'pid': os.getpid(),
                'shard': self.shard_idx,
                'reason': str(reason)[:300],
                'temp': read_temp(),
                'time': now_iso(),
            })
        except Exception as e:
            log(f'[warn] 写全局过热标志失败: {e}')
        raise TempLimitExceeded(reason)

    def check_temp(self, where=''):
        """主动热控：原始 DTS 达到 cool_temp 就降速冷却，目标稳定 <68°C。

        与旧版的区别：旧版等到“持续温度 70°C”才冷却 15s×2，冷却时吞吐断崖、
        且瞬时温度早已冲到 73°C+。新版每 3s 采样一次，达到 66°C 立即小睡，
        回落到 63°C 就继续，形成平滑占空比，避免大幅振荡。
        """
        if os.path.exists(OVERHEAT_FLAG):
            self.stop_event.set()
            log(f'[TEMP] 检测到全局过热标志，跟随停止 {where}')
            raise TempLimitExceeded('其他 worker 已触发全局温度保护')

        raw = read_temp()
        if raw is None:
            return None
        # 硬保护只看原始值，阈值留足余量；本机 DTS 偶发 +20°C 假尖峰，不能用于日常控温
        if raw >= self.temp_raw_abort:
            log(f'[TEMP] 温度 {raw:.1f}°C ≥ 硬上限 '
                f'{self.temp_raw_abort:.1f}°C，立即停止！{where}')
            self.trip_overheat(f'温度 {raw:.1f}°C 超过 {self.temp_raw_abort:.1f}°C')

        # 控温用 5s 中位数：过滤毫秒级毛刺，只对真实热积累降速
        steady = (self.tempmon.median_window(5.0) if self.tempmon
                  else read_temp())
        if steady is None:
            return raw
        if steady < self.cool_temp:
            self._temp_warned = False
            return raw

        t0 = time.time()
        while time.time() - t0 < 45:
            log(f'[TEMP] 5s中位 {steady:.1f}°C ≥ 冷却阈值 '
                f'{self.cool_temp:.0f}°C，降温 {where}')
            time.sleep(1)
            raw = read_temp()
            steady = (self.tempmon.median_window(5.0) if self.tempmon
                      else read_temp())
            if steady is None or steady <= self.resume_temp:
                break
        if steady is not None and steady >= self.temp_limit:
            log(f'[TEMP] 冷却后 5s中位仍有 {steady:.1f}°C ≥ 硬上限 '
                f'{self.temp_limit:.1f}°C，停止！{where}')
            self.trip_overheat(f'5s中位温度 {steady:.1f}°C 超过 {self.temp_limit:.1f}°C')
        return raw

    def cpu_gate(self, where=''):
        """CPU 水位闸门：整机忙碌率超目标就让出 CPU，别把机器占死。

        为什么必须单独一道，而不是只靠 nice：
            nice 只在「有别的进程要跑」时才有意义，而且 CPU 饱和时是**平均分**——
            8 核跑满后，网页、SSH、DSH 各分到的只是残羹。实测本机出现过
            1.27 亿次被迫上下文切换（nonvoluntary），页面卡到打不开。
        这里改成主动让路：超过水位就睡，让出的是实打实的时间片，比 nice 硬。

        水位 = args.cpu_watermark（整机百分比，默认 70）；
        0 表示关闭（留给「今晚必须跑完」的场景）。
        """
        target = float(getattr(self.args, 'cpu_watermark', 0) or 0)
        if target <= 0:
            return None
        pct = system_cpu_pct(0.3)
        if pct is None or pct <= target:
            return pct
        # 线性退避：超得越多睡得越久，上限 20s，避免一晚上都在睡
        over = min(1.0, (pct - target) / max(target, 1.0))
        nap = 1.0 + over * 19.0
        log(f'[cpu] 整机 {pct:.0f}% > 水位 {target:.0f}%，让出 {nap:.0f}s {where}')
        end = time.time() + nap
        while time.time() < end and not self.stop_event.is_set():
            time.sleep(min(1.0, end - time.time()))
        return pct

    def request_stop(self, reason=''):
        if not self.stop_event.is_set():
            log(f'[stop] 收到停止请求 {reason}，当前文档完成后退出…')
        self.stop_event.set()

    def deadline_reached(self):
        return bool(self.deadline and time.time() >= self.deadline)

    # ---------------- 去重 / 扫描 ----------------
    def scan_files(self):
        out = []
        # 下架名单：用户从库里删掉的来源，扫描阶段就跳过，否则下一轮会原样灌回来
        try:
            import unlisted as _unl
            _unlisted = _unl.load()
        except Exception:
            _unlisted = {}
        for p, rel in docroots.walk():
            fn = os.path.basename(p)
            ext = os.path.splitext(fn)[1].lower()
            if ext not in EXTS:
                continue
            if _unlisted and rel in _unlisted:
                continue
            try:
                size = os.path.getsize(p)
            except OSError:
                continue
            if size <= 0:
                continue
            out.append((p, ext, size))
        return out

    def ensure_shard_map(self):
        """多进程模式下确定文件->分片映射（LPT 按预期耗时均衡）。

        映射首次计算后冻结到 data/.bulk_ingest_shardmap.<N>.json，后续 worker
        和重启都复用它，保证整个批次中同一文件永远只属于一个分片；运行期间
        新出现的文件用稳定哈希兜底，也不会被重复处理。
        """
        if not self.multi or self.shard_map is not None:
            return
        n = self.shard_total
        map_file = os.path.join(DATA_DIR, f'.bulk_ingest_shardmap.{n}.json')
        all_files = self.scan_files()
        with ru.FileLock(map_file + '.lock', timeout=60):
            raw = ru.read_json(map_file, None)
            owner = raw.get('owner') if isinstance(raw, dict) else None
            if isinstance(owner, dict) and owner:
                per = self._pending_pages_by_shard(owner, n)
                if needs_rebalance(per, n):
                    log('[shard] 剩余工作失衡（页数 %s，差 %.0f%%），按当前剩余重算分片映射'
                        % ('/'.join(str(int(x)) for x in per),
                           balance_skew(per, n) * 100))
                    owner = None          # 落到下面的重新生成分支
            if not isinstance(owner, dict) or not owner:
                weights = self._shard_weights(all_files)
                owner = assign_shards(all_files, n, weights=weights)
                ru.write_json(map_file, {
                    'version': 1,
                    'shards': n,
                    'files': len(all_files),
                    'created': now_iso(),
                    'weighted': True,
                    'owner': owner,
                })
                log(f'[shard] 已生成并冻结分片映射 {map_file}（{len(owner)} 个文件）')
            else:
                log(f'[shard] 复用已冻结分片映射 {map_file}（{len(owner)} 个文件）')
        self.shard_map = owner
        mine = sum(1 for v in owner.values() if v == self.shard_idx)
        per = self._pending_pages_by_shard(owner, n)
        log(f'[shard] {self.shard_idx + 1}/{n} 分到 {mine} 个文件（分片互斥）'
            f'，剩余页数分布 {"/".join(str(int(x)) for x in per)}')

    def _pending_pages_by_shard(self, owner, n):
        """按当前冻结映射，各分片还剩多少「页」要 OCR（没在队列里的算 0）。"""
        q = self.ocrq.data or {}
        try:
            cap = int(self.args.ocr_max_pages or 0)
        except (TypeError, ValueError):
            cap = 0
        per = [0] * n
        for rel, k in owner.items():
            if rel not in q or not (0 <= k < n):
                continue
            try:
                pages = int((q.get(rel) or {}).get('pages') or 1)
            except (TypeError, ValueError):
                pages = 1
            per[k] += max(1, min(pages, cap) if cap > 0 else pages)
        return per

    def _shard_weights(self, all_files):
        """把「预期耗时」折成同一个可比较的权重，供 assign_shards 做 LPT。

        - 在 OCR 队列里的文件：按页数（1 页 ≈ 40MB 当量）。实测 65 秒/页，
          页数与耗时近线性，字节数则完全不相关（发票扫描 1 页 3MB、报告 10 页 2MB）。
        - 其余文件：只留单篇固定开销。文字层 PDF/Word 解析是秒级，且今天这一类
          已经清零，不该为了它去牺牲 OCR 侧的均衡。
        """
        q = self.ocrq.data or {}
        try:
            cap = int(self.args.ocr_max_pages or 0)
        except (TypeError, ValueError):
            cap = 0
        weights = {}
        for p, _ext, _size in all_files:
            rel = rel_of(p)
            if rel not in q:
                weights[rel] = 262144.0
                continue
            try:
                pages = int((q.get(rel) or {}).get('pages') or 1)
            except (TypeError, ValueError):
                pages = 1
            pages = max(1, min(pages, cap) if cap > 0 else pages)
            weights[rel] = 40000000.0 * pages
        return weights

    def in_my_shard(self, rel):
        if not self.multi:
            return True
        if self.shard_map is None:
            self.ensure_shard_map()
        k = self.shard_map.get(rel)
        if k is None:
            # 清单变动（新文件）时用稳定哈希兜底，仍保证只有一个分片处理
            import zlib
            k = zlib.crc32(rel.encode('utf-8')) % self.shard_total
        return k == self.shard_idx

    def build_todo(self):
        all_files = self.scan_files()
        log(f'[scan] workdocs 文件总数={len(all_files)}')
        self.ensure_shard_map()

        try:
            self.db_sources = set(wiki.all_sources())
        except Exception as e:
            log(f'[warn] all_sources 失败，按空库继续: {e}')
            self.db_sources = set()
        self.db_count = len(self.db_sources)
        try:
            self.db_chunks = wiki.stats(fresh=True).get('chunks', 0)
        except Exception:
            self.db_chunks = 0
        log(f'[dedupe] 向量库真实来源={self.db_count}（唯一依据 wiki_engine.all_sources()，'
            f'不读 night_state.json）')

        ext_filter = {('.' + e.strip().lower().lstrip('.'))
                      for e in (getattr(self.args, 'ext', '') or '').split(',')
                      if e.strip()}
        refresh = bool(getattr(self.args, 'refresh', False)) and bool(ext_filter)
        reindex_truncated = bool(getattr(self.args, 'reindex_truncated', False))
        truncated_sources = db_truncated_sources() if reindex_truncated else set()
        if reindex_truncated:
            log(f'[truncate-fix] 库内被 70 块上限截断的来源={len(truncated_sources)}，'
                f'本轮只重索引这些文档')
        todo = []
        skipped_db = skipped_failed = skipped_othershard = skipped_ext = 0
        for p, ext, size in all_files:
            rel = rel_of(p)
            if reindex_truncated and rel not in truncated_sources:
                skipped_ext += 1
                continue
            if ext_filter and ext not in ext_filter:
                skipped_ext += 1
                continue
            if not self.in_my_shard(rel):
                skipped_othershard += 1
                continue
            if rel in self.db_sources:
                if not refresh and not reindex_truncated:
                    skipped_db += 1
                    continue
                # refresh / 截断重索引：已入库的也重新解析（ingest_text 先删旧块再写）
            if rel in self.failed:
                skipped_failed += 1
                continue
            if ext == '.pdf' and rel in self.ocrq:
                # 已在 OCR 队列，普通阶段不再重复扫描解析
                continue
            todo.append((rel, p, ext, size))

        # 同内容守卫：上面判的是「这个路径在不在库里」，换个名字/换个目录的同一份
        # 资料照样会重跑（一本书两小时 OCR）。这里按内容哈希再拦一道：大小唯一的
        # 文件连读盘都不做，只有大小撞上的才算 sha256。
        if todo and not refresh and not reindex_truncated:
            todo = [t for t in todo if not self.is_content_dup(t[0], t[1])]

        # 先小后大、文档类优先、PDF 最后；让验证时数字快速可见
        todo.sort(key=lambda x: (PRIORITY.get(x[2], 8), x[3], x[0]))
        if self.args.limit:
            todo = todo[:self.args.limit]
        self.total_todo = len(todo)
        log(f'[todo] 已入库跳过={skipped_db} 失败跳过={skipped_failed} '
            f'其他分片={skipped_othershard} 非目标类型={skipped_ext} '
            f'同内容跳过={self.dup_skipped} 刷新={int(refresh)} '
            f'OCR排队={len(self.ocrq.data)} 本分片待处理={self.total_todo}')
        return todo

    def is_content_dup(self, rel, path):
        """库里已有同内容的另一份吗？有则返回那份的相对路径（并记一条日志）。

        只在必要时读盘：先把库里来源按大小分好组，大小没有同伙的直接返回，
        真撞上了才算 sha256（哈希缓存按「路径+大小+mtime」失效）。
        """
        st = getattr(self, '_cg_state', None)
        if st is None:
            try:
                import content_guard as _cg
                st = (_cg, _cg.indexed_sizes(WORKDOCS, self.db_sources, abs_of=docroots.abs_of))
            except Exception as e:            # noqa: BLE001
                log(f'[warn] 同内容守卫不可用，按原样继续: {e}')
                st = (None, None)
            self._cg_state = st
        cg, size_map = st
        if cg is None:
            return None
        try:
            size = os.path.getsize(path)
            twin = cg.find_dup(path, size, size_map, WORKDOCS, rel_of=docroots.rel_of)
        except OSError:
            return None
        except Exception as e:                # noqa: BLE001
            log(f'[warn] 同内容判重失败({rel}): {e}')
            return None
        if twin and twin != rel:
            self.dup_skipped += 1
            log(f'[dup] 同内容已入库，跳过: {rel}  ←  {twin}')
            return twin
        return None

    # ---------------- 采样 ----------------
    def write_sample(self, proc_pct, proc_norm, sys_pct, db_count, db_chunks,
                     note=''):
        # temp_c 为持续温度(10s中位数)；temp_raw/peak 保留原始 DTS 瞬时值
        if self.tempmon is not None:
            temp = self.tempmon.steady()
            temp_raw = self.tempmon.raw
            temp_peak = self.tempmon.peak()
        else:
            temp = temp_raw = temp_peak = read_temp()
        elapsed = time.time() - self.started_at
        row = {
            'time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'elapsed_s': round(elapsed, 1),
            'elapsed_min': round(elapsed / 60.0, 2),
            'note': note,
            'proc_cpu_pct': round(proc_pct, 1),
            'proc_cpu_norm_pct': round(proc_norm, 1),
            'system_cpu_pct': round(sys_pct, 1),
            'temp_c': temp,
            'temp_raw_c': temp_raw,
            'temp_peak_10s_c': temp_peak,
            'db_sources': db_count,
            'db_chunks': db_chunks,
            'run_ok': self.run_ok,
            'run_fail': self.run_fail,
            'run_deferred': self.run_deferred,
            'rss_mb': round(_read_rss_mb(), 1),
            'threads': _read_threads(),
            'shard': self.shard_idx + 1,
            'shards': self.shard_total,
        }
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            new = not os.path.exists(self.sample_csv)
            with open(self.sample_csv, 'a', encoding='utf-8') as f:
                if new:
                    f.write(','.join(row.keys()) + '\n')
                f.write(','.join('' if v is None else str(v)
                                 for v in row.values()) + '\n')
                f.flush()
                os.fsync(f.fileno())
            with open(self.sample_jsonl, 'a', encoding='utf-8') as f:
                f.write(json.dumps(row, ensure_ascii=False) + '\n')
                f.flush()
        except OSError as e:
            log(f'[warn] 写采样失败: {e}')
        log(f"[sample] shard={self.shard_idx + 1}/{self.shard_total} "
            f"t=+{row['elapsed_min']:.1f}min "
            f"CPU={row['proc_cpu_pct']:.1f}%(单核口径)="
            f"{row['proc_cpu_norm_pct']:.1f}%(整机8核口径) "
            f"系统CPU={row['system_cpu_pct']:.1f}% "
            f"温度={row['temp_c'] if row['temp_c'] is not None else '?'}°C"
            f"(持续/10s中位; 原始峰值={row['temp_peak_10s_c']}°C) "
            f"入库={db_count}(+{self.run_ok}) 块={db_chunks} "
            f"RSS={row['rss_mb']:.0f}MB 线程={row['threads']}")

    # ---------------- 入库 ----------------
    def get_encoder(self):
        """优先 ONNX Runtime FP32（与 torch 向量逐位一致），失败回退 torch。"""
        if self._encoder is not None:
            return self._encoder
        enc = None
        backend = getattr(self.args, 'embed_backend', 'onnx')
        if backend != 'torch':
            try:
                import embed_onnx
                enc = embed_onnx.make_encoder(
                    config.MODEL_PATH, config.ONNX_MODEL_PATH, threads=THREADS)
            except Exception as e:
                log(f'[embed] ONNX 初始化失败，回退 torch: {e}')
        if enc is not None:
            log(f'[embed] ONNX Runtime FP32 已启用 threads={THREADS} '
                f'({os.path.basename(config.ONNX_MODEL_PATH)})')
        else:
            enc = wiki.get_model()
            log(f'[embed] 使用 torch SentenceTransformer threads={THREADS}')
        self._encoder = enc
        return enc

    def ingest_text(self, text, rel, ext, meta):
        """一次性批量编码 + 单次事务写 LanceDB。

        关键优化（相对旧版）：
          * 块大小 800 字（旧 600），块数减少约 25%；
          * 默认不设块数上限，长文档全文入库（只受 --max-text-chars 文本上限约束）；
          * 大文档也按 batch_size 批量编码（旧版 >4 块就退化成逐块 + sleep）。
        """
        t0 = time.time()
        enc = self.get_encoder()
        chunks = wiki.chunk_text(text, max_len=self.args.chunk_size,
                                 overlap=self.args.chunk_overlap)
        total_chunks = len(chunks)
        max_chunks = int(getattr(self.args, 'max_chunks', 0) or 0)
        truncated = max_chunks > 0 and total_chunks > max_chunks
        if truncated:
            chunks = chunks[:max_chunks]
            meta = dict(meta)
            meta.update({'truncated': True, 'chunks_total': total_chunks,
                         'chunks_kept': len(chunks)})
        self._stage['chunk'] = time.time() - t0

        batch = max(1, min(len(chunks), int(self.args.batch_size)))
        now = now_iso()
        rows = []
        t_emb = time.time()
        for start in range(0, len(chunks), batch):
            self.check_temp('(embedding)')
            part = chunks[start:start + batch]
            vecs = enc.encode(part, batch_size=len(part),
                              show_progress_bar=False)
            for j, (c, v) in enumerate(zip(part, vecs)):
                idx = start + j
                rows.append({
                    'id': wiki.make_id(rel, idx),
                    'source': rel,
                    'doc_type': ext.lstrip('.'),
                    'chunk_idx': idx,
                    'chunk_total': len(chunks),
                    'text': c,
                    'vector': v.tolist(),
                    'ingested_at': now,
                    'meta': json.dumps(meta, ensure_ascii=False),
                })
            if start + batch < len(chunks):
                # 只做轻量让出；温度由下一轮 check_temp 的主动降温保证
                if self.args.batch_sleep > 0:
                    time.sleep(self.args.batch_sleep)
        self._stage['embed'] = time.time() - t_emb
        if not rows:
            raise ValueError('没有可入库的文本块')

        t_w = time.time()
        with ru.FileLock(wiki.WRITE_LOCK, timeout=180):
            db = wiki.get_db()
            name = wiki.table_name()
            if name in db.table_names():
                tbl = db.open_table(name)
                try:
                    tbl.delete(f"source = {ru.sql_quote(rel)}")
                except Exception as e:
                    log(f'[warn] 删除旧版本失败 {rel}: {e}')
                tbl.add(rows)
            else:
                db.create_table(name, data=rows)
        self._stage['write'] = time.time() - t_w
        self.last_chunk_info = (len(rows), total_chunks, truncated)
        wiki.bump_version()
        wiki._invalidate_stats()
        return len(rows), truncated, total_chunks

    def process_one(self, rel, path, ext):
        max_chars = self.args.max_text_chars
        t_ex = time.time()
        text, pages = extract_text(path, ext, max_chars, self.args.max_pdf_pages)
        text = normalize_text(text)
        self._stage = {'extract': time.time() - t_ex}
        if len(text) > max_chars:
            text = text[:max_chars]
        chars = len(text)

        if ext == '.pdf':
            per_page = chars / pages if pages else 0
            if chars < PDF_TEXT_MIN_TOTAL or per_page < PDF_TEXT_MIN_PER_PAGE:
                # 扫描件要进 OCR 队列（一份 10~30 分钟）：入队前先确认它不是
                # 库里已有的同一份——同一本书换个名字被 OCR 两遍，是 12-07 夜里
                # 浪费掉 44% 算力的直接原因。
                if self.is_content_dup(rel, path):
                    return 'dup', 0, '同内容已入库'
                if rel not in self.ocrq:
                    self.ocrq.add(rel, {
                        'size': os.path.getsize(path),
                        'pages': pages,
                        'chars': chars,
                        'added': now_iso(),
                    })
                return 'deferred', 0, f'无文字层({pages}页/{chars}字)→OCR队列'

        if chars < MIN_CHARS:
            raise ValueError(f'解析结果过短({chars}字)')

        meta = {'original': path, 'filename': os.path.basename(path),
                'size': os.path.getsize(path)}
        n_chunks, truncated, total_chunks = self.ingest_text(text, rel, ext, meta)
        self.organize_after_ingest(rel, path, text)
        if truncated:
            log(f'[warn] {os.path.basename(path)} 分块 {total_chunks} > '
                f'{self.args.max_chunks}，仅保留前 {n_chunks} 块')
        return 'ok', n_chunks, f'{n_chunks}块/{chars}字'

    def organize_after_ingest(self, rel, path, text):
        """S-617：文档解析入库成功后，立刻写一份按固定大类/年份整理的副本。

        整理失败不能影响已经成功的入库；只记日志，后续可批量补整理。
        """
        root = getattr(config, 'KNOWLEDGE_ROOT', '') or ''
        if not root:
            return
        try:
            import organizer
            rec = organizer.organize_file(path, root=root, source_hint=rel, text=text)
            if rec.get('state') == 'pending':
                log('[organize] 进待确认: %s（%s）' % (rel, rec.get('reason') or ''))
        except Exception as e:  # noqa: BLE001
            log('[organize] 整理副本失败 %s: %s' % (rel, e))

    # ---------------- OCR ----------------
    def ocr_pdf(self, path):
        """逐页渲染 + OCR；每页 sleep，温度逐页检查。"""
        if plat.IS_MAC:
            # macOS 没有 paddle，也没有 PaddleOCR 需要的 PIL：整份交给
            # ocr_engine.ocr_pdf（它内部走系统 Vision，签名与返回值保持一致）。
            import ocr_engine
            import fitz
            with fitz.open(path) as _d:
                total_pages = len(_d)
            n_pages = min(total_pages, self.args.ocr_max_pages)
            text = ocr_engine.ocr_pdf(path, max_pages=n_pages)
            return text, n_pages, total_pages
        configure_paddle()
        import ocr_engine
        import fitz
        from PIL import Image  # noqa: F401  (PaddleOCR 内部依赖)
        ocr = ocr_engine.get_ocr()
        configure_paddle()  # 模型初始化后再确认一次线程数
        t0 = time.time()
        timeout = int(os.environ.get('RAG_OCR_TIMEOUT', '300'))
        out = []
        tmpdir = tempfile.mkdtemp(prefix='ocr_')
        doc = None
        try:
            doc = fitz.open(path)
            n = min(len(doc), self.args.ocr_max_pages)
            for i in range(n):
                self.check_temp(f'(OCR p{i + 1})')
                if time.time() - t0 > timeout:
                    log(f'[ocr] 超时 {timeout}s，返回已识别部分: {os.path.basename(path)}')
                    break
                pix = doc[i].get_pixmap(dpi=int(os.environ.get("RAG_OCR_DPI", "150")))
                img = os.path.join(tmpdir, f'p{i}.png')
                pix.save(img)
                try:
                    txt = ocr_engine.ocr_image(img)
                finally:
                    try:
                        os.unlink(img)
                    except OSError:
                        pass
                if txt and txt.strip():
                    out.append(txt.strip())
                time.sleep(self.args.ocr_page_sleep)
                # 逐页过水位闸：一份扫描件可能 10~40 分钟，只在文档之间检查等于不检查
                self.cpu_gate(f'(OCR p{i + 1})')
            return '\n\n'.join(out), n, len(doc)
        finally:
            if doc is not None:
                doc.close()
            shutil.rmtree(tmpdir, ignore_errors=True)

    def process_ocr_queue(self):
        queue = list(self.ocrq.data.keys())
        if not queue:
            log('[ocr] OCR 队列为空')
            return
        if self.args.no_ocr:
            log(f'[ocr] 跳过 OCR 队列（--no-ocr），仍有 {len(queue)} 份等待')
            return
        # 只保留尚未入库、未失败的；多进程时只取本分片负责的，避免重复 OCR
        kept = []
        for r in queue:
            if r in self.db_sources:
                # 已经在库里（别的路径先进去的），这条是陈账，直接从队列里删掉。
                # 2026-12-07 审计：以前只是悄悄跳过、不删，7 条陈账在队列里躺了两天，
                # 每一轮都报「OCR排队=7」却一份也不处理，体检一直显示 7 份待识别。
                self.ocrq.pop(r)
            elif r not in self.failed and self.in_my_shard(r):
                kept.append(r)
        queue = kept
        log(f'[ocr] 开始处理 OCR 队列：{len(queue)} 份（单进程串行，OCR 线程 {THREADS}，缓存 {os.environ.get("PADDLE_HOME")}）')
        todo = []
        for rel in queue:
            p = docroots.abs_of(rel)
            if not os.path.exists(p):
                self.ocrq.pop(rel)
                continue
            # 队列里也可能是「同一份扫描件换了名字」的两条：OCR 之前再挡一次，
            # 否则一份 10~30 分钟的识别白跑。
            if self.is_content_dup(rel, p):
                self.ocrq.pop(rel)
                continue
            todo.append((rel, p))
        if self.args.ocr_limit:
            todo = todo[:self.args.ocr_limit]
        total = len(todo)
        # total_todo 必须写进实例，否则状态文件里是 0，前端算不出 OCR 阶段进度
        self.total_todo = total
        for i, (rel, p) in enumerate(todo, 1):
            if self.stop_event.is_set() or self.deadline_reached():
                break
            t0 = time.time()
            self.current_file = rel
            # 立刻落一次状态：一份扫描件要 OCR 10~30 分钟，等它跑完再写，
            # 首页进度条这段时间只能显示「启动中」，看不到正在啃哪份。
            self.save_state('running')
            try:
                self.check_temp('(before OCR)')
                text, n_pages, total_pages = self.ocr_pdf(p)
                text = normalize_text(text)
                if len(text) < MIN_CHARS:
                    raise ValueError(f'OCR 结果过短({len(text)}字, {n_pages}/{total_pages}页)')
                n_chunks, truncated, total_chunks = self.ingest_text(
                    text, rel, '.pdf',
                    {'original': p, 'filename': os.path.basename(p),
                     'size': os.path.getsize(p), 'ocr': True,
                     'ocr_pages': n_pages, 'pdf_pages': total_pages})
                self.organize_after_ingest(rel, p, text)
                self.run_ok += 1
                self.db_count = len(self.db_sources) + self.run_ok
                self.db_chunks += n_chunks
                self.run_ocr_pages += n_pages
                self.ocrq.pop(rel)
                self._engine_streak = 0
                log(f'[OCR {i}/{total}] ✓ {os.path.basename(p)[:50]} | '
                    f'{n_chunks}块 | {time.time() - t0:.1f}s')
            except TempLimitExceeded:
                self.stop_event.set()
                break
            except Exception as e:
                err = str(e)[:300]
                if is_engine_error(err):
                    # 引擎半初始化/内存不足/缓存不可写：不是文档问题，留在队列下次重试
                    self.run_deferred += 1
                    self._engine_streak += 1
                    log(f'[OCR {i}/{total}] ↻ {os.path.basename(p)[:50]} | '
                        f'引擎异常（本进程连续第 {self._engine_streak} 次），已重置待重试 | {err[:80]}')
                    reset_paddle()
                    if self._engine_streak >= OCR_ENGINE_STREAK_LIMIT:
                        # 进程内重置救不回来（C 扩展全局状态清不掉），退出换新进程
                        log(f'[ocr] 引擎连续异常 {self._engine_streak} 次，进程内无法恢复，'
                            f'退出本次运行由守护/cron 重启（队列已保留，不会丢）')
                        self.engine_broken = True
                        self.save_state('engine_error')
                        raise EngineBroken(err)
                else:
                    self._engine_streak = 0
                    self.run_fail += 1
                    self.ocrq.pop(rel)
                    self.failed.add(rel, {'error': err, 'time': now_iso(),
                                          'size': os.path.getsize(p), 'stage': 'ocr'})
                    log(f'[OCR {i}/{total}] ✗ {os.path.basename(p)[:50]} | {err[:80]} | '
                        f'{time.time() - t0:.1f}s（已记录，不再重试）')
            self.run_done += 1
            self.save_state('running')
            time.sleep(self.args.doc_sleep)
        # 队列跑完/被中断都放掉引擎，别让 1.1GB 的 paddle 常驻到进程结束
        if total:
            release_paddle()
            log(f'[ocr] 队列处理结束，已释放 OCR 引擎（RSS≈{_read_rss_mb():.0f}MB）')

    # ---------------- 状态 ----------------
    def save_state(self, status):
        payload = {
            'version': 2,
            'pid': os.getpid(),
            'status': status,
            'started_at': datetime.fromtimestamp(self.started_at).isoformat(timespec='seconds'),
            'updated_at': now_iso(),
            'db_sources': self.db_count,
            'db_chunks': self.db_chunks,
            'db_sources_source': 'wiki_engine.all_sources()',
            'dedupe_file': None,
            'total_todo': self.total_todo,
            'run_done': self.run_done,
            'run_ok': self.run_ok,
            'run_fail': self.run_fail,
            'run_deferred': self.run_deferred,
            'ocr_pages': self.run_ocr_pages,
            'failed_total': len(self.failed.data),
            'ocr_queue': len(self.ocrq.data),
            'current_file': self.current_file,
            'cpu_norm_pct_last10s': round(self.last_cpu_norm, 1),
            'temp_c': (self.tempmon.steady() if self.tempmon is not None
                       else read_temp()),
            'shard': self.shard_idx + 1,
            'shards': self.shard_total,
        }
        try:
            ru.write_json(self.state_file, payload)
        except OSError as e:
            log(f'[warn] 写状态失败: {e}')

    # ---------------- 预热 ----------------
    def warmup(self):
        """预加载 BGE 模型并等待降温。

        模型首次加载是短时突发（约 3 秒），若和计时窗口重叠，会让温度瞬间
        冲到 70°C。这里用 1 线程加载，随后等温度回落到安全区，再开始计时。
        预热不计入 --minutes 的 10 分钟。
        """
        if self.args.no_warmup or self.args.ocr_only:
            self.reset_clock()
            return
        log(f'[warmup] 预加载 BGE 模型（1 线程，温度={read_temp()}°C）…')
        try:
            import torch
            torch.set_num_threads(1)
        except Exception:      # noqa: BLE001
            torch = None
        try:
            enc = self.get_encoder()
            enc.encode(['预热'], batch_size=1, show_progress_bar=False)
            log(f'[warmup] 模型就绪，温度={read_temp()}°C')
        finally:
            if torch is not None:
                torch.set_num_threads(THREADS)
        # 预热等待阈值跟随 --resume-temp: 本机空载就有 57-60°C, 硬编码 64°C
        # 会让每次预热白等满 240 秒(实测温度 65-71°C 根本降不到 64)。
        target = float(self.resume_temp)
        t0 = time.time()
        while time.time() - t0 < 240 and not self.stop_event.is_set():
            t = read_temp()
            if t is None or t <= target:
                break
            log(f'[warmup] 温度 {t:.1f}°C > {target:.0f}°C，等待降温…')
            time.sleep(10)
        log(f'[warmup] 预热完成，温度={read_temp()}°C，开始 10 分钟计时窗口')
        self.reset_clock()

    def reset_clock(self):
        self.started_at = time.time()
        self.deadline = (self.started_at + self.args.minutes * 60
                         if self.args.minutes else None)

    def trim_memory(self):
        """定期 gc + malloc_trim，缓解长时间运行的 RSS 缓慢增长。"""
        try:
            import gc
            gc.collect()
            import ctypes
            ctypes.CDLL('libc.so.6').malloc_trim(0)
        except Exception:
            pass

    # ---------------- 主循环 ----------------
    def run(self):
        # 单实例锁：每个分片一把独立的锁，分片之间互斥但可并行
        self.lock = ru.FileLock(self.lock_file, timeout=0)
        try:
            self.lock.acquire()
        except TimeoutError:
            print(f'[fatal] 分片 {self.shard_idx + 1}/{self.shard_total} 已有实例在运行，'
                  f'本进程退出。', flush=True)
            return 3
        if not self.multi:
            # 单进程模式启动时清掉历史过热标志，避免陈旧标志阻塞
            try:
                if os.path.exists(OVERHEAT_FLAG):
                    os.unlink(OVERHEAT_FLAG)
            except OSError:
                pass
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            with open(self.pid_file, 'w', encoding='utf-8') as f:
                f.write(str(os.getpid()))
        except OSError:
            pass

        self.tempmon = TempMonitor(hot_limit=self.cool_temp)
        self.tempmon.start()

        try:
            log('=' * 78)
            log(f'[start] bulk_ingest 启动 pid={os.getpid()} '
                f'分片={self.shard_idx + 1}/{self.shard_total} '
                f'线程={THREADS} 温度阈值={self.cool_temp:.0f}/{self.temp_limit:.0f}°C '
                f'绑核={self.args.cpus or "无"} 块大小={self.args.chunk_size} '
                f'块上限={self.args.max_chunks if self.args.max_chunks else "不限"} '
                f'batch={self.args.batch_size} '
                f'后端={self.args.embed_backend}')
            pin_cpus(self.args.cpus)
            configure_torch()

            if self.args.ocr_only:
                # OCR-only 模式：不扫描普通文档
                self.db_sources = set(wiki.all_sources())
                self.db_count = len(self.db_sources)
                try:
                    self.db_chunks = wiki.stats(fresh=True).get('chunks', 0)
                except Exception:
                    self.db_chunks = 0
                self.total_todo = len(self.ocrq.data)
                log(f'[dedupe] 向量库真实来源={self.db_count}；OCR 队列={self.total_todo}')
                self.sampler = Sampler(self)
                self.sampler.start()
                try:
                    self.process_ocr_queue()
                except EngineBroken:
                    pass          # 已 save_state('engine_error')，退出码 3 交给守护
            else:
                todo = self.build_todo()
                self.warmup()          # 预热 + 降温，随后才启动 10 分钟计时
                self.save_state('running')
                self.sampler = Sampler(self)
                self.sampler.start()

                for i, (rel, path, ext, size) in enumerate(todo, 1):
                    if self.stop_event.is_set() or self.deadline_reached():
                        break
                    self.current_file = rel
                    t0 = time.time()
                    self.save_state('running')
                    name = os.path.basename(rel)
                    status = 'ok'
                    chunks = 0
                    note = ''
                    try:
                        self.check_temp('(before doc)')
                        status, chunks, note = self.process_one(rel, path, ext)
                        elapsed = time.time() - t0
                        if status == 'ok':
                            self.run_ok += 1
                            self.db_count = len(self.db_sources) + self.run_ok
                            self.db_chunks += chunks
                            kept, total_c, cut = self.last_chunk_info
                            cut_note = (f'(裁自{total_c})' if cut else '')
                            st = self._stage or {}
                            print(f'[{i}/{self.total_todo}] ✓ {name[:60]} | '
                                  f'{chunks}块{cut_note} | {elapsed:.1f}s | '
                                  f'解析{st.get("extract", 0):.1f} '
                                  f'向量{st.get("embed", 0):.1f} '
                                  f'写库{st.get("write", 0):.1f}', flush=True)
                        elif status == 'dup':
                            # is_content_dup 里已经计过数、打过日志
                            print(f'[{i}/{self.total_todo}] = {name[:60]} | '
                                  f'同内容已入库，跳过', flush=True)
                        else:
                            self.run_deferred += 1
                            print(f'[{i}/{self.total_todo}] ↷ {name[:60]} | '
                                  f'OCR排队 | {elapsed:.1f}s', flush=True)
                    except TempLimitExceeded:
                        self.stop_event.set()
                        break
                    except Exception as e:
                        elapsed = time.time() - t0
                        err = str(e)[:300] or e.__class__.__name__
                        if is_engine_error(err):
                            self.run_deferred += 1
                            print(f'[{i}/{self.total_todo}] ↻ {name[:60]} | '
                                  f'引擎异常，待重试 | {err[:60]}', flush=True)
                            reset_paddle()
                        else:
                            self.run_fail += 1
                            self.failed.add(rel, {'error': err, 'time': now_iso(),
                                                  'size': size, 'stage': 'extract'})
                            print(f'[{i}/{self.total_todo}] ✗ {name[:60]} | '
                                  f'{err[:80]} | {elapsed:.1f}s（已记录，不再重试）',
                                  flush=True)
                    self.run_done += 1
                    self.last_cpu_norm = getattr(self.sampler, 'proc_norm_10s', 0.0)
                    if self.run_done % 3 == 0 or status != 'ok':
                        self.save_state('running')

                    # 内存守护 + 定期归还堆内存（长时间运行 RSS 会缓慢增长）
                    self._trim_counter += 1
                    if self._trim_counter % 50 == 0:
                        self.trim_memory()
                    if self.max_rss_mb and _read_rss_mb() > self.max_rss_mb:
                        log(f'[mem] RSS {_read_rss_mb():.0f}MB 超过 '
                            f'{self.max_rss_mb:.0f}MB 上限，本分片主动退出由守护重启')
                        self.stop_event.set()
                        break

                    # 每份文档处理完 sleep(1) 让系统喘息
                    # 旧版是「近10s整机 >17% 才多睡2s」—— 8 核机器上 17% 才 1.4 核，
                    # 等于永远不触发。改成统一水位闸，和 OCR 走同一套。
                    self.cpu_gate('(doc)')
                    time.sleep(self.args.doc_sleep)

                # 普通文档处理完且还有时间 -> 单独处理 OCR 队列
                if (not self.stop_event.is_set() and not self.deadline_reached()
                        and not self.args.no_ocr):
                    try:
                        self.process_ocr_queue()
                    except EngineBroken:
                        pass      # 同上：换进程重来，队列不丢

            self.current_file = ''
            self.timed_out = bool(self.deadline_reached()
                                  and not self.stop_event.is_set())
            self.save_state(_final_status(self))
        finally:
            if self.sampler is not None:
                self.sampler.stop_event.set()
                self.sampler.join(timeout=5)
            if self.tempmon is not None:
                self.tempmon.stop_event.set()
                self.tempmon.join(timeout=2)
            try:
                import content_guard as _cg
                _cg.flush_cache()      # 同内容守卫的哈希缓存落盘，下轮直接复用
            except Exception:          # noqa: BLE001
                pass
            try:
                self.save_state(_final_status(self))
            except Exception:
                pass
            try:
                if os.path.exists(self.pid_file):
                    with open(self.pid_file, 'r', encoding='utf-8') as f:
                        if f.read().strip() == str(os.getpid()):
                            os.unlink(self.pid_file)
            except OSError:
                pass
            self.lock.release()
            elapsed = time.time() - self.started_at
            log(f'[done] 本次运行 {elapsed / 60:.1f}min 成功={self.run_ok} '
                f'失败={self.run_fail} OCR排队={self.run_deferred} '
                f'向量库来源={self.db_count} 温度={read_temp()}°C')
            log('=' * 78)

        if self.overheat:
            return 2
        if self.engine_broken:
            return 3          # 引擎坏到进程内救不回来，让守护/cron 换新进程
        return 0


# ---------------------------------------------------------------------------
# --status
# ---------------------------------------------------------------------------
def print_status():
    all_files = []
    for p, _rel in docroots.walk():
        if os.path.splitext(p)[1].lower() in EXTS:
            all_files.append(p)
    db = set()
    chunks = 0
    try:
        db = set(wiki.all_sources())
        chunks = wiki.stats(fresh=True).get('chunks', 0)
    except Exception as e:
        print(f'[warn] 读取向量库失败: {e}')
    failed = JsonStore(FAILED_FILE, 'failed')
    ocrq = JsonStore(OCR_QUEUE_FILE, 'items')
    rels = {rel_of(p) for p in all_files}
    done = rels & db
    todo = [r for r in rels if r not in db and r not in failed]
    staged_ocr = [r for r in todo if r in ocrq]
    pending = [r for r in todo if r not in ocrq]
    state = ru.read_json(STATE_FILE, {}) or {}
    print('=' * 70)
    print(f'向量库真实来源：{len(db)}  总块数：{chunks}')
    print(f'workdocs 文件：{len(rels)}')
    print(f'workdocs 已入库：{len(done)}  未入库：{len(todo)}')
    print(f'  其中 普通待处理：{len(pending)}')
    print(f'  其中 OCR 队列中：{len(staged_ocr)}')
    print(f'失败清单（永久跳过）：{len(failed.data)}')
    if rels:
        print(f'workdocs 进度：{len(done) / len(rels) * 100:.2f}%')
    if state:
        print(f"最近运行：status={state.get('status')} pid={state.get('pid')} "
              f"updated={state.get('updated_at')} db={state.get('db_sources')} "
              f"本次成功={state.get('run_ok')} 温度={state.get('temp_c')}°C")
    # 多进程/分片状态汇总
    states = []
    for k in range(8):
        p = os.path.join(DATA_DIR, f'bulk_ingest_state.shard{k}.json')
        s = ru.read_json(p, None)
        if isinstance(s, dict):
            states.append(s)
    if states:
        print('-' * 70)
        print(f"分片实例：{len(states)} 个  "
              f"本次合计成功={sum(int(s.get('run_ok') or 0) for s in states)}  "
              f"失败={sum(int(s.get('run_fail') or 0) for s in states)}")
        for s in states:
            print(f"  shard {s.get('shard')}/{s.get('shards')} "
                  f"pid={s.get('pid')} status={s.get('status')} "
                  f"成功={s.get('run_ok')} 待处理={s.get('total_todo')} "
                  f"温度={s.get('temp_c')}°C 更新={s.get('updated_at')}")
    print('=' * 70)
    return 0


# ---------------------------------------------------------------------------
# 参数
# ---------------------------------------------------------------------------
def build_parser():
    import argparse
    ap = argparse.ArgumentParser(
        description='低占用、单进程、可断点续传的知识库批量入库程序')
    ap.add_argument('--limit', type=int, default=0, help='本次最多处理多少篇（0=不限）')
    ap.add_argument('--minutes', type=float, default=0, help='本次最多运行多少分钟（0=不限）')
    ap.add_argument('--sample-every', type=float, default=120, help='采样间隔秒（默认120）')
    ap.add_argument('--threads', type=int, default=THREADS,
                    help='编码线程数（默认4；上限4，靠主动降温控温）')
    ap.add_argument('--cpus', default='2,3,4,5', help='CPU 绑核，如 2,3；空字符串=不绑')
    ap.add_argument('--doc-sleep', type=float, default=0.2, help='每篇处理后 sleep 秒')
    ap.add_argument('--batch-size', type=int, default=16,
                    help='embedding 批大小（默认16；大文档也按此批量编码）')
    ap.add_argument('--chunked-batches', action='store_true',
                    help='[兼容保留] 旧版大文档逐块开关，现已默认批量编码')
    ap.add_argument('--batch-sleep', type=float, default=0.0, help='块间 sleep 秒（默认0）')
    ap.add_argument('--ocr-page-sleep', type=float, default=0.3, help='OCR 每页后 sleep 秒')
    ap.add_argument('--chunk-size', type=int, default=DEFAULT_CHUNK_SIZE,
                    help=f'每块目标字符数（默认{DEFAULT_CHUNK_SIZE}）')
    ap.add_argument('--chunk-overlap', type=int, default=DEFAULT_CHUNK_OVERLAP,
                    help=f'长段落切分重叠字符数（默认{DEFAULT_CHUNK_OVERLAP}）')
    ap.add_argument('--max-chunks', type=int, default=DEFAULT_MAX_CHUNKS,
                    help='单文档最大块数，0=不限（默认0）；仅临时应急时设正数，超出才截断')
    ap.add_argument('--reindex-truncated', action='store_true',
                    help='只重索引库中 meta.truncated=true 的旧截断文档，按全文重灌')
    ap.add_argument('--embed-backend', choices=('onnx', 'torch'), default='onnx',
                    help='embedding 后端（默认 onnx；torch 为回退）')
    ap.add_argument('--max-text-chars', type=int, default=MAX_TEXT_CHARS_DEFAULT,
                    help='解析文本上限（默认300000）')
    ap.add_argument('--max-pdf-pages', type=int, default=300,
                    help='PDF 文字层最多解析页数（默认300）')
    ap.add_argument('--ocr-max-pages', type=int, default=config.OCR_MAX_PAGES,
                    help=f'OCR 最多页数（默认{config.OCR_MAX_PAGES}）')
    ap.add_argument('--ocr-limit', type=int, default=0,
                    help='本次最多处理多少份 OCR 队列文档（0=不限，便于小步验证）')
    ap.add_argument('--cool-temp', type=float, default=66.0,
                    help='主动降温阈值°C（默认66）')
    ap.add_argument('--resume-temp', type=float, default=63.0,
                    help='降温后恢复阈值°C（默认63，须低于 --cool-temp）')
    ap.add_argument('--temp-limit', type=float, default=70.0,
                    help='冷却后仍超此值则停°C（默认70）')
    ap.add_argument('--temp-raw-abort', type=float, default=78.0,
                    help='温度硬停上限°C（默认78，critical=105）')
    ap.add_argument('--cpu-watermark', type=float, default=70.0,
                    help='整机 CPU 水位%%：超过就主动让出 CPU（默认70，0=不限速）。'
                         '温度管「会不会烧」，这道闸管「会不会卡」')
    ap.add_argument('--no-ocr', action='store_true', help='本次不跑 OCR 队列')
    ap.add_argument('--no-warmup', action='store_true',
                    help='跳过模型预热/降温（计时从进程启动开始）')
    ap.add_argument('--ocr-only', action='store_true', help='只处理 OCR 队列')
    ap.add_argument('--shards', type=int, default=1,
                    help='总分片数（>1 时启用多进程分片，默认 1=单进程）')
    ap.add_argument('--shard', type=int, default=1,
                    help='本进程负责第几个分片（1..--shards）')
    ap.add_argument('--max-rss-mb', type=float, default=0,
                    help='本进程 RSS 超过该值后主动退出，交由守护重启（0=不限制）')
    ap.add_argument('--ext', default='',
                    help='只处理这些扩展名，逗号分隔（如 xlsx,xls）；空=全部')
    ap.add_argument('--refresh', action='store_true',
                    help='配合 --ext：已入库的也重新解析入库（解析器改动后重刷）')
    ap.add_argument('--status', action='store_true', help='只看真实进度后退出')
    return ap


def main(argv=None):
    args = build_parser().parse_args(argv)
    global THREADS
    THREADS = max(1, min(int(args.threads), 6))  # 周末放开到 6 线程
    os.environ['OCR_THREADS'] = str(THREADS)
    os.environ['OMP_NUM_THREADS'] = str(THREADS)
    os.environ['MKL_NUM_THREADS'] = str(THREADS)
    if args.status:
        return print_status()
    if args.shards < 1 or not (1 <= args.shard <= args.shards):
        print(f'[fatal] 分片参数非法: --shards={args.shards} --shard={args.shard}',
              flush=True)
        return 3
    if args.shards > 1:
        global LOG_FILE
        LOG_FILE = os.path.join(LOG_DIR, f'bulk_ingest.shard{args.shard - 1}.log')

    app = BulkIngest(args)

    def _handler(signum, frame):
        app.request_stop(f'signal={signum}')

    signal.signal(signal.SIGTERM, _handler)
    signal.signal(signal.SIGINT, _handler)

    try:
        return app.run()
    except TempLimitExceeded as e:
        log(f'[TEMP] 已停止: {e}')
        return 2


if __name__ == '__main__':
    sys.exit(main())
