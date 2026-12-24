from __future__ import annotations

from kb_core import qa, workflow_config
from kb_core.writing import audit as A
from kb_core.writing import intent as I
from kb_core.writing import revise as RV
from kb_core.writing import router as R
from kb_core.writing import spec as S
from kb_core.writing import workflows as W

MATERIALS = [
    {"lib": R.LIB_INTERNAL, "title": "科技项目管理通知.docx", "source": "x/通知.docx",
     "anchor": "#chunk=1", "std_no": "", "impl_date": "", "text":
     "科技项目立项须提交可行性研究报告，经费超过500万元的须经总经理办公会审议。"
     "项目执行期为2年，每年12月报送年度进展。"},
    {"lib": R.LIB_STD, "title": "GB/T 22239—2019 网络安全等级保护基本要求",
     "source": "https://example.org/gb22239", "anchor": "#chunk=0",
     "std_no": "GB/T22239—2019", "impl_date": "2019-12-01", "status": "current",
     "text": "GB/T 22239—2019 规定：第三级系统应当每年至少进行一次等级测评。"},
]


def test_intent_and_rule_spec():
    assert I.is_writing_request("帮我写一份关于机房改造的请示")
    assert I.is_writing_request("帮我给用户写一个知识中枢企业版的对外介绍，一两千字")
    assert I.is_writing_request("给客户写一篇产品介绍，1500字")
    assert not I.is_writing_request("请示怎么写？有什么要求")
    spec = S.parse("起草一份关于2026年科技项目立项的请示，不超过2000字，按公司公文格式")
    assert spec["genre"] == "请示"
    assert "请示缘由" in spec["sections"]
    assert any("篇幅" in c for c in spec["constraints"])


def test_intro_genre_and_customer_skeleton():
    assert I.detect_genre("给客户写一篇知识中枢企业版产品介绍") == "产品介绍"
    assert I.detect_genre("给用户做个介绍，一两千字") == "对外介绍"
    assert I.detect_genre("写一封介绍信") == ""
    assert S.skeleton_for("产品介绍") == ["是什么", "解决什么问题", "能带来什么", "怎么做到", "怎么开始"]
    spec = S.parse("给用户做个介绍，介绍我们的企业版")
    assert spec["genre"] == "对外介绍"
    assert spec["sections"] == ["是什么", "解决什么问题", "能带来什么", "怎么做到", "怎么开始"]
    assert spec["audience"] == "外部客户或潜在用户"


def test_workflow_profile_and_gates():
    flow = workflow_config.flow_for_write({"genre": "请示"})
    assert flow["id"] == "write:request"
    preset = W.preset_from_flow(flow, {"genre": "请示"})
    assert preset["sections"] == flow["sections"]

    bad = W.draft_gate("请示事项：请批复。", {"sections": ["请示缘由", "请示事项"],
                                         "min_chars": 10}, 0)
    assert bad["pass"] is False
    good = W.draft_gate("请示缘由：因设备老化。\n请示事项：请予批复。",
                        {"sections": ["请示缘由", "请示事项"], "min_chars": 10}, 0)
    assert good["pass"] is True

    review = W.review_gate([{"loc": "第一章", "problem": "缺项", "severity": "高"}], [], "正文")
    assert review["pass"] is False
    assert W.review_gate([], [], "正文")["pass"] is True
    assert W.final_gate([])["pass"] is False
    assert W.final_gate([{"id": "a", "name": "要素", "verdict": "pass"}])["pass"] is True


def test_audit_and_revision_are_deterministic():
    spec = S.parse("写一份科技项目立项建议书")
    text = "【小节】项目背景与必要性\n经费预算600万元。"
    res = A.audit(text, MATERIALS, spec, [], use_llm=False)
    assert res["rows"]
    assert any("不一致" in r["不符合点"] for r in res["rows"])
    md = A.to_markdown(res)
    assert "原文片段" in md and "来源库" in md

    aud = {"rows": [{
        "原文片段": "经费预算600万元。", "规范原文": "经费超过500万元须上会",
        "不符合点": "数值不一致", "修改建议": "经费预算500万元。",
        "来源库": "内部私有库", "严重程度": "高",
    }]}
    revised = RV.revise("【小节】预算\n经费预算600万元。", aud)
    assert revised["applied"] == 1
    assert "500万元" in revised["text"]
    assert "改前" in revised["diff_md"]


def test_arxiv_identifier_is_not_a_numeric_conflict() -> None:
    materials = [
        {
            "lib": R.LIB_INTERNAL,
            "title": "RAG 论文摘录",
            "source": "RAG-材料.md",
            "anchor": "#chunk=0",
            "std_no": "",
            "impl_date": "",
            "text": "该论文为 NeurIPS 2020 接收论文，代码在 HuggingFace Transformers 中开源。",
        }
    ]
    text = "该论文为 NeurIPS 2020 接收论文，arXiv:2005.11401v4，代码在 HuggingFace Transformers 中开源。"
    rows = A._check_numbers(text, materials)
    assert not any("2005" in str(row.get("不符合点") or "") for row in rows)
    # 真正的数值不一致仍要报出来。
    bad = A._check_numbers(
        "该论文为 NeurIPS 2021 接收论文，代码在 HuggingFace Transformers 中开源。",
        materials,
    )
    assert any("2021" in str(row.get("不符合点") or "") for row in bad)


def test_route_internal_first(monkeypatch):
    monkeypatch.setattr(qa, "retrieve", lambda *a, **k: [{
        "n": 1, "source": "x/通知.docx", "source_name": "通知.docx",
        "text": MATERIALS[0]["text"], "similarity": 88,
    }])
    res = R.route({"genre": "立项建议书", "keywords": ["科技项目", "经费"],
                   "task_text": "写立项建议书"})
    assert any(m["lib"] == R.LIB_INTERNAL for m in res["materials"])
    assert all(m.get("anchor") for m in res["materials"])


def test_conflict_detection():
    materials = [
        {"lib": R.LIB_INTERNAL, "source": "a.docx", "title": "a",
         "text": "执行 GB/T 22239—2019，按公司规定每年测评一次", "anchor": ""},
        {"lib": R.LIB_STD, "source": "https://x", "title": "GB/T 22239—2019",
         "std_no": "GB/T22239—2019",
         "text": "GB/T 22239—2019 规定第三级每年至少一次", "anchor": "",
         "impl_date": "2019-12-01"},
    ]
    conflicts = R.detect_conflicts(materials)
    assert conflicts
    assert conflicts[0]["internal"]["text"] and conflicts[0]["external"]["title"]
