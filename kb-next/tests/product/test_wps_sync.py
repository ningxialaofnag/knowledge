from __future__ import annotations

import asyncio
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from langbot.pkg.product.app import create_app
from langbot.pkg.product.settings import load_settings
from langbot.pkg.product.wps_sync import WpsError, WpsSyncManager


class FakeCli:
    available = True
    path = "fake-kdocs-cli"

    def __init__(self) -> None:
        self.authorized = True
        self.read_calls: list[str] = []
        self.fail_ids: set[str] = set()
        self.rate_limit_ids: set[str] = set()
        self.plain_only_ids: set[str] = set()
        self.extract_fail_ids: set[str] = set()
        self.paginate = True
        self.drive_id = "drive-test"
        self.root = [
            {"id": "a", "name": "通知.docx", "type": "file", "version": 1, "mtime": 100, "size": 10},
            {"id": "img", "name": "图.png", "type": "file", "version": 1, "mtime": 100, "size": 20},
            {"id": "md", "name": "说明.md", "type": "file", "version": 1, "mtime": 100, "size": 30},
            {"id": "f1", "name": "制度", "type": "folder", "version": 1, "mtime": 100, "size": 0},
        ]
        self.folders = {
            "f1": [
                {"id": "b", "name": "报告.pdf", "type": "file", "version": 2, "mtime": 200, "size": 40},
                {"id": "c", "name": "子文档.otl", "type": "file", "version": 3, "mtime": 300, "size": 50},
            ]
        }
        self.contents = {
            "a": "# 通知\n正文 A\n",
            "b": "# 报告\n![图](data:image/png;base64,QUJDREVGR0g=)\n正文 B\n",
            "c": "# 子文档\n正文 C\n",
            "md": "# 说明\n正文 MD\n",
        }

    def auth_status(self) -> bool:
        return bool(self.authorized)

    def list_my_files(self, page_size=500, page_token=""):
        return {"drive_id": self.drive_id, "items": [dict(x) for x in self.root], "next_page_token": ""}

    def list_files(self, drive_id, parent_id, page_size=500, page_token=""):
        items = [dict(x) for x in self.folders.get(parent_id, [])]
        if self.paginate and parent_id == "f1" and not page_token:
            return {"items": items[:1], "next_page_token": "page-2"}
        if self.paginate and parent_id == "f1" and page_token == "page-2":
            return {"items": items[1:], "next_page_token": ""}
        return {"items": items, "next_page_token": ""}

    def read_file(self, file_id, *, wait_seconds=360, fmt="markdown"):
        self.read_calls.append(file_id)
        if file_id in self.rate_limit_ids:
            raise WpsError("请求过于频繁，请稍后再试", rate_limit=True)
        if file_id in self.extract_fail_ids:
            raise WpsError("第三方服务错误：文档内容抽取失败")
        if file_id in self.plain_only_ids and fmt != "plain":
            raise WpsError("第三方服务错误：文档内容抽取失败")
        if file_id in self.fail_ids:
            raise WpsError("读取失败：坏文件")
        return {"status": "ok", "content": self.contents.get(file_id, ""), "warnings": []}


class LoginCli(FakeCli):
    def start_login(self):
        code = (
            "import time; "
            "print('https://mcp-center.wps.cn/kdocs-auth/auth-guide?auth_code=unit-test', flush=True); "
            "time.sleep(0.2)"
        )
        return subprocess.Popen(
            [sys.executable, "-c", code],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
        )


class SlowLoginCli(FakeCli):
    def start_login(self):
        code = (
            "import time; "
            "print('https://mcp-center.wps.cn/kdocs-auth/auth-guide?auth_code=cancel-test', flush=True); "
            "time.sleep(30)"
        )
        return subprocess.Popen(
            [sys.executable, "-c", code],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
        )


