#!/usr/bin/env python3
"""Windows 原生窗口壳（S-680）。

双击 windows\\启动知识中枢.cmd 后，用本机 Edge WebView2 打开独立窗口：

1. 复用 windows/kbctl.py 的知识根、端口和服务契约，先拉起四个本地服务；
2. 等服务健康后，用 pywebview 的原生 Windows 窗口（WebView2）显示 8765；
3. 窗口关闭后停掉这四个服务，退出 shell；`--keep-running` 可选择保留服务。

单实例：同一知识根下只允许一个 shell 窗口；再次启动会唤起已有窗口，不再
启动第二套服务。所有窗口启动/关闭都写 <知识根>\\日志\\shell.log，pythonw
没有控制台时也不丢错误信息（失败时另弹 Windows 消息框）。

这是代码层的桌面壳，Windows 真机上的首次启动/关闭/升级仍属 A-10 验收范围。
"""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import os
import sys
import time
import traceback
import webbrowser

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import rag_utils as ru  # noqa: E402
from windows import kbctl  # noqa: E402
from windows.console import use_utf8_stdio  # noqa: E402

APP_NAME = '知识中枢'
WINDOW_TITLE = APP_NAME
WINDOW_SIZE = (1280, 840)
WINDOW_MIN_SIZE = (900, 600)
SHELL_LOG = 'shell.log'
SHELL_LOCK = '.kbshell.lock'
WEBVIEW2_DOWNLOAD = 'https://developer.microsoft.com/microsoft-edge/webview2/'


class ShellError(RuntimeError):
    """可以直接展示给用户的桌面壳错误。"""


def _log(path, text) -> None:
    if not path:
        return
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'a', encoding='utf-8') as fh:
            fh.write(str(text).rstrip() + '\n')
    except OSError:
        pass


def _message_box(text) -> bool:
    """pythonw 没有控制台；Windows 上用系统消息框显示真正阻断启动的错误。"""
    if os.name != 'nt':
        return False
    try:
        ctypes.windll.user32.MessageBoxW(None, str(text), APP_NAME, 0x10)
        return True
    except Exception:  # noqa: BLE001 消息框失败不能盖住原错误
        return False


def _report(log_path, text, notify=None) -> None:
    _log(log_path, text)
    if notify is not None:
        notify(text)
        return
    if _message_box(text):
        return
    try:
        print(text, file=sys.stderr)
    except Exception:  # noqa: BLE001 pythonw 的 stderr 可能是 None
        pass


@contextlib.contextmanager
def _log_stdio(path):
    """pythonw 下把 kbctl 的 print 和子模块输出收进 shell.log。"""
    old_out, old_err = sys.stdout, sys.stderr
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'a', encoding='utf-8', buffering=1) as log:
        sys.stdout = log
        sys.stderr = log
        try:
            yield
        finally:
            sys.stdout, sys.stderr = old_out, old_err


def build_context(base=None, env=None) -> tuple[dict, dict, list]:
    """校验知识根与四个服务契约；不启动进程、不建空知识根。"""
    env, layout = kbctl.prepare_ports(base or BASE, env)
    err = kbctl.validate_root(layout)
    if err:
        raise ShellError(err)
    specs = kbctl.service_specs(layout, env)
    missing = kbctl.preflight(specs)
    if missing:
        raise ShellError('缺少运行环境或代码：\n  ' + '\n  '.join(missing))
    return env, layout, specs


def webview2_problem() -> str:
    """返回 WebView2 壳不可用的原因；空字符串表示当前环境已具备。"""
    if os.name != 'nt':
        return 'Windows 原生桌面窗口只能在 Windows 上启动。'
    try:
        import webview  # noqa: F401
        from webview.platforms import edgechromium  # noqa: F401
        from Microsoft.Web.WebView2.Core import CoreWebView2Environment  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001 缺包或 pythonnet/WebView2 装载失败
        return ('知识中枢桌面壳缺少 WebView2 运行组件（%s）。请重新运行安装器安装 '
                'requirements-windows.txt 中的 pywebview，再从微软下载安装 Edge '
                'WebView2 运行时：%s' % (exc, WEBVIEW2_DOWNLOAD))
    try:
        version = CoreWebView2Environment.GetAvailableBrowserVersionString()
    except Exception as exc:  # noqa: BLE001
        return '检测 WebView2 运行时失败：%s。可安装后重试：%s' % (
            exc, WEBVIEW2_DOWNLOAD)
    if not version:
        return ('没有检测到 Microsoft Edge WebView2 运行时。请安装：%s'
                % WEBVIEW2_DOWNLOAD)
    return ''


def _focus_existing_window(timeout=2.0) -> bool:
    """唤起已持有的 shell 窗口；不改变服务生命周期。"""
    if os.name != 'nt':
        return False
    try:
        user32 = ctypes.windll.user32
        user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
        user32.FindWindowW.restype = ctypes.c_void_p
    except Exception:  # noqa: BLE001 非 Windows 或 API 不可用
        return False
    deadline = time.monotonic() + timeout
    while True:
        try:
            hwnd = user32.FindWindowW(None, WINDOW_TITLE)
            if hwnd:
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                user32.SetForegroundWindow(hwnd)
                return True
        except Exception:  # noqa: BLE001
            return False
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)


def _default_start(layout, specs, env) -> int:
    lock_path = os.path.join(layout['log_dir'], '.kbctl.lock')
    try:
        with ru.FileLock(lock_path, timeout=60):
            return kbctl.start(layout, specs, env)
    except TimeoutError as exc:
        print('[shell] 另一个服务控制流程正在运行：%s' % exc)
        return 1


