#!/usr/bin/env python3
"""T1-2：把存量技能的有效元数据补到 13 个种子 SKILL.md 的顶层。

只补顶层缺失字段，不覆盖已有 id/显示名/触发词/别名/kind/正文；
存量安装仓库不写入（只读采样）。生成顺序确定，可重复运行。
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from langbot_plugin.skill_store import SkillStore

from langbot.pkg.product.skill_metadata import normalize_skill_metadata


ROOT = Path('/vol2/@appdata/trim.knowledgehub/rag-stack')
WORKSPACE = 'ws-d12e97035f893a7496304b83'
FIELDS = (
    'license',
    'task',
    'domain',
    'doctype',
    'deliverable',
    'version',
    'roles',
    'primary',
    'compatible_with',
    'aliases',
    'requires_tools',
    'review_profile',
    'kb_scope',
    'preferred_sources',
)
FM_RE = re.compile(r'^---\s*\n(.*?)\n---[ \t]*\n', re.S)


def rendered(key: str, value: object) -> str:
    return yaml.safe_dump(
        {key: value}, allow_unicode=True, sort_keys=False, width=1000
    ).strip()


def main() -> None:
    store = SkillStore(ROOT / 'data/product/skills').scoped(WORKSPACE)
    active = {skill['name']: normalize_skill_metadata(skill) for skill in store.list_skills()}
    changed: list[str] = []
    for root in (ROOT / 'kb-next/builtin/skills', ROOT / 'kb-next/builtin/user_skills'):
        for path in sorted(root.glob('*/SKILL.md')):
            text = path.read_text(encoding='utf-8')
            match = FM_RE.match(text)
            if not match:
                raise SystemExit(f'缺少 frontmatter：{path}')
            meta = yaml.safe_load(match.group(1)) or {}
            name = str(meta.get('name') or '')
            current = active.get(name)
            if current is None:
                # 新增种子不在存量仓库时，跳过并让后续任务处理。
                continue
            additions = []
            for key in FIELDS:
                value = current.get(key)
                if value in (None, '', []) or key in meta:
                    continue
                additions.append(rendered(key, value))
            if not additions:
                continue
            front = match.group(1).rstrip() + '\n' + '\n'.join(additions)
            path.write_text(
                '---\n' + front + '\n---\n' + text[match.end():],
                encoding='utf-8',
            )
            changed.append(name)
    print('changed seeds:', len(changed))
    for name in changed:
        print('-', name)


if __name__ == '__main__':
    main()
