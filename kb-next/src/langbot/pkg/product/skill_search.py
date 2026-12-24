"""T1-9：技能候选搜索（复用现有必应检索，不编造候选、不自动安装）。"""

from __future__ import annotations

import asyncio
from typing import Any

from kb_core.tools import std_check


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


def _installable_url(url: str) -> bool:
    lowered = str(url or '').lower().split('?', 1)[0].split('#', 1)[0]
    return lowered.startswith('https://') and (
        lowered.endswith('.zip') or lowered.endswith('/skill.md')
    )


async def search_skill_candidates(query: str, *, top_k: int = 8) -> dict[str, Any]:
    text = str(query or '').strip()
    if not text:
        raise SkillSearchError('请输入要搜索的技能名称或用途', 'invalid_query')
    if len(text) > 200:
        raise SkillSearchError('搜索词最多 200 个字符', 'invalid_query')
    wanted = min(max(int(top_k or 8), 1), 10)
    search_text = f'{text} SKILL.md'
    try:
        result = await asyncio.to_thread(std_check.search, search_text, wanted)
    except Exception as exc:  # noqa: BLE001 - 联网失败给出稳定错误
        raise SkillSearchError(
            f'联网检索失败：{type(exc).__name__}，未生成候选',
            'network_unavailable',
        ) from exc
    if not isinstance(result, dict):
        raise SkillSearchError('联网检索返回异常，未生成候选', 'network_unavailable')
    if result.get('error'):
        raise SkillSearchError(
            f"联网检索失败：{result.get('error')}，未生成候选",
            'network_unavailable',
        )
    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in result.get('items') or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get('url') or '').strip()
        if not url or url in seen:
            continue
        seen.add(url)
        title = str(item.get('title') or '').strip()
        snippet = str(item.get('snippet') or '').strip()
        candidates.append(
            {
                'title': title or url,
                'url': url,
                'snippet': snippet[:300],
                'installable': _installable_url(url),
            }
        )
    return {
        'ok': True,
        'query': text,
        'search_text': search_text,
        'source': str(result.get('source') or '必应'),
        'candidates': candidates[:wanted],
        'count': len(candidates[:wanted]),
        'message': '' if candidates else '没有找到候选；可以换一个更具体的名称或用途再搜。',
    }


__all__ = ['SkillSearchError', 'search_skill_candidates']
