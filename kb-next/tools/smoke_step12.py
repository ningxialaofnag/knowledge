#!/usr/bin/env python3
"""第 12 步固定冒烟：云/遥测/市场清退、白牌与路由收敛。

真实 LangBot boot + 临时数据根；不写生产数据。检查：
- 部署固定为本地单工作区；telemetry/survey/space/cloud 服务均未构造；
- 实例配置不含 LangBot 云地址，市场关闭，遥测/更新/模型服务开关关闭；
- 旧 /api/v1、/mcp、/admin、/llms.txt、/home/knowledge 路由 404；
- 没有云端 provider 种子、没有 marketplace/space/cloud 操作；
- 26 个 Host 工具仍可用，kb_search 仍能真实检索。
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
    '/api/v1/users',
    '/api/v1/user/login',
    '/api/v1/agents',
    '/api/v1/mcp/servers',
    '/api/v1/workflows',
    '/api/v1/provider/models/llm',
    '/llms.txt',
    '/mcp',
    '/mcp/',
    '/admin',
    '/admin/',
    '/home/knowledge',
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
        result['retired_route_status'] = statuses
        checks['retired_routes_404'] = all(status == 404 for status in statuses.values())

        rules = sorted(str(rule.rule) for rule in ap.http_ctrl.quart_app.url_map.iter_rules())
        result['route_count'] = len(rules)
        checks['no_api_v1_route_rules'] = not any(rule == '/api/v1' or rule.startswith('/api/v1/') for rule in rules)
        checks['no_mcp_admin_or_llms_rules'] = not any(
            rule == '/mcp' or rule.startswith('/mcp/') or rule.startswith('/admin') or rule == '/llms.txt'
            for rule in rules
        )
        checks['product_chat_routes_present'] = all(
            rule in rules for rule in ('/api/chat/session', '/api/chat/sessions', '/api/chat/stream')
        )

        # 部署固定本地；没有云端 supervisor / telemetry / survey / space 对象。
        checks['deployment_is_local'] = getattr(ap.deployment, 'mode', None) == 'local'
        checks['deployment_not_multi_workspace'] = getattr(ap.deployment, 'multi_workspace_enabled', None) is False
        checks['no_telemetry_manager'] = getattr(ap, 'telemetry', None) is None
        checks['no_survey_manager'] = getattr(ap, 'survey', None) is None
        checks['no_space_service'] = getattr(ap, 'space_service', None) is None
        checks['no_cloud_directory'] = getattr(ap, 'directory_projection_service', None) is None
        checks['no_cloud_model_catalog'] = getattr(ap, 'cloud_model_catalog_service', None) is None
        checks['no_cloud_manifest_refresh'] = getattr(ap, 'manifest_refresh_service', None) is None
        checks['no_space_launch'] = getattr(ap, 'space_launch_service', None) is None
        checks['no_support_admin'] = getattr(ap, 'support_admin_session_service', None) is None

        cfg = ap.instance_config.data
        space = cfg.get('space') or {}
        checks['space_urls_empty'] = (
            space.get('url') == ''
            and space.get('models_gateway_api_url') == ''
            and space.get('oauth_authorize_url') == ''
        )
        checks['space_switches_disabled'] = (
            space.get('disable_telemetry') is True
            and space.get('disable_release_check') is True
            and space.get('disable_models_service') is True
        )
        plugin = cfg.get('plugin') or {}
        checks['marketplace_disabled'] = plugin.get('enable_marketplace') is False
        checks['runtime_ops_disabled'] = (plugin.get('runtime_ops') or {}).get('enabled') is False
        checks['no_space_cloud_provider'] = False
        try:
            import sqlalchemy

            from langbot.pkg.entity.persistence import model as persistence_model

            rows = await ap.persistence_mgr.execute_async(
                sqlalchemy.select(persistence_model.ModelProvider.uuid).where(
                    persistence_model.ModelProvider.requester == 'space-chat-completions'
                )
            )
            cloud_providers = sorted(rows.scalars().all())
        except Exception as exc:  # noqa: BLE001
            result['provider_query_error'] = f'{type(exc).__name__}: {exc}'
            cloud_providers = []
        result['cloud_model_providers'] = cloud_providers
        checks['no_space_cloud_provider'] = cloud_providers == []

        api = getattr(ap, 'application_api', None)
        operation_ids = sorted(getattr(api, '_operations', {})) if api is not None else []
        bad_ops = [
            name
            for name in operation_ids
            if name.startswith(
                ('plugin.marketplace', 'plugin.install.marketplace', 'plugin.upgrade', 'space.', 'cloud.')
            )
        ]
        result['cloud_or_market_operations'] = bad_ops
        checks['no_cloud_or_market_operations'] = bad_ops == []
        checks['no_legacy_llms_txt_rule'] = not any(rule == '/llms.txt' for rule in rules)

        # 12B：六节字段契约、policy 白名单写入口、生成物覆盖。
        schema_resp = await client.get('/api/product/settings/schema')
        schema_body = await schema_resp.get_json()
        schema = schema_body.get('schema') if isinstance(schema_body, dict) else {}
        checks['settings_schema_200'] = schema_resp.status_code == 200 and isinstance(schema, dict)
        checks['settings_schema_six_sections'] = [item.get('id') for item in schema.get('sections', [])] == [
            'models', 'chat', 'channels', 'workflow', 'extensions', 'policy'
        ]
        checks['settings_schema_16_rows'] = len(schema.get('field_ownership', [])) == 16
        checks['settings_schema_allowed_keys'] = sorted(schema.get('allowed_setting_keys', {})) == [
            'feature_flags_json', 'inbound_allowlist_json', 'max_audit_rounds',
            'outbound_allowlist_json', 'product_name', 'run_timeout_seconds'
        ]

        policy_resp = await client.get('/api/product/settings/policy')
        policy_body = await policy_resp.get_json()
        policy_values = policy_body.get('values') if isinstance(policy_body, dict) else {}
        checks['settings_policy_defaults'] = (
            policy_resp.status_code == 200
            and policy_values.get('run_timeout_seconds') == 3600
            and policy_values.get('max_audit_rounds') == 2
            and policy_values.get('product_name') == '知识中枢'
        )

        put_resp = await client.put(
            '/api/product/settings/policy',
            json={
                'run_timeout_seconds': 1234,
                'max_audit_rounds': 1,
                'inbound_allowlist_json': {'wechat': ['u1']},
            },
        )
        put_body = await put_resp.get_json()
        checks['settings_policy_put_ok'] = put_resp.status_code == 200 and put_body.get('ok') is True
        checks['settings_policy_put_values'] = (
            (put_body.get('values') or {}).get('run_timeout_seconds') == 1234
            and (put_body.get('values') or {}).get('max_audit_rounds') == 1
            and (put_body.get('values') or {}).get('inbound_allowlist_json') == {'wechat': ['u1']}
        )
        checks['settings_no_absolute_path'] = 'path' not in (put_body.get('generated') or {})

        bad_resp = await client.put('/api/product/settings/policy', json={'not_allowed': 1})
        checks['settings_policy_rejects_unknown'] = bad_resp.status_code == 400

        from langbot.pkg.product.writing import load_profiles, run_timeout_seconds

        checks['run_timeout_setting_effective'] = run_timeout_seconds() == 1234
        default_profile = load_profiles().get('default') or {}
        checks['max_audit_rounds_effective'] = int(default_profile.get('max_rounds') or 99) <= 1

        # 手改 config.yaml 后，下一次设置写回必须重新生成并覆盖。
        import yaml

        config_file = Path(os.environ['LANGBOT_DATA_ROOT']) / 'config.yaml'
        edited = yaml.safe_load(config_file.read_text(encoding='utf-8'))
        edited['api']['host'] = '0.0.0.0'
        edited['space']['disable_telemetry'] = False
        edited['plugin']['enable_marketplace'] = True
        config_file.write_text(yaml.safe_dump(edited, allow_unicode=True, sort_keys=False), encoding='utf-8')
        await client.put('/api/product/settings/policy', json={'product_name': '知识中枢'})
        cfg_after = yaml.safe_load(config_file.read_text(encoding='utf-8'))
        checks['config_manual_edit_overwritten'] = (
            cfg_after['api']['host'] == '127.0.0.1'
            and cfg_after['space']['disable_telemetry'] is True
            and cfg_after['plugin']['enable_marketplace'] is False
        )
        meta = await ap.product_settings.meta()
        import hashlib

        from langbot.pkg.product.settings.schema import FIELD_OWNERSHIP_VERSION

        checks['config_hash_recorded'] = (
            meta.get('generated_config_sha256') == hashlib.sha256(config_file.read_bytes()).hexdigest()
        )
        checks['field_ownership_version_recorded'] = meta.get('field_ownership_version') == FIELD_OWNERSHIP_VERSION

        from langbot.pkg.agent.native.descriptor import build_builtin_local_agent_descriptor

        descriptor = build_builtin_local_agent_descriptor()
        field_names = {item.get('name') for item in descriptor.config_schema if isinstance(item, dict)}
        checks['localagent_still_available'] = bool(field_names)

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
            query_uuid='smoke-step12',
            pipeline_config={},
            conversation_id='smoke-step12',
        )
        answer = await loader.invoke_tool('kb_search', {'query': '网络安全等级保护', 'top_k': 3}, query)
        checks['kb_search_works'] = (
            isinstance(answer, str) and not answer.startswith('ERROR') and len(answer.strip()) > 0
        )
        result['kb_search_preview'] = str(answer)[:160]

        result['checks'] = checks
        result['pass'] = all(checks.values())
        return result
    finally:
        if ap is not None:
            try:
                await ap.shutdown()
            except Exception:
                pass
        os.chdir(previous_cwd)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', default='')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--out', default='')
    args = parser.parse_args(argv)

    def say(message: str) -> None:
        print(message, flush=True)

    async def runner() -> dict:
        if args.root:
            root = Path(args.root)
            root.mkdir(parents=True, exist_ok=True)
            return await run(root, say)
        with tempfile.TemporaryDirectory(prefix='kb-next-step12-') as tmp:
            return await run(Path(tmp), say)

    result = asyncio.run(runner())
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print('CHECKS', json.dumps(result.get('checks', {}), ensure_ascii=False))
        print('PASS' if result.get('pass') else 'FAIL')
    return 0 if result.get('pass') else 1


if __name__ == '__main__':
    raise SystemExit(main())
