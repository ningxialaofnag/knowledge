"""产品 Skill 服务：内置 SKILL.md 包发布、仓库快照、旧 id 别名与确定性注入。

第 9 步边界：

- 运行时的权威 Skill 源是 LangBot ``SkillRepository``，不是 ``builtin/skills``；
  ``builtin`` 只是可重复发布的种子源。
- 旧 ``skill_list`` / ``skill_load`` / ``skill_read_file`` 仍是 Host 工具，但产品
  调用时读取一次运行开始时冻结的仓库快照（名称/正文/附件），不再直接读旧目录。
- 触发词算法沿用 ``kb_core.skills``；本模块只负责把仓库快照交给它并生成注入块。
"""

from __future__ import annotations

import io
import json
import logging
import re
import zipfile
from pathlib import Path
from typing import Any

from kb_core import config as kb_config
from kb_core import skills as kb_skills

from ..api.http.context import ExecutionContext
from ..utils import constants
from .skill_metadata import normalize_skill_metadata, split_metadata_values

logger = logging.getLogger(__name__)

BUILTIN_ROOT = Path(kb_config.BUILTIN_DIR)
BUILTIN_SKILLS_ROOT = BUILTIN_ROOT / 'skills'
BUILTIN_USER_SKILLS_ROOT = BUILTIN_ROOT / 'user_skills'
ALIASES_PATH = BUILTIN_SKILLS_ROOT / 'aliases.json'

_FM_RE = re.compile(r'^---\s*\n(.*?)\n---\s*\n', re.S)
_TEXT_EXTS = {'.md', '.markdown', '.txt', '.csv'}


class ProductSkillError(RuntimeError):
    """产品 Skill 发布、读取或编辑失败。"""


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    match = _FM_RE.match(text or '')
    if not match:
        return {}, (text or '')
    try:
        import yaml

        meta = yaml.safe_load(match.group(1)) or {}
    except Exception:  # noqa: BLE001 - 元数据坏掉时仍要把正文交给调用方
        meta = {}
    if not isinstance(meta, dict):
        meta = {}
    return meta, (text or '')[match.end() :].lstrip('\n')


def _triggers(value: Any) -> list[str]:
    return split_metadata_values(value)


def _skill_specs(root: Path) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []
    if not root.is_dir():
        return specs
    for package in sorted(path.parent for path in root.glob('*/SKILL.md')):
        meta, body = _parse_frontmatter((package / 'SKILL.md').read_text(encoding='utf-8'))
        normalized = normalize_skill_metadata(
            meta,
            default_source='user' if root == BUILTIN_USER_SKILLS_ROOT else 'builtin',
        )
        name = normalized['name'] or package.name
        display = normalized['display_name'] or name
        triggers = normalized['triggers']
        summary = normalized['summary']
        description = normalized['description']
        specs.append(
            {
                'name': name,
                'display_name': display,
                'description': description,
                'kind': normalized['kind'],
                'kind_raw': normalized['kind_raw'],
                'doctype': normalized['doctype'],
                'summary': summary,
                'triggers': triggers,
                'tools': normalized['tools'],
                'requires_tools': normalized['requires_tools'],
                'task': normalized['task'],
                'domain': normalized['domain'],
                'license': normalized['license'],
                'version': normalized['version'],
                'deliverable': normalized['deliverable'],
                'roles': normalized['roles'],
                'compatible_with': normalized['compatible_with'],
                'tests': normalized['tests'],
                'source': normalized['source'],
                'legacy_id': normalized['legacy_id'],
                'instructions': body.strip(),
                'package': package,
            }
        )
    return specs


def builtin_skill_specs() -> list[dict[str, Any]]:
    """按固定顺序返回 19 个内置 Skill + 1 个迁入的用户 Skill。"""
    return [*_skill_specs(BUILTIN_SKILLS_ROOT), *_skill_specs(BUILTIN_USER_SKILLS_ROOT)]


def _zip_package(package: Path) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(package.rglob('*')):
            if not path.is_file():
                continue
            relative = path.relative_to(package).as_posix()
            archive.write(path, relative)
    return buffer.getvalue()


def _data_payload(spec: dict[str, Any]) -> dict[str, Any]:
    payload = {
        key: spec[key]
        for key in (
            'name',
            'display_name',
            'description',
            'instructions',
            'kind',
            'doctype',
            'summary',
            'triggers',
            'tools',
            'source',
            'legacy_id',
        )
        if spec.get(key) not in (None, '', [])
    }
    return payload


