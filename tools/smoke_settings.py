#!/usr/bin/env python3
"""第 17A 步设置页冒烟：真实 LangBot boot + Quart test client（临时根）。

覆盖：系统设置 schema/policy、模型 provider/模型/默认模型、对话助手读写/校验、
渠道列表/状态、旧 /admin 与 /api/v1 仍不可达。不调用真实模型，不写生产 rag-stack。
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

ROOT = Path(__file__).resolve().parents[1]
for value in (ROOT / 'tools', ROOT / 'src'):
    if str(value) not in sys.path:
        sys.path.insert(0, str(value))

from smoke_native_agent import prepare_root  # noqa: E402


async def _json(client, path, *, method='GET', **kwargs):
    if method == 'GET':
        response = await client.get(path, **kwargs)
    else:
        response = await client.open(path, method=method, **kwargs)
    text = await response.get_data(as_text=True)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        payload = None
    return response, payload, text


async def run(args, say):
    checks: dict[str, bool] = {}
    result = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'pass': False, 'checks': checks}
    root = (
        Path(args.root).resolve()
        if args.root
        else Path(tempfile.mkdtemp(prefix='kb-next-step17a-', dir='/tmp'))
    )
    root.mkdir(parents=True, exist_ok=True)
    result['root'] = str(root)
    previous = os.getcwd()
    started = time.time()
    try:
        info = prepare_root(root, no_plugin_runtime=True)
        result['kb_root'] = info['kb_root']
        os.environ['WORKLIB_DISABLE'] = '1'
        os.chdir(root)
        from langbot.pkg.core import boot

        ap = await boot.make_app(asyncio.get_running_loop())
        result['boot_elapsed_s'] = round(time.time() - started, 2)
        client = ap.http_ctrl.quart_app.test_client()
        say(f'BOOT ok in {result["boot_elapsed_s"]}s root={root}')

        response, payload, _ = await _json(client, '/api/product/settings/schema')
        checks['schema_200'] = response.status_code == 200 and bool((payload or {}).get('schema'))
        checks['schema_six_sections'] = len(((payload or {}).get('schema') or {}).get('sections') or []) == 6

        response, payload, _ = await _json(client, '/api/product/settings/policy')
        checks['policy_200'] = response.status_code == 200 and (payload or {}).get('ok') is True

        response, payload, _ = await _json(client, '/api/product/settings/models/providers')
        checks['providers_200'] = response.status_code == 200 and (payload or {}).get('ok') is True

        response, payload, _ = await _json(
            client,
            '/api/product/settings/models/providers',
            method='POST',
            json={
                'name': 'smoke-provider',
                'requester': 'deepseek-chat-completions',
                'base_url': 'https://example.invalid',
                'api_keys': ['sk-smoke-not-real'],
            },
        )
        provider = (payload or {}).get('provider') or {}
        checks['provider_created'] = response.status_code == 201 and bool(provider.get('uuid'))
        checks['provider_hides_key'] = 'sk-smoke-not-real' not in json.dumps(payload or {})

        provider_uuid = str(provider.get('uuid') or '')
        response, payload, _ = await _json(
            client,
            '/api/product/settings/models/llm',
            method='POST',
            json={
                'provider_uuid': provider_uuid,
                'name': 'smoke-model',
                'abilities': ['func_call'],
                'reasoning_config': {'level': 'provider_default'},
            },
        )
        result['model_create_status'] = response.status_code
        result['model_create_payload'] = payload
        model = (payload or {}).get('model') or {}
        checks['model_created'] = response.status_code == 201 and bool(model.get('uuid'))
        model_uuid = str(model.get('uuid') or '')
        response, payload, _ = await _json(
            client,
            '/api/product/settings/models/default',
            method='PUT',
            json={'model_uuid': model_uuid},
        )
        checks['default_model_set'] = bool(model_uuid) and (
            response.status_code == 200
            and (payload or {}).get('default_model_uuid') == model_uuid
        )

        response, payload, _ = await _json(client, '/api/product/settings/chat-agent')
        chat = payload or {}
        checks['chat_agent_200'] = response.status_code == 200 and (chat.get('agent') or {}).get('branch') == 'chat'
        checks['chat_agent_tools'] = bool(chat.get('available_tools'))
        instruction = '第 17A 步冒烟提示词：先检索资料，再给出有依据的回答。'
        response, payload, _ = await _json(
            client,
            '/api/product/settings/chat-agent',
            method='PUT',
            json={'instructions': instruction},
        )
        checks['chat_agent_saved'] = response.status_code == 200 and (payload or {}).get('instructions') == instruction
        response, payload, _ = await _json(client, '/api/product/settings/chat-agent')
        checks['chat_agent_reloaded'] = (payload or {}).get('instructions') == instruction
        response, payload, _ = await _json(
            client,
            '/api/product/settings/chat-agent',
            method='PUT',
            json={'tools': ['not-a-real-tool']},
        )
        checks['chat_agent_unknown_tool_rejected'] = response.status_code == 400
        response, payload, _ = await _json(
            client,
            '/api/product/settings/chat-agent',
            method='PUT',
            json={'max_tool_iterations': 0},
        )
        checks['chat_agent_bad_iterations_rejected'] = response.status_code == 400

        response, payload, _ = await _json(client, '/api/product/settings/workflow')
        flow = payload or {}
        checks['workflow_200'] = response.status_code == 200 and (flow.get('ok') is True)
        checks['workflow_five_roles'] = len(flow.get('roles') or []) == 5
        checks['workflow_locked'] = bool((flow.get('workflow') or {}).get('locked'))
        draft = next((row for row in (flow.get('roles') or []) if row.get('role') == 'draft'), {})
        original_prompt = str(draft.get('instructions') or '')
        response, payload, _ = await _json(
            client,
            '/api/product/settings/workflow',
            method='PUT',
            json={'role': 'draft', 'instructions': original_prompt + '\n[smoke]'},
        )
        saved = next(
            (row for row in ((payload or {}).get('roles') or []) if row.get('role') == 'draft'),
            {},
        )
        checks['workflow_role_saved'] = (
            response.status_code == 200
            and '[smoke]' in str(saved.get('instructions') or '')
        )
        response, payload, _ = await _json(
            client,
            '/api/product/settings/workflow',
            method='PUT',
            json={'role': 'draft', 'instructions': original_prompt},
        )
        checks['workflow_role_restored'] = response.status_code == 200

        response, payload, _ = await _json(
            client,
            '/api/product/settings/policy',
            method='PUT',
            json={'values': {'max_audit_rounds': 1, 'run_timeout_seconds': 1234}},
        )
        policy_values = (payload or {}).get('values') or {}
        checks['workflow_policy_saved'] = (
            response.status_code == 200
            and policy_values.get('max_audit_rounds') == 1
            and policy_values.get('run_timeout_seconds') == 1234
        )

        response, payload, _ = await _json(client, '/api/product/settings/extensions')
        skills = (payload or {}).get('skills') or []
        checks['extensions_200'] = response.status_code == 200 and (payload or {}).get('ok') is True
        checks['extensions_skills'] = len(skills) >= 12
        checks['extensions_skill_no_body'] = bool(skills) and all('body' not in row for row in skills)

        response, payload, _ = await _json(client, '/api/product/settings/channels')
        checks['channels_200'] = response.status_code == 200 and (payload or {}).get('ok') is True
        response, payload, _ = await _json(client, '/api/product/settings/channels/inbound')
        checks['channels_inbound_200'] = response.status_code == 200 and (payload or {}).get('ok') is True
        response, payload, _ = await _json(
            client,
            '/api/product/settings/policy',
            method='PUT',
            json={'inbound_allowlist_json': {'wechat': ['smoke-user']}},
        )
        checks['policy_write_200'] = response.status_code == 200 and (
            ((payload or {}).get('values') or {}).get('inbound_allowlist_json') or {}
        ).get('wechat') == ['smoke-user']

        response, _, _ = await _json(client, '/admin/')
        checks['admin_404'] = response.status_code == 404
        response, _, _ = await _json(client, '/api/v1')
        checks['api_v1_404'] = response.status_code == 404

        result['pass'] = all(checks.values())
        say('CHECKS ' + json.dumps(checks, ensure_ascii=False))
    except Exception as exc:  # noqa: BLE001
        result['error'] = f'{type(exc).__name__}: {exc}'
        result['traceback'] = __import__('traceback').format_exc()[-4000:]
        say('ERROR ' + result['error'])
    finally:
        try:
            os.chdir(previous)
        except Exception:
            pass
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--root')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--out')
    args = parser.parse_args()

    def say(message: str) -> None:
        print(message, flush=True)

    result = asyncio.run(run(args, say))
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print('RESULT', 'PASS' if result['pass'] else 'FAIL')
        for key, value in result.get('checks', {}).items():
            print(f'{key}: {value}')
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
