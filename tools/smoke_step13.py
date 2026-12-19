#!/usr/bin/env python3
"""第 13 步真实 boot 冒烟：模型迁移、默认/备用/角色/会话/写作覆盖、投影。

在临时数据根与临时旧配置副本上执行，不触碰生产 rag-stack；真实 DeepSeek
密钥从旧模型配置复制到临时副本后解密，只在进程内使用，不打印、不落证据。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
for path in (SRC, ROOT / 'tools'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
REAL_LEGACY = Path('/vol2/@appdata/trim.knowledgehub/rag-stack')
COPY_FILES = ('models.json', '.models_secret', 'system.json')


def _copy_legacy(target: Path) -> None:
    config = target / 'data' / 'config'
    config.mkdir(parents=True, exist_ok=True)
    for rel in ('data', 'sources', 'outputs', 'agent-home'):
        (target / rel).mkdir(parents=True, exist_ok=True)
    for name in COPY_FILES:
        source = REAL_LEGACY / 'data' / 'config' / name
        if not source.is_file():
            raise RuntimeError(f'缺少真实旧配置 {source}')
        shutil.copy2(source, config / name)


def _migration_env(legacy: Path, product: Path) -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            'LANGBOT_DATA_ROOT': str(product),
            'KB_ROOT': str(legacy),
            'KB_DATA_DIR': str(legacy / 'data'),
            'KB_SOURCES_DIR': str(legacy / 'sources'),
            'KB_OUTPUT_DIR': str(legacy / 'outputs'),
            'KB_AGENT_HOME': str(legacy / 'agent-home'),
            'PLUGIN__ENABLE': 'false',
            'BOX__ENABLED': 'false',
            'API__HOST': '127.0.0.1',
            'API__PORT': '18899',
            'SYSTEM__ENABLE_ACCESS_CONTROL': 'false',
        }
    )
    return env


def _run_migration(legacy: Path, product: Path, env: dict[str, str]) -> dict:
    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / 'scripts' / 'migrate_legacy.py'),
            'models',
            '--legacy-root',
            str(legacy),
            '--product-data-root',
            str(product),
            '--json',
        ],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f'migrate_legacy.py 失败 rc={completed.returncode}: '
            f'{(completed.stderr or completed.stdout)[-1500:]}'
        )
    text = completed.stdout.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f'--json stdout 不是纯 JSON：{text[-1000:]}') from exc


def _provider_key(provider: dict) -> str:
    keys = provider.get('api_keys')
    if isinstance(keys, list) and keys:
        return str(keys[0])
    return ''


async def run(base: Path) -> dict:
    result: dict = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'pass': False, 'checks': {}}
    legacy = base / 'legacy'
    product = base / 'product'
    _copy_legacy(legacy)
    env = _migration_env(legacy, product)
    os.environ.update(env)
    previous_cwd = os.getcwd()
    os.chdir(legacy)
    migration_1 = _run_migration(legacy, product, env)
    migration_2 = _run_migration(legacy, product, env)
    result['migration'] = {
        'first': migration_1,
        'second_created_flags': {
            'provider': migration_2['provider']['created'],
            'model': migration_2['model']['created'],
            'default_changed': migration_2['default_changed'],
        },
    }
    checks = result['checks']
    checks['migration_first_created'] = bool(
        migration_1['provider']['created'] and migration_1['model']['created']
    )
    checks['migration_idempotent'] = bool(
        migration_2['provider']['uuid'] == migration_1['provider']['uuid']
        and migration_2['model']['uuid'] == migration_1['model']['uuid']
        and migration_2['provider']['created'] is False
        and migration_2['model']['created'] is False
        and migration_2['default_changed'] is False
        and migration_2['projection']['projection_sha256']
        == migration_1['projection']['projection_sha256']
    )
    checks['migration_key_set_and_matches'] = bool(
        migration_1['provider'].get('key_set') is True
        and migration_1['provider'].get('key_matches_legacy') is True
    )

    ap = None
    try:
        from langbot.pkg.api.http.service.workflow_builder import default_agent
        from langbot.pkg.core import boot
        from langbot.pkg.product.writing import _role_progress_payload
        from langbot.pkg.provider.modelmgr.requester import RuntimeProvider

        ap = await boot.make_app(asyncio.get_running_loop())
        webchat = ap.product_web_chat
        context = await webchat._request_context()
        model_uuid = migration_1['model']['uuid']
        provider_uuid = migration_1['provider']['uuid']

        providers = await ap.provider_service.get_providers(context, include_secret=False)
        models = await ap.llm_model_service.get_llm_models(context, include_secret=False)
        default_uuid = await ap.llm_model_service.get_default_model(context)
        checks['workspace_default_imported'] = default_uuid == model_uuid
        checks['imported_provider_present'] = any(
            row.get('uuid') == provider_uuid and row.get('name') == 'knowledgehub-deepseek'
            for row in providers
        )
        checks['imported_model_present'] = any(
            row.get('uuid') == model_uuid
            and row.get('name') == 'deepseek-v4-flash'
            and row.get('provider_uuid') == provider_uuid
            for row in models
        )
        checks['no_cloud_gateway'] = (
            (ap.instance_config.data.get('space') or {}).get('disable_models_service') is True
            and getattr(ap, 'space_service', None) is None
            and not any('space' in str(row.get('requester') or '') for row in providers)
        )

        # 单一 Agent 模型（初始为空时由迁移绑定）。
        chat_agent_uuid = await webchat.ensure_default_chat_agent()
        chat_agent = await ap.agent_service.get_agent(context, chat_agent_uuid)
        chat_runner = chat_agent['config']['runner']['id']
        chat_model_before = chat_agent['config']['runner_config'][chat_runner]['model']
        checks['chat_agent_bound_to_imported'] = chat_model_before.get('primary') == model_uuid

        # 写作角色初始绑定。
        writing = ap.product_writing
        roles_before = await writing.list_roles()
        checks['writing_roles_bound_to_imported'] = bool(roles_before) and all(
            role.get('model_uuid') == model_uuid for role in roles_before
        )

        # 旧 worker 兼容投影。
        legacy_config = legacy / 'data' / 'config'
        models_file = legacy_config / 'models.json'
        system_file = legacy_config / 'system.json'
        projection = json.loads(models_file.read_text(encoding='utf-8'))
        system = json.loads(system_file.read_text(encoding='utf-8'))
        meta = await ap.product_settings.meta()
        old_provider = (projection.get('providers') or {}).get('deepseek') or {}
        checks['projection_default_model'] = (
            system.get('ai', {}).get('model') == 'deepseek-v4-flash'
            and old_provider.get('models') == ['deepseek-v4-flash']
        )
        checks['projection_hash_recorded'] = bool(
            meta.get('legacy_worker_projection_sha256') == migration_1['projection']['projection_sha256']
            and meta.get('legacy_worker_default_model') == 'deepseek-v4-flash'
        )
        # 旧投影的密钥必须与产品 provider 一致（只比较，不输出）。
        secret_provider = await ap.provider_service.get_provider(context, provider_uuid, include_secret=True)
        plain_key = _provider_key(secret_provider or {})
        from langbot.pkg.product.settings.legacy_projection import decrypt_legacy_key

        checks['projection_key_matches'] = bool(
            plain_key and decrypt_legacy_key(legacy, old_provider.get('apiKeyEnc') or '') == plain_key
        )
        import sqlite3

        with sqlite3.connect(str(product / 'langbot.db')) as conn:
            row = conn.execute(
                'select api_keys from model_providers where uuid = ?', (provider_uuid,)
            ).fetchone()
        raw_keys = str(row[0] if row else '')
        checks['provider_key_encrypted_at_rest'] = bool(
            plain_key and plain_key not in raw_keys and 'wsec:v1:' in raw_keys
        )
        secret_model = await ap.llm_model_service.get_llm_model(
            context, model_uuid, include_secret=True
        )
        secret_model_keys = (
            (secret_model or {}).get('provider', {}).get('api_keys') or []
        )
        checks['model_service_secret_read_decrypts'] = bool(plain_key in secret_model_keys)

        # 产品 API（设置页后端）：列表不回显密钥，默认写入成功，会话模型接口可用。
        client = ap.http_ctrl.quart_app.test_client()
        provider_resp = await client.get('/api/product/settings/models/providers')
        provider_body = await provider_resp.get_json()
        checks['api_provider_list_redacted'] = bool(
            provider_resp.status_code == 200
            and provider_body.get('ok') is True
            and plain_key not in json.dumps(provider_body, ensure_ascii=False)
            and all('api_keys' not in row for row in provider_body.get('providers') or [])
        )
        llm_resp = await client.get('/api/product/settings/models/llm')
        llm_body = await llm_resp.get_json()
        checks['api_model_list_default'] = bool(
            llm_resp.status_code == 200
            and llm_body.get('default_model_uuid') == model_uuid
            and plain_key not in json.dumps(llm_body, ensure_ascii=False)
        )
        default_resp = await client.put(
            '/api/product/settings/models/default', json={'model_uuid': model_uuid}
        )
        checks['api_default_put'] = default_resp.status_code == 200

        # 服务层写入自动触发旧 worker 投影（默认变化 → system.ai.model 变化）。
        probe = await ap.product_models.create_model(
            {
                'provider_uuid': provider_uuid,
                'name': 'step13-hook-probe',
                'abilities': ['func_call'],
            }
        )
        probe_uuid = str(probe.get('uuid') or '')
        await ap.product_models.set_default(probe_uuid)
        system_after_probe = json.loads(system_file.read_text(encoding='utf-8'))
        models_after_probe = json.loads(models_file.read_text(encoding='utf-8'))
        probe_names = {
            name
            for value in (models_after_probe.get('providers') or {}).values()
            for name in (value.get('models') or [])
        }
        checks['model_write_triggers_projection'] = bool(
            system_after_probe.get('ai', {}).get('model') == 'step13-hook-probe'
            and 'step13-hook-probe' in probe_names
        )
        await ap.product_models.set_default(model_uuid)
        await ap.product_models.delete_model(probe_uuid)
        system_after_probe_restore = json.loads(system_file.read_text(encoding='utf-8'))
        checks['projection_default_restored'] = (
            system_after_probe_restore.get('ai', {}).get('model') == 'deepseek-v4-flash'
        )

        # kb_core 模型端口由 LangBotModelBridge 提供，真实调用 DeepSeek。
        from kb_core import model_port

        checks['model_port_injected'] = getattr(model_port, 'get_port')() is ap.product_model_bridge
        started = time.time()
        real_text = await asyncio.to_thread(
            model_port.chat,
            [{'role': 'user', 'content': '只回复两个字：你好'}],
            temperature=0.2,
            max_tokens=32,
            retries=0,
            extra={'thinking': {'type': 'disabled'}},
        )
        result['real_model'] = {
            'name': 'deepseek-v4-flash',
            'reply_chars': len(str(real_text or '').strip()),
            'nonempty': bool(str(real_text or '').strip()),
            'elapsed_s': round(time.time() - started, 2),
        }
        checks['real_model_call'] = bool(str(real_text or '').strip())

        # 第二个真实模型用于会话切换/角色 A/B（同一供应商，临时库内）。
        # 走产品 HTTP API，验证设置页后端写入路径。
        switch_provider_resp = await client.post(
            '/api/product/settings/models/providers',
            json={
                'name': 'kb-step13-switch',
                'requester': 'deepseek-chat-completions',
                'base_url': 'https://api.deepseek.com',
                'api_keys': [plain_key],
            },
        )
        switch_provider_body = await switch_provider_resp.get_json()
        switch_provider_uuid = str(
            (switch_provider_body.get('provider') or {}).get('uuid') or ''
        )
        checks['api_provider_create'] = bool(
            switch_provider_resp.status_code == 201
            and switch_provider_uuid
            and plain_key not in json.dumps(switch_provider_body, ensure_ascii=False)
        )
        switch_model_resp = await client.post(
            '/api/product/settings/models/llm',
            json={
                'name': 'deepseek-v4-flash',
                'provider_uuid': switch_provider_uuid,
                'abilities': ['func_call', 'reasoning'],
                'extra_args': {},
            },
        )
        switch_model_body = await switch_model_resp.get_json()
        switch_model_uuid = str((switch_model_body.get('model') or {}).get('uuid') or '')
        checks['api_model_create'] = bool(
            switch_model_resp.status_code == 201 and switch_model_uuid
        )

        calls: list[str] = []
        original_invoke = RuntimeProvider.invoke_llm
        original_stream = RuntimeProvider.invoke_llm_stream

        async def counted(self, *args, **kwargs):
            model = kwargs.get('model') or (args[1] if len(args) > 1 else None)
            calls.append(str(getattr(getattr(model, 'model_entity', None), 'uuid', '')))
            return await original_invoke(self, *args, **kwargs)

        async def counted_stream(self, *args, **kwargs):
            model = kwargs.get('model') or (args[1] if len(args) > 1 else None)
            calls.append(str(getattr(getattr(model, 'model_entity', None), 'uuid', '')))
            async for chunk in original_stream(self, *args, **kwargs):
                yield chunk

        RuntimeProvider.invoke_llm = counted
        RuntimeProvider.invoke_llm_stream = counted_stream

        # 会话级切换：仅写产品会话，不改默认/对话助手/写作角色；实际调用走所选模型。
        session_resp = await client.post(
            '/api/chat/session', json={'title': 'step13-session-switch', 'kind': 'chat'}
        )
        session = (await session_resp.get_json()).get('session') or {}
        session_id = str(session.get('uuid') or '')
        select_resp = await client.post(
            '/api/chat/models',
            json={'session_id': session_id, 'model_uuid': switch_model_uuid},
        )
        selected = (await select_resp.get_json()).get('session') or {}
        checks['session_model_stored'] = bool(
            session_resp.status_code == 200
            and select_resp.status_code == 200
            and selected.get('model_uuid') == switch_model_uuid
        )
        models_http_resp = await client.get(
            f'/api/chat/models?session_id={session_id}'
        )
        models_http_body = await models_http_resp.get_json()
        checks['chat_models_http'] = bool(
            models_http_resp.status_code == 200
            and models_http_body.get('session_model_uuid') == switch_model_uuid
            and any(
                item.get('uuid') == switch_model_uuid
                for item in models_http_body.get('models') or []
            )
        )
        chat_events = [
            event async for event in webchat.stream_events('只回复两个字：你好', session_id=session_id)
        ]
        checks['session_chat_completed'] = any(
            event.get('type') == 'run_end' and event.get('status') == 'completed' for event in chat_events
        )
        checks['session_used_selected_model'] = any(
            call == switch_model_uuid for call in calls
        ) and all(call in (switch_model_uuid,) for call in calls if call)
        checks['session_switch_kept_default'] = (
            await ap.llm_model_service.get_default_model(context)
        ) == model_uuid
        chat_agent_after = await ap.agent_service.get_agent(context, chat_agent_uuid)
        checks['session_switch_kept_agent'] = (
            chat_agent_after['config']['runner_config'][chat_runner]['model'] == chat_model_before
        )
        checks['session_switch_kept_writing'] = all(
            role.get('model_uuid') == model_uuid for role in await writing.list_roles()
        )

        # 主模型失败 → 备用模型真实回退。
        broken_provider_uuid = await ap.provider_service.create_provider(
            context,
            {
                'name': 'kb-step13-broken',
                'requester': 'deepseek-chat-completions',
                'base_url': 'http://127.0.0.1:9/v1',
                'api_keys': ['sk-broken-for-fallback-test'],
            },
        )
        broken_model_uuid = await ap.llm_model_service.create_llm_model(
            context,
            {
                'name': 'deepseek-v4-flash',
                'provider_uuid': broken_provider_uuid,
                'abilities': ['func_call', 'reasoning'],
                'extra_args': {},
            },
            auto_set_to_default_pipeline=False,
        )
        execution = await webchat._execution_context()
        fallback_config = await default_agent(ap, execution)
        fallback_runner = fallback_config['runner']['id']
        fallback_values = fallback_config['runner_config'][fallback_runner]
        fallback_values['prompt'] = [{'role': 'system', 'content': '你是测试助手，只按要求回复。'}]
        fallback_values['model'] = {
            'primary': broken_model_uuid,
            'fallbacks': [model_uuid],
            'reasoning': {},
        }
        fallback_config['allowed_tools'] = []
        fallback_config['allowed_platform_tools'] = []
        fallback_config['allowed_workspace_operations'] = []
        fallback_agent = await ap.agent_service.create_agent(
            context,
            {
                'name': 'kb-step13-fallback',
                'description': '临时备用模型验收',
                'kind': 'agent',
                'config': fallback_config,
            },
        )
        calls.clear()
        fallback_result = await ap.agent_service.debug_agent(
            context,
            fallback_agent['uuid'],
            {'text': '只回复两个字：你好', 'event_type': 'message.received'},
        )
        checks['fallback_model_succeeded'] = bool(str(fallback_result.get('final_text') or '').strip())
        if checks['fallback_model_succeeded'] is False:
            result['fallback_debug'] = {
                'outputs': str(fallback_result.get('outputs'))[:1000],
                'calls': list(calls),
            }
        checks['fallback_used_primary_then_fallback'] = (
            broken_model_uuid in calls
            and model_uuid in calls
            and calls.index(broken_model_uuid) < calls.index(model_uuid)
        )

        # 空 Agent 模型选择器 → 工作区默认模型（通用 debug/管道入口）。
        empty_config = await default_agent(ap, execution)
        empty_runner = empty_config['runner']['id']
        empty_values = empty_config['runner_config'][empty_runner]
        empty_values['prompt'] = [{'role': 'system', 'content': '你是测试助手，只按要求回复。'}]
        empty_values['model'] = {'primary': '', 'fallbacks': [], 'reasoning': {}}
        empty_config['allowed_tools'] = []
        empty_config['allowed_platform_tools'] = []
        empty_config['allowed_workspace_operations'] = []
        empty_agent = await ap.agent_service.create_agent(
            context,
            {
                'name': 'kb-step13-empty-model',
                'description': '空模型默认兜底验收',
                'kind': 'agent',
                'config': empty_config,
            },
        )
        calls.clear()
        empty_result = await ap.agent_service.debug_agent(
            context,
            empty_agent['uuid'],
            {'text': '只回复两个字：你好', 'event_type': 'message.received'},
        )
        checks['empty_agent_uses_workspace_default'] = bool(
            str(empty_result.get('final_text') or '').strip()
            and model_uuid in calls
        )

        # 写作角色 A/B 不同模型 + 本次统一覆盖不写回。
        await writing.update_role('initial', model_uuid=switch_model_uuid)
        roles_mixed = await writing.list_roles()
        by_role = {role['role']: role['model_uuid'] for role in roles_mixed}
        checks['roles_ab_distinct'] = (
            by_role.get('draft') == model_uuid
            and by_role.get('initial') == switch_model_uuid
        )
        stored_graph, chosen = await writing._graph_for_run()
        checks['normal_run_keeps_role_models'] = (
            chosen == model_uuid
            and any(
                node.get('type') == 'agent'
                and (node.get('config') or {}).get('role') == 'initial'
                and node['config']['agent']['runner_config'][
                    node['config']['agent']['runner']['id']
                ]['model']['primary'] == switch_model_uuid
                for node in stored_graph['nodes']
            )
        )
        override_graph, chosen_override = await writing._graph_for_run(switch_model_uuid)
        checks['writing_override_scoped'] = (
            chosen_override == switch_model_uuid
            and all(
                node['config']['agent']['runner_config'][node['config']['agent']['runner']['id']][
                    'model'
                ]['primary'] == switch_model_uuid
                for node in override_graph['nodes']
                if node.get('type') == 'agent'
            )
            and all(
                role['model_uuid'] == by_role[role['role']]
                for role in await writing.list_roles()
            )
        )
        node_by_id = {node['id']: node for node in stored_graph['nodes']}
        draft_event = _role_progress_payload(
            {'node_id': 'draft', 'state': 'started'}, node_by_id['draft']
        )
        initial_event = _role_progress_payload(
            {'node_id': 'review_initial', 'state': 'started'}, node_by_id['review_initial']
        )
        checks['role_progress_distinguishes_models'] = bool(
            draft_event
            and initial_event
            and draft_event.get('model_uuid') == model_uuid
            and initial_event.get('model_uuid') == switch_model_uuid
        )
        result['role_progress_example'] = {
            'draft': draft_event,
            'initial': initial_event,
        }

        result['pass'] = all(checks.values())
        return result
    finally:
        if ap is not None:
            try:
                await ap.shutdown()
            except Exception:
                pass
        os.chdir(previous_cwd)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--out', default='')
    args = parser.parse_args()
    original_stdout = sys.stdout
    if args.json:
        # 启动日志走 stderr；--json 的 stdout 只输出结果，方便自动化解析。
        sys.stdout = sys.stderr
    try:
        with tempfile.TemporaryDirectory(prefix='kb-next-step13-') as tmp:
            result = asyncio.run(run(Path(tmp)))
    finally:
        sys.stdout = original_stdout
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print('OK' if result['pass'] else 'FAIL')
        for name, value in result['checks'].items():
            if not value:
                print(f'  FAIL: {name}')
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