def _default_stop(layout, specs) -> int:
    lock_path = os.path.join(layout['log_dir'], '.kbctl.lock')
    try:
        with ru.FileLock(lock_path, timeout=60):
            return kbctl.stop(layout, specs)
    except TimeoutError:
        return 1


def _open_window(url, layout, env) -> None:
    import webview

    storage = os.path.join(kbctl.app_data_dir(env), 'WebView2')
    os.makedirs(storage, exist_ok=True)
    webview.create_window(
        WINDOW_TITLE,
        url,
        width=WINDOW_SIZE[0],
        height=WINDOW_SIZE[1],
        min_size=WINDOW_MIN_SIZE,
        confirm_close=False,
        text_select=True,
        zoomable=True,
    )
    webview.start(
        gui='edgechromium',
        private_mode=False,
        storage_path=storage,
    )


def _parse_args(argv=None):
    ap = argparse.ArgumentParser(description='知识中枢 Windows 原生窗口壳')
    ap.add_argument('--check', action='store_true',
                    help='只检查 pywebview / WebView2 是否就绪')
    ap.add_argument('--keep-running', action='store_true',
                    help='关闭窗口后保留四个本地服务（默认随窗口停止）')
    return ap.parse_args(argv)


def run_shell(
    argv=None,
    *,
    window_runner=None,
    start_services=None,
    stop_services=None,
    focus_existing=None,
    status_check=None,
    browser_opener=None,
    notify=None,
) -> int:
    """启动/关闭窗口壳。参数可注入，供非 Windows 测试验证生命周期。"""
    ns = _parse_args(argv)
    if ns.check:
        problem = (status_check or webview2_problem)()
        if problem:
            print('KB_SHELL_CHECK_FAIL ' + problem)
            return 1
        print('KB_SHELL_CHECK_OK 桌面窗口可启动')
        return 0

    try:
        env, layout, specs = build_context()
    except (ShellError, kbctl.KbctlError) as exc:
        _report('', '知识中枢无法启动：\n%s' % exc, notify)
        return 2
    log_path = os.path.join(layout['log_dir'], SHELL_LOG)
    try:
        os.makedirs(layout['log_dir'], exist_ok=True)
    except OSError as exc:
        _report('', '知识根里的日志目录建不了：%s\n%s' % (layout['log_dir'], exc), notify)
        return 2

    lock = ru.FileLock(os.path.join(layout['log_dir'], SHELL_LOCK), timeout=0)
    try:
        lock.acquire()
    except TimeoutError:
        if not (focus_existing or _focus_existing_window)():
            _report(
                log_path,
                '知识中枢已经在运行（%s）。如果没有看到窗口，请在任务栏查找「%s」，'
                '或先运行 windows\\停止知识中枢.cmd。' % (layout['log_dir'], APP_NAME),
                notify,
            )
        return 0

    started = False
    try:
        problem = (status_check or webview2_problem)()
        if problem:
            _report(log_path, problem + '\n将改用默认浏览器打开知识中枢。', notify)
            try:
                with _log_stdio(log_path):
                    rc = (start_services or _default_start)(layout, specs, env)
            except Exception:  # noqa: BLE001
                _report(log_path, '四个本地服务启动失败：\n' + traceback.format_exc(), notify)
                return 2
            if rc:
                _report(
                    log_path,
                    '四个本地服务启动失败（退出码 %s）。日志目录：%s'
                    % (rc, layout['log_dir']),
                    notify,
                )
                return int(rc) or 1
            url = 'http://127.0.0.1:%d/' % int(layout['ports']['http'])
            try:
                (browser_opener or webbrowser.open)(url)
            except Exception as exc:  # noqa: BLE001
                _report(log_path, '默认浏览器没能打开：%s。请手工打开 %s' % (exc, url), notify)
                return 2
            return 0
        try:
            with _log_stdio(log_path):
                rc = (start_services or _default_start)(layout, specs, env)
        except Exception:  # noqa: BLE001 启动异常要让人看见，不能只丢在 pythonw
            _report(log_path, '四个本地服务启动失败：\n' + traceback.format_exc(), notify)
            return 2
        if rc:
            _report(
                log_path,
                '四个本地服务启动失败（退出码 %s）。日志目录：%s' % (rc, layout['log_dir']),
                notify,
            )
            return int(rc) or 1
        started = True

        url = 'http://127.0.0.1:%d/' % int(layout['ports']['http'])
        try:
            with _log_stdio(log_path):
                (window_runner or _open_window)(url, layout, env)
        except Exception:  # noqa: BLE001
            _report(log_path, '桌面窗口没有打开：\n' + traceback.format_exc(), notify)
            return 2
        return 0
    finally:
        if started and not ns.keep_running:
            try:
                with _log_stdio(log_path):
                    rc = (stop_services or _default_stop)(layout, specs)
                if rc:
                    _log(log_path, '[shell] 关闭窗口后停止服务失败，退出码 %s' % rc)
            except Exception:  # noqa: BLE001 退出清理不能反过来卡住窗口退出
                _log(log_path, '[shell] 关闭窗口后停止服务异常：\n' + traceback.format_exc())
        lock.release()


def main(argv=None) -> int:
    use_utf8_stdio()
    try:
        return run_shell(argv)
    except Exception:  # noqa: BLE001 最后兜底：pythonw 下也要有可见错误
        message = '知识中枢窗口壳没能启动：\n' + traceback.format_exc()
        if not _message_box(message):
            try:
                print(message, file=sys.stderr)
            except Exception:  # noqa: BLE001
                pass
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
