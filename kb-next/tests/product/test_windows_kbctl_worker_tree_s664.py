"""S-664：Windows 自升级重启不能误杀调用它的更新 worker。

Windows 自升级时进程树是：app → self_update worker → kbctl restart。
旧实现停止 app 时会枚举 app 的所有子孙进程并 terminate；这会把正在执行
重启的 worker 和 kbctl 自己一起杀掉，升级永远停在“重启中”。

本测试在 POSIX 上也能复现同一棵父子进程树（DETACHED_PROCESS 不改变 Windows
的父子关系）。它启动真实的 app → worker → killer 三层子进程，由 killer 调
`windows.kbctl._stop_one()` 停止冒充 app 的父进程；修好后 worker 必须存活并
写完 marker，旧实现会因 worker 被 terminate 而没有 marker。
"""
from __future__ import annotations

import subprocess
import sys
import textwrap
import time
from pathlib import Path

import psutil


ROOT = Path(__file__).resolve().parents[3]


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def test_kbctl_stop_protects_the_updater_ancestor_chain(tmp_path):
    app = tmp_path / "app.py"
    worker = tmp_path / "worker.py"
    killer = tmp_path / "killer.py"
    app_pid = tmp_path / "app.pid"
    worker_pid = tmp_path / "worker.pid"
    killer_done = tmp_path / "killer_done.txt"
    worker_done = tmp_path / "worker_done.txt"

    _write(app, textwrap.dedent(
        """
        import os, subprocess, sys, time
        open({app_pid!r}, "w", encoding="utf-8").write(str(os.getpid()))
        w = subprocess.Popen([sys.executable, {worker!r}])
        open({worker_pid!r}, "w", encoding="utf-8").write(str(w.pid))
        time.sleep(120)
        """
    ).format(app_pid=str(app_pid), worker=str(worker), worker_pid=str(worker_pid)))
    _write(worker, textwrap.dedent(
        """
        import subprocess, sys
        r = subprocess.run([sys.executable, {killer!r}], timeout=30)
        open({worker_done!r}, "w", encoding="utf-8").write(
            "killer_rc=%r" % r.returncode)
        """
    ).format(killer=str(killer), worker_done=str(worker_done)))
    _write(killer, textwrap.dedent(
        """
        import sys
        sys.path.insert(0, {root!r})
        from windows import kbctl
        spec = {{
            "name": "app",
            "port": 1,
            "script": {app!r},
            "pidfile": {app_pid!r},
            "log": {log!r},
            "env": {{}},
        }}
        ok = kbctl._stop_one(spec)
        open({killer_done!r}, "w", encoding="utf-8").write(
            "ok=%r" % ok)
        raise SystemExit(0 if ok else 1)
        """
    ).format(root=str(ROOT), app=str(app), app_pid=str(app_pid),
             log=str(tmp_path / "app.log"), killer_done=str(killer_done)))

    proc = subprocess.Popen([sys.executable, str(app)], cwd=str(tmp_path))
    wpid = 0
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and not worker_pid.is_file():
            time.sleep(0.05)
        assert worker_pid.is_file(), "worker 没有启动"
        wpid = int(worker_pid.read_text(encoding="utf-8"))

        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and not worker_done.is_file():
            time.sleep(0.05)
        assert worker_done.is_file(), (
            "停止 app 时把 updater worker 一起杀了；重启流程无法继续"
        )
        assert killer_done.is_file(), "kbctl 自己被杀，没有走完 stop"
        assert "ok=True" in killer_done.read_text(encoding="utf-8")
        assert "killer_rc=0" in worker_done.read_text(encoding="utf-8")
    finally:
        for pid in (proc.pid, wpid):
            if not pid:
                continue
            try:
                psutil.Process(pid).terminate()
            except psutil.Error:
                pass
        try:
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
        if wpid:
            try:
                psutil.Process(wpid).wait(timeout=5)
            except Exception:  # noqa: BLE001
                try:
                    psutil.Process(wpid).kill()
                except psutil.Error:
                    pass
