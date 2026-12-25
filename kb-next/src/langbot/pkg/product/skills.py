"""产品 Skill 服务：内置 SKILL.md 包发布、仓库快照、旧 id 别名与确定性注入。

第 9 步边界：

- 运行时的权威 Skill 源是 LangBot ``SkillRepository``，不是 ``builtin/skills``；
  ``builtin`` 只是可重复发布的种子源。
- 旧 ``skill_list`` / ``skill_load`` / ``skill_read_file`` 仍是 Host 工具，但产品
  调用时读取一次运行开始时冻结的仓库快照（名称/正文/附件），不再直接读旧目录。
- 触发词算法沿用 ``kb_core.skills``；本模块只负责把仓库快照交给它并生成注入块。
"""

from __future__ import annotations

import copy
import hashlib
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
from .skill_injection import assemble_skill_injection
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


def _merge_package_metadata(skill: dict[str, Any], package_meta: dict[str, Any]) -> dict[str, Any]:
    """补齐 SkillStore 归一后丢掉的 frontmatter 字段（如 roles）。

    SkillStore 的 registry.metadata 只保留 name/description/display_name 等基本项；
    roles、requires_tools、kb_scope 等扩展字段只保存在包内 SKILL.md。产品的
    kbx_skill_meta 存量行也可能缺这些字段。路由与运行前检查以包内声明为准，
    这里只补空缺，不覆盖用户在 SkillStore 里已确认的展示名/别名等值。
    """
    if not package_meta:
        return skill
    merged = dict(skill)
    metadata = dict(skill.get('metadata') or {}) if isinstance(skill.get('metadata'), dict) else {}
    for key, value in package_meta.items():
        if value in (None, '', [], {}):
            continue
        if key not in metadata or metadata[key] in (None, '', [], {}):
            metadata[key] = value
    merged['metadata'] = metadata
    return merged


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
                'kb_scope': normalized['kb_scope'],
                'preferred_sources': normalized['preferred_sources'],
                'review_profile': normalized['review_profile'],
                'task': normalized['task'],
                'domain': normalized['domain'],
                'license': normalized['license'],
                'primary': normalized['primary'],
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

    def _builtin_spec_map(self) -> dict[str, dict[str, Any]]:
        return {str(spec.get('name') or ''): spec for spec in self.specs() if spec.get('name')}

    @staticmethod
    def _route_meta_from_spec(spec: dict[str, Any]) -> dict[str, Any]:
        keys = (
            'roles', 'requires_tools', 'kb_scope', 'preferred_sources', 'review_profile',
            'primary', 'compatible_with', 'task', 'domain', 'deliverable', 'doctype',
            'excludes', 'legacy_id', 'license', 'version', 'tests', 'triggers', 'summary', 'description',
        )
        return {key: spec.get(key) for key in keys if spec.get(key) not in (None, '', [], {})}

    async def ensure_seeded(self, *, force: bool = False, sync_meta: bool = False) -> dict[str, Any]:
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
        result: dict[str, Any] = {
            'seeded': seeded,
            'skipped': skipped,
            'failed': failed,
            'total': len(self.specs()),
        }
        if sync_meta:
            try:
                result['meta'] = await self.sync_seed_meta()
            except Exception as exc:  # noqa: BLE001 - 元数据补录失败不阻断对话
                result['meta'] = {'created': [], 'failed': {'*': f'{type(exc).__name__}: {exc}'}}
                logger.warning('补录内置 Skill 元数据失败：%s', exc)
        return result

    async def sync_seed_meta(self, *, meta_store: Any = None) -> dict[str, Any]:
        """为已发布但缺少 kbx 索引的种子补行；只补缺失，不覆盖已有改名/启停。

        T5-3 新增文种包后，仓库已有 SkillStore 记录，但 ``kbx_skill_meta`` 只在
        URL 安装路径写入；缺行会让改名/启停报“技能尚未安装”。这里按当前
        revision 补录缺失的当前索引与初始化来源，已有行一律跳过。
        """

        repository = self._repository()
        context = await self._context()
        if meta_store is None:
            from .skill_meta import SkillMetaStore, SkillScope, default_skill_meta_db_path

            meta_store = SkillMetaStore(
                default_skill_meta_db_path(),
                SkillScope(str(context.workspace_uuid), str(context.instance_uuid)),
            )
        meta_store.ensure_schema()
        specs = self._builtin_spec_map()
        created: list[str] = []
        failed: dict[str, str] = {}
        for item in await repository.list_skills(context):
            name = str(item.get('name') or '')
            spec = specs.get(name)
            revision = str(item.get('revision') or '')
            if spec is None or not name or not revision:
                continue
            if meta_store.get_meta(name) is not None:
                continue
            kind = str(spec.get('kind') or '')
            if kind == 'domain':
                applicable = '用于该领域方向的术语、知识和审校检查。'
                not_applicable = '不替代正文写作流程，也不授予插件、工具或执行权限。'
            elif kind == 'writing':
                applicable = '用于该文体相关文稿的起草、改写、审校与交付。'
                not_applicable = '不负责其他文种的格式与独立审校，也不授予插件或工具权限。'
            elif kind == 'task':
                applicable = '用于该任务对应的流程。'
                not_applicable = '不替代文体与领域技能，也不授予额外的执行权限。'
            else:
                applicable = '用于相关任务。'
                not_applicable = '不适用于需要其未声明工具或权限的任务。'
            try:
                meta_store.sync_skill(
                    spec,
                    revision=revision,
                    digest=revision,
                    actor='builtin-seed',
                    action='skill.seed',
                    origin='builtin_seed',
                    source_kind='builtin',
                    license_name=str(spec.get('license') or ''),
                    license_declared=bool(spec.get('license')),
                    version=str(spec.get('version') or ''),
                    enabled=True,
                    install_fields={
                        'name_confirmed': 1,
                        'suggested_name': str(spec.get('display_name') or name),
                        'purpose': str(spec.get('summary') or spec.get('description') or ''),
                        'applicable': applicable,
                        'not_applicable': not_applicable,
                        'installed': 1,
                    },
                )
                created.append(name)
            except Exception as exc:  # noqa: BLE001 - 单个元数据行失败不阻断其余
                failed[name] = f'{type(exc).__name__}: {exc}'
                logger.warning('补录内置 Skill 元数据失败：%s（%s）', name, exc)
        return {'created': created, 'failed': failed}

    # ------------------------------------------------------------------ 快照
    @staticmethod
    def _skill_digest(
        name: str,
        revision: str,
        body: str,
        files: list[dict[str, Any]],
        contents: dict[str, str],
    ) -> str:
        """给一次技能发布内容算稳定摘要；正文或附件变化都会换摘要。"""

        source = json.dumps(
            {
                'id': name,
                'revision': revision,
                'body': body,
                'files': files,
                'contents': contents,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(',', ':'),
        )
        return 'sha256:' + hashlib.sha256(source.encode('utf-8')).hexdigest()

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
            'kb_scope': normalized['kb_scope'],
            'preferred_sources': normalized['preferred_sources'],
            'review_profile': normalized['review_profile'],
            'task': normalized['task'],
            'domain': normalized['domain'],
            'license': normalized['license'],
            'version': normalized['version'],
            'deliverable': normalized['deliverable'],
            'roles': normalized['roles'],
            'primary': normalized['primary'],
            'compatible_with': normalized['compatible_with'],
            'excludes': normalized['excludes'],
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
            'digest': ProductSkillService._skill_digest(
                name, str(skill.get('revision') or ''), body, files, contents
            ),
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

    async def record_at_revision(self, name: str, revision: str) -> dict[str, Any] | None:
        """按明确 revision 读取一包，供运行快照钉住路由确认时的版本。"""

        if not str(name or '').strip() or not str(revision or '').strip():
            return None
        repository = self._repository()
        context = await self._context()
        try:
            skill = await repository.get_skill(context, name, revision=revision)
        except Exception as exc:  # noqa: BLE001 - 旧 revision 缺失时按“不可用”降级
            logger.warning('读取技能旧版本失败：%s@%s（%s）', name, revision, exc)
            return None
        if not skill:
            return None
        files, contents = await self._read_package(context, skill)
        actual = str(skill.get('name') or name)
        builtin_spec_map = self._builtin_spec_map()
        package_meta = await self._package_metadata(context, skill)
        package_meta.update(self._route_meta_from_spec(builtin_spec_map.get(actual) or {}))
        enriched = _merge_package_metadata(skill, package_meta)
        record = self._skill_record(enriched, files, contents, self._aliases_for(actual))
        builtin_displays = {
            str(spec['name']): str(spec.get('display_name') or '')
            for spec in self.specs()
            if spec.get('display_name')
        }
        if record.get('source') == 'builtin' and actual in builtin_displays:
            record['name'] = builtin_displays[actual]
        self._apply_name_override(record, actual)
        return record

    async def _package_metadata(
        self,
        context: ExecutionContext,
        skill: dict[str, Any],
    ) -> dict[str, Any]:
        """读取包内 SKILL.md 的 frontmatter，保留 SkillStore 归一后丢掉的字段。"""
        repository = self._repository()
        try:
            result = await repository.read_skill_resource(
                context,
                str(skill['name']),
                'SKILL.md',
                expected_revision=str(skill.get('revision') or '') or None,
            )
        except Exception as exc:  # noqa: BLE001 - 读取失败不阻断目录，只退回已存储元数据
            logger.debug('读取技能包 SKILL.md frontmatter 失败：%s（%s）', skill.get('name'), exc)
            return {}
        content = result.get('content')
        if not isinstance(content, str) or not content:
            return {}
        meta, _body = _parse_frontmatter(content)
        return meta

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
        builtin_spec_map = self._builtin_spec_map()
        builtin_displays = {
            name: str(spec.get('display_name') or '')
            for name, spec in builtin_spec_map.items()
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
            package_meta = await self._package_metadata(context, skill)
            package_meta.update(self._route_meta_from_spec(builtin_spec_map.get(name) or {}))
            enriched = _merge_package_metadata(skill, package_meta)
            record = self._skill_record(enriched, files, contents, aliases)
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
        try:
            await self.catalog(force=True)
        except Exception as exc:  # noqa: BLE001 - 下一次 /api/skills 会重载或显式报错
            logger.warning('保存技能后重建目录快照失败：%s', exc)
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
        try:
            await self.catalog(force=True)
        except Exception as exc:  # noqa: BLE001
            logger.warning('保存技能文件后重建目录快照失败：%s', exc)
        return updated

    async def reload(self) -> None:
        await self.catalog(force=True)


class ProductSkillPreloader:
    """在对话/写作运行前把命中 Skill 正文注入上下文，并冻结本次运行快照。

    T3-1：写作路径按 ``route_plan`` 读取一至多个包（文体/领域/任务），
    在运行开始时把整个目录和每个包的 revision/digest 冻结下来；之后的目录
    变化不影响本次运行。旧调用只传 ``explicit`` 时保持一次一个的旧行为。
    """

    def __init__(self, service: ProductSkillService) -> None:
        self.service = service

    @staticmethod
    def _plan_entries(
        route_plan: Any, skills: Any
    ) -> tuple[list[dict[str, Any]], bool]:
        """返回（待解析项，是否以路由结果为准）。"""

        if isinstance(route_plan, dict):
            rows: list[dict[str, Any]] = []
            for item in route_plan.get('skills') or []:
                if isinstance(item, dict) and str(item.get('id') or '').strip():
                    rows.append(dict(item))
            # 路由明确给出空集合时也必须尊重，不能悄悄回退成按触发词乱选。
            return rows, True
        if isinstance(skills, (list, tuple)) and skills:
            rows = []
            for item in skills:
                if isinstance(item, dict):
                    skill_id = str(item.get('id') or '').strip()
                    if skill_id:
                        rows.append(dict(item))
                else:
                    skill_id = str(item or '').strip()
                    if skill_id:
                        rows.append({'id': skill_id})
            if rows:
                return rows, True
        return [], False

    @staticmethod
    def _catalog_snapshot_id(catalog: dict[str, dict[str, Any]]) -> str:
        source = [
            [name, str(record.get('revision') or ''), str(record.get('digest') or '')]
            for name, record in sorted(catalog.items())
        ]
        digest = hashlib.sha256(
            json.dumps(source, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        ).hexdigest()
        return 'snap-' + digest[:16]

    @staticmethod
    def _row_from_record(
        record: dict[str, Any],
        *,
        role: str,
        reason: str,
        source: str,
        score: Any,
        requested_revision: str = '',
        revision_matched: bool = True,
        confidence: Any = None,
    ) -> dict[str, Any]:
        return {
            'id': str(record.get('id') or ''),
            'name': str(record.get('name') or ''),
            'role': str(role or record.get('kind') or ''),
            'task': list(record.get('task') or []),
            'roles': list(record.get('roles') or []),
            'deliverable': str(record.get('deliverable') or ''),
            'kb_scope': str(record.get('kb_scope') or ''),
            'preferred_sources': str(record.get('preferred_sources') or ''),
            'review_profile': str(record.get('review_profile') or ''),
            'revision': str(record.get('revision') or ''),
            'digest': str(record.get('digest') or ''),
            'requested_revision': str(requested_revision or ''),
            'revision_matched': bool(revision_matched),
            'reason': str(reason or ''),
            'source': str(source or ''),
            'enabled': bool(record.get('enabled', True)),
            'score': score if score is not None else 0,
            'confidence': confidence if confidence is not None else 0,
        }

    async def snapshot(
        self,
        *,
        route_plan: Any = None,
        skills: Any = None,
    ) -> dict[str, Any]:
        """读取一次当前目录并冻结；有明确 revision 的包优先按旧版本读取。"""

        catalog = copy.deepcopy(await self.service.catalog())
        planned, authoritative = self._plan_entries(route_plan, skills)
        rows: list[dict[str, Any]] = []
        missing: list[dict[str, Any]] = []
        for entry in planned:
            wanted = str(entry.get('id') or '').strip()
            requested_revision = str(entry.get('revision') or '').strip()
            record = ProductSkillService._resolve_in(catalog, wanted)
            revision_matched = True
            if requested_revision and (
                record is None or str(record.get('revision') or '') != requested_revision
            ):
                pin_name = str((record or {}).get('id') or wanted)
                pinned = await self.service.record_at_revision(pin_name, requested_revision)
                if pinned:
                    catalog[str(pinned.get('id') or pin_name)] = pinned
                    record = pinned
                else:
                    revision_matched = False
                    if record is not None:
                        missing.append(
                            {
                                'id': wanted,
                                'role': str(entry.get('role') or ''),
                                'kind': 'revision_unavailable',
                                'requested_revision': requested_revision,
                                'reason': (
                                    f'计划版本 {requested_revision} 已不可用，'
                                    '本次使用目录中的当前版本。'
                                ),
                            }
                        )
            if record is None:
                missing.append(
                    {
                        'id': wanted,
                        'role': str(entry.get('role') or ''),
                        'kind': 'missing',
                        'requested_revision': requested_revision,
                        'reason': '技能不在当前目录中，本次未注入。',
                    }
                )
                continue
            if not record.get('enabled', True):
                missing.append(
                    {
                        'id': wanted,
                        'role': str(entry.get('role') or ''),
                        'kind': 'disabled',
                        'requested_revision': requested_revision,
                        'reason': '技能未启用，本次未注入。',
                    }
                )
                continue
            confidence = entry.get('confidence')
            rows.append(
                self._row_from_record(
                    record,
                    role=str(entry.get('role') or ''),
                    reason=str(entry.get('reason') or ''),
                    source=str(entry.get('source') or 'route'),
                    score=(float(confidence) * 100 if confidence is not None else 0),
                    requested_revision=requested_revision,
                    revision_matched=revision_matched,
                    confidence=confidence if confidence is not None else 0,
                )
            )
        meta = {
            'version': 1,
            'authoritative': authoritative,
            'catalog_snapshot': self._catalog_snapshot_id(catalog),
            'route_catalog_snapshot': str(
                (route_plan or {}).get('catalog_snapshot') or ''
            )
            if isinstance(route_plan, dict)
            else '',
            'catalog_size': len(catalog),
            'skills': rows,
            'missing': missing,
        }
        return {'catalog': catalog, 'meta': meta}

    async def prepare(
        self,
        text: str,
        *,
        kind: str = '',
        explicit: str = '',
        route_plan: Any = None,
        skills: Any = None,
    ) -> dict[str, Any]:
        frozen = await self.snapshot(route_plan=route_plan, skills=skills)
        catalog = frozen['catalog']
        meta = frozen['meta']
        selections: list[dict[str, Any]] = []
        if meta.get('authoritative'):
            for row in meta.get('skills') or []:
                record = ProductSkillService._resolve_in(catalog, str(row.get('id') or ''))
                if not record or not record.get('enabled', True):
                    continue
                selections.append(
                    {
                        'id': record.get('id') or '',
                        'name': record.get('name') or '',
                        'body': record.get('body') or '',
                        # 路由选中的包用“由技能路由选中”，用户点名才写“用户指定”。
                        'reason': 'explicit' if row.get('source') == 'user' else 'route',
                        'score': row.get('score') or 0,
                    }
                )
        else:
            with kb_skills.using_catalog(catalog):
                selected = kb_skills.select(text, kind=kind, explicit=explicit)
            if selected:
                selections.append(selected)
                record = ProductSkillService._resolve_in(catalog, str(selected.get('id') or ''))
                meta['skills'] = [
                    self._row_from_record(
                        record or {},
                        role=str((record or {}).get('kind') or ''),
                        reason=str(selected.get('reason') or ''),
                        source='explicit' if selected.get('reason') == 'explicit' else 'auto',
                        score=selected.get('score') or 0,
                    )
                ]
            else:
                meta['skills'] = []
        # T3-2：按任务/文体/领域顺序拼装，逐包做 XML 数据边界与 token 预算；
        # 系统规则、角色提示词和门禁不在本函数里，始终优先于技能正文。
        rows = list(meta.get('skills') or [])
        packages: list[dict[str, Any]] = []
        for index, selection in enumerate(selections):
            body = str(selection.get('body') or '')
            if not body.strip():
                continue
            row = rows[index] if index < len(rows) else {}
            record = ProductSkillService._resolve_in(
                catalog, str(selection.get('id') or '')
            )
            packages.append(
                {
                    'id': selection.get('id') or '',
                    'name': selection.get('name') or '',
                    'body': body,
                    'role': str(
                        row.get('role')
                        or (record or {}).get('kind')
                        or selection.get('kind')
                        or ''
                    ),
                    'reason': selection.get('reason') or '',
                    'revision': str(
                        row.get('revision') or (record or {}).get('revision') or ''
                    ),
                    'digest': str(
                        row.get('digest') or (record or {}).get('digest') or ''
                    ),
                    'source': str(row.get('source') or ''),
                }
            )
        assembled = assemble_skill_injection(packages)
        budget = assembled['budget']
        meta['budget'] = budget
        first = selections[0] if selections else {}
        first_row = (meta.get('skills') or [{}])[0]
        return {
            'id': first.get('id') or '',
            'name': first.get('name') or '',
            'reason': str(first_row.get('reason') or first.get('reason') or ''),
            'score': first.get('score') or 0,
            'text': assembled['text'],
            'catalog': catalog,
            'skills': list(meta.get('skills') or []),
            'snapshot': meta,
            'missing': list(meta.get('missing') or []),
            'budget': budget,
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
