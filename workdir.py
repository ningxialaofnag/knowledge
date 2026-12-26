"""工作目录：用户可见的文档库主目录。

这里放的是上传/扫描进来的原件副本和整理后的可读文档；知识索引等运行数据
仍留在应用数据目录。工作目录可以在「系统设置 → 目录同步」里更换，主路径
记在 ``知识库位置.txt`` 第一行（旧安装器和壳本来就读这一行）。

更换时先把现有文件完整复制到新目录，再原子改名到位，最后才保存设置；
旧目录原样保留，不删。正在运行的进程要重启后才会切到新目录，界面会明确
提示。复制失败、目标有内容、目标与资料目录重叠都不会改动当前设置。
"""
from __future__ import annotations

import os
import shutil
import threading
import time

import config
import dirsync
import docroots

_LOCK = threading.Lock()
_IGNORE = {'.DS_Store', '.localized', 'Thumbs.db', 'desktop.ini'}


def _abs(path):
    return os.path.realpath(os.path.abspath(os.path.expanduser(str(path).strip())))


def _under(path, base):
    try:
        return os.path.commonpath([path, base]) == base
    except ValueError:
        return False


def _overlap(a, b):
    return _under(a, b) or _under(b, a)


def current():
    return _abs(config.WORKDOCS_DIR)


def list_file():
    explicit = (os.environ.get('RAG_WORKDOCS_LIST') or '').strip()
    if explicit:
        return os.path.abspath(os.path.expanduser(explicit))
    return os.path.join(os.path.dirname(_abs(config.DATA_DIR)), '知识库位置.txt')


def _read_lines():
    try:
        with open(list_file(), encoding='utf-8') as f:
            return f.read().splitlines()
    except OSError:
        return []


def _write_lines(lines):
    path = list_file()
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines).rstrip('\n') + '\n')
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    docroots.reset()


def _saved_primary():
    for line in _read_lines():
        raw = line.strip()
        if raw and not raw.startswith('#'):
            return _abs(os.path.expanduser(raw))
    return ''


def _write_primary(new_primary):
    lines = _read_lines()
    out = []
    replaced = False
    for line in lines:
        raw = line.strip()
        if raw and not raw.startswith('#') and not replaced:
            out.append(new_primary)
            replaced = True
        else:
            out.append(line)
    if not replaced:
        out.insert(0, new_primary)
    _write_lines(out)


def _output_dir():
    return str(getattr(config, 'OUTPUT_DIR', '') or '')


def status():
    cur = current()
    saved = _saved_primary() or cur
    pending = saved != cur
    exists = os.path.isdir(cur)
    info = {
        'ok': True,
        'current': cur,
        'saved': saved,
        'pending': pending,
        'restart_required': pending,
        'exists': exists,
        'writable': bool(exists and os.access(cur, os.W_OK)),
        'list_file': list_file(),
        'data_dir': _abs(config.DATA_DIR),
        'output_dir': _output_dir(),
        'knowledge_root': getattr(config, 'KNOWLEDGE_ROOT', '') or '',
        'hint': (('知识存储根目录：%s；文档固定在 %s，其他数据也在根内。' % (
                    config.KNOWLEDGE_ROOT, config.WORKDOCS_DIR))
                 if getattr(config, 'KNOWLEDGE_ROOT', '') else
                 '上传和扫描进来的原件副本、整理后的可读文档都保存在这里；'
                 '知识索引、配置等运行数据仍在应用数据目录。'),
    }
    if pending:
        info['note'] = '新工作目录已保存。请关闭并重新打开知识中枢后生效；重启前仍使用原目录，原目录未删除。'
    elif not exists:
        info['note'] = '当前工作目录现在不可用，可能外接硬盘/U 盘未连接；请重新接上后再使用或更换目录。'
    else:
        info['note'] = '当前正在使用这个工作目录。'
    return info


def _target_blockers(real):
    if not os.path.isdir(real):
        return '目录不存在，请先创建或选择一个已有的文件夹'
    for dp, dns, fns in os.walk(real, followlinks=False):
        for fn in fns:
            if fn not in _IGNORE:
                return '目标目录里已经有文件（%s）；请选择一个空文件夹' % fn
        for dn in dns:
            if os.path.islink(os.path.join(dp, dn)):
                return '目标目录里有快捷链接/符号链接（%s）；请选择一个空文件夹' % dn
    return ''


