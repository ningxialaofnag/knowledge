#!/usr/bin/env python3
"""launcher_sync.py — 同步 ~/Applications/知识中枢.app 的启动壳、Info.plist 与图标。

S-627：归档自升级原来只刷新 Info.plist 的版本号和图标，不替换桌面壳二进制。
现在 mac/KBShell 随源码归档分发；升级、启动对账、回滚都走这里的原子替换。
只用标准库；不杀、不重启正在运行的 App（下一次用户重开 App 才用新壳）。
"""
from __future__ import annotations

import os
import plistlib
import shutil
import stat
import struct
import subprocess
import tempfile

BUNDLE_ID = 'trim.knowledgehub.app'
SHELL_MIN_SIZE = 4 * 1024
SHELL_MAX_SIZE = 20 * 1024 * 1024
ICON_NAME = 'AppIcon'
_CODESIGN = '/usr/bin/codesign'

# Mach-O thin：32/64 位，大小端都认（macOS 实际是小端）。
_THIN_MAGICS = {
    b'\xfe\xed\xfa\xce', b'\xce\xfa\xed\xfe',
    b'\xfe\xed\xfa\xcf', b'\xcf\xfa\xed\xfe',
}
# fat：magic -> (struct 前缀, 每个 fat_arch 条目的字节数)
_FAT_MAGICS = {
    b'\xca\xfe\xba\xbe': ('>', 20),
    b'\xbe\xba\xfe\xca': ('<', 20),
    b'\xca\xfe\xba\xbf': ('>', 32),
    b'\xbf\xba\xfe\xca': ('<', 32),
}


class LauncherError(RuntimeError):
    """启动壳/启动器刷新失败（可展示给用户）。"""


def default_app_path():
    return os.path.join(os.path.expanduser('~'), 'Applications', '知识中枢.app')


def validate_shell(path):
    """确认 mac/KBShell 是大小合理的 Mach-O（thin 或 fat）；否则抛 LauncherError。

    只用文件头魔数与结构范围检查，不依赖外部命令、不执行目标文件。
    """
    if not path or not os.path.lexists(path):
        raise LauncherError('缺少启动壳：%s' % (path or '?'))
    if os.path.islink(path) or not os.path.isfile(path):
        raise LauncherError('启动壳不是普通文件：%s' % path)
    try:
        size = os.path.getsize(path)
        with open(path, 'rb') as f:
            head = f.read(4096)
    except OSError as e:
        raise LauncherError('读取启动壳失败：%s' % e)
    if size < SHELL_MIN_SIZE or size > SHELL_MAX_SIZE:
        raise LauncherError('启动壳大小异常（%d 字节，要求 4KB~20MB）：%s' % (size, path))
    magic = head[:4]
    if magic in _THIN_MAGICS:
        need = 32 if magic in (b'\xfe\xed\xfa\xcf', b'\xcf\xfa\xed\xfe') else 28
        if size < need:
            raise LauncherError('启动壳 Mach-O 文件头不完整：%s' % path)
        return True
    if magic in _FAT_MAGICS:
        prefix, entry_size = _FAT_MAGICS[magic]
        if len(head) < 8:
            raise LauncherError('启动壳 fat 文件头不完整：%s' % path)
        n = struct.unpack_from(prefix + 'I', head, 4)[0]
        if n < 1 or n > 16:
            raise LauncherError('启动壳 fat 架构数量异常（%d）：%s' % (n, path))
        end = 8 + n * entry_size
        if len(head) < end:
            raise LauncherError('启动壳 fat 架构表不完整：%s' % path)
        try:
            with open(path, 'rb') as f:
                for i in range(n):
                    off = 8 + i * entry_size
                    if entry_size == 20:
                        _cpu, _sub, slice_off, slice_size, _align = struct.unpack_from(
                            prefix + 'iiIII', head, off)
                    else:
                        _cpu, _sub, slice_off, slice_size, _align, _res = struct.unpack_from(
                            prefix + 'iiQQII', head, off)
                    if slice_size < 28 or slice_off < end or slice_off + slice_size > size:
                        raise LauncherError('启动壳 fat 架构范围异常：%s' % path)
                    f.seek(slice_off)
                    if f.read(4) not in _THIN_MAGICS:
                        raise LauncherError('启动壳 fat 内不是 Mach-O：%s' % path)
        except OSError as e:
            raise LauncherError('读取启动壳失败：%s' % e)
        return True
    raise LauncherError('启动壳不是有效的 Mach-O（魔数 %s）：%s' % (magic.hex(), path))


def is_valid_shell(path):
    try:
        validate_shell(path)
        return True
    except LauncherError:
        return False


def _safe_basename(name):
    if not isinstance(name, str) or not name or name != name.strip():
        return False
    if name in ('.', '..') or '\x00' in name or '/' in name or '\\' in name:
        return False
    return os.path.basename(name) == name


