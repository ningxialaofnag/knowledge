#!/usr/bin/env python3
"""channels/test_t31.py — T3.1 端到端验收：Python 能投递消息并收到回复。

跑法（服务在跑的前提下）：
    ./venv/bin/python channels/test_t31.py

验的是**真实 HTTP 接口**，不是内存调用，所以通道服务怎么调它，这里就怎么调：
    1. 健康口
    2. 投递 → 立刻拿 run_id（不等结果）
    3. 长轮询拉事件 → 收到 done 与完整回复
    4. 同 msg_id 重投 → 去重，不重复执行
    5. /new 命令 → 立即返回
    6. ack 后 pending 不再包含该 run
    7. 不存在的 run → 404 gone
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request

BASE = 'http://127.0.0.1:8765'
OK = 0
FAIL = 0


def req(path, data=None, method=None, timeout=70):
    url = BASE + path
    body = json.dumps(data, ensure_ascii=False).encode() if data is not None else None
    r = urllib.request.Request(url, data=body,
                               method=method or ('POST' if data is not None else 'GET'),
                               headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode() or '{}')
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw or '{}')
        except json.JSONDecodeError:
            return e.code, {'raw': raw[:300]}


def check(name, cond, detail=''):
    global OK, FAIL
    if cond:
        OK += 1
        print(f'  ok   {name}')
    else:
        FAIL += 1
        print(f'  FAIL {name}' + (f'\n       {detail}' if detail else ''))


def wait_run(run_id, timeout=180, quiet=0.0):
    """按通道服务的做法长轮询，直到 done。返回 (事件总数, 最终 payload)。"""
    since, events = 0, []
    deadline = time.time() + timeout
    while time.time() < deadline:
        st, d = req(f'/api/im/events?run_id={run_id}&since={since}&timeout=20')
        if st != 200:
            return events, d
        events.extend(d.get('events') or [])
        since = d.get('cursor', since)
        if d.get('done'):
            return events, d
        if quiet:
            time.sleep(quiet)
    return events, {'timeout': True}


def main() -> int:
    print('[1] 健康口')
    st, h = req('/api/im/health')
    check('健康口可达', st == 200 and h.get('ok'), str(h)[:200])
    check('工具已注册', h.get('tools', 0) >= 8, f"tools={h.get('tools')}")
    print(f"       渠道 {h.get('channels')}，工具 {h.get('tools')} 个")

    print('[2] 投递 → 拿 run_id（应立刻返回）')
    t0 = time.time()
    st, r = req('/api/im/inbound', {
        'channel': 'console', 'user_id': 't31_verify',
        'text': '用一句话说明你能帮我做什么，不要用工具。',
        'msg_id': f't31_{int(time.time())}',
    })
    dt = time.time() - t0
    check('投递成功', st == 200 and r.get('ok'), str(r)[:300])
    check('毫秒级返回', dt < 3, f'{dt:.2f}s')
    run_id = r.get('run_id')
    print(f"       run_id={run_id} session={r.get('session_id')} 返回耗时 {dt*1000:.0f}ms")

    print('[3] 长轮询拉事件直到完成')
    events, d = wait_run(run_id)
    types = [e.get('type') for e in events]
    check('收到 run_start', 'run_start' in types, str(types[:8]))
    check('收到正文增量', 'text_delta' in types)
    check('收到 run_end 且状态正常', d.get('status') in ('completed', 'max_steps'),
          str(d)[:200])
    reply = d.get('reply') or ''
    check('回复非空', len(reply) > 5, reply[:100])
    print(f'       事件 {len(events)} 条，回复 {len(reply)} 字：{reply[:60]}…')

    print('[4] 同 msg_id 重投 → 去重')
    probe = f't31_dedup_{int(time.time())}'
    payload = {
        'channel': 'console', 'user_id': 't31_verify',
        'text': '再说明一次，一句话就行。',
        'msg_id': probe,
    }
    st3, r3 = req('/api/im/inbound', payload)
    st4, r4 = req('/api/im/inbound', payload)
    check('首次投递返回 run_id', st3 == 200 and r3.get('run_id'), str(r3)[:200])
    check('重复投递被去重', r4.get('dedup') is True and r4.get('run_id') == r3.get('run_id'),
          str(r4)[:200])
    if r3.get('run_id'):
        wait_run(r3['run_id'])

    print('[5] 命令消息立即返回')
    t0 = time.time()
    st, c = req('/api/im/inbound', {
        'channel': 'console', 'user_id': 't31_cmd', 'text': '/help',
        'msg_id': f't31_help_{int(time.time())}',
    })
    check('命令投递成功', st == 200 and c.get('command') is True, str(c)[:200])
    _, dc = wait_run(c.get('run_id'), timeout=20)
    check('命令立即出结果', '知识中枢' in (dc.get('reply') or ''), str(dc)[:200])
    print(f'       命令耗时 {(time.time()-t0)*1000:.0f}ms')

    print('[6] ack 后不再出现在待补发列表')
    since = d.get('cursor', 0)
    st, a = req('/api/im/ack', {'run_id': run_id, 'cursor': since})
    check('ack 成功', st == 200 and a.get('ok'), str(a)[:200])
    st, p = req('/api/im/pending?channel=console')
    ids = [x.get('run_id') for x in (p.get('runs') or [])]
    check('已 ack 的 run 不在 pending', run_id not in ids, f'{ids[:5]}')

    print('[7] 不存在的 run')
    st, g = req('/api/im/events?run_id=run_nope_xxx&since=0&timeout=0')
    check('返回 404 gone', st == 404 and g.get('gone'), str(g)[:200])

    print()
    print(f'结果：{OK} 通过，{FAIL} 失败')
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
