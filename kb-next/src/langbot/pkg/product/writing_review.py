"""T3-5：审校清单与领域包接入。

本模块只做确定性的清单拼装和检索范围提取，不改写作角色、门禁或主链路：

- 文体包（kind=writing）的 ``自检清单 / 检查清单 / 审校清单`` 章节作为基线；
- 领域包（kind=domain）的 ``references/checklist.md`` 作为专业项，没有附件
  时退回领域包正文里的检查清单；
- 清单项按“结构/文风”和“事实/数字/引用”拆分给 A5/A6，一条只归一个角色，
  保证两位审校官不重复看同一问题；
- 没有领域包或领域清单时只保留文体包基线；没有文体包时退回内置基线；
- 领域包的 ``kb_scope`` / ``preferred_sources`` 供 A3 证据资料官检索和给来源，
  内部知识库优先的既有规则不改变。
"""

from __future__ import annotations

import re
from typing import Any

CHECKBOX_RE = re.compile(r'^\s*[-*]\s+\[[ xX]\]\s+(.+?)\s*$')
HEADING_RE = re.compile(r'^(#{1,6})\s+(.+?)\s*$')
CHECKLIST_TITLE_HINTS = ('自检清单', '检查清单', '审校清单', '校对清单')

A5_RULE = (
    '只核对结构、逻辑、完整性、受众、语体与格式；事实、数字、引用、法规由 A6 负责，'
    '本清单只列结构类问题。'
)
A6_RULE = (
    '只核对事实、数字、日期、名称、标准号、引用与来源；结构与文风由 A5 负责，'
    '本清单只列事实类问题。证据台账或素材中查不到依据的内容，必须标「待核实」，'
    '不得当作已核实事实，也不得替作者补造来源。'
)

# 无文体包 / 文体包清单为空时的现有审校基线，保持原先 A5/A6 的分工。
DEFAULT_BASELINE = (
    '章节、标题与顺序符合方案和文种要求，必写项齐全',
    '结构清楚，段落不重复，同一事项不拆分、不重复要求',
    '文风、语体与受众匹配，没有空话套话或 Markdown 残留',
    '事实、数字、日期、名称能在证据台账或素材中找到依据',
    '标准号、引用、责任主体与时限完整可核对',
    '无依据内容已标「待核实」，未当作已核实事实',
)

A5_HINTS = (
    '结构', '逻辑', '章节', '标题', '文种', '摘要', '引言', '结论', '段落',
    '顺序', '语体', '文风', '受众', '重复', '格式', '落款', '印章', '签字',
    '盖章', '页码', '目录', '索引', '附件', '附表', '编号', '术语', '表述',
    '用语', '闭环', '定位', '任务', '范围',
)
A6_HINTS = (
    '事实', '数据', '数字', '日期', '名称', '法规', '法律', '标准', '引用',
    '依据', '来源', '证据', '金额', '币种', '税率', '参数', '指标', '实验',
    '对照', '复现', '单位', '条件', '监测', '排放', '公式', '符号', '图表',
    '引文', '参考文献', '版本', '生效', '合规', '报价', '总价', '分项', '单价',
    '统计', '口径', '责任', '时限', '资格', '证明', '条款', '核算', '计算',
)

_SCOPE_PRIORITY = ('用户提供的材料', '知识中枢内部知识库', '公开法规与标准', '其他公开来源')
_INTERNAL_SOURCE_ALIASES = ('知识中枢知识库', '知识中枢内部知识库', '内部知识库')


def _text(value: Any) -> str:
    return str(value or '').strip()


def _selected(route_plan: Any, skill_rows: Any, role: str) -> dict[str, Any] | None:
    rows: list[Any] = []
    if isinstance(route_plan, dict) and isinstance(route_plan.get('skills'), list):
        rows = list(route_plan.get('skills') or [])
    elif isinstance(skill_rows, (list, tuple)):
        rows = list(skill_rows)
    for row in rows:
        if isinstance(row, dict) and _text(row.get('role')) == role:
            return row
    return None


