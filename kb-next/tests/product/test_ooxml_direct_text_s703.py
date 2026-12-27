"""S-703：Windows 2.0.65 的 xlsx 知识页质量分 0，direct OOXML 文本残留数字实体。

现象：真实 GUI 生成 xlsx 知识页后，页面内容看似正常，但 quality.score=0，
5 条要点全部被判“原文中未找到”。读回 knot.to_text(xlsx) 的正文为
``&#26426;&#25151;...`` 这样的 XML 数字字符引用，而模型输出的是中文。
根因：doc_pipeline._ooxml_direct_text / _salvage_ooxml_text 去掉 XML 标签后
没有 html.unescape 解码实体（openpyxl 的 sharedStrings.xml 会把中文写成数字实体）。
修法：去标签后统一 html.unescape，直接读与损坏 zip 抢救两条路径一致。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _import_doc_pipeline():
    root = str(ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    import doc_pipeline

    return doc_pipeline


def _make_xlsx(path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "值班安排"
    ws.append(["值班安排表", "责任科室"])
    ws.append(["白班 08:30-17:30 张明 巡检机房并记录温湿度", "信息科"])
    ws.append(["重要告警 5 分钟内电话通知值班长", "运维组"])
    wb.save(path)


def test_ooxml_direct_text_decodes_xml_entities_from_openpyxl_xlsx(tmp_path, monkeypatch):
    xlsx_path = tmp_path / "值班安排.xlsx"
    _make_xlsx(xlsx_path)
    doc_pipeline = _import_doc_pipeline()

    text = doc_pipeline._ooxml_direct_text(str(xlsx_path))
    assert "值班安排表" in text
    assert "白班 08:30-17:30 张明 巡检机房并记录温湿度" in text
    assert "&#" not in text

    # 生产没有 markitdown；走 doc_pipeline 的统一入口也必须拿到可读中文，
    # 否则 fast_compile/night_worker/knot 得到的是同一份实体乱码。
    monkeypatch.setitem(sys.modules, "markitdown", None)
    text2 = doc_pipeline.convert_to_md(str(xlsx_path), allow_ocr=False)
    assert "重要告警 5 分钟内电话通知值班长" in text2
    assert "&#" not in text2