def inspect_launcher(app_path=None):
    """读取并校验启动器 Info.plist；不存在/不是本产品返回 None，可执行名不安全抛错。"""
    app = app_path or default_app_path()
    info_path = os.path.join(app, 'Contents', 'Info.plist')
    if not os.path.isfile(info_path):
        return None
    try:
        with open(info_path, 'rb') as f:
            info = plistlib.load(f)
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(info, dict) or info.get('CFBundleIdentifier') != BUNDLE_ID:
        return None
    exe_name = info.get('CFBundleExecutable')
    macos_dir = os.path.join(app, 'Contents', 'MacOS')
    if exe_name is None:
        # 旧测试/残缺 plist 没有 CFBundleExecutable：只能刷 plist/图标，不能定位/替换壳。
        return {
            'app': app, 'info_path': info_path, 'info': info,
            'exe_name': '', 'exe_path': '', 'macos_dir': macos_dir,
        }
    if not _safe_basename(exe_name):
        raise LauncherError('Info.plist 的 CFBundleExecutable 不是安全文件名：%r' % (exe_name,))
    exe_path = os.path.join(macos_dir, exe_name)
    try:
        inside = os.path.commonpath([os.path.abspath(macos_dir), os.path.abspath(exe_path)])
    except ValueError:
        inside = ''
    if inside != os.path.abspath(macos_dir):
        raise LauncherError('CFBundleExecutable 越出 Contents/MacOS：%r' % (exe_name,))
    return {
        'app': app,
        'info_path': info_path,
        'info': info,
        'exe_name': exe_name,
        'exe_path': exe_path,
        'macos_dir': macos_dir,
    }


def is_our_app(app_path=None):
    try:
        return inspect_launcher(app_path) is not None
    except LauncherError:
        return False


def same_file_bytes(a, b):
    if not os.path.isfile(a) or not os.path.isfile(b):
        return False
    try:
        if os.path.getsize(a) != os.path.getsize(b):
            return False
        with open(a, 'rb') as fa, open(b, 'rb') as fb:
            while True:
                ca = fa.read(256 * 1024)
                cb = fb.read(256 * 1024)
                if ca != cb:
                    return False
                if not ca:
                    return True
    except OSError:
        return False


def _fsync_dir(path):
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _atomic_write_bytes(path, data, mode=None):
    directory = os.path.dirname(path) or '.'
    os.makedirs(directory, exist_ok=True)
    if mode is None:
        try:
            mode = stat.S_IMODE(os.stat(path).st_mode)
        except OSError:
            mode = 0o644
    fd, tmp = tempfile.mkstemp(prefix='.kb-launcher-', dir=directory)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
        _fsync_dir(directory)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _atomic_copy_file(src, dst, mode=0o755):
    """同目录临时文件 + fsync + chmod + os.replace 原子替换 dst。"""
    directory = os.path.dirname(dst) or '.'
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.kb-launcher-', dir=directory)
    try:
        with os.fdopen(fd, 'wb') as out, open(src, 'rb') as inp:
            shutil.copyfileobj(inp, out, 256 * 1024)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, dst)
        _fsync_dir(directory)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def backup_launcher_exe(exe_path, backup_dir, exe_name):
    """把旧 app 可执行文件备份到 backup_dir/launcher/<exe>，保留 mode。"""
    if not backup_dir or not os.path.isfile(exe_path):
        return ''
    dst_dir = os.path.join(backup_dir, 'launcher')
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, exe_name)
    if not os.path.exists(dst):
        shutil.copy2(exe_path, dst)
        try:
            os.chmod(dst, stat.S_IMODE(os.stat(exe_path).st_mode))
        except OSError:
            pass
    return dst


def _resign_ad_hoc(app):
    if not os.path.isfile(_CODESIGN):
        raise LauncherError('需要重新 ad-hoc 签名，但找不到 %s' % _CODESIGN)
    try:
        p = subprocess.run(
            [_CODESIGN, '--force', '--sign', '-', '--timestamp=none', app],
            capture_output=True, text=True, timeout=120)
    except Exception as e:  # noqa: BLE001
        raise LauncherError('重新 ad-hoc 签名失败：%s' % e)
    if p.returncode != 0:
        raise LauncherError('重新 ad-hoc 签名失败：%s' %
                            ((p.stderr or p.stdout or '').strip()[-400:]))
    try:
        p = subprocess.run([_CODESIGN, '--verify', '--strict', app],
                           capture_output=True, text=True, timeout=120)
    except Exception as e:  # noqa: BLE001
        raise LauncherError('启动包签名校验失败：%s' % e)
    if p.returncode != 0:
        raise LauncherError('启动包签名校验失败：%s' %
                            ((p.stderr or p.stdout or '').strip()[-400:]))


