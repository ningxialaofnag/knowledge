#!/usr/bin/env python3
"""智能体的离线自检：不依赖 pytest，不碰生产库，不调用模型。

跑法：
    ./venv/bin/python scripts/selftest_agent.py

覆盖：会话存储、上下文预算、工具注册与校验、文档读写、事件契约。
真实模型调用（工具循环）不在这里，见 scripts/selftest_llm.py。
"""
import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.chdir(BASE)

PASS, FAIL = [], []


def check(name, fn):
    try:
        fn()
        PASS.append(name)
        print(f'  ✅ {name}')
    except Exception as e:
        FAIL.append((name, e))
        print(f'  ❌ {name}: {type(e).__name__}: {e}')


def t_session():
    import agent.session as S
    tmp = tempfile.mkdtemp()
    try:
        S.reset_for_tests(os.path.join(tmp, 'a.db'))
        sid = S.create_session('web', 'local', 'T')
        assert S.get_session(sid)['title'] == 'T'
        s1 = S.append_message(sid, 'user', '你好')
        s2 = S.append_message(sid, 'assistant', '你好，请说')
        assert (s1, s2) == (1, 2), (s1, s2)
        msgs = S.get_messages(sid)
        assert len(msgs) == 2 and msgs[0]['role'] == 'user'
        assert S.find_session('web', 'local')['id'] == sid
    finally:
        S.reset_for_tests(os.path.join(tmp, 'b.db'))
        shutil.rmtree(tmp, ignore_errors=True)


def t_window_budget():
    import config
    import agent.session as S
    tmp = tempfile.mkdtemp()
    try:
        S.reset_for_tests(os.path.join(tmp, 'a.db'))
        sid = S.create_session()
        for i in range(300):
            S.append_message(sid, 'user' if i % 2 == 0 else 'assistant',
                             f'第{i}条，' + '内容' * 60)
        ctx = S.build_context(sid, system_prompt='sys')
        total = sum(S.estimate_tokens(m.get('content') or '') for m in ctx)
        assert total <= config.AGENT_CONTEXT_TOKENS * 1.2, f'窗口超预算: {total}'
        assert ctx[0]['role'] == 'system'
        # 不能以孤儿 tool 消息开头
        assert all(m.get('role') != 'tool' for m in ctx[:1])
    finally:
        S.reset_for_tests(os.path.join(tmp, 'b.db'))
        shutil.rmtree(tmp, ignore_errors=True)


def t_tool_pairing():
    """截断后不应留下没有 tool_call_id 对应关系的工具消息。"""
    import agent.session as S
    tmp = tempfile.mkdtemp()
    try:
        S.reset_for_tests(os.path.join(tmp, 'a.db'))
        sid = S.create_session()
        for i in range(30):
            S.append_message(sid, 'user', f'问{i}')
            S.append_message(sid, 'assistant', '', tool_calls=[
                {'id': f'c{i}', 'type': 'function',
                 'function': {'name': 'doc_read', 'arguments': '{}'}}])
            S.append_message(sid, 'tool', '结果' * 100, tool_call_id=f'c{i}')
            S.append_message(sid, 'assistant', f'答{i}')
        ctx = S.build_context(sid, system_prompt='sys', budget_tokens=3000)
        assert ctx[0]['role'] == 'system'
        assert ctx[1]['role'] != 'tool', '窗口开头是孤儿 tool 消息'
        call_ids = set()
        for m in ctx:
            for tc in (m.get('tool_calls') or []):
                call_ids.add(tc.get('id'))
        for m in ctx:
            if m.get('role') == 'tool':
                assert m.get('tool_call_id') in call_ids, '工具结果找不到对应的调用'
    finally:
        S.reset_for_tests(os.path.join(tmp, 'b.db'))
        shutil.rmtree(tmp, ignore_errors=True)


def t_registry():
    from tools.registry import ToolRegistry, ToolSpec, PERM_DANGER, ToolError

    reg = ToolRegistry()

    def add(a, b=2):
        return a + b

    reg.register(ToolSpec(name='add_t', description='加', parameters={
        'type': 'object',
        'properties': {'a': {'type': 'integer'}, 'b': {'type': 'integer', 'default': 2}},
        'required': ['a']}, fn=add))
    assert reg.invoke('add_t', {'a': '3'}).content == '5'
    assert reg.invoke('add_t', {}).status == 'error'
    assert reg.invoke('add_t', {'a': 1, 'zzz': 1}).status == 'error'
    assert reg.invoke('nope', {}).status == 'error'

    reg.register(ToolSpec(name='d_t', description='危险',
                          parameters={'type': 'object', 'properties': {}},
                          fn=lambda: 'x', permission=PERM_DANGER))
    assert reg.invoke('d_t', {}).status == 'needs_approval'
    assert reg.invoke('d_t', {}, confirm=True).status == 'ok'

    schemas = reg.schemas()
    assert len(schemas) == 2 and schemas[0]['type'] == 'function'


def t_doc_roundtrip():
    from tools.registry import registry, load_builtin_tools
    load_builtin_tools()
    r = registry.invoke('doc_write', {
        'title': '自检文档', 'sections': [
            {'heading': '一、背景', 'level': 1, 'paragraphs': ['这是自检生成的正文。']}],
        'author': '自检'})
    assert r.status == 'ok', r.error
    path = None
    for line in r.content.splitlines():
        if line.startswith('已生成 Word 文档：'):
            path = line.split('：', 1)[1].strip()
    assert path and os.path.isfile(path)
    assert not os.path.basename(path).count('.docx') > 1, '文件名重复扩展名'
    rr = registry.invoke('doc_read', {'path': path})
    assert rr.status == 'ok' and '自检生成的正文' in rr.content
    # 越界
    assert registry.invoke('doc_read', {'path': '/etc/passwd'}).status == 'error'


def t_events():
    import agent.events as E
    evs = [E.ev_run_start('r', 's'), E.ev_text_delta('你'), E.ev_text_delta('好'),
           E.ev_tool_call('c', 'kb_search', {'query': 'x'}),
           E.ev_tool_result('c', 'kb_search', 'ok', 'p'), E.ev_run_end('r')]
    assert E.collect_text(evs) == '你好'
    assert E.tool_trace(evs)[0]['status'] == 'ok'
    assert E.is_terminal(evs[-1])
    assert E.ev_usage(10, 5)['total_tokens'] == 15


def t_web_routes():
    import app as A
    rules = [str(r) for r in A.app.url_map.iter_rules()]
    for need in ('/agent', '/api/chat/stream', '/api/chat/upload'):
        assert need in rules, f'缺路由 {need}'
    c = A.app.test_client()
    assert c.get('/agent').status_code == 200


def main():
    print('智能体离线自检')
    print('=' * 50)
    check('会话存储', t_session)
    check('上下文预算', t_window_budget)
    check('工具消息配对', t_tool_pairing)
    check('工具注册与校验', t_registry)
    check('文档读写往返', t_doc_roundtrip)
    check('事件契约', t_events)
    check('Web 路由', t_web_routes)
    print('=' * 50)
    print(f'通过 {len(PASS)}，失败 {len(FAIL)}')
    if FAIL:
        for n, e in FAIL:
            print(f'  失败: {n} -> {e}')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
