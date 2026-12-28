#!/usr/bin/env python3
"""A-07 固定冒烟：自带 RAG 仍清退，/api/v1/knowledge* 由 kb_core 兼容层承接。

真实 LangBot boot + 临时数据根；不写生产数据。检查：
- /home/knowledge 仍 404，/api/v1/knowledge* 路由存在（未授权为 401，不再 404）；
- 进程内不再构造 rag_mgr / rag_runtime_service / knowledge_service / vector_db_mgr；
- LocalAgent 配置 schema 与权限不恢复自带 RAG 字段；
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
    'kb_conv_search', 'kb_ingest', 'kb_list_folders', 'kb_search', 'kb_stats', 'pdf_write', 'ppt_write', 'profile_get',
    'profile_set', 'skill_list', 'skill_load', 'skill_read_file', 'std_check', 'web_search', 'xlsx_write',
}
RETIRED_ATTRS = ('rag_mgr', 'rag_runtime_service', 'knowledge_service', 'vector_db_mgr')
RETIRED_ROUTE_PATHS = ('/home/knowledge',)
RESTORED_KNOWLEDGE_ROUTE_PATHS = (
    '/api/v1/knowledge',
    '/api/v1/knowledge/bases',
    '/api/v1/knowledge/engines',
    '/api/v1/knowledge/parsers',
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
        for path in RETIRED_ROUTE_PATHS:
            response = await client.get(path)
            statuses[path] = response.status_code
        checks['retired_routes_404'] = all(status == 404 for status in statuses.values())
        result['route_status'] = statuses

        restored_statuses = {}
        for path in RESTORED_KNOWLEDGE_ROUTE_PATHS:
            response = await client.get(path)
            restored_statuses[path] = response.status_code
        result['restored_knowledge_route_status'] = restored_statuses
        checks['knowledge_bridge_routes_not_404'] = all(
            status != 404 for status in restored_statuses.values()
        )
        core_rules = {str(rule.rule) for rule in ap.http_ctrl.quart_app.url_map.iter_rules()}
        checks['knowledge_bridge_rules_present'] = all(
            path in core_rules for path in RESTORED_KNOWLEDGE_ROUTE_PATHS
        )
        checks['embedding_rerank_routes_removed'] = not any(
            '/models/embedding' in rule or '/models/rerank' in rule for rule in core_rules
        )
        # 第 12 步起 LangBot 旧 HTTP 路由整体下线；LLM 模型管理由服务层保留，
        # 由第 13 步的产品模型 API 承接，不再以 /api/v1 路由暴露。
        checks['llm_model_management_kept'] = (
            getattr(ap, 'llm_model_service', None) is not None and getattr(ap, 'model_mgr', None) is not None
        )

        retired_attrs = {name: hasattr(ap, name) for name in RETIRED_ATTRS}
        checks['retired_services_not_constructed'] = not any(retired_attrs.values())
        result['retired_attrs'] = retired_attrs

        from langbot.pkg.agent.native.descriptor import build_builtin_local_agent_descriptor

        descriptor = build_builtin_local_agent_descriptor()
        field_names = {item.get('name') for item in descriptor.config_schema if isinstance(item, dict)}
        checks['localagent_no_rag_fields'] = not field_names & {
            'knowledge-bases', 'knowledge-base', 'retrieval-top-k', 'rerank-model', 'rerank-top-k'
        }
        checks['localagent_no_kb_permission'] = list(descriptor.permissions.knowledge_bases) == []
        checks['localagent_no_rerank_permission'] = 'rerank' not in list(descriptor.permissions.models)
        result['localagent_fields'] = sorted(name for name in field_names if name)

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
            query_uuid='smoke-step10',
            pipeline_config={},
            conversation_id='smoke-step10',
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
    root = Path(args.root).resolve() if args.root else Path(tempfile.mkdtemp(prefix='kb-next-step10-', dir='/tmp'))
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
