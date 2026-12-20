#!/usr/bin/env python3
"""V5 固定入口：默认写作 Workflow 真实链路冒烟（手册 16.1）。

真实 LangBot boot + 内置 Runner + 真实 DeepSeek 模型 + 默认写作 Workflow：
prepare → draft → selfcheck → 初审 → 详审 → 终审 → pack → reply。

用法：
    uv run python tools/smoke_writing.py --profile notice --expect pass
    uv run python tools/smoke_writing.py --profile notice --expect fail

``--expect fail`` 会在临时 ``builtin`` 副本里把当前 profile 的篇幅门槛调到
100000 字，强制走「终审不通过 → 修订一轮 → 复终审仍不通过 → 未通过报告」；
不改仓库里的 profile/提示词。真实数据根与生产目录都不动。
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

from smoke_native_agent import (  # noqa: E402
    LEGACY_MODELS,
    LEGACY_SECRET,
    prepare_root,
)

NOTICE_TEXT = (
    '写一份关于2026年冬季安全生产培训的通知，依据所给材料，不要编造。'
    '按公文格式写主送机关「各生产单位：」和落款「安全环保部」、成文日期「2026年12月19日」；'
    '通知缘由、有关事项、工作要求、联系方式四节齐全。'
    '有关事项按「培训时间地点、参训人员、名单报送、培训后隐患排查、培训内容」五个主题逐条写，'
    '每条只写一个主题，不要合并或拆分；参训人员一条只写「各生产单位安全员、班组长」；'
    '通知缘由写「根据年度培训计划和《2026年冬季安全生产培训安排》（安全环保部会议材料）」，不要编造文号。'
    '工作要求直接写明报送对象（安全环保部）、两个时限（2026年12月20日前、2026年12月29日前）和'
    '报送方式（报名邮箱safe@example.com），不要只写「按上述」或回指条款。'
)
NOTICE_MATERIAL = [
    {
        'title': '2026年冬季安全生产培训安排',
        'source': '安全环保部会议材料',
        'text': (
            '为做好2026年冬季安全生产工作，依据《2026年冬季安全生产培训安排》（安全环保部会议材料）'
            '和年度培训计划，举办本次冬季安全生产培训。\n'
            '主送：各生产单位。发文单位：安全环保部。成文日期：2026年12月19日。\n'
            '有关事项：'
            '一、培训时间地点：2026年12月22日（星期二）上午9:00，办公楼三楼会议室；'
            '责任单位：安全环保部；责任人：李主任。'
            '二、参训人员：各生产单位安全员、班组长；责任单位：各生产单位；责任人：各单位安全员。'
            '三、名单报送：各生产单位于2026年12月20日前，将参训人员名单发送至报名邮箱'
            'safe@example.com；责任单位：各生产单位；责任人：各单位安全员；时间：2026年12月20日前。'
            '四、培训后隐患排查：培训结束后一周内（即2026年12月29日前），各单位组织一次现场隐患排查，'
            '并将整改台账发送至报名邮箱safe@example.com；责任单位：各生产单位；责任人：各单位安全员；'
            '时间：2026年12月29日前。'
            '五、培训内容：冬季防火、用电安全、有限空间作业和高处作业风险辨识；'
            '责任单位：安全环保部；责任人：李主任。\n'
            '工作要求：一、参训人员名单和整改台账按上述时间报送至安全环保部，'
            '报送方式为报名邮箱safe@example.com。二、培训期间遵守会场纪律。'
            '联系方式：联系人：张工；联系电话：020-12345678；报名邮箱：safe@example.com。'
        ),
    }
]


def sse_events(body: str) -> list[dict]:
    events: list[dict] = []
    for line in body.splitlines():
        if not line.startswith('data: '):
            continue
        try:
            value = json.loads(line[6:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            events.append(value)
    return events


def joined(events: list[dict], event_type: str) -> str:
    return ''.join(str(event.get('text') or '') for event in events if event.get('type') == event_type)


async def configure_real_model(ap, say):
    """Create a DeepSeek provider/model only in the temporary root; never print the key."""
    from langbot.pkg.api.context import ExecutionContext
    from langbot.pkg.utils import constants
    from native_probe.deepseek_model import load_legacy_deepseek

    binding = await ap.workspace_service.get_local_execution_binding()
    execution = ExecutionContext(
        instance_uuid=constants.instance_id,
        workspace_uuid=binding.workspace_uuid,
        placement_generation=binding.placement_generation,
    )
    base_url, model_name, api_key = load_legacy_deepseek(str(LEGACY_MODELS), str(LEGACY_SECRET))
    provider_uuid = await ap.provider_service.create_provider(
        execution,
        {
            'name': 'knowledgehub-v5-smoke-deepseek',
            'requester': 'deepseek-chat-completions',
            'base_url': base_url,
            'api_keys': [api_key],
        },
    )
    model_uuid = await ap.llm_model_service.create_llm_model(
        execution,
        {
            'name': model_name,
            'provider_uuid': provider_uuid,
            'abilities': ['func_call', 'reasoning'],
            'extra_args': {},
        },
        auto_set_to_default_pipeline=False,
    )
    runtime_model = await ap.model_mgr.get_model_by_uuid(execution, model_uuid)
    provider = runtime_model.provider
    original = provider.invoke_llm
    state = {'calls': 0}

    async def counted(*args, **kwargs):
        state['calls'] += 1
        return await original(*args, **kwargs)

    provider.invoke_llm = counted
    await ap.llm_model_service.set_starred_model(execution, model_uuid)
    say(f'MODEL {model_name} provider={provider_uuid} model={model_uuid}')
    return execution, model_uuid, state


def _latest_case(ap) -> dict:
    root = Path(os.environ['LANGBOT_DATA_ROOT']) / 'writing' / 'cases'
    files = sorted(root.glob('*.json'), key=lambda path: path.stat().st_mtime, reverse=True)
    if not files:
        raise RuntimeError('没有找到任何写作 case')
    return json.loads(files[0].read_text(encoding='utf-8'))


def _kb_file_set() -> set[str]:
    root = Path(os.environ['KB_DATA_DIR'])
    return {str(path) for path in root.rglob('*') if path.is_file()}


async def run_once(args, say) -> dict:
    result: dict = {
        'time': time.strftime('%Y-%m-%d %H:%M:%S'),
        'pid': os.getpid(),
        'expect': args.expect,
        'profile': args.profile,
        'pass': False,
        'checks': {},
    }
    root = (
        Path(args.root).resolve()
        if args.root
        else Path(tempfile.mkdtemp(prefix=f'kb-next-v5-{args.expect}-', dir='/tmp'))
    )
    root.mkdir(parents=True, exist_ok=True)
    result['root'] = str(root)
    previous_cwd = os.getcwd()
    ap = None
    started = time.time()
    try:
        result['root_info'] = prepare_root(root, True)
        os.chdir(root)
        from langbot.pkg.core import boot

        loop = asyncio.get_running_loop()
        ap = await boot.make_app(loop)
        result['boot_ok'] = True
        result['boot_elapsed_s'] = round(time.time() - started, 2)
        say(f'BOOT ok in {result["boot_elapsed_s"]}s root={root}')

        execution, model_uuid, model_state = await configure_real_model(ap, say)
        service = ap.product_web_chat
        writing = service.writing
        workflow_uuid = await writing.ensure_workflow()
        result['workflow_uuid'] = workflow_uuid
        model_state['calls'] = 0

        if args.expect == 'fail':
            # 只在临时 builtin 副本里把篇幅门槛调到不可能达到，强制真实失败路径。
            temp_builtin = root / 'builtin-fail'
            shutil.copytree(REPO_ROOT / 'builtin', temp_builtin, dirs_exist_ok=True)
            profile_path = temp_builtin / 'writing_profiles' / f'{args.profile}.json'
            profile = json.loads(profile_path.read_text(encoding='utf-8'))
            profile['min_chars'] = 100000
            profile['max_rounds'] = 2
            profile_path.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding='utf-8')
            os.environ['KB_BUILTIN_DIR'] = str(temp_builtin)
            result['forced_failure'] = 'profile min_chars=100000 in temporary builtin copy'

        roles = await writing.list_roles()
        result['roles'] = [
            {
                'role': role['role'],
                'label': role['label'],
                'model_uuid': role['model_uuid'],
                'tools': role['tools'],
                'timeout_seconds': role['timeout_seconds'],
            }
            for role in roles
        ]
        stored = await ap.workflow_service.get_workflow(await service._request_context(), workflow_uuid)
        graph = (stored or {}).get('graph') or {}
        result['workflow_marker'] = 'writing=v1' in str((stored or {}).get('description') or '')
        result['workflow_nodes'] = len(graph.get('nodes') or [])
        result['workflow_node_types'] = sorted({node.get('type') for node in graph.get('nodes') or []})
        result['agent_nodes_use_collect'] = all(
            (node.get('config') or {}).get('deliver') == 'collect'
            and (node.get('config') or {}).get('use_history') is False
            for node in graph.get('nodes') or []
            if node.get('type') == 'agent'
        )
        result['no_mcp_or_knowledge_nodes'] = not any(
            node.get('type') in ('knowledge', 'tool')
            or ((node.get('config') or {}).get('source') == 'mcp')
            for node in graph.get('nodes') or []
        )

        # 角色配置接口：改一处、读回、恢复。
        draft_role = next(role for role in roles if role['role'] == 'draft')
        original = draft_role['instructions']
        await writing.update_role('draft', instructions=original + '\n（第 8 步角色接口自检）')
        changed_roles = await writing.list_roles()
        result['role_interface_visible'] = next(
            role['instructions'] for role in changed_roles if role['role'] == 'draft'
        ).endswith('（第 8 步角色接口自检）')
        await writing.update_role('draft', instructions=original)

        client = ap.http_ctrl.quart_app.test_client()
        kb_before = _kb_file_set()
        response = await client.post(
            '/api/chat/stream',
            json={
                'text': NOTICE_TEXT,
                'profile': args.profile,
                'materials': NOTICE_MATERIAL,
                'retrieval': False,
            },
        )
        body = (await response.get_data()).decode('utf-8')
        kb_after = _kb_file_set()
        events = sse_events(body)
        result['http_status'] = response.status_code
        result['sse_event_types'] = sorted({str(event.get('type')) for event in events})
        result['run_end'] = next((event for event in reversed(events) if event.get('type') == 'run_end'), {})
        result['errors'] = [event for event in events if event.get('type') == 'error']
        result['role_progress_roles'] = [
            str(event.get('role'))
            for event in events
            if event.get('type') == 'role_progress' and event.get('state') == 'started'
        ]
        result['file_events'] = [event for event in events if event.get('type') == 'file']
        result['final_text'] = joined(events, 'text')
        result['session_id'] = next(
            (str(event.get('session_id') or '') for event in events if event.get('type') == 'session'), ''
        )
        history = await client.get(f'/api/chat/history?session_id={result["session_id"]}')
        history_data = await history.get_json()
        result['transcript_roles'] = [item.get('role') for item in history_data.get('messages') or []]
        result['transcript_messages'] = [
            {'role': item.get('role'), 'content': (item.get('content') or '')[:300]}
            for item in history_data.get('messages') or []
        ]

        case = _latest_case(ap)
        pack_record = case.get('pack_record') or {}
        result['case'] = {
            'case_id': case.get('case_id'),
            'status': case.get('status'),
            'round': case.get('round'),
            'profile_id': case.get('profile_id'),
            'materials_count': len(case.get('materials') or []),
            'skills': case.get('skills') or [],
            'skill_injection': case.get('skill_injection') or {},
            'final': (case.get('finals') or {}).get(str(case.get('round') or 1)) or {},
            'deliverables': case.get('deliverables') or {},
            'doc_title': pack_record.get('title'),
            'doc_style': pack_record.get('doc_style'),
            'doc_recipient': pack_record.get('doc_recipient'),
            'doc_author': pack_record.get('doc_author'),
            'doc_date': pack_record.get('doc_date'),
            'format_audit': pack_record.get('format_audit'),
        }
        result['deliverable_names'] = [
            item.get('name') for item in (case.get('deliverables') or {}).values() if isinstance(item, dict)
        ]
        result['model_calls'] = model_state['calls']
        result['model_calls_same_pid'] = model_state['calls'] > 0
        result['kb_data_root_new_files'] = sorted(kb_after - kb_before)
        roles_after = await writing.list_roles()
        result['roles_after_model'] = [
            {'role': role['role'], 'model_uuid': role['model_uuid']} for role in roles_after
        ]

        run_id = str(result['run_end'].get('run_id') or '')
        execution_record = {}
        if run_id:
            execution_record = await ap.workflow_service.get_execution(
                await service._request_context(), workflow_uuid, run_id
            )
        steps = execution_record.get('steps') or []
        result['execution'] = {
            'run_id': run_id,
            'status': execution_record.get('status'),
            'step_count': len(steps),
            'node_ids': [step.get('node_id') for step in steps],
            'step_types': sorted({step.get('node_type') for step in steps}),
            'all_steps_have_times': all(step.get('started_at') and step.get('finished_at') for step in steps),
            'draft_has_output': any(
                step.get('node_id') == 'draft' and (step.get('outputs') or {}).get('text') for step in steps
            ),
        }

        checks = {
            'boot_ok': bool(result.get('boot_ok')),
            'workflow_created': bool(workflow_uuid),
            'workflow_marker': result.get('workflow_marker') is True,
            'five_role_agents': sorted(result.get('role_progress_roles', []))
            and {'draft', 'initial', 'detailed', 'final'}.issubset(set(result['role_progress_roles'])),
            'roles_interface_five': [role['role'] for role in roles]
            == ['draft', 'initial', 'detailed', 'final', 'revise'],
            'roles_interface_update_readback': result.get('role_interface_visible') is True,
            'agent_nodes_collect_no_history': result.get('agent_nodes_use_collect') is True,
            'no_mcp_or_knowledge_nodes': result.get('no_mcp_or_knowledge_nodes') is True,
            'http_ok': result.get('http_status') == 200,
            'has_session_event': bool(result.get('session_id')),
            'has_role_progress': 'role_progress' in result.get('sse_event_types', []),
            'has_file_event': bool(result.get('file_events')),
            'has_text_event': bool(result.get('final_text')),
            'has_run_end': bool(result.get('run_end')),
            'run_end_completed': (result.get('run_end') or {}).get('status') == 'completed',
            'no_error_events': not result.get('errors'),
            'transcript_exactly_user_assistant': result.get('transcript_roles') == ['user', 'assistant'],
            # 起草/初审/详审/终审 4 次角色调用 + 自检模型补检 1 次；
            # 第一轮进入修订后会达到 10 次。
            'real_model_called': int(result.get('model_calls') or 0) >= 5,
            'kb_data_root_untouched': not result.get('kb_data_root_new_files'),
            'role_models_injected': all(
                role.get('model_uuid') == model_uuid for role in result.get('roles_after_model', [])
            )
            and len(result.get('roles_after_model', [])) == 5,
            'execution_recorded': int((result.get('execution') or {}).get('step_count') or 0) >= 10,
            'execution_status_completed': (result.get('execution') or {}).get('status') == 'completed',
            'execution_steps_have_times': (result.get('execution') or {}).get('all_steps_have_times') is True,
            'execution_has_draft_output': (result.get('execution') or {}).get('draft_has_output') is True,
        }
        if args.expect == 'pass':
            checks.update(
                {
                    'case_delivered': result['case']['status'] == 'delivered',
                    'final_all_pass': result['case']['final'].get('all_pass') is True,
                    'five_deliverables': len(result['deliverable_names']) == 5,
                    'deliverable_docx': any(name.endswith('.docx') for name in result['deliverable_names']),
                    'deliverable_xlsx': any(name.endswith('.xlsx') for name in result['deliverable_names']),
                    'deliverable_history': any('修订历史' in name for name in result['deliverable_names']),
                    'summary_not_failed': '通过' in result.get('final_text', '')
                    and '未通过' not in result.get('final_text', ''),
                    'docx_gongwen_style': result['case'].get('doc_style') == 'gongwen',
                    'docx_format_audit': (result['case'].get('format_audit') or {}).get('pass') is True,
                    'docx_formal_title': bool(result['case'].get('doc_recipient'))
                    and bool(result['case'].get('doc_author'))
                    and bool(result['case'].get('doc_date')),
                }
            )
        else:
            checks.update(
                {
                    'case_not_passed': result['case']['status'] == 'not_passed',
                    'final_all_pass_false': result['case']['final'].get('all_pass') is False,
                    'revise_stage_ran': 'revise' in result.get('role_progress_roles', []),
                    'second_round_final_ran': 'gate_final2' in ((result.get('execution') or {}).get('node_ids') or []),
                    'pack_fail_ran': 'pack_fail' in ((result.get('execution') or {}).get('node_ids') or []),
                    'notice_deliverable': any('未通过说明' in name for name in result['deliverable_names']),
                    'failed_draft_deliverable': any('未通过稿' in name for name in result['deliverable_names']),
                    'summary_states_not_passed': '未通过' in result.get('final_text', '')
                    and '已通过' not in result.get('final_text', ''),
                }
            )
        result['checks'] = checks
        result['pass'] = all(checks.values())
        return result
    except BaseException as exc:  # noqa: BLE001
        import traceback

        result['error'] = f'{type(exc).__name__}: {exc}'
        result['traceback'] = traceback.format_exc()[-5000:]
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
    parser.add_argument('--profile', default='notice')
    parser.add_argument('--expect', choices=('pass', 'fail'), default='pass')
    parser.add_argument('--root')
    parser.add_argument('--keep-root', action='store_true')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--transcript')
    args = parser.parse_args()

    async def runner():
        return await run_once(args, lambda message: print(message, flush=True))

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
        print('EXECUTION ' + json.dumps(result.get('execution', {}), ensure_ascii=False))
        if result.get('error'):
            print('ERROR ' + result['error'])
            print(result.get('traceback', ''))
        print('RESULT ' + ('PASS' if result.get('pass') else 'FAIL'))
    raise SystemExit(0 if result.get('pass') else 1)


if __name__ == '__main__':
    main()
