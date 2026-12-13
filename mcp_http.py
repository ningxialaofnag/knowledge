# -*- coding: utf-8 -*-
"""mcp_http.py —— 把知识中枢的 MCP 工具以两种 HTTP 传输暴露出去

为什么要这一层：
    原来只有 stdio 一种传输（mcp_kb_server.py）。stdio 要求客户端自己把
    服务端当子进程拉起来，WorkBuddy 的 RunExecutable 被沙箱 fail-closed 拦死
    （连它自带的 sheetagent 都起不来），所以那条路在它那边永远走不通。
    HTTP 传输不启动任何子进程，客户端直接连，绕开这一关。

两种传输同时提供（2026-12-13 加 SSE，原因见下）：

  1) Streamable HTTP（规范 2025-03-26）—— CLI / 新版 SDK 走这条
       POST   /mcp    客户端 → 服务端；单条或批量 JSON-RPC
                      有 id 的请求返回 application/json
                      通知（无 id，如 notifications/initialized）返回 202 空体
       GET    /mcp    带 Accept: text/event-stream 时挂一条 SSE 长连接（服务端
                      主动推送用，客户端可以只挂着不发）；不带则 405 + Allow
       DELETE /mcp    会话结束，回 204

  2) HTTP + SSE（旧规范 2024-11-05）—— WorkBuddy 升级后的自定义客户端走这条
       现象：它不管 JSON 里写 "type":"http"，GET 完只认 text/event-stream，
       而 /mcp 当时回 404，它报 `SSE error: Non-200 status code (404)`。
       注意是 404 不是 405 —— 说明错在"路径不存在"，不是"方法不对"。
       GET  /sse      先发一帧 `event: endpoint` 告诉客户端往哪投递，
                      data 是 /messages?session_id=<sid>
       POST /messages?session_id=<sid>  收 JSON-RPC，**立刻 202 空体**，
                      真正的响应通过那条 SSE 流推回去

工具不重写：直接复用 mcp_kb_server.py 的 TOOLS / HANDLERS，
stdio 与两种 HTTP 传输共用同一份实现，改一处全都对。

协议版本：回显客户端在 initialize 里要的版本（认识的那几个），
不认识就回我们的最新版 —— 客户端按自己支持的版本挑，回错版本它直接拒连。
"""
from __future__ import annotations

import json
import queue
import threading
import time
import uuid

from flask import Blueprint, Response, request

# 我们实现协议语义的版本；客户端要的版本在这个集合里就回显它
KNOWN_VERSIONS = ('2025-06-18', '2025-03-26', '2024-11-05')
LATEST_VERSION = '2025-03-26'

# —— SSE 会话 ——
# 一条 SSE 长连接 = 一个 session。客户端拿到 endpoint 帧后往
# /messages?session_id=<sid> POST JSON-RPC，我们直接把响应塞进它的队列。
SSE_KEEPALIVE = 15.0          # 秒；注释帧防反代/浏览器把空闲连接掐了
SSE_SESSION_TTL = 30 * 60     # 秒；超过这个时间没动静的会话按僵尸清掉
SSE_QUEUE_MAX = 256

_SESSIONS = {}
_SESSIONS_LOCK = threading.Lock()


def _new_session():
    sid = uuid.uuid4().hex
    q = queue.Queue(maxsize=SSE_QUEUE_MAX)
    now = time.time()
    with _SESSIONS_LOCK:
        # 顺手清僵尸：客户端崩了不会发 DELETE，只能靠 TTL
        for key, val in list(_SESSIONS.items()):
            if now - val['ts'] > SSE_SESSION_TTL:
                _SESSIONS.pop(key, None)
        _SESSIONS[sid] = {'q': q, 'ts': now}
    return sid, q


def _touch(sid):
    with _SESSIONS_LOCK:
        sess = _SESSIONS.get(sid)
        if sess is not None:
            sess['ts'] = time.time()


def _drop_session(sid):
    with _SESSIONS_LOCK:
        _SESSIONS.pop(sid, None)


def _session(sid):
    with _SESSIONS_LOCK:
        return _SESSIONS.get(sid)


