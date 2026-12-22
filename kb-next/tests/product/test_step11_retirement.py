"""第 11 步 MCP 恢复回归（A-07）。

2026-12-22 按 2026-12-21 17:50「只替换 RAG，保留全部原生后台能力」口径，
恢复 LangBot MCP 服务端、客户端与配置入口；本文件保留原名，断言改为恢复后行为。
"""

from __future__ import annotations

from pathlib import Path

from langbot.pkg.agent.native.descriptor import build_builtin_local_agent_descriptor
from langbot.pkg.agent.runner import config_schema
from langbot.pkg.agent.runner.config_resolver import HOST_SECURITY_BOOLEAN_FIELDS
from langbot.pkg.api.application import plugin_capabilities, service_operations
from langbot.pkg.api.application.operation_docs import DOMAINS
from langbot.pkg.api.http.service import workflow_usage
from langbot.pkg.pipeline.extension_preferences import normalize_extension_preferences
from langbot.pkg.pipeline.pipelinemgr import RuntimePipeline
from langbot.pkg.provider.tools.toolmgr import ToolManager

ROOT = Path(__file__).resolve().parents[2]


def test_mcp_server_and_client_modules_are_present() -> None:
    for relative in (
        'src/langbot/pkg/api/mcp',
        'src/langbot/pkg/api/http/service/mcp.py',
        'src/langbot/pkg/provider/tools/loaders/mcp.py',
        'src/langbot/pkg/provider/tools/loaders/mcp_stdio.py',
        'src/langbot/pkg/provider/tools/loaders/mcp_policy.py',
        'src/langbot/pkg/provider/tools/loaders/constants.py',
    ):
        assert (ROOT / relative).exists(), relative

    from langbot.pkg.api.mcp.mount import MCPMount
    from langbot.pkg.provider.tools.loaders.mcp import MCPLoader

    assert MCPMount.MCP_PATH_PREFIX == '/mcp'
    assert MCPLoader.__name__ == 'MCPLoader'


def test_tool_manager_has_mcp_loader() -> None:
    assert 'mcp_tool_loader' in ToolManager.__annotations__

    import inspect

    parameters = inspect.signature(ToolManager.get_tool_catalog).parameters
    assert 'bound_mcp_servers' in parameters
    assert 'include_mcp_resource_tools' in parameters


def test_runner_has_mcp_resource_security_fields() -> None:
    descriptor = build_builtin_local_agent_descriptor()
    assert 'mcp-server-multi-selector' in config_schema.RESOURCE_SELECTOR_TYPES
    assert 'mcp-resource-agent-read-enabled' in HOST_SECURITY_BOOLEAN_FIELDS
    assert isinstance(descriptor, object)


def test_plugin_capabilities_have_mcp_grant() -> None:
    assert plugin_capabilities.TOOL_SOURCE_CAPABILITIES['mcp'] == 'mcp'
    for name, table in (
        ('CAPABILITY_PERMISSIONS', plugin_capabilities.CAPABILITY_PERMISSIONS),
        ('COMPATIBILITY_DEFAULT_GRANTS', plugin_capabilities.COMPATIBILITY_DEFAULT_GRANTS),
        ('DANGEROUS_CAPABILITIES', plugin_capabilities.DANGEROUS_CAPABILITIES),
        ('CAPABILITY_ACTIONS', plugin_capabilities.CAPABILITY_ACTIONS),
    ):
        assert 'mcp' in table, name


def test_application_operations_and_docs_include_mcp() -> None:
    operations = {operation.operation_id for operation in service_operations.operations()}
    assert {
        'mcp.server.list',
        'mcp.server.get',
        'mcp.server.create',
        'mcp.server.update',
        'mcp.server.delete',
        'mcp.server.test',
        'mcp.server.logs',
        'mcp.server.runtime',
        'mcp.resource.list',
        'mcp.resource.templates',
        'mcp.resource.read',
    } <= operations
    assert 'mcp' in DOMAINS


def test_workflow_tool_source_accepts_mcp() -> None:
    assert workflow_usage.step_detail('tool', {'source': 'mcp'}) == 'mcp'
    assert workflow_usage.step_detail('tool', {'source': 'plugin'}) == 'plugin'


def test_pipeline_preferences_keep_mcp_fields() -> None:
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
    assert normalized['enable_all_mcp_servers'] is True
    assert normalized['mcp_servers'] == ['s1']
    assert normalized['mcp_resources'] == [{'server_uuid': 'x'}]
    assert normalized['mcp_resource_agent_read_enabled'] is True
    assert normalized['enable_all_plugins'] is True


def test_runtime_pipeline_has_mcp_binding() -> None:
    assert 'bound_mcp_servers' in RuntimePipeline.__annotations__
    assert 'enable_all_mcp_servers' in RuntimePipeline.__annotations__


def test_config_template_and_locales_have_mcp_settings() -> None:
    template = (ROOT / 'src/langbot/templates/config.yaml').read_text(encoding='utf-8')
    assert '\nmcp:\n' in template
    assert 'MCP__LIFECYCLE_CONCURRENCY' in template
    locale = (ROOT / 'src/langbot/pkg/i18n/locales/zh_Hans.json').read_text(encoding='utf-8')
    assert 'mcp' in locale.lower()
