"""素材与成稿库的公开别名（实现见 work_library.py）。"""
from __future__ import annotations

from kb_core.work_library import (  # noqa: F401
    add_material,
    add_output,
    docs,
    forget,
    get,
    is_artifact,
    new_work,
    stats,
    work,
    work_id_of,
)

__all__ = [
    "add_material", "add_output", "docs", "forget", "get", "is_artifact",
    "new_work", "stats", "work", "work_id_of",
]
