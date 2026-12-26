"""S-632：gen_kpages 的候选列表不能把 0 字节文件送进生成流程。

现象：工作目录里有一个 0 字节的 ``0000test.txt``，按路径排序在最前；``knot.main()``
只按扩展名/隐藏文件筛选，于是它占掉 ``limit`` 的一个名额、失败后自动计满重试次数。
修法：收集候选时与 ``fast_compile.candidates()`` 一样跳过 ``getsize == 0`` 的文件。

这里直接跑真实的 ``knot.main()``（用 monkeypatch 换成临时目录和假的 gen_page），
所以同时覆盖候选过滤、state 落盘和成功/失败路径，不会调用模型。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _import_knot():
    root = str(ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    import knot

    return knot


def test_main_skips_zero_byte_files_and_generates_nonempty(tmp_path, monkeypatch):
    knot = _import_knot()
    docs = tmp_path / "docs"
    docs.mkdir()
    zero = docs / "0000test.txt"
    zero.write_text("", encoding="utf-8")
    good = docs / "a-good.txt"
    good.write_text("这是一篇有正文的测试文档。" * 20, encoding="utf-8")
    pages = tmp_path / "pages"
    state_path = tmp_path / "kpage_state.json"

    monkeypatch.setattr(knot, "SRC_ROOT", str(docs))
    monkeypatch.setattr(knot, "PAGES_DIR", str(pages))
    monkeypatch.setattr(knot, "STATE", str(state_path))

    called = []

    def fake_gen_page(path):
        called.append(path)
        return {
            "id": "a-good",
            "title": "a-good",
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

    assert called == [str(good)], "0 字节文件不应进入待生成候选"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state["failed"] == [], "0 字节文件不应记成一次失败"
    assert state["done"] == [str(good)]
    assert (pages / "a-good.json").is_file()
