"""T1-2：存量技能元数据归一、旧嵌套兼容与索引重建口径。"""

from __future__ import annotations

import json

from langbot.pkg.product.skill_metadata import (
    build_skill_meta_row,
    normalize_kind,
    normalize_skill_metadata,
)


def test_top_level_wins_and_legacy_nested_fields_are_readable() -> None:
    meta = {
        'name': 'legacy-skill',
        'display_name': '旧格式技能',
        'description': '用于验证旧格式（触发词：甲、乙）',
        'kind': 'interview',
        'license': 'MIT',
        'metadata': {
            'kb.kind': 'delivery',
            'kb.summary': '顶层优先，但缺项可读旧嵌套',
            'kb.triggers': '甲，乙、丙;丁。',
            'kb.task': 'review',
            'kb.domain': '写作,任务',
            'kb.requires_tools': 'doc_check,web_search',
            'kb.legacy_id': '旧名字',
            'kb.source': 'builtin',
        },
    }
    record = normalize_skill_metadata(meta)
    assert record['name'] == 'legacy-skill'
    assert record['display_name'] == '旧格式技能'
    assert record['kind'] == 'task'
    assert record['kind_raw'] == 'interview'
    assert record['summary'] == '顶层优先，但缺项可读旧嵌套'
    assert record['triggers'] == ['甲', '乙', '丙', '丁']
    assert record['task'] == 'review'
    assert record['domain'] == '写作,任务'
    assert record['requires_tools'] == ['doc_check', 'web_search']
    assert record['legacy_id'] == '旧名字'
    assert record['source'] == 'builtin'
    assert record['license'] == 'MIT'


def test_nested_kb_mapping_form_and_user_license_is_not_invented() -> None:
    meta = {
        'name': 'user-skill',
        'description': '用户技能',
        'metadata': {
            'kb': {
                'kind': 'delivery',
                'triggers': ['甲', '乙'],
                'source': 'user',
            }
        },
    }
    record = normalize_skill_metadata(meta)
    assert record['kind'] == 'task'
    assert record['kind_raw'] == 'delivery'
    assert record['triggers'] == ['甲', '乙']
    assert record['source'] == 'user'
    assert record['license'] == ''
    assert record['display_name'] == 'user-skill'


def test_unknown_kind_is_legacy_and_description_triggers_fallback() -> None:
    kind, raw = normalize_kind('custom-kind')
    assert (kind, raw) == ('legacy', 'custom-kind')
    assert normalize_kind('office') == ('writing', 'office')
    record = normalize_skill_metadata(
        {
            'name': 'fallback',
            'summary': '一句摘要',
            'description': '一句摘要（触发词：甲、乙。）',
            'kind': 'any',
        }
    )
    assert record['kind'] == 'legacy'
    assert record['kind_raw'] == 'any'
    assert record['triggers'] == ['甲', '乙']
    assert record['summary'] == '一句摘要'


def test_excludes_survives_normalization_and_meta_index() -> None:
    record = normalize_skill_metadata(
        {
            'name': 'alpha', 'description': '带互斥声明的技能', 'kind': 'writing',
            'excludes': 'task-beta，domain-x',
        },
        default_source='user',
    )
    assert record['excludes'] == ['task-beta', 'domain-x']
    row = build_skill_meta_row(record, revision='r1')
    assert json.loads(row['meta_json'])['excludes'] == 'task-beta,domain-x'


def test_build_skill_meta_row_matches_legacy_index_shape() -> None:
    nested = {
        'kb.kind': 'task',
        'kb.summary': '旧格式摘要',
        'kb.triggers': '甲,乙',
        'kb.task': 'review',
        'kb.domain': '写作,任务',
        'kb.doctype': '',
        'kb.version': '1.0.0',
        'kb.source': 'builtin',
    }
    meta = {
        'name': 'legacy-skill',
        'display_name': '旧格式技能',
        'description': '用于验证回写（触发词：甲、乙）',
        'metadata': nested,
    }
    revision = 'sha256:' + 'a' * 64
    row = build_skill_meta_row(meta, revision=revision)
    assert row['name'] == 'legacy-skill'
    assert row['revision'] == revision
    assert row['digest'] == revision
    assert row['kind'] == 'task'
    assert row['task'] == 'review'
    assert row['domain'] == '写作,任务'
    assert json.loads(row['triggers_json']) == ['甲', '乙']
    assert json.loads(row['meta_json']) == {key[3:]: value for key, value in nested.items()}
