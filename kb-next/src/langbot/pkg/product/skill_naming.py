"""T1-8：技能中文命名建议、改名与别名。

展示名、旧名与英文名进入 ``kbx_skill_alias``；``name``/技能 id 始终不变。
``kbx_skill_settings.ask_name`` 关闭时，安装后直接用建议名，不再询问。
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Iterable

from kb_core import config as kb_config

from .skill_meta import SkillDataError, SkillMetaStore, SkillScope

_CJK_RE = re.compile(r'[\u3400-\u9fff]')
_TERM_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r'\bcreate\b', re.I), '创建'),
    (re.compile(r'\bwrite\b', re.I), '写作'),
    (re.compile(r'\bwriting\b', re.I), '写作'),
    (re.compile(r'\breview\b', re.I), '审校'),
    (re.compile(r'\brevise\b', re.I), '修订'),
    (re.compile(r'\bpolish\b', re.I), '润色'),
    (re.compile(r'\binterview\b', re.I), '访谈'),
    (re.compile(r'\bcheck(?:list)?\b', re.I), '质检'),
    (re.compile(r'\bdeliver(?:y)?\b', re.I), '交付'),
    (re.compile(r'\bplan\b', re.I), '方案'),
    (re.compile(r'\bproposal\b', re.I), '建议书'),
    (re.compile(r'\breport\b', re.I), '报告'),
    (re.compile(r'\bnotice\b', re.I), '通知'),
    (re.compile(r'\btender\b', re.I), '招标'),
    (re.compile(r'\bbid\b', re.I), '投标'),
    (re.compile(r'\bcontract\b', re.I), '合同'),
    (re.compile(r'\blegal\b', re.I), '法律'),
    (re.compile(r'\bfinance\b', re.I), '财务'),
    (re.compile(r'\bexcel\b', re.I), '表格'),
    (re.compile(r'\btable\b', re.I), '表格'),
    (re.compile(r'\bslide\b', re.I), '演示文稿'),
    (re.compile(r'\bppt\b', re.I), '演示文稿'),
    (re.compile(r'\bpaper\b', re.I), '论文'),
    (re.compile(r'\bthesis\b', re.I), '论文'),
    (re.compile(r'\bresearch\b', re.I), '研究'),
    (re.compile(r'\bcode\b', re.I), '编程'),
    (re.compile(r'\bcoding\b', re.I), '编程'),
    (re.compile(r'\bcomputer\b', re.I), '计算机'),
    (re.compile(r'\bsafety\b', re.I), '安全'),
    (re.compile(r'\behs\b', re.I), '安全环保'),
    (re.compile(r'\bdata\b', re.I), '数据'),
    (re.compile(r'\bdocument\b', re.I), '文档'),
    (re.compile(r'\bknowledge\b', re.I), '知识'),
    (re.compile(r'\bmeeting\b', re.I), '会议'),
    (re.compile(r'\bemail\b', re.I), '邮件'),
    (re.compile(r'\btranslate\b', re.I), '翻译'),
    (re.compile(r'\bsummary\b', re.I), '总结'),
    (re.compile(r'\bskill\b', re.I), '技能'),
    (re.compile(r'\bexpert\b', re.I), '专家'),
    (re.compile(r'\bassistant\b', re.I), '助手'),
    (re.compile(r'\bmanager\b', re.I), '管理'),
    (re.compile(r'\btool\b', re.I), '工具'),
    (re.compile(r'\btemplate\b', re.I), '模板'),
    (re.compile(r'\bdemo\b', re.I), '演示'),
)


class SkillNamingError(RuntimeError):
    """命名/改名错误；错误码与产品设置 API 对齐。"""

    def __init__(self, message: str, code: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.details = dict(details or {})

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {'ok': False, 'error': str(self), 'code': self.code}
        if self.details:
            payload['details'] = self.details
        return payload


def _has_cjk(value: Any) -> bool:
    return bool(_CJK_RE.search(str(value or '')))


def _clean_name(value: str, limit: int = 32) -> str:
    text = re.sub(r'\s+', ' ', str(value or '')).strip(' -:：，。；;')
    return text[:limit].strip()


def _english_terms(*texts: str) -> str:
    found: list[tuple[int, str]] = []
    seen: set[str] = set()
    for text in texts:
        for pattern, chinese in _TERM_PATTERNS:
            for match in pattern.finditer(str(text or '')):
                if chinese in seen:
                    continue
                seen.add(chinese)
                found.append((match.start(), chinese))
        if found:
            break
    found.sort(key=lambda item: item[0])
    return ''.join(item[1] for item in found[:2])


def _base_name(record: dict[str, Any], preferred_name: str = '') -> str:
    for candidate in (
        preferred_name,
        record.get('current_display_name'),
        record.get('display_name'),
    ):
        text = _clean_name(str(candidate or ''))
        if text and _has_cjk(text):
            return text
    terms = _english_terms(
        str(record.get('display_name') or ''),
        str(record.get('name') or ''),
    )
    if terms:
        role_suffixes = (
            '技能', '专家', '助手', '工具', '管理', '模板', '清单', '报告',
            '方案', '通知', '合同', '论文', '文档', '表格', '数据', '知识',
            '邮件', '笔记', '文稿', '题库',
        )
        return _clean_name(terms if terms.endswith(role_suffixes) else terms + '技能')
    return '外部技能'


def _unique_variants(base: str, taken: Iterable[str]) -> list[str]:
    blocked = {str(item or '').casefold() for item in taken}
    variants: list[str] = []
    for suffix in ('', '（2）', '（3）', '（4）', '（5）', '（6）'):
        candidate = f'{base}{suffix}'
        if candidate.casefold() not in blocked and candidate not in variants:
            variants.append(candidate)
    if not variants:
        for index in range(2, 10):
            candidate = f'{base}（新{index}）'
            if candidate.casefold() not in blocked:
                variants.append(candidate)
                break
    return variants


def _generic_purpose(display: str, kind: str) -> str:
    if kind == 'domain':
        return f'用于{display}方向的术语、专业知识与审校清单；具体用法以技能正文为准。'
    if kind == 'task':
        return f'用于执行{display}流程任务；具体步骤以技能正文为准。'
    if kind == 'writing':
        return f'用于{display}相关文稿的起草、改写、审校与交付；具体用法以技能正文为准。'
    return f'用于{display}相关任务；具体用法以技能正文为准。'


def _generic_applicable(display: str, kind: str) -> tuple[str, str]:
    if kind == 'domain':
        return (
            f'用于{display}方向的术语、知识和审校检查。',
            '不替代正文写作流程，也不授予插件、工具或执行权限。',
        )
    if kind == 'task':
        return (
            f'用于{display}对应的流程任务。',
            '不替代文体与领域技能，也不授予额外的执行权限。',
        )
    if kind == 'writing':
        return (
            f'用于{display}相关文稿的起草、改写、审校与交付。',
            '不负责其他文种的格式与独立审校，也不授予插件或工具权限。',
        )
    return (
        f'用于与{display}相关的任务。',
        '不适用于需要其未声明工具或权限的任务。',
    )


def suggest_naming(
    record: dict[str, Any],
    *,
    existing_names: Iterable[str] = (),
    existing_aliases: Iterable[str] = (),
    preferred_name: str = '',
    purpose: str = '',
    applicable: str = '',
    not_applicable: str = '',
    name_confirmed: bool = False,
) -> dict[str, Any]:
    """生成中文建议名、备选名、用途与适用/不适用；不写任何存储。"""

    base = _base_name(record, preferred_name)
    taken = [
        str(item)
        for item in [*existing_names, *existing_aliases]
        if str(item or '').strip()
    ]
    variants = _unique_variants(base, taken)
    main = variants[0] if variants else base
    alternatives = variants[1:3]
    kind = str(record.get('kind') or '')
    summary = str(record.get('summary') or '').strip()
    description = str(record.get('description') or '').strip()
    cleaned_purpose = re.sub(r'（触发词：[^）]*）', '', str(purpose or '')).strip()
    if not cleaned_purpose:
        cleaned_purpose = summary or description
    if not _has_cjk(cleaned_purpose):
        cleaned_purpose = _generic_purpose(main, kind)
    generic_applicable, generic_not_applicable = _generic_applicable(main, kind)
    return {
        'name': str(record.get('id') or record.get('name') or ''),
        'id': str(record.get('id') or record.get('name') or ''),
        'current_display_name': str(record.get('current_display_name') or ''),
        'suggested_name': main,
        'base_suggestion': base,
        'alternatives': alternatives,
        'purpose': cleaned_purpose[:500],
        'applicable': str(applicable or generic_applicable)[:500],
        'not_applicable': str(not_applicable or generic_not_applicable)[:500],
        'name_confirmed': bool(name_confirmed),
        'source': str(record.get('source') or ''),
        'license': str(record.get('license') or ''),
        'version': str(record.get('version') or ''),
        'aliases': sorted({str(item) for item in (record.get('aliases') or []) if item}),
    }


def _default_db_path() -> Path:
    configured = os.environ.get('LANGBOT_DATA_ROOT', '').strip()
    root = Path(configured) if configured else Path(kb_config.KB_DATA_ROOT) / 'product'
    return root / 'langbot.db'


class SkillNamingService:
    """按工作区读写技能展示名/别名，并把显示覆盖应用到技能目录。"""

    def __init__(
        self,
        ap,
        *,
        skills=None,
        meta_store: SkillMetaStore | None = None,
        db_path: Path | str | None = None,
    ) -> None:
        self.ap = ap
        self._skills = skills
        self._meta_store = meta_store
        self._db_path = Path(db_path) if db_path else None

    def _skills_service(self):
        skills = self._skills
        if skills is None:
            skills = getattr(self.ap, 'product_skills', None)
        if skills is None:
            webchat = getattr(self.ap, 'product_web_chat', None)
            skills = getattr(webchat, 'skills', None) if webchat is not None else None
        if skills is None:
            raise SkillNamingError('技能目录服务尚未初始化', 'skill_service_unavailable')
        self._skills = skills
        return skills

    async def _store(self) -> SkillMetaStore:
        if self._meta_store is not None:
            self._meta_store.ensure_schema()
            return self._meta_store
        skills = self._skills_service()
        context = await skills._context()
        store = SkillMetaStore(
            self._db_path or _default_db_path(),
            SkillScope(str(context.workspace_uuid), str(context.instance_uuid)),
        )
        store.ensure_schema()
        self._meta_store = store
        return store

    async def load(self) -> dict[str, dict[str, Any]]:
        """读取展示名/别名并应用到技能目录；只读数据层，不写 DB。"""

        store = await self._store()
        skills = self._skills_service()
        installs = {str(row.get('name') or ''): row for row in store.list_install()}
        aliases: dict[str, list[str]] = {}
        for row in store.list_aliases():
            name = str(row.get('name') or '')
            alias = str(row.get('alias') or '')
            if name and alias:
                aliases.setdefault(name, []).append(alias)
        overrides: dict[str, dict[str, Any]] = {}
        for meta in store.list_meta():
            name = str(meta.get('name') or '')
            if not name:
                continue
            install = installs.get(name) or {}
            # suggested_name 是安装/改名时落下的用户展示名偏好；即使仓库索引
            # 重建时 meta.display_name 被包内旧值刷新，也仍以这个偏好为准。
            display = str(install.get('suggested_name') or meta.get('display_name') or name)
            overrides[name] = {
                'display_name': display,
                'aliases': sorted({*aliases.get(name, []), display}),
                'name_confirmed': bool(int(install.get('name_confirmed') or 0)) if install else True,
                'suggested_name': str(install.get('suggested_name') or ''),
                'purpose': str(install.get('purpose') or ''),
                'applicable': str(install.get('applicable') or ''),
                'not_applicable': str(install.get('not_applicable') or ''),
                'enabled': bool(int(install.get('enabled', 1))) if install else True,
            }
        skills.set_name_overrides(overrides)
        return overrides

    @staticmethod
    def _resolve(catalog: dict[str, dict[str, Any]], wanted: str) -> dict[str, Any] | None:
        value = str(wanted or '').strip()
        if not value:
            return None
        if value in catalog:
            return catalog[value]
        folded = value.casefold()
        for row in catalog.values():
            if folded == str(row.get('id') or '').casefold():
                return row
            if folded == str(row.get('name') or '').casefold():
                return row
            if folded == str(row.get('legacy_id') or '').casefold():
                return row
            if any(folded == str(alias).casefold() for alias in row.get('aliases') or []):
                return row
        return None

    async def _suggestion_for(self, catalog: dict[str, dict[str, Any]], row: dict[str, Any]) -> dict[str, Any]:
        store = await self._store()
        name = str(row.get('id') or '')
        meta = store.get_meta(name) or {}
        install = store.get_install(name) or {}
        others = [item for key, item in catalog.items() if str(item.get('id') or key) != name]
        existing_names = {
            str(item.get('name') or '')
            for item in others
            if item.get('name')
        } | {str(item.get('id') or '') for item in others if item.get('id')}
        existing_aliases = {
            str(alias)
            for item in others
            for alias in (item.get('aliases') or [])
            if alias
        }
        preferred = str(
            install.get('suggested_name')
            or meta.get('display_name')
            or row.get('name')
            or ''
        )
        current_display = str(row.get('name') or meta.get('display_name') or '')
        record = {
            **row,
            'id': name,
            'name': name,
            'current_display_name': current_display,
            'display_name': str(meta.get('display_name') or row.get('name') or name),
        }
        return suggest_naming(
            record,
            existing_names=existing_names,
            existing_aliases=existing_aliases,
            preferred_name=preferred,
            purpose=str(install.get('purpose') or ''),
            applicable=str(install.get('applicable') or ''),
            not_applicable=str(install.get('not_applicable') or ''),
            name_confirmed=bool(int(install.get('name_confirmed') or 0)),
        )

    async def suggest(self, name: str) -> dict[str, Any]:
        skills = self._skills_service()
        await self.load()
        catalog = await skills.catalog()
        row = self._resolve(catalog, name)
        if row is None:
            raise SkillNamingError('技能尚未安装', 'skill_not_found')
        return await self._suggestion_for(catalog, row)

    async def rename(
        self,
        name: str,
        display_name: str | None = None,
        *,
        actor: str = 'local-service',
    ) -> dict[str, Any]:
        skills = self._skills_service()
        await self.load()
        catalog = await skills.catalog()
        row = self._resolve(catalog, name)
        if row is None:
            raise SkillNamingError('技能尚未安装', 'skill_not_found')
        skill_id = str(row.get('id') or '')
        suggestion = await self._suggestion_for(catalog, row)
        chosen = str(display_name or suggestion.get('suggested_name') or '').strip()
        if not chosen:
            raise SkillNamingError('新显示名不能为空', 'display_name_invalid')
        if len(chosen) > 80:
            raise SkillNamingError('显示名不能超过 80 个字符', 'display_name_invalid')
        others = [item for key, item in catalog.items() if str(item.get('id') or key) != skill_id]
        taken = {
            str(item.get('name') or '').casefold() for item in others if item.get('name')
        } | {
            str(alias).casefold()
            for item in others
            for alias in (item.get('aliases') or [])
            if alias
        } | {str(item.get('id') or '').casefold() for item in others if item.get('id')}
        if chosen.casefold() in taken:
            variants = _unique_variants(chosen, taken)
            raise SkillNamingError(
                f'显示名“{chosen}”已被其他技能占用',
                'display_name_conflict',
                details={'alternatives': variants[:3]},
            )
        store = await self._store()
        meta = store.get_meta(skill_id) or {}
        extra_aliases = [
            skill_id,
            str(row.get('legacy_id') or ''),
            str(row.get('name') or ''),
            *[str(value) for value in (row.get('aliases') or [])],
            str(meta.get('display_name') or ''),
        ]
        try:
            result = store.set_display_name(
                skill_id,
                chosen,
                actor=actor,
                aliases=extra_aliases,
            )
        except SkillDataError as exc:
            if exc.code == 'display_name_conflict':
                variants = _unique_variants(chosen, taken)
                raise SkillNamingError(
                    str(exc),
                    exc.code,
                    details={'alternatives': variants[:3]},
                ) from exc
            if exc.code in {'skill_not_found', 'alias_conflict', 'display_name_invalid'}:
                raise SkillNamingError(str(exc), exc.code) from exc
            raise
        await self.load()
        updated = await self.suggest(skill_id)
        return {
            'ok': True,
            'id': skill_id,
            'name': str(updated.get('current_display_name') or chosen),
            'display_name': chosen,
            'old_display_name': result.get('old_display_name') or '',
            'changed': bool(result.get('changed')),
            'audit_id': result.get('audit_id'),
            'naming': updated,
        }

    async def set_enabled(
        self,
        name: str,
        enabled: bool,
        *,
        actor: str = 'local-service',
    ) -> dict[str, Any]:
        skills = self._skills_service()
        await self.load()
        catalog = await skills.catalog()
        row = self._resolve(catalog, name)
        if row is None:
            raise SkillNamingError('技能尚未安装', 'skill_not_found')
        skill_id = str(row.get('id') or '')
        store = await self._store()
        meta = store.get_meta(skill_id) or {}
        try:
            result = store.set_enabled(
                skill_id,
                bool(enabled),
                expected_revision=meta.get('revision') or None,
                expected_digest=meta.get('digest') or None,
                actor=actor,
            )
        except SkillDataError as exc:
            if exc.code in {
                'skill_not_found',
                'revision_conflict',
                'skill_name_required',
            }:
                raise SkillNamingError(str(exc), exc.code) from exc
            raise
        await self.load()
        try:
            await skills._refresh_manager(await skills._context())
        except Exception:  # noqa: BLE001 - 目录已刷新，管理器缓存失败只记录
            pass
        return {
            'ok': True,
            'id': skill_id,
            'name': str(row.get('name') or skill_id),
            'enabled': bool(result.get('enabled')),
            'changed': bool(result.get('changed')),
            'audit_id': result.get('audit_id'),
            'revision': str(result.get('revision') or ''),
        }


def get_naming_service(ap) -> SkillNamingService:
    service = getattr(ap, 'product_skill_naming', None)
    if service is None:
        skills = getattr(ap, 'product_skills', None)
        if skills is None:
            webchat = getattr(ap, 'product_web_chat', None)
            skills = getattr(webchat, 'skills', None) if webchat is not None else None
        service = SkillNamingService(ap, skills=skills)
        ap.product_skill_naming = service
    return service


__all__ = [
    'SkillNamingError',
    'SkillNamingService',
    'get_naming_service',
    'suggest_naming',
]
