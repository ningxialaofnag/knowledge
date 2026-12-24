#!/usr/bin/env python3
"""T1-3：把存量 4 任务包 + 3 领域包整理成可随 2.0 发布的顶层字段种子。

只读取当前 ``kbx_skill_meta`` 指向的安装快照，复制正文/附件并补：
- 顶层规范字段（去掉旧 ``metadata.kb.*`` 壳，正文里的字段名同步为顶层名）；
- 领域包的角色子集/门禁说明与样例目录；任务包已有角色/门禁/样例保持原样；
- 不改任何已有 ``kbx_*`` 表、不改生产安装仓库、不改 13 个旧种子。
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import sys
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[5]
KB_NEXT = ROOT / 'kb-next'
sys.path.insert(0, str(KB_NEXT / 'src'))

from langbot.pkg.product.skill_metadata import normalize_skill_metadata  # noqa: E402


TARGETS = {
    'writing-task': 'task',
    'revise-task': 'task',
    'review-task': 'task',
    'polish-task': 'task',
    'ehs-expert': 'domain',
    'computer-expert': 'domain',
    'legal-finance-expert': 'domain',
}

TOP_LEVEL_ORDER = [
    'name',
    'display_name',
    'description',
    'kind',
    'summary',
    'triggers',
    'task',
    'domain',
    'doctype',
    'roles',
    'primary',
    'compatible_with',
    'requires_tools',
    'review_profile',
    'deliverable',
    'version',
    'source',
    'license',
    'tests',
    'kb_scope',
    'preferred_sources',
]

DOMAIN_ROLES = ['A2', 'A5', 'A6', 'A7']

DOMAIN_SECTIONS = {
    'ehs-expert': (
        '安全环保',
        """## 角色子集与门禁

- 角色子集：A2（规划时补充安全环保要点与检索方向）、A5（结构/合规项）、A6（事实、法规、监测数据）、A7（按专业规范修订）；不新增角色，不替代 A1–A8 主流程。
- 门禁：
  1. 法规、标准与条款必须给名称、条款/标准号、版本/生效日期与适用范围；无法核实原文时只列“待核实”，不得编造依据。
  2. 风险、责任岗位、时限、监测方法、验收条件与数据出处必须可核查；无来源的专业判断不得写成事实。
  3. 领域包只增加专业要点与检查项，不改角色定义、主链路和既有门禁；用户只要求审校时不自动改稿。
""",
        [
            {
                'input': '写一份化工企业突发环境事件应急预案，重点写风险分级、响应流程和演练要求。',
                'expected': {
                    'kind': 'domain',
                    'task': ['write', 'revise', 'review'],
                    'roles': DOMAIN_ROLES,
                    'review_profile': 'ehs',
                    'requires_tools': ['kb_search', 'web_search'],
                },
            },
            {
                'input': '审校这份安全环保整改报告，核对引用依据、责任岗位和整改时限。',
                'expected': {
                    'kind': 'domain',
                    'task': ['write', 'revise', 'review'],
                    'roles': DOMAIN_ROLES,
                    'review_profile': 'ehs',
                    'requires_tools': ['kb_search', 'web_search'],
                },
            },
        ],
    ),
    'computer-expert': (
        '计算机',
        """## 角色子集与门禁

- 角色子集：A2（规划时补充术语、方法与实验要点）、A5（结构与方法完整性）、A6（事实、数据、引用）、A7（术语与技术表达）；不新增角色，不替代 A1–A8 主流程。
- 门禁：
  1. 算法/方法须写输入输出、假设、复杂度与适用边界；实验须有基线、数据来源、环境参数、指标与统计口径，达到可复现。
  2. 技术参数须有单位、测试条件、来源与版本；接口/代码表述以仓库或文档为准，不凭记忆写 API。
  3. 引用版本、图表编号、术语与结论边界前后一致；缺少证据只列待核实，不越界推广。
  4. 领域包只增加专业要点与检查项，不改角色定义、主链路和既有门禁；用户只要求审校时不自动改稿。
""",
        [
            {
                'input': '写一篇工业互联网安全方向的论文，核对算法描述、实验设计和技术参数引用。',
                'expected': {
                    'kind': 'domain',
                    'task': ['write', 'revise', 'review'],
                    'roles': DOMAIN_ROLES,
                    'review_profile': 'computer',
                    'requires_tools': ['kb_search', 'web_search'],
                },
            },
            {
                'input': '审校这份软件架构技术规范，检查接口契约、依赖版本和引用。',
                'expected': {
                    'kind': 'domain',
                    'task': ['write', 'revise', 'review'],
                    'roles': DOMAIN_ROLES,
                    'review_profile': 'computer',
                    'requires_tools': ['kb_search', 'web_search'],
                },
            },
        ],
    ),
    'legal-finance-expert': (
        '法律财务',
        """## 角色子集与门禁

- 角色子集：A2（规划时补充法律与财务要点）、A5（结构/合规项）、A6（法规、金额、税务与日期）、A7（按专业规范修订）；不新增角色，不替代 A1–A8 主流程，不提供正式法律意见或税务鉴证。
- 门禁：
  1. 法规须给名称、条款、版本/生效日期、适用主体与地域；无法核实只列“待核实”，不得编造依据。
  2. 金额、税率、期间、发票类型、结算与验收条件一致，单位明确；合同权利义务、违约责任与争议解决可执行。
  3. 事实与法律/财务判断分开；风险与待核实项单列，并标明需要专业人士确认的边界。
  4. 领域包只增加专业要点与检查项，不改角色定义、主链路和既有门禁；用户只要求审校时不自动改稿。