def _settings(tmp_path: Path):
    return load_settings(
        {
            "KB_PROFILE": "test",
            "KB_ROOT": str(tmp_path / "kb-root"),
            "KB_DATA_DIR": str(tmp_path / "data"),
            "KB_SOURCES_DIR": str(tmp_path / "sources"),
            "KB_OUTPUT_DIR": str(tmp_path / "outputs"),
            "LANGBOT_DATA_ROOT": str(tmp_path / "langbot-data"),
        }
    )


def _wait(manager: WpsSyncManager, timeout: float = 8.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not manager.status()["sync"]["running"]:
            return manager.status()
        time.sleep(0.03)
    raise AssertionError("WPS 同步线程未在限时内结束")


def test_wps_sync_writes_markdown_incrementally_and_paginates(tmp_path: Path):
    cli = FakeCli()
    manager = WpsSyncManager(_settings(tmp_path), cli=cli)
    assert manager.status()["auth"]["state"] == "authorized"
    first = manager.trigger_sync("manual")
    assert first["ok"] and first["started"]
    state = _wait(manager)
    counts = state["sync"]["counts"]
    assert state["sync"]["last_status"] == "ok", state
    assert counts["files"] == 5 and counts["folders"] == 1
    assert counts["new"] == 4 and counts["written"] == 4
    assert counts["skipped"] == 1 and counts["failed"] == 0
    root = tmp_path / "sources" / "workdocs" / "WPSDCS"
    assert (root / "通知.docx.md").read_text(encoding="utf-8").startswith("# 通知")
    report_text = (root / "制度" / "报告.pdf.md").read_text(encoding="utf-8")
    assert report_text.startswith("# 报告")
    assert "data:image" not in report_text and "base64" not in report_text
    assert "图片已省略" in report_text
    assert (root / "制度" / "子文档.otl.md").exists()
    assert (root / "说明.md").exists()
    assert not (root / "图.png.md").exists()
    assert "page-2" not in cli.read_calls

    # 只改 a 的 version；第二轮应只拉这一份，未变化的不再调用 read_file。
    cli.read_calls.clear()
    cli.root[0]["version"] = 2
    cli.contents["a"] = "# 通知\n正文 A2\n"
    assert manager.trigger_sync("manual")["ok"]
    state = _wait(manager)
    counts = state["sync"]["counts"]
    assert counts["new"] == 0 and counts["updated"] == 1 and counts["unchanged"] == 4
    assert "a" in cli.read_calls and len(cli.read_calls) == 1
    assert "A2" in (root / "通知.docx.md").read_text(encoding="utf-8")

    # 远程删除只记录，不删已有本地内容。
    cli.folders["f1"] = [item for item in cli.folders["f1"] if item["id"] != "b"]
    assert manager.trigger_sync("manual")["ok"]
    state = _wait(manager)
    assert state["sync"]["counts"]["deleted"] == 1
    assert (root / "制度" / "报告.pdf.md").exists()


def test_wps_sync_moves_changed_folder_and_retries_failed_with_backoff(tmp_path: Path):
    cli = FakeCli()
    cli.root.append(
        {"id": "bad", "name": "坏文件.docx", "type": "file", "version": 1, "mtime": 10, "size": 10}
    )
    cli.fail_ids.add("bad")
    manager = WpsSyncManager(_settings(tmp_path), cli=cli)
    assert manager.trigger_sync("manual")["ok"]
    state = _wait(manager)
    assert state["sync"]["counts"]["failed"] == 1
    bad_calls = cli.read_calls.count("bad")
    assert bad_calls == 1

    # 坏文件未变化：一个小时内不重复读取。
    assert manager.trigger_sync("manual")["ok"]
    _wait(manager)
    assert cli.read_calls.count("bad") == bad_calls

    # 文件夹改名：未改内容的 b/c 改为新路径，旧路径搬走。
    cli.root[3]["name"] = "新制度"
    assert manager.trigger_sync("manual")["ok"]
    state = _wait(manager)
    root = tmp_path / "sources" / "workdocs" / "WPSDCS"
    assert state["sync"]["counts"]["moved"] >= 2
    assert (root / "新制度" / "报告.pdf.md").exists()
    assert (root / "新制度" / "子文档.otl.md").exists()
    assert not (root / "制度" / "报告.pdf.md").exists()


def test_wps_checkpoint_keeps_unprocessed_old_entries_on_rate_limit(tmp_path: Path):
    """A-03：中途限流写检查点，不能把后面未处理的 15 个旧条目从清单里抹掉。"""
    cli = FakeCli()
    cli.root = []
    for n in range(20):
        fid = f"f{n:02d}"
        cli.root.append(
            {"id": fid, "name": f"文件{n:02d}.docx", "type": "file", "version": 1, "mtime": 100, "size": 10}
        )
        cli.contents[fid] = f"# 文件{n:02d}\n正文\n"
    manager = WpsSyncManager(_settings(tmp_path), cli=cli)
    assert manager.trigger_sync("manual")["ok"]
    state = _wait(manager)
    assert state["sync"]["last_status"] == "ok", state
    assert len(manager._manifest["files"]) == 20

    # 前 5 个文件内容变了（会真正走一次读取，触发第 5 条检查点）；第 7 个文件
    # 处于「上次失败、已过重试窗口」并留下 failed_ts。
    for n in range(5):
        cli.root[n]["version"] = 2
        cli.contents[f"f{n:02d}"] += "（第二版）\n"
    old = manager._manifest["files"]["f06"]
    old["status"] = "failed"
    old["failed_ts"] = 1.0
    old["error"] = "上次限流"
    cli.rate_limit_ids.add("f06")
    cli.read_calls.clear()

    assert manager.trigger_sync("manual")["ok"]
    state = _wait(manager)
    assert state["sync"]["last_status"] == "failed"
    manifest = manager._manifest["files"]
    assert len(manifest) == 20, len(manifest)
    assert manifest["f06"].get("failed_ts") == 1.0
    # 前 5 个已处理，后面的旧条目原样保留；检查点后新的 5 个还在。
    assert "f19" in manifest and manifest["f19"]["status"] == "synced"

    # 下一轮限流解除：只重读上次失败的那一个；其余未变文件不重读。
    cli.rate_limit_ids.clear()
    cli.read_calls.clear()
    assert manager.trigger_sync("manual")["ok"]
    state = _wait(manager)
    assert state["sync"]["last_status"] == "ok", state
    assert cli.read_calls == ["f06"], cli.read_calls
    assert len(manager._manifest["files"]) == 20


def test_wps_unsupported_formats_and_extract_failures_are_not_failed(tmp_path: Path):
    """A-51：格式不支持/服务端无法抽取要明确跳过，不能永远计为 failed。"""
    cli = FakeCli()
    cli.root.extend([
        {"id": "docm", "name": "宏文档.docm", "type": "file", "version": 1, "mtime": 100, "size": 10},
        {"id": "rtf", "name": "富文本.rtf", "type": "file", "version": 1, "mtime": 100, "size": 10},
        {"id": "docplain", "name": "纯文本可读.doc", "type": "file", "version": 1, "mtime": 100, "size": 10},
        {"id": "pdfbad", "name": "抽取失败.pdf", "type": "file", "version": 1, "mtime": 100, "size": 10},
    ])
    cli.contents.update({
        "docplain": "# 旧版 Word\n正文可以按 plain 读出\n",
        "pdfbad": "ignored",
    })
    cli.plain_only_ids.add("docplain")
    cli.extract_fail_ids.add("pdfbad")
    manager = WpsSyncManager(_settings(tmp_path), cli=cli)
    assert manager.trigger_sync("manual")["ok"]
    state = _wait(manager)
    counts = state["sync"]["counts"]
    assert state["sync"]["last_status"] == "ok", state
    assert counts["failed"] == 0, counts
    assert counts["skipped"] >= 3, counts
    files = manager._manifest["files"]
    assert files["docm"]["status"] == "skipped"
    assert files["docm"]["skipped_reason"] == "unsupported_format"
    assert files["rtf"]["status"] == "skipped"
    assert files["pdfbad"]["status"] == "skipped"
    assert files["pdfbad"]["skipped_reason"] == "wps_extract_failed"
    assert files["docplain"]["status"] == "synced"
    assert "正文可以按 plain 读出" in (
        tmp_path / "sources" / "workdocs" / "WPSDCS" / "纯文本可读.doc.md"
    ).read_text(encoding="utf-8")
    # 不支持的格式不再调用 read_file；plain-only 调用了 markdown + plain 两次。
    assert "docm" not in cli.read_calls and "rtf" not in cli.read_calls
    assert cli.read_calls.count("docplain") == 2


def test_wps_target_does_not_overwrite_unrelated_disk_file(tmp_path: Path):
    """A-10：磁盘上已有同名目标（非本文件）时选唯一后缀，不覆盖。"""
    cli = FakeCli()
    cli.root = [
        {"id": "collide", "name": "冲突.docx", "type": "file", "version": 1, "mtime": 100, "size": 10},
    ]
    cli.content = None
    cli.contents["collide"] = "# 新来的\n云端内容\n"
    root = tmp_path / "sources" / "workdocs" / "WPSDCS"
    root.mkdir(parents=True)
    (root / "冲突.docx.md").write_text("本地原有内容，不许覆盖\n", encoding="utf-8")
    manager = WpsSyncManager(_settings(tmp_path), cli=cli)
    assert manager.trigger_sync("manual")["ok"]
    state = _wait(manager)
    assert state["sync"]["last_status"] == "ok", state
    assert (root / "冲突.docx.md").read_text(encoding="utf-8") == "本地原有内容，不许覆盖\n"
    target = manager._manifest["files"]["collide"]["target"]
    assert target != "WPSDCS/冲突.docx.md"
    assert (tmp_path / "sources" / "workdocs" / target).read_text(encoding="utf-8").startswith("# 新来的")


def test_wps_rename_into_another_doc_target_keeps_both_files(tmp_path: Path):
    """A-10：改名落入另一份文档目标时，双方内容各在各自文件，不串、不覆盖。"""
    cli = FakeCli()
    cli.root = [
        {"id": "f-jia", "name": "甲", "type": "folder", "version": 1, "mtime": 100, "size": 0},
        {"id": "f-yi", "name": "乙", "type": "folder", "version": 1, "mtime": 100, "size": 0},
    ]
    cli.folders = {
        "f-jia": [{"id": "z", "name": "同名.docx", "type": "file", "version": 1, "mtime": 100, "size": 10}],
        "f-yi": [{"id": "a", "name": "同名.docx", "type": "file", "version": 1, "mtime": 100, "size": 10}],
    }
    cli.contents["z"] = "# 甲\n甲内容\n"
    cli.contents["a"] = "# 乙\n乙内容\n"
    manager = WpsSyncManager(_settings(tmp_path), cli=cli)
    assert manager.trigger_sync("manual")["ok"]
    _wait(manager)
    old_a = manager._manifest["files"]["a"]["target"]
    old_z = manager._manifest["files"]["z"]["target"]
    assert old_a and old_z and old_a != old_z

    # B（id=a）改名到 A 的目录，目标是 A 的旧目标。
    cli.folders["f-yi"] = []
    cli.folders["f-jia"].append(
        {"id": "a", "name": "同名.docx", "type": "file", "version": 1, "mtime": 100, "size": 10}
    )
    assert manager.trigger_sync("manual")["ok"]
    state = _wait(manager)
    assert state["sync"]["last_status"] == "ok", state
    files = manager._manifest["files"]
    target_a = files["a"]["target"]
    target_z = files["z"]["target"]
    assert target_z == old_z, (target_z, old_z)
    assert target_a != target_z
    root = tmp_path / "sources" / "workdocs"
    assert "甲内容" in (root / target_z).read_text(encoding="utf-8")
    assert "乙内容" in (root / target_a).read_text(encoding="utf-8")
    assert "乙内容" not in (root / target_z).read_text(encoding="utf-8")


def test_wps_sync_auth_and_config_guards(tmp_path: Path):
    cli = FakeCli()
    manager = WpsSyncManager(_settings(tmp_path), cli=cli)
    with pytest.raises(ValueError):
        manager.save_config(interval_minutes=1)
    status = manager.save_config(enabled=False, interval_minutes=30)
    assert status["config"] == {"enabled": False, "interval_minutes": 30, "target_dir": "WPSDCS"}
    cli.authorized = False
    assert manager.trigger_sync("manual")["ok"] is False
    assert manager.status()["auth"]["state"] == "unauthorized"
    assert manager._target_dir_rel() == "WPSDCS"
    assert manager._target_root().is_relative_to(tmp_path / "sources" / "workdocs")


def test_wps_config_accepts_string_false_and_rejects_invalid(tmp_path: Path):
    cli = FakeCli()
    manager = WpsSyncManager(_settings(tmp_path), cli=cli)
    status = manager.save_config(enabled="false")
    assert status["config"]["enabled"] is False
    with pytest.raises(ValueError):
        manager.save_config(enabled="maybe")

    settings = _settings(tmp_path / "load")
    data_dir = Path(settings.kb_data_dir) / "wps_sync"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "config.json").write_text(
        json.dumps({"enabled": "false", "interval_minutes": 10, "target_dir": "WPSDCS"}),
        encoding="utf-8",
    )
    loaded = WpsSyncManager(settings, cli=FakeCli())
    assert loaded.status()["config"]["enabled"] is False


