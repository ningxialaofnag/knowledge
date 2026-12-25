"""T5-1：对话按名字找技能候选与确认安装边界。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.skill_tools import invoke as invoke_skill_tool
from langbot.pkg.product.webchat import ProductWebChatService
from langbot.pkg.product.writing import ROLE_ALLOWED_TOOLS, ROLE_TOOL_NAMES


def test_skill_search_tool_is_chat_only() -> None:
    assert 'skill_search_candidates' in ProductWebChatService._default_chat_tools()
    assert 'skill_search_candidates' not in ROLE_ALLOWED_TOOLS
    assert 'skill_search_candidates' not in ROLE_TOOL_NAMES


def test_existing_default_chat_agent_gets_search_tool() -> None:
    defaults = ProductWebChatService._default_chat_tools()
    legacy = [name for name in defaults if name != 'skill_search_candidates']

    class _AgentService:
        def __init__(self, tools):
            self.tools = list(tools)

        async def get_agent(self, context, uuid):
            return {'uuid': uuid, 'config': {'allowed_tools': list(self.tools)}}

        async def update_agent(self, context, uuid, patch):
            self.tools = list((patch.get('config') or {}).get('allowed_tools') or [])

    service = _AgentService(legacy)
    fake = SimpleNamespace(
        ap=SimpleNamespace(agent_service=service),
        _default_chat_tools=ProductWebChatService._default_chat_tools,
    )
    asyncio.run(
        ProductWebChatService._upgrade_chat_install_tool(fake, 'ctx', 'agent-uuid')
    )
    assert service.tools.count('skill_search_candidates') == 1
    assert service.tools.count('skill_install_url') == 1


def test_skill_search_tool_lists_metadata_and_waits_for_confirmation(monkeypatch) -> None:
    async def fake_search(query, *, top_k=8):
        assert query == 'find-skills'
        return {
            'ok': True,
            'query': query,
            'source': '必应',
            'count': 1,
            'candidates': [
                {
                    'title': 'find-skills',
                    'url': 'https://raw.githubusercontent.com/vercel-labs/skills/main/skills/find-skills/SKILL.md',
                    'install_url': 'https://raw.githubusercontent.com/vercel-labs/skills/main/skills/find-skills/SKILL.md',
                    'page_url': 'https://github.com/vercel-labs/skills/blob/main/skills/find-skills/SKILL.md',
                    'source': 'GitHub 仓库 vercel-labs/skills',
                    'license': 'MIT',
                    'license_source': '仓库 LICENSE',
                    'updated_at': '2026-12-22',
                    'summary': '按名字查找并安装 agent 技能',
                    'installable': True,
                }
            ],
        }

    monkeypatch.setattr('langbot.pkg.product.skill_search.search_skill_candidates', fake_search)
    message = asyncio.run(
        invoke_skill_tool(
            SimpleNamespace(logger=None),
            'skill_search_candidates',
            {'query': 'find-skills'},
        )
    )
    assert '只检索，未安装' in message
    assert '确认前不要调用 skill_install_url' in message
    assert '最终回复正文' in message
    assert '来源：GitHub 仓库 vercel-labs/skills' in message
    assert '许可：MIT（仓库 LICENSE；安装仍按包内声明校验）' in message
    assert '更新时间：2026-12-22' in message
    assert '安装链接：https://raw.githubusercontent.com/vercel-labs/' in message


def test_skill_search_tool_no_result_does_not_invent(monkeypatch) -> None:
    async def fake_search(query, *, top_k=8):
        return {
            'ok': True,
            'query': query,
            'source': '必应',
            'count': 0,
            'candidates': [],
            'message': '没有找到候选；请换一个名称，或提供 HTTPS 链接 / 本地 .zip。',
        }

    monkeypatch.setattr('langbot.pkg.product.skill_search.search_skill_candidates', fake_search)
    message = asyncio.run(
        invoke_skill_tool(
            SimpleNamespace(logger=None),
            'skill_search_candidates',
            {'query': '不存在的技能'},
        )
    )
    assert '没有找到候选' in message
    assert 'HTTPS' in message
    assert '.zip' in message
    assert '不得编造候选' in message


def test_skill_search_tool_network_error_offers_manual_path(monkeypatch) -> None:
    from langbot.pkg.product.skill_search import SkillSearchError

    async def fake_search(query, *, top_k=8):
        raise SkillSearchError('联网检索失败，未生成候选。', 'network_unavailable')

    monkeypatch.setattr('langbot.pkg.product.skill_search.search_skill_candidates', fake_search)
    message = asyncio.run(
        invoke_skill_tool(
            SimpleNamespace(logger=None),
            'skill_search_candidates',
            {'query': 'find-skills'},
        )
    )
    assert '检索未完成（network_unavailable）' in message
    assert 'HTTPS' in message
    assert '.zip' in message


def test_skill_name_search_stays_chat_not_writing() -> None:
    router = ProductRouter()
    for text in (
        '帮我找一个叫 find-skills 的技能包',
        '按名字找一下 zgg-find-ecommerce-skills 技能',
        '找一下能写公文的技能包',
    ):
        assert router.classify(text)['kind'] == 'chat'
    assert router.classify('写一份关于安装技能的通知')['kind'] == 'writing'
