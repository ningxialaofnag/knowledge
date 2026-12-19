from __future__ import annotations

import os

from kb_core import config
from kb_core import skills as SK


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _setup(monkeypatch, tmp_path):
    builtin = tmp_path / "builtin" / "skills"
    home = tmp_path / "home"
    skill = builtin / "zhidu.md"
    _write(skill, (
        "---\nid: zhidu\nname: 制度起草\nkind: writing\ntriggers: 制度, 办法\n"
        "summary: 章条体例、职责到部门、条款可执行\n---\n"
        "# 制度起草\n\n" + "正文" * 200
    ))
    monkeypatch.setattr(config, "KB_BUILTIN_SKILLS_DIR", str(builtin))
    monkeypatch.setattr(config, "KB_AGENT_HOME", str(home))
    monkeypatch.setattr(config, "KB_LOG_DIR", str(tmp_path / "logs"))
    return builtin, home


def test_discover_index_and_match(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    all_ = SK.all_skills()
    assert "zhidu" in all_
    s = all_["zhidu"]
    assert s["name"] == "制度起草"
    assert s["triggers"] and len(s["body"]) > 300
    assert "zhidu" in SK.index_text()
    assert SK.match("帮我写一份网络安全管理制度")[0]["id"] == "zhidu"
    sel = SK.select("写一份制度")
    assert sel and sel["id"] == "zhidu"
    blk = SK.injection_block(sel)
    assert "本轮已加载技能" in blk and "硬要求" in blk


def test_user_override_enable_disable_and_save(monkeypatch, tmp_path):
    _, home = _setup(monkeypatch, tmp_path)
    _write(os.path.join(home, "skills", "zhidu.md"), (
        "---\nid: zhidu\nname: 我们的制度写法\nsummary: 覆盖内置\ntriggers: 制度\n---\n"
        + "正文" * 80
    ))
    s = SK.get("zhidu")
    assert s["name"] == "我们的制度写法" and s["source"] == "user"
    SK.set_enabled("zhidu", False)
    assert "zhidu" not in SK.all_skills()
    assert "zhidu" in SK.all_skills(include_disabled=True)
    assert "zhidu" not in SK.index_text()
    SK.set_enabled("zhidu", True)

    SK.save_skill("ours", name="我们单位的写法", summary="照这个写",
                  triggers="制度、办法", kind="writing", body="# 骨架\n一、总则")
    assert SK.get("ours")["source"] == "user"
    assert SK.delete_skill("ours") is True
    assert SK.get("ours") is None
    try:
        SK.save_skill("../etc/passwd", name="x", body="x")
    except ValueError:
        pass
    else:
        raise AssertionError("dirty id must be rejected")


def test_package_and_tool_registry(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    rec = SK.save_package(
        "book-demo", name="某本书", summary="从书里提炼的写法",
        triggers="复盘, 回顾", kind="writing", body="## 骨架\n1. 先定目标",
        chapters=[{"title": "第一章 复盘是什么", "text": "正文A"},
                  {"title": "第二章 怎么做", "text": "正文B"}])
    assert rec["package"] is True
    assert len(rec["files"]) == 2
    assert SK.resource_text("book-demo", "chapters/ch01.md").startswith("# 第一章")
    assert SK.resource_text("book-demo", "../../../etc/passwd") == ""

    from kb_core.tools.registry import load_builtin_tools, registry
    load_builtin_tools()
    lst = registry.invoke("skill_list", {})
    assert lst.status == "ok" and "zhidu" in lst.content
    got = registry.invoke("skill_load", {"skill_id": "zhidu"})
    assert got.status == "ok" and "制度" in got.content
    miss = registry.invoke("skill_load", {"skill_id": "nope_not_exist"})
    assert miss.status == "ok" and "没有" in miss.content
