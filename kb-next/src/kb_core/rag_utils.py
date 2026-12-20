# 由 scripts/extract_kb_core.py 从 rag-stack/rag_utils.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""公共基础设施: 原子读写 / 文件锁 / 日志 / 路径安全 / 认证 / 缓存。

本模块只用标准库，不依赖 Flask。所有写操作默认使用
"临时文件 + fsync + os.replace" 的原子方式, 避免进程崩溃时留下半个 JSON。
"""
import fcntl
import gzip
import hashlib
import hmac
import json
import logging
import os
import sys
import tempfile
import threading
import time

from kb_core import config

BASE = config.KB_ROOT
LOG_DIR = config.KB_LOG_DIR

# --------------------------------------------------------------------------
# 日志
# --------------------------------------------------------------------------
def get_logger(name='rag'):
    lg = logging.getLogger(name)
    if not lg.handlers:
        h = logging.StreamHandler(sys.stderr)
        h.setFormatter(logging.Formatter('[%(asctime)s] %(levelname)s %(name)s: %(message)s'))
        lg.addHandler(h)
        lg.setLevel(logging.INFO)
        lg.propagate = False
    return lg

log = get_logger('rag')

# --------------------------------------------------------------------------
# JSON 原子读写
# --------------------------------------------------------------------------
def read_json(path, default=None):
    """读取 JSON, 失败返回 default 并记录警告(不吞掉关键错误)。"""
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except json.JSONDecodeError as e:
        log.warning('JSON 解析失败 %s: %s', path, e)
        return default
    except OSError as e:
        log.warning('读取失败 %s: %s', path, e)
        return default


def write_json(path, obj, indent=1):
    """原子写 JSON: 同目录临时文件 -> fsync -> os.replace。"""
    path = os.path.abspath(path)
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix='.' + os.path.basename(path) + '.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=False, indent=indent)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return path


def write_text(path, text):
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path),
                               prefix='.' + os.path.basename(path) + '.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return path


def read_text(path, default=''):
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            return f.read()
    except OSError:
        return default


# --------------------------------------------------------------------------
# 跨进程文件锁
# --------------------------------------------------------------------------
class FileLock:
    """基于 flock 的跨进程互斥锁, 支持超时。"""

    def __init__(self, path, timeout=30.0, poll=0.05):
        self.path = os.path.abspath(path)
        self.timeout = timeout
        self.poll = poll
        self._fd = None

    def acquire(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self._fd = open(self.path, 'a+')
        deadline = time.time() + self.timeout
        while True:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except BlockingIOError:
                if time.time() >= deadline:
                    self._fd.close()
                    self._fd = None
                    raise TimeoutError(f'获取文件锁超时: {self.path}')
                time.sleep(self.poll)

    def release(self):
        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            finally:
                self._fd.close()
                self._fd = None

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()
        return False


# --------------------------------------------------------------------------
# 路径 / 字符串安全
# --------------------------------------------------------------------------
def ensure_under(path, root):
    """把 path 解析为绝对真实路径, 并确认它位于 root 之内。"""
    real = os.path.realpath(os.path.abspath(path))
    rr = os.path.realpath(os.path.abspath(root))
    if real == rr or real.startswith(rr + os.sep):
        return real
    raise ValueError(f'路径越界: {path} 不在 {root} 内')


def sql_quote(value):
    """LanceDB where 子句的字符串字面量转义(单引号双写)。"""
    s = str(value)
    if '\x00' in s:
        raise ValueError('字符串包含 NUL')
    return "'" + s.replace("'", "''") + "'"


def safe_filename(filename, allowed_exts=None):
    """上传文件名净化: 去目录、去控制字符、按需校验扩展名, 拒绝 . / .. / 隐藏文件。

    allowed_exts 为 None 时只净化不卡类型（上传侧用；能不能解析由入库环节决定），
    传元组时保持旧行为（解析侧继续只认文档类型）。
    """
    import re
    if not isinstance(filename, str) or not filename.strip():
        raise ValueError('文件名为空')
    name = filename.replace('\\', '/')
    name = name.split('/')[-1].strip()
    name = re.sub(r'[\x00-\x1f\x7f]', '', name)
    if name in ('', '.', '..'):
        raise ValueError('非法文件名')
    if name.startswith('.'):
        raise ValueError('不允许隐藏文件')
    if len(name) > 180:
        stem, ext = os.path.splitext(name)
        name = stem[:150] + ext
    if allowed_exts is not None:
        ext = os.path.splitext(name)[1].lower()
        if ext not in allowed_exts:
            raise ValueError(f'不支持的文件类型: {ext or "无扩展名"}')
    return name


# --------------------------------------------------------------------------
# 缓存
# --------------------------------------------------------------------------
class TTLCache:
    """线程安全的小型 TTL 缓存。"""

    def __init__(self, ttl=5.0):
        self.ttl = ttl
        self._data = {}
        self._lock = threading.Lock()

    def get(self, key, producer, ttl=None):
        ttl = self.ttl if ttl is None else ttl
        now = time.time()
        with self._lock:
            item = self._data.get(key)
            if item and now - item[0] < ttl:
                return item[1]
        value = producer()
        with self._lock:
            self._data[key] = (now, value)
        return value

    def invalidate(self, key=None):
        with self._lock:
            if key is None:
                self._data.clear()
            else:
                self._data.pop(key, None)


# --------------------------------------------------------------------------
# gzip JSON 响应辅助
# --------------------------------------------------------------------------
def gzip_bytes(data):
    return gzip.compress(data, compresslevel=5, mtime=0)


def etag_of(data):
    return '"' + hashlib.md5(data).hexdigest()[:20] + '"'


# --------------------------------------------------------------------------
# 内存归还
# --------------------------------------------------------------------------
_LIBC = None


def malloc_trim(pad=0):
    """把 glibc 空闲堆还给系统。

    背景（2026-12-07 实测）：BM25 全量重切会在 web 进程里瞬间申请约 2.5GB 的
    numpy 数组和切词临时对象，释放后 glibc 只把它们留在 free list 里不还给内核，
    RSS 从 700MB 涨到 3.5GB 且再也降不下来（bm25_fast.py 的注释里也记了同一现象）。
    大对象释放后手动 trim，RSS 能立刻回到基线；对耗时 5 分钟的批量任务同样有效。
    """
    global _LIBC
    try:
        if _LIBC is None:
            import ctypes
            _LIBC = ctypes.CDLL("libc.so.6")
        return bool(_LIBC.malloc_trim(int(pad)))
    except Exception:      # noqa: BLE001  —— 非 glibc 平台/精简运行时，静默跳过
        return False


# --------------------------------------------------------------------------
# 可选认证 (环境变量开启; 默认关闭以保持现有局域网使用方式)
# --------------------------------------------------------------------------
def auth_enabled():
    return bool(os.environ.get('RAG_AUTH_USER', '').strip() and os.environ.get('RAG_AUTH_PASS', ''))


def verify_basic(header):
    if not auth_enabled():
        return True
    if not header or not header.startswith('Basic '):
        return False
    import base64
    try:
        raw = base64.b64decode(header[6:]).decode('utf-8', 'replace')
        user, _, pwd = raw.partition(':')
    except Exception:
        return False
    return (hmac.compare_digest(user, os.environ.get('RAG_AUTH_USER', '')) and
            hmac.compare_digest(pwd, os.environ.get('RAG_AUTH_PASS', '')))
