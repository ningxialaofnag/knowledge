#!/usr/bin/env python3
"""T1-4：通用技能包目录只读体检脚本。

规则依据：docs/规范-通用技能包兼容规范.md（SK-01～SK-08、SK-11、SK-14）。
本工具只读取技能目录，不写任何技能文件；输出 JSON 或中文摘要。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml

try:
    from packaging.licenses import canonicalize_license_expression as _canonicalize_spdx
except ImportError:  # pragma: no cover - kb-next 的依赖里有 packaging
    _canonicalize_spdx = None

ROOT = Path(__file__).resolve().parents[1]
PROJECT_LICENSE = ROOT / "LICENSE"
DEFAULT_PATHS = (ROOT / "builtin" / "skills", ROOT / "builtin" / "user_skills")
SCHEMA = "kb.skill-catalog-check/v1"

SKILL_FILE = "SKILL.md"
_FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_TRIGGER_SPLIT = re.compile(r"[,，、;；]")
_TRIGGER_IN_DESCRIPTION = re.compile(r"触发词：([^）]*)）?")

KNOWN_KINDS = {"writing", "domain", "task"}
KIND_ALIASES = {"office": "writing", "interview": "task", "delivery": "task"}

MAX_PACKAGE_BYTES = 32 * 1024 * 1024
MAX_SINGLE_FILE_BYTES = 10 * 1024 * 1024
MAX_SKILL_FILE_BYTES = 512 * 1024
MAX_ENTRIES = 500
MAX_BODY_CHARS = 100_000
BODY_HINT_CHARS = 24_000
MAX_TRIGGERS = 64
MAX_TRIGGER_CHARS = 64
MIN_DESCRIPTION_CHARS = 20
MAX_DESCRIPTION_CHARS = 2000

ALLOWED_SUFFIXES = {
    ".md",
    ".markdown",
    ".txt",
    ".csv",
    ".json",
    ".yaml",
    ".yml",
    ".png",
    ".jpg",
    ".jpeg",
    ".svg",
    ".webp",
    ".docx",
    ".xlsx",
    ".pptx",
    ".pdf",
}
SCRIPT_SUFFIXES = {
    ".py",
    ".pyw",
    ".pyc",
    ".pyo",
    ".sh",
    ".bash",
    ".zsh",
    ".fish",
    ".ksh",
    ".csh",
    ".bat",
    ".cmd",
    ".ps1",
    ".psm1",
    ".vbs",
    ".vbe",
    ".js",
    ".mjs",
    ".cjs",
    ".jsx",
    ".ts",
    ".tsx",
    ".rb",
    ".pl",
    ".pm",
    ".php",
    ".lua",
    ".go",
    ".rs",
    ".java",
    ".class",
    ".jar",
    ".kt",
    ".kts",
    ".scala",
    ".swift",
    ".c",
    ".cc",
    ".cpp",
    ".cxx",
    ".h",
    ".hpp",
    ".cs",
    ".fs",
    ".r",
    ".jl",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".bin",
    ".com",
    ".msi",
    ".apk",
    ".app",
    ".appimage",
    ".dmg",
    ".deb",
    ".rpm",
    ".wasm",
    ".o",
    ".a",
    ".lib",
    ".obj",
}
ARCHIVE_SUFFIXES = {".zip", ".tar", ".tgz", ".gz", ".bz2", ".xz", ".7z", ".rar"}
CREDENTIAL_TEXT_SUFFIXES = {
    ".md",
    ".markdown",
    ".txt",
    ".csv",
    ".json",
    ".yaml",
    ".yml",
    ".svg",
    *SCRIPT_SUFFIXES,
}
CREDENTIAL_PATTERNS = (
    ("私钥", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("云厂商密钥", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GitHub 令牌", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{25,}\b")),
    ("GitHub 令牌", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("Slack 令牌", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("API 密钥", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b")),
    ("Google API 密钥", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("支付密钥", re.compile(r"\bsk_live_[0-9A-Za-z]{20,}\b")),
    ("访问令牌", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("连接串", re.compile(r"\b[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@[^\s]+", re.I)),
)
GENERIC_CREDENTIAL_PATTERNS = (
    (
        "凭据字段",
        re.compile(
            r'(?im)\b(?:api[_-]?key|access[_-]?key|secret|token|password|passwd|pwd)'
            r'\b\s*[:=]\s*["\']?([A-Za-z0-9_./+=@-]{12,})["\']?'
        ),
    ),
)
SKIP_REPO_DIRS = {".git", ".hg", ".svn", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache", ".ruff_cache"}

LEVEL_ORDER = {"error": 0, "confirm": 1, "warning": 2}
LEVEL_LABELS = {"error": "错误", "confirm": "待确认", "warning": "提示"}
STATUS_LABELS = {
    "clean": "通过",
    "warnings": "通过（仅有提示）",
    "needs_confirmation": "需要确认（未自动放行）",
    "failed": "不通过（有错误）",
}

_SPDX_FALLBACK = {
    "MIT",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "ISC",
    "MPL-2.0",
    "GPL-2.0-only",
    "GPL-2.0-or-later",
    "GPL-3.0-only",
    "GPL-3.0-or-later",
    "LGPL-2.1-only",
    "LGPL-2.1-or-later",
    "LGPL-3.0-only",
    "LGPL-3.0-or-later",
    "AGPL-3.0-only",
    "AGPL-3.0-or-later",
    "CC0-1.0",
    "Unlicense",
    "Zlib",
}


def _abs_path(value: str | os.PathLike[str]) -> Path:
    return Path(os.path.abspath(os.path.expanduser(os.fspath(value))))


def _issue(
    level: str,
    code: str,
    rule: str,
    path: str | os.PathLike[str],
    message: str,
    *,
    package: str | None = None,
    field: str | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "level": level,
        "code": code,
        "rule": rule,
        "path": os.fspath(path),
        "message": message,
    }
    if package:
        item["package"] = package
    if field:
        item["field"] = field
    return item


def _is_license_file(name: str) -> bool:
    low = name.lower()
    return low.startswith(("license", "licence", "copying"))


def _read_head(path: Path, limit: int = 64 * 1024) -> bytes:
    try:
        with open(path, "rb") as handle:
            return handle.read(limit)
    except OSError:
        return b""


def _looks_executable(path: Path, info: os.stat_result) -> bool:
    if info.st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH):
        return True
    head = _read_head(path, 4)
    if head.startswith((b"#!", b"\x7fELF", b"MZ")):
        return True
    return head in {
        b"\xca\xfe\xba\xbe",
        b"\xcf\xfa\xed\xfe",
        b"\xfe\xed\xfa\xcf",
        b"\xfe\xed\xfa\xce",
        b"\xce\xfa\xed\xfe",
    }


def _is_utf8_text(path: Path) -> bool:
    head = _read_head(path)
    return b"\x00" not in head and _decode_utf8(head)


def _decode_utf8(value: bytes) -> bool:
    try:
        value.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _walk_package(
    package_root: Path,
    package_label: str,
    issues: list[dict[str, Any]],
) -> list[tuple[str, Path, os.stat_result]]:
    records: list[tuple[str, Path, os.stat_result]] = []

    def _on_error(exc: OSError) -> None:
        where = Path(exc.filename) if exc.filename else package_root
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-01",
                where,
                f"无法读取目录：{exc.strerror or type(exc).__name__}",
                package=package_label,
            )
        )

    if os.path.islink(package_root):
        issues.append(
            _issue(
                "error",
                "path_escape",
                "SK-01",
                package_root,
                "技能包根目录不能是符号链接",
                package=package_label,
            )
        )

    for dirpath, dirnames, filenames in os.walk(package_root, topdown=True, onerror=_on_error, followlinks=False):
        current = Path(dirpath)
        for name in list(dirnames):
            path = current / name
            try:
                info = os.lstat(path)
            except OSError as exc:
                issues.append(
                    _issue(
                        "error",
                        "invalid_package",
                        "SK-01",
                        path,
                        f"无法读取目录：{exc.strerror or type(exc).__name__}",
                        package=package_label,
                    )
                )
                dirnames.remove(name)
                continue
            if stat.S_ISLNK(info.st_mode):
                issues.append(
                    _issue(
                        "error",
                        "path_escape",
                        "SK-01",
                        path,
                        f"包内不允许符号链接目录：{name}",
                        package=package_label,
                    )
                )
                dirnames.remove(name)
        for name in filenames:
            path = current / name
            try:
                info = os.lstat(path)
            except OSError as exc:
                issues.append(
                    _issue(
                        "error",
                        "invalid_package",
                        "SK-01",
                        path,
                        f"无法读取文件：{exc.strerror or type(exc).__name__}",
                        package=package_label,
                    )
                )
                continue
            relative = path.relative_to(package_root).as_posix()
            if stat.S_ISLNK(info.st_mode):
                issues.append(
                    _issue(
                        "error",
                        "path_escape",
                        "SK-01",
                        path,
                        f"包内不允许符号链接：{relative}",
                        package=package_label,
                    )
                )
                continue
            if not stat.S_ISREG(info.st_mode):
                issues.append(
                    _issue(
                        "error",
                        "path_escape",
                        "SK-01",
                        path,
                        f"包内只允许普通文件，发现非普通文件：{relative}",
                        package=package_label,
                    )
                )
                continue
            if info.st_nlink > 1:
                issues.append(
                    _issue(
                        "error",
                        "path_escape",
                        "SK-01",
                        path,
                        f"包内不允许硬链接：{relative}",
                        package=package_label,
                    )
                )
            records.append((relative, path, info))
    records.sort(key=lambda item: item[0])
    return records


def _inspect_files(
    records: list[tuple[str, Path, os.stat_result]],
    package_label: str,
    issues: list[dict[str, Any]],
) -> tuple[list[str], list[str]]:
    script_files: list[str] = []
    license_files: list[str] = []
    for relative, path, info in records:
        suffix = path.suffix.lower()
        if _looks_executable(path, info):
            script_files.append(relative)
            issues.append(
                _issue(
                    "confirm",
                    "script_requires_confirm",
                    "SK-01/SK-06",
                    path,
                    f"发现脚本/可执行文件：{relative}；不能按纯技能自动安装，请转插件路径或确认",
                    package=package_label,
                )
            )
            continue
        if suffix in SCRIPT_SUFFIXES:
            script_files.append(relative)
            issues.append(
                _issue(
                    "confirm",
                    "script_requires_confirm",
                    "SK-01/SK-06",
                    path,
                    f"发现脚本/可执行文件：{relative}；不能按纯技能自动安装，请转插件路径或确认",
                    package=package_label,
                )
            )
            continue
        if suffix in ARCHIVE_SUFFIXES:
            issues.append(
                _issue(
                    "error",
                    "unsupported_archive",
                    "SK-01",
                    path,
                    f"包内出现压缩包/归档文件：{relative}；不能按纯技能安装",
                    package=package_label,
                )
            )
            continue
        if _is_license_file(path.name):
            license_files.append(relative)
            continue
        if suffix in ALLOWED_SUFFIXES:
            continue
        if _is_utf8_text(path):
            continue
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-01",
                path,
                f"不在允许的随包文件类型中，且不是 UTF-8 纯文本：{relative}",
                package=package_label,
            )
        )
    return script_files, license_files


def _scan_credentials(
    records: list[tuple[str, Path, os.stat_result]],
    package_label: str,
    issues: list[dict[str, Any]],
) -> int:
    scanned = 0
    for relative, path, _info in records:
        suffix = path.suffix.lower()
        name = path.name.lower()
        if suffix not in CREDENTIAL_TEXT_SUFFIXES and not (
            name == '.env' or name.startswith('.env.') or name in {'credentials', 'secrets'}
        ):
            continue
        try:
            text = _read_head(path, 512 * 1024).decode('utf-8', 'ignore')
        except OSError:
            continue
        scanned += 1
        hit_kind = ''
        for kind, pattern in CREDENTIAL_PATTERNS:
            if pattern.search(text):
                hit_kind = kind
                break
        if not hit_kind:
            for kind, pattern in GENERIC_CREDENTIAL_PATTERNS:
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
                    hit_kind = kind
                    break
                if hit_kind:
                    break
        if not hit_kind:
            continue
        issues.append(
            _issue(
                "error",
                "credential_detected",
                "SK-09",
                path,
                f"检测到疑似凭据（{hit_kind}）：{relative}；请移除后再安装（不记录具体值）",
                package=package_label,
            )
        )
    return scanned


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
    candidates: list[str] = []

    def _add(item: str) -> None:
        text = item.strip().replace("\\", "/").removeprefix("./").lstrip("/")
        if not text:
            return
        if any(ch.isspace() for ch in text) or any(ch in text for ch in "，。；：、"):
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
        for key in ("path", "dir", "directory", "file", "files", "sample", "samples", "cases"):
            if key in value:
                candidates.extend(_tests_candidates(value[key]))
    return candidates


def _sample_status(
    tests_value: Any,
    files: list[str],
    *,
    require_samples: bool,
) -> dict[str, Any]:
    declared = _tests_declared(tests_value)
    candidates = _tests_candidates(tests_value)
    found: list[str] = []
    file_count = 0
    for candidate in candidates:
        root = candidate.rstrip("/")
        if root in files:
            found.append(candidate)
            file_count += 1
            continue
        nested = [name for name in files if name.startswith(root + "/")]
        if nested:
            found.append(candidate)
            file_count += len(nested)
    locatable: bool | None
    warning = ""
    if not declared:
        locatable = None
        if require_samples:
            warning = "未声明 tests/样例；外部包可装，但核心包与新包应补样例。"
    elif not candidates:
        locatable = None
    else:
        locatable = bool(found)
        if not locatable:
            warning = f"tests 声明了 {'、'.join(candidates)}，但包内找不到对应样例。"
    return {
        "declared": declared,
        "locatable": locatable,
        "declared_paths": candidates,
        "found_paths": found,
        "files": file_count,
        "warning": warning,
    }


def _legacy_nested_metadata(meta: dict[str, Any]) -> dict[str, Any]:
    nested: dict[str, Any] = {}
    container = meta.get("metadata")
    if not isinstance(container, dict):
        return nested

    def _collect(mapping: dict[str, Any]) -> None:
        for key, value in mapping.items():
            if key == "metadata":
                if isinstance(value, dict):
                    _collect(value)
                continue
            if key == "kb" and isinstance(value, dict):
                for nested_key, nested_value in value.items():
                    nested[str(nested_key)] = nested_value
                continue
            key_text = str(key)
            if key_text.startswith("kb."):
                nested[key_text[3:]] = value

    _collect(container)
    return nested


def _effective_metadata(meta: dict[str, Any]) -> dict[str, Any]:
    """按 SK-04/SK-13：顶层 > metadata.kb.* > 缺省（仅取原值，不补默认）。"""
    merged: dict[str, Any] = {}
    container = meta.get("metadata")
    if isinstance(container, dict):
        for key, value in container.items():
            if key in {"metadata", "kb"} or str(key).startswith("kb."):
                continue
            merged[str(key)] = value
    merged.update(_legacy_nested_metadata(meta))
    for key, value in meta.items():
        if key == "metadata":
            continue
        merged[str(key)] = value
    return merged


def _split_values(value: Any) -> list[str]:
    if isinstance(value, str):
        raw_items = _TRIGGER_SPLIT.split(value)
    elif isinstance(value, (list, tuple)):
        raw_items = list(value)
    else:
        raw_items = []
    result: list[str] = []
    for item in raw_items:
        text = str(item).strip().rstrip("。.；;，,、")
        if text and text not in result:
            result.append(text)
    return result


def _triggers_from_description(description: Any) -> list[str]:
    if not isinstance(description, str):
        return []
    match = _TRIGGER_IN_DESCRIPTION.search(description)
    return _split_values(match.group(1)) if match else []


def _normalize_kind(raw: Any) -> tuple[str, str | None]:
    if raw is None:
        return "", None
    if not isinstance(raw, str):
        return "", None
    if not raw.strip():
        return "", None
    kind_raw = raw.strip()
    low = kind_raw.lower()
    if low in KNOWN_KINDS:
        return low, kind_raw
    if low in KIND_ALIASES:
        return KIND_ALIASES[low], kind_raw
    return "legacy", kind_raw


def _canonicalize_license(value: str) -> str | None:
    if _canonicalize_spdx is not None:
        try:
            return str(_canonicalize_spdx(value))
        except ValueError:
            return None
    if value in _SPDX_FALLBACK:
        return value
    return None


def _read_skill_file(
    skill_path: Path,
    package_label: str,
    issues: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, str]:
    if not os.path.lexists(skill_path):
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-01",
                skill_path,
                "缺少 SKILL.md（技能包根目录或单层包装目录内必须有一个）",
                package=package_label,
            )
        )
        return None, ""
    info = os.lstat(skill_path)
    if stat.S_ISLNK(info.st_mode):
        issues.append(
            _issue(
                "error",
                "path_escape",
                "SK-01",
                skill_path,
                "SKILL.md 不能是符号链接",
                package=package_label,
            )
        )
        return None, ""
    if not stat.S_ISREG(info.st_mode):
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-01",
                skill_path,
                "SKILL.md 不是普通文件",
                package=package_label,
            )
        )
        return None, ""
    try:
        text = skill_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-01",
                skill_path,
                "SKILL.md 不是有效 UTF-8 文本",
                package=package_label,
            )
        )
        return None, ""
    except OSError as exc:
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-01",
                skill_path,
                f"无法读取 SKILL.md：{exc.strerror or type(exc).__name__}",
                package=package_label,
            )
        )
        return None, ""
    match = _FRONTMATTER.match(text)
    if not match:
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-01",
                skill_path,
                "SKILL.md 缺少合法 YAML frontmatter（首个 --- 与下一个 --- 之间）",
                package=package_label,
            )
        )
        return None, ""
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        first_line = str(exc).splitlines()[0][:200] if str(exc) else type(exc).__name__
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-01",
                skill_path,
                f"frontmatter YAML 解析失败：{first_line}",
                package=package_label,
            )
        )
        return None, ""
    if not isinstance(meta, dict):
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-01",
                skill_path,
                "frontmatter 必须是 YAML 映射",
                package=package_label,
            )
        )
        return None, ""
    return meta, text[match.end() :]


def _check_fields(
    meta: dict[str, Any],
    body: str,
    license_files: list[str],
    skill_path: Path,
    package_label: str,
    issues: list[dict[str, Any]],
) -> dict[str, Any]:
    merged = _effective_metadata(meta)
    name_value = merged.get("name")
    name = ""
    if not isinstance(name_value, str) or not name_value.strip():
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-02",
                skill_path,
                "缺少必需的 name",
                package=package_label,
                field="name",
            )
        )
    else:
        name = name_value.strip()
        if not _NAME_RE.fullmatch(name):
            issues.append(
                _issue(
                    "error",
                    "invalid_package",
                    "SK-02",
                    skill_path,
                    f"name 不合法：{name!r}；需匹配 [A-Za-z0-9][A-Za-z0-9._-]{{0,63}}",
                    package=package_label,
                    field="name",
                )
            )

    description_value = merged.get("description")
    description = description_value.strip() if isinstance(description_value, str) else ""
    description_chars = 0
    if not description:
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-02",
                skill_path,
                "缺少必需的 description",
                package=package_label,
                field="description",
            )
        )
    else:
        description_chars = sum(1 for char in description if char.isalnum())
        if len(description) > MAX_DESCRIPTION_CHARS:
            issues.append(
                _issue(
                    "error",
                    "invalid_package",
                    "SK-02",
                    skill_path,
                    f"description 超过 {MAX_DESCRIPTION_CHARS} 字符（当前 {len(description)}）",
                    package=package_label,
                    field="description",
                )
            )
        if description_chars < MIN_DESCRIPTION_CHARS:
            issues.append(
                _issue(
                    "warning",
                    "description_too_short",
                    "SK-08",
                    skill_path,
                    f"description 过短：有效字符 {description_chars} < {MIN_DESCRIPTION_CHARS}",
                    package=package_label,
                    field="description",
                )
            )

    kind_value = merged.get("kind")
    kind, kind_raw = _normalize_kind(kind_value)
    if kind_value is None or (isinstance(kind_value, str) and not kind_value.strip()):
        issues.append(
            _issue(
                "warning",
                "missing_optional_field",
                "SK-03",
                skill_path,
                "缺少 kind；仍可安装/手动选择，但不能自动识别类型",
                package=package_label,
                field="kind",
            )
        )
    elif not isinstance(kind_value, str):
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-03",
                skill_path,
                f"kind 类型错误（需要字符串，实际 {type(kind_value).__name__}）",
                package=package_label,
                field="kind",
            )
        )
    elif kind_raw and kind_raw.lower() in KIND_ALIASES:
        issues.append(
            _issue(
                "warning",
                "legacy_kind",
                "SK-04",
                skill_path,
                f"kind={kind_raw!r} 为旧值，读取归一为 {kind}",
                package=package_label,
                field="kind",
            )
        )
    elif kind_raw and kind == "legacy":
        issues.append(
            _issue(
                "warning",
                "legacy_kind",
                "SK-04",
                skill_path,
                f"kind={kind_raw!r} 无法映射；按 legacy 处理，手动可用、不自动路由",
                package=package_label,
                field="kind",
            )
        )

    trigger_value = merged.get("triggers")
    triggers: list[str] = []
    if trigger_value is not None:
        if isinstance(trigger_value, str):
            triggers = _split_values(trigger_value)
        elif isinstance(trigger_value, (list, tuple)):
            if all(isinstance(item, str) for item in trigger_value):
                triggers = _split_values(trigger_value)
            else:
                issues.append(
                    _issue(
                        "error",
                        "invalid_package",
                        "SK-03",
                        skill_path,
                        "triggers 中的每一项都必须是字符串",
                        package=package_label,
                        field="triggers",
                    )
                )
                triggers = _split_values([item for item in trigger_value if isinstance(item, str)])
        else:
            issues.append(
                _issue(
                    "error",
                    "invalid_package",
                    "SK-03",
                    skill_path,
                    f"triggers 类型错误（需要字符串或字符串数组，实际 {type(trigger_value).__name__}）",
                    package=package_label,
                    field="triggers",
                )
            )
    if not triggers:
        triggers = _triggers_from_description(description_value)
    if len(triggers) > MAX_TRIGGERS:
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-08",
                skill_path,
                f"触发词超过 {MAX_TRIGGERS} 个（当前 {len(triggers)}）",
                package=package_label,
                field="triggers",
            )
        )
    for trigger in triggers:
        if len(trigger) > MAX_TRIGGER_CHARS:
            issues.append(
                _issue(
                    "error",
                    "invalid_package",
                    "SK-08",
                    skill_path,
                    f"触发词 {trigger!r} 超过 {MAX_TRIGGER_CHARS} 字符",
                    package=package_label,
                    field="triggers",
                )
            )

    tests_value = merged.get("tests")
    if tests_value is not None and not isinstance(tests_value, (str, dict, list, tuple)):
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-03",
                skill_path,
                f"tests 类型错误（需要路径字符串、对象或路径列表，实际 {type(tests_value).__name__}）",
                package=package_label,
                field="tests",
            )
        )

    display_value = merged.get("display_name")
    display_name = ""
    if display_value is not None and not isinstance(display_value, str):
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-03",
                skill_path,
                f"display_name 类型错误（需要字符串，实际 {type(display_value).__name__}）",
                package=package_label,
                field="display_name",
            )
        )
    elif isinstance(display_value, str) and display_value.strip():
        display_name = display_value.strip()
    if not display_name and name:
        display_name = name

    source_value = merged.get("source")
    source = ""
    if source_value is not None and not isinstance(source_value, str):
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-07",
                skill_path,
                f"source 类型错误（需要字符串，实际 {type(source_value).__name__}）",
                package=package_label,
                field="source",
            )
        )
    elif isinstance(source_value, str):
        source = source_value.strip()

    license_value = merged.get("license")
    license_name: str | None = None
    license_source = "none"
    if license_value is not None and not isinstance(license_value, str):
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-07",
                skill_path,
                f"license 类型错误（需要字符串，实际 {type(license_value).__name__}）",
                package=package_label,
                field="license",
            )
        )
    elif isinstance(license_value, str) and license_value.strip():
        license_name = license_value.strip()
        canonical = _canonicalize_license(license_name)
        if canonical is None:
            if license_files:
                license_source = "license_file"
            else:
                license_source = "frontmatter"
                issues.append(
                    _issue(
                        "error",
                        "license_invalid",
                        "SK-07",
                        skill_path,
                        f"license={license_name!r} 不是有效 SPDX 标识，且包内无 LICENSE* 文件",
                        package=package_label,
                        field="license",
                    )
                )
        else:
            license_source = "frontmatter"
    else:
        if license_files:
            license_source = "license_file"
        elif source == "builtin" and PROJECT_LICENSE.is_file():
            license_name = "MIT"
            license_source = "builtin_project"
        else:
            issues.append(
                _issue(
                    "confirm",
                    "license_missing",
                    "SK-07",
                    skill_path,
                    "许可未声明；内置种子可按项目 LICENSE 继承，外部/用户包需用户确认本地自用",
                    package=package_label,
                    field="license",
                )
            )

    if len(body) > MAX_BODY_CHARS:
        issues.append(
            _issue(
                "error",
                "too_large",
                "SK-08",
                skill_path,
                f"正文超过 {MAX_BODY_CHARS} 字符（当前 {len(body)}）",
                package=package_label,
                field="body",
            )
        )
    elif len(body) > BODY_HINT_CHARS:
        issues.append(
            _issue(
                "warning",
                "body_over_budget",
                "SK-08",
                skill_path,
                f"正文 {len(body)} 字符超过提示线 {BODY_HINT_CHARS}；建议按需加载",
                package=package_label,
                field="body",
            )
        )

    return {
        "name": name,
        "display_name": display_name,
        "description_chars": description_chars,
        "body_chars": len(body),
        "kind": kind,
        "kind_raw": kind_raw or "",
        "triggers": triggers,
        "source": source,
        "license": license_name,
        "license_source": license_source,
        "name_valid": bool(name) and _NAME_RE.fullmatch(name) is not None,
    }


def check_package(package_root: Path, *, require_samples: bool = False) -> dict[str, Any]:
    package_label = package_root.name
    issues: list[dict[str, Any]] = []
    records = _walk_package(package_root, package_label, issues)
    script_files, license_files = _inspect_files(records, package_label, issues)
    credential_files_scanned = _scan_credentials(records, package_label, issues)

    total_bytes = sum(info.st_size for _, _, info in records)
    file_count = len(records)
    if total_bytes > MAX_PACKAGE_BYTES:
        issues.append(
            _issue(
                "error",
                "too_large",
                "SK-08",
                package_root,
                f"包总大小 {total_bytes} 字节超过 {MAX_PACKAGE_BYTES} 字节",
                package=package_label,
            )
        )
    if file_count > MAX_ENTRIES:
        issues.append(
            _issue(
                "error",
                "too_many_entries",
                "SK-08",
                package_root,
                f"文件条目 {file_count} 超过 {MAX_ENTRIES}",
                package=package_label,
            )
        )
    for relative, path, info in records:
        if info.st_size > MAX_SINGLE_FILE_BYTES:
            issues.append(
                _issue(
                    "error",
                    "too_large",
                    "SK-08",
                    path,
                    f"单文件 {relative} 大小 {info.st_size} 字节超过 {MAX_SINGLE_FILE_BYTES} 字节",
                    package=package_label,
                )
            )
        if relative == SKILL_FILE and info.st_size > MAX_SKILL_FILE_BYTES:
            issues.append(
                _issue(
                    "error",
                    "too_large",
                    "SK-08",
                    path,
                    f"SKILL.md 大小 {info.st_size} 字节超过 {MAX_SKILL_FILE_BYTES} 字节",
                    package=package_label,
                )
            )

    skill_path = package_root / SKILL_FILE
    meta, body = _read_skill_file(skill_path, package_label, issues)
    skill_copies = [item for item in records if Path(item[0]).name == SKILL_FILE]
    if len(skill_copies) > 1:
        issues.append(
            _issue(
                "error",
                "invalid_package",
                "SK-01",
                package_root,
                f"包内发现多个 SKILL.md（{len(skill_copies)} 个），必须只有一个入口",
                package=package_label,
            )
        )

    fields: dict[str, Any] = {
        "name": "",
        "display_name": "",
        "description_chars": 0,
        "body_chars": len(body),
        "kind": "",
        "kind_raw": "",
        "triggers": [],
        "source": "",
        "license": None,
        "license_source": "none",
        "name_valid": False,
    }
    if meta is not None:
        fields = _check_fields(meta, body, license_files, skill_path, package_label, issues)
    effective = _effective_metadata(meta) if meta is not None else {}
    sample = _sample_status(
        effective.get("tests"),
        [relative for relative, _path, _info in records],
        require_samples=require_samples,
    )
    if sample["warning"]:
        issues.append(
            _issue(
                "warning",
                "sample_missing",
                "SK-07",
                skill_path,
                sample["warning"],
                package=package_label,
                field="tests",
            )
        )

    counts = _counts(issues)
    result: dict[str, Any] = {
        **fields,
        "path": os.fspath(package_root),
        "skill_file": os.fspath(skill_path),
        "file_count": file_count,
        "total_bytes": total_bytes,
        "script_files": script_files,
        "credential_files_scanned": credential_files_scanned,
        "status": _status_from_counts(counts),
        "sample": sample,
        "counts": counts,
        "issues": issues,
    }
    return result


def _counts(issues: list[dict[str, Any]]) -> dict[str, int]:
    counter = Counter(issue["level"] for issue in issues)
    return {
        "errors": counter.get("error", 0),
        "confirmations": counter.get("confirm", 0),
        "warnings": counter.get("warning", 0),
    }


def _status_from_counts(counts: dict[str, int]) -> str:
    if counts["errors"]:
        return "failed"
    if counts["confirmations"]:
        return "needs_confirmation"
    if counts["warnings"]:
        return "warnings"
    return "clean"


def _direct_package(path: Path) -> bool:
    return (path / SKILL_FILE).is_file()


def _wrapped_package(child: Path) -> Path | None:
    nested: list[Path] = []
    try:
        entries = sorted(child.iterdir(), key=lambda item: item.name)
    except OSError:
        return None
    for entry in entries:
        if not entry.is_dir() or entry.name in SKIP_REPO_DIRS:
            continue
        if _direct_package(entry):
            nested.append(entry)
    return nested[0] if len(nested) == 1 else None


def _discover(
    targets: list[Path],
    issues: list[dict[str, Any]],
) -> list[Path]:
    packages: list[Path] = []
    seen: set[str] = set()

    def _add(package: Path) -> None:
        key = os.path.realpath(package)
        if key not in seen:
            seen.add(key)
            packages.append(package)

    for target in targets:
        if not target.exists():
            issues.append(
                _issue(
                    "error",
                    "not_found",
                    "SK-14",
                    target,
                    "目标路径不存在",
                )
            )
            continue
        if not target.is_dir():
            issues.append(
                _issue(
                    "error",
                    "invalid_package",
                    "SK-01",
                    target,
                    "目标路径不是目录",
                )
            )
            continue
        found = False
        if _direct_package(target):
            _add(target)
            found = True
        else:
            try:
                children = sorted(target.iterdir(), key=lambda item: item.name)
            except OSError as exc:
                issues.append(
                    _issue(
                        "error",
                        "invalid_package",
                        "SK-01",
                        target,
                        f"无法读取目标目录：{exc.strerror or type(exc).__name__}",
                    )
                )
                continue
            for child in children:
                if not child.is_dir() or child.name in SKIP_REPO_DIRS:
                    continue
                found = True
                if _direct_package(child):
                    _add(child)
                    continue
                nested = _wrapped_package(child)
                if nested is not None:
                    _add(nested)
                    continue
                child_nested = []
                try:
                    child_nested = [
                        entry
                        for entry in child.iterdir()
                        if entry.is_dir() and entry.name not in SKIP_REPO_DIRS and _direct_package(entry)
                    ]
                except OSError:
                    pass
                if len(child_nested) > 1:
                    issues.append(
                        _issue(
                            "error",
                            "invalid_package",
                            "SK-01",
                            child,
                            "子目录内发现多个技能包；请直接传入技能仓库目录或单个技能包目录",
                        )
                    )
                else:
                    _add(child)
        if not found:
            issues.append(
                _issue(
                    "error",
                    "invalid_package",
                    "SK-01",
                    target,
                    "未找到技能包（需要 SKILL.md、直接子目录中的包或单层包装目录）",
                )
            )
    return packages


def _append_conflicts(packages: list[dict[str, Any]]) -> None:
    name_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    display_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    trigger_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for package in packages:
        if package.get("name_valid"):
            name_groups[package["name"]].append(package)
        display = package.get("display_name") or ""
        if display:
            display_groups[display.casefold()].append(package)
        for trigger in package.get("triggers") or []:
            trigger_groups[trigger.casefold()].append(package)

    for name, group in name_groups.items():
        if len(group) < 2:
            continue
        for package in group:
            package["issues"].append(
                _issue(
                    "error",
                    "invalid_package",
                    "SK-02",
                    package["skill_file"],
                    f"name {name!r} 与其他包重复；每个技能 id 必须唯一",
                    package=package["name"] or package["path"],
                    field="name",
                )
            )

    for _display_key, group in display_groups.items():
        if len(group) < 2:
            continue
        for package in group:
            others = [other["name"] or other["path"] for other in group if other is not package]
            other_text = "、".join(others[:5]) + ("等" if len(others) > 5 else "")
            package["issues"].append(
                _issue(
                    "warning",
                    "display_name_conflict",
                    "SK-11",
                    package["skill_file"],
                    f"显示名 {package['display_name']!r} 与包 {other_text} 重名；建议改名避免混淆",
                    package=package["name"] or package["path"],
                    field="display_name",
                )
            )

    for _trigger_key, group in trigger_groups.items():
        unique: list[dict[str, Any]] = []
        for package in group:
            if all(package is not item for item in unique):
                unique.append(package)
        if len(unique) < 2:
            continue
        for package in unique:
            others = [other["name"] or other["path"] for other in unique if other is not package]
            other_text = "、".join(others[:5]) + ("等" if len(others) > 5 else "")
            matching = [
                trigger
                for trigger in package.get("triggers") or []
                if any(
                    trigger.casefold() == other_trigger.casefold()
                    for other in unique
                    if other is not package
                    for other_trigger in (other.get("triggers") or [])
                )
            ]
            trigger_text = matching[0] if matching else "?"
            package["issues"].append(
                _issue(
                    "warning",
                    "trigger_conflict",
                    "SK-05",
                    package["skill_file"],
                    f"触发词 {trigger_text!r} 与包 {other_text} 冲突；不自动走快路径，需澄清",
                    package=package["name"] or package["path"],
                    field="triggers",
                )
            )


def check_paths(
    targets: list[str | os.PathLike[str]],
    *,
    require_samples: bool = False,
) -> dict[str, Any]:
    resolved_targets = [_abs_path(target) for target in targets]
    root_issues: list[dict[str, Any]] = []
    package_roots = _discover(resolved_targets, root_issues)
    packages = [
        check_package(package_root, require_samples=require_samples)
        for package_root in package_roots
    ]
    _append_conflicts(packages)
    for package in packages:
        package["counts"] = _counts(package["issues"])
        package["status"] = _status_from_counts(package["counts"])
    packages.sort(key=lambda item: item["path"])
    all_issues = root_issues + [issue for package in packages for issue in package["issues"]]
    all_issues.sort(
        key=lambda item: (
            LEVEL_ORDER.get(item["level"], 99),
            item["path"],
            item["code"],
            item["message"],
        )
    )
    counts = _counts(all_issues)
    status = _status_from_counts(counts)
    if status == "failed":
        exit_code = 1
    elif status == "needs_confirmation":
        exit_code = 2
    else:
        exit_code = 0
    return {
        "schema": SCHEMA,
        "ok": status in {"clean", "warnings"},
        "status": status,
        "exit_code": exit_code,
        "targets": [os.fspath(target) for target in resolved_targets],
        "summary": {
            "packages": len(packages),
            **counts,
            "by_code": dict(sorted(Counter(issue["code"] for issue in all_issues).items())),
        },
        "packages": packages,
        "issues": all_issues,
    }


def format_text(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        "技能目录体检（只读，SK-01～SK-09 / SK-11 / SK-14）",
        f"目标：{' | '.join(report['targets'])}",
        (
            f"包：{summary['packages']} | 错误：{summary['errors']} | "
            f"待确认：{summary['confirmations']} | 提示：{summary['warnings']}"
        ),
        f"结果：{STATUS_LABELS[report['status']]}，退出码 {report['exit_code']}",
    ]
    by_code = summary.get("by_code") or {}
    if by_code:
        lines.append("错误码计数：" + "、".join(f"{code}={count}" for code, count in by_code.items()))
    if not report["issues"]:
        lines.append("未发现问题。")
        return "\n".join(lines)
    lines.append("")
    for issue in report["issues"]:
        label = LEVEL_LABELS.get(issue["level"], issue["level"])
        lines.append(f"[{label}] {issue['code']}（{issue['rule']}） {issue['path']}: {issue['message']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="知识中枢通用技能包目录只读体检（T1-4）。",
        epilog=(
            "退出码：0 无错误且无待确认（可有提示）；1 有错误；2 无错误但有待确认项，未自动放行。\n"
            "目标可以是单个技能包目录，也可以是直接子目录为技能包的仓库目录（忽略 .git 等版本库/缓存目录）。"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "paths",
        nargs="*",
        metavar="PATH",
        help="技能包或技能仓库目录；默认检查 kb-next/builtin/skills 与 builtin/user_skills",
    )
    parser.add_argument("--json", action="store_true", help="只输出结构化 JSON")
    parser.add_argument(
        "--require-samples",
        action="store_true",
        help="未声明 tests/样例时也给提示（外部包不拒绝，核心包/新包应补）",
    )
    args = parser.parse_args(argv)
    targets = args.paths or [os.fspath(path) for path in DEFAULT_PATHS]
    report = check_paths(targets, require_samples=args.require_samples)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_text(report))
    return int(report["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
