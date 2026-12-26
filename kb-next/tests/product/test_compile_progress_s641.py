"""S-641：知识编译进度不能因为没有 backlog 就显示 7/7（100%）「已全部编完」。

生产 2.0.43 的真实状态：239 篇文档、compiled=7、fast_compile 剩余候选 222，
但 night_state.json 只有 compiled（没有 backlog）→ /api/ingest/progress 的
compile.total=7、percent=100。修法：
1) fast_compile 开始/结束时写 backlog（与 night_worker 同口径）；
2) ingest_progress 在旧 state 没有 backlog 时，从 inventory.docs 推导剩余候选。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_compile_state_derives_backlog_when_legacy_state_has_no_backlog(tmp_path, monkeypatch):
    import docroots
    import ingest_progress as ip

    state = {"compiled": ["a.pdf"], "failed": [], "failed_attempts": {}}
    (tmp_path / "night_state.json").write_text(
        json.dumps(state, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(ip, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(docroots, "abs_of", lambda rel: rel)

    inv = {"docs": [
        {"path": "a.pdf", "ext": "pdf", "size": 10, "compiled": True},
        {"path": "b.pdf", "ext": "pdf", "size": 20, "compiled": False},
        {"path": "zero.docx", "ext": "docx", "size": 0, "compiled": False},
        {"path": "note.txt", "ext": "txt", "size": 10, "compiled": False},
    ]}
    c = ip._compile_state(inv)

    assert c["compiled"] == 1
    assert c["backlog"] == 1, "b.pdf 还在候选里，不能因为 state 没 backlog 就当 0"
    assert c["total"] == 2
    assert c["percent"] == 50.0


def test_fast_compile_main_writes_backlog_at_start_and_after_run(monkeypatch):
    import fast_compile as fc

    state = {"compiled": [], "failed": [], "failed_attempts": {}}
    saved = []

    def fake_save(s):
        saved.append({k: (list(v) if isinstance(v, list) else dict(v)
                          if isinstance(v, dict) else v) for k, v in s.items()})

    class DummyLock:
        def acquire(self):
            return self

        def release(self):
            pass

    monkeypatch.setattr(fc.nw, "load_state", lambda: state)
    monkeypatch.setattr(fc.nw, "save_state", fake_save)
    monkeypatch.setattr(fc.wc, "load_graph", lambda: {"nodes": {}, "edges": []})
    monkeypatch.setattr(fc.wc, "save_graph", lambda graph: None)
    monkeypatch.setattr(fc, "log", lambda *a, **k: None)
    monkeypatch.setattr(fc, "candidates", lambda st: [
        p for p in ("a.pdf", "b.pdf") if p not in (st.get("compiled") or [])])
    monkeypatch.setattr(fc, "extract", lambda p: (
        p, os.path.basename(p), "正文内容", {"entities": [], "concepts": [], "relations": []}))
    monkeypatch.setattr(fc, "apply_one", lambda graph, p, name, content, data: (0, 0, 0))
    monkeypatch.setattr(fc.ru, "FileLock", lambda *a, **k: DummyLock())
    monkeypatch.setattr(sys, "argv", ["fast_compile.py", "1", "45"])

    fc.main()

    assert state["compiled"] == ["a.pdf"]
    assert state["backlog"] == 1, "跑完 1 篇后还应有 1 篇剩余候选"
    assert any(s.get("backlog") == 2 for s in saved), "开始时应先写一次总候选数 2"
