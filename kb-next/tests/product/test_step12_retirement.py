"""第 12 步：LangBot 云/遥测/市场清退、白牌与本地部署回归。"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

FORBIDDEN_DOMAINS = re.compile(
    r'space\.langbot\.app|api\.langbot\.cloud|langbot\.app|cloud\.langbot\.app|langbot\.cloud', re.I
)
TEXT_SUFFIXES = {'.py', '.yaml', '.yml', '.json', '.toml', '.md', '.txt', '.js', '.css', '.html'}


def _domain_hits() -> list[str]:
    hits: list[str] = []
    for directory in (ROOT / 'src', ROOT / 'gateway'):
        for path in sorted(directory.rglob('*')):
            if not path.is_file() or path.suffix not in TEXT_SUFFIXES:
                continue
            try:
                text = path.read_text(encoding='utf-8')
            except (UnicodeDecodeError, OSError):
                continue
            if FORBIDDEN_DOMAINS.search(text):
                hits.append(str(path.relative_to(ROOT)))
    return hits


def test_cloud_telemetry_survey_and_legacy_http_modules_are_removed() -> None:
    for relative in (
        'src/langbot/pkg/cloud',
        'src/langbot/pkg/survey',
        'src/langbot/pkg/telemetry',
        'src/langbot/pkg/api/http/controller/groups',
        'src/langbot/pkg/api/http/controller/group.py',
        'src/langbot/pkg/api/http/controller/llms_txt.py',
        'src/langbot/pkg/api/http/controller/social_preview.py',
        'src/langbot/pkg/api/http/service/space.py',
        'src/langbot/pkg/api/http/service/space_share.py',
        'src/langbot/pkg/api/http/service/assistant_skill_catalog',
        'src/langbot/pkg/plugin/marketplace_upgrade.py',
        'src/langbot/pkg/box/admission.py',
    ):
        assert not (ROOT / relative).exists(), relative


def test_local_trace_package_has_no_outbound_sender() -> None:
    trace = ROOT / 'src/langbot/pkg/execution_trace'
    assert trace.is_dir()
    assert not (trace / 'telemetry.py').exists()
    assert not (trace / 'heartbeat.py').exists()


def test_no_langbot_cloud_domains_in_source_or_gateway() -> None:
    assert _domain_hits() == []


def test_config_template_has_local_safe_defaults() -> None:
    import yaml

    config = yaml.safe_load((ROOT / 'src/langbot/templates/config.yaml').read_text(encoding='utf-8'))
    assert 'cloud' not in config
    space = config['space']
    assert space['url'] == ''
    assert space['models_gateway_api_url'] == ''
    assert space['oauth_authorize_url'] == ''
    assert space['disable_telemetry'] is True
    assert space['disable_release_check'] is True
    assert space['disable_models_service'] is True
    plugin = config['plugin']
    assert plugin['enable_marketplace'] is False
    assert (plugin.get('runtime_ops') or {}).get('enabled') is False
    assert 'marketplace_upgrade' not in plugin


def test_local_deployment_is_single_workspace_and_local() -> None:
    from langbot.pkg.product.deployment import LocalDeployment

    deployment = LocalDeployment()
    assert deployment.mode == 'local'
    assert deployment.multi_workspace_enabled is False
    assert deployment.workspace_policy.multi_workspace_enabled is False


def test_product_entry_still_branded_and_license_kept() -> None:
    import tempfile

    from langbot.pkg.product.app import create_app
    from langbot.pkg.product.settings import load_settings

    class _Knowledge:
        ready = True

        def status(self) -> dict:
            return {'ready': True}

    async def _run() -> None:
        with tempfile.TemporaryDirectory(prefix='kb-next-step12-test-') as tmp:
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
            root = await client.get('/')
            html = await root.get_data(as_text=True)
            assert '知识中枢' in html and 'LangBot' not in html
            about = await client.get('/api/about')
            payload = await about.get_json()
            assert payload['product'] == '知识中枢'
            assert any(item['name'] == 'LangBot' for item in payload['third_party'])
            for path in ('/api/v1/agents', '/api/v1/users', '/mcp', '/admin/', '/llms.txt'):
                response = await client.get(path)
                assert response.status_code == 404, path

    asyncio.run(_run())
