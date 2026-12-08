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


# --- 会话解析 -------------------------------------------------------------

def _find_or_create(channel: str, user_id: str, text: str) -> tuple[str, bool]:
    sess = S.find_session(channel, user_id)
    if sess:
        return sess['id'], False
    sid = S.create_session(channel, user_id, title=(text or '')[:30])
    return sid, True


def _reset_session(channel: str, user_id: str) -> str:
    old = S.find_session(channel, user_id)
    if old:
        S.archive_session(old['id'])
    return S.create_session(channel, user_id, title='')


# --- 命令 -----------------------------------------------------------------

HELP_TEXT = """我是知识中枢的办公助手，可以直接在聊天里发指令：

· 写文件：写一份档案归档通知 / 做一份二期建设方案
· 改文件：把这份报告改得更正式（连文件一起发）
· 做材料：做 8 页汇报 PPT / 出个资产台账 Excel
· 查资料：去年采购制度里验收怎么规定的

其它命令：
/new    开一个新话题（当前话题归档）
/help   看这份说明
/status 看当前话题状态"""


def _handle_command(channel: str, user_id: str, text: str) -> Run | None:
    cmd = text.strip().lower()
    if cmd in ('/help', 'help', '帮助'):
        return _synthetic_reply(channel, user_id, HELP_TEXT)
    if cmd in ('/new', '新话题'):
        sid = _reset_session(channel, user_id)
        return _synthetic_reply(channel, user_id, '好，开新话题。之前聊的已归档，需要的话我还能翻出来。',
                                session_id=sid)
    if cmd in ('/status', '状态'):
        sess = S.find_session(channel, user_id)
        if not sess:
            return _synthetic_reply(channel, user_id, '当前还没有话题。')
        n = S.message_count(sess['id'])
        return _synthetic_reply(
            channel, user_id,
            f'当前话题：{sess.get("title") or "（未命名）"}\n消息数：{n}\n会话号：{sess["id"]}')
    return None


def _synthetic_reply(channel: str, user_id: str, text: str,
                     session_id: str | None = None) -> Run:
    sid = session_id or (_find_or_create(channel, user_id, text)[0])
    r = Run('run_' + uuid.uuid4().hex[:16], sid, channel, user_id, None)
    try:
        S.append_message(sid, 'user', text[:200])
        S.append_message(sid, 'assistant', text)
    except Exception:
        traceback.print_exc()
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