def refresh_launcher(base, version, backup_dir=None, restore=False, app_path=None):
    """刷新 ~/Applications/知识中枢.app 的启动壳、版本号与图标。

    - restore=False：若 base/mac/KBShell 存在，校验后只在字节不同时原子替换 app 可执行文件；
      旧 app 可执行文件先备份到 backup_dir/launcher/。base 没有 mac/KBShell（旧归档）时
      保持旧行为：只刷新 Info.plist/图标。
    - restore=True：从 backup_dir/launcher/ 原子恢复旧 app 可执行文件（若存在备份），
      然后恢复 Info.plist 版本号与图标。
    - bundle 原先有 Contents/_CodeSignature 且可执行文件被替换时，重新 ad-hoc 签名并校验。
    返回结果字典；app 不存在或不是本产品时返回 skipped 结果，不触碰任何文件。
    """
    ctx = inspect_launcher(app_path)
    if ctx is None:
        return {'ok': True, 'skipped': 'not-found-or-foreign', 'replaced': False,
                'restored': False, 'backup': '', 'signed': False,
                'plist_changed': False, 'icon': ''}
    app = ctx['app']
    info = ctx['info']
    info_path = ctx['info_path']
    exe_name = ctx['exe_name']
    exe_path = ctx['exe_path']
    has_sig_dir = os.path.isdir(os.path.join(app, 'Contents', '_CodeSignature'))
    result = {'ok': True, 'skipped': '', 'app': app, 'executable': exe_path,
              'replaced': False, 'restored': False, 'backup': '', 'signed': False,
              'plist_changed': False, 'icon': ''}
    needs_sign = False

    if restore:
        backup_exe = (os.path.join(backup_dir, 'launcher', exe_name)
                      if backup_dir and exe_path else '')
        if backup_exe and os.path.isfile(backup_exe):
            validate_shell(backup_exe)
            if not same_file_bytes(backup_exe, exe_path):
                try:
                    mode = stat.S_IMODE(os.stat(backup_exe).st_mode)
                except OSError:
                    mode = 0o755
                _atomic_copy_file(backup_exe, exe_path, mode=mode)
                result['restored'] = True
                if has_sig_dir:
                    needs_sign = True
        else:
            result['skipped'] = 'no-launcher-backup'
    else:
        shell_src = os.path.join(base, 'mac', 'KBShell') if base else ''
        if shell_src and os.path.lexists(shell_src) and exe_path:
            validate_shell(shell_src)
            if not same_file_bytes(shell_src, exe_path):
                if os.path.exists(exe_path):
                    if not backup_dir:
                        raise LauncherError('替换启动壳前必须提供备份目录 backup_dir')
                    result['backup'] = backup_launcher_exe(exe_path, backup_dir, exe_name)
                try:
                    _atomic_copy_file(shell_src, exe_path, mode=0o755)
                except OSError as e:
                    raise LauncherError('替换启动壳失败：%s' % e)
                result['replaced'] = True
                if has_sig_dir:
                    needs_sign = True

    if version:
        changed = False
        for key in ('CFBundleShortVersionString', 'CFBundleVersion'):
            if info.get(key) != version:
                info[key] = version
                changed = True
        if info.get('CFBundleIconFile') != ICON_NAME:
            info['CFBundleIconFile'] = ICON_NAME
            changed = True
        if changed:
            try:
                _atomic_write_bytes(info_path, plistlib.dumps(info))
                result['plist_changed'] = True
                if has_sig_dir:
                    needs_sign = True
            except (OSError, plistlib.PlistTypeError, TypeError, ValueError):
                pass
    elif info.get('CFBundleIconFile') != ICON_NAME:
        info['CFBundleIconFile'] = ICON_NAME
        try:
            _atomic_write_bytes(info_path, plistlib.dumps(info))
            result['plist_changed'] = True
            if has_sig_dir:
                needs_sign = True
        except (OSError, plistlib.PlistTypeError, TypeError, ValueError):
            pass

    # 图标来源：DMG payload 是 mac/AppIcon.icns；Gitee 源码归档只有
    # mac/installer/AppIcon.icns —— 两处都找（0.0.96 实机升级时漏了后一处）。
    icon_src = ''
    for cand in (os.path.join(base, 'mac', 'AppIcon.icns') if base else '',
                 os.path.join(base, 'mac', 'installer', 'AppIcon.icns') if base else ''):
        if cand and os.path.isfile(cand):
            icon_src = cand
            break
    if icon_src:
        try:
            res = os.path.join(app, 'Contents', 'Resources')
            os.makedirs(res, exist_ok=True)
            shutil.copy2(icon_src, os.path.join(res, 'AppIcon.icns'))
            os.utime(app, None)
            result['icon'] = icon_src
            if has_sig_dir:
                needs_sign = True
        except OSError:
            pass
    # 重新签名必须放在所有改动（可执行文件 + Info.plist + 图标）之后，否则签名会被
    # 后续的原子写 Info.plist 弄失效（codesign --verify 报 plist/signature modified）。
    if needs_sign:
        _resign_ad_hoc(app)
        result['signed'] = True
    return result
