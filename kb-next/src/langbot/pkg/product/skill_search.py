"""T5-1：按名字找技能候选。

复用现有必应联网检索，不新造市场/后台，不自动安装。GitHub 结果尽量补充
仓库 LICENSE 和文件最近提交日期；拿不到就写“未核实/未声明”，不编造。
"""

from __future__ import annotations

import asyncio
import re
import urllib.parse
import urllib.request
from typing import Any

from kb_core.tools import std_check

_GITHUB_BLOB_RE = re.compile(
    r'^https?://(?:www\.)?github\.com/([^/]+)/([^/]+)/blob/([^/]+)/(.+)$',
    re.IGNORECASE,
)
_GITHUB_RAW_RE = re.compile(
    r'^https?://raw\.githubusercontent\.com/([^/]+)/([^/]+)/([^/]+)/(.+)$',
    re.IGNORECASE,
)
_GITHUB_REPO_RE = re.compile(
    r'^https?://(?:www\.)?github\.com/([^/]+)/([^/?#]+)(?:[/?#]|$)',
    re.IGNORECASE,
)
_LICENSE_FILES = ('LICENSE', 'LICENSE.md', 'LICENSE.txt', 'COPYING', 'COPYING.md')
_GITHUB_HEADERS = {'User-Agent': 'kb-next-skill-search'}
_METADATA_LIMIT = 4
_HTTP_TIMEOUT = 4.0
_ATOM_TIMEOUT = 5.0


