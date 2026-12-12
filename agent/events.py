#!/usr/bin/env python3
"""agent/events.py — 流式事件契约。

Agent Runtime 只向外吐「事件」，不关心谁在消费：
  - Web 前端把事件渲染成 SSE 流
  - IM 通道把事件折叠成一条或多条消息
  - 测试脚本把事件收集起来断言

所有事件都是 dict，至少含 {"type": str}。

一次 run 的正常事件序列：
    run_start
    (text_delta)*
    (tool_call, tool_result)*
    (text_delta)*
    usage
    run_end

异常时：error 之后仍会补一个 run_end(status="error")，保证消费方永远能收尾。
"""
from __future__ import annotations

import time
import uuid

# --- 事件类型常量 ---------------------------------------------------------

RUN_START = 'run_start'
TEXT_DELTA = 'text_delta'      # 流式正文增量
TEXT = 'text'                  # 完整一段正文（非流式模型 / 工具结果摘要）
THINKING = 'thinking'          # 推理过程（模型支持时）
TOOL_CALL = 'tool_call'        # 模型请求调用工具
TOOL_RESULT = 'tool_result'    # 工具执行结果
PROGRESS = 'progress'          # 长任务进度（工具内部上报）
SKILL = 'skill'                # 本轮加载了哪个技能（前端显示小标签）
MATERIALS = 'materials'        # 本轮带上了用户提供的素材（前端显示「素材 N 份」）
FILE = 'file'                  # 工具产出的文件（前端渲染下载卡）
USAGE = 'usage'                # token 用量
RUN_END = 'run_end'
ERROR = 'error'

# --- 结束原因 -------------------------------------------------------------

END_OK = 'completed'
END_MAX_STEPS = 'max_steps'
END_TIMEOUT = 'timeout'
END_BUDGET = 'budget'
END_ERROR = 'error'
END_CANCELLED = 'cancelled'


def new_run_id() -> str:
    return 'run_' + uuid.uuid4().hex[:16]


def _ev(type_: str, **kw) -> dict:
    d = {'type': type_, 'ts': int(time.time() * 1000)}
    d.update(kw)
    return d


# --- 构造函数 -------------------------------------------------------------

def ev_run_start(run_id: str, session_id: str, model: str | None = None) -> dict:
    return _ev(RUN_START, run_id=run_id, session_id=session_id, model=model)


def ev_text_delta(text: str) -> dict:
    return _ev(TEXT_DELTA, text=text)


def ev_text(text: str) -> dict:
    return _ev(TEXT, text=text)


def ev_skill(skill_id: str, name: str, reason: str = 'auto') -> dict:
    return _ev(SKILL, id=skill_id, name=name, reason=reason)


def ev_materials(names: list, count: int | None = None) -> dict:
    """本轮把用户素材塞进了上下文：只报份数和前几个名字，不把正文发给前端。"""
    names = [str(n or '') for n in (names or [])]
    return _ev(MATERIALS, count=int(count if count is not None else len(names)),
               names=names[:8])


def ev_thinking(text: str) -> dict:
    return _ev(THINKING, text=text)


def ev_tool_call(call_id: str, name: str, args: dict | str) -> dict:
    return _ev(TOOL_CALL, id=call_id, name=name, args=args)


def ev_tool_result(call_id: str, name: str, status: str,
                   preview: str = '', elapsed_ms: int = 0) -> dict:
    return _ev(TOOL_RESULT, id=call_id, name=name, status=status,
               preview=preview, elapsed_ms=elapsed_ms)


def ev_progress(text: str, tool: str = '') -> dict:
    return _ev(PROGRESS, text=text, tool=tool)


def ev_file(path: str, name: str = '', kind: str = '') -> dict:
    return _ev(FILE, path=path, name=name, kind=kind)


def ev_usage(prompt_tokens: int = 0, completion_tokens: int = 0,
             total_tokens: int | None = None) -> dict:
    total = total_tokens if total_tokens is not None else prompt_tokens + completion_tokens
    return _ev(USAGE, prompt_tokens=prompt_tokens,
               completion_tokens=completion_tokens, total_tokens=total)


def ev_run_end(run_id: str, status: str = END_OK, reason: str = '',
               steps: int = 0, elapsed_ms: int = 0) -> dict:
    return _ev(RUN_END, run_id=run_id, status=status, reason=reason,
               steps=steps, elapsed_ms=elapsed_ms)


def ev_error(message: str, code: str = '') -> dict:
    return _ev(ERROR, message=message, code=code)


# --- 消费辅助 -------------------------------------------------------------

def is_terminal(ev: dict) -> bool:
    """该事件之后流就可以关了。"""
    return ev.get('type') == RUN_END


def collect_text(events) -> str:
    """把一段事件流里的正文拼起来（IM 通道和测试常用）。"""
    parts = []
    for ev in events:
        if ev.get('type') == TEXT_DELTA:
            parts.append(ev.get('text') or '')
        elif ev.get('type') == TEXT:
            parts.append(ev.get('text') or '')
    return ''.join(parts)


def tool_trace(events) -> list[dict]:
    """提取工具调用轨迹，供前端折叠展示与审计。"""
    calls = {}
    out = []
    for ev in events:
        t = ev.get('type')
        if t == TOOL_CALL:
            calls[ev.get('id')] = {'id': ev.get('id'), 'name': ev.get('name'),
                                   'args': ev.get('args'), 'status': 'running'}
            out.append(calls[ev.get('id')])
        elif t == TOOL_RESULT:
            c = calls.get(ev.get('id'))
            if c is not None:
                c['status'] = ev.get('status')
                c['preview'] = ev.get('preview')
                c['elapsed_ms'] = ev.get('elapsed_ms')
    return out
