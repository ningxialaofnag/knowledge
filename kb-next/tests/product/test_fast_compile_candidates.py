"""S-630：快速编译的候选文档扫描不能永远返回空列表。

只抽取 fast_compile.py 的 candidates() 函数测试，避免导入整套模型/解析依赖。
"""
from __future__ import annotations

import ast
import os
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]


def _load_candidates():
    source = (ROOT / "fast_compile.py").read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(ROOT / "fast_compile.py"))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "candidates")
    module = ast.Module(body=[node], type_ignores=[])
    ast.fix_missing_locations(module)
    ns = {
        "os": os,
        "EXTS": (".docx", ".pdf", ".xlsx", ".pptx"),
        "MAX_ATTEMPTS": 3,
    }
    exec(compile(module, str(ROOT / "fast_compile.py"), "exec"), ns)
    return ns["candidates"], ns


def test_candidates_returns_eligible_nonempty_uncompiled_documents(tmp_path):
    small = tmp_path / "small.docx"
    medium = tmp_path / "medium.pdf"
    zero = tmp_path / "zero.docx"
    done = tmp_path / "done.docx"
    exhausted = tmp_path / "exhausted.docx"
    ignored = tmp_path / "ignore.zip"
    small.write_bytes(b"12")
    medium.write_bytes(b"123456")
    zero.write_bytes(b"")
    done.write_bytes(b"1")
    exhausted.write_bytes(b"1")
    ignored.write_bytes(b"1")
    candidates, ns = _load_candidates()
    ns["docroots"] = SimpleNamespace(
        walk=lambda: [(str(p), "") for p in (medium, zero, done, exhausted, ignored, small)]
    )
    state = {"compiled": [str(done)], "failed_attempts": {str(exhausted): 3}}
    assert candidates(state) == [str(small), str(medium)]
