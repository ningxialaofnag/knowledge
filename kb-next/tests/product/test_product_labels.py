"""产品界面中文标签覆盖：英文内部 ID 保留，展示名必须有中文。"""

from __future__ import annotations

from langbot.pkg.product.labels import (
    CASE_STATUS_LABELS,
    DELIVERABLE_LABELS,
    FAILURE_STAGE_LABELS,
    PREP_ROLE_LABELS,
    ROLE_GROUP_LABELS,
    ROLE_LABELS,
    RUN_STATUS_LABELS,
    SKILL_KIND_LABELS,
    SKILL_SOURCE_LABELS,
    TOOL_LABELS,
)
from langbot.pkg.product.skills import builtin_skill_specs
from langbot.pkg.product.webchat import ProductWebChatService
from langbot.pkg.product.writing import ROLE_ALLOWED_TOOLS, ROLE_TOOL_NAMES
from langbot.pkg.product.writing import ROLE_LABELS as WRITING_ROLE_LABELS
from langbot.pkg.product.writing_pipeline import DELIVERABLE_LABELS as PIPELINE_DELIVERABLES
from langbot.pkg.product.writing_pipeline import ROLE_LABELS as PIPELINE_ROLE_LABELS
from langbot.pkg.product.writing_prep import PREP_ALLOWED_TOOLS, PREP_LABELS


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


def test_role_and_status_labels_are_chinese_and_unified() -> None:
    for mapping in (
        ROLE_LABELS, PREP_ROLE_LABELS, RUN_STATUS_LABELS,
        CASE_STATUS_LABELS, FAILURE_STAGE_LABELS, DELIVERABLE_LABELS,
    ):
        assert all(_has_cjk(value) for value in mapping.values()), mapping
    assert set(ROLE_LABELS) == set(WRITING_ROLE_LABELS)
    assert {**ROLE_LABELS, **PREP_ROLE_LABELS} == PIPELINE_ROLE_LABELS
    assert PREP_ROLE_LABELS == PREP_LABELS
    assert DELIVERABLE_LABELS == PIPELINE_DELIVERABLES


def test_builtin_skill_and_catalog_display_names_are_chinese() -> None:
    specs = {spec['name']: spec for spec in builtin_skill_specs()}
    assert specs['grilling']['display_name'] == '写作需求访谈'
    # 英文名只在匹配触发词里保留，展示名必须含中文。
    assert all(_has_cjk(spec['display_name']) for spec in specs.values())
