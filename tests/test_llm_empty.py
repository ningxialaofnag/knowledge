#!/usr/bin/env python3
"""llm_client：空回复不能被当成成功（Q-121）。

背景（2026-12-12 审计）
    夜里补知识页连续 357 次「补知识页失败 …: 解析失败」，303 份不同的文档。抓一次原始响应
    就看清了：finish_reason=length、completion_tokens=4000、reasoning_tokens=4000，
    content 是空串 —— 推理模型把整份 max_tokens 预算花在思维链上，正文一个字没出。
    旧代码 `return d['choices'][0]['message']['content']` 把这句空串当地回给调用方，
    调用方拿去 json.loads 自然失败，于是同一份文档每夜都要重烧 4000 token 再失败一次。

修法：空 content 不返回；finish_reason=length 时把 max_tokens 翻倍（上限 RAG_LLM_TOKEN_CAP）
再要一次；还是空就抛错，把 finish_reason / reasoning_tokens 带进错误信息。

跑法：./venv/bin/python tests/test_llm_empty.py
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import llm_client  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


class FakeResp:
    def __init__(self, payload):
        self._data = json.dumps(payload).encode()

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def reply(content, finish='stop', reasoning=None):
    usage = {'completion_tokens': 10}
    if reasoning is not None:
        usage['completion_tokens_details'] = {'reasoning_tokens': reasoning}
    return {'choices': [{'message': {'role': 'assistant', 'content': content},
                         'finish_reason': finish}],
            'usage': usage}


def install(seq):
    """按顺序回放 seq 里的响应，记录每次请求里的 max_tokens。"""
    seen = []
    # 每个场景都从「没有预算记忆」开始，否则上一段的翻倍会漏到下一段。
    llm_client._BUDGET_HINT = 0

    def fake_urlopen(req, timeout=None):
        body = json.loads(req.data.decode())
        seen.append(body.get('max_tokens'))
        return FakeResp(seq[len(seen) - 1])

    saved = (llm_client._urlopen, llm_client._provider)
    llm_client._urlopen = fake_urlopen
    llm_client._provider = lambda model=None: {
        'id': 't', 'name': 't', 'type': 'deepseek',
        'baseUrl': 'http://127.0.0.1:1', 'apiKey': 'k', 'model': 'm'}
    return seen, saved


def restore(saved):
    llm_client._urlopen, llm_client._provider = saved


def main():
    print('\n== 正常回复 ==')
    seen, saved = install([reply('你好')])
    try:
        out = llm_client.chat([{'role': 'user', 'content': 'hi'}], max_tokens=1000)
        check('正常回复原样返回', out == '你好', repr(out))
        check('只请求一次', len(seen) == 1, seen)
        check('max_tokens 没被动过', seen == [1000], seen)
    finally:
        restore(saved)

    print('\n== 思维链吃满预算（finish_reason=length, content 空）==')
    seen, saved = install([reply('', 'length', reasoning=4000), reply('{"ok":1}')])
    try:
        out = llm_client.chat([{'role': 'user', 'content': 'x'}],
                              max_tokens=4000, retries=3)
        check('拿到正文而不是空串', out == '{"ok":1}', repr(out))
        check('重试了一次', len(seen) == 2, seen)
        check('第二次 max_tokens 翻倍', seen == [4000, 8000], seen)
    finally:
        restore(saved)

    print('\n== 翻倍也还是空 → 必须报错，且说明原因 ==')
    seen, saved = install([reply('', 'length', reasoning=8000),
                           reply('', 'length', reasoning=16000)])
    try:
        try:
            llm_client.chat([{'role': 'user', 'content': 'x'}], max_tokens=4000, retries=2)
            check('空回复必须抛错', False, '没有抛错')
        except RuntimeError as e:
            msg = str(e)
            check('空回复必须抛错', True)
            check('错误里带 finish_reason', 'length' in msg, msg)
            check('错误里带 reasoning_tokens', 'reasoning_tokens' in msg, msg)
    finally:
        restore(saved)

    print('\n== 上限封顶：不无限翻倍 ==')
    saved = (llm_client._urlopen, llm_client._provider)
    cap = llm_client._TOKEN_CAP
    try:
        llm_client._TOKEN_CAP = 6000
        seen, saved2 = install([reply('', 'length', reasoning=4000)])
        try:
            llm_client.chat([{'role': 'user', 'content': 'x'}], max_tokens=4000, retries=1)
        except RuntimeError:
            pass
        check('翻倍不超过 CAP', all(v <= 6000 for v in seen), seen)
    finally:
        llm_client._TOKEN_CAP = cap
        restore(saved2 if 'saved2' in dir() else saved)

    print('\n== 非 length 的空回复不翻倍（限流/过滤重发同样内容才有意义）==')
    seen, saved = install([reply('', 'content_filter'), reply('', 'content_filter'),
                           reply('', 'content_filter')])
    try:
        try:
            llm_client.chat([{'role': 'user', 'content': 'x'}], max_tokens=4000, retries=2)
        except RuntimeError:
            pass
        check('没有翻倍预算', seen == [4000, 4000], seen)
    finally:
        restore(saved)

    print('\n== 起步预算记忆：翻倍成功过一次，下一次直接按那个预算起步 ==')
    seen, saved = install([reply('', 'length', reasoning=4000), reply('{"ok":1}'),
                           reply('{"ok":2}')])
    try:
        llm_client.chat([{'role': 'user', 'content': 'x'}], max_tokens=4000, retries=3)
        llm_client.chat([{'role': 'user', 'content': 'y'}], max_tokens=4000, retries=3)
        check('第一次仍是 4000→8000（先试小的）', seen[:2] == [4000, 8000], seen)
        check('第二次直接用记住的 8000 起步', seen[2] == 8000, seen)
    finally:
        restore(saved)

    print('\n== 小调用不抬预算（只回 OK 之类不值得 8000）==')
    seen, saved = install([reply('OK')])
    try:
        llm_client._BUDGET_HINT = 8000
        llm_client.chat([{'role': 'user', 'content': 'ping'}], max_tokens=20)
        check('max_tokens=20 的调用保持 20', seen == [20], seen)
    finally:
        llm_client._BUDGET_HINT = 0
        restore(saved)

    print()
    if FAILS:
        print('FAILED %d: %s' % (len(FAILS), FAILS))
        return 1
    print('ALL PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
