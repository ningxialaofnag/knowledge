"""S-645：Windows 没有 signal.SIGALRM/alarm，扫描 PDF/Word 的 OCR 不能因此整份失败。

旧代码在 OCR 主线程无条件调用 signal.signal(signal.SIGALRM, ...)；
Windows 上 AttributeError 被外层 except 吞掉，整份 OCR 返回空。
修法：只有存在 SIGALRM + alarm 才安装硬闹钟；没有时沿用每页/每图的时间检查。
"""
from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_ocr_pdf_without_sigalrm_still_recognizes(tmp_path, monkeypatch):
    pymupdf = pytest.importorskip("pymupdf")
    import ocr_engine

    pdf = tmp_path / "scan.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "hello")
    doc.save(str(pdf))
    doc.close()

    monkeypatch.setattr(ocr_engine, "_HAS_ALARM", False)
    monkeypatch.setattr(ocr_engine, "signal", types.SimpleNamespace(signal=lambda *a: None))
    monkeypatch.setattr(ocr_engine, "ocr_image", lambda path: "OCR-OK")

    assert ocr_engine.ocr_pdf(str(pdf), max_pages=1) == "OCR-OK"

    src = (ROOT / "ocr_engine.py").read_text(encoding="utf-8")
    assert src.count("if _HAS_ALARM and in_main and timeout > 0:") == 2
