"""S-702：Windows 2.0.65 真实 GUI 生成知识页时，数字文本 PDF 被送去 OCR 后失败。

现象：上传的数字文本 PDF 已自动入库并 compiled=true，点“生成知识页 50”后
manual_task.log 记录“知识页解析失败 ...pdf: No module named 'markitdown'”，
随后 OCR 兜底因 Windows ARM64 模拟层无 AVX 失败，最终“内容不足”，该 PDF 没有知识页。
根因：knot.to_text 与 doc_pipeline.convert_to_md 对 PDF 只先试 markitdown，
缺失时直接 OCR；没有先用已安装的 PyMuPDF 抽取文本层。
修法：doc_pipeline 增加数字 PDF 的 PyMuPDF 文本层直接抽取，在 OCR 之前使用。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _import_knot():
    root = str(ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    import knot

    return knot


def test_digital_pdf_uses_text_layer_before_ocr_without_markitdown(tmp_path, monkeypatch):
    import pymupdf

    pdf_path = tmp_path / "digital.pdf"
    pdf = pymupdf.open()
    page = pdf.new_page()
    body = (
        "Digital memo WIN2065-S702: the weekly backup starts at 22:30 and the "
        "on-call engineer confirms completion before 23:00. "
    ) * 4
    page.insert_textbox(pymupdf.Rect(40, 50, 560, 760), body, fontsize=11)
    pdf.save(str(pdf_path))
    pdf.close()

    monkeypatch.setitem(sys.modules, "markitdown", None)
    import doc_pipeline

    def must_not_ocr(_path):
        raise AssertionError("可抽取文本层的数字 PDF 不应进入 OCR 兜底")

    monkeypatch.setattr(doc_pipeline, "ocr_fallback", must_not_ocr)

    text = _import_knot().to_text(str(pdf_path))
    normalized = re.sub(r"\s+", " ", text)
    assert "WIN2065-S702" in normalized
    assert "weekly backup starts at 22:30" in normalized
    assert "on-call engineer confirms completion before 23:00" in normalized
    assert len(text.strip()) >= 100
