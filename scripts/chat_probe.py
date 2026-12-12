#!/usr/bin/env python3
"""scripts/chat_probe.py — 从命令行打一轮对话，打印事件流。

用途：不打开浏览器也能验证「模型选了哪个工具、工具成功没有、产出了什么文件」。

用法：
    ./venv/bin/python scripts/chat_probe.py "知识库里有多少资料"
    ./venv/bin/python scripts/chat_probe.py --session <id> "再写一份通知"
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
import kb_env  # noqa: E402  配置口径与 env.sh 一致


def stream(base: str, text: str, session_id: str | None = None,
           show_args: bool = False) -> str:
    body = json.dumps({'text': text, 'session_id': session_id or ''}).encode()
    req = urllib.request.Request(
        base.rstrip('/') + '/api/chat/stream', data=body,
        headers={'Content-Type': 'application/json'})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    final_sid = session_id or ''
    texts = []
    with opener.open(req, timeout=1800) as resp:
        buf = b''
        while True:
            chunk = resp.read(1)
            if not chunk:
                break
            buf += chunk
            while b'\n\n' in buf:
                raw, buf = buf.split(b'\n\n', 1)
                line = raw.decode('utf-8', 'replace').strip()
                if not line.startswith('data:'):
                    continue
                try:
                    ev = json.loads(line[5:].strip())
                except json.JSONDecodeError:
                    continue
                t = ev.get('type')
                if t == 'session':
                    final_sid = ev.get('session_id') or final_sid
                elif t == 'text_delta':
                    texts.append(ev.get('text') or '')
                elif t == 'skill':
                    print(f'  ✦ 技能：{ev.get("name")}（{ev.get("id")}，{ev.get("reason")}）')
                elif t == 'progress':
                    print(f'  ⋯ {ev.get("text")}')
                elif t == 'tool_call':
                    args = json.dumps(ev.get('args'), ensure_ascii=False)
                    print(f'  → {ev.get("name")}({args[:160] if show_args else "…"})')
                elif t == 'tool_result':
                    print(f'  ← {ev.get("status")} {ev.get("name")} '
                          f'{(ev.get("preview") or "")[:120]}')
                elif t == 'file':
                    print(f'  📄 {ev.get("path")}')
                elif t == 'usage':
                    print(f'  [tokens {ev.get("prompt_tokens")}+{ev.get("completion_tokens")}]')
                elif t == 'error':
                    print(f'  !! {ev.get("message")}')
                elif t == 'run_end':
                    print(f'  [end {ev.get("status")} steps={ev.get("steps")}]')
    return final_sid, ''.join(texts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('text')
    ap.add_argument('--base', default=kb_env.web_base())
    ap.add_argument('--session', default='')
    ap.add_argument('--args', action='store_true', help='打印完整工具参数')
    a = ap.parse_args()

    sid, reply = stream(a.base, a.text, a.session, a.args)
    print(f'\n[session {sid}]\n')
    print(reply or '(无回复)')


if __name__ == '__main__':
    main()
