#!/usr/bin/env python3
"""windows/uninstall.py — Windows 停止服务与卸载运行环境（S-670）。

默认只停止四个本地服务、移除登录启动项，并删除安装器生成的 runtime\\ 目录
（两个 venv、模型与缓存）。**绝不删除知识存储根、应用级知识根指针、用户自己的
其它文件。** 想连程序目录一起删，必须显式用 --remove-program，并且先通过安全
检查：目录里要有知识中枢的程序标记，且知识根不能在这个目录里面。

这个脚本在 Windows 实机验收前只做了 macOS 上的纯逻辑与临时目录测试；它不是
A-10 已验收的证明。Python 正在运行时占着 runtime\\venv 里的文件，所以当脚本
本身由 runtime\\venv 的 python 启动时，会把清理动作交给退出后的临时 .cmd
（等待本进程退出，再 rmdir）。程序目录整体删除也走同一条退出后清理路径。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from windows.console import use_utf8_stdio  # noqa: E402

PROGRAM_MARKERS = (
    'windows/setup.py',
    'windows/kbctl.py',
    'config.py',
    'kb-next/main.py',
)
CONFIRM_KEEP = '知识存储根目录和其中的全部知识数据会保留。'


def _abs_path(path) -> str:
    return os.path.realpath(os.path.abspath(os.path.expanduser(str(path))))


def _same_or_inside(path, parent) -> bool:
    """path 等于 parent 或在 parent 里面；跨盘符返回 False。"""
    try:
        path = os.path.normcase(_abs_path(path))
        parent = os.path.normcase(_abs_path(parent))
        return os.path.commonpath([path, parent]) == parent
    except (ValueError, OSError):
        return False


def program_removal_problem(base, root, env=None) -> str:
    """整删程序目录前检查；不安全时返回可展示的拒绝原因，空串=允许。"""
    base = _abs_path(base)
    env = os.environ if env is None else env
    if not os.path.isdir(base):
        return '程序目录不存在：%s' % base
    missing = [rel for rel in PROGRAM_MARKERS
               if not os.path.isfile(os.path.join(base, rel))]
    if missing:
        return ('这个文件夹不像知识中枢程序目录（缺少 %s），为免误删已停止。'
                % '、'.join(missing))
    home = _abs_path(os.path.expanduser('~'))
    protected = [home]
    for name in ('APPDATA', 'LOCALAPPDATA', 'SystemRoot', 'windir'):
        value = (env.get(name) or '').strip()
        if value:
            protected.append(_abs_path(value))
    for p in protected:
        if os.path.normcase(base) == os.path.normcase(p):
            return '拒绝删除用户主目录或系统目录：%s' % base
    drive, tail = os.path.splitdrive(base)
    if (drive and tail.strip('\\/') == '') or (not drive and base == os.sep):
        return '拒绝删除磁盘根目录。'
    if root and _same_or_inside(root, base):
        return ('知识存储根目录在程序目录里面：%s。请先把知识根迁到程序目录外，'
                '或不要加 --remove-program；本脚本不会删除知识数据。' % root)
    # 旧版把 data/sources 放在程序目录内；即使没有指针也不能冒险整删。
    for legacy in ('data', 'sources'):
        d = os.path.join(base, legacy)
        try:
            if os.path.isdir(d):
                with os.scandir(d) as entries:
                    if any(entries):
                        return ('程序目录里有旧布局 %s\\ 数据；为免误删，未整删程序目录。'
                                % legacy)
        except OSError:
            pass
    return ''


def build_plan(base, env, *, root=None, layout=None, remove_runtime=True,
               remove_program=False) -> dict:
    """算出卸载会删什么、保留什么；不执行任何删除/停服务。"""
    from windows import install_paths  # noqa: PLC0415 - 纯路径，避免导入安装器的副作用
    base = _abs_path(base)
    layout = install_paths.runtime_paths(base, env) if layout is None else layout
    if root is None:
        root = install_paths.current_root(env, layout['pointer'])
    pointer = str(layout['pointer'])
    plan = {
        'base': base,
        'root': root or '',
        'pointer': pointer,
        'remove_program': bool(remove_program),
        'keep_runtime': not remove_runtime,
        'targets': [],
        'program_problem': '',
        'runtime': _abs_path(layout['runtime']),
        'layout': layout,
    }
    if remove_program:
        problem = program_removal_problem(base, root, env)
        plan['program_problem'] = problem
        if not problem:
            plan['targets'] = [base]
        return plan
    if not remove_runtime:
        return plan
    runtime = plan['runtime']
    if not os.path.isdir(runtime) or not _same_or_inside(runtime, base):
        return plan
    if root and (_same_or_inside(runtime, root) or _same_or_inside(root, runtime)):
        return plan
    plan['targets'] = [runtime]
    return plan


def describe_plan(plan) -> list[str]:
    lines = ['知识中枢卸载计划：', '程序目录：%s' % plan['base']]
    lines.append('知识存储根（始终保留）：%s' % (plan['root'] or '（没有指针）'))
    lines.append('知识根指针（始终保留）：%s' % plan['pointer'])
    if plan['program_problem']:
        lines.append('不能整删程序目录：%s' % plan['program_problem'])
    elif plan['remove_program']:
        lines.append('会停止服务、移除登录启动项，并在进程退出后删除整个程序目录：'
                     + plan['base'])
    elif plan['targets']:
        lines.append('会停止服务、移除登录启动项，并删除运行环境：'
                     + '、'.join(plan['targets']))
    elif plan['keep_runtime']:
        lines.append('会停止服务、移除登录启动项；运行环境由 --keep-runtime 保留。')
    else:
        lines.append('会停止服务、移除登录启动项；没有可删除的 runtime 目录。')
    lines.append(CONFIRM_KEEP)
    return lines


def _stop_services_code(base) -> str:
    return (
        'import sys\n'
        'sys.path.insert(0, %r)\n'
        'from windows import kbctl\n'
        'from windows.console import use_utf8_stdio\n'
        'use_utf8_stdio()\n'
        'env, layout = kbctl.load_ports(%r)\n'
        'raise SystemExit(kbctl.stop(layout, kbctl.service_specs(layout, env)))\n'
    ) % (str(base), str(base))


def stop_services(base, env):
    """用 runtime venv 的 Python 停四服务（带 psutil）；返回 (ok, 输出)。"""
    from windows import install_paths  # noqa: PLC0415
    layout = install_paths.runtime_paths(base, env)
    py = Path(layout['venv_python'])
    script = Path(base) / 'windows' / 'kbctl.py'
    if not py.is_file() or not script.is_file():
        return True, '没有可用的 runtime venv，跳过停止服务（服务通常也未运行）。'
    code = _stop_services_code(base)
    try:
        r = subprocess.run(
            [str(py), '-c', code], cwd=str(base), env=dict(env),
            capture_output=True, text=True, encoding='utf-8', errors='replace',
            timeout=180)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, '停止服务失败：%s' % exc
    out = ((r.stdout or '') + (r.stderr or '')).strip()
    return r.returncode == 0, out


def cleanup_env_name(index) -> str:
    """退出后清理脚本的 ASCII 环境变量名；路径本身不写进 .cmd。"""
    return 'KBK_UNINSTALL_TARGET_%d' % index


def cleanup_batch_text(targets, wait_pid) -> str:
    """退出后清理用的 .cmd 内容；固定等几秒 + 多次 rmdir，不再用 tasklist 循环。

    Windows 11 实机发现：原先按 PID 轮询 `tasklist | find` 的批处理在父进程退出后
    仍会卡住，runtime 一直没删（S-679）。uninstaller 退出只需毫秒级；这里固定
    等 3 秒即开始删，每个目标最多尝试 4 次（每次再等 1 秒），没有标签/变量循环，
    也没有 PID 文本匹配，避免卡死。wait_pid 保留只为调用签名兼容。
    """
    lines = [
        '@echo off',
        'setlocal enableextensions',
        'cd /d "%TEMP%"',
        'ping -n 4 127.0.0.1 >nul',
    ]
    # S-683：清理脚本由 DETACHED_PROCESS 的 cmd 执行，没有控制台，chcp 65001
    # 不可靠；含中文的程序目录写进 UTF-8 批处理会被按 ANSI 误读。路径改由
    # CreateProcessW 传递的 Unicode 环境变量传入，脚本本身只含 ASCII 模板。
    ordered = sorted((_abs_path(t) for t in targets), key=len, reverse=True)
    for index in range(len(ordered)):
        value = '"%' + cleanup_env_name(index) + '%"'
        for _ in range(4):
            lines.append('if exist %s rmdir /s /q %s >nul 2>nul' % (value, value))
            lines.append('ping -n 2 127.0.0.1 >nul')
    lines += [
        'del "%~f0" >nul 2>nul',
        'rmdir "%~dp0" >nul 2>nul',
    ]
    return '\r\n'.join(lines) + '\r\n'

def schedule_cleanup(targets, wait_pid=None, temp_root=None):
    """写入临时 .cmd 并脱离启动；返回批处理路径（没有目标则返回空串）。"""
    targets = sorted(
        (_abs_path(t) for t in targets if t and os.path.exists(str(t))),
        key=len, reverse=True)
    if not targets:
        return ''
    if wait_pid is None:
        wait_pid = os.getpid()
    tmpdir = tempfile.mkdtemp(prefix='kb-uninstall-', dir=temp_root)
    script = Path(tmpdir) / 'cleanup.cmd'
    script.write_text(cleanup_batch_text(targets, wait_pid), encoding='utf-8')
    env = dict(os.environ)
    for index, target in enumerate(targets):
        env[cleanup_env_name(index)] = target
    flags = (getattr(subprocess, 'DETACHED_PROCESS', 0x00000008)
             | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0x00000200))
    subprocess.Popen(
        ['cmd.exe', '/d', '/c', str(script)], cwd=tmpdir,
        env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, close_fds=True,
        creationflags=getattr(subprocess, 'DETACHED_PROCESS', 0) | flags)
    return str(script)


def _remove_now_or_schedule(targets) -> str:
    """能直接删就删（系统 python）；正在用 runtime 时交给退出后清理。"""
    for target in targets:
        exe = _abs_path(sys.executable)
        if _same_or_inside(exe, target):
            return schedule_cleanup([target])
    removed = []
    for target in targets:
        try:
            shutil.rmtree(target)
            removed.append(target)
        except FileNotFoundError:
            pass
        except OSError:
            # 某些被占用的文件（杀毒/资源管理器）留到退出后再删。
            return schedule_cleanup([target])
    return ''


def main(argv=None) -> int:
    use_utf8_stdio()
    ap = argparse.ArgumentParser(description='卸载知识中枢的 Windows 运行环境或程序目录')
    ap.add_argument('--yes', action='store_true', help='不询问，直接执行当前计划')
    ap.add_argument('--dry-run', action='store_true', help='只显示会删什么，不动作')
    group = ap.add_mutually_exclusive_group()
    group.add_argument('--keep-runtime', action='store_true',
                       help='只停止服务、移除登录启动项，保留 runtime 目录')
    group.add_argument('--remove-program', action='store_true',
                       help='另在进程退出后删除整个程序目录（仍不删知识根）')
    ns = ap.parse_args(argv)
    if os.name != 'nt' and not ns.dry_run:
        print('windows/uninstall.py 只在 Windows 上运行。', file=sys.stderr)
        return 2
    env = dict(os.environ)
    base = _abs_path(BASE)
    plan = build_plan(base, env, remove_runtime=not ns.keep_runtime,
                      remove_program=ns.remove_program)
    for line in describe_plan(plan):
        print(line)
    if ns.dry_run:
        return 0
    if plan['program_problem']:
        print('卸载未执行：' + plan['program_problem'], file=sys.stderr)
        return 1
    if not ns.yes:
        try:
            answer = input('确认执行上述卸载吗？[y/N] ').strip().lower()
        except (EOFError, KeyboardInterrupt):
            answer = ''
        if answer not in ('y', 'yes', '是'):
            print('已取消，没有改任何东西。')
            return 0
    ok, output = stop_services(base, env)
    if output:
        print(output)
    if not ok:
        print('服务没有全部停下来，未删除任何文件。请先关闭知识中枢后重试。',
              file=sys.stderr)
        return 1
    try:
        from windows import autostart  # noqa: PLC0415
        autostart.set_enabled(base, plan['layout'], False)
    except Exception as exc:  # noqa: BLE001 - 删运行环境前必须先清启动项
        print('移除登录启动项失败，未删除任何文件：%s' % exc, file=sys.stderr)
        return 1
    targets = plan['targets']
    if not targets:
        print('没有需要删除的 runtime 目录；知识根和指针未动。')
        return 0
    if plan['remove_program']:
        script = schedule_cleanup(targets)
        print('已安排退出后删除程序目录（不会删除知识根）：%s' % base)
        print('清理脚本：%s' % script)
    else:
        script = _remove_now_or_schedule(targets)
        if script:
            print('已安排退出后删除 runtime：%s' % targets[0])
        else:
            print('已删除 runtime：%s' % targets[0])
    print('卸载完成。知识根保持不动：%s' % (plan['root'] or '（没有指针）'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