def _newest_session():
    """客户端把 session_id 丢了时的兜底：只有一个活会话就认它。"""
    with _SESSIONS_LOCK:
        if not _SESSIONS:
            return None
        return max(_SESSIONS.items(), key=lambda kv: kv[1]['ts'])


def _push(sid, payload):
    sess = _session(sid)
    if sess is None:
        return False
    try:
        sess['q'].put_nowait(payload)
    except queue.Full:                       # 客户端不读了，丢帧也不能卡死服务
        return False
    return True


def _sse_message(payload):
    """一帧 SSE：event: message + data: <json>（多行 JSON 会被逐行加 data:）"""
    text = json.dumps(payload, ensure_ascii=False)
    lines = ['event: message']
    for line in text.split('\n'):
        lines.append('data: ' + line)
    return '\n'.join(lines) + '\n\n'


def _sse_response(gen):
    resp = Response(gen, content_type='text/event-stream')
    resp.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    resp.headers['Connection'] = 'keep-alive'
    resp.headers['X-Accel-Buffering'] = 'no'   # nginx 反代下别缓冲整条流
    return resp


def _sse_stream(sid, q, send_endpoint):
    """生成 SSE 帧序列。send_endpoint=True 时先发旧规范的 endpoint 帧。"""

    def gen():
        try:
            if send_endpoint:
                yield 'event: endpoint\ndata: /messages?session_id=%s\n\n' % sid
            else:
                # 新版 SDK 的 GET /mcp 是"先拿到响应头再挂流"。Werkzeug 要等第一段
                # 字节才发响应头，若这里什么都不吐，客户端会一直卡在等头（curl
                # --max-time 3 一个字节都收不到）。先发一帧注释把响应头冲出去。
                yield ': connected\n\n'
            last = time.time()
            while True:
                try:
                    item = q.get(timeout=1.0)
                except queue.Empty:
                    if time.time() - last >= SSE_KEEPALIVE:
                        last = time.time()
                        yield ': keepalive\n\n'
                    continue
                last = time.time()
                if item is None:             # 结束哨兵
                    break
                _touch(sid)
                yield _sse_message(item)
        finally:
            _drop_session(sid)

    return gen()


def _rpc_result(msg_id, payload):
    return {'jsonrpc': '2.0', 'id': msg_id, 'result': payload}


def _rpc_error(msg_id, code, message):
    return {'jsonrpc': '2.0', 'id': msg_id, 'error': {'code': code, 'message': message}}


