"""8 套文种模板的读取与 outline（工具实现在 tools/doc_template.py）。"""
from __future__ import annotations

from kb_core.tools.doc_template import (  # noqa: F401
    find_template,
    load_templates,
    outline_text,
)

__all__ = ["find_template", "load_templates", "outline_text"]
