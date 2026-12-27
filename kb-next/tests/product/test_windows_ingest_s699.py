"""S-699：Windows 新壳上传后必须能自动补上向量入库。

真实 Windows 11 ARM64+x64 模拟层 2.0.64 实测：新壳 /api/fs/upload 直接写 workdocs
并只写 .compile_kick；Mac/Linux 的 cron kb_ingest_daemon 在 Windows 不存在，
所以上传后的文档永远 pending / processing（compiled=true、ingested=false）。
修法：新壳同时写 .ingest_kick；app 内 Windows 线程用既有 bulk_ingest.py 入库并
在成功且无新信号时清理 marker。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
KB_SRC = ROOT / "kb-next" / "src"
if str(KB_SRC) not in sys.path:
    sys.path.insert(0, str(KB_SRC))

import upload_handler as uh  # noqa: E402


def _setup(tmp_path, monkeypatch):
    marker = tmp_path / ".ingest_kick"
    lock = tmp_path / ".windows_ingest.lock"
    log = tmp_path / "windows_ingest.log"
    monkeypatch.setattr(uh, "INGEST_KICK", str(marker))
    monkeypatch.setattr(uh, "WIN_INGEST_LOCK", str(lock))
    monkeypatch.setattr(uh, "WIN_INGEST_LOG", str(log))
    monkeypatch.setattr(uh, "BASE", str(tmp_path))
    monkeypatch.setattr(os, "name", "nt")
    return marker, lock, log


def test_windows_ingest_tick_runs_existing_bulk_ingest_and_clears_marker(
        tmp_path, monkeypatch):
    marker, _lock, log = _setup(tmp_path, monkeypatch)
    marker.write_text("2026-12-27 11:26:52 upload\n", encoding="utf-8")
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return SimpleNamespace(returncode=0)

    import paddle_boot
    monkeypatch.setattr(paddle_boot, "runtime_problem", lambda: "")
    monkeypatch.setattr(subprocess, "run", fake_run)
    assert uh.windows_ingest_tick() is True
    assert calls, "带 .ingest_kick 时应启动既有 bulk_ingest.py"
    cmd, kwargs = calls[0]
    assert cmd[0] == sys.executable
    assert cmd[1].endswith("bulk_ingest.py")
    assert cmd[2:4] == ["--limit", "0"]
    assert "--no-ocr" not in cmd  # 本机测试 env 非 win32 AVX 预检不命中也应保留 OCR
    assert kwargs["cwd"] == str(tmp_path)
    assert kwargs["stdout"] is not None
    assert not marker.exists(), "成功跑完且无新上传时应清掉信号"
    assert log.exists() and "Windows 入库开始" in log.read_text(encoding="utf-8")


def test_windows_ingest_tick_skips_without_signal_or_on_other_platform(
        tmp_path, monkeypatch):
    marker, _lock, _log = _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("无信号不应起入库")))
    assert uh.windows_ingest_tick() is False
    marker.write_text("upload\n", encoding="utf-8")
    monkeypatch.setattr(os, "name", "posix")
    assert uh.windows_ingest_tick() is False
    assert marker.exists()


def test_windows_ingest_tick_keeps_marker_on_failure_and_new_upload(
        tmp_path, monkeypatch):
    marker, _lock, _log = _setup(tmp_path, monkeypatch)
    marker.write_text("old\n", encoding="utf-8")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=3))
    assert uh.windows_ingest_tick() is True
    assert marker.exists(), "退出非零（如已被另一个入库实例占用）应保留信号重试"

    def fake_run_and_new_upload(_cmd, **kwargs):
        # 模拟入库过程中又有一次上传：marker 被重写，不能在结束时删掉新信号
        marker.write_text("new upload\n", encoding="utf-8")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(subprocess, "run", fake_run_and_new_upload)
    assert uh.windows_ingest_tick() is True
    assert marker.exists(), "跑的过程中出现新上传时，必须留下新信号继续入库"


def test_docupload_trigger_compile_writes_both_content_signals(tmp_path, monkeypatch):
    from kb_core.knowledge import docupload

    monkeypatch.setattr(docupload.config, "KB_DATA_ROOT", str(tmp_path))
    assert docupload.trigger_compile("s699-test") is True
    assert (tmp_path / ".compile_kick").exists()
    assert (tmp_path / ".ingest_kick").exists()