def _record(catalog: Any, row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(catalog, dict) or not isinstance(row, dict):
        return None
    wanted = _text(row.get('id'))
    if not wanted:
        return None
    if wanted in catalog and isinstance(catalog[wanted], dict):
        return catalog[wanted]
    folded = wanted.casefold()
    for name, record in catalog.items():
        if not isinstance(record, dict):
            continue
        values = {
            _text(name).casefold(),
            _text(record.get('id')).casefold(),
            _text(record.get('legacy_id')).casefold(),
        }
        values.update(_text(alias).casefold() for alias in record.get('aliases') or [])
        if folded in values:
            return record
    return None


def _extract_items(body: str) -> list[dict[str, str]]:
    """读取标题含“清单”的章节里的 ``- [ ]`` 项；同时保留小节名用于分派。"""

    lines = str(body or '').splitlines()
    items: list[dict[str, str]] = []
    active = False
    active_level = 0
    section = ''
    for line in lines:
        heading = HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            title = heading.group(2).strip()
            if active and level <= active_level:
                active = False
            if any(hint in title for hint in CHECKLIST_TITLE_HINTS):
                active = True
                active_level = level
                section = title
            elif active:
                section = title
            continue
        if not active:
            continue
        match = CHECKBOX_RE.match(line)
        if match:
            text = match.group(1).strip()
            if text:
                items.append({'text': text, 'section': section})
    return items


def _domain_items(record: dict[str, Any]) -> tuple[list[dict[str, str]], str]:
    contents = record.get('contents') if isinstance(record.get('contents'), dict) else {}
    paths = sorted(
        (
            str(path)
            for path in contents
            if _text(path).replace('\\', '/').lower().endswith('references/checklist.md')
        )
    )
    if paths:
        return _extract_items(str(contents.get(paths[0]) or '')), paths[0]
    return _extract_items(str(record.get('body') or '')), 'SKILL.md'


def _assign_scope(text: str, section: str = '') -> str:
    """把一条清单项只分给 A5 或 A6；显式 A5/A6 标记优先，其次按关键词计分。"""

    label = f'{section} {text}'
    if 'A6' in label:
        return 'a6'
    if 'A5' in label:
        return 'a5'
    a5 = sum(1 for hint in A5_HINTS if hint in label)
    a6 = sum(1 for hint in A6_HINTS if hint in label)
    # 同为结构与事实时先看显式章节；计分相同仍归结构，事实项在 A6 仍由基线补足。
    return 'a6' if a6 > a5 else 'a5'


def _render(a5_items: list[dict[str, str]], a6_items: list[dict[str, str]]) -> tuple[str, str]:
    def lines(items: list[dict[str, str]]) -> list[str]:
        return [f'{index}. [{item["origin"]}] {item["text"]}' for index, item in enumerate(items, 1)]

    a5 = '\n'.join([A5_RULE, *lines(a5_items)])
    a6 = '\n'.join([A6_RULE, *lines(a6_items)])
    return a5, a6


def build_review_checklist(
    route_plan: Any = None,
    *,
    skill_rows: Any = None,
    catalog: Any = None,
) -> dict[str, Any]:
    """拼装 A5/A6 审校清单；缺失领域包时只退回文体包基线。"""

    writing_row = _selected(route_plan, skill_rows, 'writing')
    domain_row = _selected(route_plan, skill_rows, 'domain')
    writing_record = _record(catalog, writing_row)
    domain_record = _record(catalog, domain_row)

    baseline_items: list[dict[str, str]] = []
    baseline_source = 'builtin-default'
    if writing_record:
        baseline_items = _extract_items(str(writing_record.get('body') or ''))
        if baseline_items:
            baseline_source = f'{_text(writing_record.get("id"))}:SKILL.md'
    if not baseline_items:
        baseline_items = [{'text': text, 'section': '内置基线'} for text in DEFAULT_BASELINE]

    professional_items: list[dict[str, str]] = []
    professional_source = ''
    if domain_record:
        professional_items, path = _domain_items(domain_record)
        if professional_items:
            professional_source = f'{_text(domain_record.get("id"))}:{path}'

    collected: list[dict[str, str]] = []
    seen: set[str] = set()
    for origin, items in (
        ('文体基线', baseline_items),
        ('领域专业', professional_items),
    ):
        for item in items:
            text = _text(item.get('text'))
            key = re.sub(r'\s+', '', text).casefold()
            if not text or key in seen:
                continue
            seen.add(key)
            collected.append(
                {
                    'text': text,
                    'section': _text(item.get('section')),
                    'origin': origin,
                    'scope': _assign_scope(text, _text(item.get('section'))),
                }
            )

    a5_items = [item for item in collected if item['scope'] == 'a5']
    a6_items = [item for item in collected if item['scope'] == 'a6']
    # 自定义文体包可能只给结构项；A6 仍至少保留现有事实基线，避免漏审事实。
    if not a6_items:
        a6_items = [
            {
                'text': text,
                'section': '内置基线',
                'origin': '内置基线',
                'scope': 'a6',
            }
            for text in DEFAULT_BASELINE
            if _assign_scope(text) == 'a6'
        ]
    if not a5_items:
        a5_items = [
            {
                'text': text,
                'section': '内置基线',
                'origin': '内置基线',
                'scope': 'a5',
            }
            for text in DEFAULT_BASELINE
            if _assign_scope(text) == 'a5'
        ]

    a5_text, a6_text = _render(a5_items, a6_items)
    return {
        'version': 1,
        'writing': {
            'id': _text((writing_row or {}).get('id') or (writing_record or {}).get('id')),
            'name': _text((writing_row or {}).get('name') or (writing_record or {}).get('name')),
            'package_found': bool(writing_record),
            'checklist_source': baseline_source,
        },
        'domain': {
            'id': _text((domain_row or {}).get('id') or (domain_record or {}).get('id')),
            'name': _text((domain_row or {}).get('name') or (domain_record or {}).get('name')),
            'package_found': bool(domain_record),
            'checklist_source': professional_source,
            'review_profile': _text((domain_record or {}).get('review_profile')),
        },
        'baseline': baseline_items,
        'professional': professional_items,
        'a5_items': a5_items,
        'a6_items': a6_items,
        'a5': a5_text,
        'a6': a6_text,
        'counts': {'baseline': len(baseline_items), 'professional': len(professional_items)},
        'fallback': {
            'writing_package_missing': bool(writing_row) and not bool(writing_record),
            'writing_checklist_missing': bool(writing_record) and baseline_source == 'builtin-default',
            'domain_package_missing': bool(domain_row) and not bool(domain_record),
            'domain_checklist_missing': bool(domain_record) and not professional_items,
            'used_default_baseline': baseline_source == 'builtin-default',
        },
    }


def _split_sources(value: Any) -> list[str]:
    return [item.strip() for item in re.split(r'[,，、;；]', _text(value)) if item.strip()]


def domain_retrieval_scope(route_plan: Any = None, catalog: Any = None) -> dict[str, Any]:
    """返回 A3 的检索范围与来源优先级；无领域包时使用现有内部库优先规则。"""

    row = _selected(route_plan, None, 'domain')
    record = _record(catalog, row)
    kb_scope = _text((row or {}).get('kb_scope') or (record or {}).get('kb_scope'))
    preferred = _text((row or {}).get('preferred_sources') or (record or {}).get('preferred_sources'))
    if not kb_scope:
        kb_scope = '知识中枢内部知识库（未选领域包，按现有默认范围）'
    if not preferred:
        preferred = '知识中枢内部知识库'
    preferred_list = _split_sources(preferred)
    # 内部库优先是固定规则：用户材料 > 内部知识库 > 领域包列出的其他来源。
    priority = ['用户提供的材料', '知识中枢内部知识库']
    for source in preferred_list:
        if source in _INTERNAL_SOURCE_ALIASES:
            continue
        if source not in priority:
            priority.append(source)
    for source in _SCOPE_PRIORITY:
        if source not in priority:
            priority.append(source)
    return {
        'domain_id': _text((row or {}).get('id') or (record or {}).get('id')),
        'domain_name': _text((row or {}).get('name') or (record or {}).get('name')),
        'domain_selected': bool(row),
        'domain_package': bool(record),
        'kb_scope': kb_scope,
        'preferred_sources': preferred,
        'preferred_sources_list': preferred_list,
        'source_priority': priority,
        'internal_first': True,
        'external_only_for_supplement': True,
        'missing_marker': '待核实',
        'instructions': [
            '按 kb_scope 组织检索，不要越过用户提供的材料和知识中枢内部知识库。',
            'preferred_sources 只用来排序；内部知识库查不到时才用外部来源补证。',
            '每条证据保留可定位来源；没有依据的写进 gaps 并标「待核实」，不得补造。',
        ],
    }


__all__ = [
    'A5_RULE',
    'A6_RULE',
    'DEFAULT_BASELINE',
    'build_review_checklist',
    'domain_retrieval_scope',
]
