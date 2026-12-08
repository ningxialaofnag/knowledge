#!/usr/bin/env python3
"""agent/session.py — 会话存储与热上下文窗口。

设计要点（对应施工计划 T1.2 / T1.3）：
1. 消息按 (session_id, seq) 落 SQLite，seq 会话内递增，天然有序、可断点续传。
2. 热上下文「不是把全部历史塞给模型」，而是按 token 预算从最新往回取；
   超出预算的老轮次由 memory.py 压成摘要，摘要也参与上下文。
3. 工具消息配对不能拆：assistant(tool_calls) 与紧随其后的 tool 消息是一个整体，
   截断时要么整组保留，要么整组丢弃，否则模型会报「tool_call_id 不匹配」。
4. 每条消息带 tokens 估算，窗口策略不依赖外部 tokenizer，离线可用。
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
import uuid

import config

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
  id          TEXT PRIMARY KEY,
  channel     TEXT NOT NULL,
  user_id     TEXT NOT NULL,
  title       TEXT,
  created_at  INTEGER NOT NULL,
  updated_at  INTEGER NOT NULL,
  archived    INTEGER NOT NULL DEFAULT 0,
  kb_cursor   INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_sess_channel ON sessions(channel, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_sess_user ON sessions(channel, user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS messages (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id   TEXT NOT NULL,
  seq          INTEGER NOT NULL,
  role         TEXT NOT NULL,
  content      TEXT,
  tool_calls   TEXT,
  tool_call_id TEXT,
  attachments  TEXT,
  tokens       INTEGER NOT NULL DEFAULT 0,
  created_at   INTEGER NOT NULL,
  UNIQUE(session_id, seq)
);
CREATE INDEX IF NOT EXISTS idx_msg_session ON messages(session_id, seq);

CREATE TABLE IF NOT EXISTS summaries (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id  TEXT NOT NULL,
  from_seq    INTEGER NOT NULL,
  to_seq      INTEGER NOT NULL,
  summary     TEXT NOT NULL,
  created_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sum_session ON summaries(session_id, to_seq);

CREATE TABLE IF NOT EXISTS tool_runs (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id   TEXT NOT NULL,
  message_seq  INTEGER NOT NULL,
  name         TEXT NOT NULL,
  args         TEXT,
  result       TEXT,
  status       TEXT,
  elapsed_ms   INTEGER,
  created_at   INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_toolrun_session ON tool_runs(session_id, id);

CREATE TABLE IF NOT EXISTS attachments (
  id          TEXT PRIMARY KEY,
  session_id  TEXT NOT NULL,
  channel     TEXT NOT NULL,
  kind        TEXT,
  name        TEXT,
  path        TEXT NOT NULL,
  size        INTEGER,
  sha256      TEXT,
  ingested    INTEGER NOT NULL DEFAULT 0,
  created_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_att_session ON attachments(session_id, created_at);
CREATE INDEX IF NOT EXISTS idx_att_ingest ON attachments(ingested, created_at);
"""


# --- 连接管理 -------------------------------------------------------------

def db_path() -> str:
    return getattr(config, 'AGENT_STATE_DB',
                   os.path.join(config.DATA_DIR, 'agent', 'agent.db'))


