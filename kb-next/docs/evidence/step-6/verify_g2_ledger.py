#!/usr/bin/env python3
"""第 6 步 G2-6 账本健壮性独立验收：取消 / 重试 / 终态不可回写 / 事件幂等。

只写独立临时根 + ``docs/evidence/step-6/verify_g2_ledger.json``。
使用真实 ``RunLedgerStore`` + 真实 SQLite 表结构（与生产同一套 ORM/Alchemy 表）。

用法：
    .venv/bin/python docs/evidence/step-6/verify_g2_ledger.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import time
import traceback
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
OUT_JSON = Path(__file__).resolve().parent / 'verify_g2_ledger.json'
if str(REPO / 'src') not in sys.path:
    sys.path.insert(0, str(REPO / 'src'))


async def main() -> int:
    import sqlalchemy
    from sqlalchemy.ext.asyncio import create_async_engine

    from langbot.pkg.agent.runner.run_ledger_store import (
        RunLedgerStore,
        TerminalRunTransitionError,
    )
    from langbot.pkg.entity.persistence.agent_run import AgentRun, AgentRunEvent, AgentRuntime
    from langbot.pkg.entity.persistence.base import Base
    from langbot.pkg.entity.persistence.event_log import EventLog
    from langbot.pkg.entity.persistence.execution_lease import ExecutionLeaseScope
    from langbot.pkg.entity.persistence.runner_state import RunnerState
    from langbot.pkg.entity.persistence.transcript import Transcript

    root = Path(tempfile.mkdtemp(prefix='kb-next-step6-ledger-', dir='/tmp'))
    engine = create_async_engine(f'sqlite+aiosqlite:///{root / "g2-ledger.db"}')
    tables = [
        AgentRun.__table__,
        AgentRunEvent.__table__,
        AgentRuntime.__table__,
        Transcript.__table__,
        EventLog.__table__,
        RunnerState.__table__,
        ExecutionLeaseScope.__table__,
    ]
    async with engine.begin() as connection:
        await connection.run_sync(lambda conn: Base.metadata.create_all(conn, tables=tables))

    store = RunLedgerStore(engine)
    result: dict = {'meta': {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'root': str(root)}, 'scenarios': {}}
    workspace = 'ws-ledger-test'

    async def run_count(run_id: str) -> int:
        async with engine.connect() as conn:
            return int(
                (
                    await conn.execute(
                        sqlalchemy.text('select count(*) from agent_run_event where run_id = :run_id'),
                        {'run_id': run_id},
                    )
                ).scalar()
                or 0
            )

    async def event_types(run_id: str) -> list[str]:
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    sqlalchemy.text(
                        'select type from agent_run_event where run_id = :run_id order by sequence'
                    ),
                    {'run_id': run_id},
                )
            ).all()
            return [row[0] for row in rows]

    def check(name: str, condition: bool, **detail) -> None:
        result['scenarios'][name] = {'ok': bool(condition), **detail}

    try:
        # ---- A. 取消：取消后终态不可被“假成功”覆盖 ----
        run_id = 'g2-ledger-cancel-1'
        created = await store.create_run(
            run_id=run_id,
            event_id='evt-cancel-1',
            binding_id='binding-1',
            runner_id='builtin:knowledgehub/LocalAgent/default',
            conversation_id='conv-1',
            workspace_id=workspace,
            bot_id=None,
            status='running',
        )
        check('cancel_created', created['status'] == 'running', status=created['status'])
        cancelled = await store.request_cancel(run_id=run_id, status_reason='user cancelled')
        check(
            'cancel_requested',
            bool(cancelled) and bool(cancelled.get('cancel_requested_at')),
            cancel_requested_at=cancelled.get('cancel_requested_at') if cancelled else None,
        )
        final_cancel = await store.finalize_run(run_id=run_id, status='cancelled', status_reason='cancelled')
        check(
            'cancel_finalized',
            bool(final_cancel) and final_cancel['status'] == 'cancelled' and bool(final_cancel.get('finished_at')),
            status=final_cancel['status'] if final_cancel else None,
        )
        raised = None
        try:
            await store.finalize_run(run_id=run_id, status='completed', status_reason='late fake success')
        except TerminalRunTransitionError as exc:
            raised = f'{type(exc).__name__}: {exc}'
        current = await store.get_run(run_id)
        check(
            'cancel_cannot_be_overwritten_by_completed',
            raised is not None and current['status'] == 'cancelled',
            raised=raised,
            status_after=current['status'],
        )

        # ---- B. 事件幂等：重复 append 不产生重复行 ----
        e1 = await store.append_event(run_id=run_id, sequence=1, event_type='message.completed', data={'text': 'x'})
        e1_again = await store.append_event(
            run_id=run_id, sequence=1, event_type='message.completed', data={'text': 'x'}
        )
        e2 = await store.append_event(run_id=run_id, sequence=2, event_type='run.completed', data={'result': 'cancelled'})
        check(
            'duplicate_append_idempotent',
            e1['sequence'] == e1_again['sequence'] == 1 and e2['sequence'] == 2 and await run_count(run_id) == 2,
            event_count=await run_count(run_id),
        )

        # ---- C. 重试：终端 run 重新排队，事件历史保留，不重复写事件；再次终态仍受保护 ----
        retried = await store.retry_run(run_id=run_id, status_reason='retry after cancel')
        metadata = (retried.get('metadata') or {}) if retried else {}
        check(
            'retry_requeued_preserves_history',
            bool(retried)
            and retried['status'] == 'queued'
            and metadata.get('retry_count') == 1
            and await run_count(run_id) == 2,
            status=retried['status'] if retried else None,
            event_count=await run_count(run_id),
            retry_count=metadata.get('retry_count'),
        )
        after_retry = await store.finalize_run(run_id=run_id, status='completed', status_reason='stop')
        duplicate_completed = await store.append_event(
            run_id=run_id, sequence=2, event_type='run.completed', data={'result': 'cancelled'}
        )
        check(
            'retry_then_complete_no_duplicate_events',
            after_retry['status'] == 'completed'
            and duplicate_completed['sequence'] == 2
            and await run_count(run_id) == 2,
            status=after_retry['status'],
            event_count=await run_count(run_id),
        )
        raised_after_complete = None
        try:
            await store.finalize_run(run_id=run_id, status='cancelled', status_reason='late cancel')
        except TerminalRunTransitionError as exc:
            raised_after_complete = f'{type(exc).__name__}: {exc}'
        current = await store.get_run(run_id)
        check(
            'completed_cannot_be_overwritten_by_cancelled',
            raised_after_complete is not None and current['status'] == 'completed',
            raised=raised_after_complete,
            status_after=current['status'],
        )

        # ---- D. 非终态不能重试（防止把运行中的任务复制/重放） ----
        active_id = 'g2-ledger-active-1'
        await store.create_run(
            run_id=active_id,
            event_id='evt-active-1',
            binding_id='binding-1',
            runner_id='builtin:knowledgehub/LocalAgent/default',
            conversation_id='conv-1',
            workspace_id=workspace,
            status='running',
        )
        retry_active_error = None
        try:
            await store.retry_run(run_id=active_id, status_reason='should fail')
        except ValueError as exc:
            retry_active_error = str(exc)
        check(
            'retry_active_run_rejected',
            retry_active_error is not None and (await store.get_run(active_id))['status'] == 'running',
            error=retry_active_error,
        )

        # ---- E. 取消请求对终态 run 是 no-op ----
        noop = await store.request_cancel(run_id=run_id)
        check('cancel_on_terminal_is_noop', noop is None, result=noop)

        result['pass'] = all(item['ok'] for item in result['scenarios'].values())
    except BaseException as exc:  # noqa: BLE001
        result['fatal'] = f'{type(exc).__name__}: {exc}'
        result['pass'] = False
        traceback.print_exc()
    finally:
        await engine.dispose()

    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    print('PASS', result.get('pass'))
    return 0 if result.get('pass') else 1


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
