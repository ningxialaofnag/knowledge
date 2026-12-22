"""A-44：WPS 分页重复 token 不死循环；共享盘子目录使用自己的 drive_id。"""
from __future__ import annotations

import threading
from pathlib import Path

from langbot.pkg.product.settings import load_settings
from langbot.pkg.product.wps_sync import WpsError, WpsSyncManager


class _Cli:
    available = True
    path = "fake-kdocs-cli"

    def __init__(self):
        self.root_token = ""
        self.folder_token = ""
        self.root = [{
            "id": "f1", "name": "制度", "type": "folder",
            "version": 1, "mtime": 100, "size": 0,
        }]
        self.calls: list[tuple[str, str, str]] = []

    def auth_status(self) -> bool:
        return True

    def list_my_files(self, page_size=500, page_token=""):
        return {"drive_id": "drive-root", "items": [dict(x) for x in self.root],
                "next_page_token": self.root_token}

    def list_files(self, drive_id, parent_id, page_size=500, page_token=""):
        self.calls.append((drive_id, parent_id, page_token))
        return {"items": [], "next_page_token": self.folder_token}


class _SharedCli(_Cli):
    def __init__(self):
        super().__init__()
        self.root = [{
            "id": "f1", "name": "共享制度", "type": "folder",
            "version": 1, "mtime": 100, "size": 0, "drive_id": "drive-shared",
        }]

    def list_files(self, drive_id, parent_id, page_size=500, page_token=""):
        self.calls.append((drive_id, parent_id, page_token))
        if parent_id == "f1" and drive_id == "drive-shared":
            return {"items": [{
                "id": "child", "name": "共享文档.docx", "type": "file",
                "version": 1, "mtime": 1, "size": 1,
            }], "next_page_token": ""}
        return {"items": [], "next_page_token": ""}


def _settings(tmp_path: Path):
    return load_settings({
        "KB_PROFILE": "test",
        "KB_ROOT": str(tmp_path / "kb-root"),
        "KB_DATA_DIR": str(tmp_path / "data"),
        "KB_SOURCES_DIR": str(tmp_path / "sources"),
        "KB_OUTPUT_DIR": str(tmp_path / "outputs"),
        "LANGBOT_DATA_ROOT": str(tmp_path / "langbot-data"),
    })


def _run_guarded(fn, timeout=2.0):
    box: dict = {}

    def target():
        try:
            box["value"] = fn()
        except BaseException as exc:  # noqa: BLE001 - 测试把异常带回主线程
            box["error"] = exc

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(timeout)
    return thread.is_alive(), box


def test_duplicate_root_next_token_is_stopped(tmp_path):
    cli = _Cli()
    cli.root_token = "same-token"
    manager = WpsSyncManager(_settings(tmp_path), cli=cli)
    alive, box = _run_guarded(manager._scan_remote)
    assert not alive, "重复 next_page_token 导致死循环"
    assert isinstance(box.get("error"), WpsError)
    assert "next_page_token" in str(box["error"])


def test_duplicate_folder_next_token_is_stopped(tmp_path):
    cli = _Cli()
    cli.folder_token = "same-token"
    manager = WpsSyncManager(_settings(tmp_path), cli=cli)
    alive, box = _run_guarded(manager._scan_remote)
    assert not alive, "目录重复 next_page_token 导致死循环"
    assert "error" not in box
    _drive, _files, _folders, shortcuts = box["value"]
    assert any("next_page_token" in str(s.get("error") or "") for s in shortcuts)


def test_shared_drive_folder_uses_its_own_drive_id(tmp_path):
    cli = _SharedCli()
    manager = WpsSyncManager(_settings(tmp_path), cli=cli)
    drive_id, files, folders, shortcuts = manager._scan_remote()
    assert drive_id == "drive-root"
    assert ("drive-shared", "f1", "") in cli.calls
    child = next(f for f in files if f["id"] == "child")
    assert child["drive_id"] == "drive-shared"
    assert child["path"] == "共享制度/共享文档.docx"