""",
        [
            {
                'input': '起草一份设备采购合同，重点核对付款、验收、违约责任和争议解决。',
                'expected': {
                    'kind': 'domain',
                    'task': ['write', 'revise', 'review'],
                    'roles': DOMAIN_ROLES,
                    'review_profile': 'legal-finance',
                    'requires_tools': ['kb_search', 'web_search'],
                },
            },
            {
                'input': '审校这份年度预算说明，检查口径、金额、税率、审批链和票据依据。',
                'expected': {
                    'kind': 'domain',
                    'task': ['write', 'revise', 'review'],
                    'roles': DOMAIN_ROLES,
                    'review_profile': 'legal-finance',
                    'requires_tools': ['kb_search', 'web_search'],
                },
            },
        ],
    ),
}

BODY_FIELD_RENAMES = {
    '`kb.deliverable`': '`deliverable`',
    '`kb.kb_scope`': '`kb_scope`',
    '`kb.preferred_sources`': '`preferred_sources`',
    '`kb.review_profile`': '`review_profile`',
    '`kb.review_profile: ': '`review_profile: ',
}


def _parse(text: str) -> tuple[dict, str]:
    match = re.match(r'^---\s*\n(.*?)\n---\s*\n', text, re.S)
    if not match:
        raise SystemExit('SKILL.md 缺少 frontmatter')
    meta = yaml.safe_load(match.group(1)) or {}
    if not isinstance(meta, dict):
        raise SystemExit('SKILL.md frontmatter 不是映射')
    return meta, text[match.end():]


def _build_meta(meta: dict, *, kind: str) -> dict:
    normalized = normalize_skill_metadata(meta, default_source='builtin')
    merged = {
        'name': normalized['name'],
        'display_name': normalized['display_name'],
        'description': normalized['description'],
        'kind': normalized['kind'],
        'summary': normalized['summary'],
        'triggers': normalized['triggers'],
        'task': normalized['task'],
        'domain': normalized['domain'],
        'doctype': normalized['doctype'],
        'roles': normalized['roles'],
        'primary': normalized['primary'],
        'compatible_with': normalized['compatible_with'],
        'requires_tools': normalized['requires_tools'],
        'review_profile': normalized['review_profile'],
        'deliverable': normalized['deliverable'],
        'version': normalized['version'],
        'source': normalized['source'],
        'license': normalized['license'],
        'tests': normalized['tests'],
        'kb_scope': normalized['kb_scope'],
        'preferred_sources': normalized['preferred_sources'],
    }
    if kind == 'domain':
        merged['roles'] = DOMAIN_ROLES
        merged['tests'] = 'tests'
    # 新包只写顶层字段；空值不落盘，避免制造“看似有值”的字段。
    result = {}
    for key in TOP_LEVEL_ORDER:
        value = merged.get(key)
        if value in (None, '', []):
            continue
        result[key] = value
    return result


def _current_package(connection: sqlite3.Connection, name: str) -> Path:
    row = connection.execute(
        'SELECT revision FROM kbx_skill_meta WHERE name = ? ORDER BY updated_at DESC LIMIT 1',
        (name,),
    ).fetchone()
    if not row or not row[0]:
        raise SystemExit(f'存量元数据里没有 {name}')
    revision = str(row[0]).split(':', 1)[-1]
    store = (
        ROOT
        / 'data/product/skills/tenants/ws-d12e97035f893a7496304b83/.langbot-skill-store/revisions'
    )
    package = store / revision / 'package'
    if not (package / 'SKILL.md').is_file():
        raise SystemExit(f'{name} 的当前安装快照不存在：{package}')
    return package


def main() -> None:
    connection = sqlite3.connect(f'file:{ROOT / "data/product/langbot.db"}?mode=ro', uri=True)
    out_root = KB_NEXT / 'builtin' / 'skills'
    for name, kind in TARGETS.items():
        source = _current_package(connection, name)
        meta, body = _parse((source / 'SKILL.md').read_text(encoding='utf-8'))
        old_name = str(meta.get('name') or '')
        if old_name != name:
            raise SystemExit(f'包名不一致：{old_name} != {name}')

        for old, new in BODY_FIELD_RENAMES.items():
            body = body.replace(old, new)
        body = body.rstrip() + '\n'

        destination = out_root / name
        destination.mkdir(parents=True, exist_ok=True)
        for child in source.iterdir():
            if child.name == 'SKILL.md':
                continue
            target = destination / child.name
            if child.is_dir():
                shutil.copytree(child, target, dirs_exist_ok=True)
            else:
                shutil.copy2(child, target)
        if kind == 'domain':
            _label, section, samples = DOMAIN_SECTIONS[name]
            if '## 角色子集与门禁' not in body:
                body = body.replace('\n## 检索范围\n', '\n' + section + '\n## 检索范围\n', 1)
            if '## 样例' not in body:
                body = body + '\n## 样例\n\n见 `tests/samples.json`。\n'
            tests_dir = destination / 'tests'
            tests_dir.mkdir(parents=True, exist_ok=True)
            (tests_dir / 'samples.json').write_text(
                json.dumps(
                    {'kind': 'domain', 'samples': samples},
                    ensure_ascii=False,
                    indent=2,
                )
                + '\n',
                encoding='utf-8',
            )

        frontmatter = yaml.safe_dump(
            _build_meta(meta, kind=kind),
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
            width=1000,
        )
        (destination / 'SKILL.md').write_text(
            f'---\n{frontmatter}---\n\n{body}',
            encoding='utf-8',
        )
        print(f'built {name} ({kind}) -> {destination.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
