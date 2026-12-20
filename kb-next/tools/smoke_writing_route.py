#!/usr/bin/env python3
"""第 8 步补充冒烟：路由 Workflow 的写作分支触发真实默认写作 Workflow。

这条用例专门验证渠道路径：路由 Workflow 的 `writing` call 把产品会话
conversation_id 传给子写作 Workflow，子流程用工作区默认模型补强制自检，
case 与产物都绑定同一个产品会话。文本用 dev 知识根里可检索的
「网络安全等级保护」，因此 prepare 走真实检索；不写旧数据根。

用法：uv run python tools/smoke_writing_route.py --json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / 'src'
for path in (SRC_DIR, REPO_ROOT / 'tools'):
    value = str(path)
    if value not in sys.path:
        sys.path.insert(0, value)

from smoke_native_agent import prepare_root  # noqa: E402
from smoke_writing import _kb_file_set, _latest_case, configure_real_model  # noqa: E402

ROUTE_TEXT = '写一份关于网络安全等级保护的通知，依据检索到的素材。'


async def run(args, say) -> dict:
    result: dict = {
        'time': time.strftime('%Y-%m-%d %H:%M:%S'),
        'pid': os.getpid(),
        'pass': False,
        'checks': {},
    }
    root = (
        Path(args.root).resolve()
        if args.root
        else Path(tempfile.mkdtemp(prefix='kb-next-v5-route-', dir='/tmp'))
    )
    root.mkdir(parents=True, exist_ok=True)
    result['root'] = str(root)
    previous_cwd = os.getcwd()
    ap = None
    started = time.time()
    try:
        result['root_info'] = prepare_root(root, True)
        os.chdir(root)
        from langbot_plugin.api.entities.builtin.platform.message import MessageChain, Plain

        from langbot.pkg.core import boot
        from langbot.pkg.workflow.entities import MessageContext
        from langbot.pkg.workflow.runtime import WorkflowRuntime

        ap = await boot.make_app(asyncio.get_running_loop())
        result['boot_ok'] = True
        result['boot_elapsed_s'] = round(time.time() - started, 2)
        say(f'BOOT ok in {result["boot_elapsed_s"]}s root={root}')

        execution, model_uuid, model_state = await configure_real_model(ap, say)
        # 第 15 步起入站白名单是权威门禁；本用例走渠道路径，需先把测试发送者加入白名单。
        from langbot.pkg.product.settings.store import ProductSettingsStore

        store = getattr(ap, 'product_settings', None) or ProductSettingsStore(ap)
        await store.write({'inbound_allowlist_json': {'wechat': ['route-user']}})
        service = ap.product_web_chat
        writing = service.writing
        workflow_uuid = await writing.ensure_workflow()
        route_uuid = await service.ensure_route_workflow()
        result['workflow_uuid'] = workflow_uuid
        result['route_workflow_uuid'] = route_uuid
        # 工作区默认模型已设置；先把缺失的角色模型写回写作 Workflow，
        # 子 Workflow 直接读存储图，不经过 Web 的 _graph_for_run。
        await writing._graph_for_run()
        model_state['calls'] = 0
        route_workflow = await ap.workflow_service.get_workflow(await service._request_context(), route_uuid)
        route_nodes = {
            node.get('id'): node for node in (route_workflow or {}).get('graph', {}).get('nodes', [])
        }
        result['route_writing_target'] = (route_nodes.get('writing') or {}).get('config', {}).get('target_uuid')
        result['route_writing_conversation_binding'] = (route_nodes.get('writing') or {}).get('config', {}).get(
            'conversation_id'
        )

        reply_chains: list[MessageChain] = []

        async def reply_sender(chain, quote_origin=False):
            reply_chains.append(chain)
            return None

        parent = WorkflowRuntime(
            execution,
            test=False,
            simulate=False,
            depth=0,
            session_id='route-writing-session',
            user_id='route-user',
            workflow_uuid=route_uuid,
            workflow_name='知识中枢路由（默认）',
        )
        parent.reply_sender = reply_sender
        parent.message = MessageContext(
            message_id='route-writing-message',
            message_content=ROUTE_TEXT,
            sender_id='route-user',
            sender_name='路由测试',
            platform='wechat',
            conversation_id='route-writing-chat',
        )

        async def call(kind, target, text, deliver, conversation_id=''):
            if kind != 'workflow':
                raise ValueError(f'route writing test only supports workflow call, got {kind}')
            collected: list[MessageChain] = []

            async def collect(chain, quote):
                collected.append(chain)

            child = WorkflowRuntime(
                execution,
                test=False,
                simulate=False,
                depth=parent.depth + 1,
                session_id=parent.session_id,
                user_id=parent.user_id,
                run_timeout_seconds=3600,
            )
            child.reply_sender = reply_sender if deliver else collect
            child.message = parent.message.model_copy(update={'message_content': text})
            if conversation_id:
                child.message = child.message.model_copy(update={'conversation_id': conversation_id})
            await ap.workflow_service.execute_workflow(
                execution,
                target,
                trigger_type='workflow',
                message_context=child.message,
                session_id=parent.session_id,
                user_id=parent.user_id,
                runtime=child,
            )
            answers = child.replies if deliver else collected
            return {
                'text': '\n'.join(
                    filter(
                        None,
                        (
                            ''.join(part.text for part in chain.root if isinstance(part, Plain))
                            for chain in answers
                        ),
                    )
                )
            }

        parent.call = call
        kb_before = _kb_file_set()
        route_execution_uuid, _ = await ap.workflow_service.execute_workflow(
            execution,
            route_uuid,
            trigger_type='workflow',
            start='start',
            message_context=parent.message,
            session_id=parent.session_id,
            user_id=parent.user_id,
            runtime=parent,
        )
        kb_after = _kb_file_set()
        route_execution = await ap.workflow_service.get_execution(
            await service._request_context(), route_uuid, route_execution_uuid
        )
        steps = route_execution.get('steps') or []
        result['route_execution'] = {
            'run_id': route_execution_uuid,
            'status': route_execution.get('status'),
            'step_count': len(steps),
            'node_ids': [step.get('node_id') for step in steps],
        }
        conv_uuid = ''
        for step in steps:
            if step.get('node_id') == 'ensure':
                output = step.get('outputs') or {}
                ensure_result = output.get('result') if isinstance(output, dict) else {}
                if isinstance(ensure_result, dict):
                    conv_uuid = str(ensure_result.get('uuid') or '')
        result['conversation_uuid'] = conv_uuid
        result['writing_call_text'] = next(
            (str((step.get('outputs') or {}).get('text') or '') for step in steps if step.get('node_id') == 'writing'),
            '',
        )
        case = _latest_case(ap)
        result['case'] = {
            'case_id': case.get('case_id'),
            'status': case.get('status'),
            'round': case.get('round'),
            'conversation_id': case.get('conversation_id'),
            'materials_count': len(case.get('materials') or []),
            'deliverables': sorted((case.get('deliverables') or {}).keys()),
        }
        files = writing.file_service().list(conversation_id=conv_uuid)
        result['conversation_files'] = [
            {'name': item.get('name'), 'conversation_id': item.get('conversation_id')}
            for item in files
            if not item.get('superseded_by')
        ]
        result['model_calls'] = model_state['calls']
        result['reply_text'] = ''.join(
            str(part.text or '') for chain in reply_chains for part in chain.root if isinstance(part, Plain)
        )
        result['kb_data_root_new_files'] = sorted(kb_after - kb_before)

        checks = {
            'boot_ok': bool(result.get('boot_ok')),
            'route_writing_targets_default_workflow': result.get('route_writing_target') == workflow_uuid,
            'route_writing_has_conversation_binding': result.get('route_writing_conversation_binding')
            == '{{ ensure.result.uuid }}',
            'route_execution_completed': result['route_execution'].get('status') == 'completed',
            'route_has_ensure_and_writing': {'ensure', 'writing'}.issubset(
                set(result['route_execution'].get('node_ids') or [])
            ),
            'product_conversation_created': bool(result.get('conversation_uuid')),
            'case_bound_to_product_conversation': result['case'].get('conversation_id')
            == result.get('conversation_uuid'),
            'case_has_materials': int(result['case'].get('materials_count') or 0) > 0,
            'case_deliverables_present': bool(result['case'].get('deliverables')),
            'artifacts_bound_to_conversation': bool(result.get('conversation_files'))
            and all(
                item.get('conversation_id') == result.get('conversation_uuid')
                for item in result['conversation_files']
            ),
            'real_model_called': int(result.get('model_calls') or 0) >= 5,
            'reply_captured': bool(result.get('reply_text')),
            'kb_data_root_untouched': not result.get('kb_data_root_new_files'),
        }
        result['checks'] = checks
        result['pass'] = all(checks.values())
        return result
    except BaseException as exc:  # noqa: BLE001
        import traceback

        result['error'] = f'{type(exc).__name__}: {exc}'
        result['traceback'] = traceback.format_exc()[-6000:]
        return result
    finally:
        os.chdir(previous_cwd)
        if ap is not None:
            try:
                await ap.shutdown()
            except Exception:  # noqa: BLE001
                pass
        if not args.keep_root:
            shutil.rmtree(root, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root')
    parser.add_argument('--keep-root', action='store_true')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--transcript')
    args = parser.parse_args()

    async def runner():
        return await run(args, lambda message: print(message, flush=True))

    result = asyncio.run(runner())
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.transcript:
        Path(args.transcript).parent.mkdir(parents=True, exist_ok=True)
        Path(args.transcript).write_text(text + '\n', encoding='utf-8')
    if args.json:
        print(text)
    else:
        print('CHECKS ' + json.dumps(result.get('checks', {}), ensure_ascii=False))
        print('MODEL_CALLS ' + str(result.get('model_calls')))
        print('CASE ' + json.dumps(result.get('case', {}), ensure_ascii=False))
        print('ROUTE_EXECUTION ' + json.dumps(result.get('route_execution', {}), ensure_ascii=False))
        if result.get('error'):
            print('ERROR ' + result['error'])
            print(result.get('traceback', ''))
        print('RESULT ' + ('PASS' if result.get('pass') else 'FAIL'))
    raise SystemExit(0 if result.get('pass') else 1)


if __name__ == '__main__':
    main()
