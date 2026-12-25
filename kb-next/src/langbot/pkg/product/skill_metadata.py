"""技能元数据归一与索引重建。

读取顺序按《通用技能包兼容规范》SK-04/SK-13：
顶层字段 > 旧 ``metadata.kb.*`` > 缺省。

存量安装仓库仍使用旧嵌套写法，当前读取层把这个差异收在一处；迁移后的
种子和新安装包使用顶层字段。索引重建只把这份归一结果映射回
``kbx_skill_meta`` 的列，不写任何数据。
"""

from __future__ import annotations

import json
import re
from typing import Any

KIND_ALIASES = {
    'office': 'writing',
    'interview': 'task',
    'delivery': 'task',
}
KNOWN_KINDS = {'writing', 'domain', 'task'}
BUILTIN_LICENSE = 'MIT'

_META_STANDARD_FIELDS = (
    'aliases',
    'compatible_with',
    'deliverable',
    'doctype',
    'domain',
    'kind',
    'legacy_id',
    'primary',
    'roles',
    'source',
    'summary',
    'task',
    'tests',
    'triggers',
    'version',
    'license',
    'requires_tools',
    'review_profile',
    'kb_scope',
    'preferred_sources',
    'excludes',
)


def split_metadata_values(value: Any) -> list[str]:
    """把逗号/顿号/分号分隔的字符串或列表拆成去重、去空白的值。"""

    if isinstance(value, (list, tuple, set)):
        items = [str(item) for item in value]
    else:
        items = re.split(r'[,，、;；]', str(value or ''))
    result: list[str] = []
    for item in items:
        text = item.strip().rstrip('。.；;，,、')
        if text and text not in result:
            result.append(text)
    return result


def normalize_kind(value: Any) -> tuple[str, str]:
    """返回 (归一后的 kind, 原值)；未知旧值保留为 legacy，手动可用。"""

    raw = str(value or '').strip()
    low = raw.lower()
    if not low:
        return 'writing', ''
    if low in KNOWN_KINDS:
        return low, raw
    if low in KIND_ALIASES:
        return KIND_ALIASES[low], raw
    return 'legacy', raw


def _legacy_nested_metadata(meta: dict[str, Any]) -> dict[str, Any]:
    """提取旧 ``metadata.kb.*`` 与 ``metadata.kb: {...}`` 两种写法。"""

    nested: dict[str, Any] = {}
    container = meta.get('metadata')
    if not isinstance(container, dict):
        return nested

    def collect(mapping: dict[str, Any]) -> None:
        for key, value in mapping.items():
            if key == 'metadata':
                if isinstance(value, dict):
                    collect(value)
                continue
            if key == 'kb' and isinstance(value, dict):
                for nested_key, nested_value in value.items():
                    nested[nested_key] = nested_value
                continue
            key_text = str(key)
            if key_text.startswith('kb.'):
                nested[key_text[3:]] = value

    collect(container)
    return nested