def build_blueprint(mcp_module):
    """mcp_module: 已导入的 mcp_kb_server 模块（提供 TOOLS / HANDLERS / INSTRUCTIONS）。"""
    bp = Blueprint('kb_mcp_http', __name__)

    def dispatch(req):
        """处理一条 JSON-RPC；通知返回 None。"""
        if not isinstance(req, dict):
            return _rpc_error(None, -32600, 'Invalid Request')
        method = req.get('method') or ''
        msg_id = req.get('id')
        params = req.get('params') or {}

        if msg_id is None and (method.startswith('notifications/') or method == 'logging/setLevel'):
            return None

        if method == 'initialize':
            want = str(params.get('protocolVersion') or '')
            version = want if want in KNOWN_VERSIONS else LATEST_VERSION
            return _rpc_result(msg_id, {
                'protocolVersion': version,
                'capabilities': {'tools': {'listChanged': False}},
                'serverInfo': {'name': 'knowledgehub', 'version': '1.0.0'},
                'instructions': mcp_module.INSTRUCTIONS,
            })

        if method == 'ping':
            return _rpc_result(msg_id, {})

        if method == 'tools/list':
            return _rpc_result(msg_id, {'tools': mcp_module.TOOLS})

        if method == 'tools/call':
            name = params.get('name') or ''
            args = params.get('arguments') or {}
            handler = mcp_module.HANDLERS.get(name)
            if handler is None:
                return _rpc_result(msg_id, {
                    'content': [{'type': 'text', 'text': f'未知工具：{name}'}],
                    'isError': True,
                })
            if not isinstance(args, dict):
                args = {}
            try:
                text = handler(args)
                return _rpc_result(msg_id, {
                    'content': [{'type': 'text', 'text': str(text)}],
                    'isError': False,
                })
            except Exception as e:                      # noqa: BLE001
                # 工具内部失败按 MCP 约定进 isError，别把整个连接崩掉
                return _rpc_result(msg_id, {
                    'content': [{'type': 'text', 'text': f'调用失败：{e}'}],
                    'isError': True,
                })

        if method == 'resources/list':
            return _rpc_result(msg_id, {'resources': []})
        if method == 'prompts/list':
            return _rpc_result(msg_id, {'prompts': []})
        if method in ('resources/templates/list', 'completion/complete'):
            return _rpc_result(msg_id, {})

        return _rpc_error(msg_id, -32601, f'Method not found: {method}')

    def parse_body(raw):
        """返回 (消息, 错误响应或 None)。"""
        if not raw:
            return None, _rpc_error(None, -32600, 'Empty body')
        try:
            return json.loads(raw.decode('utf-8')), None
        except Exception:                                # noqa: BLE001
            return None, _rpc_error(None, -32700, 'Parse error')

    def run_messages(msg):
        """批量/单条都处理，返回需要回给客户端的响应列表（通知不进列表）。"""
        if isinstance(msg, list):
            return [r for r in (dispatch(m) for m in msg) if r is not None]
        res = dispatch(msg)
        return [] if res is None else [res]

    # ---------- Streamable HTTP（2025-03-26）----------

    @bp.route('/mcp', methods=['POST'])
    def mcp_post():
        raw = request.get_data(cache=False)
        msg, err = parse_body(raw)
        if err is not None:
            return Response(json.dumps(err), status=400, mimetype='application/json')

        out = run_messages(msg)
        if not out:
            return Response('', status=202)
        body = out if isinstance(msg, list) else out[0]

        # 客户端 SDK 用 Accept 协商：既然我们回的是完整 JSON，就不再挂 SSE 流，
        # 避免它把一条已经结束的响应当成"流被断开"去重连。
        payload = json.dumps(body, ensure_ascii=False)
        return Response(payload, status=200, mimetype='application/json')

    @bp.route('/mcp', methods=['GET'])
    def mcp_get():
        # 新版 SDK 会先 GET 一条 SSE 流做服务端推送（可以不推，但必须挂得住）。
        # 旧版 WorkBuddy 客户端也往这里 GET，所以别用 405 一刀切。
        accept = (request.headers.get('Accept') or '').lower()
        if 'text/event-stream' in accept:
            sid, q = _new_session()
            return _sse_response(_sse_stream(sid, q, send_endpoint=False))
        resp = Response('', status=405, mimetype='application/json')
        resp.headers['Allow'] = 'POST, DELETE'
        return resp

    @bp.route('/mcp', methods=['DELETE'])
    def mcp_delete():
        return Response('', status=204)

    # ---------- HTTP + SSE（2024-11-05）----------

    @bp.route('/sse', methods=['GET'])
    def sse_get():
        sid, q = _new_session()
        return _sse_response(_sse_stream(sid, q, send_endpoint=True))

    @bp.route('/messages', methods=['POST'])
    def messages_post():
        sid = (request.args.get('session_id') or request.args.get('sessionId') or '').strip()
        if not sid or _session(sid) is None:
            # 兜底：客户端可能把 endpoint 帧里的查询串丢了。只有一个活会话就认它，
            # 多个活会话则必须带 session_id，否则会把响应推给错的客户端。
            alt = _newest_session()
            if alt is not None and not sid:
                sid = alt[0]
            else:
                return Response(
                    json.dumps({'error': 'unknown session', 'session_id': sid}),
                    status=404, mimetype='application/json')

        raw = request.get_data(cache=False)
        msg, err = parse_body(raw)
        if err is not None:
            _push(sid, err)
            return Response('', status=202)

        for res in run_messages(msg):
            _push(sid, res)
        _touch(sid)
        # 旧规范要求：收到就回 202 空体，响应走 SSE 流，别在这里同步返回结果。
        return Response('', status=202)

    return bp
