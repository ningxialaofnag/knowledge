#!/usr/bin/env python3
"""端到端压测：把一份真实采购需求丢给「对话框」，看它交不交得出完整招标文件。

走的是线上同一条链路：POST /api/chat/stream（SSE）→ agent/runtime.py →
工具调用（kb_search / doc_long_write / doc_check）→ delivery.enforce 验收。

用法：python tests/e2e_tender.py [brief文件] [--timeout 900]
"""
from __future__ import annotations

import json
import os
import sys
import time

import requests

BASE = os.environ.get('KB_WEB', 'http://127.0.0.1:8765')
HERE = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    brief_path = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith('-') \
        else os.path.join(HERE, 'fixtures', 'tender_brief.md')
    timeout = 900
    if '--timeout' in sys.argv:
        timeout = int(sys.argv[sys.argv.index('--timeout') + 1])
    with open(brief_path, encoding='utf-8') as f:
        text = f.read()

    print(f'== 发送需求 {len(text)} 字 ==', flush=True)
    t0 = time.time()
    tools: list[str] = []
    files: list[str] = []
    answer: list[str] = []
    verdict = None
    try:
        r = requests.post(f'{BASE}/api/chat/stream', json={'text': text},
                          stream=True, timeout=(10, timeout),
                          proxies={'http': None, 'https': None})
        r.raise_for_status()
        for raw in r.iter_lines(decode_unicode=True):
            if not raw or not raw.startswith('data:'):
                continue
            payload = raw[5:].strip()
            if payload == '[DONE]':
                break
            try:
                ev = json.loads(payload)
            except ValueError:
                continue
            t = ev.get('type')
            el = time.time() - t0
            if t == 'tool_call':
                tools.append(ev.get('name') or '')
                print(f'  [{el:6.1f}s] 调用 {ev.get("name")} '
                      f'{str(ev.get("args"))[:80]}', flush=True)
            elif t == 'tool_result':
                print(f'  [{el:6.1f}s]    → {ev.get("status")} '
                      f'{str(ev.get("preview"))[:120]}', flush=True)
            elif t == 'text_delta':
                answer.append(ev.get('text') or '')
            elif t == 'file':
                files.append(ev.get('path') or '')
                print(f'  [{el:6.1f}s] 交付文件 {ev.get("name")} '
                      f'({ev.get("kind")}) {os.path.getsize(ev.get("path") or "") // 1024 if ev.get("path") and os.path.isfile(ev.get("path")) else "?"}KB', flush=True)
            elif t == 'delivery':
                verdict = ev
                print(f'  [{el:6.1f}s] 验收：{json.dumps(ev, ensure_ascii=False)[:400]}',
                      flush=True)
            elif t == 'run_end':
                print(f'  [{el:6.1f}s] 结束 {ev.get("status")} {ev.get("reason")}', flush=True)
            elif t == 'error':
                print(f'  [{el:6.1f}s] 错误 {ev.get("message")}', flush=True)
    except Exception as e:  # noqa: BLE001
        print('请求失败：', type(e).__name__, e)
        return 1

    elapsed = time.time() - t0
    print(f'\n== 用时 {elapsed:.0f}s，工具 {len(tools)} 次：{tools} ==')
    print('== 交付文件 ==')
    for f in files:
        print('  ', f)
    print('== 交付说明 ==')
    print(''.join(answer)[-1200:])
    if verdict:
        print('\n== 验收 verdict ==')
        print(json.dumps(verdict, ensure_ascii=False, indent=2)[:1500])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
