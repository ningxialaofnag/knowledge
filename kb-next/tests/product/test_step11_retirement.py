"""第 11 步：LangBot MCP 服务端/客户端/配置入口清退回归。"""

from __future__ import annotations

from pathlib import Path

from langbot.pkg.agent.native.descriptor import build_builtin_local_agent_descriptor
from langbot.pkg.agent.runner import config_schema
from langbot.pkg.api.application import plugin_capabilities, service_operations
from langbot.pkg.api.application.operation_docs import DOMAINS
from langbot.pkg.api.http.service import workflow_usage
from langbot.pkg.pipeline.extension_preferences import normalize_extension_preferences
from langbot.pkg.pipeline.pipelinemgr import RuntimePipeline
from langbot.pkg.provider.tools.toolmgr import ToolManager

ROOT = Path(__file__).resolve().parents[2]


def test_mcp_server_and_client_modules_are_removed() -> None:
    for relative in (
        'src/langbot/pkg/api/mcp',
        'src/langbot/pkg/api/http/controller/groups/resources/mcp.py',
        'src/langbot/pkg/api/http/service/mcp.py',
        'src/langbot/pkg/provider/tools/loaders/mcp.py',
        'src/langbot/pkg/provider/tools/loaders/mcp_stdio.py',
        'src/langbot/pkg/provider/tools/loaders/mcp_policy.py',
        'src/langbot/pkg/provider/tools/loaders/constants.py',
    ):
        assert not (ROOT / relative).exists(), relative


def test_tool_manager_has_no_mcp_loader() -> None:
    assert 'mcp_tool_loader' not in ToolManager.__annotations__
    assert not hasattr(ToolManager, 'mcp_tool_loader')


def test_runner_has_no_mcp_selector_or_security_field() -> None:
    descriptor = build_builtin_local_agent_descriptor()
    assert 'mcp_servers' not in config_schema.declared_resource_selectors(descriptor)
    assert not any('mcp' in key for key in config_schema.RESOURCE_SELECTOR_TYPES)
    from langbot.pkg.agent.runner.config_resolver import HOST_SECURITY_BOOLEAN_FIELDS

    assert not any('mcp' in field for field in HOST_SECURITY_BOOLEAN_FIELDS)
    names = {item['name'] for item in descriptor.config_schema if isinstance(item, dict)}
    assert not any('mcp' in name for name in names)


def test_plugin_capabilities_have_no_mcp_grant() -> None:
    for name, table in (
        ('TOOL_SOURCE_CAPABILITIES', plugin_capabilities.TOOL_SOURCE_CAPABILITIES),
        ('CAPABILITY_PERMISSIONS', plugin_capabilities.CAPABILITY_PERMISSIONS),
        ('COMPATIBILITY_DEFAULT_GRANTS', plugin_capabilities.COMPATIBILITY_DEFAULT_GRANTS),
        ('DANGEROUS_CAPABILITIES', plugin_capabilities.DANGEROUS_CAPABILITIES),
        ('CAPABILITY_ACTIONS', plugin_capabilities.CAPABILITY_ACTIONS),
    ):
        assert 'mcp' not in table, name


def test_application_operations_and_docs_have_no_mcp() -> None:
    operations = service_operations.operations()
    assert not any(operation.operation_id.startswith('mcp.') for operation in operations)
    assert 'mcp' not in DOMAINS


def test_workflow_tool_source_does_not_accept_mcp() -> None:
    assert workflow_usage.step_detail('tool', {'source': 'mcp'}) == 'other'
    assert workflow_usage.step_detail('tool', {'source': 'plugin'}) == 'plugin'


def test_pipeline_preferences_drop_retired_mcp_fields() -> None:
    normalized = normalize_extension_preferences(
        {
            'enable_all_plugins': True,
            'enable_all_mcp_servers': True,
            'enable_all_skills': True,
            'mcp_servers': ['s1'],
            'mcp_resources': [{'server_uuid': 'x'}],
            'mcp_resource_agent_read_enabled': True,
            'plugins': [],
            'skills': [],
        }
    )
    for key in (
        'enable_all_mcp_servers',
        'mcp_servers',
        'mcp_resources',
        'mcp_resource_agent_read_enabled',
    ):
        assert key not in normalized
    assert 'enable_all_plugins' in normalized


def test_runtime_pipeline_has_no_mcp_binding() -> None:
    assert 'bound_mcp_servers' not in RuntimePipeline.__annotations__
    assert 'mcp_resource_attachments' not in RuntimePipeline.__annotations__
    assert 'mcp_resource_agent_read_enabled' not in RuntimePipeline.__annotations__


def test_config_template_and_locales_have_no_mcp_settings() -> None:
    template = (ROOT / 'src/langbot/templates/config.yaml').read_text(encoding='utf-8')
    assert 'mcp' not in template.lower()
    for path in (ROOT / 'src/langbot/pkg/i18n/locales').glob('*.json'):
        assert 'mcp' not in path.read_text(encoding='utf-8').lower(), path.name
