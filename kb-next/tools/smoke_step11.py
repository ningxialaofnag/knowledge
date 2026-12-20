#!/usr/bin/env python3
"""第 11 步固定冒烟：LangBot MCP 服务端/客户端/配置入口已清退。

真实 LangBot boot + 临时数据根；不写生产数据。检查：
- /mcp、/mcp/ 与 /api/v1/mcp/* 均为 404，路由表无 MCP 规则；
- 进程内不再构造 mcp_service / mcp_tool_loader / mcp_mount；
- application operations 与 plugin capabilities 不再含 MCP；
- 26 个 Host 工具仍可列出，kb_search 仍能真实检索。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / 'src', ROOT / 'tools'):
    value = str(path)
    if value not in sys.path:
        sys.path.insert(0, value)

EXPECTED_TOOLS = {
    'diagram_make', 'doc_add_image', 'doc_check', 'doc_from_template', 'doc_long_write', 'doc_read',
    'doc_render', 'doc_revise', 'doc_rules', 'doc_template_list', 'doc_template_outline', 'doc_write',
    'kb_ingest', 'kb_list_folders', 'kb_search', 'kb_stats', 'pdf_write', 'ppt_write', 'profile_get',
    'profile_set', 'skill_list', 'skill_load', 'skill_read_file', 'std_check', 'web_search', 'xlsx_write',
}
RETIRED_PATHS = (
    '/mcp',
    '/mcp/',
    '/api/v1/mcp/servers',
    '/api/v1/mcp/servers/test',
)


async def run(root: Path, say) -> dict:
    result: dict = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'pass': False}
    from smoke_native_agent import prepare_root

    prepare_root(root, True)
    previous_cwd = os.getcwd()
    os.chdir(root)
    ap = None
    try:
        from langbot.pkg.core import boot

        started = time.time()
        ap = await boot.make_app(asyncio.get_running_loop())
        result['boot_elapsed_s'] = round(time.time() - started, 2)

        checks: dict[str, bool] = {}
        client = ap.http_ctrl.quart_app.test_client()
        statuses = {}
        for path in RETIRED_PATHS:
            response = await client.get(path)
            statuses[path] = response.status_code
        checks['retired_routes_404'] = all(status == 404 for status in statuses.values())
        result['route_status'] = statuses

        rules = sorted(str(rule.rule) for rule in ap.http_ctrl.quart_app.url_map.iter_rules())
        mcp_rules = [rule for rule in rules if rule == '/mcp' or rule.startswith('/mcp/') or '/mcp/' in rule]
        checks['no_mcp_route_rules'] = mcp_rules == []
        result['mcp_route_rules'] = mcp_rules

        checks['mcp_service_not_constructed'] = not hasattr(ap, 'mcp_service')
        checks['mcp_loader_not_constructed'] = not hasattr(ap.tool_mgr, 'mcp_tool_loader')
        checks['mcp_mount_not_built'] = not hasattr(ap.http_ctrl, 'mcp_mount')
        checks['instance_config_no_mcp'] = 'mcp' not in ap.instance_config.data

        api = getattr(ap, 'application_api', None)
        operation_ids = sorted(getattr(api, '_operations', {})) if api is not None else []
        mcp_operations = [name for name in operation_ids if name.startswith('mcp.')]
        checks['no_mcp_operations'] = mcp_operations == []
        result['mcp_operations'] = mcp_operations

        from langbot.pkg.api.application import plugin_capabilities

        checks['no_mcp_capability'] = all(
            'mcp' not in table
            for table in (
                plugin_capabilities.TOOL_SOURCE_CAPABILITIES,
                plugin_capabilities.CAPABILITY_PERMISSIONS,
                plugin_capabilities.COMPATIBILITY_DEFAULT_GRANTS,
                plugin_capabilities.DANGEROUS_CAPABILITIES,
                plugin_capabilities.CAPABILITY_ACTIONS,
            )
        )

        llms = await client.get('/llms.txt')
        # 第 12 步起旧 LangBot API 文档入口 /llms.txt 随 /api/v1 一并下线。
        checks['legacy_llms_txt_retired'] = llms.status_code == 404

        from langbot.pkg.agent.native.descriptor import build_builtin_local_agent_descriptor
        from langbot.pkg.agent.runner import config_schema

        descriptor = build_builtin_local_agent_descriptor()
        field_names = {item.get('name') for item in descriptor.config_schema if isinstance(item, dict)}
        checks['localagent_no_mcp_fields'] = not any('mcp' in name for name in field_names)
        checks['no_mcp_resource_selector'] = 'mcp_servers' not in config_schema.declared_resource_selectors(
            descriptor
        )

        loader = ap.tool_mgr.host_tool_loader
        tools = await loader.get_tools()
        tool_names = {tool.name for tool in tools}
        checks['host_tools_26'] = tool_names == EXPECTED_TOOLS
        result['host_tool_count'] = len(tool_names)

        from langbot.pkg.api.context import ExecutionContext
        from langbot.pkg.utils import constants

        binding = await ap.workspace_service.get_local_execution_binding()
        execution = ExecutionContext(
            instance_uuid=constants.instance_id,
            workspace_uuid=binding.workspace_uuid,
            placement_generation=binding.placement_generation,
        )
        query = SimpleNamespace(
            variables={},
            _execution_context=execution,
            bot_uuid=None,
            pipeline_uuid=None,
            query_uuid='smoke-step11',
            pipeline_config={},
            conversation_id='smoke-step11',
        )
        answer = await loader.invoke_tool('kb_search', {'query': '网络安全等级保护', 'top_k': 3}, query)
        checks['kb_search_works'] = (
            isinstance(answer, str) and not answer.startswith('ERROR') and len(answer.strip()) > 0
        )
        result['kb_search_preview'] = str(answer)[:160]

        result.update({'checks': checks, 'pass': all(checks.values())})
        say('CHECKS ' + json.dumps(checks, ensure_ascii=False))
        return result
    except BaseException as exc:  # noqa: BLE001
        import traceback

        result['error'] = f'{type(exc).__name__}: {exc}'
        result['traceback'] = traceback.format_exc()[-4000:]
        return result
    finally:
        os.chdir(previous_cwd)
        if ap is not None:
            try:
                await ap.shutdown()
            except Exception:  # noqa: BLE001
                pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', default='')
    parser.add_argument('--keep-root', action='store_true')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--out', default='')
    args = parser.parse_args()
    root = Path(args.root).resolve() if args.root else Path(tempfile.mkdtemp(prefix='kb-next-step11-', dir='/tmp'))
    root.mkdir(parents=True, exist_ok=True)
    out_path = Path(args.out).resolve() if args.out else None

    async def runner():
        return await run(root, lambda message: print(message, flush=True))

    result = asyncio.run(runner())
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload + '\n', encoding='utf-8')
    if args.json:
        print(payload)
    else:
        if result.get('error'):
            print('ERROR ' + result['error'])
            print(result.get('traceback', ''))
        print('RESULT ' + ('PASS' if result.get('pass') else 'FAIL'))
    if not args.keep_root:
        import shutil

        shutil.rmtree(root, ignore_errors=True)
    return 0 if result.get('pass') else 1


if __name__ == '__main__':
    raise SystemExit(main())
