#!/usr/bin/env python3
"""tests/test_upload_queue_1212.py — A-20 后台入库尾部窗口的钉子。

A-20：pending_count()==0 之后、finally 清 _q_running 之前，新上传会看到
“正在入库”并返回 coalesced；旧 worker 随即退出，没有新 worker 接手。
这一组用可控的 pending/process 桩在尾部注入文件，验证：
  1. 注入时第二次 trigger_ingest 仍返回 coalesced（复现窗口）；
  2. worker 退出前复查 pending，发现新文件后重新拉起，最终被处理；
  3. 处理结束后 _q_running 归位，不长期占用。

跑法：./venv/bin/python tests/test_upload_queue_1212.py
"""
from __future__ import annotations

import os
import sys
import threading
import time
from unittest.mock import patch

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import upload_handler as uh  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def wait_until(pred, timeout=5.0, step=0.01):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(step)
    return pred()


def main():
    lock = threading.Lock()
    state = {'pending': 1, 'processed': 0, 'tail_done': False}
    tail_injected = threading.Event()
    trigger_go = threading.Event()
    second = {}
    old_running = uh._q_running

    def fake_pending():
        if (threading.current_thread().name == 'inbox-ingest'
                and state['processed'] > 0 and not state['tail_done']):
            # 模拟 worker 检查到 0 之后、finally 清标记之前上传进来的文件。
            with lock:
                state['pending'] = 1
                state['tail_done'] = True
            tail_injected.set()
            trigger_go.wait(3.0)
            return 0
        with lock:
            return state['pending']

    def fake_process():
        with lock:
            n = state['pending']
            if n:
                state['pending'] = 0
                state['processed'] += 1
            return {'moved': n}

    try:
        uh._q_running = False
        with patch.object(uh, 'pending_count', fake_pending), \
                patch.object(uh, 'process_inbox', fake_process), \
                patch.object(uh, 'kick_compile', lambda *a, **k: None), \
                patch.object(uh.os, 'nice', lambda n: None):
            first = uh.trigger_ingest(background=True)
            check('首次启动后台 worker', first.get('queued') is True,
                  str(first))
            check('尾部窗口已出现', tail_injected.wait(5.0),
                  'worker 未走到第二次 pending 检查')
            if tail_injected.is_set():
                second = uh.trigger_ingest(background=True)
                check('窗口内第二次上传返回 coalesced',
                      second.get('coalesced') is True, str(second))
            trigger_go.set()

            wait_until(lambda: state['processed'] >= 2 and state['pending'] == 0,
                       timeout=5.0)
            wait_until(lambda: not uh._q_running, timeout=5.0)
            with lock:
                processed, pending = state['processed'], state['pending']
            check('尾部文件被重新拉起的 worker 处理', processed >= 2,
                  f'processed={processed} pending={pending}')
            check('收件箱不滞留', pending == 0, f'pending={pending}')
            check('处理结束后 _q_running=False', uh._q_running is False,
                  str(uh._q_running))
    finally:
        trigger_go.set()
        uh._q_running = old_running

    print(f'{"ALL PASS" if not FAILS else "FAILED: " + ", ".join(FAILS)}')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