def _validate_target(path):
    raw = str(path or '').strip()
    if not raw or '\x00' in raw or '\n' in raw or '\r' in raw:
        raise ValueError('请选择一个目录')
    expanded = os.path.expanduser(raw)
    if not os.path.isabs(expanded):
        raise ValueError('请填写绝对路径（例如 /Users/你的名字/文档）')
    real = _abs(expanded)
    cur = current()
    if real == cur:
        raise ValueError('这已经是当前工作目录')
    if _overlap(real, cur):
        raise ValueError('新工作目录不能放在当前工作目录里面，也不能包含当前工作目录')
    internal = [
        ('数据', getattr(config, 'DATA_DIR', '')),
        ('收件箱', getattr(config, 'INBOX_DIR', '')),
        ('日志', getattr(config, 'LOG_DIR', '')),
        ('程序', getattr(config, 'BASE', '')),
    ]
    for label, item in internal:
        if item and _overlap(real, _abs(item)):
            raise ValueError('不能选择软件自己的%s目录：%s' % (label, real))
    if not os.path.isdir(real):
        raise ValueError('目录不存在，请先创建或选择一个已有的文件夹')
    probe = os.path.join(real, '.kb-workdir-probe-%d' % os.getpid())
    try:
        with open(probe, 'x', encoding='utf-8') as f:
            f.write('ok')
        os.unlink(probe)
    except OSError as exc:
        try:
            os.unlink(probe)
        except OSError:
            pass
        raise ValueError('这个目录不可写：%s' % exc) from exc
    try:
        state = dirsync.load_state()
    except Exception:  # noqa: BLE001
        state = {}
    for src in state.get('sources') or []:
        other = _abs(src.get('path') or '')
        if other and _overlap(real, other):
            raise ValueError('新工作目录和资料目录「%s」重叠，请换一个文件夹' %
                             (src.get('label') or other))
    for root in docroots.roots()[1:]:
        other = _abs(root.get('path') or '')
        if other and _overlap(real, other):
            raise ValueError('新工作目录和只读资料文件夹「%s」重叠，请换一个文件夹' %
                             (root.get('label') or other))
    why = _target_blockers(real)
    if why:
        raise ValueError(why)
    return real


def _clear_target(real):
    for dp, dns, fns in os.walk(real, topdown=False, followlinks=False):
        for fn in fns:
            if fn not in _IGNORE:
                raise RuntimeError('目标目录在复制期间多出了文件：%s' % fn)
            os.unlink(os.path.join(dp, fn))
        for dn in dns:
            full = os.path.join(dp, dn)
            if os.path.islink(full):
                raise RuntimeError('目标目录在复制期间多出了链接：%s' % dn)
            os.rmdir(full)
    os.rmdir(real)


def _copy_tree(src, dst):
    files = 0
    total = 0
    skipped = 0
    os.makedirs(dst, exist_ok=True)
    if not os.path.isdir(src):
        return files, total, skipped
    for dp, dns, fns in os.walk(src, followlinks=False):
        for dn in list(dns):
            full = os.path.join(dp, dn)
            if os.path.islink(full):
                dns.remove(dn)
                skipped += 1
        rel = os.path.relpath(dp, src)
        target_dir = dst if rel == '.' else os.path.join(dst, rel)
        os.makedirs(target_dir, exist_ok=True)
        for fn in fns:
            full = os.path.join(dp, fn)
            if os.path.islink(full) or not os.path.isfile(full):
                skipped += 1
                continue
            try:
                shutil.copy2(full, os.path.join(target_dir, fn))
                files += 1
                total += os.path.getsize(full)
            except OSError as exc:
                raise RuntimeError('复制到新工作目录失败（%s）；当前工作目录未改动' % exc) from exc
    return files, total, skipped


def set_primary(path):
    """复制现有资料到新目录并保存为其后启动使用的工作目录。"""
    with _LOCK:
        if getattr(config, 'KNOWLEDGE_ROOT', ''):
            raise ValueError('已配置知识存储根目录，文档目录固定在 %s；不能单独改到根外。'
                             '需要换位置请走整体迁移。' % config.WORKDOCS_DIR)
        cur = current()
        if _saved_primary() and _saved_primary() != cur:
            raise ValueError('新工作目录已经保存，请先重启知识中枢生效后再更换')
        if not os.path.isdir(cur):
            raise RuntimeError('当前工作目录现在不可用，可能外接硬盘/U 盘未连接。'
                               '请先重新连接原来的磁盘，再更换目录，避免漏掉旧资料。')
        target = _validate_target(path)
        started = time.time()
        staging = os.path.join(
            os.path.dirname(target),
            '.kb-workdir-%s-%d' % (os.path.basename(target.rstrip(os.sep)) or 'root', os.getpid()),
        )
        if os.path.exists(staging):
            raise RuntimeError('临时复制目录已存在，请稍后重试：%s' % staging)
        os.makedirs(staging, exist_ok=False)
        files = 0
        total = 0
        skipped = 0
        try:
            files, total, skipped = _copy_tree(cur, staging)
            why = _target_blockers(target)
            if why:
                raise ValueError(why)
            _clear_target(target)
            os.replace(staging, target)
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        try:
            _write_primary(target)
        except OSError as exc:
            raise RuntimeError('资料已复制到新目录，但保存设置失败（%s）；'
                               '当前仍使用原目录，资料没有丢失' % exc) from exc
        # S-599：旧 config/system.json 里常存着出厂默认的 upload.doc_dir；
        # 只改知识库位置.txt 会让目录同步/上传解析继续往旧工作目录搬。两处
        # 一起改；失败则把清单首行改回去，保持当前工作目录不变。
        try:
            import config_manager as cm
            cm.follow_workdir(cur, target)
        except Exception as exc:  # noqa: BLE001
            try:
                _write_primary(cur)
            except Exception:
                pass
            raise RuntimeError('资料已复制到新目录，但同步保存上传文档库设置失败（%s）；'
                               '当前仍使用原目录，资料没有丢失' % exc) from exc
        return dict(status(), ok=True, old_dir=cur, new_dir=target,
                    copied_files=files, copied_bytes=total,
                    skipped_special=skipped,
                    elapsed_sec=round(time.time() - started, 3))
