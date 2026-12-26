#!/usr/bin/env python3
"""S-625 / A-19：把已经启用的知识存储根整体搬到新盘或新文件夹。

与 storage_migrate.py 的区别：那份处理“旧版分散目录 → 首个统一知识根”，
这里处理“已经是一个统一知识根 → 另一个空目录”。旧根一个文件不删。

用户确认后，本模块的应用内后台进程（不是常驻服务）按以下顺序执行：
停写（kbctl quiesce）→ 完整复制并逐文件 SHA-256 校验 → 改写根内绝对路径
→ 原子切换应用级指针 → kbctl start。任何一步失败都保留旧根；切换后起不来
会切回旧指针并恢复旧根服务。迁移状态放在应用级指针旁（知识根之外），
所以切换前后都能读到同一份状态。

安全边界：
- 目标必须是空文件夹（或其父目录可写时新建），不能是当前根、当前根子目录、
  程序目录或它的子目录；父目录不存在时绝不 mkdir（避免把没挂上的移动盘变成空目录）。
- 套接字等非普通文件跳过（不是持久知识）；日志下的 *.pid 跳过（避免新进程误杀）。
- 只改写根内已知配置/状态 JSON/YAML/TXT 里的旧根路径；历史迁移清单、知识正文、
  索引、更新备份里的旧路径不改。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.request
import uuid
from datetime import datetime, timezone

import storage_root

SCHEMA = 1
KIND = 'knowledgehub-root-relocation'
ACTIVE_PHASES = ('queued', 'stopping', 'copying', 'switching', 'restarting', 'rolling_back')
FINAL_PHASES = ('done', 'failed', 'rolled_back')
JOB_NAME = 'storage-relocate-job.json'
LOG_NAME = 'storage-relocate.log'
SPACE_HEADROOM = 64 * 1024 * 1024

# 这些变量都从知识根派生；重启时删掉，让 kbctl/env.mac.sh 重新读指针。
_DERIVED_ENV = (
    'KB_KNOWLEDGE_ROOT', 'KB_STORAGE_ROOT',
    'RAG_DATA_DIR', 'KB_DATA_DIR', 'RAG_SOURCES_DIR', 'KB_SOURCES_DIR',
    'RAG_WORKDOCS_DIR', 'KB_WORKDOCS_DIR', 'RAG_WORKDOCS_LIST', 'KB_WORKDOCS_LIST',
    'RAG_CONV_DIR', 'KB_CONV_DIR', 'RAG_EXT_DIR', 'RAG_INBOX_DIR', 'KB_INBOX_DIR',
    'RAG_LOG_DIR', 'KB_LOG_DIR', 'RAG_OUTPUT_DIR', 'KB_OUTPUT_DIR',
    'RAG_OUTPUT_DIR_FILE', 'KB_OUTPUT_DIR_FILE', 'KB_ORGANIZED_DIR',
    'RAG_AGENT_HOME', 'KB_AGENT_HOME', 'LANGBOT_DATA_ROOT', 'KB_AGENT_IM_INBOX',
    'RAG_KB_DROP', 'RAG_WIKI_DIR', 'RAG_VAULT_DIR', 'KB_VAULT_DIR',
    'KB_RELOCATE_ALLOW_START',
)


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _text_time() -> str:
    return time.strftime('%Y-%m-%d %H:%M:%S')


def _abs(path) -> str:
    return os.path.realpath(os.path.abspath(os.path.expanduser(str(path or '').strip())))


def job_file() -> str:
    """应用级状态文件：与「知识存储位置.txt」同目录，不在知识根里。"""
    return os.path.join(os.path.dirname(storage_root.pointer_file()) or '.', JOB_NAME)


def log_file() -> str:
    return os.path.join(os.path.dirname(storage_root.pointer_file()) or '.', LOG_NAME)


def kbctl_path() -> str:
    override = (os.environ.get('KB_RELOCATE_KBMCTL') or '').strip()
    if override:
        return _abs(override)
    return os.path.join(storage_root.BASE, 'mac', 'kbctl')


def supported() -> bool:
    """整体迁移要靠 macOS 的 kbctl 停写和重启；其它平台只读展示普通存储状态。"""
    if sys.platform != 'darwin':
        return False
    p = kbctl_path()
    return os.path.isfile(p) and os.access(p, os.X_OK)


def _atomic_json(path: str, data: dict) -> None:
    parent = os.path.dirname(path) or '.'
    os.makedirs(parent, exist_ok=True)
    tmp = path + f'.tmp-{os.getpid()}-{time.time_ns()}'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def write_job(job: dict) -> dict:
    job = dict(job)
    job['updated_at'] = _now()
    _atomic_json(job_file(), job)
    return job


def _pid_alive(pid) -> bool:
    try:
        pid = int(pid or 0)
    except (TypeError, ValueError):
        return False
    if pid <= 1:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def read_job() -> dict | None:
    try:
        with open(job_file(), encoding='utf-8') as f:
            job = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(job, dict) or job.get('kind') != KIND:
        return None
    return job


def public_status() -> dict:
    """给接口/页面看的状态。迁移进程消失时明确标 interrupted，不假装还在跑。"""
    job = read_job()
    if job:
        alive = _pid_alive(job.get('pid'))
        phase = str(job.get('phase') or '')
        if phase in ACTIVE_PHASES and int(job.get('pid') or 0) > 1 and not alive:
            job = dict(job)
            job['phase'] = 'interrupted'
            job['interrupted_from'] = phase
            job['message'] = '迁移进程已中断，知识根指针没有切换；旧根仍可用。请重新打开软件确认状态，必要时换一个空的文件夹重试。'
        job['pid_alive'] = alive
    return {'supported': supported(), 'kbctl': kbctl_path(), 'job': job}


# ── 旧的根路径在根内配置中的改写 ────────────────────────────────────────────

_EXACT_REWRITE = {
    '知识库位置.txt',
    '系统数据/config/output_dir.txt',
    '系统数据/product/config.yaml',
    '系统数据/product/config.yml',
    '系统数据/product/config.json',
    '系统数据/update/job.json',
}


def _needs_rewrite(rel: str) -> bool:
    """只碰已知的配置/状态文本；知识正文、历史迁移清单、索引和更新备份一律不碰。"""
    if rel in _EXACT_REWRITE:
        return True
    if rel.startswith('系统数据/') and rel.count('/') == 1 and rel.endswith('.json'):
        return True
    if rel.startswith('系统数据/config/') and rel.count('/') == 2 and \
            (rel.endswith('.json') or rel.endswith('.txt')):
        return True
    if rel.startswith('系统数据/wps_sync/') and rel.count('/') == 2 and rel.endswith('.json'):
        return True
    return False


def _replace_root_in_bytes(data: bytes, old_root: str, new_root: str) -> tuple[bytes, bool]:
    oldb = old_root.encode('utf-8')
    if oldb not in data:
        return data, False
    # 只在路径边界上替换：旧根后面必须是 / 、空白、引号、逗号、括号或文末。
    pat = re.compile(re.escape(oldb) + rb'(?=$|/|[ \t\r\n"\',}\]])')
    new = pat.sub(new_root.encode('utf-8'), data)
    return new, new != data


def _rewrite_link_target(target: str, old_root: str, new_root: str) -> str:
    if target == old_root:
        return new_root
    if target.startswith(old_root + os.sep):
        return new_root + target[len(old_root):]
    return target


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


# ── 目标校验与预览 ──────────────────────────────────────────────────────────

def _validate_target(raw: str, current: str) -> tuple[str, list[str]]:
    text = str(raw or '').strip()
    if not text or '\x00' in text or '\n' in text or '\r' in text:
        raise ValueError('请选择一个新的知识存储文件夹')
    expanded = os.path.expanduser(text)
    if not os.path.isabs(expanded):
        raise ValueError('请使用绝对路径（在界面里点「浏览…」选择文件夹）')
    target = _abs(expanded)
    if target == '/':
        raise ValueError('不能把整个硬盘根目录当作知识存储目录，请选一个文件夹')
    if target == current or storage_root._overlap(target, current):
        raise ValueError('新目录不能是当前知识根，也不能在当前知识根里面或包含当前根')
    if storage_root._overlap(target, _abs(storage_root.BASE)):
        raise ValueError('知识存储目录不能是程序/应用数据目录本身，也不能包含它')
    if os.path.lexists(target) and not os.path.isdir(target):
        raise ValueError(f'这是一个文件，不能当作知识存储目录：{target}')
    if os.path.isdir(target):
        try:
            existing = os.listdir(target)
        except OSError as e:
            raise ValueError(f'这个目录读不了：{e}') from e
        if existing:
            raise ValueError('目标文件夹不是空的。整体迁移只写入空文件夹，避免覆盖其中的文件；请新建一个空文件夹。')
    else:
        parent = os.path.dirname(target) or '/'
        if not os.path.isdir(parent):
            raise ValueError(f'上一级目录不存在：{parent}。如果这是移动硬盘/U盘，请先接上并确认挂载后再选。')
        if not os.access(parent, os.W_OK):
            raise ValueError(f'上一级目录不可写：{parent}')
    return target, []


def _walk(root: str):
    """不跟随链接，产出 (kind, rel_posix, abs_path, extra)。

    kind: dir / file / symlink / skip。skip 是不会复制到新根的非持久文件。
    """
    stack = [('', root)]
    while stack:
        rel_dir, abs_dir = stack.pop()
        try:
            with os.scandir(abs_dir) as it:
                entries = sorted(list(it), key=lambda e: e.name)
        except OSError as e:
            raise RuntimeError(f'读不了源目录：{abs_dir}：{e}') from e
        subdirs = []
        for e in entries:
            rel = e.name if not rel_dir else rel_dir + '/' + e.name
            try:
                if e.is_symlink():
                    yield 'symlink', rel, e.path, os.readlink(e.path)
                elif e.is_dir(follow_symlinks=False):
                    yield 'dir', rel, e.path, None
                    subdirs.append((rel, e.path))
                elif e.is_file(follow_symlinks=False):
                    if rel == storage_root.MARKER_NAME:
                        yield 'skip', rel, e.path, '根目录标记（在新根重新生成）'
                    elif rel.startswith('日志/') and e.name.endswith('.pid'):
                        yield 'skip', rel, e.path, '进程号文件（重启后重新生成）'
                    else:
                        st = e.stat(follow_symlinks=False)
                        yield 'file', rel, e.path, (st.st_size, st.st_mtime_ns)
                else:
                    yield 'skip', rel, e.path, '套接字/设备等非普通文件'
            except OSError as err:
                raise RuntimeError(f'读不了源条目：{e.path}：{err}') from err
        for rel, path in reversed(subdirs):
            stack.append((rel, path))


def _scan(root: str) -> dict:
    files = 0
    directories = 0
    symlinks = 0
    size = 0
    skipped = []
    for kind, rel, _path, extra in _walk(root):
        if kind == 'file':
            files += 1
            size += int(extra[0])
        elif kind == 'dir':
            directories += 1
        elif kind == 'symlink':
            symlinks += 1
        else:
            skipped.append({'path': rel, 'reason': extra})
    return {'files': files, 'directories': directories, 'symlinks': symlinks,
            'bytes': size, 'skipped': skipped}


def preview(raw_target: str) -> dict:
    """检查目标并估算复制量，不创建目录、不写任何文件。"""
    current = storage_root.configured_root()
    if not current:
        raise ValueError('还没有配置统一知识存储根目录，不需要整体迁移')
    st = storage_root.status()
    if not st.get('usable'):
        raise ValueError('当前知识存储根目录不可用：' + '；'.join(st.get('issues') or ['未知原因']))
    if storage_root.pointer_root() != current:
        raise ValueError('运行环境里的知识根与应用指针不一致，请重启软件后再试')
    target, notes = _validate_target(raw_target, current)
    scan = _scan(current)
    probe = target if os.path.isdir(target) else os.path.dirname(target)
    du = shutil.disk_usage(probe)
    required = scan['bytes'] + SPACE_HEADROOM
    enough = du.free >= required
    rewrites = 0
    if os.path.isdir(current):
        for kind, rel, _path, _extra in _walk(current):
            if kind == 'file' and _needs_rewrite(rel):
                try:
                    with open(os.path.join(current, rel), 'rb') as f:
                        data = f.read()
                    if current.encode('utf-8') in data:
                        rewrites += 1
                except OSError:
                    pass
    warnings = list(notes)
    if not enough:
        warnings.append('目标所在磁盘剩余空间不足')
    return {
        'allowed': bool(enough),
        'current_root': current,
        'target': target,
        'exists': os.path.isdir(target),
        'files': scan['files'],
        'directories': scan['directories'],
        'symlinks': scan['symlinks'],
        'bytes': scan['bytes'],
        'skipped': scan['skipped'],
        'rewrite_files': rewrites,
        'free_bytes': du.free,
        'required_bytes': required,
        'enough_space': bool(enough),
        'shortfall_bytes': max(0, required - du.free),
        'warnings': warnings,
    }


# ── 核心复制（单测直接调用；不控制服务） ────────────────────────────────────

def _copy_regular(src: str, dst: str, rewrite: tuple[str, str] | None,
                  tmp_dir: str) -> tuple[str, bool]:
    """复制一个普通文件并返回 (期望的目标 SHA-256, 是否改写了旧根路径)。"""
    tmp = os.path.join(tmp_dir, '.kb-relocating-%d-%s' % (os.getpid(), uuid.uuid4().hex[:8]))
    try:
        if rewrite is not None:
            old_root, new_root = rewrite
            with open(src, 'rb') as f:
                src_data = f.read()
            out_data, changed = _replace_root_in_bytes(src_data, old_root, new_root)
            with open(tmp, 'xb') as f:
                f.write(out_data)
                f.flush()
                os.fsync(f.fileno())
            expected = hashlib.sha256(out_data).hexdigest()
        else:
            h = hashlib.sha256()
            with open(src, 'rb') as fs, open(tmp, 'xb') as fd:
                while True:
                    b = fs.read(1 << 20)
                    if not b:
                        break
                    h.update(b)
                    fd.write(b)
                fd.flush()
                os.fsync(fd.fileno())
            expected = h.hexdigest()
            changed = False
        try:
            shutil.copystat(src, tmp)
        except OSError:
            pass
        if _sha256(tmp) != expected:
            raise RuntimeError('复制后目标摘要不一致：%s' % dst)
        os.replace(tmp, dst)
        return expected, changed
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def _copy_symlink(src: str, dst: str, old_root: str, new_root: str) -> str:
    target = os.readlink(src)
    new_target = _rewrite_link_target(target, old_root, new_root)
    if os.path.lexists(dst):
        raise RuntimeError('目标已存在，拒绝覆盖：%s' % dst)
    os.symlink(new_target, dst)
    return new_target


def _fingerprint(entries) -> dict:
    """用来发现复制期间源目录是否被其他进程改动。"""
    out = {}
    for kind, rel, _path, extra in entries:
        if kind == 'file':
            out[rel] = ('file', int(extra[0]), int(extra[1]))
        elif kind == 'symlink':
            out[rel] = ('symlink', str(extra))
        elif kind == 'dir':
            out[rel] = ('dir',)
    return out


def perform_move(old_root: str, new_root: str, *, job_id: str = '',
                 on_progress=None) -> dict:
    """把 old_root 完整复制到空目录 new_root，改写配置路径并逐文件校验。

    不写应用指针、不删旧根；调用方确认后才切换。返回迁移清单摘要。
    """
    old_root = _abs(old_root)
    new_root = _abs(new_root)
    if not old_root or not os.path.isdir(old_root):
        raise ValueError('当前知识根目录不存在：%s' % old_root)
    if os.path.lexists(new_root) and not os.path.isdir(new_root):
        raise ValueError('目标路径不是文件夹：%s' % new_root)
    if storage_root._overlap(old_root, new_root):
        raise ValueError('新旧知识根不能相同或互相包含')
    if storage_root._overlap(new_root, _abs(storage_root.BASE)):
        raise ValueError('目标不能是程序/应用数据目录或其子目录')
    # 目标必须为空；调用方通常已经建好空目录，这里保留同样约束。
    if os.path.isdir(new_root) and os.listdir(new_root):
        raise ValueError('目标文件夹不是空的，停止迁移且不覆盖任何文件')
    if not os.path.isdir(new_root):
        parent = os.path.dirname(new_root) or '/'
        if not os.path.isdir(parent) or not os.access(parent, os.W_OK):
            raise ValueError('目标上一级目录不存在或不可写：%s' % parent)
        os.mkdir(new_root)

    source_entries = list(_walk(old_root))
    original_fp = _fingerprint(source_entries)
    scan = _scan(old_root)
    du = shutil.disk_usage(new_root)
    if du.free < scan['bytes'] + SPACE_HEADROOM:
        raise RuntimeError('目标所在磁盘剩余空间不足：需要 %d 字节，可用 %d 字节' %
                           (scan['bytes'] + SPACE_HEADROOM, du.free))

    started = time.time()
    expected = {}
    copied = 0
    copied_bytes = 0
    rewritten = []
    skipped = []
    last_report = 0.0
    dir_modes = {}

    for kind, rel, src, extra in source_entries:
        dst = os.path.join(new_root, *rel.split('/'))
        if kind == 'dir':
            os.makedirs(dst, exist_ok=True)
            try:
                # 等子文件建完再还原目录权限，避免只读目录挡住后面的写入。
                dir_modes[dst] = stat.S_IMODE(os.stat(src).st_mode)
            except OSError:
                pass
            continue
        if kind == 'skip':
            skipped.append({'path': rel, 'reason': extra})
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.lexists(dst):
            raise RuntimeError('目标已存在，拒绝覆盖：%s' % dst)
        if kind == 'symlink':
            new_target = _copy_symlink(src, dst, old_root, new_root)
            expected[rel] = ('symlink', new_target)
            continue
        rewrite = (old_root, new_root) if _needs_rewrite(rel) else None
        digest, changed = _copy_regular(src, dst, rewrite, os.path.dirname(dst))
        expected[rel] = ('file', digest)
        if changed:
            rewritten.append(rel)
        copied += 1
        copied_bytes += int(extra[0])
        now = time.time()
        if on_progress and (now - last_report >= 1.0 or copied % 32 == 0):
            last_report = now
            on_progress({'files_done': copied, 'files_total': scan['files'],
                         'bytes_done': copied_bytes, 'bytes_total': scan['bytes']})

    for path, mode in dir_modes.items():
        try:
            os.chmod(path, mode)
        except OSError:
            pass

    layout = storage_root.ensure_layout(new_root)

    # 最终核对：源目录没有在复制时被改动；目标每个文件 SHA-256 与期望一致；链接目标一致。
    after_entries = list(_walk(old_root))
    after_fp = _fingerprint(after_entries)
    if after_fp != original_fp:
        raise RuntimeError('源目录在迁移过程中发生了变化（可能有程序仍在写入）；已停止，旧根未切换')
    verified = 0
    verified_bytes = 0
    for kind, rel, src, _extra in after_entries:
        if kind not in ('file', 'symlink'):
            continue
        dst = os.path.join(new_root, *rel.split('/'))
        if kind == 'symlink':
            want = expected.get(rel, (None, None))[1]
            if not os.path.islink(dst) or os.readlink(dst) != want:
                raise RuntimeError('最终校验不一致（符号链接）：%s' % rel)
            continue
        want = expected.get(rel, (None, None))[1]
        if not os.path.isfile(dst) or os.path.islink(dst) or _sha256(dst) != want:
            raise RuntimeError('最终校验不一致：%s' % rel)
        verified += 1
        verified_bytes += os.path.getsize(dst)

    manifest = {
        'schema': 1,
        'kind': 'knowledgehub-root-move',
        'job_id': job_id,
        'completed_at': _now(),
        'source_root': old_root,
        'target_root': new_root,
        'files': verified,
        'bytes': verified_bytes,
        'directories': scan['directories'],
        'symlinks': scan['symlinks'],
        'rewritten_config_files': rewritten,
        'skipped': skipped,
        'old_root_kept': True,
        'verification': 'every regular file SHA-256 matched; symlink targets matched; source unchanged',
        'elapsed_sec': round(time.time() - started, 2),
    }
    marker_dir = os.path.join(new_root, '系统数据', '迁移')
    os.makedirs(marker_dir, exist_ok=True)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    suffix = (job_id or uuid.uuid4().hex)[-6:]
    manifest_path = os.path.join(marker_dir, 'root-move-%s-%s.json' % (stamp, suffix))
    with open(manifest_path, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
        f.write('\n')
    return {
        'ok': True,
        'source_root': old_root,
        'target_root': new_root,
        'files': verified,
        'bytes': verified_bytes,
        'directories': scan['directories'],
        'symlinks': scan['symlinks'],
        'rewritten_config_files': rewritten,
        'skipped': skipped,
        'manifest_path': manifest_path,
        'elapsed_sec': manifest['elapsed_sec'],
        'layout': {'root': layout['root']},
    }


# ── 任务入口：由应用在用户确认后拉起，自己独立于 Flask 进程 ────────────────

def _clean_env() -> dict:
    env = os.environ.copy()
    for key in list(env):
        if key in _DERIVED_ENV:
            env.pop(key, None)
    env['KB_RELOCATE_ALLOW_START'] = '1'
    return env


def _run_cmd(cmd, env, timeout=600) -> tuple[int, str]:
    p = subprocess.run(cmd, env=env, text=True, capture_output=True, timeout=timeout)
    out = (p.stdout or '') + (p.stderr or '')
    if out:
        print(out.rstrip(), flush=True)
    return p.returncode, out.strip()


def _update(job: dict, phase: str, message: str, **extra) -> None:
    job.update(extra)
    job['phase'] = phase
    job['message'] = message
    write_job(job)
    print('[relocate] %s %s' % (phase, message), flush=True)


def _default_health_check(expected_root: str) -> bool:
    try:
        port = (os.environ.get('KB_LEGACY_PORT') or os.environ.get('RAG_PORT') or '8770').strip()
        with urllib.request.urlopen(
                'http://127.0.0.1:%s/api/storage/status' % port, timeout=6) as r:
            data = json.loads(r.read().decode('utf-8'))
        return _abs(data.get('root') or '') == _abs(expected_root) and bool(data.get('usable'))
    except Exception:  # noqa: BLE001
        return False


def execute_job(job: dict, *, kbctl: str | None = None, health_check=None,
                grace_sec: float | None = None) -> dict:
    """执行迁移任务。独立进程和单测都用这一个入口。"""
    kbctl = kbctl or kbctl_path()
    health_check = health_check or _default_health_check
    if grace_sec is None:
        try:
            grace_sec = float(os.environ.get('KB_RELOCATE_GRACE', '1.5'))
        except ValueError:
            grace_sec = 1.5
    if grace_sec > 0:
        time.sleep(grace_sec)
    job = dict(job)
    old_root = _abs(job.get('current_root') or '')
    new_root = _abs(job.get('target_root') or '')
    job.update({'started_at': _now(), 'error': '', 'restart_ok': None})
    env = _clean_env()
    switched = False
    stop_ok = False
    try:
        if not old_root or storage_root.configured_root() != old_root:
            raise RuntimeError('开始后知识根配置发生了变化，本次迁移未执行')
        if storage_root.pointer_root() != old_root:
            raise RuntimeError('应用指针与运行中的知识根不一致，本次迁移未执行')
        _update(job, 'stopping', '正在暂停写入（本地服务会短暂断开），等待文件写入结束…')
        rc, out = _run_cmd([kbctl, 'quiesce'], env, timeout=240)
        if rc != 0:
            raise RuntimeError('暂停服务失败：%s' % (out[-600:] or ('退出码 %d' % rc)))
        stop_ok = True
        _update(job, 'copying', '正在完整复制并逐文件校验；请不要关闭软件、不要拔出磁盘…')

        def progress(stats):
            _update(job, 'copying', '正在完整复制并逐文件校验；请不要关闭软件、不要拔出磁盘…', **stats)

        result = perform_move(old_root, new_root, job_id=str(job.get('id') or ''),
                              on_progress=progress)
        job.update({
            'files_total': result['files'],
            'bytes_total': result['bytes'],
            'files_done': result['files'],
            'bytes_done': result['bytes'],
            'rewritten_config_files': result['rewritten_config_files'],
            'skipped': result['skipped'],
            'manifest_path': result['manifest_path'],
        })
        _update(job, 'switching', '复制与校验完成，正在切换知识根…')
        pointer = storage_root.switch_root_pointer(new_root, expected_current=old_root)
        switched = True
        job['pointer'] = pointer
        _update(job, 'restarting', '已切换到新知识根，正在重新启动服务…')
        rc, out = _run_cmd([kbctl, 'start'], env, timeout=700)
        if rc != 0:
            raise RuntimeError('新知识根上启动服务失败：%s' % (out[-1200:] or ('退出码 %d' % rc)))
        if not health_check(new_root):
            raise RuntimeError('服务启动脚本返回成功，但没有确认新知识根已在使用')
        job.update({'restart_ok': True, 'ended_at': _now()})
        _update(job, 'done', '整体迁移完成，已切换到新知识根；旧根完整保留，可以稍后自行备份或清理。')
        return job
    except Exception as e:  # noqa: BLE001
        err = str(e)
        print('[relocate] 失败：%s' % err, flush=True)
        job['error'] = err
        job['ended_at'] = _now()
        try:
            if switched:
                # 指针已切到新根，但新根服务起不来：先停掉可能半启动的新服务，再切回旧根。
                if job.get('phase') == 'restarting':
                    _update(job, 'rolling_back', '新知识根启动失败，正在切回旧根并恢复服务…')
                    _run_cmd([kbctl, 'quiesce'], env, timeout=240)
                    storage_root.switch_root_pointer(old_root, expected_current=new_root)
                    switched = False
                    job['restart_ok'] = False
                    rc, out = _run_cmd([kbctl, 'start'], env, timeout=700)
                    if rc == 0 and health_check(old_root):
                        _update(job, 'rolled_back',
                                '新知识根启动失败，已恢复旧知识根服务；旧根内容未改。错误：%s' % err)
                    else:
                        _update(job, 'failed',
                                '新知识根启动失败，切回旧根后服务也没起来：%s；原错误：%s' % (
                                    out[-600:] or ('退出码 %d' % rc), err))
                    return job
            else:
                _update(job, 'failed', '迁移失败，正在恢复旧根服务…')
                # 即使 quiesce 报错也可能已经停掉了一部分服务；start 是幂等的，尝试恢复。
                rc, out = _run_cmd([kbctl, 'start'], env, timeout=700)
                job['restart_ok'] = bool(rc == 0 and health_check(old_root))
                if not job['restart_ok']:
                    err += '；恢复旧根服务失败：' + (out[-600:] or ('退出码 %d' % rc))
                job['error'] = err
        except Exception as e2:  # noqa: BLE001
            err += '；恢复过程出错：%s' % e2
            job['error'] = err
        _update(job, 'failed', '迁移失败：%s。旧知识根未删除，应用指针未切换。' % err)
        return job


def start_move(raw_target: str) -> dict:
    """用户确认后调用：校验目标、写任务状态并拉起独立迁移进程，立即返回。"""
    if not supported():
        raise ValueError('当前平台或安装方式不支持应用内整体迁移（需要 macOS 桌面版的 kbctl）')
    cur = storage_root.configured_root()
    if not cur:
        raise ValueError('还没有配置统一知识存储根目录，不需要整体迁移')
    prev = read_job()
    if prev and prev.get('phase') in ACTIVE_PHASES and _pid_alive(prev.get('pid')):
        raise RuntimeError('已经有一个整体迁移正在进行，请等待它完成')
    pre = preview(raw_target)
    if not pre.get('allowed'):
        raise ValueError('目标磁盘剩余空间不足：还需要 %.1f MB' %
                         (pre.get('shortfall_bytes', 0) / 1048576.0))
    target, _notes = _validate_target(raw_target, cur)
    # 真正创建目标（仅空目录；validate_new_root 会做同样的程序目录/冲突复核）。
    target, _notes = storage_root.validate_new_root(target)
    if os.listdir(target):
        raise ValueError('目标文件夹不是空的，停止整体迁移')
    job = {
        'schema': SCHEMA,
        'kind': KIND,
        'id': time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:8],
        'phase': 'queued',
        'message': '已排队，马上暂停服务并开始复制…',
        'current_root': cur,
        'target_root': target,
        'files_total': pre['files'],
        'bytes_total': pre['bytes'],
        'files_done': 0,
        'bytes_done': 0,
        'pid': 0,
        'created_at': _now(),
        'log_path': log_file(),
        'error': '',
    }
    write_job(job)
    log_path = log_file()
    os.makedirs(os.path.dirname(log_path) or '.', exist_ok=True)
    cmd = [sys.executable, os.path.abspath(__file__), '--run-job', job['id'],
           '--kbctl', kbctl_path()]
    try:
        with open(log_path, 'ab') as logf:
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=logf, stderr=logf,
                                 start_new_session=True, close_fds=True, cwd=storage_root.BASE)
    except Exception as e:  # noqa: BLE001
        job['phase'] = 'failed'
        job['error'] = '无法启动迁移进程：%s' % e
        job['ended_at'] = _now()
        write_job(job)
        raise RuntimeError(job['error']) from e
    job['pid'] = p.pid
    job['message'] = '迁移进程已启动，准备暂停服务并开始复制…'
    return write_job(job)


def _run_job_cli(job_id: str, kbctl: str) -> int:
    job = read_job()
    if not job or str(job.get('id')) != str(job_id):
        print('[relocate] 找不到任务或任务编号不匹配', file=sys.stderr)
        return 2
    result = execute_job(job, kbctl=kbctl)
    return 0 if result.get('phase') == 'done' else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='知识根整体迁移（内部后台任务；正常请从设置页进入）')
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--run-job', metavar='JOB_ID', help='执行已写入的应用级迁移任务')
    g.add_argument('--preview', metavar='TARGET', help='只检查目标与估算，不写文件')
    ap.add_argument('--kbctl', default='', help='kbctl 路径（默认按安装位置）')
    ap.add_argument('--json', action='store_true')
    ns = ap.parse_args(argv)
    try:
        if ns.preview is not None:
            res = {'ok': True, **preview(ns.preview)}
            print(json.dumps(res, ensure_ascii=False) if ns.json else json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        return _run_job_cli(ns.run_job, ns.kbctl or kbctl_path())
    except Exception as e:  # noqa: BLE001
        print(json.dumps({'ok': False, 'error': str(e)}, ensure_ascii=False) if ns.json
              else '错误：' + str(e), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
