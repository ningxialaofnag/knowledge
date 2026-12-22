"""A-12：kb_core 自带 compact_db，索引碎片可合并，optimize() 不再恒失败。"""

from __future__ import annotations

import lancedb

from kb_core import config, wiki_engine
from kb_core.tools import compact_db


def _mk_table(tmp_path, monkeypatch):
    db_dir = tmp_path / "lancedb"
    monkeypatch.setattr(config, "KB_DB_DIR", str(db_dir))
    monkeypatch.setattr(config, "KB_DATA_ROOT", str(tmp_path))
    monkeypatch.setattr(wiki_engine, "WRITE_LOCK", str(tmp_path / ".write.lock"))
    if hasattr(wiki_engine._local, "db"):
        delattr(wiki_engine._local, "db")
    db = lancedb.connect(str(db_dir))
    rows = [{"id": "a", "text": "x", "vector": [0.1, 0.2]}]
    db.create_table(wiki_engine.table_name(), data=rows)
    tbl = db.open_table(wiki_engine.table_name())
    for i in range(4):
        tbl.add([{"id": f"b{i}", "text": "y", "vector": [0.3, 0.4]}])
    return tbl


def test_compact_db_module_importable_and_optimize_reports_ok(tmp_path, monkeypatch):
    tbl = _mk_table(tmp_path, monkeypatch)
    before_rows = tbl.count_rows()
    before = compact_db.measure()
    assert before["files"] > 1, before

    result = wiki_engine.optimize()
    assert result["ok"] is True, result
    assert result["chunks"] == before_rows

    after = compact_db.measure()
    assert after["files"] < before["files"], (before, after)
    assert wiki_engine.get_db().open_table(wiki_engine.table_name()).count_rows() == before_rows
