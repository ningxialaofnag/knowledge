"""S-659：没有 /proc 或 os.statvfs 的平台也要能采稳定性样本。

Windows/macOS 没有 /proc，原来的 _pid_of 直接 os.listdir('/proc') 会崩；
Windows 也没有 os.statvfs，磁盘空闲检查只捕获 OSError 不够。
"""
from __future__ import annotations

import os
import sys
from collections import namedtuple
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
KB_SRC = ROOT / "kb-next" / "src"
for entry in (str(ROOT), str(KB_SRC)):
    if entry not in sys.path:
        sys.path.insert(0, entry)


def test_pid_of_returns_none_without_proc(monkeypatch):
    import stability

    real_listdir = os.listdir

    def no_proc(path):
        if str(path) == "/proc":
            raise FileNotFoundError(2, "No such file or directory", path)
        return real_listdir(path)

    monkeypatch.setattr(stability.os, "listdir", no_proc)
    assert stability._pid_of("app.py") is None


def test_stability_sample_works_without_statvfs(tmp_path, monkeypatch):
    import stability

    monkeypatch.setattr(stability, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(stability, "STAB_DIR", str(tmp_path / "stability"))
    monkeypatch.setattr(stability, "ROOT", str(tmp_path))
    monkeypatch.setattr(stability, "_http_json", lambda *a, **k: (False, {}, 1))
    monkeypatch.setattr(stability, "_code_fp", lambda: "test")
    monkeypatch.setattr(stability, "_pid_of", lambda name: None)
    monkeypatch.delattr(os, "statvfs", raising=False)
    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr(stability.shutil, "disk_usage",
                        lambda path: Usage(10 * 2**20, 4 * 2**20, 6 * 2**20))

    rec = stability.sample()

    assert rec["disk_free_mb"] == 6
    assert rec["pid"]["web"] is None
    assert (tmp_path / "stability").is_dir()
