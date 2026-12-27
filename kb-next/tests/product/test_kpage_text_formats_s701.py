"""S-701：2.0.65 实测上传 csv/html/markdown 后，“生成知识页”没有覆盖这些文本格式。

Windows 2.0.65：资料已 auto-ingest 并 compiled=true（fast_compile/night_worker
已支持 md/markdown/txt/csv/html），但点“生成知识页 50”只产生了 xlsx/pptx 两页；
knot.py 的候选扩展名还停在 .md/.txt，to_text 也没有读 csv/html 的分支。

修法：knot.main 候选纳入 .markdown/.csv/.html，和 fast_compile S-700 一致；
to_text 直接读这些文本格式，html 去 script/style 与标签，不依赖 markitdown。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _import_knot():
    root = str(ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    import knot

    return knot


def test_kpage_collects_and_reads_markdown_csv_html(tmp_path, monkeypatch):
    knot = _import_knot()
    docs = tmp_path / "docs"
    docs.mkdir()
    long_text = ("设备管理员每周五 16:00 前完成全量巡检，发现异常应在 2 小时内报修。" * 4)
    (docs / "巡检规范.markdown").write_text(long_text, encoding="utf-8")
    (docs / "值班安排.csv").write_text(
        "班次,时间,职责\n白班,08:30-17:30,巡检机房并记录温湿度\n"
        "夜班,17:30-次日08:30,接听告警电话并登记\n" + long_text,
        encoding="utf-8",
    )
    (docs / "应急联络.html").write_text(
        "<html><head><style>.hide{display:none}</style>"
        "<script>alert('no')</script></head><body>"
        "<h1>应急联络</h1><p>运维值班室分机 8001，网络故障分机 8002。</p>"
        "<p>" + long_text + "</p></body></html>",
        encoding="utf-8",
    )
    pages = tmp_path / "pages"
    state_path = tmp_path / "kpage_state.json"
    monkeypatch.setattr(knot, "SRC_ROOT", str(docs))
    monkeypatch.setattr(knot, "PAGES_DIR", str(pages))
    monkeypatch.setattr(knot, "STATE", str(state_path))
    # 生产最小运行时没有 markitdown；这里固定让它缺失，并把 OCR 兜底挡住，
    # 确保这三种文本格式只靠 knot.to_text 自己的文本读取成功。
    monkeypatch.setitem(sys.modules, "markitdown", None)
    import doc_pipeline

    monkeypatch.setattr(doc_pipeline, "ocr_fallback", lambda _path: "")

    md_text = knot.to_text(str(docs / "巡检规范.markdown"))
    csv_text = knot.to_text(str(docs / "值班安排.csv"))
    html_text = knot.to_text(str(docs / "应急联络.html"))
    assert "设备管理员每周五 16:00 前完成全量巡检" in md_text
    assert "白班,08:30-17:30" in csv_text
    assert "运维值班室分机 8001" in html_text
    assert "<script" not in html_text and "alert('no')" not in html_text
    assert "display:none" not in html_text

    called = []

    def fake_gen_page(path):
        name = Path(path).name
        called.append(name)
        return {
            "id": "page-" + str(len(called)),
            "title": name,
            "summary": "",
            "points": [
                {"text": "要点一", "evidence": "原文一"},
                {"text": "要点二", "evidence": "原文二"},
            ],
            "tags": [],
            "category": "其他",
            "quality": {"ok": True, "score": 100, "issues": []},
        }

    monkeypatch.setattr(knot, "gen_page", fake_gen_page)
    knot.main(limit=10)

    assert set(called) == {"巡检规范.markdown", "值班安排.csv", "应急联络.html"}
    assert len(list(Path(pages).glob("*.json"))) == 3