def test_wps_auth_start_turns_cli_url_and_completion_into_state(tmp_path: Path):
    cli = LoginCli()
    manager = WpsSyncManager(_settings(tmp_path), cli=cli)
    started = manager.start_auth()
    assert started["state"] == "waiting"
    deadline = time.time() + 5
    seen_url = ""
    while time.time() < deadline:
        view = manager.status()["auth"]
        if view.get("url"):
            seen_url = view["url"]
        if view["state"] == "authorized":
            break
        time.sleep(0.03)
    assert seen_url == "https://mcp-center.wps.cn/kdocs-auth/auth-guide?auth_code=unit-test"
    assert manager.status()["auth"]["state"] == "authorized"


def test_wps_auth_cancel_keeps_existing_connection(tmp_path: Path):
    cli = SlowLoginCli()
    manager = WpsSyncManager(_settings(tmp_path), cli=cli)
    assert manager.status()["auth"]["state"] == "authorized"
    started = manager.start_auth()
    assert started["state"] == "waiting"
    deadline = time.time() + 5
    while time.time() < deadline and not manager.status()["auth"].get("url"):
        time.sleep(0.03)
    assert manager.status()["auth"]["url"].endswith("auth_code=cancel-test")
    manager.cancel_auth()
    deadline = time.time() + 5
    while time.time() < deadline:
        view = manager.status()["auth"]
        if view["state"] == "authorized":
            break
        time.sleep(0.03)
    view = manager.status()["auth"]
    assert view["state"] == "authorized"


