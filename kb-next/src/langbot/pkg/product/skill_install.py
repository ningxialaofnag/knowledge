"""T1-6：公网 HTTPS 技能包安装通道。

只用 ``ProductSkillService`` / ``SkillRepository`` / 扩展中心的发布链路，
不写 ``data/agent/skills`` 旧目录。下载、解包与包校验都在这里完成；成功后
同步 ``kbx_skill_*`` 元数据与审计，并刷新技能目录快照，因此无需重启。
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import ipaddress
import os
import re
import socket
import stat
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
import yaml

from kb_core import config as kb_config

from .extensions import ExtensionCenter, ExtensionError, valid_license
from .skill_meta import SkillMetaStore, SkillScope
from .skill_metadata import normalize_skill_metadata

MAX_DOWNLOAD_BYTES = 30 * 1024 * 1024
MAX_EXTRACTED_BYTES = 32 * 1024 * 1024
MAX_SINGLE_FILE_BYTES = 10 * 1024 * 1024
MAX_SKILL_FILE_BYTES = 512 * 1024
MAX_ENTRIES = 500
MAX_BODY_CHARS = 100_000
MAX_TRIGGERS = 64
MAX_TRIGGER_CHARS = 64
MAX_DESCRIPTION_CHARS = 2000
MAX_REDIRECTS = 5
DOWNLOAD_TIMEOUT_SECONDS = 25
MAX_URL_LENGTH = 2048

_NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$')
_FRONTMATTER_RE = re.compile(r'\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)', re.S)
_TRIGGER_SPLIT_RE = re.compile(r'[,，、;；]')
_ARCHIVE_SUFFIXES = {'.zip', '.tar', '.tgz', '.gz', '.bz2', '.xz', '.7z', '.rar'}
_SCRIPT_SUFFIXES = {
    '.py', '.pyw', '.pyc', '.pyo', '.sh', '.bash', '.zsh', '.fish', '.ksh', '.csh',
    '.bat', '.cmd', '.ps1', '.psm1', '.vbs', '.vbe', '.js', '.mjs', '.cjs', '.jsx',
    '.ts', '.tsx', '.rb', '.pl', '.pm', '.php', '.lua', '.go', '.rs', '.java', '.class',
    '.jar', '.kt', '.kts', '.scala', '.swift', '.c', '.cc', '.cpp', '.cxx', '.h', '.hpp',
    '.cs', '.fs', '.r', '.jl', '.exe', '.dll', '.so', '.dylib', '.bin', '.com', '.msi',
    '.apk', '.app', '.appimage', '.dmg', '.deb', '.rpm', '.wasm', '.o', '.a', '.lib', '.obj',
}
_ALLOWED_SUFFIXES = {
    '.md', '.markdown', '.txt', '.csv', '.json', '.yaml', '.yml', '.png', '.jpg',
    '.jpeg', '.svg', '.webp', '.docx', '.xlsx', '.pptx', '.pdf',
}
_TEXT_SUFFIXES = {'.md', '.markdown', '.txt', '.csv', '.json', '.yaml', '.yml', '.svg'}
_CREDENTIAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('私钥', re.compile(r'-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----')),
    ('云厂商密钥', re.compile(r'\b(?:AKIA|ASIA)[0-9A-Z]{16}\b')),
    ('GitHub 令牌', re.compile(r'\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{25,}\b')),
    ('GitHub 令牌', re.compile(r'\bgithub_pat_[A-Za-z0-9_]{20,}\b')),
    ('Slack 令牌', re.compile(r'\bxox[baprs]-[A-Za-z0-9-]{10,}\b')),
    ('API 密钥', re.compile(r'\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b')),
    ('Google API 密钥', re.compile(r'\bAIza[0-9A-Za-z_-]{35}\b')),
    ('支付密钥', re.compile(r'\bsk_live_[0-9A-Za-z]{20,}\b')),
    ('访问令牌', re.compile(r'\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b')),
    ('连接串', re.compile(r'\b[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@[^\s]+', re.I)),
)
_GENERIC_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        '凭据字段',
        re.compile(
            r'(?im)\b(?:api[_-]?key|access[_-]?key|secret|token|password|passwd|pwd)'
            r'\b\s*[:=]\s*["\']?([A-Za-z0-9_./+=@-]{12,})["\']?'
        ),
    ),
)


class SkillInstallError(RuntimeError):
    """技能安装的稳定错误（错误码直接透传设置 API / 对话工具）。"""

    def __init__(self, message: str, code: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.details = dict(details or {})

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {'ok': False, 'error': str(self), 'code': self.code}
        if self.details:
            payload['details'] = self.details
        return payload


def _is_public_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value.split('%', 1)[0])
    except ValueError:
        return False
    return bool(address.is_global)


def _literal_host_private(host: str) -> bool:
    lowered = host.rstrip('.').lower()
    if lowered in {'localhost', 'localhost.localdomain', 'ip6-localhost', 'ip6-loopback'}:
        return True
    if lowered.endswith(('.local', '.localhost', '.internal', '.home.arpa')):
        return True
    try:
        ipaddress.ip_address(lowered)
    except ValueError:
        return False
    return not _is_public_ip(lowered)


async def validate_public_https(url: str) -> str:
    """校验公网 HTTPS 地址并返回原 URL；域名会解析并检查全部地址。"""

    if not isinstance(url, str) or not url.strip():
        raise SkillInstallError('安装链接不能为空', 'invalid_url')
    url = url.strip()
    if len(url) > MAX_URL_LENGTH:
        raise SkillInstallError('安装链接过长', 'invalid_url')
    try:
        parsed = urlsplit(url)
    except ValueError as exc:
        raise SkillInstallError('安装链接格式不正确', 'invalid_url') from exc
    if parsed.scheme.lower() != 'https':
        raise SkillInstallError('只接受公网 HTTPS 链接', 'unsupported_scheme')
    if parsed.username or parsed.password:
        raise SkillInstallError('安装链接不能携带账号或密码', 'invalid_url')
    host = (parsed.hostname or '').rstrip('.').lower()
    if not host:
        raise SkillInstallError('安装链接缺少域名', 'invalid_url')
    try:
        port = parsed.port or 443
    except ValueError as exc:
        raise SkillInstallError('安装链接端口不合法', 'invalid_url') from exc
    if _literal_host_private(host):
        raise SkillInstallError('链接指向本机或内网地址，拒绝访问', 'private_network')

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None:
        if not _is_public_ip(str(address)):
            raise SkillInstallError('链接指向本机或内网地址，拒绝访问', 'private_network')
        return url

    try:
        loop = asyncio.get_running_loop()
        infos = await loop.run_in_executor(
            None,
            lambda: socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM),
        )
    except (socket.gaierror, OSError) as exc:
        raise SkillInstallError(f'无法解析链接域名：{host}', 'network_unavailable') from exc
    resolved: set[str] = set()
    for info in infos or []:
        sockaddr = info[4] if len(info) > 4 else None
        if not sockaddr:
            continue
        candidate = str(sockaddr[0])
        resolved.add(candidate)
        if not _is_public_ip(candidate):
            raise SkillInstallError('链接域名解析到本机或内网地址，拒绝访问', 'private_network')
    if not resolved:
        raise SkillInstallError(f'无法解析链接域名：{host}', 'network_unavailable')
    return url


def _safe_member_path(raw_name: str) -> str:
    name = raw_name.replace('\\', '/')
    if not name or '\x00' in name:
        raise SkillInstallError('压缩包含有非法路径', 'path_escape')
    if name.startswith('/') or re.match(r'^[A-Za-z]:', name):
        raise SkillInstallError('压缩包含有绝对路径', 'path_escape')
    parts = name.split('/')
    if any(part in {'', '.', '..'} for part in parts):
        raise SkillInstallError('压缩包含有越界路径', 'path_escape')
    return name


def _scan_credentials(label: str, text: str) -> None:
    for kind, pattern in _CREDENTIAL_PATTERNS:
        if pattern.search(text):
            raise SkillInstallError(
                f'{label} 中检测到疑似凭据（{kind}），请先移除再安装',
                'credential_detected',
                details={'file': label, 'kind': kind},
            )
    for kind, pattern in _GENERIC_SECRET_PATTERNS:
        for match in pattern.finditer(text):
            value = str(match.group(1) or '')
            lowered = value.casefold()
            if any(
                marker in lowered
                for marker in ('your', 'example', 'placeholder', 'changeme', 'replace', 'dummy')
            ):
                continue
            if value.strip('*.-_') == '':
                continue
            raise SkillInstallError(
                f'{label} 中检测到疑似凭据（{kind}），请先移除再安装',
                'credential_detected',
                details={'file': label, 'kind': kind},
            )


def _parse_skill_markdown(text: str, label: str = 'SKILL.md') -> tuple[dict[str, Any], str]:
    match = _FRONTMATTER_RE.match(text)
    if not match:
        raise SkillInstallError(f'{label} 缺少 YAML frontmatter', 'invalid_package')
    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        raise SkillInstallError(f'{label} 的 frontmatter 不是合法 YAML', 'invalid_package') from exc
    if not isinstance(meta, dict):
        raise SkillInstallError(f'{label} 的 frontmatter 必须是对象', 'invalid_package')
    return meta, text[match.end():]


def _merged_metadata(meta: dict[str, Any]) -> dict[str, Any]:
    """读取层同口径的顶层 > metadata.kb.* 合并，供类型与必需字段校验。"""

    merged: dict[str, Any] = {}
    container = meta.get('metadata')
    if isinstance(container, dict):
        for key, value in container.items():
            if key == 'metadata':
                if isinstance(value, dict):
                    for nested_key, nested_value in value.items():
                        if isinstance(nested_key, str) and nested_key.startswith('kb.'):
                            merged[nested_key[3:]] = nested_value
                        elif nested_key != 'kb':
                            merged[nested_key] = nested_value
                continue
            if key == 'kb' and isinstance(value, dict):
                merged.update(value)
                continue
            if isinstance(key, str) and key.startswith('kb.'):
                merged[key[3:]] = value
                continue
            merged[key] = value
    for key, value in meta.items():
        if key != 'metadata':
            merged[key] = value
    return merged


def _split_triggers(value: Any) -> list[str]:
    raw = value if isinstance(value, (list, tuple)) else str(value or '').split(',')
    result: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            continue
        for part in _TRIGGER_SPLIT_RE.split(item):
            text = part.strip()
            if text and text not in result:
                result.append(text)
    return result


def _validate_package_meta(
    meta: dict[str, Any],
    body: str,
    *,
    license_files: list[str],
) -> dict[str, Any]:
    merged = _merged_metadata(meta)

    name_value = merged.get('name')
    if not isinstance(name_value, str) or not name_value.strip():
        raise SkillInstallError('SKILL.md 缺少必需的 name', 'invalid_package')
    name = name_value.strip()
    if not _NAME_RE.fullmatch(name):
        raise SkillInstallError(
            '技能 name 不合法，需匹配 [A-Za-z0-9][A-Za-z0-9._-]{0,63}',
            'invalid_package',
            details={'field': 'name'},
        )

    description_value = merged.get('description')
    if not isinstance(description_value, str) or not description_value.strip():
        raise SkillInstallError('SKILL.md 缺少必需的 description', 'invalid_package')
    description = description_value.strip()
    if len(description) > MAX_DESCRIPTION_CHARS:
        raise SkillInstallError(
            f'description 超过 {MAX_DESCRIPTION_CHARS} 字符',
            'invalid_package',
            details={'field': 'description'},
        )

    display_value = merged.get('display_name')
    if display_value is not None and not isinstance(display_value, str):
        raise SkillInstallError('display_name 必须是字符串', 'invalid_package')
    kind_value = merged.get('kind')
    if kind_value is not None and not isinstance(kind_value, str):
        raise SkillInstallError('kind 必须是字符串', 'invalid_package')
    source_value = merged.get('source')
    if source_value is not None and not isinstance(source_value, str):
        raise SkillInstallError('source 必须是字符串', 'invalid_package')
    version_value = merged.get('version')
    if version_value is not None and not isinstance(version_value, str):
        raise SkillInstallError('version 必须是字符串', 'invalid_package')

    trigger_value = merged.get('triggers')
    if trigger_value is not None and not isinstance(trigger_value, (str, list, tuple)):
        raise SkillInstallError('triggers 必须是字符串或字符串数组', 'invalid_package')
    if isinstance(trigger_value, (list, tuple)) and any(not isinstance(item, str) for item in trigger_value):
        raise SkillInstallError('triggers 中的每一项都必须是字符串', 'invalid_package')
    triggers = _split_triggers(trigger_value)
    if len(triggers) > MAX_TRIGGERS:
        raise SkillInstallError(f'触发词超过 {MAX_TRIGGERS} 个', 'invalid_package')
    if any(len(item) > MAX_TRIGGER_CHARS for item in triggers):
        raise SkillInstallError('单个触发词不能超过 64 字符', 'invalid_package')

    if len(body) > MAX_BODY_CHARS:
        raise SkillInstallError(f'技能正文超过 {MAX_BODY_CHARS} 字符', 'too_large')

    license_value = merged.get('license')
    if license_value is not None and not isinstance(license_value, str):
        raise SkillInstallError('license 必须是字符串', 'invalid_package')
    license_name = str(license_value or '').strip()
    has_license_file = bool(license_files)
    if license_name:
        if not valid_license(license_name) and not has_license_file:
            raise SkillInstallError(
                f'license={license_name!r} 不是有效 SPDX 标识，且包内没有 LICENSE 文件',
                'license_invalid',
            )
        license_declared = True
    elif has_license_file:
        license_declared = True
    else:
        raise SkillInstallError(
            '技能缺少许可证声明（frontmatter license 或 LICENSE 文件）；'
            '外部技能需用户确认本地自用后才能安装',
            'license_missing',
        )

    normalized = normalize_skill_metadata(
        {**meta, 'source': 'external', 'license': license_name},
        default_source='external',
    )
    return {
        'name': name,
        'display_name': str(normalized.get('display_name') or name),
        'description': description,
        'summary': str(normalized.get('summary') or ''),
        'kind': str(normalized.get('kind') or ''),
        'license': license_name,
        'license_declared': license_declared,
        'version': str(version_value or '').strip(),
        'meta': meta,
    }


def _check_archive_entry(info: zipfile.ZipInfo) -> tuple[str, int]:
    raw = info.filename
    if info.is_dir() or raw.endswith('/'):
        raw = raw.rstrip('/')
    name = _safe_member_path(raw)
    if info.flag_bits & 0x1:
        raise SkillInstallError('不支持加密的技能压缩包', 'unsupported_archive')
    mode = (info.external_attr >> 16) & 0xFFFF
    if mode and stat.S_ISLNK(mode):
        raise SkillInstallError('压缩包含有符号链接', 'path_escape')
    if mode and stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise SkillInstallError('压缩包含有不安全的文件类型', 'path_escape')
    if mode and not stat.S_ISDIR(mode) and mode & 0o111:
        raise SkillInstallError(
            f'压缩包含可执行文件：{name}；纯技能不能自动安装',
            'script_requires_confirm',
            details={'file': name},
        )
    return name, mode


def _read_archive_file(archive: zipfile.ZipFile, info: zipfile.ZipInfo, name: str) -> bytes:
    try:
        with archive.open(info) as source:
            data = source.read(MAX_SINGLE_FILE_BYTES + 1)
    except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
        raise SkillInstallError(f'压缩包条目无法读取：{name}', 'unsupported_archive') from exc
    if len(data) > MAX_SINGLE_FILE_BYTES:
        raise SkillInstallError(f'压缩包单文件超过 10 MiB：{name}', 'too_large')
    if len(data) != info.file_size:
        raise SkillInstallError(f'压缩包条目大小异常：{name}', 'unsupported_archive')
    return data


def _credential_label(path: str, data: bytes) -> str | None:
    suffix = Path(path).suffix.lower()
    if suffix in _TEXT_SUFFIXES:
        return data.decode('utf-8', 'ignore')
    if suffix in _SCRIPT_SUFFIXES:
        return data.decode('utf-8', 'ignore')
    if suffix == '.env' or path.rsplit('/', 1)[-1].lower() in {'.env', 'credentials', 'secrets'}:
        return data.decode('utf-8', 'ignore')
    return None


def _analyze_archive(data: bytes) -> dict[str, Any]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise SkillInstallError('技能包不是有效的 ZIP', 'unsupported_archive') from exc
    with archive:
        members = archive.infolist()
        if not members:
            raise SkillInstallError('技能压缩包为空', 'invalid_package')
        if len(members) > MAX_ENTRIES:
            raise SkillInstallError(f'压缩包条目超过 {MAX_ENTRIES} 个', 'too_many_entries')
        total = 0
        files: dict[str, bytes] = {}
        modes: dict[str, int] = {}
        for info in members:
            name, mode = _check_archive_entry(info)
            if info.is_dir() or name.endswith('/'):
                continue
            if info.file_size > MAX_SINGLE_FILE_BYTES:
                raise SkillInstallError(f'压缩包单文件超过 10 MiB：{name}', 'too_large')
            if info.file_size > MAX_SKILL_FILE_BYTES and name.rsplit('/', 1)[-1] == 'SKILL.md':
                raise SkillInstallError('SKILL.md 超过 512 KiB', 'too_large')
            if info.file_size > 1024 * 1024 and (
                info.compress_size <= 0 or info.file_size > info.compress_size * 200
            ):
                raise SkillInstallError('压缩包压缩比异常，疑似压缩炸弹', 'unsupported_archive')
            total += info.file_size
            if total > MAX_EXTRACTED_BYTES:
                raise SkillInstallError('压缩包解压后总大小超过 32 MiB', 'too_large')
            suffix = Path(name).suffix.lower()
            if suffix in _ARCHIVE_SUFFIXES:
                raise SkillInstallError(f'不能安装包含内嵌压缩包的技能：{name}', 'unsupported_archive')
            if suffix in _SCRIPT_SUFFIXES:
                raise SkillInstallError(
                    f'技能包含脚本/可执行文件：{name}；纯技能不能自动安装',
                    'script_requires_confirm',
                    details={'file': name},
                )
            content = _read_archive_file(archive, info, name)
            if name in files:
                raise SkillInstallError(f'压缩包包含重复条目：{name}', 'unsupported_archive')
            if content.startswith(b'#!'):
                raise SkillInstallError(
                    f'技能包含可执行脚本：{name}；纯技能不能自动安装',
                    'script_requires_confirm',
                    details={'file': name},
                )
            files[name] = content
            modes[name] = mode

    candidates = [name for name in files if name.rsplit('/', 1)[-1] == 'SKILL.md']
    if len(candidates) != 1:
        raise SkillInstallError(
            '技能包必须有且只有一个 SKILL.md（根目录或单层目录）',
            'invalid_package',
        )
    skill_path = candidates[0]
    if skill_path.count('/') > 1:
        raise SkillInstallError('SKILL.md 只能位于包根目录或单层目录', 'invalid_package')
    prefix = skill_path.rsplit('/', 1)[0] + '/' if '/' in skill_path else ''
    outside = sorted(name for name in files if prefix and not name.startswith(prefix))
    if outside:
        raise SkillInstallError(
            f'包内文件不在技能根目录：{outside[0]}',
            'invalid_package',
        )

    for name, content in files.items():
        label = name[len(prefix):] if prefix else name
        text = _credential_label(label, content)
        if text is not None:
            _scan_credentials(label, text)
        suffix = Path(label).suffix.lower()
        base = label.rsplit('/', 1)[-1]
        if not (
            suffix in _ALLOWED_SUFFIXES
            or base.upper().startswith('LICENSE')
            or base in {'README', 'NOTICE', 'CHANGELOG', '.gitignore'}
        ):
            raise SkillInstallError(f'技能包包含不允许的文件类型：{label}', 'invalid_package')

    try:
        text = files[skill_path].decode('utf-8')
    except UnicodeDecodeError as exc:
        raise SkillInstallError('SKILL.md 不是 UTF-8 文本', 'invalid_package') from exc
    meta, body = _parse_skill_markdown(text)
    license_files = [
        name for name in files
        if name.rsplit('/', 1)[-1].upper().startswith('LICENSE')
    ]
    checked = _validate_package_meta(meta, body, license_files=license_files)
    return {
        'package_format': 'zip',
        'name': checked['name'],
        'meta': checked['meta'],
        'body': body,
        **checked,
    }


def _analyze_markdown(data: bytes) -> dict[str, Any]:
    if len(data) > MAX_SKILL_FILE_BYTES:
        raise SkillInstallError('SKILL.md 超过 512 KiB', 'too_large')
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError as exc:
        raise SkillInstallError('链接内容不是 UTF-8 技能文本', 'invalid_package') from exc
    stripped = text.lstrip()
    if stripped.startswith('<'):
        raise SkillInstallError('链接返回的是网页，不是技能包或 SKILL.md', 'invalid_package')
    meta, body = _parse_skill_markdown(text)
    _scan_credentials('SKILL.md', text)
    checked = _validate_package_meta(meta, body, license_files=[])
    return {
        'package_format': 'markdown',
        'name': checked['name'],
        'meta': checked['meta'],
        'body': body,
        **checked,
    }


def _markdown_as_zip(data: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('SKILL.md', data)
    return buffer.getvalue()


def analyze_skill_package(data: bytes, *, content_type: str = '', filename: str = '') -> dict[str, Any]:
    """只读校验下载内容，返回统一的分析结果；不安装、不写文件。"""

    if not data:
        raise SkillInstallError('下载内容为空', 'invalid_package')
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise SkillInstallError('技能包超过 30 MiB', 'too_large')
    if data[:2] == b'PK':
        result = _analyze_archive(data)
        result['archive_bytes'] = data
        return result
    name_hint = Path(filename).suffix.lower()
    if name_hint == '.zip' or 'zip' in content_type.lower():
        raise SkillInstallError('下载内容不是有效的 ZIP', 'unsupported_archive')
    result = _analyze_markdown(data)
    result['archive_bytes'] = _markdown_as_zip(data)
    return result


def _default_db_path() -> Path:
    configured = os.environ.get('LANGBOT_DATA_ROOT', '').strip()
    root = Path(configured) if configured else Path(kb_config.KB_DATA_ROOT) / 'product'
    return root / 'langbot.db'


class SkillInstaller:
    """统一安装入口：设置 API、对话工具与后续自动安装都调用它。"""

    def __init__(
        self,
        ap,
        *,
        center: ExtensionCenter | None = None,
        meta_store: SkillMetaStore | None = None,
        db_path: Path | str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = DOWNLOAD_TIMEOUT_SECONDS,
    ) -> None:
        self.ap = ap
        self._center = center
        self._meta_store = meta_store
        self._db_path = Path(db_path) if db_path else None
        self._transport = transport
        self._timeout = timeout

    def _extension_center(self) -> ExtensionCenter:
        if self._center is None:
            center = getattr(self.ap, 'product_extensions', None)
            if center is None:
                center = ExtensionCenter(self.ap)
                self.ap.product_extensions = center
            self._center = center
        return self._center

    def _meta_store_for(self, context) -> SkillMetaStore:
        if self._meta_store is not None:
            self._meta_store.ensure_schema()
            return self._meta_store
        store = SkillMetaStore(
            self._db_path or _default_db_path(),
            SkillScope(str(context.workspace_uuid), str(context.instance_uuid)),
        )
        store.ensure_schema()
        return store

    async def _download(self, url: str) -> tuple[bytes, str, str]:
        await validate_public_https(url)
        current = url
        headers = {
            'Accept': 'application/zip, text/markdown, text/plain;q=0.8, */*;q=0.1',
            'Accept-Encoding': 'identity',
            'User-Agent': 'KnowledgeHub/2.0 skill-installer',
        }
        try:
            async with httpx.AsyncClient(
                transport=self._transport,
                trust_env=False,
                timeout=self._timeout,
                follow_redirects=False,
            ) as client:
                for redirects in range(MAX_REDIRECTS + 1):
                    async with client.stream('GET', current, headers=headers) as response:
                        if response.status_code in {301, 302, 303, 307, 308}:
                            location = response.headers.get('location')
                            if not location:
                                raise SkillInstallError('下载地址重定向缺少目标', 'redirect_blocked')
                            if redirects >= MAX_REDIRECTS:
                                raise SkillInstallError('下载地址重定向超过 5 次', 'redirect_blocked')
                            current = urljoin(current, location)
                            try:
                                await validate_public_https(current)
                            except SkillInstallError as exc:
                                raise SkillInstallError(
                                    f'重定向被拒绝：{exc}',
                                    'redirect_blocked',
                                    details={'reason': exc.code},
                                ) from exc
                            continue
                        if response.status_code == 404:
                            raise SkillInstallError('链接资源不存在（404）', 'not_found')
                        if response.status_code >= 400:
                            raise SkillInstallError(
                                f'下载失败：HTTP {response.status_code}',
                                'network_unavailable',
                            )
                        length = response.headers.get('content-length')
                        if length and length.isdigit() and int(length) > MAX_DOWNLOAD_BYTES:
                            raise SkillInstallError('下载文件超过 30 MiB', 'too_large')
                        data = bytearray()
                        async for chunk in response.aiter_bytes(chunk_size=16384):
                            if len(data) + len(chunk) > MAX_DOWNLOAD_BYTES:
                                raise SkillInstallError('下载文件超过 30 MiB', 'too_large')
                            data.extend(chunk)
                        return bytes(data), response.headers.get('content-type', ''), current
        except SkillInstallError:
            raise
        except httpx.HTTPError as exc:
            raise SkillInstallError('下载失败：无法连接外部网络', 'network_unavailable') from exc
        raise SkillInstallError('下载地址重定向超过 5 次', 'redirect_blocked')

    async def install_url(self, url: str, *, actor: str = 'local-service') -> dict[str, Any]:
        original_url = (url or '').strip() if isinstance(url, str) else ''
        await validate_public_https(original_url)
        data, content_type, final_url = await self._download(original_url)
        filename = Path(urlsplit(final_url).path or '').name or 'skill.zip'
        analysis = analyze_skill_package(data, content_type=content_type, filename=filename)
        name = analysis['name']

        center = self._extension_center()
        service = center._skills_service()
        catalog = await service.catalog()
        builtin_names = {str(spec['name']) for spec in service.specs()}
        if name in builtin_names:
            raise SkillInstallError('不能通过链接安装覆盖内置/种子技能', 'builtin_protected')
        if name in catalog:
            raise SkillInstallError('同名技能已安装；本通道当前不覆盖已有技能', 'already_installed')

        try:
            rewritten, prepared_name = center._prepare_skill_zip(
                analysis['archive_bytes'], source='external'
            )
        except ExtensionError as exc:
            raise _extension_error(exc) from exc
        prepared_name = str(prepared_name or '')
        if prepared_name != name:
            raise SkillInstallError('技能包 name 在重写后不一致', 'invalid_package')
        package_sha256 = hashlib.sha256(rewritten).hexdigest()

        published = None
        try:
            published_result = await center.install_skill_zip(
                rewritten,
                'skill.zip',
                source='external',
                prepared=True,
                name=name,
            )
            published = dict(published_result.get('published') or published_result)
            metadata = dict(published.get('metadata') or {})
            metadata.setdefault('name', name)
            metadata['source'] = 'external'
            context = await service._context()
            store = self._meta_store_for(context)
            sync = store.sync_skill(
                metadata,
                revision=str(published.get('revision') or ''),
                digest=str(published.get('revision') or ''),
                actor=actor,
                action='skill.install.url',
                origin='install_url',
                source_kind='url',
                source_url=original_url,
                license_name=analysis.get('license') or '',
                license_declared=bool(analysis.get('license_declared')),
                version=str(analysis.get('version') or '0.0.0'),
                package_sha256=package_sha256,
                enabled=True,
                install_fields={
                    'name_confirmed': 0,
                    'suggested_name': str(analysis.get('display_name') or name),
                    'purpose': str(analysis.get('summary') or analysis.get('description') or '')[:500],
                    'installed': 1,
                },
            )
        except Exception as exc:
            if published is not None:
                await self._rollback(name)
            if isinstance(exc, SkillInstallError):
                raise
            if isinstance(exc, ExtensionError):
                raise _extension_error(exc) from exc
            raise SkillInstallError(
                f'技能安装写入失败：{type(exc).__name__}: {str(exc)[:200]}',
                'install_failed',
            ) from exc

        display_name = str(metadata.get('display_name') or name)
        return {
            'ok': True,
            'installed': True,
            'restart_required': False,
            'skill': {
                'name': name,
                'display_name': display_name,
                'version': str(analysis.get('version') or '0.0.0'),
                'source': 'external',
                'source_kind': 'url',
                'source_url': original_url,
                'final_url': final_url,
                'license': str(analysis.get('license') or ''),
                'license_declared': bool(analysis.get('license_declared')),
                'sha256': package_sha256,
                'revision': str(published.get('revision') or ''),
                'audit_id': sync.get('audit_id'),
            },
            'catalog_refreshed': True,
        }

    async def _rollback(self, name: str) -> None:
        center = self._extension_center()
        service = center._skills_service()
        try:
            repository = service._repository()
            context = await service._context()
            await repository.delete_skill(context, name)
            await service.catalog(force=True)
            await service._refresh_manager(context)
        except Exception:  # noqa: BLE001 - 回滚失败以原始安装错误为准
            logger = getattr(self.ap, 'logger', None)
            warn = getattr(logger, 'warning', None)
            if callable(warn):
                warn(f'安装失败后回滚技能失败：{name}')


def _extension_error(exc: ExtensionError) -> SkillInstallError:
    mapping = {
        'extension_license_missing': 'license_missing',
        'extension_builtin': 'builtin_protected',
        'extension_upload_too_large': 'too_large',
        'extension_archive_invalid': 'unsupported_archive',
    }
    return SkillInstallError(str(exc), mapping.get(exc.code, 'invalid_package'))


def get_installer(ap) -> SkillInstaller:
    installer = getattr(ap, 'product_skill_installer', None)
    if installer is None:
        installer = SkillInstaller(ap)
        ap.product_skill_installer = installer
    return installer


__all__ = [
    'MAX_DOWNLOAD_BYTES',
    'SkillInstallError',
    'SkillInstaller',
    'analyze_skill_package',
    'get_installer',
    'validate_public_https',
]
