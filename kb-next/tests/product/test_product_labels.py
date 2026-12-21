"""产品界面中文标签覆盖：英文内部 ID 保留，展示名必须有中文。"""

from __future__ import annotations

from langbot.pkg.product.labels import (
    ROLE_GROUP_LABELS,
    SKILL_KIND_LABELS,
    SKILL_SOURCE_LABELS,
    TOOL_LABELS,
)
from langbot.pkg.product.webchat import ProductWebChatService
from langbot.pkg.product.writing import ROLE_ALLOWED_TOOLS, ROLE_TOOL_NAMES
from langbot.pkg.product.writing_prep import PREP_ALLOWED_TOOLS


def _has_cjk(value: str) -> bool:
    return any('\u4e00' <= ch <= '\u9fff' for ch in str(value or ''))


def test_all_role_and_chat_tools_have_chinese_labels() -> None:
    names = set(ROLE_TOOL_NAMES) | set(ROLE_ALLOWED_TOOLS) | set(ProductWebChatService._default_chat_tools())
    for allowed in PREP_ALLOWED_TOOLS.values():
        names.update(allowed)
    missing = sorted(name for name in names if name not in TOOL_LABELS)
    assert not missing, missing
    assert all(_has_cjk(TOOL_LABELS[name]) for name in names)


def test_role_groups_and_skill_metadata_are_chinese() -> None:
    assert all(_has_cjk(value) for value in ROLE_GROUP_LABELS.values())
    assert all(_has_cjk(value) for value in SKILL_SOURCE_LABELS.values())
    assert all(_has_cjk(value) for value in SKILL_KIND_LABELS.values())
