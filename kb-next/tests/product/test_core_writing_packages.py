"""T5-3：核心文种与领域包都有样例，样例与包声明一致。"""

from __future__ import annotations

import json
from pathlib import Path

from langbot.pkg.product.skills import builtin_skill_specs

REPO_ROOT = Path(__file__).resolve().parents[2]
SEED_ROOT = REPO_ROOT / 'builtin' / 'skills'

CORE_WRITING = {
    'biaoshu', 'fangan', 'gongwen', 'guifan', 'jishu-wendang',
    'lunwen', 'zhaobiao', 'zhidu', 'xiaoshuo', 'shige',
}
CORE_DOMAINS = {
    'computer-expert', 'ehs-expert', 'legal-finance-expert',
    'power-expert', 'engineering-expert',
}
NAMED_GENRES = {'lunwen', 'guifan', 'jishu-wendang', 'xiaoshuo', 'shige'}


def _specs() -> dict[str, dict]:
    return {spec['name']: spec for spec in builtin_skill_specs()}


def test_named_core_genres_exist_and_keep_ids() -> None:
    specs = _specs()
    assert NAMED_GENRES <= set(specs)
    for name in NAMED_GENRES:
        assert specs[name]['kind'] == 'writing'
        assert specs[name]['tests'] == 'tests'
        assert specs[name]['source'] == 'builtin'
        assert specs[name]['license'] == 'MIT'
        assert (SEED_ROOT / name / 'tests' / 'samples.json').is_file()


def test_core_writing_and_domain_packages_have_valid_samples() -> None:
    specs = _specs()
    for name in sorted(CORE_WRITING | CORE_DOMAINS):
        spec = specs[name]
        assert spec['source'] == 'builtin', name
        assert spec['tests'] == 'tests', name
        sample_path = SEED_ROOT / name / 'tests' / 'samples.json'
        data = json.loads(sample_path.read_text(encoding='utf-8'))
        samples = data['samples']
        assert len(samples) >= 2, name
        for sample in samples:
            assert sample['input'].strip(), name
            expected = sample['expected']
            assert expected['kind'] == spec['kind'], name
            if spec['kind'] == 'writing':
                assert expected['doctype'] == spec['doctype'], name
                assert expected['task'] in spec['task'].split(','), name
                assert expected['trigger'] in spec['triggers'], name
                assert expected['trigger'] in sample['input'], (name, sample)
            else:
                assert expected['task'] == spec['task'].split(','), name
                assert expected['roles'] == spec['roles'], name
                assert expected['review_profile'] == spec['review_profile'], name
                assert expected['requires_tools'] == spec['requires_tools'], name
        if 'package' in data:
            assert data['package'] == name, name
        assert data['kind'] == spec['kind'], name


def test_new_domain_packages_have_review_checklists_and_registration() -> None:
    specs = _specs()
    for name in ('power-expert', 'engineering-expert'):
        spec = specs[name]
        assert spec['kind'] == 'domain'
        assert spec['kind_raw'] == 'domain'
        assert spec['review_profile'] in {'power-energy', 'engineering'}
        assert spec['requires_tools'] == ['kb_search', 'web_search']
        assert (SEED_ROOT / name / 'references' / 'checklist.md').is_file()


def test_new_packages_have_no_legacy_metadata_block() -> None:
    for name in ('xiaoshuo', 'shige', 'power-expert', 'engineering-expert'):
        text = (SEED_ROOT / name / 'SKILL.md').read_text(encoding='utf-8')
        head = text.split('---', 2)[1]
        assert '\nmetadata:' not in '\n' + head, name
