"""S-666：Windows 已有发行包后，「运行环境」页不能再宣称没有 Windows 版。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import env_web  # noqa: E402


def _fake_native_windows():
    return {
        "ok": True,
        "platform": "windows",
        "mode": "managed",
        "ready": True,
        "deps": {"ok": True, "missing": [], "total": 26},
        "model": {"ok": True},
        "python": {"ok": True},
        "venv": {"ok": True},
    }


def test_windows_env_status_is_readonly_managed_not_unsupported(monkeypatch):
    monkeypatch.setattr(env_web.sys, "platform", "win32")
    monkeypatch.setattr(env_web, "_native_check", _fake_native_windows)
    monkeypatch.setattr(env_web, "_status_cache", {"ts": 0.0, "data": None})

    st = env_web.status(force=True)

    assert st["mode"] == "managed"
    assert st["platform"] == "windows"


def test_windows_env_start_points_to_windows_installer_without_running_mac_script(
        monkeypatch):
    monkeypatch.setattr(env_web.sys, "platform", "win32")
    monkeypatch.setattr(env_web, "_proc", {"p": None, "step": None, "started": 0.0})
    monkeypatch.setattr(
        env_web.subprocess, "Popen",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("不应启动安装器")),
    )

    r = env_web.start("all")

    assert r["ok"] is False
    assert "安装知识中枢.cmd" in r["error"]
    assert "mac" not in r["error"].lower()
    assert env_web._proc["p"] is None


def test_env_page_windows_copy_points_to_installer():
    html = (ROOT / "templates" / "env.html").read_text(encoding="utf-8")
    assert "安装知识中枢.cmd" in html
    assert "知识中枢没有 Windows 版" not in html
    assert "无此平台发行版" not in html
