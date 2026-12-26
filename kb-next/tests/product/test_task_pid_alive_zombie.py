"""S-634：后台任务子进程结束后是僵尸，旧 os.kill(pid,0) 判活会让第二次「编译文档」永远 409。

api_run_task 用 subprocess.Popen 起 fast_compile.py，但从不 wait；进程退出后成为 Z 态
defunct，kill(pid, 0) 仍然成功，于是第二次点「编译文档」返回「任务 compile_docs 正在运行」，
直到重启 App 才恢复。修法：_pid_alive 先用 kill(0) 确认存在，再 waitpid(WNOHANG) 回收
本进程已退出的子进程并判定为已结束；api_run_task / task_status / settings status 共用它。
"""
from __future__ import annotations

import ast
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import rag_utils as _ru  # noqa: E402


def _load_pid_alive():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(ROOT / "app.py"))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_pid_alive")
    module = ast.Module(body=[node], type_ignores=[])
    ast.fix_missing_locations(module)
    ns = {"os": os, "ru": _ru}
    exec(compile(module, str(ROOT / "app.py"), "exec"), ns)
    return ns["_pid_alive"]


def _wait_zombie(pid, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        out = subprocess.run(
            ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True
        )
        if out.stdout.strip().startswith("Z"):
            return True
        time.sleep(0.02)
    return False


def test_pid_alive_reaps_finished_child_zombie():
    pid_alive = _load_pid_alive()
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    try:
        assert _wait_zombie(child.pid), "子进程应在 5 秒内退出为僵尸"
        os.kill(child.pid, 0)  # 旧检查看到的就是这个：僵尸也能被 kill(0) 找到
        assert pid_alive(child.pid) is False
        reaped = False
        try:
            os.kill(child.pid, 0)
        except ProcessLookupError:
            reaped = True
        assert reaped, "已退出的子进程应被 waitpid 回收，不再是僵尸"
    finally:
        try:
            child.wait(timeout=1)
        except Exception:
            pass


def test_pid_alive_true_for_running_child_and_self():
    pid_alive = _load_pid_alive()
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert pid_alive(child.pid) is True
        assert pid_alive(os.getpid()) is True
    finally:
        child.kill()
        child.wait()


def test_api_run_task_uses_shared_pid_alive_instead_of_raw_os_kill():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(ROOT / "app.py"))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "api_run_task")
    body = ast.get_source_segment(source, node) or ""
    assert "_pid_alive(prev.get('pid'))" in body
    assert "os.kill" not in body
