#!/usr/bin/env python3
"""Windows 登录后自动启动知识中枢（S-669）。

只写当前用户的 HKCU Run 项，不需要管理员权限，也不改系统服务或计划任务。
注册的命令用安装目录里的 pythonw.exe 直接运行 windows/kbctl.py start：
pythonw 不打开控制台窗口，kbctl 仍把四个服务写到日志里。关闭时只删本程序
自己的值的 `知识中枢`，不动其它启动项。

这是可选开关：安装器可用 --autostart / --no-autostart 设置，也可以安装后
运行 windows\\开机启动.cmd（不带参数会显示状态并询问）。Windows 实机尚未
验收；测试只验证命令生成与注册表读写逻辑（用假的 winreg）。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

APP_NAME = '知识中枢'
RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'


class AutostartError(RuntimeError):
    """可以直接展示给用户的开机启动设置错误。"""


def _winreg_module():
    if os.name != 'nt':
        raise AutostartError('开机启动只能在 Windows 上设置。')
    import winreg  # noqa: PLC0415 - 仅 Windows 有
    return winreg


def startup_python(layout) -> Path:
    """注册表命令用的解释器：优先 pythonw（不弹控制台），否则回退 python。"""
    venv = Path(layout['venv'])
    pythonw = venv / 'Scripts' / 'pythonw.exe'
    if pythonw.is_file():
        return pythonw
    python = Path(layout['venv_python'])
    if python.is_file():
        return python
    return venv / 'Scripts' / 'pythonw.exe'


def _quote_arg(value) -> str:
    """给 Windows 注册表命令行加引号（路径中的 & 等字符不会被 shell 解释）。"""
    return '"' + str(value).replace('"', '\\"') + '"'


def command(base, layout) -> str:
    """HKCU Run 里保存的命令。

    使用绝对路径，不依赖登录时的 PATH / 当前工作目录。kbctl.py 从 __file__
    自己算 BASE；这里仍显式使用 Windows 路径顺序。
    """
    script = Path(base) / 'windows' / 'kbctl.py'
    return '%s %s start' % (_quote_arg(startup_python(layout)), _quote_arg(script))


def _query_raw(winreg, name):
    key = None
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ)
        value, _kind = winreg.QueryValueEx(key, name)
        return str(value or '')
    except FileNotFoundError:
        return ''
    finally:
        if key is not None:
            winreg.CloseKey(key)


def is_enabled(base, layout, *, winreg_module=None) -> bool:
    """当前用户是否已有本程序的登录启动项（不判断命令是否指向本安装）。"""
    winreg = _winreg_module() if winreg_module is None else winreg_module
    return bool(_query_raw(winreg, APP_NAME))


def query(base, layout, *, winreg_module=None) -> str:
    """返回当前 Run 值；没有则返回空串（供状态页/脚本显示）。"""
    winreg = _winreg_module() if winreg_module is None else winreg_module
    return _query_raw(winreg, APP_NAME)


def set_enabled(base, layout, enabled: bool, *, winreg_module=None) -> str:
    """开启/关闭当前用户的登录启动项，返回写入的命令（关闭时为空串）。"""
    winreg = _winreg_module() if winreg_module is None else winreg_module
    key = None
    try:
        key = winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE)
        if enabled:
            value = command(base, layout)
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, value)
            return value
        try:
            winreg.DeleteValue(key, APP_NAME)
        except FileNotFoundError:
            pass
        return ''
    except OSError as exc:
        raise AutostartError('读写 Windows 开机启动项失败：%s' % exc) from exc
    finally:
        if key is not None:
            winreg.CloseKey(key)


def _paths_module():
    root = str(Path(__file__).resolve().parent.parent)
    if root not in sys.path:
        sys.path.insert(0, root)
    from windows import install_paths  # noqa: PLC0415 - 只取轻量路径，不导入安装器
    return install_paths


def main(argv=None) -> int:
    from windows.console import use_utf8_stdio  # noqa: PLC0415
    use_utf8_stdio()
    ap = argparse.ArgumentParser(description='知识中枢：Windows 登录后自动启动')
    group = ap.add_mutually_exclusive_group()
    group.add_argument('--on', action='store_true', help='开启开机启动')
    group.add_argument('--off', action='store_true', help='关闭开机启动')
    group.add_argument('--status', action='store_true', help='只看当前状态')
    ns = ap.parse_args(argv)
    if os.name != 'nt':
        print('这个脚本只在 Windows 上运行（macOS/Linux 的启动方式见安装说明）。',
              file=sys.stderr)
        return 2
    paths = _paths_module()
    base = Path(__file__).resolve().parent.parent
    env = dict(os.environ)
    layout = paths.runtime_paths(base, env)
    try:
        current = query(base, layout)
        if ns.status:
            print(('已开启：' + current) if current else '开机启动：未开启')
            return 0
        if ns.on or ns.off:
            enabled = bool(ns.on)
        else:
            print(('已开启：' + current) if current else '开机启动：未开启')
            answer = input('要%s登录 Windows 后自动启动知识中枢吗？[y/N] '
                           % ('开启' if not current else '关闭')).strip().lower()
            enabled = answer in ('y', 'yes', '是') if not current else answer not in (
                'y', 'yes', '是')
        if enabled:
            print('已开启登录后自动启动：' + set_enabled(base, layout, True))
        else:
            set_enabled(base, layout, False)
            print('已关闭登录后自动启动。')
        return 0
    except (AutostartError, OSError, EOFError, KeyboardInterrupt) as exc:
        print('设置开机启动失败：%s' % exc, file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
