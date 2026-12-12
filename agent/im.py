#!/usr/bin/env python3
"""agent/im.py — IM 通道接入层（施工计划 T3.1）。

职责边界：
    - **Python 侧只做「会话 + 执行 + 事件缓冲」**，不碰任何 IM 协议细节。
    - Node 通道服务通过本地 HTTP 与本模块对话：投递消息、拉事件、回执。
    - 这样一来，换飞书/QQ/企微/微信只是换一个 adapter，Python 一行不用改。

为什么不是「HTTP 请求进来、等结果直接返回」：
    一张 8000 字的方案要跑 2-4 分钟。IM 的长轮询/回调有超时（微信一般 5 秒），
    同步等结果必然超时重发，导致重复执行。所以这里拆成：

        投递(inbound) → 立刻拿到 run_id（毫秒级返回）
        ↓ 后台线程跑 agent，事件写进内存缓冲 + 落库自增序号
        拉取(events)   → 长轮询，带 since 游标，断线可从断点续拉
        回执(ack)      → 记录已投递到哪一条，进程重启后不重发

    这条链路同时解决了「慢任务」「重发去重」「断点续发」三件事，
    T3.6 的稳定性工程直接长在这上面。

事件缓冲与持久化：
    - 内存里保留完整事件序列（受 MAX_EVENTS 限制），供长轮询增量拉取。
    - 库里只记 run 的元信息、最终回复全文、已投递游标。
    - Python 重启后内存事件没了，但 reply 还在：pending() 会把这种 run 标成
      `has_events=false`，由通道侧整段补发，不至于让用户永远等不到回复。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import traceback
import uuid

from agent import events as E
from agent import runtime as R
from agent import session as S

# 已知渠道。新增渠道只在这里加一个名字，其余代码通用。
CHANNELS = ('console', 'wechat', 'qq', 'feishu', 'wecom')

MAX_EVENTS = 20000        # 单个 run 内存事件上限（防止死循环刷爆内存）
RETENTION_SEC = 6 * 3600  # 内存里保留多久
MAX_QUEUE_PER_SESSION = 3  # 同一会话堆积超过这个数就拒绝，避免用户狂发

SCHEMA = """
CREATE TABLE IF NOT EXISTS im_runs (
  run_id      TEXT PRIMARY KEY,
  session_id  TEXT NOT NULL,
  channel     TEXT NOT NULL,
  user_id     TEXT NOT NULL,
  msg_id      TEXT,
  status      TEXT NOT NULL DEFAULT 'running',
  reply       TEXT,
  n_events    INTEGER NOT NULL DEFAULT 0,
  delivered   INTEGER NOT NULL DEFAULT 0,
  created_at  INTEGER NOT NULL,
  updated_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_imrun_chan ON im_runs(channel, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_imrun_undelivered ON im_runs(delivered, created_at);

CREATE TABLE IF NOT EXISTS im_inbox (
  msg_id      TEXT PRIMARY KEY,
  channel     TEXT NOT NULL,
  user_id     TEXT NOT NULL,
  run_id      TEXT NOT NULL,
  created_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_iminbox_created ON im_inbox(created_at DESC);

-- 当前会话指针：IM 里没有侧栏，靠这张表记住「这个人在跟哪个话题说话」。
-- 存在库里而不是内存里：进程重启、微信重连、换手机上来都还是同一个话题。
CREATE TABLE IF NOT EXISTS im_bindings (
  channel    TEXT NOT NULL,
  user_id    TEXT NOT NULL,
  session_id TEXT NOT NULL,
  updated_at INTEGER NOT NULL,
  PRIMARY KEY(channel, user_id)
);

-- 最近一次发给用户的编号表。用户回「3」时按这张表的第 3 个走，
-- 而不是按「此刻最新的第 3 个」——列表发出去之后又冒出新话题也不会切错。
CREATE TABLE IF NOT EXISTS im_picks (
  channel    TEXT NOT NULL,
  user_id    TEXT NOT NULL,
  ids        TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  PRIMARY KEY(channel, user_id)
);
"""

_schema_done = False
_schema_lock = threading.Lock()


def ensure_schema() -> None:
    global _schema_done
    if _schema_done:
        return
    with _schema_lock:
        if _schema_done:
            return
        conn = S.get_conn()
        with S._lock:
            conn.executescript(SCHEMA)
            conn.commit()
        _schema_done = True


def reset_for_tests() -> None:
    """测试用：换了库文件（S.reset_for_tests）之后，内存里的 run 和建表标记要跟着清。"""
    global _schema_done
    with _schema_lock:
        _schema_done = False
    with _runs_lock:
        _runs.clear()
    with _session_locks_lock:
        _session_locks.clear()
        _pending_count.clear()


# --- 运行体 ---------------------------------------------------------------

class Run:
    """一次 IM 触发的 agent 运行，事件缓冲 + 条件变量。"""

    __slots__ = ('run_id', 'session_id', 'channel', 'user_id', 'msg_id',
                 'events', 'reply', 'done', 'status', 'reason',
                 'created_at', 'cond', 'n_persisted', 'attachments')

    def __init__(self, run_id: str, session_id: str, channel: str,
                 user_id: str, msg_id: str | None):
        self.run_id = run_id
        self.session_id = session_id
        self.channel = channel
        self.user_id = user_id
        self.msg_id = msg_id
        self.events: list[dict] = []
        self.reply = ''
        self.done = False
        self.status = 'running'
        self.reason = ''
        self.created_at = time.time()
        self.cond = threading.Condition()
        self.n_persisted = 0
        self.attachments: list[dict] = []

    # 线程内调用：追加一条事件并唤醒等待者
    def push(self, ev: dict) -> None:
        with self.cond:
            if len(self.events) < MAX_EVENTS:
                self.events.append(ev)
            t = ev.get('type')
            if t == E.TEXT_DELTA:
                self.reply += ev.get('text') or ''
            elif t == E.TEXT:
                self.reply += ev.get('text') or ''
            elif t == E.ERROR:
                self.status = 'error'
                msg = ev.get('message') or '出错了'
                self.reply += ('\n\n' if self.reply else '') + f'⚠️ {msg}'
            elif t == E.RUN_END:
                self.done = True
                if self.status != 'error':
                    self.status = ev.get('status') or 'completed'
                self.reason = ev.get('reason') or ''
            self.cond.notify_all()

    def snapshot(self, since: int) -> dict:
        with self.cond:
            total = len(self.events)
            since = max(0, int(since or 0))
            items = self.events[since:] if since < total else []
            return {
                'events': items,
                'cursor': since + len(items),
                'total': total,
                'done': self.done,
                'status': self.status,
                'reason': self.reason,
                'reply': self.reply if self.done else '',
                'session_id': self.session_id,
            }


_runs: dict[str, Run] = {}
_runs_lock = threading.Lock()
_session_locks: dict[str, threading.Lock] = {}
_session_locks_lock = threading.Lock()
_pending_count: dict[str, int] = {}


def _session_lock(sid: str) -> threading.Lock:
    with _session_locks_lock:
        lk = _session_locks.get(sid)
        if lk is None:
            lk = threading.Lock()
            _session_locks[sid] = lk
        return lk


def _prune() -> None:
    """清掉过期 run，避免长跑进程内存只涨不落。"""
    cutoff = time.time() - RETENTION_SEC
    with _runs_lock:
        for rid, r in list(_runs.items()):
            if r.done and r.created_at < cutoff:
                _runs.pop(rid, None)


def _persist(r: Run, final: bool = False) -> None:
    """把 run 的元信息写库。事件不进库，只记条数与回复全文。"""
    try:
        ensure_schema()
        conn = S.get_conn()
        now = int(time.time())
        with S._lock:
            if final:
                conn.execute(
                    'UPDATE im_runs SET status=?, reply=?, n_events=?, updated_at=?'
                    ' WHERE run_id=?',
                    (r.status, r.reply[-20000:], len(r.events), now, r.run_id))
            else:
                conn.execute(
                    'UPDATE im_runs SET n_events=?, updated_at=? WHERE run_id=?',
                    (len(r.events), now, r.run_id))
            conn.commit()
        r.n_persisted = len(r.events)
    except Exception:
        traceback.print_exc()


# --- 会话解析 + 会话切换 ---------------------------------------------------
#
# 用户 2026-12-12 的问题：「微信接进来以后，怎么切换对话框？切到哪一个话题？」
# 微信里没有侧栏、没有按钮，用户手上只有一个聊天框，所以只能「一问一答」：
#
#   用户发 /list（或「会话」） → 回一张带编号的表
#   用户回一个数字            → 切到那一号，正文里附「上次说到哪」
#
# 三个刻意的决定：
#   1. 每个 (渠道, 用户) 有一个**持久化**的当前会话指针（im_bindings）。放库里
#      而不是内存里：进程重启、微信重连、换手机上来，还是同一个话题。
#   2. /new **不再归档**旧话题。以前归档了就等于丢，手机上根本找不回来；现在
#      旧话题留在列表里，随时能切回去。
#   3. 列表里能看到**所有入口**的话题（网页上开的、微信开的、飞书开的）——
#      这台机器一个人用，「电脑上开的稿子，手机上接着说」才是他要的接力。

PICK_TTL = 15 * 60     # 编号表 15 分钟内有效（发完列表回数字才算选择）
LIST_LIMIT = 8         # 一张表最多 8 个：微信里 8 行已经满屏

CHANNEL_LABEL = {
    'web': '网页', 'wechat': '微信', 'feishu': '飞书',
    'wecom': '企微', 'qq': 'QQ', 'console': '本机',
}


def _binding_session(channel: str, user_id: str) -> dict | None:
    """当前指针指向的会话；指向已归档/不存在的当作没有。"""
    try:
        ensure_schema()
        conn = S.get_conn()
        row = conn.execute(
            'SELECT session_id FROM im_bindings WHERE channel=? AND user_id=?',
            (channel, user_id)).fetchone()
    except Exception:
        traceback.print_exc()
        return None
    if not row:
        return None
    sess = S.get_session(str(row['session_id']))
    if not sess or sess.get('archived'):
        return None
    return sess


def _set_binding(channel: str, user_id: str, session_id: str) -> None:
    try:
        ensure_schema()
        conn = S.get_conn()
        with S._lock:
            conn.execute(
                'INSERT OR REPLACE INTO im_bindings(channel, user_id, session_id, updated_at)'
                ' VALUES(?,?,?,?)', (channel, user_id, session_id, int(time.time())))
            conn.commit()
    except Exception:
        traceback.print_exc()


def _current_sid(channel: str, user_id: str) -> str | None:
    """当前会话号；不创建。没有指针时退回「最近更新的那条」（升级兼容）。"""
    sess = _binding_session(channel, user_id)
    if sess:
        return sess['id']
    try:
        sess = S.find_session(channel, user_id)
    except Exception:
        sess = None
    return sess['id'] if sess else None


def _resolve_session(channel: str, user_id: str, *, title: str = '') -> tuple[str, bool]:
    """要说话的那个会话：先看指针，再看历史（升级上来的人），最后新建。"""
    sess = _binding_session(channel, user_id)
    if sess:
        return sess['id'], False
    try:
        sess = S.find_session(channel, user_id)
    except Exception:
        sess = None
    if sess:
        _set_binding(channel, user_id, sess['id'])
        return sess['id'], False
    sid = S.create_session(channel, user_id, title=title)
    _set_binding(channel, user_id, sid)
    return sid, True


def _find_or_create(channel: str, user_id: str, text: str) -> tuple[str, bool]:
    return _resolve_session(channel, user_id, title=(text or '')[:30])


def _save_pick(channel: str, user_id: str, ids: list[str]) -> None:
    try:
        ensure_schema()
        conn = S.get_conn()
        with S._lock:
            conn.execute(
                'INSERT OR REPLACE INTO im_picks(channel, user_id, ids, created_at)'
                ' VALUES(?,?,?,?)',
                (channel, user_id, json.dumps(list(ids)), int(time.time())))
            conn.commit()
    except Exception:
        traceback.print_exc()


def _load_pick(channel: str, user_id: str) -> list[str]:
    """上一次发给用户的编号表（过期/没有就返回空，回数字就不当切换）。"""
    try:
        ensure_schema()
        conn = S.get_conn()
        row = conn.execute(
            'SELECT ids, created_at FROM im_picks WHERE channel=? AND user_id=?',
            (channel, user_id)).fetchone()
    except Exception:
        return []
    if not row or int(time.time()) - int(row['created_at'] or 0) > PICK_TTL:
        return []
    try:
        ids = json.loads(row['ids'] or '[]')
    except Exception:
        return []
    return [str(x) for x in ids if x] if isinstance(ids, list) else []


def _visible_sessions(limit: int = LIST_LIMIT, *, viewer: str = '') -> list[dict]:
    """能列出来的话题：所有入口、未归档、最近的在前。

    console 渠道是自测/命令行试跑留下的会话，不给真人看（除非就是 console 自己在问）；
    这与网页侧栏 `console|probe_` 的过滤保持同一口径 —— 只隐藏，不删数据。
    """
    try:
        rows = S.list_sessions(None, limit=limit + 12)
    except Exception:
        traceback.print_exc()
        return []
    out = []
    for s in rows:
        title = (s.get('title') or '').strip()
        if title.startswith('冒烟测试'):
            continue
        ch = (s.get('channel') or 'web')
        if ch == 'console' and viewer != 'console':
            continue
        out.append(s)
        if len(out) >= limit:
            break
    return out


def _ago(ts) -> str:
    try:
        ts = int(ts or 0)
    except (TypeError, ValueError):
        return ''
    if ts <= 0:
        return ''
    d = max(0, int(time.time()) - ts)
    if d < 60:
        return '刚刚'
    if d < 3600:
        return f'{d // 60}分钟前'
    if d < 86400:
        return f'{d // 3600}小时前'
    if d < 86400 * 2:
        return '昨天'
    return f'{d // 86400}天前'


def _last_user_line(sid: str) -> str:
    """切过去时给一句「上次说到哪」，否则用户切完还得自己翻。"""
    try:
        msgs = S.get_tail(sid, max_messages=20)
    except Exception:
        return ''
    for m in reversed(msgs):
        if m.get('role') == 'user':
            t = ' '.join((m.get('content') or '').split())
            return (t[:40] + '…') if len(t) > 40 else t
    return ''


def _session_title(sess: dict, width: int = 22) -> str:
    """话题名。手机上一条要能一眼看完，所以只取前 22 个字。"""
    title = ' '.join((sess.get('title') or '').split())
    if not title:
        title = _last_user_line(sess['id'])
    title = title or '（空话题）'
    return (title[:width] + '…') if len(title) > width else title


def _session_src(sess: dict) -> str:
    ch = sess.get('channel') or 'web'
    return CHANNEL_LABEL.get(ch, ch)


def _list_rows(channel: str, user_id: str, limit: int = LIST_LIMIT) -> tuple[str | None, list]:
    """(当前会话号, [(会话, 消息数)])。空话题不占编号，除非它就是当前那个。"""
    cur = _current_sid(channel, user_id)
    rows = []
    for s in _visible_sessions(limit + 4, viewer=channel):
        try:
            n = S.message_count(s['id'])
        except Exception:
            n = 0
        empty = (n == 0 and not (s.get('title') or '').strip())
        if empty and s['id'] != cur:
            continue      # /new 建出来还没说话的空话题，不占一个号
        rows.append((s, n))
        if len(rows) >= limit:
            break
    return cur, rows


def _format_list(cur: str | None, rows: list) -> str:
    lines = ['你的对话（回数字切过去，15 分钟内有效）：']
    for i, (s, n) in enumerate(rows, 1):
        # 当前话题也保留编号：用户看到「▶ 2.」才既能认出现在在哪、
        # 也能直接回 2（第一版只画 ▶ 不写号，用户没法引用当前那一行）。
        mark = f'▶ {i}.' if s['id'] == cur else f'{i}.'
        lines.append(f'{mark} {_session_title(s)}（{_session_src(s)}·{n}条·{_ago(s.get("updated_at"))}）')
    lines.append('/n 开新话题 · /r 改名 · /d 删 · /h 说明')
    return '\n'.join(lines)


# --- 命令 -----------------------------------------------------------------

HELP_TEXT = """我是知识中枢的办公助手，直接在聊天里说要做什么就行：

· 写文件：写一份档案归档通知 / 做一份二期建设方案
· 改文件：把这份报告改得更正式（连文件一起发）
· 做材料：做 8 页汇报 PPT / 出个资产台账 Excel
· 查资料：去年采购制度里验收怎么规定的

切换话题（微信里没有侧栏，用编号；命令越短越好记）：
/l       列出对话（带编号）
/s3      切到第 3 个（/s 3、3、/3 都行）
/n       开新话题（旧话题留着，能切回）
/r 名字  给当前话题改名
/d       删掉当前话题
/st      现在在哪个话题
/h       这份说明

图片/文档直接发过来，我接着改。"""


def _cmd_list(channel: str, user_id: str) -> Run:
    cur, rows = _list_rows(channel, user_id)
    if not rows:
        return _synthetic_reply(channel, user_id,
                                '还没有话题，直接说要做什么就开一个。', session_id=cur or '')
    _save_pick(channel, user_id, [s['id'] for s, _ in rows])
    return _synthetic_reply(channel, user_id,
                            _format_list(cur, rows), session_id=cur or '')


def _cmd_switch(channel: str, user_id: str, n: int, *,
                from_pick: bool = False) -> Run | None:
    """切到第 n 个话题。from_pick=True 表示用户只回了个数字。"""
    cur = _current_sid(channel, user_id)
    if n < 1:
        return _synthetic_reply(channel, user_id, '从 1 开始数，发 /l 看一下。',
                                session_id=cur)
    ids = _load_pick(channel, user_id)
    target = None
    if ids:
        # 编号表里的号优先：用户看到的「3」就是发列表时的那个 3，
        # 哪怕这中间电脑上又开了新话题，也不会切错。
        if n <= len(ids):
            sess = S.get_session(ids[n - 1])
            if sess and not sess.get('archived'):
                target = sess
    else:
        _cur, rows = _list_rows(channel, user_id)
        if n <= len(rows):
            target = rows[n - 1][0]
    if target is None:
        if from_pick and not ids:
            return None      # 没给过列表时发个数字：当普通消息，别拦
        # 给过列表、号也在范围内，但那个话题被删了/归档了 —— 如实说，
        # 别把「3」当普通消息丢给模型（用户会以为切换成功了）。
        return _synthetic_reply(channel, user_id,
                                f'没有第 {n} 个话题（可能已经删了）。发 /l 重新看一眼。',
                                session_id=cur or '')
    if target['id'] == cur:
        return _synthetic_reply(channel, user_id,
                                f'现在就在「{_session_title(target)}」这个话题里。',
                                session_id=cur)
    _set_binding(channel, user_id, target['id'])
    try:
        n_msg = S.message_count(target['id'])
    except Exception:
        n_msg = 0
    msg = f'已切到：{_session_title(target)}（{_session_src(target)}·{n_msg}条）'
    brief = _last_user_line(target['id'])
    if brief:
        msg += f'\n上次说到：{brief}'
    msg += '\n接着说就行，/l 再切。'
    return _synthetic_reply(channel, user_id, msg, session_id=target['id'])


def _cmd_new(channel: str, user_id: str, title: str = '') -> Run:
    sid = S.create_session(channel, user_id, title=title[:60])
    _set_binding(channel, user_id, sid)
    head = f'开新话题：{title}' if title else '开新话题。'
    return _synthetic_reply(
        channel, user_id,
        head + '\n之前的话题没删，发 /l 随时切回去。', session_id=sid)


def _cmd_rename(channel: str, user_id: str, title: str) -> Run:
    sid = _current_sid(channel, user_id)
    if not sid:
        return _synthetic_reply(channel, user_id, '还没有话题，先说一句要做什么。', session_id='')
    if not title:
        return _synthetic_reply(channel, user_id,
                                '用法：/r 报表模板（给当前话题起个名）', session_id=sid)
    S.touch_session(sid, title[:60])
    return _synthetic_reply(channel, user_id, f'改好了：{title}', session_id=sid)


def _cmd_del(channel: str, user_id: str) -> Run:
    sid = _current_sid(channel, user_id)
    if not sid:
        return _synthetic_reply(channel, user_id, '还没有话题可删。', session_id='')
    sess = S.get_session(sid) or {}
    name = _session_title(dict(sess)) if sess else '（空话题）'
    S.archive_session(sid)
    rest = _visible_sessions(1)
    if rest:
        _set_binding(channel, user_id, rest[0]['id'])
        return _synthetic_reply(
            channel, user_id,
            f'删掉了「{name}」。\n现在在：{_session_title(rest[0])}', session_id=rest[0]['id'])
    new_sid = S.create_session(channel, user_id, title='')
    _set_binding(channel, user_id, new_sid)
    return _synthetic_reply(channel, user_id, f'删掉了「{name}」。\n下面开个新的。',
                            session_id=new_sid)


def _cmd_status(channel: str, user_id: str) -> Run:
    sid = _current_sid(channel, user_id)
    sess = S.get_session(sid) if sid else None
    if not sess:
        return _synthetic_reply(channel, user_id, '当前还没有话题，直接说要做什么。')
    try:
        n = S.message_count(sid)
    except Exception:
        n = 0
    return _synthetic_reply(
        channel, user_id,
        f'当前话题：{_session_title(sess)}\n来源：{_session_src(sess)}\n消息：{n} 条\n'
        f'切换：/l 看全部，/n 开新的', session_id=sid)


def _handle_command(channel: str, user_id: str, text: str) -> Run | None:
    """微信里的命令。用户 2026-12-12：「尽量用少的字母」。

    所以主推 /l、/s3、/n、/r、/d、/st、/h；长的 /list、/switch 之类照旧认，
    不逼着老用户改习惯。命令前面不加斜杠也认（/s 3、/3、#3 都算切换）。
    """
    raw = (text or '').strip()
    low = raw.lower()
    if low in ('/h', '/help', 'help', '帮助', '?', '？'):
        return _synthetic_reply(channel, user_id, HELP_TEXT)
    # 光发 /l 或 /s 都当「列表」：/s 后面没跟号，用户多半是先想看有哪些
    if low in ('/l', '/ls', '/list', 'list', '/sessions', '会话', '列表', '对话',
               '/会话', '/列表', '/对话', '/s'):
        return _cmd_list(channel, user_id)
    # /s3、/s 3、/切3、/switch 3 —— 连写带空格都认
    m = re.match(r'^[/／]?(?:s|switch|切|切换|切到|打开)\s*#?(\d{1,3})$', low)
    if m:
        return _cmd_switch(channel, user_id, int(m.group(1)))
    # /3、#3：斜杠后面直接跟号的写法，同样切第 3 个（比 /s3 还少一个字母）
    m = re.fullmatch(r'[/／#](\d{1,3})', raw)
    if m:
        return _cmd_switch(channel, user_id, int(m.group(1)))
    if low in ('/n', '/new', 'new', '新话题', '新对话') or low.startswith(('/new ', '/n ')):
        parts = raw.split(None, 1)
        return _cmd_new(channel, user_id, parts[1].strip() if len(parts) > 1 else '')
    m = re.match(r'^(?:[/／](?:rename|r)|改名|重命名)\s*(.*)$', raw, re.I)
    if m:
        return _cmd_rename(channel, user_id, m.group(1).strip())
    if low in ('/d', '/del', '/delete', '删除', '删', '/删'):
        return _cmd_del(channel, user_id)
    if low in ('/st', '/status', '状态', '/状态'):
        return _cmd_status(channel, user_id)
    # 刚给过编号表，用户回个数字 —— 手机上最省事的切法
    if re.fullmatch(r'\d{1,3}', raw):
        return _cmd_switch(channel, user_id, int(raw), from_pick=True)
    return None


def _synthetic_reply(channel: str, user_id: str, text: str,
                     session_id: str | None = None) -> Run:
    """命令的回复。

    两条刻意的规矩：
      - **不写进会话历史**：列表/状态塞进上下文只会干扰模型；
      - **不为了一条回复去建会话**：没有话题就 session_id=''，/list 不该凭空
        造出一个空话题把用户的列表挤乱（这是第一版真犯过的错）。
    """
    sid = _current_sid(channel, user_id) if session_id is None else session_id
    sid = sid or ''
    r = Run('run_' + uuid.uuid4().hex[:16], sid, channel, user_id, None)
    r.push(E.ev_run_start(r.run_id, sid, None))
    r.push(E.ev_text(text))
    r.push(E.ev_run_end(r.run_id, E.END_OK, '', steps=0, elapsed_ms=0))
    r.reply = text
    return r


def _record_attachments(session_id: str, channel: str, atts: list) -> None:
    """把 IM 收到的附件登记进 attachments 表，交给 kb_sync 后台回灌。

    这里只登记不解析：解析要 OCR、要加载模型，必须放到后台线程里做，
    否则一条「发张截图问问」的消息会卡十几秒才回话。
    """
    if not atts:
        return
    try:
        ensure_schema()
        conn = S.get_conn()
        now = int(time.time())
        with S._lock:
            for a in atts:
                if not isinstance(a, dict):
                    continue
                p = str(a.get('path') or '')
                if not p:
                    continue
                try:
                    st = os.stat(p)
                    digest = hashlib.sha1(
                        f'{p}:{st.st_size}:{int(st.st_mtime)}'.encode()).hexdigest()[:16]
                except OSError:
                    continue
                conn.execute(
                    'INSERT OR REPLACE INTO attachments(id, session_id, channel, kind,'
                    ' name, path, size, sha256, ingested, created_at)'
                    ' VALUES(?,?,?,?,?,?,?,?,0,?)',
                    (digest, session_id, channel, str(a.get('kind') or 'file'),
                     str(a.get('name') or os.path.basename(p)), p,
                     int(a.get('size') or st.st_size), digest, now))
            conn.commit()
    except Exception:
        traceback.print_exc()


# --- 执行 -----------------------------------------------------------------

def _run_thread(r: Run, text: str, attachments: list | None,
                model: str | None, system_prompt: str | None) -> None:
    lock = _session_lock(r.session_id)
    try:
        # 同一会话串行执行：两个并发 run 会把历史写乱
        lock.acquire()
        last_persist = 0.0
        for ev in R.run(r.session_id, text, attachments=attachments,
                        unattended=True, model=model,
                        system_prompt=system_prompt):
            r.push(ev)
            now = time.time()
            if now - last_persist > 3 and len(r.events) - r.n_persisted > 20:
                last_persist = now
                _persist(r, final=False)
    except BaseException as e:  # noqa: BLE001 后台线程绝不能静默死掉
        traceback.print_exc()
        try:
            r.push(E.ev_error(f'{type(e).__name__}: {e}', 'exception'))
            r.push(E.ev_run_end(r.run_id, E.END_ERROR, 'exception'))
        except Exception:
            pass
    finally:
        with r.cond:
            r.done = True
            if r.status == 'running':
                r.status = 'completed'
            r.cond.notify_all()
        try:
            lock.release()
        except RuntimeError:
            pass
        with _runs_lock:
            _pending_count[r.session_id] = max(0, _pending_count.get(r.session_id, 1) - 1)
        _persist(r, final=True)


def start(channel: str, user_id: str, text: str, *,
          attachments: list | None = None,
          msg_id: str | None = None,
          model: str | None = None,
          system_prompt: str | None = None) -> dict:
    """投递一条 IM 消息，立刻返回 run_id。"""
    ensure_schema()
    channel = (channel or 'console').strip().lower()
    user_id = str(user_id or 'local').strip() or 'local'
    text = (text or '').strip()
    if not text and not attachments:
        return {'ok': False, 'error': '空消息'}

    # 幂等：IM 平台重发同一条消息时，不要重复执行
    if msg_id:
        conn = S.get_conn()
        row = conn.execute('SELECT run_id FROM im_inbox WHERE msg_id=?',
                           (str(msg_id),)).fetchone()
        if row:
            rid = row['run_id']
            with _runs_lock:
                r = _runs.get(rid)
            return {'ok': True, 'dedup': True, 'run_id': rid,
                    'session_id': r.session_id if r else None,
                    'status': r.status if r else 'unknown'}

    cmd_run = _handle_command(channel, user_id, text) if not attachments else None
    if cmd_run is not None:
        _register(cmd_run)
        return {'ok': True, 'run_id': cmd_run.run_id, 'session_id': cmd_run.session_id,
                'status': cmd_run.status, 'command': True}

    try:
        import quota as _quota
        _quota.check_session()
    except ImportError:
        pass
    except RuntimeError as e:
        return {'ok': False, 'error': str(e)}
    sid, created = _find_or_create(channel, user_id, text)
    with _session_locks_lock:
        n = _pending_count.get(sid, 0)
    if n >= MAX_QUEUE_PER_SESSION:
        return {'ok': False, 'error': '上几条还在处理，稍等一下再发。'}

    _record_attachments(sid, channel, attachments or [])

    run_id = 'run_' + uuid.uuid4().hex[:16]
    r = Run(run_id, sid, channel, user_id, msg_id)
    r.attachments = attachments or []
    _register(r)
    with _session_locks_lock:
        _pending_count[sid] = n + 1

    # 落库
    try:
        conn = S.get_conn()
        now = int(time.time())
        with S._lock:
            conn.execute(
                'INSERT INTO im_runs(run_id, session_id, channel, user_id, msg_id,'
                ' status, reply, n_events, delivered, created_at, updated_at)'
                ' VALUES(?,?,?,?,?,?,?,0,0,?,?)',
                (run_id, sid, channel, user_id, msg_id, 'running', '', now, now))
            if msg_id:
                conn.execute(
                    'INSERT OR REPLACE INTO im_inbox(msg_id, channel, user_id, run_id, created_at)'
                    ' VALUES(?,?,?,?,?)', (str(msg_id), channel, user_id, run_id, now))
            conn.commit()
    except Exception:
        traceback.print_exc()

    th = threading.Thread(target=_run_thread, daemon=True,
                          args=(r, text, attachments, model, system_prompt),
                          name=f'im-{run_id}')
    th.start()
    return {'ok': True, 'run_id': run_id, 'session_id': sid,
            'new_session': created, 'status': 'running'}


def _register(r: Run) -> None:
    with _runs_lock:
        _runs[r.run_id] = r


def get(run_id: str) -> Run | None:
    with _runs_lock:
        return _runs.get(run_id)


# --- 拉取 -----------------------------------------------------------------

def events(run_id: str, since: int = 0, timeout: float = 25.0,
           wait: bool = True) -> dict | None:
    """长轮询拉事件。超时返回空列表（不是错误），调用方继续循环即可。"""
    _prune()
    with _runs_lock:
        r = _runs.get(run_id)
    if r is None:
        # 进程重启过：从库里捞最终回复，整段补发，别让用户干等
        try:
            ensure_schema()
            conn = S.get_conn()
            row = conn.execute('SELECT * FROM im_runs WHERE run_id=?',
                               (run_id,)).fetchone()
        except Exception:
            row = None
        if not row:
            return None
        return {'events': [], 'cursor': int(row['n_events'] or 0),
                'total': int(row['n_events'] or 0),
                'done': True, 'status': row['status'], 'reason': 'restarted',
                'reply': row['reply'] or '', 'session_id': row['session_id'],
                'has_events': False}

    if not wait or timeout <= 0:
        d = r.snapshot(since)
        d['has_events'] = True
        return d

    deadline = time.time() + float(timeout)
    with r.cond:
        while len(r.events) <= int(since or 0) and not r.done:
            remain = deadline - time.time()
            if remain <= 0:
                break
            r.cond.wait(min(remain, 1.0))
    d = r.snapshot(since)
    d['has_events'] = True
    return d


def ack(run_id: str, index: int) -> bool:
    """回执：通道侧已把前 index 条事件投递到 IM。"""
    try:
        ensure_schema()
        conn = S.get_conn()
        with S._lock:
            conn.execute('UPDATE im_runs SET delivered=MAX(delivered, ?), updated_at=?'
                         ' WHERE run_id=?', (int(index), int(time.time()), run_id))
            conn.commit()
        return True
    except Exception:
        traceback.print_exc()
        return False


def pending(channel: str | None = None, limit: int = 20) -> list[dict]:
    """没投递完的 run（通道重启后补发用）。"""
    try:
        ensure_schema()
        conn = S.get_conn()
        stale = int(time.time()) - 120
        where = ('(delivered < n_events OR (status=? AND updated_at < ?))')
        if channel:
            rows = conn.execute(
                'SELECT * FROM im_runs WHERE channel=? AND ' + where +
                ' ORDER BY created_at ASC LIMIT ?',
                (channel, 'running', stale, int(limit))).fetchall()
        else:
            rows = conn.execute(
                'SELECT * FROM im_runs WHERE ' + where +
                ' ORDER BY created_at ASC LIMIT ?',
                ('running', stale, int(limit))).fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d['has_events'] = get(d['run_id']) is not None
            out.append(d)
        return out
    except Exception:
        traceback.print_exc()
        return []


def recent(limit: int = 20) -> list[dict]:
    try:
        ensure_schema()
        conn = S.get_conn()
        rows = conn.execute('SELECT run_id, session_id, channel, user_id, status,'
                            ' n_events, delivered, created_at, updated_at'
                            ' FROM im_runs ORDER BY created_at DESC LIMIT ?',
                            (int(limit),)).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []


def stats() -> dict:
    with _runs_lock:
        live = len(_runs)
        running = sum(1 for r in _runs.values() if not r.done)
    try:
        conn = S.get_conn()
        row = conn.execute('SELECT COUNT(*) AS n FROM im_runs').fetchone()
        total = int(row['n']) if row else 0
    except Exception:
        total = 0
    return {'channels': list(CHANNELS), 'live_runs': live,
            'running': running, 'total_runs': total}
