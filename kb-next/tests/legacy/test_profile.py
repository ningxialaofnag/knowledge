from __future__ import annotations

import os
import tempfile

from kb_core import profile as P
from kb_core.tools.profile import profile_get, profile_set
from kb_core.tools.registry import load_builtin_tools, registry


def _isolate():
    tmp = tempfile.mkdtemp(prefix="profile-test-")
    P.DATA = tmp
    P.PATH = os.path.join(tmp, "profile.json")
    if os.path.exists(P.PATH):
        os.unlink(P.PATH)
    return tmp


def test_profile_empty_and_prompt():
    _isolate()
    assert P.prompt_block() == ""
    assert P.writing_hint() == ""
    assert "profile_set" in P.summary()


def test_profile_save_chinese_keys_and_replace():
    _isolate()
    P.save({"org_full": "国电电力发展股份有限公司", "org_short": "国电电力",
            "doc_prefix": "国电电力〔2026〕", "author": "国电电力发展股份有限公司",
            "department": "科技信息部", "style": "简洁、少套话"})
    p = P.load()
    assert p["org_full"] == "国电电力发展股份有限公司"
    assert p["updated_at"]

    P.save({"单位简称": "国电电力"})
    assert P.load()["org_short"] == "国电电力"
    P.save({"author": ""})
    assert "author" not in P.load()
    P.save({"org_full": "某某公司"})
    assert P.load()["org_short"] == "国电电力"
    P.save({"org_full": "国电电力发展股份有限公司"}, replace=True)
    assert "org_short" not in P.load()

    assert not [f for f in os.listdir(P.DATA) if f.startswith(".profile-")]


def test_profile_defaults_and_terms():
    _isolate()
    P.save({"org_full": "国电电力发展股份有限公司", "org_short": "国电电力",
            "author": "国电电力发展股份有限公司", "doc_prefix": "国电电力〔2026〕"})
    d = P.defaults()
    assert d["author"] == "国电电力发展股份有限公司"
    assert d["doc_no"] == "国电电力〔2026〕"
    assert "年" in d["date_text"] and "月" in d["date_text"]
    d2 = P.defaults(author="外部单位", date_text="2026年3月1日", doc_no="X〔2026〕1号")
    assert (d2["author"], d2["date_text"], d2["doc_no"]) == (
        "外部单位", "2026年3月1日", "X〔2026〕1号")
    P.save({"terms": "巡检机器人=智能巡检机器人；巡检设备=智能巡检终端"})
    assert P.apply_terms("部署巡检机器人 3 台，巡检设备 2 套。") == (
        "部署智能巡检机器人 3 台，智能巡检终端 2 套。")


def test_profile_tools_and_doc_write_uses_memory():
    _isolate()
    load_builtin_tools()
    assert "profile_set" in registry.names() and "profile_get" in registry.names()

    msg = profile_set(org_full="国电电力发展股份有限公司", author="国电电力发展股份有限公司")
    assert "已记住" in msg
    got = profile_get()
    assert got["profile"]["org_full"] == "国电电力发展股份有限公司"
    try:
        profile_set()
    except Exception as e:  # noqa: BLE001
        assert "没有要记" in str(e) or "profile_set" in str(e)
    else:
        raise AssertionError("empty profile_set must fail")

    import docx

    from kb_core.tools.doc_write import doc_write

    out = doc_write(
        "关于加强设备管理的通知",
        [{"heading": "一、总体要求", "paragraphs": ["各部门按职责落实设备管理要求。"]},
         {"heading": "二、工作要求", "paragraphs": ["每月 5 日前报送台账。"]}],
        cover=False,
    )
    path = [ln.split("：", 1)[1] for ln in out.splitlines()
            if ln.startswith("已生成 Word 文档")][0].strip()
    texts = "\n".join(p.text for p in docx.Document(path).paragraphs)
    assert "国电电力发展股份有限公司" in texts
    assert "年" in texts and "月" in texts
    try:
        os.unlink(path)
    except OSError:
        pass