class DummyKnowledge:
    ready = True
    workers = 1

    async def aclose(self):
        return None


@pytest.mark.asyncio
async def test_wps_routes_and_new_shell_embed(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("LANGBOT_DATA_ROOT", str(tmp_path / "langbot-data"))
    settings = _settings(tmp_path)
    app = create_app(settings, knowledge=DummyKnowledge())
    fake_cli = FakeCli()
    manager = WpsSyncManager(settings, cli=fake_cli)
    app.extensions["wps_sync"] = manager

    http = app.test_client()
    response = await http.get("/api/wps/status")
    payload = await response.get_json()
    assert response.status_code == 200
    assert payload["config"]["enabled"] is True
    assert payload["auth"]["state"] == "authorized"

    # A-09：所有 WPS 写接口必须带写守卫；无头或错 Origin 一律 403。
    for path, body in (
        ("/api/wps/settings", {"enabled": True}),
        ("/api/wps/sync", {}),
        ("/api/wps/auth/start", {}),
        ("/api/wps/auth/cancel", {}),
    ):
        denied = await http.post(path, json=body)
        assert denied.status_code == 403, (path, denied.status_code)
        wrong = await http.post(path, json=body, headers={"Origin": "http://evil.example"})
        assert wrong.status_code == 403, (path, wrong.status_code)

    shell = {"X-KB-Shell": "1"}
    response = await http.post(
        "/api/wps/settings", json={"enabled": True, "interval_minutes": 15}, headers=shell
    )
    payload = await response.get_json()
    assert response.status_code == 200
    assert payload["config"]["interval_minutes"] == 15

    response = await http.post(
        "/api/wps/settings", json={"enabled": True, "interval_minutes": 1}, headers=shell
    )
    assert response.status_code == 400

    response = await http.post("/api/wps/sync", json={}, headers=shell)
    payload = await response.get_json()
    assert response.status_code == 200 and payload["ok"] is True
    for _ in range(100):
        await asyncio.sleep(0.03)
        status = await (await http.get("/api/wps/status")).get_json()
        if not status["sync"]["running"]:
            break
    else:
        raise AssertionError("同步线程未结束")
    assert status["sync"]["last_status"] == "ok"
    cancelled = await http.post("/api/wps/auth/cancel", headers=shell)
    assert cancelled.status_code == 200

    response = await http.post("/api/wps/settings", json={"enabled": "false"}, headers=shell)
    payload = await response.get_json()
    assert response.status_code == 200
    assert payload["config"]["enabled"] is False
    response = await http.post("/api/wps/settings", json={"enabled": "maybe"}, headers=shell)
    assert response.status_code == 400

    audit = tmp_path / "langbot-data" / "logs" / "settings-audit.jsonl"
    lines = audit.read_text(encoding="utf-8").splitlines()
    actions = {__import__("json").loads(line)["action"] for line in lines}
    assert {"wps.settings", "wps.sync", "wps.auth.cancel"} <= actions

    html = await (await http.get("/agent-settings?embed=1&only=wps")).get_data(as_text=True)
    assert 'data-set="wps"' in html
    assert "/static/ui-v2/settings-wps.js" in html
    assert "WPS同步" in html
    embed = await (await http.get("/agent-settings?embed=1&only=wps")).get_data(as_text=True)
    assert "ONLY_SECTION" in embed and "data-set=\"wps\"" in embed


def test_old_shell_system_settings_embeds_wps_panel():
    root = Path(__file__).resolve().parents[3]
    old_shell = (root / "templates" / "main.html").read_text(encoding="utf-8")
    assert 'data-sec="wps"' in old_shell
    assert 'only=wps#wps' in old_shell
    assert "['wps','WPS同步']" in old_shell
    checks = (root / "tools" / "ui" / "settings_check.py").read_text(encoding="utf-8")
    assert "'WPS同步'" in checks and "'wps'" in checks


def test_gateway_routes_wps_to_product():
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location(
        "kb_gateway_wps_routing", str(root / "gateway" / "kb_gateway.py")
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.is_agent_path(b"/api/wps/status")
    assert module.is_agent_path(b"/api/wps/auth/start")
    assert module.is_agent_path(b"/static/ui-v2/settings-wps.js")
    assert not module.is_agent_path(b"/api/wps-other")


def test_unreadable_folder_is_not_treated_as_remote_deletion(tmp_path: Path):
    """B-10：目录列举失败（限流等）不能把该目录下旧条目当远端删除抹掉。"""
    cli = FakeCli()
    manager = WpsSyncManager(_settings(tmp_path), cli=cli)
    assert manager.trigger_sync("manual")["ok"]
    _wait(manager)
    assert {"b", "c"} <= set(manager._manifest["files"])
    original = cli.list_files

    def broken(drive_id, parent_id, page_size=500, page_token=""):
        if parent_id == "f1":
            raise WpsError("请求过于频繁", rate_limit=True)
        return original(drive_id, parent_id, page_size=page_size, page_token=page_token)

    cli.list_files = broken
    assert manager.trigger_sync("manual")["ok"]
    state = _wait(manager)
    assert state["sync"]["last_status"] == "ok", state
    assert state["sync"]["counts"]["unreadable"] == 1, state["sync"]["counts"]
    assert state["sync"]["counts"]["deleted"] == 0, state["sync"]["counts"]
    assert {"b", "c"} <= set(manager._manifest["files"])
    assert manager._manifest["files"]["b"].get("status") == "synced"


def test_transient_failure_keeps_target_and_recovers_without_duplicate(tmp_path: Path):
    """B-11：已同步文件瞬时失败/正文变空后恢复，必须复用原 target，不产生后缀副本。"""
    cli = FakeCli()
    manager = WpsSyncManager(_settings(tmp_path), cli=cli)
    assert manager.trigger_sync("manual")["ok"]
    _wait(manager)
    root = tmp_path / "sources" / "workdocs" / "WPSDCS"
    original = root / "通知.docx.md"
    assert original.exists()
    target = manager._manifest["files"]["a"].get("target")
    assert target

    cli.root[0]["version"] = 2
    cli.fail_ids.add("a")
    assert manager.trigger_sync("manual")["ok"]
    _wait(manager)
    assert manager._manifest["files"]["a"].get("target") == target
    assert not (root / "通知.docx-*.md").exists()

    # 让失败重试窗口立即过期，恢复读取；仍写回同一目标。
    cli.fail_ids.clear()
    manager._manifest["files"]["a"]["failed_ts"] = 0
    cli.contents["a"] = "# 通知\n恢复后的正文\n"
    assert manager.trigger_sync("manual")["ok"]
    state = _wait(manager)
    assert state["sync"]["counts"]["updated"] == 1
    assert manager._manifest["files"]["a"].get("target") == target
    assert sorted(p.name for p in root.glob("通知.docx*")) == ["通知.docx.md"]
    assert "恢复后的正文" in original.read_text(encoding="utf-8")


def test_long_chinese_filename_is_byte_truncated(tmp_path: Path):
    """B-12：中文长文件名按 UTF-8 字节截断，不能超过 Linux NAME_MAX 导致永久失败。"""
    cli = FakeCli()
    long_name = "汉" * 120 + ".docx"
    assert len(long_name.encode("utf-8")) > 255
    cli.root.append({
        "id": "long", "name": long_name, "type": "file",
        "version": 1, "mtime": 100, "size": 10,
    })
    cli.contents["long"] = "# 长文档\n正文可以正常写入\n"
    manager = WpsSyncManager(_settings(tmp_path), cli=cli)
    assert manager.trigger_sync("manual")["ok"]
    state = _wait(manager)
    assert state["sync"]["counts"]["failed"] == 0, state
    entry = manager._manifest["files"]["long"]
    assert entry.get("status") == "synced", entry
    target = entry.get("target") or ""
    assert target and len(target.rsplit("/", 1)[-1].encode("utf-8")) <= 255
    assert target.endswith(".md")
    assert (tmp_path / "sources" / "workdocs" / "WPSDCS" / target.rsplit("/", 1)[-1]).exists()