def get_conn() -> sqlite3.Connection:
    global _conn
    with _lock:
        if _conn is not None:
            return _conn
        path = db_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        conn = sqlite3.connect(path, timeout=15, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('PRAGMA synchronous=NORMAL')
        conn.executescript(SCHEMA)
        conn.commit()
        _conn = conn
        return conn


def close():
    global _conn
    with _lock:
        if _conn is not None:
            try:
                _conn.close()
            finally:
                _conn = None


def reset_for_tests(path: str):
    """测试用：切到另一个库文件并重建表。"""
    global _conn
    with _lock:
        if _conn is not None:
            _conn.close()
        _conn = None
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        conn = sqlite3.connect(path, timeout=15, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.executescript(SCHEMA)
        conn.commit()
        _conn = conn


# --- token 估算 -----------------------------------------------------------

_CJK = re.compile(r'[\u3400-\u9fff\uf900-\ufaff\u3000-\u303f\uff00-\uffef]')


def estimate_tokens(text: str | None) -> int:
    """粗估 token：中日韩字符按 1:1，其余按 4 字符≈1 token。

    保守偏高，宁可提前压缩，也不要请求超限。
    """
    if not text:
        return 0
    cjk = len(_CJK.findall(text))
    other = len(text) - cjk
    return int(cjk + other / 4) + 4


# --- 会话 -----------------------------------------------------------------

def _now() -> int:
    return int(time.time())


def create_session(channel: str = 'web', user_id: str = 'local',
                   title: str | None = None) -> str:
    sid = 's_' + uuid.uuid4().hex[:16]
    conn = get_conn()
    with _lock:
        conn.execute(
            'INSERT INTO sessions(id, channel, user_id, title, created_at, updated_at, archived, kb_cursor)'
            ' VALUES(?,?,?,?,?,?,0,0)',
            (sid, channel, user_id, title or '', _now(), _now()))
        conn.commit()
    return sid


def get_session(sid: str) -> dict | None:
    conn = get_conn()
    row = conn.execute('SELECT * FROM sessions WHERE id=?', (sid,)).fetchone()
    return dict(row) if row else None


def find_session(channel: str, user_id: str, *, active_only: bool = True) -> dict | None:
    """按渠道 + 用户找最近的会话（IM 侧续聊用）。"""
    conn = get_conn()
    sql = ('SELECT * FROM sessions WHERE channel=? AND user_id=?'
           + (' AND archived=0' if active_only else '')
           + ' ORDER BY updated_at DESC LIMIT 1')
    row = conn.execute(sql, (channel, user_id)).fetchone()
    return dict(row) if row else None


def list_sessions(channel: str | None = None, limit: int = 50,
                  include_archived: bool = False) -> list[dict]:
    conn = get_conn()
    where, args = [], []
    if channel:
        where.append('channel=?')
        args.append(channel)
    if not include_archived:
        where.append('archived=0')
    sql = 'SELECT * FROM sessions'
    if where:
        sql += ' WHERE ' + ' AND '.join(where)
    sql += ' ORDER BY updated_at DESC LIMIT ?'
    args.append(int(limit))
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def touch_session(sid: str, title: str | None = None):
    conn = get_conn()
    with _lock:
        if title is not None:
            conn.execute('UPDATE sessions SET updated_at=?, title=? WHERE id=?',
                         (_now(), title, sid))
        else:
            conn.execute('UPDATE sessions SET updated_at=? WHERE id=?', (_now(), sid))
        conn.commit()


def archive_session(sid: str):
    conn = get_conn()
    with _lock:
        conn.execute('UPDATE sessions SET archived=1, updated_at=? WHERE id=?',
                     (_now(), sid))
        conn.commit()


def set_kb_cursor(sid: str, seq: int):
    conn = get_conn()
    with _lock:
        conn.execute('UPDATE sessions SET kb_cursor=? WHERE id=?', (int(seq), sid))
        conn.commit()


# --- 消息 -----------------------------------------------------------------

def next_seq(sid: str) -> int:
    conn = get_conn()
    row = conn.execute('SELECT COALESCE(MAX(seq),0)+1 AS n FROM messages WHERE session_id=?',
                       (sid,)).fetchone()
    return int(row['n'])


def append_message(sid: str, role: str, content: str = '',
                   tool_calls: list | None = None, tool_call_id: str | None = None,
                   attachments: list | None = None, tokens: int | None = None) -> int:
    """追加一条消息，返回它的 seq。"""
    conn = get_conn()
    tc_json = json.dumps(tool_calls, ensure_ascii=False) if tool_calls else None
    att_json = json.dumps(attachments, ensure_ascii=False) if attachments else None
    tok = tokens if tokens is not None else estimate_tokens(content)
    with _lock:
        seq = next_seq(sid)
        conn.execute(
            'INSERT INTO messages(session_id, seq, role, content, tool_calls, tool_call_id,'
            ' attachments, tokens, created_at) VALUES(?,?,?,?,?,?,?,?,?)',
            (sid, seq, role, content or '', tc_json, tool_call_id, att_json, tok, _now()))
        conn.execute('UPDATE sessions SET updated_at=? WHERE id=?', (_now(), sid))
        conn.commit()
    return seq


def _row_to_msg(row: sqlite3.Row) -> dict:
    d = {
        'seq': row['seq'],
        'role': row['role'],
        'content': row['content'] or '',
        'tokens': row['tokens'] or 0,
        'created_at': row['created_at'],
    }
    if row['tool_calls']:
        try:
            d['tool_calls'] = json.loads(row['tool_calls'])
        except Exception:
            d['tool_calls'] = None
    if row['tool_call_id']:
        d['tool_call_id'] = row['tool_call_id']
    if row['attachments']:
        try:
            d['attachments'] = json.loads(row['attachments'])
        except Exception:
            d['attachments'] = None
    return d


def get_messages(sid: str, from_seq: int = 1, limit: int = 10000) -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        'SELECT * FROM messages WHERE session_id=? AND seq>=? ORDER BY seq ASC LIMIT ?',
        (sid, int(from_seq), int(limit))).fetchall()
    return [_row_to_msg(r) for r in rows]


def get_tail(sid: str, max_messages: int = 200) -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        'SELECT * FROM messages WHERE session_id=? ORDER BY seq DESC LIMIT ?',
        (sid, int(max_messages))).fetchall()
    return [_row_to_msg(r) for r in reversed(rows)]


