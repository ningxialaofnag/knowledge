"""写作素材路由的公开稳定名（实现见 router.py）。"""
from __future__ import annotations

from kb_core.writing.router import (  # noqa: F401
    LIB_INTERNAL,
    LIB_LIT,
    LIB_STD,
    MIN_EXT_SCORE,
    STD_NO_RE,
    detect_conflicts,
    route,
    std_nos,
)

__all__ = [
    "LIB_INTERNAL", "LIB_LIT", "LIB_STD", "MIN_EXT_SCORE", "STD_NO_RE",
    "detect_conflicts", "route", "std_nos",
]
