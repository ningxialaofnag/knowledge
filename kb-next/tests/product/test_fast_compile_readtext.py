"""S-631：快速编译的 read_text 不能因为缺 markitdown 就把 docx/xlsx/pptx 当空文本。

生产运行时没有安装 markitdown（不在最小依赖里）。旧实现非 PDF 只试 markitdown，
异常后返回空串，extract() 随即报「内容过短」——229 个候选里 186 个 OOXML 文档永远
编译不了。修法：改走文档管线的无 OCR 解析，markitdown 缺失时仍能直读 OOXML 正文。
"""
from __future__ import annotations

import ast
import os
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[3]


def _load_read_text():
    """只抽取 fast_compile.read_text，避免导入整套模型/解析依赖。"""
    source = (ROOT / "fast_compile.py").read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(ROOT / "fast_compile.py"))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "read_text")
    module = ast.Module(body=[node], type_ignores=[])
    ast.fix_missing_locations(module)
    ns = {
        "os": os,
        "ru": SimpleNamespace(log=SimpleNamespace(info=lambda *a, **k: None)),
    }
    exec(compile(module, str(ROOT / "fast_compile.py"), "exec"), ns)
    return ns["read_text"]


def test_non_pdf_falls_back_to_document_pipeline_when_markitdown_missing(tmp_path, monkeypatch):
    calls = {}

    fake_dp = types.ModuleType("doc_pipeline")

    def convert_to_md(path, allow_ocr=True):
        calls["path"] = path
        calls["allow_ocr"] = allow_ocr
        return "正文" * 80

    fake_dp.convert_to_md = convert_to_md
    monkeypatch.setitem(sys.modules, "doc_pipeline", fake_dp)
    monkeypatch.setitem(sys.modules, "markitdown", None)  # 模拟生产未安装

    read_text = _load_read_text()
    docx = tmp_path / "a.docx"
    docx.write_bytes(b"PK")
    assert read_text(str(docx)) == "正文" * 80
    assert calls == {"path": str(docx), "allow_ocr": False}


def test_real_docx_text_survives_without_markitdown(tmp_path, monkeypatch):
    """真实 OOXML + 真实文档管线：不依赖 markitdown 也能读出 docx 正文。"""
    docx = pytest.importorskip("docx")
    monkeypatch.syspath_prepend(str(ROOT))
    monkeypatch.setitem(sys.modules, "markitdown", None)  # 生产/kb-next venv 都没有它
    document = docx.Document()
    document.add_paragraph("国电电力服务器升级改造项目费用调整说明与审批流程。" * 8)
    path = tmp_path / "docx-readtext.docx"
    document.save(path)
    text = _load_read_text()(str(path))
    assert "服务器升级改造项目费用调整说明" in text
    assert len(text.strip()) >= 100
