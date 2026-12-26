"""S-647：Windows 跨盘符时，相对路径只用于展示，不能把功能接口打崩。

真实 Windows 上 `os.path.relpath(path, base)` 在 C: / D: 不同盘符会抛
`ValueError`。本轮把这些仅作记录/展示的调用兜成绝对路径；路径边界判断
仍保持原来的拒绝语义，不放宽。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_conv_status_cross_drive_returns_absolute_state_file(monkeypatch):
    import conv_sync

    monkeypatch.setattr(conv_sync, "SOURCES", [])
    monkeypatch.setattr(conv_sync, "_load", lambda: {})
    monkeypatch.setattr(conv_sync, "_archived_counts", lambda: {})
    monkeypatch.setattr(conv_sync, "_data_updated", lambda: "")
    monkeypatch.setattr(conv_sync, "_auto_info", lambda: {})
    real = conv_sync.os.path.relpath

    def relpath(path, start=None):
        if path == conv_sync.STATE and start == conv_sync.BASE:
            raise ValueError("path is on mount 'D:', start on mount 'C:'")
        return real(path, start)

    monkeypatch.setattr(conv_sync.os.path, "relpath", relpath)

    st = conv_sync.status()

    assert st["state_file"] == conv_sync.STATE


def test_model_manager_config_display_survives_cross_drive(monkeypatch):
    import model_manager as mm

    monkeypatch.setattr(
        mm.ru, "read_json",
        lambda *a, **k: {"models": {"providers": {"deepseek": {"apiKey": "x"}}}},
    )
    real = mm.os.path.relpath

    def relpath(path, start=None):
        if start == mm.BASE:
            raise ValueError("path is on mount 'D:', start on mount 'C:'")
        return real(path, start)

    monkeypatch.setattr(mm.os.path, "relpath", relpath)
    seed = mm._seed_deepseek()
    assert seed["apiKeyRef"] == f"file:{mm.CFG}#models.providers.deepseek.apiKey"

    monkeypatch.setattr(mm, "load", lambda: {"providers": {}})
    listed = mm.list_providers()
    assert listed["configFile"] == mm.CFG


def test_prune_failed_cross_drive_does_not_raise(monkeypatch):
    import night_worker as nw

    absolute = "/tmp/external/待编译.docx"
    monkeypatch.setattr(nw.os.path, "relpath",
                        lambda *a, **k: (_ for _ in ()).throw(ValueError("cross drive")))
    kept, dropped = nw.prune_failed_set(
        [absolute], set(), exists=lambda p: True, compiled={absolute})

    assert kept == []
    assert dropped == [absolute]


def test_bulk_ingest_rel_of_cross_drive_returns_absolute(monkeypatch):
    import bulk_ingest as bi

    monkeypatch.setattr(bi.docroots, "rel_of", lambda path: None)
    monkeypatch.setattr(bi.os.path, "relpath",
                        lambda *a, **k: (_ for _ in ()).throw(ValueError("cross drive")))
    absolute = "D:\\知识库\\待编译.docx"

    assert bi.rel_of(absolute) == absolute
