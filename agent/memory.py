#!/usr/bin/env python3
"""agent/memory.py — 把老轮次压成摘要，给热上下文腾地方。

策略：
  - 只压缩「已经够长且还没被压缩」的一段，保留最后 4 条不动
  - 摘要用一次非流式模型调用，失败就跳过（宁可不压，也不要卡住对话）
  - 摘要进 summaries 表，build_context 会把它拼成一条 system 消息
"""
from __future__ import annotations

import traceback

import llm_client
from agent import session as S

SUMMARY_PROMPT = """把下面这段对话压缩成要点，供后续对话参考。

要求：
1. 保留：用户的目标与约束、已确认的事实和数据、已做出的决定、尚未完成的事项。
2. 丢弃：寒暄、重复表述、工具调用的中间过程。
3. 用 5-10 条短句，每条一行，以「- 」开头。
4. 不要编造对话里没有的信息。"""

MIN_TURNS = 12          # 至少积累这么多条才值得压
KEEP_RECENT = 4         # 最后几条永远留在热上下文里


def _render(msgs: list[dict]) -> str:
    lines = []
    for m in msgs:
        role = m.get('role')
        text = (m.get('content') or '').strip()
        if not text:
            continue
        if role == 'user':
            lines.append('用户：' + text[:1500])
        elif role == 'assistant':
            lines.append('助手：' + text[:1500])
        elif role == 'tool':
            lines.append('（工具结果：' + text[:200] + '）')
    return '\n'.join(lines)


def maybe_summarize(session_id: str, min_turns: int = MIN_TURNS,
                    force: bool = False) -> dict | None:
    """够长就压缩一段并落库；返回摘要记录，没做事返回 None。"""
    try:
        rng = S.unsummarized_range(session_id, min_turns=min_turns)
        if rng is None and not force:
            return None
        if rng is None:
            # force：把除最后 KEEP_RECENT 条之外的都压掉
            after = S.summarized_until(session_id)
            msgs = S.get_messages(session_id, from_seq=after + 1)
            cut = msgs[:-KEEP_RECENT] if len(msgs) > KEEP_RECENT else []
            if not cut:
                return None
            rng = (cut[0]['seq'], cut[-1]['seq'], cut)

        from_seq, to_seq, msgs = rng
        body = _render(msgs)
        if len(body.strip()) < 80:
            return None

        resp = llm_client.chat(
            [{'role': 'system', 'content': SUMMARY_PROMPT},
             {'role': 'user', 'content': body[:12000]}],
            temperature=0.2, max_tokens=900, retries=1)
        summary = (resp or '').strip()
        if not summary:
            return None

        sid_summary = S.add_summary(session_id, from_seq, to_seq, summary)
        return {'id': sid_summary, 'from_seq': from_seq,
                'to_seq': to_seq, 'summary': summary}
    except Exception:
        traceback.print_exc()
        return None


def context_stats(session_id: str) -> dict:
    """给前端/诊断用：这个会话压了多少、还剩多少。"""
    try:
        msgs = S.get_messages(session_id)
        sums = S.get_summaries(session_id)
        total_tokens = sum(m.get('tokens') or 0 for m in msgs)
        return {
            'messages': len(msgs),
            'summaries': len(sums),
            'summarized_until': S.summarized_until(session_id),
            'total_tokens': total_tokens,
            'summary_tokens': sum(S.estimate_tokens(s['summary']) for s in sums),
        }
    except Exception as e:
        return {'error': str(e)}
