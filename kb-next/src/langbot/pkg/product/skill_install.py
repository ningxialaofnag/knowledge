"""T1-6/T1-7：公网 HTTPS 技能包安装、自动分支与安全改造。

只用 ``ProductSkillService`` / ``SkillRepository`` / 扩展中心的发布链路，
不写 ``data/agent/skills`` 旧目录。下载、解包与包校验都在这里完成；成功后
同步 ``kbx_skill_*`` 元数据与审计，并刷新技能目录快照，因此无需重启。
T1-7 增加自动安装开关、缺许可本地自用确认、脚本转插件入口以及仅补
description/frontmatter 的改造预览；改造前不安装，原始文件与改动清单保留。
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import ipaddress
import json
import logging
import os
import re
import socket
import stat
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx
import yaml

from kb_core import config as kb_config

from .extensions import ExtensionCenter, ExtensionError, valid_license
from .skill_meta import (
    SkillMetaStore,
    SkillScope,
    default_skill_meta_db_path,
    sanitize_source_url,
)
from .skill_metadata import normalize_skill_metadata

logger = logging.getLogger(__name__)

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
PLUGIN_INSTALL_ENDPOINT = '/api/product/settings/extensions/upload'
PLUGIN_SETTINGS_HINT = '系统设置 → 插件与技能'
TRANSFORM_ID_RE = re.compile(r'^[a-f0-9]{16,64}$')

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


@dataclass(frozen=True)
class _ValidatedHttpsTarget:
    """一次校验的结果：保留原 URL，连接层只使用这里已校验的 IP。"""

    url: str
    host: str
    port: int
    addresses: tuple[str, ...]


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


async def _validated_https_target(url: str) -> _ValidatedHttpsTarget:
    """校验公网 HTTPS，并返回连接层可以固定使用的已校验地址。

    校验与连接必须使用同一次解析结果；若把域名原样交给 HTTP 客户端，它会再解析
    一次，攻击者可用 DNS rebinding 让第二次解析指向本机或内网（S-526）。
    """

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
        literal = str(address)
        return _ValidatedHttpsTarget(url=url, host=literal, port=port, addresses=(literal,))

    try:
        host = host.encode('idna').decode('ascii')
    except UnicodeError as exc:
        raise SkillInstallError('安装链接域名格式不正确', 'invalid_url') from exc

    try:
        loop = asyncio.get_running_loop()
        infos = await loop.run_in_executor(
            None,
            lambda: socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM),
        )
    except (socket.gaierror, OSError) as exc:
        raise SkillInstallError(f'无法解析链接域名：{host}', 'network_unavailable') from exc
    resolved: list[str] = []
    for info in infos or []:
        sockaddr = info[4] if len(info) > 4 else None
        if not sockaddr:
            continue
        candidate = str(sockaddr[0])
        if not _is_public_ip(candidate):
            raise SkillInstallError('链接域名解析到本机或内网地址，拒绝访问', 'private_network')
        if candidate not in resolved:
            resolved.append(candidate)
    if not resolved:
        raise SkillInstallError(f'无法解析链接域名：{host}', 'network_unavailable')
    return _ValidatedHttpsTarget(
        url=url,
        host=host,
        port=port,
        addresses=tuple(resolved),
    )


async def validate_public_https(url: str) -> str:
    """校验公网 HTTPS 地址并返回原 URL；域名会解析并检查全部地址。"""

    target = await _validated_https_target(url)
    return target.url


def _request_url_for_address(target: _ValidatedHttpsTarget, address: str) -> str:
    """把实际连接地址写入请求 URL；Host 和 TLS SNI 仍由原域名提供。"""

    parsed = urlsplit(target.url)
    host = f'[{address}]' if ':' in address else address
    netloc = f'{host}:{target.port}' if target.port != 443 else host
    return urlunsplit(('https', netloc, parsed.path or '/', parsed.query, ''))


def _request_host_header(target: _ValidatedHttpsTarget) -> str:
    host = f'[{target.host}]' if ':' in target.host else target.host
    return f'{host}:{target.port}' if target.port != 443 else host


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
    license_texts: list[str] | None = None,
    allow_missing_description: bool = False,
    allow_missing_license: bool = False,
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
    description_missing = False
    if not isinstance(description_value, str) or not description_value.strip():
        if not allow_missing_description:
            raise SkillInstallError('SKILL.md 缺少必需的 description', 'invalid_package')
        description = ''
        description_missing = True
    else:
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

    tests_value = merged.get('tests')
    if tests_value is not None and not isinstance(tests_value, (str, dict, list, tuple)):
        raise SkillInstallError('tests 必须是路径字符串、对象或路径列表', 'invalid_package')

    if len(body) > MAX_BODY_CHARS:
        raise SkillInstallError(f'技能正文超过 {MAX_BODY_CHARS} 字符', 'too_large')

    license_value = merged.get('license')
    if license_value is not None and not isinstance(license_value, str):
        raise SkillInstallError('license 必须是字符串', 'invalid_package')
    license_name = str(license_value or '').strip()
    has_license_file = bool(license_files)
    license_source = 'frontmatter' if license_name else ''
    if license_name:
        if not valid_license(license_name) and not has_license_file:
            raise SkillInstallError(
                f'license={license_name!r} 不是有效 SPDX 标识，且包内没有 LICENSE 文件',
                'license_invalid',
            )
        license_declared = True
    elif has_license_file:
        detected = _detect_license_from_texts(license_texts or [])
        license_name = detected or '包内 LICENSE（未识别 SPDX）'
        license_source = 'license_file_spdx' if detected else 'license_file_unrecognized'
        license_declared = True
    elif not allow_missing_license:
        raise SkillInstallError(
            '技能缺少许可证声明（frontmatter license 或 LICENSE 文件）；'
            '外部技能需用户确认本地自用后才能安装',
            'license_missing',
        )
    else:
        license_declared = False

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
        'license_source': license_source,
        'description_missing': description_missing,
        'version': str(version_value or '').strip(),
        'tests': tests_value,
        'meta': meta,
    }


def _detect_license_from_texts(texts: list[str]) -> str:
    """从包内 LICENSE 文本尽力识别 SPDX；识别不了返回空由调用方保留事实标记。"""

    joined = '\n'.join(str(item or '') for item in texts).lower()
    if not joined.strip():
        return ''
    patterns = (
        ('MIT', (r'\bmit license\b', r'permission is hereby granted, free of charge')),
        ('Apache-2.0', (r'apache license,?\s*version 2\.0', r'apache-2\.0')),
        ('BSD-3-Clause', (r'bsd 3-clause', r'bsd-3-clause', r'neither the name of')),
        ('BSD-2-Clause', (r'bsd 2-clause', r'bsd-2-clause')),
        ('GPL-3.0-only', (r'gnu general public license.*version 3',)),
        ('GPL-2.0-only', (r'gnu general public license.*version 2',)),
        ('LGPL-3.0-only', (r'gnu lesser general public license.*version 3',)),
        ('MPL-2.0', (r'mozilla public license.*version 2\.0', r'mpl-2\.0')),
        ('ISC', (r'\bisc license\b',)),
        ('Unlicense', (r'\bthe unlicense\b', r'this is free and unencumbered software')),
        ('CC0-1.0', (r'\bcc0 1\.0\b',)),
        ('CC-BY-4.0', (r'creative commons attribution 4\.0', r'cc-by-4\.0')),
    )
    for spdx, expressions in patterns:
        if any(re.search(expression, joined, re.DOTALL) for expression in expressions):
            return spdx
    return ''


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


def _analyze_archive(
    data: bytes,
    *,
    allow_missing_description: bool = False,
    allow_missing_license: bool = False,
) -> dict[str, Any]:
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
    license_texts = []
    for name in license_files:
        try:
            license_texts.append(files[name][:262144].decode('utf-8'))
        except (KeyError, UnicodeDecodeError):
            try:
                license_texts.append(files[name][:262144].decode('latin-1'))
            except KeyError:
                continue
    checked = _validate_package_meta(
        meta,
        body,
        license_files=license_files,
        license_texts=license_texts,
        allow_missing_description=allow_missing_description,
        allow_missing_license=allow_missing_license,
    )
    sample = _sample_status(checked.get('tests'), files, prefix)
    return {
        'package_format': 'zip',
        'name': checked['name'],
        'meta': checked['meta'],
        'body': body,
        'files': files,
        'skill_path': skill_path,
        'sample': sample,
        'warnings': [sample['warning']] if sample['warning'] else [],
        **checked,
    }


def _analyze_markdown(
    data: bytes,
    *,
    allow_missing_description: bool = False,
    allow_missing_license: bool = False,
) -> dict[str, Any]:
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
    checked = _validate_package_meta(
        meta,
        body,
        license_files=[],
        allow_missing_description=allow_missing_description,
        allow_missing_license=allow_missing_license,
    )
    sample = _sample_status(checked.get('tests'), {'SKILL.md': data}, '')
    return {
        'package_format': 'markdown',
        'name': checked['name'],
        'meta': checked['meta'],
        'body': body,
        'files': {'SKILL.md': data},
        'skill_path': 'SKILL.md',
        'sample': sample,
        'warnings': [sample['warning']] if sample['warning'] else [],
        **checked,
    }


def _markdown_as_zip(data: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('SKILL.md', data)
    return buffer.getvalue()


def _tests_declared(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple)):
        return any(_tests_declared(item) for item in value)
    if isinstance(value, dict):
        return bool(value)
    return False


def _tests_candidates(value: Any) -> list[str]:
    """从 tests 声明中取出可定位的包内路径；纯说明对象不强行当路径。"""

    candidates: list[str] = []

    def _add(item: str) -> None:
        text = item.strip().replace('\\', '/').removeprefix('./').lstrip('/')
        if not text:
            return
        if any(ch.isspace() for ch in text) or any(ch in text for ch in '，。；：、'):
            return
        if text not in candidates:
            candidates.append(text)

    if isinstance(value, str):
        _add(value)
    elif isinstance(value, (list, tuple)):
        for item in value:
            if isinstance(item, str):
                _add(item)
            elif isinstance(item, dict):
                candidates.extend(_tests_candidates(item))
    elif isinstance(value, dict):
        for key in ('path', 'dir', 'directory', 'file', 'files', 'sample', 'samples', 'cases'):
            if key in value:
                candidates.extend(_tests_candidates(value[key]))
    return candidates


def _sample_status(
    tests_value: Any,
    files: dict[str, bytes],
    prefix: str,
) -> dict[str, Any]:
    declared = _tests_declared(tests_value)
    candidates = _tests_candidates(tests_value)
    found: list[str] = []
    file_count = 0
    for candidate in candidates:
        root = f"{prefix}{candidate.rstrip('/')}"
        if root in files:
            found.append(candidate)
            file_count += 1
            continue
        nested = [name for name in files if name.startswith(root + '/')]
        if nested:
            found.append(candidate)
            file_count += len(nested)
    locatable: bool | None
    warning = ''
    if not declared:
        locatable = None
        warning = '未声明 tests/样例；外部包仍可安装，核心包应补样例。'
    elif not candidates:
        locatable = None
    else:
        locatable = bool(found)
        if not locatable:
            warning = f"tests 声明了 {'、'.join(candidates)}，但包内找不到对应样例。"
    return {
        'declared': declared,
        'locatable': locatable,
        'declared_paths': candidates,
        'found_paths': found,
        'files': file_count,
        'warning': warning,
    }


def analyze_skill_package(
    data: bytes,
    *,
    content_type: str = '',
    filename: str = '',
    allow_missing_description: bool = False,
    allow_missing_license: bool = False,
) -> dict[str, Any]:
    """只读校验下载内容，返回统一的分析结果；不安装、不写文件。"""

    if not data:
        raise SkillInstallError('下载内容为空', 'invalid_package')
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise SkillInstallError('技能包超过 30 MiB', 'too_large')
    if data[:2] == b'PK':
        result = _analyze_archive(
            data,
            allow_missing_description=allow_missing_description,
            allow_missing_license=allow_missing_license,
        )
        result['archive_bytes'] = data
        return result
    name_hint = Path(filename).suffix.lower()
    if name_hint == '.zip' or 'zip' in content_type.lower():
        raise SkillInstallError('下载内容不是有效的 ZIP', 'unsupported_archive')
    result = _analyze_markdown(
        data,
        allow_missing_description=allow_missing_description,
        allow_missing_license=allow_missing_license,
    )
    result['archive_bytes'] = _markdown_as_zip(data)
    return result


def _generated_description(analysis: dict[str, Any]) -> str:
    """从正文标题/首段生成可核对的 description，不凭空补业务含义。"""

    body = str(analysis.get('body') or '')
    title = ''
    snippet = ''
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line:
            if snippet:
                break
            continue
        if line.startswith('```'):
            if snippet:
                break
            continue
        heading = re.match(r'^#{1,6}\s+(.+)$', line)
        if heading:
            if not title:
                title = heading.group(1).strip()
            if snippet:
                break
            continue
        if line.startswith(('<!--', '![')):
            continue
        cleaned = re.sub(r'[`*_>#]+', ' ', line)
        cleaned = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', cleaned)
        cleaned = re.sub(r'\s+', ' ', cleaned).strip(' -:：')
        if cleaned:
            snippet = cleaned
            break
    if len(snippet) >= 20:
        generated = f'由智能体补写：{snippet}'
    elif title:
        generated = f'由智能体补写：用于{title}相关任务。'
    else:
        generated = f"由智能体补写：用于{analysis.get('name') or '该'}技能相关任务。"
    return generated[:MAX_DESCRIPTION_CHARS]


def _add_generated_description(text: str, description: str) -> str:
    """只在 frontmatter 插入/替换 description，正文与其他字段原样保留。"""

    match = _FRONTMATTER_RE.match(text)
    if not match:
        raise SkillInstallError(
            'SKILL.md 没有可解析的 frontmatter，无法只补字段完成改造',
            'invalid_package',
            details={'field': 'frontmatter', 'transformable': False},
        )
    lines = match.group(1).splitlines()
    yaml_line = yaml.safe_dump({'description': description}, allow_unicode=True, sort_keys=False).strip()
    description_index = None
    for index, line in enumerate(lines):
        if re.match(r'^description\s*:', line):
            description_index = index
            break
    if description_index is not None:
        current = re.match(r'^description\s*:\s*(.*)$', lines[description_index])
        value = (current.group(1) if current else '').strip()
        if value not in {'', "''", '""', 'null', '~'}:
            raise SkillInstallError(
                'description 已存在但为空值以外的内容，不能安全改造',
                'invalid_package',
                details={'field': 'description', 'transformable': False},
            )
        lines[description_index] = yaml_line
    else:
        lines.append(yaml_line)
    return '---\n' + '\n'.join(lines) + '\n---' + text[match.end():]


def _zip_files(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _plugin_actions(scripts: list[str] | None = None) -> dict[str, Any]:
    return {
        'branch': 'plugin',
        'auto_executed': False,
        'requires_confirmation': True,
        'scripts': list(scripts or []),
        'plugin_install': {
            'endpoint': PLUGIN_INSTALL_ENDPOINT,
            'settings': PLUGIN_SETTINGS_HINT,
            'package_format': 'lbpkg',
            'note': '脚本不能按纯技能安装；需封装为插件后按插件许可与权限规则确认安装。',
        },
    }


def _transform_store_root(root: Path | str | None = None) -> Path:
    if root:
        return Path(root)
    configured = os.environ.get('LANGBOT_DATA_ROOT', '').strip()
    base = Path(configured) if configured else Path(kb_config.KB_DATA_ROOT) / 'product'
    return base / 'skill_transforms'


def _default_db_path() -> Path:
    return default_skill_meta_db_path()


def _published_record(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        return {}
    record = dict(value)
    for key in ('skill', 'published'):
        inner = record.get(key)
        if isinstance(inner, Mapping):
            return dict(inner)
    return record


def published_skill_record(published: Any, *, name: str = '') -> dict[str, Any]:
    """兼容文件仓库 dict 与数据库 list 的发布返回形态，不增删技能字段。"""

    if isinstance(published, (list, tuple)):
        records = [_published_record(item) for item in published]
        if name:
            for record in records:
                if str(record.get('name') or '') == name:
                    return record
        return next((record for record in records if record), {})
    return _published_record(published)


def open_skill_meta_store(
    context: Any,
    *,
    meta_store: SkillMetaStore | None = None,
    db_path: Path | str | None = None,
) -> SkillMetaStore:
    if meta_store is not None:
        meta_store.ensure_schema()
        return meta_store
    store = SkillMetaStore(
        Path(db_path) if db_path else _default_db_path(),
        SkillScope(str(context.workspace_uuid), str(context.instance_uuid)),
    )
    store.ensure_schema()
    return store


async def sync_installed_skill_metadata(
    ap,
    *,
    service: Any,
    store: SkillMetaStore,
    catalog: Mapping[str, Any],
    name: str,
    analysis: Mapping[str, Any],
    metadata: Mapping[str, Any],
    published: Mapping[str, Any],
    actor: str,
    action: str,
    origin: str,
    source_kind: str,
    source: str = 'external',
    source_url: str = '',
    package_sha256: str = '',
    name_confirmed: int = 0,
) -> dict[str, Any]:
    """URL 安装与上传安装共用的 kbx 元数据/版本/别名/审计同步。"""

    stale_cleanup = None
    if name not in catalog and store.get_meta(name) is not None:
        # 目录中没有该技能但 kbx_skill_* 残留同名当前索引时，按“新装”清理（S-505）。
        stale_cleanup = store.forget_installed(
            name,
            actor=actor,
            action='skill.install.stale_cleanup',
            reason='installed_skill_absent_from_catalog',
        )
    from .skill_naming import suggest_naming

    others = [
        (key, item)
        for key, item in catalog.items()
        if str(item.get('id') or key) != name and str(key) != name
    ]
    existing_names = {
        str(item.get('name') or '') for _key, item in others if item.get('name')
    } | {str(key) for key, _item in others}
    existing_aliases = {
        str(alias)
        for _key, item in others
        for alias in (item.get('aliases') or [])
        if alias
    }
    suggestion = suggest_naming(
        {
            'id': name,
            'name': name,
            'display_name': str(analysis.get('display_name') or name),
            'summary': str(analysis.get('summary') or ''),
            'description': str(analysis.get('description') or ''),
            'kind': str(analysis.get('kind') or ''),
            'source': source,
            'license': str(analysis.get('license') or ''),
            'version': str(analysis.get('version') or ''),
        },
        existing_names=existing_names,
        existing_aliases=existing_aliases,
    )
    settings = store.get_settings() or {}
    ask_name = bool(settings.get('ask_name', 1)) if settings else True
    source_url = sanitize_source_url(source_url)
    sync = store.sync_skill(
        metadata,
        revision=str(published.get('revision') or ''),
        digest=str(published.get('revision') or ''),
        actor=actor,
        action=action,
        origin=origin,
        source_kind=source_kind,
        source_url=source_url,
        license_name=str(analysis.get('license') or ''),
        license_declared=bool(analysis.get('license_declared')),
        version=str(analysis.get('version') or '0.0.0'),
        package_sha256=package_sha256,
        enabled=True,
        install_fields={
            'name_confirmed': name_confirmed,
            'suggested_name': suggestion['suggested_name'],
            'purpose': suggestion['purpose'],
            'applicable': suggestion['applicable'],
            'not_applicable': suggestion['not_applicable'],
            'installed': 1,
        },
    )
    return {
        'sync': sync,
        'suggestion': suggestion,
        'stale_cleanup': stale_cleanup,
        'ask_name': ask_name,
    }


async def apply_install_naming(
    ap,
    *,
    service: Any,
    store: SkillMetaStore,
    name: str,
    suggestion: Mapping[str, Any],
    ask_name: bool,
    actor: str,
) -> None:
    """安装完成后加载命名覆盖，并按设置应用自动命名；失败不推翻已成功安装。"""

    try:
        from .skill_naming import SkillNamingService

        naming = getattr(ap, 'product_skill_naming', None)
        if naming is None:
            naming = SkillNamingService(ap, skills=service, meta_store=store)
        await naming.load()
        if not ask_name:
            await naming.rename(name, str(suggestion.get('suggested_name') or ''), actor=actor)
    except Exception as exc:  # noqa: BLE001 - 命名覆盖失败不推翻已成功安装
        warn = getattr(getattr(ap, 'logger', None), 'warning', None)
        if callable(warn):
            warn(f'安装后加载或应用中文命名失败：{type(exc).__name__}: {str(exc)[:160]}')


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
        transform_root: Path | str | None = None,
    ) -> None:
        self.ap = ap
        self._center = center
        self._meta_store = meta_store
        self._db_path = Path(db_path) if db_path else None
        self._transport = transport
        self._timeout = timeout
        self._transform_root = Path(transform_root) if transform_root else None

    def _extension_center(self) -> ExtensionCenter:
        if self._center is None:
            center = getattr(self.ap, 'product_extensions', None)
            if center is None:
                center = ExtensionCenter(self.ap)
                self.ap.product_extensions = center
            self._center = center
        return self._center

    def _meta_store_for(self, context) -> SkillMetaStore:
        return open_skill_meta_store(
            context, meta_store=self._meta_store, db_path=self._db_path
        )

    async def _store(self) -> SkillMetaStore:
        center = self._extension_center()
        service = center._skills_service()
        context = await service._context()
        return self._meta_store_for(context)

    async def get_settings(self) -> dict[str, Any]:
        row = (await self._store()).get_settings() or {}
        return {
            'auto_install': bool(row.get('auto_install', 1)),
            'ask_name': bool(row.get('ask_name', 1)),
        }

    async def write_settings(
        self,
        *,
        auto_install: bool | None = None,
        ask_name: bool | None = None,
        actor: str = 'local-service',
    ) -> dict[str, Any]:
        return (await self._store()).write_settings(
            auto_install=auto_install, ask_name=ask_name, actor=actor
        )

    @staticmethod
    def _plugin_error(exc: SkillInstallError) -> SkillInstallError:
        if exc.code == 'script_requires_confirm':
            file_name = str((exc.details or {}).get('file') or '')
            exc.details = {**(exc.details or {}), **_plugin_actions([file_name] if file_name else [])}
        return exc

    @staticmethod
    def _license_error(exc: SkillInstallError) -> SkillInstallError:
        if exc.code == 'license_missing':
            exc.details = {
                **(exc.details or {}),
                'requires_confirmation': True,
                'confirm_local_use': {
                    'endpoint': '/api/product/settings/extensions/skills/install-url',
                    'body_field': 'confirm_local_use',
                    'note': '用户确认仅本地自用后重试；不补写作者许可，不对外分发。',
                },
            }
        return exc

    async def _download(self, url: str) -> tuple[bytes, str, str]:
        current = url
        headers = {
            'Accept': 'application/zip, text/markdown, text/plain;q=0.8, */*;q=0.1',
            'Accept-Encoding': 'identity',
            'User-Agent': 'KnowledgeHub/2.0 skill-installer',
        }
        try:
            target = await _validated_https_target(current)
            for redirects in range(MAX_REDIRECTS + 1):
                redirect_location = ''
                connect_error: Exception | None = None
                for address in target.addresses:
                    request_url = _request_url_for_address(target, address)
                    request_headers = {
                        **headers,
                        'Host': _request_host_header(target),
                    }
                    try:
                        async with httpx.AsyncClient(
                            transport=self._transport,
                            trust_env=False,
                            timeout=self._timeout,
                            follow_redirects=False,
                        ) as client:
                            async with client.stream(
                                'GET',
                                request_url,
                                headers=request_headers,
                                extensions={'sni_hostname': target.host},
                            ) as response:
                                if response.status_code in {301, 302, 303, 307, 308}:
                                    location = response.headers.get('location')
                                    if not location:
                                        raise SkillInstallError(
                                            '下载地址重定向缺少目标', 'redirect_blocked'
                                        )
                                    if redirects >= MAX_REDIRECTS:
                                        raise SkillInstallError(
                                            '下载地址重定向超过 5 次', 'redirect_blocked'
                                        )
                                    redirect_location = location
                                    break
                                if response.status_code == 404:
                                    raise SkillInstallError(
                                        '链接资源不存在（404）', 'not_found'
                                    )
                                if response.status_code >= 400:
                                    raise SkillInstallError(
                                        f'下载失败：HTTP {response.status_code}',
                                        'network_unavailable',
                                    )
                                length = response.headers.get('content-length')
                                if (
                                    length
                                    and length.isdigit()
                                    and int(length) > MAX_DOWNLOAD_BYTES
                                ):
                                    raise SkillInstallError(
                                        '下载文件超过 30 MiB', 'too_large'
                                    )
                                data = bytearray()
                                async for chunk in response.aiter_bytes(chunk_size=16384):
                                    if len(data) + len(chunk) > MAX_DOWNLOAD_BYTES:
                                        raise SkillInstallError(
                                            '下载文件超过 30 MiB', 'too_large'
                                        )
                                    data.extend(chunk)
                                return (
                                    bytes(data),
                                    response.headers.get('content-type', ''),
                                    current,
                                )
                    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                        connect_error = exc
                        continue
                if redirect_location:
                    current = urljoin(current, redirect_location)
                    try:
                        target = await _validated_https_target(current)
                    except SkillInstallError as exc:
                        raise SkillInstallError(
                            f'重定向被拒绝：{exc}',
                            'redirect_blocked',
                            details={'reason': exc.code},
                        ) from exc
                    continue
                if connect_error is not None:
                    raise SkillInstallError(
                        '下载失败：无法连接外部网络', 'network_unavailable'
                    ) from connect_error
                raise SkillInstallError(
                    '下载失败：无法连接外部网络', 'network_unavailable'
                )
        except SkillInstallError:
            raise
        except httpx.HTTPError as exc:
            raise SkillInstallError('下载失败：无法连接外部网络', 'network_unavailable') from exc
        raise SkillInstallError('下载地址重定向超过 5 次', 'redirect_blocked')

    @staticmethod
    def _audit_url(value: Any) -> str:
        """统一 URL 脱敏口径：只保留协议/主机/路径，去掉 userinfo/query/fragment。"""

        return sanitize_source_url(value)

    async def _record_rejection(
        self,
        url: str,
        exc: SkillInstallError,
        *,
        actor: str,
        entry: str,
    ) -> None:
        """记录被拒绝的安装尝试；只写错误码与元数据，不写包内容或凭据。"""

        try:
            store = await self._store()
            store.record_audit(
                actor=actor,
                action='skill.install.rejected',
                target='external-package',
                detail={
                    'entry': entry,
                    'code': str(exc.code or ''),
                    'message': str(exc)[:500],
                    'source_url': self._audit_url(url),
                    'details': dict(exc.details or {}),
                },
                result='rejected',
            )
        except Exception:  # noqa: BLE001 - 审计失败不改变原始安装错误
            logger.warning('安装拒绝审计写入失败：%s', getattr(exc, 'code', 'unknown'))

    async def _record_branch(
        self,
        url: str,
        *,
        actor: str,
        decision: str,
        code: str = '',
        name: str = '',
        sample: dict[str, Any] | None = None,
        message: str = '',
    ) -> None:
        """记录自动安装的待确认/转插件/关闭分支，证明没有静默安装。"""

        try:
            store = await self._store()
            store.record_audit(
                actor=actor,
                action='skill.install.branch',
                target=name or 'external-package',
                detail={
                    'decision': decision,
                    'code': code,
                    'name': name,
                    'message': message[:500],
                    'sample': dict(sample or {}),
                    'source_url': self._audit_url(url),
                },
            )
        except Exception:  # noqa: BLE001 - 审计失败不阻断分支返回
            logger.warning('安装分支审计写入失败：%s', decision)

    async def _record_acceptance(
        self,
        name: str,
        *,
        actor: str,
        url: str,
        analysis: dict[str, Any],
        package_sha256: str,
        install_audit_id: Any,
    ) -> int | None:
        """记录成功安装的验收摘要：字段、许可、凭据/路径/大小/脚本与样例。"""

        try:
            store = await self._store()
            return store.record_audit(
                actor=actor,
                action='skill.install.acceptance',
                target=name,
                detail={
                    'name': name,
                    'source_url': self._audit_url(url),
                    'package_sha256': package_sha256,
                    'checks': {
                        'required_fields': True,
                        'license_declared': bool(analysis.get('license_declared')),
                        'credential_scan': 'clean',
                        'path_check': 'clean',
                        'size_limit': 'pass',
                        'script_check': 'clean',
                        'sample': dict(analysis.get('sample') or {}),
                    },
                    'warnings': list(analysis.get('warnings') or []),
                    'install_audit_id': install_audit_id,
                },
            )
        except Exception:  # noqa: BLE001 - 验收审计失败不推翻已完成的安装
            logger.warning('安装验收审计写入失败：%s', name)
            return None

    async def install_url(
        self,
        url: str,
        *,
        actor: str = 'local-service',
        confirm_local_use: bool = False,
    ) -> dict[str, Any]:
        original_url = (url or '').strip() if isinstance(url, str) else ''
        try:
            await validate_public_https(original_url)
            data, content_type, final_url = await self._download(original_url)
            filename = Path(urlsplit(final_url).path or '').name or 'skill.zip'
            try:
                analysis = analyze_skill_package(
                    data,
                    content_type=content_type,
                    filename=filename,
                    allow_missing_license=bool(confirm_local_use),
                )
            except SkillInstallError as exc:
                raise self._license_error(self._plugin_error(exc))
            return await self._install_analysis(
                analysis,
                original_url=original_url,
                final_url=final_url,
                actor=actor,
                confirm_local_use=bool(confirm_local_use),
            )
        except SkillInstallError as exc:
            await self._record_rejection(original_url, exc, actor=actor, entry='install_url')
            raise

    async def auto_install_url(self, url: str, *, actor: str = 'chat-assistant') -> dict[str, Any]:
        """按自动安装设置处理 URL；拒绝和分支都写审计。"""

        original_url = (url or '').strip() if isinstance(url, str) else ''
        try:
            return await self._auto_install_url_impl(original_url, actor=actor)
        except SkillInstallError as exc:
            await self._record_rejection(
                original_url, exc, actor=actor, entry='auto_install_url'
            )
            raise

    async def _auto_install_url_impl(
        self, original_url: str, *, actor: str = 'chat-assistant'
    ) -> dict[str, Any]:
        settings = await self.get_settings()
        if not settings['auto_install']:
            message = (
                '自动安装已关闭，本次未安装。'
                f'到{PLUGIN_SETTINGS_HINT}用链接安装，或在设置中重新开启自动安装。'
            )
            await self._record_branch(
                original_url,
                actor=actor,
                decision='auto_install_disabled',
                message=message,
            )
            return {
                'ok': True,
                'installed': False,
                'decision': 'auto_install_disabled',
                'requires_confirmation': False,
                'message': message,
            }
        await validate_public_https(original_url)
        data, content_type, final_url = await self._download(original_url)
        filename = Path(urlsplit(final_url).path or '').name or 'skill.zip'
        try:
            analysis = analyze_skill_package(data, content_type=content_type, filename=filename)
        except SkillInstallError as exc:
            if exc.code == 'license_missing':
                self._license_error(exc)
                try:
                    lenient = analyze_skill_package(
                        data,
                        content_type=content_type,
                        filename=filename,
                        allow_missing_license=True,
                    )
                except SkillInstallError:
                    lenient = {}
                await self._record_branch(
                    original_url,
                    actor=actor,
                    decision='needs_license_confirmation',
                    code=exc.code,
                    name=str(lenient.get('name') or ''),
                    sample=dict(lenient.get('sample') or {}),
                    message=str(exc),
                )
                return {
                    'ok': True,
                    'installed': False,
                    'decision': 'needs_license_confirmation',
                    'code': exc.code,
                    'requires_confirmation': True,
                    'name': str(lenient.get('name') or ''),
                    'display_name': str(lenient.get('display_name') or ''),
                    'message': str(exc),
                    'confirm_local_use': dict((exc.details or {}).get('confirm_local_use') or {}),
                    'details': dict(exc.details or {}),
                }
            if exc.code == 'script_requires_confirm':
                self._plugin_error(exc)
                details = dict(exc.details or {})
                await self._record_branch(
                    original_url,
                    actor=actor,
                    decision='plugin_required',
                    code=exc.code,
                    message=str(exc),
                )
                return {
                    'ok': True,
                    'installed': False,
                    'decision': 'plugin_required',
                    'code': exc.code,
                    'requires_confirmation': True,
                    'message': str(exc),
                    'details': details,
                    # 插件分支只给安装入口，不执行包内脚本。
                    **{
                        key: details[key]
                        for key in ('branch', 'plugin_install', 'auto_executed')
                        if key in details
                    },
                }
            if exc.code == 'invalid_package':
                try:
                    return await self._save_transform(
                        data,
                        content_type=content_type,
                        filename=filename,
                        original_url=original_url,
                        actor=actor,
                    )
                except SkillInstallError:
                    raise exc
            raise
        return await self._install_analysis(
            analysis,
            original_url=original_url,
            final_url=final_url,
            actor=actor,
        )

    async def preview_transform_url(self, url: str, *, actor: str = 'local-service') -> dict[str, Any]:
        original_url = (url or '').strip() if isinstance(url, str) else ''
        try:
            await validate_public_https(original_url)
            data, content_type, final_url = await self._download(original_url)
            filename = Path(urlsplit(final_url).path or '').name or 'skill.zip'
            try:
                return await self._save_transform(
                    data,
                    content_type=content_type,
                    filename=filename,
                    original_url=original_url,
                    actor=actor,
                )
            except SkillInstallError as exc:
                raise self._license_error(self._plugin_error(exc))
        except SkillInstallError as exc:
            await self._record_rejection(
                original_url, exc, actor=actor, entry='preview_transform_url'
            )
            raise

    async def _install_analysis(
        self,
        analysis: dict[str, Any],
        *,
        original_url: str,
        final_url: str,
        actor: str,
        confirm_local_use: bool = False,
    ) -> dict[str, Any]:
        name = analysis['name']
        safe_original_url = self._audit_url(original_url)
        safe_final_url = self._audit_url(final_url)

        center = self._extension_center()
        service = center._skills_service()
        catalog = await service.catalog()
        builtin_names = {str(spec['name']) for spec in service.specs()}
        if name in builtin_names:
            raise SkillInstallError('不能通过链接安装覆盖内置/种子技能', 'builtin_protected')
        if name in catalog:
            raise SkillInstallError('同名技能已安装；本通道当前不覆盖已有技能', 'already_installed')

        if bool(analysis.get('license_declared')):
            try:
                rewritten, prepared_name = center._prepare_skill_zip(
                    analysis['archive_bytes'], source='external'
                )
            except ExtensionError as exc:
                raise _extension_error(exc) from exc
            prepared_name = str(prepared_name or '')
            if prepared_name != name:
                raise SkillInstallError('技能包 name 在重写后不一致', 'invalid_package')
        else:
            if not confirm_local_use:
                raise SkillInstallError(
                    '技能缺少许可证声明；外部技能需用户确认本地自用后才能安装',
                    'license_missing',
                )
            # 本地自用确认：不替作者补许可，不添加 LICENSE 文件，保持缺许可事实。
            try:
                rewritten, prepared_name = center._prepare_skill_zip(
                    analysis['archive_bytes'],
                    source='external',
                    allow_missing_license=True,
                )
            except ExtensionError as exc:
                raise _extension_error(exc) from exc
            prepared_name = str(prepared_name or '')
            if prepared_name != name:
                raise SkillInstallError('技能包 name 在重写后不一致', 'invalid_package')
        package_sha256 = hashlib.sha256(rewritten).hexdigest()

        published = None
        stale_cleanup = None
        acceptance_audit_id = None
        try:
            published_result = await center.install_skill_zip(
                rewritten,
                'skill.zip',
                source='external',
                prepared=True,
                name=name,
            )
            published = published_skill_record(
                published_result.get('published') or published_result, name=name
            )
            metadata = dict(published.get('metadata') or {})
            metadata.setdefault('name', name)
            metadata['source'] = 'external'
            context = await service._context()
            store = self._meta_store_for(context)
            synced = await sync_installed_skill_metadata(
                self.ap,
                service=service,
                store=store,
                catalog=catalog,
                name=name,
                analysis=analysis,
                metadata=metadata,
                published=published,
                actor=actor,
                action='skill.install.url',
                origin='install_url',
                source_kind='url',
                source='external',
                source_url=safe_original_url,
                package_sha256=package_sha256,
                name_confirmed=0,
            )
            sync = synced['sync']
            suggestion = synced['suggestion']
            stale_cleanup = synced['stale_cleanup']
            if confirm_local_use:
                store.record_audit(
                    actor=actor,
                    action='skill.license.local_use_confirmed',
                    target=name,
                    detail={
                        'source_url': safe_original_url,
                        'license': str(analysis.get('license') or ''),
                        'license_declared': False,
                        'confirmed': True,
                        'note': '用户确认仅本地自用；未补写作者许可。',
                    },
                )
            acceptance_audit_id = await self._record_acceptance(
                name,
                actor=actor,
                url=safe_original_url,
                analysis=analysis,
                package_sha256=package_sha256,
                install_audit_id=sync.get('audit_id'),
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

        await apply_install_naming(
            self.ap,
            service=service,
            store=store,
            name=name,
            suggestion=suggestion,
            ask_name=bool(synced.get('ask_name', True)),
            actor=actor,
        )
        catalog_after = await service.catalog()
        named = catalog_after.get(name) or {}
        display_name = str(named.get('name') or metadata.get('display_name') or name)
        return {
            'ok': True,
            'installed': True,
            'decision': 'installed',
            'restart_required': False,
            'skill': {
                'name': name,
                'display_name': display_name,
                'version': str(analysis.get('version') or '0.0.0'),
                'source': 'external',
                'source_kind': 'url',
                'source_url': safe_original_url,
                'final_url': safe_final_url,
                'license': str(analysis.get('license') or ''),
                'license_declared': bool(analysis.get('license_declared')),
                'license_source': str(analysis.get('license_source') or ''),
                'license_confirmed_local_use': bool(confirm_local_use),
                'sha256': package_sha256,
                'revision': str(published.get('revision') or ''),
                'audit_id': sync.get('audit_id'),
                'name_confirmed': bool(named.get('name_confirmed')),
                'suggested_name': str(named.get('suggested_name') or suggestion['suggested_name']),
            },
            'naming': {
                'suggested_name': str(named.get('suggested_name') or suggestion['suggested_name']),
                'alternatives': suggestion['alternatives'],
                'purpose': str(named.get('purpose') or suggestion['purpose']),
                'applicable': str(named.get('applicable') or suggestion['applicable']),
                'not_applicable': str(named.get('not_applicable') or suggestion['not_applicable']),
                'name_confirmed': bool(named.get('name_confirmed')),
            },
            'acceptance': {
                'audit_id': acceptance_audit_id,
                'warnings': list(analysis.get('warnings') or []),
                'sample': dict(analysis.get('sample') or {}),
            },
            'stale_metadata_cleanup': stale_cleanup,
            'catalog_refreshed': True,
        }

    async def _save_transform(
        self,
        data: bytes,
        *,
        content_type: str,
        filename: str,
        original_url: str,
        actor: str,
    ) -> dict[str, Any]:
        safe_original_url = self._audit_url(original_url)
        try:
            analysis = analyze_skill_package(
                data,
                content_type=content_type,
                filename=filename,
                allow_missing_description=True,
                allow_missing_license=True,
            )
        except SkillInstallError as exc:
            raise self._license_error(self._plugin_error(exc))
        name = str(analysis['name'])
        if not analysis.get('description_missing'):
            if not analysis.get('license_declared'):
                raise SkillInstallError(
                    '技能缺少许可证声明；本改造器不替作者补许可，需用户确认本地自用后安装',
                    'license_missing',
                )
            return {
                'ok': True,
                'installed': False,
                'decision': 'no_transform_needed',
                'name': name,
                'message': '技能格式已符合标准，无需改造；可直接安装。',
            }
        skill_path = str(analysis.get('skill_path') or 'SKILL.md')
        files = dict(analysis.get('files') or {})
        original_text = bytes(files.get(skill_path) or b'').decode('utf-8')
        description = _generated_description(analysis)
        transformed_text = _add_generated_description(original_text, description)
        files[skill_path] = transformed_text.encode('utf-8')
        transformed = _zip_files(files)
        after_analysis = analyze_skill_package(
            transformed,
            content_type='application/zip',
            filename='transformed.zip',
            allow_missing_license=True,
        )
        if str(after_analysis.get('name') or '') != name:
            raise SkillInstallError('改造后技能 name 发生变化', 'invalid_package')
        before_sha = hashlib.sha256(data).hexdigest()
        after_sha = hashlib.sha256(transformed).hexdigest()
        transform_id = hashlib.sha256(data + b'|' + transformed).hexdigest()[:24]
        root = _transform_store_root(self._transform_root)
        directory = root / transform_id
        directory.mkdir(parents=True, exist_ok=True)
        is_zip = data[:2] == b'PK'
        original_name = 'original.zip' if is_zip else 'original.md'
        (directory / original_name).write_bytes(data)
        (directory / 'transformed.zip').write_bytes(transformed)
        changes = [
            {
                'field': 'description',
                'action': 'added',
                'before': '',
                'after': description,
                'generated': True,
                'note': '由智能体补写；正文与其他字段未改。',
            }
        ]
        manifest = {
            'schema': 'kb.skill-transform/v1',
            'transform_id': transform_id,
            'created_at': datetime.now(timezone.utc).isoformat(),
            'actor': actor,
            'source_url': safe_original_url,
            'name': name,
            'before_sha256': before_sha,
            'after_sha256': after_sha,
            'license': str(after_analysis.get('license') or ''),
            'license_declared': bool(after_analysis.get('license_declared')),
            'license_missing': not bool(after_analysis.get('license_declared')),
            'description_generated': True,
            'changes': changes,
            'sample': dict(after_analysis.get('sample') or {}),
            'warnings': list(after_analysis.get('warnings') or []),
            'preserved': {
                'original': original_name,
                'transformed': 'transformed.zip',
                'body_unchanged': True,
                'license_not_added': True,
            },
        }
        (directory / 'manifest.json').write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8'
        )
        store = await self._store()
        audit_id = store.record_audit(
            actor=actor,
            action='skill.transform.preview',
            target=name,
            detail={
                'transform_id': transform_id,
                'source_url': safe_original_url,
                'changes': changes,
                'before_sha256': before_sha,
                'after_sha256': after_sha,
                'license_missing': bool(manifest['license_missing']),
                'sample': dict(manifest.get('sample') or {}),
                'warnings': list(manifest.get('warnings') or []),
                'installed': False,
            },
        )
        return {
            'ok': True,
            'installed': False,
            'decision': 'needs_transform',
            'requires_confirmation': True,
            'transform_id': transform_id,
            'name': name,
            'changes': changes,
            'license_missing': bool(manifest['license_missing']),
            'before_sha256': before_sha,
            'after_sha256': after_sha,
            'audit_id': audit_id,
            'warnings': list(manifest.get('warnings') or []),
            'sample': dict(manifest.get('sample') or {}),
            'message': '技能缺少 description；已由智能体补写并保留原文件，确认改动后才安装。',
            'install': {
                'endpoint': (
                    '/api/product/settings/extensions/skills/transforms/'
                    f'{transform_id}/install'
                ),
                'confirm_local_use': bool(manifest['license_missing']),
            },
        }

    async def install_transform(
        self,
        transform_id: str,
        *,
        actor: str = 'local-service',
        confirm_local_use: bool = False,
    ) -> dict[str, Any]:
        try:
            return await self._install_transform_impl(
                transform_id, actor=actor, confirm_local_use=confirm_local_use
            )
        except SkillInstallError as exc:
            await self._record_rejection(
                f"transform://{transform_id}",
                exc,
                actor=actor,
                entry='install_transform',
            )
            raise

    async def _install_transform_impl(
        self,
        transform_id: str,
        *,
        actor: str = 'local-service',
        confirm_local_use: bool = False,
    ) -> dict[str, Any]:
        value = str(transform_id or '').strip()
        if not TRANSFORM_ID_RE.fullmatch(value):
            raise SkillInstallError('改造记录编号不合法', 'invalid_package')
        directory = _transform_store_root(self._transform_root) / value
        manifest_path = directory / 'manifest.json'
        transformed_path = directory / 'transformed.zip'
        if not manifest_path.is_file() or not transformed_path.is_file():
            raise SkillInstallError('找不到这次改造记录，请重新检查链接', 'not_found')
        try:
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as exc:
            raise SkillInstallError('改造记录损坏，请重新检查链接', 'invalid_package') from exc
        safe_source_url = self._audit_url(str(manifest.get('source_url') or ''))
        data = transformed_path.read_bytes()
        if hashlib.sha256(data).hexdigest() != str(manifest.get('after_sha256') or ''):
            raise SkillInstallError('改造后的文件校验失败，请重新检查链接', 'invalid_package')
        if manifest.get('license_missing') and not confirm_local_use:
            raise SkillInstallError(
                '技能缺少许可证声明；需用户确认本地自用后才能安装',
                'license_missing',
                details={
                    'requires_confirmation': True,
                    'transform_id': value,
                    'confirm_local_use': {
                        'endpoint': (
                            '/api/product/settings/extensions/skills/transforms/'
                            f'{value}/install'
                        ),
                        'body_field': 'confirm_local_use',
                    },
                },
            )
        try:
            analysis = analyze_skill_package(
                data,
                content_type='application/zip',
                filename='transformed.zip',
                allow_missing_license=bool(confirm_local_use),
            )
        except SkillInstallError as exc:
            raise self._license_error(self._plugin_error(exc))
        result = await self._install_analysis(
            analysis,
            original_url=safe_source_url,
            final_url=safe_source_url,
            actor=actor,
            confirm_local_use=bool(confirm_local_use),
        )
        store = await self._store()
        audit_id = store.record_audit(
            actor=actor,
            action='skill.transform.install',
            target=str(manifest.get('name') or analysis['name']),
            detail={
                'transform_id': value,
                'before_sha256': str(manifest.get('before_sha256') or ''),
                'after_sha256': str(manifest.get('after_sha256') or ''),
                'changes': manifest.get('changes') or [],
                'installed': True,
            },
        )
        result['transform'] = {
            'transform_id': value,
            'changes': manifest.get('changes') or [],
            'audit_id': audit_id,
            'before_sha256': str(manifest.get('before_sha256') or ''),
            'after_sha256': str(manifest.get('after_sha256') or ''),
        }
        return result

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
