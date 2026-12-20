from __future__ import annotations

import os

from kb_core import config
from kb_core.tools import std_check
from kb_core.tools.registry import load_builtin_tools, registry


def setup_module():
    load_builtin_tools()


def test_registry_invokes_offline_tool_and_reports_missing():
    res = registry.invoke("nope", {})
    assert res.status == "error" and "没有名为" in res.error

    res = registry.invoke("profile_set", {"org_full": "测试单位", "org_short": "测试"})
    assert res.status == "ok" and "已记住" in res.content
    got = registry.invoke("profile_get", {})
    assert got.status == "ok"
    assert got.data["profile"]["org_full"] == "测试单位"
    assert got.data["profile"]["org_short"] == "测试"


def test_tool_arg_validation_is_strict():
    res = registry.invoke("profile_get", {"unexpected": 1})
    assert res.status == "error"
    assert "未知参数" in res.error


def test_standard_number_extraction_rule():
    found = std_check.extract_standards("执行 GB/T 22239—2019 和 DL/T 1234-2020")
    codes = {x.get("code") or x.get("label") for x in found}
    assert any("22239" in str(c) for c in codes)
    assert any("1234" in str(c) for c in codes)


def test_kb_ingest_saves_to_inbox_without_claiming_worker():
    res = registry.invoke("kb_ingest", {"content": "测试正文", "title": "测试条目"})
    assert res.status == "ok", res.error
    assert "知识收件箱" in res.content
    assert "尚未迁入本步" in res.content
    path = os.path.join(config.KB_INBOX_DIR, "对话", "手动", "测试条目.md")
    assert os.path.isfile(path)
