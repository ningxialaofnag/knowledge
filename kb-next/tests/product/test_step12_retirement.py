"""A-07：LangBot 非 RAG 后台恢复、Space/Cloud 配置与产品白牌回归。

第 12 步曾按“去云/去市场”的旧口径清退这些能力；2026-12-21 17:50 用户明确
“只替换自带知识库/RAG，保留全部原生后台”，因此这里验证恢复结果。自带
RAG/向量库仍保持清退，由 kb_core 兼容层承担知识库 API。
"""

from __future__ import annotations

import asyncio
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_cloud_telemetry_survey_and_legacy_http_modules_are_restored() -> None:
    for relative in (
        'src/langbot/pkg/cloud',
        'src/langbot/pkg/survey',
        'src/langbot/pkg/telemetry',
        'src/langbot/pkg/api/http/controller/group.py',
        'src/langbot/pkg/api/http/controller/groups',
        'src/langbot/pkg/api/http/controller/llms_txt.py',
        'src/langbot/pkg/api/http/controller/social_preview.py',
        'src/langbot/pkg/api/http/service/space.py',
        'src/langbot/pkg/api/http/service/space_share.py',
        'src/langbot/pkg/api/http/service/assistant_skill_catalog',
        'src/langbot/pkg/plugin/marketplace_upgrade.py',
        'src/langbot/pkg/box/admission.py',
    ):
        assert (ROOT / relative).exists(), relative
    # 自带 RAG/向量库仍是清退项，知识库 HTTP 表面走 kb_core 兼容层。
    for relative in ('src/langbot/pkg/rag', 'src/langbot/pkg/vector'):
        assert not (ROOT / relative).exists(), relative


def test_local_trace_package_has_no_outbound_sender() -> None:
    trace = ROOT / 'src/langbot/pkg/execution_trace'
    assert trace.is_dir()
    assert not (trace / 'telemetry.py').exists()
    assert not (trace / 'heartbeat.py').exists()


def test_marketplace_operations_and_cloud_space_wiring_are_restored() -> None:
    from types import SimpleNamespace

    from langbot.pkg.api.application import plugin_operations

    names = {op.operation_id for op in plugin_operations.operations()}
    assert {
        'plugin.marketplace.search',
        'plugin.marketplace.readme',
        'plugin.install.marketplace',
    } <= names
    ap = SimpleNamespace(
        instance_config=SimpleNamespace(
            data={
                'plugin': {'enable_marketplace': True},
                'space': {'url': 'https://market.example.test/'},
            }
        )
    )
    assert plugin_operations._marketplace_url(ap) == 'https://market.example.test'
    build_app = (ROOT / 'src/langbot/pkg/core/stages/build_app.py').read_text(encoding='utf-8')
    assert 'cloud_bootstrap.resolve_deployment' in build_app
    assert 'space_service.SpaceService' in build_app
    assert 'SupportAdminSessionService' in build_app
    assert 'SpaceLaunchService' in build_app
    core_app = (ROOT / 'src/langbot/pkg/core/app.py').read_text(encoding='utf-8')
    assert 'def heartbeat_source' in core_app
    assert 'cloud_sandbox_config_service' in core_app
    connector = (ROOT / 'src/langbot/pkg/plugin/connector.py').read_text(encoding='utf-8')
    assert '_schedule_marketplace_upgrade' in connector
    assert 'cloud_service_url=space_url' in connector


def test_native_control_plane_registration_is_restored() -> None:
    controller = (ROOT / 'src/langbot/pkg/api/http/controller/main.py').read_text(encoding='utf-8')
    assert '_register_controller_groups' in controller
    assert 'operation_trace.routes' in controller
    assert '/llms.txt' in controller
    kb_bridge = ROOT / 'src/langbot/pkg/api/http/controller/groups/knowledge/kb_bridge.py'
    assert kb_bridge.is_file()
    routes = (ROOT / 'src/langbot/pkg/api/http/controller/groups/resources/mcp.py').read_text(encoding='utf-8')
    assert "'/servers'" in routes


def test_config_template_restores_native_space_and_marketplace_defaults() -> None:
    import yaml

    config = yaml.safe_load((ROOT / 'src/langbot/templates/config.yaml').read_text(encoding='utf-8'))
    assert 'cloud' not in config
    space = config['space']
    assert space['url'] == 'https://space.langbot.app'
    assert space['models_gateway_api_url'] == 'https://api.langbot.cloud/v1'
    assert space['oauth_authorize_url'] == 'https://space.langbot.app/auth/authorize'
    assert space['disable_telemetry'] is False
    assert space['disable_release_check'] is False
    assert space['disable_models_service'] is False
    plugin = config['plugin']
    assert plugin['enable_marketplace'] is True
    assert (plugin.get('runtime_ops') or {}).get('enabled') is True


def test_local_deployment_defaults_to_oss_single_workspace() -> None:
    from langbot.pkg.cloud.bootstrap import OpenSourceDeployment, resolve_deployment

    class _EntryPoints:
        def select(self, **kwargs):
            del kwargs
            return []

    deployment = OpenSourceDeployment()
    assert deployment.mode == 'oss'
    assert deployment.multi_workspace_enabled is False
    resolved = asyncio.run(
        resolve_deployment(
            instance_uuid='a07-test',
            instance_config={},
            entry_points=lambda: _EntryPoints(),
        )
    )
    assert isinstance(resolved, OpenSourceDeployment)
    assert resolved.workspace_policy.multi_workspace_enabled is False


def test_product_entry_still_branded_and_license_kept() -> None:
    import tempfile

    from langbot.pkg.product.app import create_app
    from langbot.pkg.product.settings import load_settings

    class _Knowledge:
        ready = True

        def status(self) -> dict:
            return {'ready': True}

    async def _run() -> None:
        with tempfile.TemporaryDirectory(prefix='kb-next-a07-test-') as tmp:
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
            client = app.test_client()
            root = await client.get('/agent-settings?embed=1&page=docs')
            html = await root.get_data(as_text=True)
            assert '知识中枢' in html and 'LangBot' not in html
            about = await client.get('/api/about')
            payload = await about.get_json()
            assert payload['product'] == '知识中枢'
            assert any(item['name'] == 'LangBot' for item in payload['third_party'])
            admin = await client.get('/admin')
            assert admin.status_code == 302
            assert '/?page=settings' in admin.headers['Location']
            # 最小产品壳不加载完整 LangBot 控制面；完整 boot 由 A-07 冒烟验证。
            for path in ('/api/v1/agents', '/api/v1/users', '/mcp', '/llms.txt', '/home/knowledge'):
                response = await client.get(path)
                assert response.status_code == 404, path

    asyncio.run(_run())
