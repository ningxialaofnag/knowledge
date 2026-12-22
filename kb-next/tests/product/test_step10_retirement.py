"""A-07：LangBot 自带 RAG/向量库仍清退；知识库 HTTP 表面改走 kb_core 兼容层。"""

from __future__ import annotations

import asyncio
from pathlib import Path

from langbot.pkg.agent.native.descriptor import build_builtin_local_agent_descriptor
from langbot.pkg.agent.runner import config_schema
from langbot.pkg.api.application import plugin_capabilities, workflow_operations
from langbot.pkg.product.writing import build_writing_graph
from langbot.pkg.workflow.graph import CATALOG

ROOT = Path(__file__).resolve().parents[2]


def test_langbot_rag_and_vector_modules_are_removed() -> None:
    for relative in (
        'src/langbot/pkg/rag',
        'src/langbot/pkg/vector',
        'src/langbot/pkg/api/http/service/knowledge.py',
    ):
        assert not (ROOT / relative).exists(), relative
    # A-07：旧知识库 HTTP 表面由 kb_core 兼容层承接，不再恢复自带 RAG。
    assert (ROOT / 'src/langbot/pkg/api/http/controller/groups/knowledge/kb_bridge.py').is_file()


def test_local_agent_has_no_rag_config_or_permissions() -> None:
    descriptor = build_builtin_local_agent_descriptor()
    names = {item['name'] for item in descriptor.config_schema if isinstance(item, dict)}
    assert not names & {'knowledge-bases', 'knowledge-base', 'retrieval-top-k', 'rerank-model', 'rerank-top-k'}
    assert descriptor.capabilities.knowledge_retrieval is False
    assert descriptor.permissions.knowledge_bases == []
    assert 'rerank' not in descriptor.permissions.models
    assert config_schema.extract_selected_resources(descriptor, {'knowledge-bases': ['kb-1']}) == {}


def test_workflow_catalog_and_application_surface_restore_knowledge_adapters() -> None:
    # 2026-12-22：按“只替换 RAG”口径，workflow/插件知识接口接到知识中枢。
    assert 'knowledge' in CATALOG
    assert 'execution.retrieve_knowledge' in workflow_operations.WORKFLOW_HANDLERS
    assert any(key.startswith('knowledge.') for key in plugin_capabilities.CAPABILITY_PERMISSIONS)
    assert any(key.startswith('knowledge.') for key in plugin_capabilities.CAPABILITY_ACTIONS)
    assert 'knowledge.read' in plugin_capabilities.PLUGIN_NATIVE_CAPABILITIES


def test_writing_workflow_has_no_knowledge_node_or_runner_fields() -> None:
    graph = build_writing_graph()
    assert not any(node['type'] == 'knowledge' for node in graph['nodes'])
    retired_keys = {'knowledge-bases', 'knowledge-base', 'retrieval-top-k', 'rerank-model', 'rerank-top-k'}
    for node in graph['nodes']:
        agent = (node.get('config') or {}).get('agent') or {}
        for config in (agent.get('runner_config') or {}).values():
            assert not set(config) & retired_keys


def test_product_app_does_not_mount_retired_routes() -> None:
    import tempfile

    from langbot.pkg.product.app import create_app
    from langbot.pkg.product.settings import load_settings

    class _Knowledge:
        ready = True

        def status(self) -> dict:
            return {'ready': True}

    async def _run() -> None:
        with tempfile.TemporaryDirectory(prefix='kb-next-step10-test-') as tmp:
            base = Path(tmp)
            settings = load_settings(
                {
                    'KB_PROFILE': 'test',
                    'KB_ROOT': str(base / 'kb-root'),
                    'KB_OUTPUT_DIR': str(base / 'outputs'),
                    'LANGBOT_DATA_ROOT': str(base / 'langbot-data'),
                }
            )
            app = create_app(settings, knowledge=_Knowledge())
            rules = {str(rule.rule) for rule in app.url_map.iter_rules()}
            assert not any(rule.startswith(('/api/v1', '/mcp')) for rule in rules)
            assert '/home/knowledge' not in rules
            # 最小产品壳只保留管理端入口；完整 LangBot boot 才挂 /api/v1。
            assert '/admin' in rules
            client = app.test_client()
            for path in ('/api/v1/knowledge', '/api/v1/knowledge/engines', '/home/knowledge'):
                response = await client.get(path)
                assert response.status_code == 404, path
            admin = await client.get('/admin')
            assert admin.status_code == 302
            assert '/?page=settings' in admin.headers['Location']

    asyncio.run(_run())
