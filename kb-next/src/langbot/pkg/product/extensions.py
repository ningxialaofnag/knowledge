"""产品扩展中心服务（第 18 步）。

只做产品内插件/Skill 的浏览、校验、安装、启停与卸载：

- 静态目录来自 ``builtin/extensions.json``，加载时逐项校验（许可证、兼容范围、
  权限、组件类型、来源 URL、sha256）；校验失败的条目不进入可安装列表。
- 来源只有内置、GitHub/Gitee Release、GitHub/Gitee 仓库与本地 ``.lbpkg``；
  明确不提供市场后台、市场 API 或服务端上传。
- 安装前拒绝无许可证、不兼容、请求越权权限或包含 Page/KnowledgeEngine/Parser
  等产品已清退类别组件的包；原包不做改写，保留原有版权与 NOTICE。
- 插件安装后确认声明权限并启用；启停与卸载复用 Plugin Runtime 的安装状态。
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import sqlalchemy
import yaml
from langbot_plugin.utils.version_compat import check as compatibility_check

from kb_core import config as kb_config

from ..api.application.plugin_capabilities import CAPABILITY_PERMISSIONS
from ..api.application.plugin_permissions import (
    auto_confirm_declared,
    expand_declaration,
    permission_status,
    read_declaration,
)
from ..entity.persistence.plugin import PluginSetting
from ..plugin.archive import inspect_plugin_archive
from ..plugin.compatibility import compatibility
from ..plugin.connector import PluginRuntimeConnector
from ..plugin.management import parse_github_repo_url
from .labels import SKILL_KIND_LABELS, SKILL_SOURCE_LABELS, TOOL_LABELS
from .skills import BUILTIN_ROOT, ProductSkillService
from .version import PRODUCT_VERSION, UPSTREAM_VERSION

logger = logging.getLogger(__name__)

EXTENSION_POLICY_NOTE = (
    '扩展中心列出内置与静态目录中校验通过的扩展（静态目录当前 2 个开源示例插件）；'
    '支持本地 .lbpkg 与技能 zip。准入要求：插件必须声明有效 SPDX 许可证'
    '（如 MIT、Apache-2.0；UNKNOWN/NOASSERTION 与无许可证拒绝），并满足兼容范围与权限；'
    '技能包须声明 license 或随包附 LICENSE。不提供在线市场后台或市场 API。'
)

CATALOG_PATH = BUILTIN_ROOT / 'extensions.json'
LICENSE_DIR = Path(kb_config.find_resource('LICENSES', directory=True))
NOTICE_PATH = Path(kb_config.find_resource('THIRD-PARTY-NOTICES.md'))

ALLOWED_CAPABILITIES = frozenset(CAPABILITY_PERMISSIONS)
ALLOWED_COMPONENT_KINDS = frozenset({
    'Command', 'EventListener', 'Tool', 'Webhook', 'Runner', 'Page',
})
# 知识中枢已替换 LangBot 自带 RAG：KnowledgeEngine/Parser 组件没有可执行映射，
# 与其装上来再恒失败，不如在准入时明确拒绝（2026-12-23 B-23）。
REJECTED_COMPONENT_KINDS = frozenset({'KnowledgeEngine', 'Parser'})
SOURCE_KINDS = frozenset({'builtin', 'repo', 'release'})
ENTRY_KINDS = frozenset({'builtin', 'plugin', 'skill'})
PROVIDERS = frozenset({'github', 'gitee'})
MAX_PACKAGE_BYTES = 30 * 1024 * 1024
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 2000
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
START_TIMEOUT_SECONDS = float(os.environ.get('KB_EXTENSION_START_TIMEOUT', '30') or 30)

_SPDX_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9.+\-]{1,63}$')
_SHA256_RE = re.compile(r'^[0-9a-f]{64}$')
_ENTRY_ID_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{0,63}$')
_GITHUB_HOSTS = (
    'github.com',
    'objects.githubusercontent.com',
    'release-assets.githubusercontent.com',
    'codeload.github.com',
    'api.github.com',
)
_GITEE_HOSTS = ('gitee.com', 'api.gitee.com')


class ExtensionError(RuntimeError):
    """扩展目录、校验或安装失败。"""

    def __init__(self, message: str, code: str = 'extension_error'):
        super().__init__(message)
        self.code = code


# 常见 OSI/SPDX 标识白名单：SPDX 的“格式合法”不等于“许可证存在”，
# 只做正则会让 NOT-A-REAL-LICENSE/Foo 这类任意字符串通过（B-26）。
_SPDX_IDS = frozenset({
    '0BSD', 'AFL-3.0', 'AGPL-3.0-only', 'AGPL-3.0-or-later',
    'Apache-1.1', 'Apache-2.0', 'Artistic-2.0', 'BlueOak-1.0.0',
    'BSD-2-Clause', 'BSD-3-Clause', 'BSD-3-Clause-Clear', 'BSD-4-Clause',
    'BSL-1.0', 'CC-BY-3.0', 'CC-BY-4.0', 'CC-BY-SA-4.0', 'CC0-1.0',
    'CDDL-1.0', 'CECILL-2.1', 'ECL-2.0', 'EPL-1.0', 'EPL-2.0',
    'EUPL-1.1', 'EUPL-1.2', 'GPL-2.0-only', 'GPL-2.0-or-later',
    'GPL-3.0-only', 'GPL-3.0-or-later', 'ISC', 'LGPL-2.1-only',
    'LGPL-2.1-or-later', 'LGPL-3.0-only', 'LGPL-3.0-or-later',
    'LPPL-1.3c', 'MIT', 'MIT-0', 'MPL-1.1', 'MPL-2.0', 'MS-PL',
    'NCSA', 'OFL-1.1', 'OSL-3.0', 'PostgreSQL', 'PSF-2.0', 'Python-2.0',
    'Ruby', 'SGI-B-2.0', 'Sleepycat', 'Unicode-3.0', 'Unicode-DFS-2016',
    'Unlicense', 'UPL-1.0', 'W3C', 'WTFPL', 'X11', 'Xnet', 'Zlib',
    'ZPL-2.1',
})


def valid_license(value: Any) -> bool:
    text = str(value or '').strip()
    if not text or text.upper() in {'UNKNOWN', 'NOASSERTION', 'NONE', 'PROPRIETARY', 'CUSTOM'}:
        return False
    return bool(_SPDX_RE.fullmatch(text)) and text in _SPDX_IDS


def _required_text(entry: dict, key: str, limit: int = 500) -> str:
    value = entry.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'缺少字段 {key}')
    text = value.strip()
    if len(text) > limit:
        raise ValueError(f'字段 {key} 过长')
    return text


def _validate_url(entry: dict) -> None:
    source = entry['source']
    if source == 'builtin':
        return
    provider = str(entry.get('provider') or '').strip().lower()
    if provider not in PROVIDERS:
        raise ValueError('provider 必须是 github 或 gitee')
    entry['provider'] = provider
    url = _required_text(entry, 'url', 2000)
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.username or parsed.password:
        raise ValueError('url 必须是 HTTPS 且不能带账号密码')
    host = (parsed.hostname or '').lower()
    if provider == 'github' and host != 'github.com':
        raise ValueError('GitHub 来源只接受 github.com')
    if provider == 'gitee' and host != 'gitee.com':
        raise ValueError('Gitee 来源只接受 gitee.com')
    path = parsed.path
    if source == 'release':
        if not any(
            marker in path
            for marker in ('/releases/tag/', '/releases/download/', '/releases/attach_files/')
        ):
            raise ValueError('release 来源 URL 必须指向 releases/tag、releases/download 或 releases/attach_files 资源')
        if not entry.get('sha256'):
            raise ValueError('Release 条目必须提供 sha256（用于校验发布包）')
    elif source == 'repo':
        if provider == 'github':
            if parse_github_repo_url(url) is None:
                raise ValueError('GitHub 仓库 URL 无效')
        else:
            match = re.fullmatch(r'/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/?', path)
            if not match:
                raise ValueError('Gitee 仓库 URL 无效')
            if match.group(1) == '.' or match.group(2) == '.':
                raise ValueError('Gitee 仓库 URL 无效')
        ref = _required_text(entry, 'ref', 200)
        if any(char in ref for char in ('\x00', '\\', ' ', '..')) or ref.startswith('/'):
            raise ValueError('ref 无效')
        subdir = str(entry.get('subdir') or '').strip()
        if subdir and (subdir.startswith('/') or any(part in {'', '.', '..'} for part in subdir.split('/'))):
            raise ValueError('subdir 无效')


def validate_catalog_entry(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError('条目必须是对象')
    entry = dict(raw)
    entry_id = _required_text(entry, 'id', 64)
    if not _ENTRY_ID_RE.fullmatch(entry_id):
        raise ValueError('id 只能使用小写字母、数字、点、下划线和连字符')
    entry['id'] = entry_id
    entry['name'] = _required_text(entry, 'name', 120)
    kind = _required_text(entry, 'kind', 20).lower()
    if kind not in ENTRY_KINDS:
        raise ValueError('kind 必须是 builtin/plugin/skill')
    entry['kind'] = kind
    source = _required_text(entry, 'source', 20).lower()
    if source not in SOURCE_KINDS:
        raise ValueError('source 必须是 builtin/repo/release')
    entry['source'] = source
    if source == 'builtin' and kind != 'builtin':
        raise ValueError('source=builtin 时 kind 必须是 builtin')
    if source != 'builtin' and kind == 'builtin':
        raise ValueError('kind=builtin 时 source 必须是 builtin')
    entry['version'] = _required_text(entry, 'version', 80)
    license_name = _required_text(entry, 'license', 80)
    if not valid_license(license_name):
        raise ValueError('license 必须是有效的 SPDX 标识（禁止 UNKNOWN/NOASSERTION）')
    entry['license'] = license_name
    entry['description'] = _required_text(entry, 'description', 2000)
    for key in ('author', 'plugin_name', 'asset', 'icon'):
        value = entry.get(key)
        if value is not None and (not isinstance(value, str) or len(value) > 500):
            raise ValueError(f'{key} 无效')
    core = entry.get('core')
    if not isinstance(core, dict) or not isinstance(core.get('min'), str) or not core['min'].strip():
        raise ValueError('缺少 core 兼容范围（min 必填）')
    if '*' in str(core.get('max') or '') or '?' in str(core.get('max') or ''):
        raise ValueError('core.max 不支持通配符，请使用 x 版本段')
    status = compatibility_check({'metadata': {'compatibility': {'langbot': core}}}, UPSTREAM_VERSION)
    if status.get('status') != 'compatible':
        raise ValueError(f'与当前核心 {UPSTREAM_VERSION} 不兼容（{status.get("status")}）')
    entry['core'] = {'min': core['min'], 'max': core.get('max', '')}
    permissions = entry.get('permissions') or []
    if not isinstance(permissions, list) or any(not isinstance(item, str) for item in permissions):
        raise ValueError('permissions 必须是字符串数组')
    unsupported = sorted({name for name in permissions if name not in ALLOWED_CAPABILITIES})
    if unsupported:
        raise ValueError(f'包含不支持或已清退的权限：{unsupported}')
    entry['permissions'] = sorted(set(permissions))
    components = entry.get('components') or []
    if not isinstance(components, list) or any(not isinstance(item, str) for item in components):
        raise ValueError('components 必须是字符串数组')
    bad_components = sorted({name for name in components if name not in ALLOWED_COMPONENT_KINDS})
    if bad_components:
        raise ValueError(f'包含不支持的组件类别：{bad_components}')
    entry['components'] = sorted(set(components))
    sha256 = entry.get('sha256')
    if sha256 is not None:
        if not isinstance(sha256, str) or not _SHA256_RE.fullmatch(sha256.lower()):
            raise ValueError('sha256 必须是 64 位十六进制')
        entry['sha256'] = sha256.lower()
    _validate_url(entry)
    return entry


def load_catalog(path: Path | str | None = None) -> tuple[list[dict], list[dict]]:
    path = Path(path or CATALOG_PATH)
    try:
        raw = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        return [], [{'id': '', 'reason': f'静态目录读取失败：{type(exc).__name__}'}]
    rows = raw.get('extensions') if isinstance(raw, dict) else raw
    if not isinstance(rows, list):
        return [], [{'id': '', 'reason': '静态目录必须包含 extensions 数组'}]
    entries: list[dict] = []
    invalid: list[dict] = []
    seen: set[str] = set()
    for item in rows:
        raw_id = str(item.get('id') or '') if isinstance(item, dict) else ''
        try:
            entry = validate_catalog_entry(item)
            if entry['id'] in seen:
                raise ValueError(f'重复 id：{entry["id"]}')
            seen.add(entry['id'])
            entries.append(entry)
        except ValueError as exc:
            invalid.append({'id': raw_id, 'reason': str(exc)[:300]})
    return entries, invalid


def _tool_names_from_components(components: list) -> list[str]:
    names = []
    for component in components or []:
        manifest = (((component or {}).get('manifest') or {}).get('manifest') or {})
        if manifest.get('kind') != 'Tool':
            continue
        name = str((manifest.get('metadata') or {}).get('name') or '')
        if name:
            names.append(name)
    return sorted(set(names))


def _tool_names_from_package(file_bytes: bytes) -> list[str]:
    names = []
    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes)) as archive:
            for item in archive.infolist():
                if item.is_dir() or not item.filename.lower().endswith(('.yaml', '.yml')):
                    continue
                if item.file_size > 1024 * 1024:
                    continue
                try:
                    data = yaml.safe_load(archive.read(item.filename).decode('utf-8', errors='ignore'))
                except Exception:  # noqa: BLE001 - 坏组件清单不阻断卸载清理
                    continue
                if not isinstance(data, dict) or data.get('kind') != 'Tool':
                    continue
                metadata = data.get('metadata') if isinstance(data.get('metadata'), dict) else {}
                name = str(metadata.get('name') or '').strip()
                if name:
                    names.append(name)
    except (zipfile.BadZipFile, OSError):
        return []
    return sorted(set(names))


def _parse_repo(url: str) -> tuple[str, str, str]:
    parsed = urlsplit(url)
    host = (parsed.hostname or '').lower()
    parts = [part for part in parsed.path.split('/') if part]
    if host == 'github.com':
        if len(parts) < 2:
            raise ExtensionError('GitHub 仓库 URL 无效', 'extension_url_invalid')
        return 'github', parts[0], parts[1].removesuffix('.git')
    if host == 'gitee.com':
        if len(parts) < 2:
            raise ExtensionError('Gitee 仓库 URL 无效', 'extension_url_invalid')
        return 'gitee', parts[0], parts[1].removesuffix('.git')
    raise ExtensionError('不支持的扩展来源域名', 'extension_url_invalid')


def _archive_plugin_root(extracted: Path) -> Path:
    roots = [path for path in extracted.iterdir() if path.is_dir()]
    files = [path for path in extracted.iterdir() if path.is_file()]
    if len(roots) == 1 and not files:
        return roots[0]
    return extracted


def _safe_extract_zip(data: bytes) -> Path:
    temporary = Path(tempfile.mkdtemp(prefix='kb-ext-archive-'))
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = archive.infolist()
            if not members or len(members) > MAX_ARCHIVE_ENTRIES:
                raise ExtensionError('扩展归档条目数量非法', 'extension_archive_invalid')
            total = 0
            for member in members:
                if member.is_dir():
                    continue
                if member.flag_bits & 0x1:
                    raise ExtensionError('不支持加密的扩展归档', 'extension_archive_invalid')
                name = member.filename.replace('\\', '/')
                parts = name.split('/')
                if name.startswith('/') or any(part in {'..', ''} for part in parts) or '\x00' in name:
                    raise ExtensionError('扩展归档包含越界路径', 'extension_archive_invalid')
                if member.file_size > MAX_PACKAGE_BYTES or total + member.file_size > MAX_ARCHIVE_BYTES:
                    raise ExtensionError('扩展归档体积过大', 'extension_archive_invalid')
                total += member.file_size
                target = (temporary / name).resolve()
                if not target.is_relative_to(temporary.resolve()):
                    raise ExtensionError('扩展归档包含越界路径', 'extension_archive_invalid')
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as source, target.open('wb') as sink:
                    shutil.copyfileobj(source, sink)
        return temporary
    except zipfile.BadZipFile as exc:
        shutil.rmtree(temporary, ignore_errors=True)
        raise ExtensionError('扩展归档不是有效 ZIP', 'extension_archive_invalid') from exc
    except Exception:
        shutil.rmtree(temporary, ignore_errors=True)
        raise


def _canonical_zip(data: bytes) -> bytes:
    """Rewrite zip metadata to fixed timestamps so a pinned repo ref has a stable sha256."""

    buffer = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(
        buffer, 'w', zipfile.ZIP_DEFLATED
    ) as target:
        for item in source.infolist():
            info = zipfile.ZipInfo(item.filename, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = item.compress_type
            info.external_attr = item.external_attr
            info.internal_attr = item.internal_attr
            info.create_system = item.create_system
            info.flag_bits = item.flag_bits & ~0x1
            target.writestr(info, source.read(item.filename))
    return buffer.getvalue()


def _build_plugin_from_tree(root: Path) -> bytes:
    if not (root / 'manifest.yaml').is_file() and not (root / 'manifest.yml').is_file():
        raise ExtensionError('扩展包缺少 manifest.yaml', 'extension_archive_invalid')
    build_dir = Path(tempfile.mkdtemp(prefix='kb-ext-build-'))
    destination = build_dir / 'plugin.lbpkg'
    try:
        return _canonical_zip(_run_build_subprocess(root, destination))
    finally:
        shutil.rmtree(build_dir, ignore_errors=True)


def _run_build_subprocess(root: Path, destination: Path) -> bytes:
    import subprocess

    try:
        subprocess.run(
            [sys.executable, '-I', '-m', 'langbot.pkg.plugin.github_archive', str(destination)],
            cwd=str(root),
            check=True,
            timeout=120,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except Exception as exc:
        raise ExtensionError(f'无法从仓库源码生成 .lbpkg：{type(exc).__name__}', 'extension_build_failed') from exc
    if not destination.is_file():
        raise ExtensionError('仓库源码未生成 .lbpkg', 'extension_build_failed')
    return destination.read_bytes()


class ExtensionCenter:
    def __init__(
        self,
        ap,
        *,
        catalog_path: Path | str | None = None,
        fetch_bytes=None,
        fetch_json=None,
        build_package=None,
    ) -> None:
        self.ap = ap
        self.catalog_path = Path(catalog_path) if catalog_path else CATALOG_PATH
        self._fetch_bytes = fetch_bytes
        self._fetch_json = fetch_json
        self._build_package = build_package
        self._catalog_cache: tuple[float, list[dict], list[dict]] | None = None

    # ------------------------------------------------------------------ 基础
    def catalog(self) -> tuple[list[dict], list[dict]]:
        try:
            mtime = self.catalog_path.stat().st_mtime
        except OSError:
            return [], [{'id': '', 'reason': '静态目录不存在'}]
        if self._catalog_cache and self._catalog_cache[0] == mtime:
            return self._catalog_cache[1], self._catalog_cache[2]
        entries, invalid = load_catalog(self.catalog_path)
        self._catalog_cache = (mtime, entries, invalid)
        return entries, invalid

    async def _binding(self):
        return await self.ap.workspace_service.get_local_execution_binding()

    async def _execution(self):
        from ..api.context import ExecutionContext
        from ..utils import constants

        binding = await self._binding()
        return ExecutionContext(
            instance_uuid=constants.instance_id,
            workspace_uuid=str(binding.workspace_uuid),
            placement_generation=int(binding.placement_generation),
        )

    def _connector(self) -> PluginRuntimeConnector:
        connector = getattr(self.ap, 'plugin_connector', None)
        if connector is None:
            raise ExtensionError('插件运行时尚未就绪', 'extension_runtime_unavailable')
        return connector

    def _runtime(self) -> dict:
        connector = getattr(self.ap, 'plugin_connector', None)
        enabled = bool(getattr(connector, 'is_enable_plugin', False)) if connector else False
        connected = False
        if connector is not None and enabled:
            try:
                connected = bool(connector._runtime_available())
            except Exception:
                connected = False
        return {'enabled': enabled, 'connected': connected}

    def _require_runtime(self) -> PluginRuntimeConnector:
        connector = self._connector()
        state = self._runtime()
        if not state['enabled']:
            raise ExtensionError('插件运行时未启用（plugin.enable=false）', 'extension_runtime_disabled')
        if not state['connected']:
            raise ExtensionError('插件运行时尚未连接，请稍后重试', 'extension_runtime_unavailable')
        return connector

    async def _setting(self, author: str, name: str) -> PluginSetting | None:
        binding = await self._binding()
        result = await self.ap.persistence_mgr.execute_async(
            sqlalchemy.select(PluginSetting).where(
                PluginSetting.workspace_uuid == str(binding.workspace_uuid),
                PluginSetting.plugin_author == author,
                PluginSetting.plugin_name == name,
            )
        )
        row = result.first()
        if row is None:
            return None
        if isinstance(row[0], PluginSetting):
            return row[0]
        return PluginSetting(**dict(row._mapping))

    async def _context(self):
        webchat = getattr(self.ap, 'product_web_chat', None)
        if webchat is None or not hasattr(webchat, '_request_context'):
            raise ExtensionError('产品对话服务尚未就绪', 'extension_runtime_unavailable')
        return await webchat._request_context()

    # ------------------------------------------------------------------ 下载/解析
    async def _http_bytes(self, url: str, *, max_bytes: int = MAX_PACKAGE_BYTES, json_mode: bool = False) -> bytes:
        parsed = urlsplit(url)
        host = (parsed.hostname or '').lower()
        if parsed.scheme != 'https' or parsed.username or parsed.password:
            raise ExtensionError('下载地址必须是 HTTPS 且不含账号密码', 'extension_download_invalid')
        allowed = (
            host in _GITHUB_HOSTS
            or host.endswith('.githubusercontent.com')
            or host in _GITEE_HOSTS
            or host.endswith('.gitee.com')
        )
        if not allowed:
            raise ExtensionError(f'不信任的下载域名：{host}', 'extension_download_invalid')
        headers = {'Accept-Encoding': 'identity', 'User-Agent': f'KnowledgeHub/{PRODUCT_VERSION}'}
        if json_mode:
            headers['Accept'] = 'application/json'
        async with httpx.AsyncClient(trust_env=False, timeout=30, follow_redirects=False) as client:
            current = url
            for _ in range(6):
                async with client.stream('GET', current, headers=headers) as response:
                    if response.has_redirect_location:
                        current = str(response.url.join(response.headers['location']))
                        target = urlsplit(current)
                        target_host = (target.hostname or '').lower()
                        if target.scheme != 'https' or not (
                            target_host in _GITHUB_HOSTS
                            or target_host.endswith('.githubusercontent.com')
                            or target_host in _GITEE_HOSTS
                            or target_host.endswith('.gitee.com')
                        ):
                            raise ExtensionError('下载被重定向到不信任的域名', 'extension_download_invalid')
                        continue
                    response.raise_for_status()
                    data = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=16384):
                        if len(data) + len(chunk) > max_bytes:
                            raise ExtensionError('下载文件超过大小上限', 'extension_download_too_large')
                        data.extend(chunk)
                    return bytes(data)
        raise ExtensionError('下载重定向次数过多', 'extension_download_invalid')

    async def _download_bytes(self, url: str) -> bytes:
        if self._fetch_bytes is not None:
            return await self._fetch_bytes(url)
        return await self._http_bytes(url)

    async def _download_json(self, url: str) -> Any:
        if self._fetch_json is not None:
            return await self._fetch_json(url)
        data = await self._http_bytes(url, max_bytes=MAX_JSON_BYTES, json_mode=True)
        try:
            return json.loads(data.decode('utf-8'))
        except ValueError as exc:
            raise ExtensionError('Release 元数据不是合法 JSON', 'extension_release_invalid') from exc

    async def _resolve_release_asset(self, entry: dict) -> tuple[bytes, dict]:
        provider = entry.get('provider') or ''
        url = entry['url']
        parsed_provider, owner, repo = _parse_repo(url)
        if parsed_provider != provider:
            raise ExtensionError('Release 来源与 provider 不一致', 'extension_url_invalid')
        path = urlsplit(url).path
        expected = entry.get('sha256')
        if not isinstance(expected, str) or not _SHA256_RE.fullmatch(expected.lower()):
            raise ExtensionError('Release 条目缺少有效 sha256', 'extension_sha256_invalid')
        asset_name = str(entry.get('asset') or '').strip()
        if '/releases/download/' in path or '/releases/attach_files/' in path:
            data = await self._download_bytes(url)
            self._verify_sha256(expected, data)
            if not asset_name:
                asset_name = path.rsplit('/', 1)[-1] if '/download/' in path else ''
            return data, {'tag': '', 'asset': asset_name}
        if '/releases/tag/' not in path:
            raise ExtensionError('Release URL 必须是 tag 页或直接下载资源', 'extension_url_invalid')
        tag = path.split('/releases/tag/', 1)[1].split('/', 1)[0]
        if not tag:
            raise ExtensionError('Release URL 缺少版本标签', 'extension_url_invalid')
        if provider == 'github':
            api = f'https://api.github.com/repos/{owner}/{repo}/releases/tags/{tag}'
        else:
            api = f'https://gitee.com/api/v5/repos/{owner}/{repo}/releases/{tag}'
        metadata = await self._download_json(api)
        if not isinstance(metadata, dict):
            raise ExtensionError('Release 元数据格式错误', 'extension_release_invalid')
        assets = metadata.get('assets') if isinstance(metadata.get('assets'), list) else []
        candidates = [
            item for item in assets
            if isinstance(item, dict) and str(item.get('name') or '').lower().endswith('.lbpkg')
        ]
        if asset_name:
            candidates = [item for item in candidates if str(item.get('name') or '') == asset_name]
        if not candidates:
            raise ExtensionError('Release 中没有找到 .lbpkg 发布物', 'extension_release_missing_asset')
        chosen = candidates[0]
        asset_url = str(chosen.get('browser_download_url') or '').strip()
        if not asset_url:
            raise ExtensionError('Release 资源缺少下载地址', 'extension_release_invalid')
        digest = str(chosen.get('digest') or '')
        if digest.startswith('sha256:') and digest.removeprefix('sha256:').lower() != expected.lower():
            raise ExtensionError('Release 元数据摘要与静态目录不一致', 'extension_sha256_mismatch')
        data = await self._download_bytes(asset_url)
        self._verify_sha256(expected, data)
        return data, {'tag': tag, 'asset': str(chosen.get('name') or '')}

    def _verify_sha256(self, expected, data: bytes) -> None:
        if not isinstance(expected, str) or not _SHA256_RE.fullmatch(expected.lower()):
            raise ExtensionError('sha256 无效', 'extension_sha256_invalid')
        actual = hashlib.sha256(data).hexdigest()
        if actual != expected.lower():
            raise ExtensionError('发布包 sha256 与静态目录不一致', 'extension_sha256_mismatch')

    async def _resolve_repo_package(self, entry: dict) -> tuple[bytes, dict]:
        provider, owner, repo = _parse_repo(entry['url'])
        if provider != entry.get('provider'):
            raise ExtensionError('仓库来源与 provider 不一致', 'extension_url_invalid')
        ref = entry['ref']
        subdir = str(entry.get('subdir') or '').strip()
        if self._build_package is not None:
            data = await self._build_package(provider, owner, repo, ref, subdir)
            return data, {'tag': ref, 'subdir': subdir}
        if provider == 'github':
            archive_url = f'https://codeload.github.com/{owner}/{repo}/zip/{ref}'
        else:
            archive_url = f'https://gitee.com/{owner}/{repo}/archive/{ref}.zip'
        data = await self._download_bytes(archive_url)
        extracted = _safe_extract_zip(data)
        try:
            root = _archive_plugin_root(extracted)
            if subdir:
                base_root = root
                root = (root / subdir).resolve()
                if not root.is_dir() or base_root.resolve() not in root.parents:
                    raise ExtensionError('仓库中找不到声明的插件目录', 'extension_repo_subdir_missing')
            package = await asyncio.to_thread(_build_plugin_from_tree, root)
            return package, {'tag': ref, 'subdir': subdir}
        finally:
            shutil.rmtree(extracted, ignore_errors=True)

    async def resolve_entry(self, entry: dict) -> tuple[bytes, dict]:
        if entry['source'] == 'builtin':
            raise ExtensionError('内置扩展随产品提供，无需安装', 'extension_builtin')
        if entry['source'] == 'release':
            data, info = await self._resolve_release_asset(entry)
            return data, {
                'source': 'release',
                'source_url': entry['url'],
                'tag': info.get('tag', ''),
                'asset': info.get('asset', ''),
            }
        if entry['source'] == 'repo':
            data, info = await self._resolve_repo_package(entry)
            return data, {
                'source': 'repo',
                'source_url': entry['url'],
                'ref': info.get('tag', ''),
                'subdir': info.get('subdir', ''),
            }
        raise ExtensionError('不支持的扩展来源', 'extension_source_unsupported')

    # ------------------------------------------------------------------ 校验
    def inspect_plugin(
        self, file_bytes: bytes, *, catalog_entry: dict | None = None, require_license: bool = True
    ) -> dict:
        if not file_bytes:
            raise ExtensionError('插件包为空', 'extension_package_invalid')
        if len(file_bytes) > MAX_PACKAGE_BYTES:
            raise ExtensionError('插件包超过大小上限', 'extension_package_too_large')
        try:
            inspection = inspect_plugin_archive(file_bytes, require_manifest=True)
        except (zipfile.BadZipFile, ValueError, OSError) as exc:
            raise ExtensionError(f'插件包不是有效的 .lbpkg：{exc}', 'extension_package_invalid') from exc
        manifest = inspection.manifest
        if not isinstance(manifest, dict) or manifest.get('kind') != 'Plugin':
            raise ExtensionError('插件包 manifest 不是 Plugin 类型', 'extension_package_invalid')
        metadata = manifest.get('metadata') if isinstance(manifest.get('metadata'), dict) else {}
        spec = manifest.get('spec') if isinstance(manifest.get('spec'), dict) else {}
        author = str(metadata.get('author') or '').strip()
        name = str(metadata.get('name') or '').strip()
        version = str(metadata.get('version') or '').strip()
        if not author or not name or not version:
            raise ExtensionError('插件包缺少 author/name/version', 'extension_package_invalid')
        license_name = str(metadata.get('license') or '').strip()
        if not license_name and catalog_entry:
            license_name = str(catalog_entry.get('license') or '').strip()
        if require_license and not valid_license(license_name):
            raise ExtensionError('插件缺少明确的开源许可证（metadata.license 或静态目录）', 'extension_license_missing')
        compat_manifest = manifest
        if catalog_entry and catalog_entry.get('core') and not metadata.get('compatibility'):
            compat_metadata = {**metadata, 'compatibility': {'langbot': catalog_entry['core']}}
            compat_manifest = {**manifest, 'metadata': compat_metadata}
        status = compatibility(compat_manifest)
        if status.get('status') in {'invalid', 'incompatible'}:
            raise ExtensionError(f'插件与当前核心不兼容（{status.get("status")}）', 'extension_incompatible')
        components_raw = spec.get('components')
        components = list(components_raw.keys()) if isinstance(components_raw, dict) else []
        rejected = [kind for kind in components if kind not in ALLOWED_COMPONENT_KINDS]
        if rejected:
            raise ExtensionError(f'插件包含已清退或不支持的组件类别：{rejected}', 'extension_component_rejected')
        try:
            declaration = read_declaration(manifest)
        except Exception as exc:
            raise ExtensionError(f'插件权限声明无效：{exc}', 'extension_permission_invalid') from exc
        declared_caps = sorted((declaration or {}).get('capabilities') or [])
        unsupported_declared = [cap for cap in declared_caps if cap not in ALLOWED_CAPABILITIES]
        if unsupported_declared:
            raise ExtensionError(
                f'插件请求了不支持或已清退的权限：{unsupported_declared}', 'extension_permission_rejected'
            )
        if declaration is not None:
            try:
                expand_declaration(self.ap, declaration)
            except Exception as exc:
                raise ExtensionError(f'插件权限声明无效：{exc}', 'extension_permission_invalid') from exc
        if declaration is None:
            declared_caps = list((catalog_entry or {}).get('permissions') or [])
        unsupported = [cap for cap in declared_caps if cap not in ALLOWED_CAPABILITIES]
        if unsupported:
            raise ExtensionError(f'插件请求了不支持或已清退的权限：{unsupported}', 'extension_permission_rejected')
        if catalog_entry:
            catalog_permissions = list(catalog_entry.get('permissions') or [])
            catalog_bad = [cap for cap in catalog_permissions if cap not in ALLOWED_CAPABILITIES]
            if catalog_bad:
                raise ExtensionError(f'静态目录声明了不支持的权限：{catalog_bad}', 'extension_permission_rejected')
        return {
            'author': author,
            'name': name,
            'version': version,
            'license': license_name,
            'compatibility': status,
            'components': sorted(components),
            'permissions': declared_caps,
            'permission_declared': declaration is not None,
            'catalog_id': str((catalog_entry or {}).get('id') or ''),
            'sha256': hashlib.sha256(file_bytes).hexdigest(),
        }

    # ------------------------------------------------------------------ 安装/启停/卸载
    async def install_plugin_bytes(
        self, file_bytes: bytes, *, catalog_entry: dict | None = None, origin: dict | None = None
    ) -> dict:
        connector = self._require_runtime()
        inspection = self.inspect_plugin(file_bytes, catalog_entry=catalog_entry)
        existed_before = await self._setting(inspection['author'], inspection['name']) is not None
        origin = origin or {'source': 'local', 'source_url': 'upload'}
        from langbot_plugin.runtime.plugin.mgr import PluginInstallSource

        install_info = {
            'plugin_author': inspection['author'],
            'plugin_name': inspection['name'],
            'plugin_version': inspection['version'],
            'plugin_file': file_bytes,
            'license': inspection['license'],
            'extension_catalog_id': inspection['catalog_id'],
            'extension_source': origin.get('source', 'local'),
            'extension_source_url': str(origin.get('source_url') or '')[:2000],
        }
        try:
            await connector.install_plugin(PluginInstallSource.LOCAL, install_info)
        except Exception as exc:
            raise ExtensionError(f'安装失败：{str(exc)[:300]}', 'extension_install_failed') from exc
        setting = await self._setting(inspection['author'], inspection['name'])
        if setting is None:
            raise ExtensionError('安装后未找到插件记录', 'extension_install_failed')
        try:
            context = await self._context()
            await auto_confirm_declared(self.ap, context, setting)
        except Exception as exc:
            await self._rollback_startup(connector, inspection['author'], inspection['name'], existed_before)
            raise ExtensionError(f'安装后确认权限失败：{str(exc)[:300]}', 'extension_activate_failed') from exc
        try:
            await self._wait_ready(connector, inspection['author'], inspection['name'])
        except ExtensionError:
            await self._rollback_startup(connector, inspection['author'], inspection['name'], existed_before)
            raise
        plugin_id = f"{inspection['author']}/{inspection['name']}"
        row = await self.plugin_row(inspection['author'], inspection['name']) or {'id': plugin_id}
        self._audit('extension.install', plugin_id, ['license', 'permissions', 'components', 'source', 'sha256'])
        return row

    async def _rollback_startup(self, connector, author: str, name: str, existed_before: bool) -> None:
        """启动/激活失败时回滚：新装卸载；升级至少停用，避免假称启用。"""

        try:
            if existed_before:
                await connector.set_plugin_enabled(author, name, False)
            else:
                await connector.delete_plugin(author, name, delete_data=True)
            self._audit('extension.rollback', f'{author}/{name}', ['startup_failed'])
        except Exception as exc:  # noqa: BLE001 - 回滚失败只记录，不让原始错误被覆盖
            logger.warning('扩展启动失败回滚未完整完成：%s/%s %s', author, name, exc)

    async def _wait_ready(self, connector, author: str, name: str) -> None:
        waiter = getattr(connector, '_wait_for_installed_plugin_ready', None)
        if not callable(waiter):
            return
        timeout = START_TIMEOUT_SECONDS
        try:
            await asyncio.wait_for(waiter(author, name, None, timeout=timeout), timeout=timeout + 10)
        except Exception as exc:  # noqa: BLE001 - 启动失败时由运行时状态如实反映
            logger.warning('插件 %s/%s 启动等待失败：%s', author, name, exc)
            raise ExtensionError(f'插件已安装但启动失败：{str(exc)[:300]}', 'extension_start_failed') from exc

    async def install_entry(self, entry_id: str) -> dict:
        entries, _invalid = self.catalog()
        entry = next((item for item in entries if item['id'] == entry_id), None)
        if entry is None:
            raise ExtensionError('静态目录中没有这个扩展', 'extension_not_found')
        if entry['source'] == 'builtin':
            raise ExtensionError('内置扩展无需安装', 'extension_builtin')
        if entry['kind'] != 'plugin':
            raise ExtensionError('当前只支持安装插件类型扩展', 'extension_kind_unsupported')
        data, origin = await self.resolve_entry(entry)
        if entry.get('sha256') and entry['source'] == 'repo':
            self._verify_sha256(entry['sha256'], data)
        return await self.install_plugin_bytes(data, catalog_entry=entry, origin=origin)

    async def install_upload(self, file_bytes: bytes, filename: str) -> dict:
        if not filename.lower().endswith('.lbpkg'):
            raise ExtensionError('只接受 .lbpkg 插件包', 'extension_package_invalid')
        return await self.install_plugin_bytes(
            file_bytes, origin={'source': 'local', 'source_url': f'upload:{filename}'}
        )

    async def set_plugin_enabled(self, plugin_id: str, enabled: bool) -> dict:
        author, name = self._split_plugin_id(plugin_id)
        connector = self._require_runtime()
        setting = await self._setting(author, name)
        if setting is None:
            raise ExtensionError('插件尚未安装', 'extension_not_found')
        if getattr(setting, 'tombstoned_at', None):
            raise ExtensionError('插件已下架，不能启停', 'extension_unavailable')
        try:
            pending = bool(permission_status(self.ap, setting).get('pending_confirmation'))
            if enabled and pending:
                context = await self._context()
                await auto_confirm_declared(self.ap, context, setting)
            else:
                await connector.set_plugin_enabled(author, name, bool(enabled))
            if enabled:
                try:
                    await self._wait_ready(connector, author, name)
                except ExtensionError:
                    try:
                        await connector.set_plugin_enabled(author, name, False)
                    except Exception as exc:  # noqa: BLE001 - 回退失败不覆盖启动错误
                        logger.warning('启用失败后停用回退失败：%s/%s %s', author, name, exc)
                    raise
        except ExtensionError:
            raise
        except Exception as exc:
            raise ExtensionError(f'启停失败：{str(exc)[:300]}', 'extension_toggle_failed') from exc
        self._audit('extension.toggle', plugin_id, ['enabled'])
        return await self.plugin_row(author, name) or {'id': plugin_id, 'enabled': bool(enabled)}

    async def uninstall_plugin(self, plugin_id: str) -> dict:
        author, name = self._split_plugin_id(plugin_id)
        connector = self._require_runtime()
        setting = await self._setting(author, name)
        if setting is None:
            raise ExtensionError('插件尚未安装', 'extension_not_found')
        try:
            tools: list[str] = []
            if setting.enabled:
                info = await connector.get_plugin_info(author, name)
                tools = _tool_names_from_components((info or {}).get('components') or [])
            if not tools:
                package = await connector.get_installed_plugin_package(author, name)
                tools = _tool_names_from_package((package or {}).get('package') or b'')
            await self._detach_chat_tools(tools)
        except Exception as exc:  # noqa: BLE001 - 清理挂接失败不阻断卸载
            logger.warning('卸载前清理对话助手工具失败：%s', exc)
        try:
            await connector.delete_plugin(author, name, delete_data=False)
        except Exception as exc:
            raise ExtensionError(f'卸载失败：{str(exc)[:300]}', 'extension_uninstall_failed') from exc
        await self._revoke_writing_authorization(plugin_id)
        self._audit('extension.uninstall', plugin_id, ['plugin_id'])
        return {'id': plugin_id, 'removed': True}

    async def install_skill_zip(
        self,
        file_bytes: bytes,
        filename: str,
        *,
        source: str = 'user',
        prepared: bool = False,
        name: str = '',
        actor: str = 'local-service',
    ) -> dict:
        if not filename.lower().endswith('.zip'):
            raise ExtensionError('技能只接受 .zip 包', 'extension_skill_invalid')
        if not file_bytes or len(file_bytes) > MAX_PACKAGE_BYTES:
            raise ExtensionError('技能包大小非法', 'extension_skill_invalid')
        analysis: dict[str, Any] | None = None
        try:
            if prepared:
                rewritten = file_bytes
                skill_name = str(name or '').strip()
                if not skill_name:
                    raise ExtensionError('技能包缺少 name', 'extension_skill_invalid')
                name = skill_name
            else:
                from .skill_install import SkillInstallError, analyze_skill_package

                try:
                    analysis = analyze_skill_package(
                        file_bytes, content_type='application/zip', filename=filename
                    )
                except SkillInstallError as exc:
                    raise self._upload_skill_error(exc) from exc
                rewritten, name = self._prepare_skill_zip(file_bytes, source=source)
                if str(analysis.get('name') or '') != name:
                    raise ExtensionError('技能包 name 在重写后不一致', 'extension_skill_invalid')
        except ExtensionError:
            raise
        except Exception as exc:
            raise ExtensionError(f'技能包无效：{type(exc).__name__}', 'extension_skill_invalid') from exc
        service = self._skills_service()
        builtin_names = {spec['name'] for spec in service.specs()}
        if name in builtin_names:
            raise ExtensionError('不能通过上传覆盖内置/种子技能', 'extension_builtin')
        repository = service._repository()
        context = await service._context()
        catalog = await service.catalog() if not prepared else None
        try:
            published = await repository.import_skill_zip(
                context, file_bytes=rewritten, data={'name': name}
            )
        except Exception as exc:
            raise ExtensionError(f'安装技能失败：{str(exc)[:300]}', 'extension_skill_install_failed') from exc
        from .skill_install import (
            apply_install_naming,
            get_installer,
            published_skill_record,
            sync_installed_skill_metadata,
        )

        published = published_skill_record(published, name=name)
        if not prepared:
            try:
                metadata = dict(published.get('metadata') or {})
                metadata.setdefault('name', name)
                metadata['source'] = source
                store = get_installer(self.ap)._meta_store_for(context)
                synced = await sync_installed_skill_metadata(
                    self.ap,
                    service=service,
                    store=store,
                    catalog=catalog or {},
                    name=name,
                    analysis=analysis or {},
                    metadata=metadata,
                    published=published,
                    actor=actor,
                    action='skill.install.upload',
                    origin='install_zip',
                    source_kind='upload',
                    source=source,
                    source_url='',
                    package_sha256=hashlib.sha256(rewritten).hexdigest(),
                    name_confirmed=0,
                )
                await apply_install_naming(
                    self.ap,
                    service=service,
                    store=store,
                    name=name,
                    suggestion=synced['suggestion'],
                    ask_name=bool(synced.get('ask_name', True)),
                    actor=actor,
                )
            except Exception as exc:
                try:
                    await repository.delete_skill(context, name)
                    await service.catalog(force=True)
                    await service._refresh_manager(context)
                except Exception:  # noqa: BLE001 - 回滚失败以原始安装错误为准
                    logger.warning('上传技能元数据写入失败后回滚失败：%s', name)
                if isinstance(exc, ExtensionError):
                    raise
                raise ExtensionError(
                    f'安装技能元数据写入失败：{type(exc).__name__}: {str(exc)[:200]}',
                    'extension_skill_install_failed',
                ) from exc
        await service.catalog(force=True)
        await service._refresh_manager(context)
        self._audit('extension.skill.install', name, ['license', 'source'])
        return {'name': name, 'published': published}

    @staticmethod
    def _upload_skill_error(exc: Any) -> ExtensionError:
        """上传沿用既有 ExtensionError 错误码；新共享规则保留其语义错误码。"""

        raw_code = str(getattr(exc, 'code', '') or '')
        mapping = {
            'license_missing': 'extension_license_missing',
            'license_invalid': 'extension_license_missing',
            'path_escape': 'extension_archive_invalid',
            'unsupported_archive': 'extension_archive_invalid',
            'too_many_entries': 'extension_archive_invalid',
            'too_large': 'extension_skill_invalid',
            'invalid_package': 'extension_skill_invalid',
        }
        return ExtensionError(str(exc), mapping.get(raw_code, raw_code or 'extension_skill_invalid'))

    def _prepare_skill_zip(
        self,
        file_bytes: bytes,
        *,
        source: str = 'user',
        allow_missing_license: bool = False,
    ) -> tuple[bytes, str]:
        extracted = _safe_extract_zip(file_bytes)
        try:
            root = _archive_plugin_root(extracted)
            skill_files = list(root.glob('SKILL.md'))
            if not skill_files:
                skill_files = list(root.glob('*/SKILL.md'))
            if len(skill_files) != 1:
                raise ExtensionError('技能包必须包含一个 SKILL.md', 'extension_skill_invalid')
            skill_file = skill_files[0]
            text = skill_file.read_text(encoding='utf-8')
            match = re.match(r'^---\s*\n(.*?)\n---\s*\n', text, re.S)
            meta = yaml.safe_load(match.group(1)) if match else {}
            if not isinstance(meta, dict):
                meta = {}
            name = str(meta.get('name') or '').strip()
            if not name or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,63}', name):
                raise ExtensionError('SKILL.md 缺少合法 name', 'extension_skill_invalid')
            license_name = str(meta.get('license') or '').strip()
            has_license_file = any(
                part.name.upper().startswith('LICENSE') for part in root.rglob('*') if part.is_file()
            )
            if (
                not valid_license(license_name)
                and not has_license_file
                and not allow_missing_license
            ):
                raise ExtensionError(
                    '技能缺少许可证声明（frontmatter license 或 LICENSE 文件）', 'extension_license_missing'
                )
            # 上传登记 user、URL 安装登记 external；只改来源并补许可证文件，正文不改写。
            rewritten = self._rewrite_skill_zip(
                file_bytes, license_name, has_license_file, source=source
            )
            return rewritten, name
        finally:
            shutil.rmtree(extracted, ignore_errors=True)

    def _rewrite_skill_zip(
        self,
        file_bytes: bytes,
        license_name: str,
        has_license_file: bool,
        *,
        source: str = 'user',
    ) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(file_bytes)) as source_zip, zipfile.ZipFile(
            buffer, 'w', zipfile.ZIP_DEFLATED
        ) as target:
            entries = [item.filename for item in source_zip.infolist() if not item.is_dir()]
            skill_names = [
                name for name in entries
                if name.rsplit('/', 1)[-1] == 'SKILL.md' and name.count('/') <= 1
            ]
            skill_path = skill_names[0] if skill_names else 'SKILL.md'
            prefix = skill_path.rsplit('/', 1)[0] + '/' if '/' in skill_path else ''
            for item in source_zip.infolist():
                if item.filename == skill_path:
                    text = source_zip.read(item.filename).decode('utf-8')
                    match = re.match(r'^---\s*\n(.*?)\n---\s*\n', text, re.S)
                    meta = yaml.safe_load(match.group(1)) if match else {}
                    if not isinstance(meta, dict):
                        meta = {}
                    meta['source'] = source
                    body = text[match.end():] if match else text
                    payload = (
                        '---\n'
                        + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False)
                        + '---\n'
                        + body
                    )
                    target.writestr(item, payload)
                else:
                    target.writestr(item, source_zip.read(item.filename))
            if not has_license_file:
                if license_name:
                    target.writestr(prefix + 'LICENSE', f'License: {license_name}\n')
        return buffer.getvalue()

    async def uninstall_skill(self, name: str) -> dict:
        service = self._skills_service()
        catalog = await service.catalog()
        row = catalog.get(name)
        builtin_names = {spec['name'] for spec in service.specs()}
        if name in builtin_names:
            raise ExtensionError('内置技能不能卸载', 'extension_builtin')
        repository = service._repository()
        context = await service._context()
        from .skill_meta import SkillMetaStore, SkillScope, default_skill_meta_db_path

        meta_store = SkillMetaStore(
            default_skill_meta_db_path(),
            SkillScope(str(context.workspace_uuid), str(context.instance_uuid)),
        )
        meta_store.ensure_schema()
        if row is None:
            # 历史版本的卸载只删 SkillStore，留下 kbx_skill_* 当前索引；清理接口
            # 需要可幂等重试，否则同名重装会一直报 revision_conflict（S-505）。
            stale = meta_store.forget_installed(
                name,
                actor='local-service',
                action='skill.uninstall.cleanup',
                reason='stale_metadata_without_installed_skill',
            )
            if not stale['removed']:
                raise ExtensionError('技能尚未安装', 'extension_not_found')
            self._audit('extension.skill.uninstall', name, ['metadata'])
            return {
                'name': name,
                'removed': True,
                'metadata_only': True,
                'metadata_cleanup': stale,
            }
        try:
            await repository.delete_skill(context, name)
        except Exception as exc:
            raise ExtensionError(f'卸载技能失败：{str(exc)[:300]}', 'extension_skill_uninstall_failed') from exc
        await service.catalog(force=True)
        await service._refresh_manager(context)
        cleanup = meta_store.forget_installed(
            name,
            actor='local-service',
            action='skill.uninstall.cleanup',
            reason='skill_removed_from_repository',
        )
        self._audit('extension.skill.uninstall', name, ['name'])
        return {'name': name, 'removed': True, 'metadata_cleanup': cleanup}

    # ------------------------------------------------------------------ 列表
    def _skills_service(self) -> ProductSkillService:
        service = getattr(self.ap, 'product_skills', None)
        if service is None:
            webchat = getattr(self.ap, 'product_web_chat', None)
            service = getattr(webchat, 'skills', None) if webchat is not None else None
        if service is None:
            service = ProductSkillService(self.ap)
            self.ap.product_skills = service
        return service

    async def plugin_row(self, author: str, name: str) -> dict | None:
        connector = getattr(self.ap, 'plugin_connector', None)
        if connector is not None and self._runtime().get('connected'):
            try:
                for item in await connector.list_plugins():
                    manifest = (((item.get('manifest') or {}).get('manifest')) or {})
                    metadata = manifest.get('metadata') or {}
                    if str(metadata.get('author') or '') == author and str(metadata.get('name') or '') == name:
                        return self._row_from_plugin(item, manifest)
            except Exception as exc:  # noqa: BLE001
                logger.warning('读取插件运行时列表失败：%s', exc)
        setting = await self._setting(author, name)
        if setting is None:
            return None
        return self._row_from_setting(setting)

    async def plugins(self) -> list[dict]:
        rows: dict[str, dict] = {}
        connector = getattr(self.ap, 'plugin_connector', None)
        if connector is not None and self._runtime().get('connected'):
            try:
                for item in await connector.list_plugins():
                    manifest = (((item.get('manifest') or {}).get('manifest')) or {})
                    metadata = manifest.get('metadata') or {}
                    plugin_id = f"{metadata.get('author', '')}/{metadata.get('name', '')}"
                    rows[plugin_id] = self._row_from_plugin(item, manifest)
            except Exception as exc:  # noqa: BLE001
                logger.warning('读取插件运行时列表失败：%s', exc)
        binding = await self._binding()
        result = await self.ap.persistence_mgr.execute_async(
            sqlalchemy.select(PluginSetting).where(PluginSetting.workspace_uuid == str(binding.workspace_uuid))
        )
        for row in result:
            setting = row[0] if isinstance(row[0], PluginSetting) else PluginSetting(**dict(row._mapping))
            plugin_id = f'{setting.plugin_author}/{setting.plugin_name}'
            if plugin_id in rows:
                row_data = rows[plugin_id]
                row_data['enabled'] = bool(setting.enabled) and not bool(getattr(setting, 'tombstoned_at', None))
                row_data['permission_pending'] = setting.permission_snapshot is None
                row_data['license'] = row_data.get('license') or self._license_from_setting(setting)
                continue
            rows[plugin_id] = self._row_from_setting(setting)
        return sorted(rows.values(), key=lambda item: str(item.get('name') or '').lower())

    def _row_from_plugin(self, item: dict, manifest: dict) -> dict:
        metadata = manifest.get('metadata') or {}
        author = str(metadata.get('author') or '')
        name = str(metadata.get('name') or '')
        label = metadata.get('label')
        if isinstance(label, dict):
            label = label.get('zh_Hans') or label.get('en_US') or ''
        description = metadata.get('description')
        if isinstance(description, dict):
            description = description.get('zh_Hans') or description.get('en_US') or ''
        return {
            'id': f'{author}/{name}'.strip('/'),
            'name': name or author or '未命名插件',
            'name_label': str(label or ''),
            'author': author,
            'version': str(metadata.get('version') or ''),
            'description': str(description or '')[:300],
            'license': str(metadata.get('license') or ''),
            'installed': True,
            'enabled': bool(item.get('enabled', not bool(item.get('tombstone')))),
            'debug': bool(item.get('debug')),
            'tombstone': bool(item.get('tombstone')),
            'permission_pending': bool(item.get('permission_pending')),
            'install_source': str(item.get('install_source') or ''),
            'components': sorted(
                (manifest.get('spec') or {}).get('components', {}).keys()
            ) if isinstance((manifest.get('spec') or {}).get('components'), dict) else [],
            'tools': _tool_names_from_components(item.get('components') or []),
        }

    def _license_from_setting(self, setting) -> str:
        info = setting.install_info if isinstance(setting.install_info, dict) else {}
        manifest = info.get('_manifest') if isinstance(info.get('_manifest'), dict) else {}
        metadata = manifest.get('metadata') if isinstance(manifest.get('metadata'), dict) else {}
        return str(metadata.get('license') or info.get('license') or '')

    def _row_from_setting(self, setting) -> dict:
        info = setting.install_info if isinstance(setting.install_info, dict) else {}
        manifest = info.get('_manifest') if isinstance(info.get('_manifest'), dict) else {}
        metadata = manifest.get('metadata') if isinstance(manifest.get('metadata'), dict) else {}
        description = metadata.get('description')
        if isinstance(description, dict):
            description = description.get('zh_Hans') or description.get('en_US') or ''
        return {
            'id': f'{setting.plugin_author}/{setting.plugin_name}',
            'name': str(metadata.get('name') or setting.plugin_name),
            'name_label': '',
            'author': str(metadata.get('author') or setting.plugin_author),
            'version': str(metadata.get('version') or info.get('plugin_version') or ''),
            'description': str(description or '')[:300],
            'license': self._license_from_setting(setting),
            'installed': True,
            'enabled': bool(setting.enabled) and not bool(getattr(setting, 'tombstoned_at', None)),
            'debug': False,
            'tombstone': bool(getattr(setting, 'tombstoned_at', None)),
            'permission_pending': setting.permission_snapshot is None,
            'install_source': str(setting.install_source or ''),
            'components': sorted(
                (manifest.get('spec') or {}).get('components', {}).keys()
            ) if isinstance((manifest.get('spec') or {}).get('components'), dict) else [],
            'tools': [],
        }

    async def skills(self) -> list[dict]:
        service = self._skills_service()
        catalog = await service.catalog()
        builtin_names = {spec['name'] for spec in service.specs()}
        keys = (
            'id', 'name', 'kind', 'doctype', 'summary', 'triggers', 'tools', 'source',
            'legacy_id', 'revision', 'enabled', 'default_enabled', 'package', 'chars', 'aliases',
            'license', 'version', 'purpose', 'applicable', 'not_applicable',
            'name_confirmed', 'suggested_name',
        )
        rows = []
        for row in catalog.values():
            item = {key: row.get(key) for key in keys if key in row}
            item['builtin'] = item.get('id') in builtin_names
            item['can_delete'] = not item['builtin']
            item['source_label'] = SKILL_SOURCE_LABELS.get(str(item.get('source') or ''), '')
            item['kind_label'] = SKILL_KIND_LABELS.get(str(item.get('kind') or ''), '')
            rows.append(item)
        return sorted(rows, key=lambda item: (0 if item.get('builtin') else 1, str(item.get('name') or '')))

    async def _detach_chat_tools(self, tools: list[str]) -> None:
        if not tools:
            return
        from .settings import chat_agent_api

        chat = await chat_agent_api._agent(self.ap)
        current = [str(item) for item in (chat['agent'].get('config') or {}).get('allowed_tools') or []]
        remaining = [item for item in current if item not in set(tools)]
        if remaining != current:
            await chat_agent_api._apply(self.ap, {'tools': remaining})

    async def attach_to_chat(self, plugin_id: str, enabled: bool) -> dict:
        author, name = self._split_plugin_id(plugin_id)
        connector = self._require_runtime()
        setting = await self._setting(author, name)
        if setting is None:
            raise ExtensionError('插件尚未安装', 'extension_not_found')
        if not setting.enabled or getattr(setting, 'tombstoned_at', None):
            raise ExtensionError('请先启用插件，再挂接对话助手', 'extension_disabled')
        info = await connector.get_plugin_info(author, name)
        if not info:
            raise ExtensionError('运行时没有这个插件的注册信息', 'extension_not_found')
        tools = _tool_names_from_components(info.get('components') or [])
        if not tools:
            raise ExtensionError('这个插件没有工具组件，不能挂接对话助手', 'extension_no_tools')
        from .settings import chat_agent_api

        chat = await chat_agent_api._agent(self.ap)
        current = [str(item) for item in (chat['agent'].get('config') or {}).get('allowed_tools') or []]
        if enabled:
            merged = list(dict.fromkeys([*current, *tools]))
        else:
            merged = [item for item in current if item not in set(tools)]
        try:
            await chat_agent_api._apply(self.ap, {'tools': merged})
        except ValueError as exc:
            raise ExtensionError(f'挂接对话助手失败：{exc}', 'extension_attach_failed') from exc
        self._audit('extension.attach', plugin_id, ['tools'])
        return {
            'plugin_id': plugin_id,
            'role': 'chat',
            'tools': tools,
            'attached': bool(enabled),
            'chat_tools': merged,
        }

    # ------------------------------------------------------------------ 写作授权
    def _writing_store(self):
        from .settings.store import ProductSettingsStore

        store = getattr(self.ap, 'product_settings', None)
        if store is None:
            store = ProductSettingsStore(self.ap)
            self.ap.product_settings = store
        return store

    async def _writing_grants(self) -> dict[str, list[str]]:
        from .writing_tools import normalize_grants

        try:
            values = await self._writing_store().values()
        except Exception as exc:  # noqa: BLE001 - 读取失败按尚无写作授权处理
            logger.warning('读取写作插件授权失败：%s', exc)
            return {}
        return normalize_grants(values.get('writing_tool_grants_json'))

    async def _revoke_writing_authorization(self, plugin_id: str) -> None:
        try:
            await self._writing_store().update(
                'writing_tool_grants_json',
                lambda current: {
                    str(key): value
                    for key, value in (current or {}).items()
                    if str(key) != plugin_id
                },
            )
        except Exception as exc:  # noqa: BLE001 - 卸载后撤销授权失败不阻断卸载
            logger.warning('卸载后撤销写作授权失败：%s', exc)

    async def set_writing_authorization(self, plugin_id: str, enabled: bool) -> dict:
        """单独授权/取消授权给写作角色；不读取也不修改对话助手的工具白名单。"""

        author, name = self._split_plugin_id(plugin_id)
        setting = await self._setting(author, name)
        if setting is None:
            raise ExtensionError('插件尚未安装', 'extension_not_found')
        if getattr(setting, 'tombstoned_at', None):
            raise ExtensionError('插件已下架，不能写作授权', 'extension_unavailable')
        tools: list[str] = []
        if enabled:
            if not setting.enabled:
                raise ExtensionError('请先启用插件，再开启写作授权', 'extension_disabled')
            pending = bool(permission_status(self.ap, setting).get('pending_confirmation'))
            if pending:
                raise ExtensionError(
                    '插件权限尚未确认，不能开启写作授权；请先到扩展中心确认权限',
                    'extension_permission_pending',
                )
            connector = self._require_runtime()
            info = await connector.get_plugin_info(author, name)
            if not info:
                raise ExtensionError('运行时没有这个插件的注册信息', 'extension_not_found')
            tools = _tool_names_from_components(info.get('components') or [])
            if not tools:
                raise ExtensionError('这个插件没有工具组件，不能做写作授权', 'extension_no_tools')
        await self._writing_store().update(
            'writing_tool_grants_json',
            lambda current: {
                **{
                    str(key): value
                    for key, value in (current or {}).items()
                    if str(key) != plugin_id
                },
                **({plugin_id: sorted(set(tools))} if enabled else {}),
            },
        )
        self._audit(
            'extension.writing_authorize' if enabled else 'extension.writing_unauthorize',
            plugin_id,
            ['tools'],
        )
        grants = await self._writing_grants()
        return {
            'plugin_id': plugin_id,
            'role': 'writing',
            'tools': sorted(set(tools)),
            'authorized': bool(enabled),
            'writing_authorized': bool(grants.get(plugin_id)),
            'writing_tool_grants': grants,
        }

    async def snapshot(self) -> dict:
        entries, invalid = self.catalog()
        plugins = await self.plugins()
        plugins_by_id = {row['id']: row for row in plugins}
        catalog_names = {}
        for entry in entries:
            if entry.get('plugin_name'):
                plugin_id = f"{entry.get('author', '')}/{entry.get('plugin_name', '')}".strip('/')
                if entry.get('name'):
                    catalog_names[plugin_id] = str(entry['name'])
        for row in plugins:
            if not row.get('name_label') and row.get('id') in catalog_names:
                row['name_label'] = catalog_names[row['id']]
        runtime = self._runtime()
        catalog_rows = []
        for entry in entries:
            row = {key: entry.get(key) for key in (
                'id', 'name', 'kind', 'source', 'provider', 'url', 'ref', 'subdir', 'version',
                'license', 'core', 'permissions', 'components', 'description', 'icon', 'sha256',
                'author', 'plugin_name', 'asset',
            )}
            row['compatibility'] = 'compatible'
            if row.get('name'):
                row['name_label'] = row['name']
            if entry['source'] == 'builtin':
                row.update({'installed': True, 'enabled': True, 'action': 'builtin'})
            else:
                plugin_id = f"{entry.get('author', '')}/{entry.get('plugin_name', '')}".strip('/')
                installed = plugins_by_id.get(plugin_id)
                row['plugin_id'] = plugin_id if entry.get('plugin_name') else ''
                if installed:
                    row['installed'] = True
                    row['enabled'] = installed.get('enabled', False)
                    row['installed_version'] = installed.get('version', '')
                    changed = installed.get('version', '') != entry.get('version', '')
                    row['action'] = 'update' if changed else 'installed'
                else:
                    row['installed'] = False
                    row['enabled'] = False
                    row['action'] = 'install' if runtime['connected'] else 'offline'
            catalog_rows.append(row)
        chat_tools: set[str] = set()
        try:
            from .settings import chat_agent_api

            chat = await chat_agent_api._agent(self.ap)
            chat_tools = {
                str(item) for item in (chat['agent'].get('config') or {}).get('allowed_tools') or []
            }
        except Exception:  # noqa: BLE001 - 对话助手未就绪不影响扩展列表
            chat_tools = set()
        for row in plugins:
            tools = set(row.get('tools') or [])
            row['chat_attached'] = bool(tools) and tools <= chat_tools
        writing_grants = await self._writing_grants()
        for row in plugins:
            granted = set(writing_grants.get(str(row.get('id') or '')) or [])
            row['writing_authorized'] = bool(granted)
            row['writing_tools'] = sorted(granted)
            row['writing_effective'] = bool(granted) and bool(row.get('enabled'))
        for row in catalog_rows:
            installed = plugins_by_id.get(str(row.get('plugin_id') or ''))
            if installed:
                row['tools'] = installed.get('tools') or []
                row['chat_attached'] = bool(installed.get('chat_attached'))
        skills = await self.skills()
        try:
            from .skill_install import get_installer

            skill_settings = await get_installer(self.ap).get_settings()
        except Exception:  # noqa: BLE001 - 设置读取失败不阻断扩展中心
            skill_settings = {'auto_install': True, 'ask_name': True}
        return {
            'ok': True,
            'skills': skills,
            'skill_settings': skill_settings,
            'plugins': plugins,
            'catalog': catalog_rows,
            'writing_tool_grants': writing_grants,
            'tool_labels': TOOL_LABELS,
            'skill_source_labels': SKILL_SOURCE_LABELS,
            'skill_kind_labels': SKILL_KIND_LABELS,
            'invalid_catalog': invalid,
            'plugin_runtime': runtime,
            'plugin_runtime_enabled': runtime['enabled'],
            'note': EXTENSION_POLICY_NOTE,
            'error': '',
        }

    # ------------------------------------------------------------------ 文档
    def license_documents(self) -> list[dict]:
        docs = []
        if NOTICE_PATH.is_file():
            docs.append({'name': 'THIRD-PARTY-NOTICES.md', 'title': '第三方组件与许可清单', 'source': 'product'})
        if LICENSE_DIR.is_dir():
            for path in sorted(LICENSE_DIR.glob('*.txt')):
                docs.append({'name': path.name, 'title': path.stem.replace('-', ' '), 'source': 'product'})
        return docs

    def license_text(self, name: str) -> str:
        wanted = Path(str(name or '')).name
        allowed = {doc['name']: doc for doc in self.license_documents()}
        if wanted not in allowed:
            raise ExtensionError('许可证文件不存在', 'extension_license_document_missing')
        if allowed[wanted]['source'] == 'product' and wanted == 'THIRD-PARTY-NOTICES.md':
            return NOTICE_PATH.read_text(encoding='utf-8')
        path = LICENSE_DIR / wanted
        if not path.is_file():
            raise ExtensionError('许可证文件不存在', 'extension_license_document_missing')
        return path.read_text(encoding='utf-8')

    # ------------------------------------------------------------------ 杂项
    @staticmethod
    def _split_plugin_id(plugin_id: str) -> tuple[str, str]:
        author, _, name = str(plugin_id or '').partition('/')
        if not author or not name:
            raise ExtensionError('插件 id 必须是 author/name', 'extension_id_invalid')
        return author, name

    def _audit(self, action: str, object_id: str, fields: list[str]) -> None:
        try:
            from .settings.audit import record

            record(self.ap, action=action, object_id=object_id, fields=fields)
        except Exception:  # noqa: BLE001 - 审计失败不阻断扩展操作
            logger.warning('扩展操作审计写入失败：%s', action)


__all__ = [
    'CATALOG_PATH',
    'ExtensionCenter',
    'ExtensionError',
    'load_catalog',
    'valid_license',
    'validate_catalog_entry',
]
