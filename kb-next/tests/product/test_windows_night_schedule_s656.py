"""S-656：Windows 夜间即使没有上传信号，也要自动处理已有积压。"""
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


def _setup(tmp_path, monkeypatch):
    marker = tmp_path / ".compile_kick"
    state = tmp_path / "night_state.json"
    monkeypatch.setattr(uh, "KICK", str(marker))
    monkeypatch.setattr(uh, "BASE", str(tmp_path))
    monkeypatch.setattr(uh.config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(os, "name", "nt")
    return marker, state


def _install_fake_worker(tmp_path, state, calls, *, backlog=0):
    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        state.write_text(json.dumps({"backlog": backlog}), encoding="utf-8")
        return SimpleNamespace(returncode=0)

    import unittest.mock
    return unittest.mock.patch.object(subprocess, "run", fake_run)


def test_windows_night_tick_starts_without_upload_marker(tmp_path, monkeypatch):
    marker, state = _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(uh, "_windows_compile_mode", lambda: "night")
    import config_manager as cm
    monkeypatch.setattr(cm, "get", lambda path, default=None: 25)
    monkeypatch.delenv("RAG_COMPILE_MODE", raising=False)
    monkeypatch.delenv("RAG_DISABLE_OCR", raising=False)
    calls = []
    with _install_fake_worker(tmp_path, state, calls):
        assert uh.windows_compile_tick() is True
    assert not marker.exists()
    assert calls and calls[0][0][1].endswith("night_worker.py")
    assert calls[0][0][2:] == ["25", "60"]


def test_windows_night_tick_skips_when_backlog_zero_or_daytime(tmp_path, monkeypatch):
    marker, state = _setup(tmp_path, monkeypatch)
    state.write_text(json.dumps({"backlog": 0}), encoding="utf-8")
    monkeypatch.setattr(uh, "_windows_compile_mode", lambda: "night")
    monkeypatch.setattr(subprocess, "run",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("backlog=0 不应起编译")))
    assert uh.windows_compile_tick() is False
    assert not marker.exists()

    state.write_text(json.dumps({"backlog": 5}), encoding="utf-8")
    monkeypatch.setattr(uh, "_windows_compile_mode", lambda: "wait")
    assert uh.windows_compile_tick() is False
    assert not marker.exists()


def test_windows_night_tick_does_not_auto_start_when_night_disabled(tmp_path, monkeypatch):
    marker, state = _setup(tmp_path, monkeypatch)
    state.write_text(json.dumps({"backlog": 5}), encoding="utf-8")
    monkeypatch.setattr(uh, "_windows_compile_mode", lambda: "wait")
    assert uh.windows_compile_tick() is False
    assert not marker.exists()


def test_windows_night_tick_consumes_existing_upload_marker_even_in_day(tmp_path, monkeypatch):
    marker, state = _setup(tmp_path, monkeypatch)
    marker.write_text("upload\n", encoding="utf-8")
    called = []
    monkeypatch.setattr(uh, "windows_compile_kick_once", lambda: called.append(True) or True)
    assert uh.windows_compile_tick() is True
    assert called == [True]