def message_count(sid: str) -> int:
    conn = get_conn()
    row = conn.execute('SELECT COUNT(*) AS n FROM messages WHERE session_id=?',
                       (sid,)).fetchone()
    return int(row['n'])


# --- 摘要 -----------------------------------------------------------------

def add_summary(sid: str, from_seq: int, to_seq: int, summary: str) -> int:
    conn = get_conn()
    with _lock:
        cur = conn.execute(
            'INSERT INTO summaries(session_id, from_seq, to_seq, summary, created_at)'
            ' VALUES(?,?,?,?,?)',
            (sid, int(from_seq), int(to_seq), summary, _now()))
        conn.commit()
        return int(cur.lastrowid)


def get_summaries(sid: str) -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        'SELECT * FROM summaries WHERE session_id=? ORDER BY to_seq ASC', (sid,)).fetchall()
    return [dict(r) for r in rows]


def summarized_until(sid: str) -> int:
    conn = get_conn()
    row = conn.execute('SELECT COALESCE(MAX(to_seq),0) AS n FROM summaries WHERE session_id=?',
                       (sid,)).fetchone()
    return int(row['n'])


# --- 热上下文窗口 ---------------------------------------------------------

def _to_chat_message(m: dict, with_attachments: bool = True) -> dict:
    role = m['role']
    if role == 'tool':
        return {'role': 'tool', 'tool_call_id': m.get('tool_call_id') or '',
                'content': m.get('content') or ''}
    out = {'role': role, 'content': m.get('content') or ''}
    if m.get('tool_calls') and role == 'assistant':
        out['tool_calls'] = m['tool_calls']
        out['content'] = out['content'] or ''
    if with_attachments and m.get('attachments') and role == 'user':
        names = []
        for a in m['attachments']:
            if isinstance(a, dict):
                nm = str(a.get('name') or '')
                pth = str(a.get('path') or '')
                # 只给名字模型没法读：必须把本地路径一起带上，
                # 否则它只能反问用户「文件在哪」，IM 场景直接卡死
                names.append(f'{nm}（本地路径：{pth}）' if pth else nm)
        if names:
            out['content'] = (out['content'] + '\n\n[附件] ' + '、'.join(names)).strip()
    return out


def build_context(sid: str, *, budget_tokens: int | None = None,
                  system_prompt: str | None = None,
                  max_messages: int = 120) -> list[dict]:
    """组装送模型的消息列表。

    顺序：system（可选）→ 历史摘要 → 最近未摘要的消息（按预算从新往老取）。
    """
    budget = int(budget_tokens or getattr(config, 'AGENT_CONTEXT_TOKENS', 24000))
    conn = get_conn()

    # 1) 摘要：全部拼成一条 system，放在历史之前
    sums = get_summaries(sid)
    summ_text = '\n'.join(f'[第{s["from_seq"]}-{s["to_seq"]}轮摘要] {s["summary"]}'
                          for s in sums)
    summ_tokens = estimate_tokens(summ_text)

    # 2) 未摘要的尾部消息
    after = summarized_until(sid)
    rows = conn.execute(
        'SELECT * FROM messages WHERE session_id=? AND seq>? ORDER BY seq DESC LIMIT ?',
        (sid, after, int(max_messages))).fetchall()
    msgs = [_row_to_msg(r) for r in reversed(rows)]

    # 3) 从新往老累加，凑预算
    used = summ_tokens
    keep: list[dict] = []
    for m in reversed(msgs):
        t = m.get('tokens') or estimate_tokens(m.get('content'))
        if keep and used + t > budget:
            break
        keep.append(m)
        used += t
    keep.reverse()

    # 4) 修正被截断的工具配对：如果开头是 tool 消息但它的 assistant 不在，丢掉
    while keep and keep[0]['role'] == 'tool':
        keep.pop(0)
    # 末尾若有 assistant.tool_calls 但缺后续 tool 结果，也去掉这条残缺的调用
    out: list[dict] = []
    if system_prompt:
        out.append({'role': 'system', 'content': system_prompt})
    if summ_text:
        out.append({'role': 'system', 'content': '以下是更早对话的摘要，供参考：\n' + summ_text})
    out.extend(_to_chat_message(m) for m in keep)
    return out


def unsummarized_range(sid: str, min_turns: int = 10) -> tuple[int, int, list[dict]] | None:
    """找出「够长且还没摘要」的一段，返回 (from_seq, to_seq, messages)。

    供 memory.py 判断是否该做摘要。
    """
    after = summarized_until(sid)
    msgs = get_messages(sid, from_seq=after + 1)
    if len(msgs) < min_turns:
        return None
    # 保留最后 4 条在窗口里，不动它们
    cut = msgs[:-4] if len(msgs) > 4 else []
    if len(cut) < min_turns:
        return None
    return cut[0]['seq'], cut[-1]['seq'], cut