class SkillSearchError(RuntimeError):
    def __init__(self, message: str, code: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.details = dict(details or {})

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {'ok': False, 'error': str(self), 'code': self.code}
        if self.details:
            payload['details'] = self.details
        return payload


_FALLBACK = '可直接粘贴技能包 HTTPS 链接，或在本页/对话中提供本地 .zip 包；不要编造候选。'


def _installable_url(url: str) -> bool:
    lowered = str(url or '').lower().split('?', 1)[0].split('#', 1)[0]
    if not lowered.startswith('https://'):
        return False
    if 'github.com/' in lowered and '/blob/' in lowered:
        return False
    return lowered.endswith('.zip') or lowered.endswith('/skill.md')


def _github_parts(url: str) -> dict[str, str] | None:
    value = str(url or '').strip()
    match = _GITHUB_BLOB_RE.match(value)
    if match:
        return {
            'owner': match.group(1),
            'repo': match.group(2),
            'branch': match.group(3),
            'path': match.group(4),
        }
    match = _GITHUB_RAW_RE.match(value)
    if match:
        return {
            'owner': match.group(1),
            'repo': match.group(2),
            'branch': match.group(3),
            'path': match.group(4),
        }
    match = _GITHUB_REPO_RE.match(value)
    if match:
        return {
            'owner': match.group(1),
            'repo': match.group(2),
            'branch': '',
            'path': '',
        }
    return None


def _raw_skill_url(parts: dict[str, str], page_url: str) -> str:
    if '/blob/' not in str(page_url):
        return page_url
    branch = urllib.parse.quote(parts.get('branch') or 'main', safe='')
    path = urllib.parse.quote(parts.get('path') or '', safe='/')
    return (
        f"https://raw.githubusercontent.com/{parts['owner']}/{parts['repo']}/"
        f'{branch}/{path}'
    )


def _fetch_text(url: str, *, timeout: float, limit: int = 131072) -> str:
    request = urllib.request.Request(url, headers=_GITHUB_HEADERS)
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - 固定 GitHub 主机
        return response.read(limit).decode('utf-8', 'replace')


def _detect_license(text: str) -> str:
    head = str(text or '')[:6000]
    if 'MIT License' in head:
        return 'MIT'
    if 'Apache License' in head and 'Version 2.0' in head:
        return 'Apache-2.0'
    if 'GNU GENERAL PUBLIC LICENSE' in head:
        if 'Version 3' in head:
            return 'GPL-3.0'
        if 'Version 2' in head:
            return 'GPL-2.0'
        return 'GPL'
    if 'BSD 3-Clause License' in head:
        return 'BSD-3-Clause'
    if 'BSD 2-Clause License' in head:
        return 'BSD-2-Clause'
    if 'Mozilla Public License Version 2.0' in head:
        return 'MPL-2.0'
    if 'This is free and unencumbered software released into the public domain' in head:
        return 'Unlicense'
    return '未核实'


def _github_license(owner: str, repo: str) -> str:
    missing = 0
    for name in _LICENSE_FILES:
        url = f'https://raw.githubusercontent.com/{owner}/{repo}/HEAD/{name}'
        try:
            text = _fetch_text(url, timeout=_HTTP_TIMEOUT)
        except Exception as exc:  # noqa: BLE001 - 元数据失败不阻断候选
            status = getattr(exc, 'code', None)
            if status == 404:
                missing += 1
                continue
            return '未核实'
        detected = _detect_license(text)
        return detected if detected != '未核实' else '未核实'
    return '未声明' if missing else '未核实'


def _github_updated_at(parts: dict[str, str]) -> str:
    owner, repo = parts['owner'], parts['repo']
    branch = urllib.parse.quote(parts.get('branch') or '', safe='')
    path = urllib.parse.quote(parts.get('path') or '', safe='/')
    if branch and path:
        url = f'https://github.com/{owner}/{repo}/commits/{branch}/{path}.atom'
    elif branch:
        url = f'https://github.com/{owner}/{repo}/commits/{branch}.atom'
    else:
        url = f'https://github.com/{owner}/{repo}/commits.atom'
    try:
        text = _fetch_text(url, timeout=_ATOM_TIMEOUT)
    except Exception:  # noqa: BLE001 - 元数据失败不阻断候选
        return '未核实'
    match = re.search(r'<updated>(\d{4}-\d{2}-\d{2})T', text)
    return match.group(1) if match else '未核实'


def _github_metadata(owner: str, repo: str, branch: str = '', path: str = '') -> dict[str, str]:
    parts = {'owner': owner, 'repo': repo, 'branch': branch, 'path': path}
    license_name = _github_license(owner, repo)
    if license_name not in {'未核实', '未声明'}:
        license_source = '仓库 LICENSE'
    elif license_name == '未声明':
        license_source = '仓库未找到 LICENSE'
    else:
        license_source = '未获取'
    return {
        'license': license_name,
        'license_source': license_source,
        'updated_at': _github_updated_at(parts),
    }


def _candidate_from_item(
    item: dict[str, Any],
    *,
    search_source: str,
) -> dict[str, Any] | None:
    url = str(item.get('url') or '').strip()
    if not url:
        return None
    parts = _github_parts(url)
    install_url = _raw_skill_url(parts, url) if parts else url
    parsed = urllib.parse.urlparse(install_url)
    page_url = url
    source = f"GitHub 仓库 {parts['owner']}/{parts['repo']}" if parts else (parsed.hostname or '未知来源')
    return {
        'title': str(item.get('title') or '').strip() or page_url,
        'url': install_url,
        'install_url': install_url if _installable_url(install_url) else '',
        'page_url': page_url,
        'source_url': page_url,
        'source': source,
        'search_source': search_source,
        'snippet': str(item.get('snippet') or '').strip()[:300],
        'summary': str(item.get('snippet') or '').strip()[:300],
        'license': '未核实',
        'license_source': '未获取',
        'updated_at': '未核实',
        'installable': _installable_url(install_url),
        '_github': parts,
    }


async def _search_bing(text: str, top_k: int) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(std_check.search, text, top_k)
    except Exception as exc:  # noqa: BLE001 - 联网失败给出稳定错误
        return {'error': f'{type(exc).__name__}: {exc}', 'items': []}


def _result_items(result: Any) -> tuple[list[dict[str, Any]], str, str]:
    if not isinstance(result, dict):
        return [], '必应', '联网检索返回异常'
    error = str(result.get('error') or '')
    items = [item for item in (result.get('items') or []) if isinstance(item, dict)]
    return items, str(result.get('source') or '必应'), error


async def search_skill_candidates(query: str, *, top_k: int = 8) -> dict[str, Any]:
    text = str(query or '').strip()
    if not text:
        raise SkillSearchError('请输入要搜索的技能名称或用途', 'invalid_query')
    if len(text) > 200:
        raise SkillSearchError('搜索词最多 200 个字符', 'invalid_query')
    wanted = min(max(int(top_k or 8), 1), 10)
    searches = await asyncio.gather(
        _search_bing(f'site:github.com {text}', wanted),
        _search_bing(f'{text} SKILL.md', wanted),
    )
    first_items, first_source, first_error = _result_items(searches[0])
    second_items, second_source, second_error = _result_items(searches[1])
    errors = [item for item in (first_error, second_error) if item]
    if len(errors) == 2:
        raise SkillSearchError(
            f'联网检索失败，未生成候选。{_FALLBACK}',
            'network_unavailable',
            details={'errors': errors},
        )
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for result_source, items in ((first_source, first_items), (second_source, second_items)):
        for item in items:
            candidate = _candidate_from_item(item, search_source=result_source)
            if candidate is None:
                continue
            key = str(candidate['page_url']).strip().lower()
            if key in seen:
                continue
            seen.add(key)
            merged.append(candidate)
    github_indices = [
        index for index, item in enumerate(merged) if item.get('_github') is not None
    ][:_METADATA_LIMIT]
    if github_indices:
        metadata = await asyncio.gather(
            *[
                asyncio.to_thread(
                    _github_metadata,
                    merged[index]['_github']['owner'],
                    merged[index]['_github']['repo'],
                    merged[index]['_github']['branch'],
                    merged[index]['_github']['path'],
                )
                for index in github_indices
            ]
        )
        for index, extra in zip(github_indices, metadata, strict=True):
            merged[index].update(extra)
    for candidate in merged:
        candidate.pop('_github', None)
    # 可直接安装的直链排在前面，避免用户先看到只有介绍的网页。
    merged.sort(key=lambda item: (not item['installable'], item['title'].casefold()))
    candidates = merged[:wanted]
    message = '' if candidates else (
        '没有找到候选；可以换一个更具体的名称或用途再搜。'
        + _FALLBACK
    )
    response: dict[str, Any] = {
        'ok': True,
        'query': text,
        'search_text': f'{text} SKILL.md',
        'source': first_source or second_source or '必应',
        'candidates': candidates,
        'count': len(candidates),
        'message': message,
    }
    if errors:
        response['warnings'] = errors
    return response


__all__ = ['SkillSearchError', 'search_skill_candidates']
