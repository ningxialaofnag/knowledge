"""S-642：同内容重复文件被入库守卫跳过，不应永远算「待处理」。

生产 2.0.43 实测 pending=2：4-成交通知书.pdf 与 合同…(2).docx 的 SHA-256
分别与已入库的 成交通知书.pdf / 合同….docx 完全相同（bulk_ingest 日志 [dup]）。
旧 insights.inventory 只看 rel 是否在向量来源里，把这两篇一直当 pending。
修法：对 pending 文件用 content_guard 找同大小同 SHA 的已入库文件，找到就标
completed 并写「同内容已入库」，不重复索引、不移动文件。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_inventory_marks_exact_duplicate_pending_as_completed(tmp_path, monkeypatch):
    import config
    import docroots
    import insights
    import wiki_engine

    body = "这是同一份合同的正文，用来证明内容完全一致。" * 8
    other = "另一份不同的正文。" * 16
    (tmp_path / "contract.docx").write_text(body, encoding="utf-8")
    (tmp_path / "contract (2).docx").write_text(body, encoding="utf-8")
    (tmp_path / "different.docx").write_text(other, encoding="utf-8")

    monkeypatch.setattr(config, "WORKDOCS_DIR", str(tmp_path))
    monkeypatch.setattr(docroots, "abs_of", lambda rel: str(tmp_path / rel))
    monkeypatch.setattr(docroots, "rel_of", lambda p: Path(p).name)

    docs = [
        {"path": "contract.docx", "name": "contract.docx", "ext": "docx",
         "type": "DOCX", "domain": "", "folder": "", "size": len(body.encode("utf-8")),
         "size_text": "", "mtime": 0.0},
        {"path": "contract (2).docx", "name": "contract (2).docx", "ext": "docx",
         "type": "DOCX", "domain": "", "folder": "", "size": len(body.encode("utf-8")),
         "size_text": "", "mtime": 0.0},
        {"path": "different.docx", "name": "different.docx", "ext": "docx",
         "type": "DOCX", "domain": "", "folder": "", "size": len(other.encode("utf-8")),
         "size_text": "", "mtime": 0.0},
    ]
    monkeypatch.setattr(insights, "_scan_workdocs", lambda: docs)
    monkeypatch.setattr(insights, "_load_states", lambda: (set(), set(), {}, {}))
    monkeypatch.setattr(insights, "load_kpages", lambda force=False: [])
    monkeypatch.setattr(wiki_engine, "all_sources", lambda: ["contract.docx"])
    insights._cache.update({"ts": 0.0, "data": None})

    inv = insights.inventory(force=True)
    by_path = {d["path"]: d for d in inv["docs"]}

    dup = by_path["contract (2).docx"]
    assert dup["status"] == "completed", "同内容已入库的重复件不应永远待处理"
    assert dup["duplicate_of"] == "contract.docx"
    assert "同内容已入库" in dup["status_note"]
    assert by_path["different.docx"]["status"] == "pending"
    assert inv["counts"]["pending"] == 1
    assert inv["counts"]["completed"] == 2
