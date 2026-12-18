#!/usr/bin/env python3
"""tests/test_web_smoke.py — 网页对话端的接口冒烟测试。

为什么单独一个：`/agent` 是用户每天打开的那个页面，但它的后端路由
（会话、历史、配额、上传、下载、流式）以前没有任何自动化测试，
改一行模板或路由就可能把「附件上传」或「下载文件」弄坏而没人知道。
这个脚本 1 秒内跑完，覆盖所有非模型的接口；加 `--with-model` 再验一次 SSE 流式。

前置：知识中枢在 8765 上跑着。
跑法：
    ./venv/bin/python tests/test_web_smoke.py
    ./venv/bin/python tests/test_web_smoke.py --with-model
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765')
OK = 0
FAIL = 0


def check(name, cond, detail=''):
    global OK, FAIL
    if cond:
        OK += 1
        print(f'  ok   {name}')
    else:
        FAIL += 1
        print(f'  FAIL {name}' + (f'\n       {detail}' if detail else ''))


def call(path, method='GET', body=None, raw=None, ctype=None, timeout=30):
    data, headers = None, {}
    if raw is not None:
        data, headers['Content-Type'] = raw, ctype or 'application/octet-stream'
    elif body is not None:
        data, headers['Content-Type'] = json.dumps(body).encode(), 'application/json'
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(), round((time.time() - t0) * 1000)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), round((time.time() - t0) * 1000)
    except Exception as e:                      # noqa: BLE001
        return 0, str(e).encode(), round((time.time() - t0) * 1000)


def jload(raw):
    try:
        return json.loads(raw or b'{}')
    except ValueError:
        return {}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    with_model = '--with-model' in argv

    print('[0] 服务在')
    st, body, ms = call('/api/chat/quota')
    if st != 200:
        print(f'  服务没起来（GET /api/chat/quota → {st}），先 ./restart_app.sh')
        return 2
    check('配额接口可用', st == 200, str(st))

    print('[1] 页面本身')
    # P2-T2：/agent 现在是主站统一外壳里的智能写作（iframe 承载 /agent?embed=1）。
    st, body, ms = call('/agent')
    html = body.decode('utf-8', 'replace')
    check('/agent 打开主站统一外壳 200', st == 200, str(st))
    check('/agent 落到智能写作视图', 'id="agentFrame"' in html and 'id="v-agent"' in html)
    st, body, ms = call('/agent?embed=1')
    agent = body.decode('utf-8', 'replace')
    check('/agent?embed=1 内容页 200', st == 200, str(st))
    check('内容页有输入框', 'id="input"' in agent)
    check('内容页有发送按钮', 'id="sendBtn"' in agent)
    check('内容页有附件入口', 'id="fileInput"' in agent)
    check('内容页没引用外网资源（离线可用）', 'http://' not in agent.split('</style>')[0], '')

    print('[2] 会话：建 / 列 / 历史')
    st, body, ms = call('/api/chat/session', 'POST', {'title': f'冒烟测试 {int(time.time())}'})
    d = jload(body)
    check('建会话 200', st == 200, f'{st} {body[:120]}')
    sid = (d.get('session') or {}).get('id') or d.get('session_id') or ''
    check('返回了 session id', bool(sid), str(d)[:160])

    st, body, ms = call('/api/chat/sessions')
    d = jload(body)
    sessions = d.get('sessions') or []
    check('会话列表 200', st == 200, str(st))
    check('列表里有刚建的会话', any(s.get('id') == sid for s in sessions), f'{len(sessions)} 个会话')
    check('列表项带标题', all('title' in s for s in sessions[:5]) if sessions else False)

    st, body, ms = call(f'/api/chat/history?session_id={urllib.parse.quote(sid)}')
    check('历史 200', st == 200, f'{st} {body[:100]}')
    st, body, ms = call('/api/chat/history')
    check('缺 session_id 时 400（不是 500）', st == 400, str(st))

    print('[3] 配额字段')
    st, body, ms = call('/api/chat/quota')
    d = jload(body)
    limits = d.get('limits') or {}
    check('有 limits.attach_mb', 'attach_mb' in limits, str(limits))
    check('有 limits.sessions', 'sessions' in limits, str(limits))
    check('有 over 对象', 'over' in d, str(d)[:120])

    print('[4] 附件上传')
    boundary = f'----smoke{int(time.time())}'
    payload = (f'--{boundary}\r\n'
               'Content-Disposition: form-data; name="file"; filename="冒烟测试.txt"\r\n'
               'Content-Type: text/plain\r\n\r\n'
               '这是冒烟测试的内容 hello\r\n'
               f'--{boundary}--\r\n').encode()
    st, body, ms = call('/api/chat/upload', 'POST', raw=payload,
                        ctype=f'multipart/form-data; boundary={boundary}')
    d = jload(body)
    att = d.get('attachment') or {}
    check('上传 200', st == 200, f'{st} {body[:160]}')
    check('返回附件路径', bool(att.get('path')), str(att)[:160])
    check('落盘目录正确', 'attachments' in str(att.get('path', '')) or 'im_inbox' in str(att.get('path', '')),
          str(att.get('path')))
    check('文件真的存在', bool(att.get('path')) and os.path.isfile(att['path']), str(att.get('path')))
    if att.get('path') and os.path.isfile(att['path']):
        os.unlink(att['path'])

    print('[5] 下载路由（含越界）')
    probe = os.path.join(ROOT, 'exports', '.smoke_probe.txt')
    with open(probe, 'w') as f:
        f.write('smoke')
    st, body, ms = call('/api/chat/file?path=' + urllib.parse.quote(os.path.abspath(probe)))
    check('下载导出目录里的文件 200', st == 200 and body == b'smoke', f'{st} {body[:40]}')
    os.unlink(probe)
    st, body, ms = call('/api/chat/file?path=' + urllib.parse.quote('/etc/passwd'))
    check('越界路径 403', st == 403, f'{st} {body[:80]}')
    st, body, ms = call('/api/chat/file?path=' + urllib.parse.quote(os.path.join(ROOT, 'exports/nope.txt')))
    check('不存在的文件 404', st == 404, str(st))

    print('[6] IM 接口（网页和手机共用）')
    st, body, ms = call('/api/im/health')
    d = jload(body)
    check('IM 健康口 200', st == 200, str(st))
    check('health.ok', d.get('ok') is True, str(d)[:120])
    check('列出渠道', isinstance(d.get('channels'), list), str(d.get('channels')))
    st, body, ms = call('/api/im/pending?channel=web&limit=1')
    check('pending 200', st == 200, str(st))

    if with_model:
        print('[7] 流式对话（真模型，会花一点额度）')
        body = {'session_id': sid, 'text': '用一句话说你好，不要用工具', 'stream': True}
        req = urllib.request.Request(BASE + '/api/chat/stream',
                                     data=json.dumps(body).encode(),
                                     headers={'Content-Type': 'application/json'}, method='POST')
        head = b''
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                head = r.read(2000)
            st = 200
        except urllib.error.HTTPError as e:
            st = e.code
            head = e.read()[:400]
        text = head.decode('utf-8', 'replace')
        check('SSE 200', st == 200, f'{st} {text[:120]}')
        check('流里有 run_start', '"run_start"' in text or 'run_start' in text, text[:160])
        check('流里有文本增量', 'text_delta' in text or '"text"' in text, text[:160])

    print(f'\n{OK} 通过 / {FAIL} 失败')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
