"""资料目录来源（与旧 dirsync 共用状态与清单；不绑定 NAS 或 /vol2）。

本模块只做四件事：浏览可选目录、管理来源配置、汇总状态/入库进度、
在用户点「立即同步」时调用既有目录同步工人做一次扫描。复制文件、收件箱交接、
解析与入库仍全部由旧仓库 ``dirsync.py`` / 入库守护完成；这里不新建队列、不常驻
进程，也不复制重活。本机、移动硬盘、U 盘、NAS 目录都可添加；原目录只读不改。
状态文件与清单保持旧格式：

    <KB_DATA_ROOT>/dirsync/state.json
    <KB_DATA_ROOT>/dirsync/manifests/<id>.json

目录默认从当前用户主目录和文件系统根开始浏览；部署方可用 ``KB_DIRSYNC_ROOTS``
或旧变量 ``RAG_DIRSYNC_ROOTS`` 显式限定范围。不能把知识库自己的目录当来源。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time

from kb_core import config
from kb_core import rag_utils as ru

SKIP_DIRS = {
    '@eaDir', '#recycle', '$RECYCLE.BIN', 'System Volume Information',
    '.Trash-1000', '.git', '.svn', '__pycache__', 'node_modules',
    'venv', '.venv', '.stfolder', '.stversions',
}
DOC_EXTS = (
    '.docx', '.doc', '.pdf', '.pptx', '.ppt', '.xlsx', '.xls', '.wps',
    '.md', '.markdown', '.txt', '.csv', '.html', '.htm',
)
DEFAULT_LIMIT = int(os.environ.get('RAG_DIRSYNC_LIMIT', '60'))

_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_state_lock = threading.Lock()
_procs: list[subprocess.Popen] = []
_run_state = {'running': False, 'started_at': None, 'finished_at': None,
              'current': '', 'result': None, 'error': None}


# ── 路径与根目录 ──────────────────────────────────────────────────────
def _now() -> str:
    return time.strftime('%Y-%m-%d %H:%M:%S')


def _real(path: str) -> str:
    return os.path.realpath(os.path.abspath(os.path.expanduser(str(path).strip())))


def _under(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([os.path.realpath(path), os.path.realpath(root)]) == os.path.realpath(root)
    except ValueError:
        return False


def _platform_roots() -> list[str]:
    """没有显式配置时的可选目录：用户主目录 + 文件系统根（Windows 为各盘符）。"""
    home = os.path.realpath(os.path.expanduser('~'))
    if os.name == 'nt':
        drives = []
        for letter in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ':
            drive = letter + ':\\'
            if os.path.isdir(drive):
                drives.append(os.path.realpath(drive))
        return drives if drives else [home]
    root = os.path.realpath(os.sep)
    return [home, root] if home != root else [root]


def allowed_roots() -> list[str]:
    """允许浏览/挂载的目录根；每次调用重新读取，默认全盘可选（由用户主动操作）。"""
    raw = (os.environ.get('KB_DIRSYNC_ROOTS') or os.environ.get('RAG_DIRSYNC_ROOTS') or '')
    if raw.strip():
        return [os.path.realpath(os.path.expanduser(p))
                for p in raw.split(os.pathsep) if p.strip()]
    return _platform_roots()


def _ds_dir() -> str:
    return os.path.join(config.KB_DATA_ROOT, 'dirsync')


def _state_path() -> str:
    return os.path.join(_ds_dir(), 'state.json')


def _manifest_dir() -> str:
    return os.path.join(_ds_dir(), 'manifests')


def _manifest_path(sid: str) -> str:
    return os.path.join(_manifest_dir(), sid + '.json')


def _lock_path() -> str:
    return os.path.join(config.KB_LOG_DIR, '.dirsync.lock')


def _ensure_dir(path: str) -> str:
    os.makedirs(path, exist_ok=True)
    return path


def in_allowed_root(path: str) -> bool:
    real = _real(path)
    return any(_under(real, root) for root in allowed_roots())


def is_inside_kb(path: str) -> bool:
    """知识库自己的目录（收件箱/文档库/数据）不能当同步源，否则会自己搬自己。"""
    real = _real(path)
    candidates = [config.KB_ROOT, config.KB_DATA_ROOT, config.KB_SOURCES_ROOT, config.KB_INBOX_DIR]
    return any(_under(real, item) for item in candidates if item)


# ── 状态与清单 ────────────────────────────────────────────────────────
def load_state() -> dict:
    try:
        with open(_state_path(), encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    srcs = data.get('sources')
    data['sources'] = [s for s in srcs if isinstance(s, dict) and s.get('path')] if isinstance(srcs, list) else []
    return data


def save_state(data: dict) -> None:
    _ensure_dir(_ds_dir())
    tmp = _state_path() + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, _state_path())


def load_manifest(sid: str) -> dict:
    try:
        with open(_manifest_path(sid), encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_manifest(sid: str, data: dict) -> None:
    _ensure_dir(_manifest_dir())
    path = _manifest_path(sid)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _drop_manifest(sid: str) -> None:
    try:
        os.unlink(_manifest_path(sid))
    except OSError:
        pass


# ── 浏览 ──────────────────────────────────────────────────────────────
def browse(path: str = '') -> dict:
    """列一层目录；path 为空时返回允许根目录。只列目录，不列文件。"""
    roots = allowed_roots()
    raw = str(path or '').strip()
    if not raw:
        return {'path': '', 'parent': '', 'roots': roots, 'dirs': []}
    real = _real(raw)
    if not in_allowed_root(real):
        raise ValueError('只能浏览允许范围内的目录：%s' % '、'.join(roots))
    if not os.path.isdir(real):
        raise ValueError('目录不存在：%s' % real)
    dirs = []
    try:
        entries = sorted(os.scandir(real), key=lambda e: e.name)
    except OSError as exc:
        raise ValueError('读不了这个目录：%s' % exc) from exc
    for entry in entries:
        try:
            if not entry.is_dir(follow_symlinks=False) or entry.name.startswith('.') or entry.name in SKIP_DIRS:
                continue
            count = 0
            try:
                with os.scandir(entry.path) as it:
                    for item in it:
                        if item.is_file(follow_symlinks=False) and item.name.lower().endswith(DOC_EXTS):
                            count += 1
            except OSError:
                pass
            dirs.append({'name': entry.name, 'path': entry.path, 'files': count})
        except OSError:
            continue
    parent = os.path.dirname(real)
    if not in_allowed_root(parent) or parent == real:
        parent = ''
    return {'path': real, 'parent': parent, 'roots': roots, 'dirs': dirs}


def estimate(path: str, recursive: bool = True, max_files: int = 5000,
             max_seconds: float = 3.0) -> dict:
    """给所选目录粗估文档数和大小，供界面提前告知「先复制、后入库」。"""
    raw = str(path or '').strip()
    if not raw:
        raise ValueError('请填目录')
    real = _real(raw)
    if not in_allowed_root(real):
        raise ValueError('只能浏览允许范围内的目录：%s' % '、'.join(allowed_roots()))
    if not os.path.isdir(real):
        raise ValueError('目录不存在：%s' % real)
    files = 0
    total = 0
    partial = False
    deadline = time.time() + max(0.2, float(max_seconds))
    for dp, dns, fns in os.walk(real, followlinks=False):
        dns[:] = [d for d in dns if d not in SKIP_DIRS and not d.startswith('.')]
        if not recursive:
            dns[:] = []
        for fn in fns:
            if time.time() > deadline or files >= max_files:
                partial = True
                break
            if fn.startswith('.') or fn.startswith('~$'):
                continue
            if not fn.lower().endswith(DOC_EXTS):
                continue
            try:
                st = os.lstat(os.path.join(dp, fn))
            except OSError:
                continue
            if not os.path.isfile(os.path.join(dp, fn)):
                continue
            files += 1
            total += int(st.st_size)
        if partial:
            break
    return {'ok': True, 'path': real, 'files': files, 'bytes': total, 'partial': partial}


# ── 配置增删改 ────────────────────────────────────────────────────────
def _uid(path: str) -> str:
    return 'ds' + hashlib.md5(_real(path).encode('utf-8')).hexdigest()[:8]


def _safe_seg(seg: str) -> str:
    out = _BAD.sub('_', str(seg)).strip().strip('.').strip()
    return (out or 'dir')[:120]


def _label(label: str, path: str) -> str:
    raw = str(label).strip() if label and str(label).strip() else ''
    if raw:
        return _safe_seg(raw.replace('/', '_').replace('\\', '_'))
    return _safe_seg(os.path.basename(_real(path)) or '目录')


def _norm_recheck(value) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = 60
    return max(0, min(n, 10080))


def _check_label_conflict(sources: list[dict], label: str, skip_id: str = '') -> None:
    for src in sources:
        if skip_id and src.get('id') == skip_id:
            continue
        if str(src.get('label') or '') == label:
            raise ValueError('已有同名目录来源「%s」，请换一个名字' % label)


def add_source(path: str, label: str = '', recursive: bool = True, recheck_min=60,
               auto_ingest: bool = True, keep_original: bool = True, enabled: bool = True) -> dict:
    raw = str(path or '').strip()
    if not raw:
        raise ValueError('请填目录')
    real = _real(raw)
    if not os.path.isdir(real):
        raise ValueError('目录不存在：%s' % real)
    if not in_allowed_root(real):
        raise ValueError('只能挂这些位置里的目录：%s' % '、'.join(allowed_roots()))
    if is_inside_kb(real):
        raise ValueError('这是知识库自己的目录（收件箱/文档库），不能当同步源')
    with _state_lock:
        state = load_state()
        sid = _uid(real)
        for src in state['sources']:
            old_path = _real(src.get('path', ''))
            if src.get('id') == sid or old_path == real:
                raise ValueError('这个目录已经加过了：%s' % src.get('label', ''))
            if _under(real, old_path) or _under(old_path, real):
                raise ValueError('和已有目录「%s」重叠（一个在另一个里面），只留一个就够' % src.get('label', ''))
        lab = _label(label, real)
        _check_label_conflict(state['sources'], lab)
        src = {
            'id': sid, 'path': real, 'label': lab,
            'recursive': bool(recursive), 'recheck_min': _norm_recheck(recheck_min),
            'auto_ingest': bool(auto_ingest), 'keep_original': bool(keep_original),
            'enabled': bool(enabled), 'created_at': _now(),
            'last_scan': None, 'last_result': None,
        }
        state['sources'].append(src)
        state['updated'] = _now()
        save_state(state)
    return src


def update_source(sid: str, **patch) -> dict:
    key = str(sid or '').strip()
    if not key:
        raise ValueError('缺少目录来源 id')
    with _state_lock:
        state = load_state()
        for src in state['sources']:
            if src.get('id') != key:
                continue
            if 'label' in patch and str(patch['label']).strip():
                lab = _label(patch['label'], src['path'])
                _check_label_conflict(state['sources'], lab, skip_id=key)
                src['label'] = lab
            if 'recursive' in patch:
                src['recursive'] = bool(patch['recursive'])
            if 'recheck_min' in patch:
                src['recheck_min'] = _norm_recheck(patch['recheck_min'])
            if 'auto_ingest' in patch:
                src['auto_ingest'] = bool(patch['auto_ingest'])
            if 'keep_original' in patch:
                src['keep_original'] = bool(patch['keep_original'])
            if 'enabled' in patch:
                src['enabled'] = bool(patch['enabled'])
            state['updated'] = _now()
            save_state(state)
            return src
    raise ValueError('没有这个目录：%s' % key)


def remove_source(sid: str) -> None:
    key = str(sid or '').strip()
    with _state_lock:
        state = load_state()
        keep = [s for s in state['sources'] if s.get('id') != key]
        if len(keep) == len(state['sources']):
            raise ValueError('没有这个目录：%s' % key)
        state['sources'] = keep
        state['updated'] = _now()
        save_state(state)
    _drop_manifest(key)


# ── 状态 / 入库进度 ───────────────────────────────────────────────────
def _age_min(stamp: str) -> float:
    try:
        last = time.mktime(time.strptime(str(stamp), '%Y-%m-%d %H:%M:%S'))
    except (ValueError, OverflowError):
        return 10 ** 9
    return (time.time() - last) / 60.0


def _lock_held() -> bool:
    path = _lock_path()
    if not os.path.exists(path):
        return False
    try:
        with open(path, 'a+', encoding='utf-8') as handle:
            if not ru.lock_fd(handle.fileno()):
                return True
            ru.unlock_fd(handle.fileno())
        return False
    except OSError:
        return True


def _running() -> bool:
    for proc in list(_procs):
        if proc.poll() is None:
            return True
    _procs[:] = [p for p in _procs if p.poll() is None]
    return _lock_held()


def _progress_path() -> str:
    return os.path.join(_ds_dir(), 'progress.json')


def _pid_alive(pid) -> bool:
    return ru.pid_alive(pid, reap=True)


def read_progress() -> dict | None:
    try:
        with open(_progress_path(), encoding='utf-8') as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return None
        if data.get('active') and not _pid_alive(data.get('pid')):
            data['active'] = False
            data['stale'] = True
        return data
    except (OSError, ValueError):
        return None


def _source_offline(path: str, files: dict) -> tuple[bool, str]:
    if not os.path.isdir(path):
        return True, '来源设备未连接或目录暂时不可用：%s' % path
    try:
        visible = [n for n in os.listdir(path) if not n.startswith('.')]
    except OSError as exc:
        return True, '读不了来源目录：%s' % exc
    if files and not visible:
        return True, ('来源目录现在看不到任何文件，可能移动硬盘/U 盘已断开或文件被移走。'
                      '已暂停同步，没有改动知识库里的已有文件。')
    return False, ''


def _progress_for(label: str, status_map: dict | None = None) -> dict:
    """按来源在文档库里的落点（顶层目录=来源标签）汇总入库状态。"""
    if not label:
        return {'total': 0, 'completed': 0, 'processing': 0, 'pending': 0, 'failed': 0, 'failed_files': []}
    if status_map is None:
        from kb_core.knowledge import docindex

        status_map = docindex.status_map()
    prefix = label + '/'
    rows = [row for path, row in status_map.items() if path == label or path.startswith(prefix)]
    counts = {'total': len(rows), 'completed': 0, 'processing': 0, 'pending': 0, 'failed': 0,
              'failed_files': []}
    for row in rows:
        state = str(row.get('status') or 'pending')
        if state not in counts:
            state = 'pending'
        counts[state] += 1
        if state == 'failed' and len(counts['failed_files']) < 5:
            counts['failed_files'].append({'path': row.get('path'), 'note': row.get('status_note') or ''})
    return counts


def status(with_progress: bool = False) -> dict:
    state = load_state()
    running = _running()
    smap = None
    if with_progress:
        try:
            from kb_core.knowledge import docindex

            smap = docindex.status_map()
        except Exception:  # noqa: BLE001
            smap = {}
    out = []
    for src in state['sources']:
        last = src.get('last_scan')
        interval = int(src.get('recheck_min') or 0)
        man = load_manifest(src['id'])
        files = man.get('files') if isinstance(man.get('files'), dict) else {}
        offline, why = _source_offline(src.get('path') or '', files)
        item = {
            'id': src['id'], 'path': src['path'], 'label': src['label'],
            'enabled': src.get('enabled', True), 'recursive': src.get('recursive', True),
            'recheck_min': interval, 'auto_ingest': src.get('auto_ingest', True),
            'keep_original': src.get('keep_original', True),
            'created_at': src.get('created_at'),
            'last_scan': last, 'last_attempt': src.get('last_attempt'),
            'last_result': src.get('last_result'),
            'offline': offline, 'offline_reason': why,
            'due': (interval > 0 and (not last or _age_min(last) >= interval)) or not last,
        }
        if with_progress:
            item['ingest'] = _progress_for(str(src.get('label') or ''), smap)
        out.append(item)
    with _state_lock:
        run_state = dict(_run_state)
    live = read_progress()
    return {
        'ok': True, 'sources': out,
        'running': bool(running or run_state.get('running') or (live and live.get('active'))),
        'current': run_state.get('current'), 'result': run_state.get('result'),
        'error': run_state.get('error'), 'roots': allowed_roots(),
        'live': live,
        'hint': '可添加本机、移动硬盘、U 盘或网络盘里的文件夹。先复制新增/变化的文档，'
                '再解析、切块、建索引；全部完成后才能检索。硬盘/U 盘请保持连接，'
                '断开时会自动暂停，重连后再同步。',
    }


# ── 调用既有目录同步工人 ──────────────────────────────────────────────
def _worker_root() -> str:
    """旧 dirsync.py 所在目录：优先 KB_WORKER_ROOT，其次知识数据根，最后同仓上级。"""
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.environ.get('KB_WORKER_ROOT') or '',
        config.KB_ROOT or '',
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(here)))),
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(os.path.join(candidate, 'dirsync.py')):
            return os.path.realpath(candidate)
    return ''


def _worker_python(worker_root: str) -> str:
    candidate = os.path.join(worker_root, 'venv', 'bin', 'python')
    if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
        return candidate
    return sys.executable


def _worker_env(worker_root: str) -> dict:
    env = dict(os.environ)
    env.update({
        'RAG_DATA_DIR': config.KB_DATA_ROOT,
        'RAG_SOURCES_DIR': config.KB_SOURCES_ROOT,
        'RAG_WORKDOCS_DIR': config.KB_WORKDOCS_DIR,
        'RAG_INBOX_DIR': config.KB_INBOX_DIR,
        'RAG_LOG_DIR': config.KB_LOG_DIR,
        'RAG_KPAGE_DIR': config.KB_KPAGE_DIR,
        'RAG_DB_DIR': config.KB_DB_DIR,
        'RAG_VAULT_DIR': config.KB_VAULT_DIR,
        'RAG_MODEL_PATH': config.KB_MODEL_PATH,
        'RAG_ONNX_MODEL': config.KB_ONNX_MODEL_PATH,
        'RAG_DIRSYNC_ROOTS': os.pathsep.join(allowed_roots()),
        'RAG_DIRSYNC_LIMIT': env.get('RAG_DIRSYNC_LIMIT', str(DEFAULT_LIMIT)),
    })
    return env


# 一次性调用旧 dirsync 的既有入口；不含任何入库/解析实现，只做锁、扫描与收件箱交接。
_WORKER_CODE = r'''
import json, os, sys
sys.path.insert(0, os.getcwd())
import dirsync as ds
ids = json.loads(sys.argv[1]) if len(sys.argv) > 1 else None
limit = int(sys.argv[2]) if len(sys.argv) > 2 else 60
if os.path.exists(os.path.join(ds.config.DATA_DIR, ".maintenance")):
    print(json.dumps({"skipped": True, "reason": "维护窗口"}, ensure_ascii=False))
    raise SystemExit(0)
os.makedirs(ds.config.LOG_DIR, exist_ok=True)
lockf = open(ds.LOCKF, "a+")
# 真实根 dirsync 自带 ru.lock_fd（Windows 用 msvcrt）；测试用的极简 stub 可能没有 ru，
# 这时退回 POSIX fcntl，保持旧测试和跨平台运行都不破。
_lock_use_ru = hasattr(ds, "ru")
if _lock_use_ru:
    _locked = ds.ru.lock_fd(lockf.fileno())
else:
    import fcntl
    try:
        fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _locked = True
    except OSError:
        _locked = False
if not _locked:
    print(json.dumps({"skipped": True, "reason": "上一轮还在跑"}, ensure_ascii=False))
    raise SystemExit(0)
try:
    res = ds.scan_many(ids=ids, limit=limit)
    copied = sum(int(r.get("copied") or 0) for r in res)
    moved = ds._process_inbox() if copied else 0
    print(json.dumps({"sources": res, "copied": copied, "ingested": moved}, ensure_ascii=False))
finally:
    if _lock_use_ru:
        ds.ru.unlock_fd(lockf.fileno())
    else:
        try:
            import fcntl as _f
            _f.flock(lockf, _f.LOCK_UN)
        except OSError:
            pass
    lockf.close()
'''


def start_scan(ids: list[str] | None = None, limit: int = DEFAULT_LIMIT) -> dict:
    """让既有目录同步工人扫一轮（指定来源或全部启用的来源），立即返回。"""
    state = load_state()
    known = {s['id'] for s in state['sources']}
    wanted = [str(x) for x in (ids or []) if str(x)]
    if wanted:
        missing = [x for x in wanted if x not in known]
        if missing:
            raise ValueError('没有这个目录：%s' % missing[0])
        targets = [s for s in state['sources'] if s['id'] in wanted]
    else:
        targets = [s for s in state['sources'] if s.get('enabled', True)]
    if not targets:
        return {'ok': True, 'started': False, 'already': False, 'note': '没有可同步的目录来源'}
    if _running():
        return {'ok': True, 'started': False, 'already': True, 'running': True}
    worker_root = _worker_root()
    if not worker_root:
        raise RuntimeError('旧目录同步程序不可用（找不到 dirsync.py）')
    env = _worker_env(worker_root)
    _ensure_dir(config.KB_LOG_DIR)
    log_path = os.path.join(config.KB_LOG_DIR, 'dirsync-trigger.log')
    argv = [_worker_python(worker_root), '-c', _WORKER_CODE,
            json.dumps(wanted or None), str(limit)]
    try:
        log = open(log_path, 'a', encoding='utf-8')  # noqa: SIM115 - 交给子进程继承后关闭
        proc = subprocess.Popen(
            argv, cwd=worker_root, env=env, stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT, close_fds=True,
            **ru.detached_process_kwargs(),
        )
        log.close()
    except OSError as exc:
        raise RuntimeError('启动目录同步失败：%s' % exc) from exc
    _procs.append(proc)
    with _state_lock:
        _run_state.update({
            'running': True, 'started_at': _now(), 'finished_at': None,
            'current': wanted[0] if len(wanted) == 1 else '全部', 'result': None, 'error': None,
        })
    _watch(proc, wanted)
    return {'ok': True, 'started': True, 'already': False}


def _watch(proc: subprocess.Popen, wanted: list[str]) -> None:
    def _wait() -> None:
        code = None
        try:
            code = proc.wait(timeout=1800)
        except Exception:  # noqa: BLE001 - 只记录状态，不抛给请求线程
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
        with _state_lock:
            _run_state.update({
                'running': False, 'finished_at': _now(),
                'error': None if code == 0 else f'目录同步进程退出码 {code}',
                'current': '',
            })

    threading.Thread(target=_wait, name='dirsync-watch', daemon=True).start()