def normalize_skill_metadata(meta: dict[str, Any] | None, *, default_source: str = 'builtin') -> dict[str, Any]:
    """合并顶层、旧嵌套元数据；所有调用共用同一套读取规则。"""

    source_meta = meta if isinstance(meta, dict) else {}
    nested = _legacy_nested_metadata(source_meta)

    # 兼容 SkillStore 把 frontmatter 整体放进 skill['metadata'] 的形态：
    # 外层 metadata 提供 name/description/license 等，嵌套 metadata.kb.* 提供旧扩展。
    merged: dict[str, Any] = {}
    metadata_container = source_meta.get('metadata')
    if isinstance(metadata_container, dict):
        for key, value in metadata_container.items():
            if key in {'metadata', 'kb'} or str(key).startswith('kb.'):
                continue
            merged[str(key)] = value
    merged.update(nested)
    for key, value in source_meta.items():
        if key == 'metadata':
            continue
        merged[str(key)] = value

    name = str(merged.get('name') or '').strip()
    description = str(merged.get('description') or '').strip()
    summary = str(merged.get('summary') or '').strip()
    triggers = split_metadata_values(merged.get('triggers'))
    if not triggers and description:
        match = re.search(r'触发词：([^）]*)）?', description)
        if match:
            triggers = split_metadata_values(match.group(1))
    if not summary:
        summary = re.split(r'（触发词：', description, 1)[0].strip()
    if not description:
        description = summary + ('（触发词：' + '、'.join(triggers) + '）' if triggers else '')

    kind, kind_raw = normalize_kind(merged.get('kind'))
    source = str(merged.get('source') or default_source or '').strip()
    license_name = str(merged.get('license') or '').strip()
    if not license_name and source == 'builtin':
        # 项目自有种子随根目录 MIT 许可，复用而不是编造外部作者许可。
        license_name = BUILTIN_LICENSE

    return {
        'name': name,
        'display_name': str(merged.get('display_name') or name).strip(),
        'description': description,
        'summary': summary,
        'kind': kind,
        'kind_raw': kind_raw,
        'triggers': triggers,
        'task': ','.join(split_metadata_values(merged.get('task'))),
        'domain': ','.join(split_metadata_values(merged.get('domain'))),
        'doctype': str(merged.get('doctype') or '').strip(),
        'source': source,
        'license': license_name,
        'legacy_id': str(merged.get('legacy_id') or '').strip(),
        'aliases': split_metadata_values(merged.get('aliases')),
        'tools': split_metadata_values(merged.get('tools')),
        'requires_tools': split_metadata_values(merged.get('requires_tools')),
        'compatible_with': split_metadata_values(merged.get('compatible_with')),
        'excludes': split_metadata_values(merged.get('excludes')),
        'roles': split_metadata_values(merged.get('roles')),
        'primary': merged.get('primary', ''),
        'deliverable': str(merged.get('deliverable') or '').strip(),
        'version': str(merged.get('version') or '').strip(),
        'review_profile': str(merged.get('review_profile') or '').strip(),
        'tests': merged.get('tests', ''),
        'kb_scope': str(merged.get('kb_scope') or '').strip(),
        'preferred_sources': str(merged.get('preferred_sources') or '').strip(),
        'enabled': merged.get('enabled', True),
        'nested': nested,
    }


def _index_metadata(record: dict[str, Any]) -> dict[str, Any]:
    """生成 ``kbx_skill_meta.meta_json`` 的存量兼容形态。"""

    if record.get('nested'):
        # 存量 22 条的 meta_json 就是旧 metadata.kb.*；保留调用方原值。
        return dict(record['nested'])
    payload: dict[str, Any] = {}
    for key in _META_STANDARD_FIELDS:
        value = record.get(key)
        if value in (None, '', []):
            continue
        if isinstance(value, (list, tuple)):
            payload[key] = ','.join(str(item) for item in value)
        else:
            payload[key] = value
    return payload


def build_skill_meta_row(meta: dict[str, Any] | None, *, revision: str) -> dict[str, Any]:
    """从技能内容生成一条 ``kbx_skill_meta`` 行（不含作用域与时间）。"""

    record = normalize_skill_metadata(meta)
    revision_text = str(revision or '').strip()
    return {
        'name': record['name'],
        'revision': revision_text,
        'legacy_id': record['legacy_id'],
        'source': record['source'],
        'display_name': record['display_name'],
        'description': record['description'],
        'kind': record['kind'],
        'task': record['task'],
        'domain': record['domain'],
        'triggers_json': json.dumps(record['triggers'], ensure_ascii=False),
        'doctype': record['doctype'],
        'summary': record['summary'],
        'meta_json': json.dumps(_index_metadata(record), ensure_ascii=False, sort_keys=True),
        # 存量索引的 digest 与 revision 同值；这里保持同一口径，便于重建核对。
        'digest': revision_text,
    }


__all__ = [
    'BUILTIN_LICENSE',
    'KIND_ALIASES',
    'KNOWN_KINDS',
    'build_skill_meta_row',
    'normalize_kind',
    'normalize_skill_metadata',
    'split_metadata_values',
]
