"""S-639/S-640：Windows 不能一导入就缺 fcntl，也不能用 os.kill(pid, 0) 探活。

- S-639：根程序 rag_utils/organizer/bm25_build 与 kb-next 对应模块原先顶层
  `import fcntl`；Windows 没有该模块，import 直接 ModuleNotFoundError，App 起不来。
- S-640：Windows 上 os.kill(pid, 0) 走 TerminateProcess（退出码 0），所谓「探活」
  会把进程杀掉；改走跨平台 ru.pid_alive（Windows 用 psutil.pid_exists）。
"""
from __future__ import annotations

import os
import subprocess
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_app_modules_import_when_fcntl_is_unavailable():
    """在子进程里屏蔽 fcntl，模拟 Windows 的 ModuleNotFoundError。"""
    mods = [
        "rag_utils", "organizer", "bm25_build",
        "kb_core.rag_utils", "kb_core.bm25_build", "kb_core.knowledge.dirsync",
        "langbot.pkg.platform.sources.openclaw_weixin",
    ]
    code = "\n".join([
        "import sys, importlib.abc",
        f"sys.path.insert(0, {str(ROOT)!r})",
        f"sys.path.insert(0, {str(ROOT / 'kb-next' / 'src')!r})",
        "class Block(importlib.abc.MetaPathFinder):",
        "    def find_spec(self, fullname, path=None, target=None):",
        "        if fullname == 'fcntl':",
        "            raise ModuleNotFoundError(\"No module named 'fcntl'\")",
        "sys.meta_path.insert(0, Block())",
        f"for name in {mods!r}:",
        "    __import__(name)",
        "print('IMPORT_OK')",
    ])
    r = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT),
                       capture_output=True, text=True, timeout=90)
    assert r.returncode == 0, r.stderr[-3000:]
    assert "IMPORT_OK" in r.stdout


def test_filelock_windows_branch_uses_msvcrt(monkeypatch, tmp_path):
    import rag_utils

    fake = types.ModuleType("msvcrt")
    fake.LK_NBLCK = 2
    fake.LK_UNLCK = 0
    calls = []

    def locking(fd, mode, nbytes):
        calls.append((mode, nbytes))

    fake.locking = locking
    monkeypatch.setitem(sys.modules, "msvcrt", fake)
    monkeypatch.setattr(rag_utils, "_IS_WINDOWS", True)

    path = tmp_path / "one.lock"
    with rag_utils.FileLock(str(path), timeout=0):
        assert path.stat().st_size == 1, "Windows 锁需要一个可锁的字节"
        assert calls == [(fake.LK_NBLCK, 1)]

    assert calls[-1] == (fake.LK_UNLCK, 1)


def test_pid_alive_windows_branch_does_not_call_os_kill(monkeypatch):
    import rag_utils

    fake_psutil = types.ModuleType("psutil")
    fake_psutil.pid_exists = lambda pid: pid == 4321
    monkeypatch.setitem(sys.modules, "psutil", fake_psutil)
    monkeypatch.setattr(rag_utils, "_IS_WINDOWS", True)
    killed = []
    monkeypatch.setattr(rag_utils.os, "kill", lambda *a, **k: killed.append(a))

    assert rag_utils.pid_alive(4321) is True
    assert rag_utils.pid_alive(99) is False
    assert killed == [], "Windows 下探活不得走 os.kill"


def test_safe_filename_windows_rejects_reserved_and_illegal(monkeypatch):
    import rag_utils

    monkeypatch.setattr(rag_utils, "_IS_WINDOWS", True)
    assert rag_utils.safe_filename("a<b>:c.txt") == "a_b__c.txt"
    assert rag_utils.safe_filename("CON.txt") == "_CON.txt"
    assert rag_utils.safe_filename("笔记. ") == "笔记"
    # POSIX 分支行为保持原样（不改已有机器的文件名）
    monkeypatch.setattr(rag_utils, "_IS_WINDOWS", False)
    assert rag_utils.safe_filename("a:b.txt") == "a:b.txt"


def test_dirsync_worker_env_uses_os_pathsep(monkeypatch):
    import kb_core.knowledge.dirsync as ds

    monkeypatch.setattr(ds, "allowed_roots", lambda: ["C:\\", "D:\\"])
    env = ds._worker_env("/tmp/worker")
    assert env["RAG_DIRSYNC_ROOTS"] == os.pathsep.join(["C:\\", "D:\\"]), \
        "Windows 盘符用 ':' 拼接会被 worker 切坏（C: 与 \\ 分开）"
