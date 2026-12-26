"""S-653：Windows 上传后的自动编译不能依赖 /bin/bash。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import upload_handler as uh  # noqa: E402


def test_windows_upload_kick_writes_marker_without_bash(tmp_path, monkeypatch):
    marker = tmp_path / ".compile_kick"
    monkeypatch.setattr(uh, "KICK", str(marker))

    def fail_popen(*args, **kwargs):
        raise AssertionError("Windows kick must not try to launch /bin/bash")

    monkeypatch.setattr(subprocess, "Popen", fail_popen)
    monkeypatch.setattr(os, "name", "nt")

    assert uh.kick_compile("windows-upload") is True
    assert marker.is_file()
    assert "windows-upload" in marker.read_text(encoding="utf-8")


def test_windows_compile_mode_respects_schedule(monkeypatch):
    import config_manager as cm
    from tools import kb_window

    monkeypatch.setattr(kb_window, "now", lambda: (False, "18:00", "08:30", 10))
    monkeypatch.setattr(cm, "get", lambda path, default=None: True)
    assert uh._windows_compile_mode() == "wait"

    monkeypatch.setattr(cm, "get", lambda path, default=None: False)
    assert uh._windows_compile_mode() == "kick"

    monkeypatch.setattr(kb_window, "now", lambda: (True, "18:00", "08:30", 60))
    monkeypatch.setattr(cm, "get", lambda path, default=None: True)
    assert uh._windows_compile_mode() == "night"


def test_windows_compile_kick_uses_python_worker_and_clears_marker(tmp_path, monkeypatch):
    marker = tmp_path / ".compile_kick"
    marker.write_text("2026-12-27 01:00:00 upload\n", encoding="utf-8")
    state = tmp_path / "night_state.json"
    monkeypatch.setattr(uh, "KICK", str(marker))
    monkeypatch.setattr(uh, "BASE", str(tmp_path))
    monkeypatch.setattr(uh.config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.delenv("RAG_COMPILE_MODE", raising=False)
    monkeypatch.delenv("RAG_DISABLE_OCR", raising=False)
    monkeypatch.setattr(uh, "_windows_compile_mode", lambda: "night")
    import config_manager as cm
    monkeypatch.setattr(cm, "get", lambda path, default=None: 25)

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        state.write_text(json.dumps({"backlog": 0}), encoding="utf-8")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(subprocess, "run", fake_run)

    assert uh.windows_compile_kick_once() is True
    assert calls, "应启动一次 Python 编译批次"
    cmd, kwargs = calls[0]
    assert cmd == [sys.executable, str(tmp_path / "night_worker.py"), "25", "60"]
    assert "/bin/bash" not in cmd
    assert kwargs["cwd"] == str(tmp_path)
    assert kwargs["env"].get("RAG_COMPILE_MODE") is None
    assert kwargs["env"].get("RAG_DISABLE_OCR") is None
    assert not marker.exists()


def test_windows_compile_kick_day_mode_and_waits_outside_window(tmp_path, monkeypatch):
    marker = tmp_path / ".compile_kick"
    marker.write_text("upload\n", encoding="utf-8")
    state = tmp_path / "night_state.json"
    monkeypatch.setattr(uh, "KICK", str(marker))
    monkeypatch.setattr(uh, "BASE", str(tmp_path))
    monkeypatch.setattr(uh.config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setenv("KB_DAY_BATCH", "12")
    monkeypatch.setenv("KB_DAY_MINUTES", "6")

    def fail_run(*args, **kwargs):
        raise AssertionError("不在窗口内时不应启动编译")

    monkeypatch.setattr(uh, "_windows_compile_mode", lambda: "wait")
    monkeypatch.setattr(subprocess, "run", fail_run)
    assert uh.windows_compile_kick_once() is False
    assert marker.exists()

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        state.write_text(json.dumps({"backlog": 0}), encoding="utf-8")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(uh, "_windows_compile_mode", lambda: "kick")
    monkeypatch.setattr(subprocess, "run", fake_run)
    assert uh.windows_compile_kick_once() is True
    cmd, kwargs = calls[0]
    assert cmd[2:] == ["12", "6"]
    assert kwargs["env"]["RAG_COMPILE_MODE"] == "day"
    assert kwargs["env"]["RAG_DISABLE_OCR"] == "1"
    assert not marker.exists()


def test_windows_app_enables_kick_watcher_and_calls_python_helper():
    src = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "os.environ.get('KB_COMPILE_KICK_WATCH') == '1' or os.name == 'nt'" in src
    assert "_uh.windows_compile_kick_once()" in src
    assert "subprocess.run(['/bin/bash', script]" in src  # POSIX 原路径保留