class ProductSkillService:
    """Workspace SkillRepository 的产品封装。"""

    def __init__(self, ap, *, builtin_root: Path | None = None) -> None:
        self.ap = ap
        self.builtin_root = Path(builtin_root) if builtin_root else BUILTIN_ROOT
        self._catalog: dict[str, dict[str, Any]] = {}
        self._signature: tuple = ()
        self._aliases: dict[str, str] = {}
        self.name_overrides: dict[str, dict[str, Any]] = {}
        self._load_aliases()

    # ------------------------------------------------------------------ 配置
    def _repository(self):
        repository = getattr(self.ap, 'skill_repository', None)
        if repository is None:
            raise ProductSkillError('技能仓库尚未初始化')
        return repository

    async def _context(self) -> ExecutionContext:
        binding = await self.ap.workspace_service.get_local_execution_binding()
        return ExecutionContext(
            instance_uuid=constants.instance_id,
            workspace_uuid=str(binding.workspace_uuid),
            placement_generation=int(binding.placement_generation),
        )

    def _load_aliases(self) -> None:
        aliases: dict[str, str] = {}
        path = self.builtin_root / 'skills' / 'aliases.json'
        try:
            raw = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(raw, dict):
                aliases = {str(k).strip(): str(v).strip() for k, v in raw.items() if str(k).strip() and str(v).strip()}
        except (OSError, ValueError):
            aliases = {}
        self._aliases = aliases

    def _aliases_for(self, name: str) -> list[str]:
        result: list[str] = []
        for alias, target in self._aliases.items():
            if target == name and alias != name:
                result.append(alias)
        return result

    async def _refresh_manager(self, context: ExecutionContext) -> None:
        manager = getattr(self.ap, 'skill_mgr', None)
        reload_skills = getattr(manager, 'reload_skills', None)
        if not callable(reload_skills):
            return
        try:
            await reload_skills(context)
        except Exception as exc:  # noqa: BLE001 - 仓库已更新，缓存刷新失败仅记日志
            logger.warning('刷新 Skill 管理器缓存失败：%s', exc)

    # ------------------------------------------------------------------ 种子
    def specs(self) -> list[dict[str, Any]]:
        return [*_skill_specs(self.builtin_root / 'skills'), *_skill_specs(self.builtin_root / 'user_skills')]

    async def ensure_seeded(self, *, force: bool = False) -> dict[str, Any]:
        """把种子包发布进产品仓库；默认只补缺失项，绝不覆盖用户改过的 Skill。"""
        repository = self._repository()
        context = await self._context()
        existing = {str(item.get('name')): item for item in await repository.list_skills(context)}
        seeded: list[str] = []
        skipped: list[str] = []
        failed: dict[str, str] = {}
        for spec in self.specs():
            name = spec['name']
            current = existing.get(name)
            if current is not None and not force:
                skipped.append(name)
                continue
            try:
                revision = str((current or {}).get('revision') or '') or None
                await repository.import_skill_zip(
                    context,
                    _zip_package(spec['package']),
                    _data_payload(spec),
                    base_revision=revision,
                )
                seeded.append(name)
            except Exception as exc:  # noqa: BLE001 - 单个坏包不阻断其余
                failed[name] = f'{type(exc).__name__}: {exc}'
                logger.warning('发布内置 Skill 失败：%s（%s）', name, exc)
        self._signature = ()
        self._catalog = {}
        if seeded:
            await self._refresh_manager(context)
        try:
            await self.catalog()
        except Exception as exc:  # noqa: BLE001 - 缓存预热失败不阻断启动
            logger.warning('预热 Skill 仓库快照失败：%s', exc)
        return {'seeded': seeded, 'skipped': skipped, 'failed': failed, 'total': len(self.specs())}

    # ------------------------------------------------------------------ 快照
    @staticmethod
    def _skill_record(
        skill: dict[str, Any],
        files: list[dict[str, Any]],
        contents: dict[str, str],
        aliases: list[str],
    ) -> dict[str, Any]:
        normalized = normalize_skill_metadata(skill)
        name = str(skill.get('name') or normalized['name'] or '')
        display = normalized['display_name'] or name
        description = normalized['description']
        summary = normalized['summary']
        triggers = normalized['triggers']
        body = str(skill.get('instructions') or '').strip()
        legacy_id = normalized['legacy_id']
        alias_names: list[str] = []
        for value in [*aliases, *normalized['aliases'], legacy_id]:
            if value and value != name and value not in alias_names:
                alias_names.append(value)
        return {
            'id': name,
            'name': display,
            'description': description,
            'kind': normalized['kind'],
            'kind_raw': normalized['kind_raw'],
            'doctype': normalized['doctype'],
            'summary': summary,
            'triggers': triggers,
            'tools': normalized['tools'],
            'requires_tools': normalized['requires_tools'],
            'task': normalized['task'],
            'domain': normalized['domain'],
            'license': normalized['license'],
            'version': normalized['version'],
            'deliverable': normalized['deliverable'],
            'roles': normalized['roles'],
            'primary': normalized['primary'],
            'compatible_with': normalized['compatible_with'],
            'tests': normalized['tests'],
            'body': body,
            'chars': len(body),
            'path': str(skill.get('package_root') or ''),
            'source': normalized['source'] or 'builtin',
            'package': bool(files),
            'files': files,
            'contents': contents,
            'default_enabled': normalized['enabled'] is not False,
            'enabled': normalized['enabled'] is not False,
            'legacy_id': legacy_id,
            'aliases': alias_names,
            'revision': str(skill.get('revision') or ''),
            'display_description': description,
            'name_confirmed': True,
            'suggested_name': display,
            'purpose': '',
            'applicable': '',
            'not_applicable': '',
        }

    def _apply_name_override(self, record: dict[str, Any], name: str) -> None:
        override = self.name_overrides.get(name)
        if not isinstance(override, dict):
            return
        display = str(override.get('display_name') or '').strip()
        if display:
            record['name'] = display
        merged: list[str] = []
        for value in [
            *list(record.get('aliases') or []),
            *list(override.get('aliases') or []),
        ]:
            text = str(value or '').strip()
            if text and text != display and text != record.get('id') and text not in merged:
                merged.append(text)
        record['aliases'] = merged
        for field in (
            'name_confirmed',
            'suggested_name',
            'purpose',
            'applicable',
            'not_applicable',
            'enabled',
        ):
            if field in override:
                record[field] = override[field]

    def set_name_overrides(self, overrides: dict[str, dict[str, Any]]) -> None:
        """应用用户确认/建议的展示名与别名覆盖；技能 id 与正文不变。"""

        self.name_overrides = {
            str(name): dict(value)
            for name, value in (overrides or {}).items()
            if str(name) and isinstance(value, dict)
        }
        for name, record in self._catalog.items():
            self._apply_name_override(record, name)

    async def _read_package(
        self,
        context: ExecutionContext,
        skill: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], dict[str, str]]:
        repository = self._repository()
        name = str(skill['name'])
        revision = str(skill.get('revision') or '')
        files: list[dict[str, Any]] = []
        contents: dict[str, str] = {}

        async def walk(path: str) -> None:
            listing = await repository.list_skill_resources(
                context,
                name,
                path,
                expected_revision=revision or None,
            )
            for entry in listing.get('entries') or []:
                entry_path = str(entry.get('path') or '')
                if not entry_path:
                    continue
                if entry.get('is_dir'):
                    await walk(entry_path)
                    continue
                if Path(entry_path).name.lower() in ('skill.md', 'skills.md', 'index.md'):
                    continue
                files.append({'path': entry_path, 'bytes': int(entry.get('size') or 0)})
                if Path(entry_path).suffix.lower() not in _TEXT_EXTS:
                    continue
                try:
                    result = await repository.read_skill_resource(
                        context,
                        name,
                        entry_path,
                        expected_revision=revision or None,
                    )
                except Exception:  # noqa: BLE001 - 二进制/坏附件不影响正文技能
                    continue
                content = result.get('content')
                if isinstance(content, str):
                    contents[entry_path] = content

        await walk('.')
        files.sort(key=lambda item: item['path'])
        return files, contents

    async def catalog(self, *, force: bool = False) -> dict[str, dict[str, Any]]:
        repository = self._repository()
        context = await self._context()
        listed = await repository.list_skills(context)
        signature = tuple(
            sorted(
                (str(s.get('name')), str(s.get('revision')), str(s.get('display_name')))
                for s in listed
            )
        )
        if not force and self._catalog and signature == self._signature:
            return {name: dict(record) for name, record in self._catalog.items()}
        catalog: dict[str, dict[str, Any]] = {}
        # 内置 Skill 的显示名以内置包为准：仓库里可能还留着旧 display_name，
        # 只覆盖展示名，不改正文、不覆盖用户安装的 Skill。
        builtin_displays = {
            str(spec['name']): str(spec.get('display_name') or '')
            for spec in self.specs()
            if spec.get('display_name')
        }
        for item in listed:
            name = str(item.get('name') or '')
            if not name:
                continue
            skill = await repository.get_skill(context, name, revision=item.get('revision'))
            if not skill:
                continue
            files, contents = await self._read_package(context, skill)
            aliases = self._aliases_for(name)
            record = self._skill_record(skill, files, contents, aliases)
            if record.get('source') == 'builtin' and name in builtin_displays:
                record['name'] = builtin_displays[name]
            self._apply_name_override(record, name)
            catalog[name] = record
        self._catalog = catalog
        self._signature = signature
        return {name: dict(record) for name, record in catalog.items()}

    def cached_catalog(self) -> dict[str, dict[str, Any]]:
        """Return the last repository snapshot without doing I/O (worker-thread safe)."""
        return {name: dict(record) for name, record in self._catalog.items()}

    async def catalog_async(self, *, force: bool = False) -> dict[str, dict[str, Any]]:
        return await self.catalog(force=force)

    # ------------------------------------------------------------------ 兼容工具
    @staticmethod
    def _resolve_in(catalog: dict[str, dict[str, Any]], name: str) -> dict[str, Any] | None:
        wanted = (name or '').strip()
        if not wanted:
            return None
        if wanted in catalog:
            return catalog[wanted]
        low = wanted.lower()
        for skill in catalog.values():
            if low == str(skill.get('id', '')).lower() or low == str(skill.get('name', '')).lower():
                return skill
            if low == str(skill.get('legacy_id', '')).lower():
                return skill
            if any(low == str(alias).lower() for alias in skill.get('aliases') or []):
                return skill
        for skill in catalog.values():
            if any(wanted == trigger for trigger in skill.get('triggers') or []):
                return skill
        return None

    async def list_skills(self) -> list[dict[str, Any]]:
        return list((await self.catalog()).values())

    async def load_skill(self, name: str) -> dict[str, Any] | None:
        return self._resolve_in(await self.catalog(), name)

    async def read_skill_file(self, name: str, path: str) -> str:
        skill = self._resolve_in(await self.catalog(), name)
        if not skill:
            return ''
        normalized = (path or '').replace('\\', '/').lstrip('/')
        return str((skill.get('contents') or {}).get(normalized) or '')

    async def update_skill(
        self,
        name: str,
        *,
        display_name: str = '',
        description: str = '',
        instructions: str = '',
    ) -> dict[str, Any]:
        """管理端保存 Skill 新版本；旧 revision 仍可由运行中的记录读取。"""
        repository = self._repository()
        context = await self._context()
        current = await repository.get_skill(context, name)
        if not current:
            raise ProductSkillError(f'没有「{name}」这个技能')
        payload: dict[str, Any] = {}
        if display_name:
            payload['display_name'] = display_name
        if description:
            payload['description'] = description
        if instructions:
            payload['instructions'] = instructions
        updated = await repository.update_skill(context, name, payload, base_revision=current.get('revision'))
        self._signature = ()
        self._catalog = {}
        await self._refresh_manager(context)
        return updated

    async def write_skill_file(self, name: str, path: str, content: str) -> dict[str, Any]:
        repository = self._repository()
        context = await self._context()
        current = await repository.get_skill(context, name)
        if not current:
            raise ProductSkillError(f'没有「{name}」这个技能')
        updated = await repository.write_skill_file(
            context,
            name,
            path,
            content,
            base_revision=current.get('revision'),
        )
        self._signature = ()
        self._catalog = {}
        await self._refresh_manager(context)
        return updated

    async def reload(self) -> None:
        await self.catalog(force=True)


class ProductSkillPreloader:
    """在对话/写作运行前按触发词把命中 Skill 正文注入上下文。"""

    def __init__(self, service: ProductSkillService) -> None:
        self.service = service

    async def prepare(self, text: str, *, kind: str = '', explicit: str = '') -> dict[str, Any]:
        catalog = await self.service.catalog()
        with kb_skills.using_catalog(catalog):
            selected = kb_skills.select(text, kind=kind, explicit=explicit)
        if not selected:
            return {
                'id': '',
                'name': '',
                'reason': '',
                'score': 0,
                'text': '',
                'catalog': catalog,
            }
        block = kb_skills.injection_block(selected)
        # Keep the frozen snapshot for tools; caller stores it on the run query.
        return {
            'id': selected.get('id') or '',
            'name': selected.get('name') or '',
            'reason': selected.get('reason') or '',
            'score': selected.get('score') or 0,
            'text': block,
            'catalog': catalog,
        }


__all__ = [
    'ALIASES_PATH',
    'BUILTIN_ROOT',
    'BUILTIN_SKILLS_ROOT',
    'BUILTIN_USER_SKILLS_ROOT',
    'ProductSkillError',
    'ProductSkillPreloader',
    'ProductSkillService',
    'builtin_skill_specs',
]
