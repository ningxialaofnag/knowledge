#!/usr/bin/env python3
"""T1-3 只读核对：7 个核心种子包的字段、角色/门禁、样例、预算与冲突。"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / 'kb-next' / 'src'))

from langbot.pkg.product.skills import builtin_skill_specs  # noqa: E402


SEED_ROOT = ROOT / 'kb-next' / 'builtin' / 'skills'
TASKS = {
    'writing-task': 'write',
    'revise-task': 'revise',
    'review-task': 'review',
    'polish-task': 'polish',
}
DOMAINS = {
    'ehs-expert': 'ehs',
    'computer-expert': 'computer',
    'legal-finance-expert': 'legal-finance',
}
CORE = {*TASKS, *DOMAINS}
LEGACY_13 = {
    'biaoshu', 'capital-21c', 'excel', 'fangan', 'gongwen', 'grilling', 'guifan',
    'jiancha', 'jishu-wendang', 'lunwen', 'ppt', 'zhaobiao', 'zhidu',
}


def _frontmatter(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding='utf-8')
    match = re.match(r'^---\s*\n(.*?)\n---\s*\n', text, re.S)
    if not match:
        raise SystemExit(f'缺 frontmatter: {path}')
    return yaml.safe_load(match.group(1)) or {}, text[match.end():]


def main() -> None:
    specs = builtin_skill_specs()
    spec_by_id = {spec['name']: spec for spec in specs}
    ids = [spec['name'] for spec in specs]
    displays = [spec['display_name'] for spec in specs]
    triggers = [trigger for spec in specs for trigger in spec['triggers']]

    print('== 种子集合 ==')
    print(f'seed_total={len(specs)} legacy_13={len(LEGACY_13)} core_7={len(CORE)}')
    print(f'legacy_present={len(LEGACY_13 & set(ids))}/13 core_present={len(CORE & set(ids))}/7')
    print(f'duplicate_ids={len(ids) - len(set(ids))}')
    print(f'duplicate_display_names={len(displays) - len(set(displays))}')
    print(f'duplicate_triggers={len(triggers) - len(set(triggers))}')

    print('\n== 核心包字段与样例 ==')
    for name in sorted(CORE):
        package = SEED_ROOT / name
        meta, body = _frontmatter(package / 'SKILL.md')
        spec = spec_by_id[name]
        samples = json.loads((package / 'tests' / 'samples.json').read_text(encoding='utf-8'))
        total_bytes = sum(path.stat().st_size for path in package.rglob('*') if path.is_file())
        required = all(
            [
                spec['name'],
                spec['display_name'],
                spec['description'],
                spec['summary'],
                spec['license'],
                spec['source'],
                spec['version'],
            ]
        )
        print(
            f'{name}: kind={spec["kind"]} roles={",".join(spec["roles"])} '
            f'fields_required={required} '
            f'tests={spec["tests"]} samples={len(samples["samples"])} '
            f'body_chars={len(body)} package_bytes={total_bytes}'
        )
        assert 'metadata' not in meta, name
        assert spec['license'] == 'MIT'
        assert spec['source'] == 'builtin'
        assert spec['tests'] == 'tests'
        assert len(samples['samples']) == 2
        assert '## 角色子集' in body
        assert '门禁：' in body or '## 门禁' in body
        assert '## 样例' in body
        assert 'tests/samples.json' in body
        assert '`kb.' not in body
        assert total_bytes <= 32 * 1024 * 1024
        if name in TASKS:
            assert meta['kind'] == 'task'
            assert meta['task'] == TASKS[name]
            assert meta['roles']
            assert '## 门禁' in body
        else:
            assert meta['kind'] == 'domain'
            assert meta['review_profile'] == DOMAINS[name]
            assert meta['roles'] == ['A2', 'A5', 'A6', 'A7']
            assert '门禁：' in body
            assert (package / 'references' / 'checklist.md').is_file()

    assert len(ids) == 20
    assert len(set(ids)) == 20
    assert len(set(displays)) == 20
    assert len(triggers) == len(set(triggers))
    assert len(LEGACY_13 & set(ids)) == 13
    assert len(CORE & set(ids)) == 7
    print('\nPASS: 7 个核心种子字段/角色/门禁/样例齐全，20 个种子无 id/显示名/触发词冲突')


if __name__ == '__main__':
    main()
