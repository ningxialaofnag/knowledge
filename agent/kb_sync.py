#!/usr/bin/env python3
"""agent/kb_sync.py — 知识回灌（施工计划 T3.8）。

目标：**只要在这个系统里说过的话，以后都搜得到**。
不管是网页对话框、微信、飞书还是 QQ 说的一句话，只要进了 agent.db，
就会被切成 6 条一组的小块写进知识中枢，`source` 带上渠道前缀，
以后检索时能按渠道过滤，也能一眼看出「这话是谁在哪说的」。

## 两路数据

1. **对话**：agent.db 的 messages 表。按会话读，6 条一块。
2. **附件**：attachments 表里 ingested=0 的文件。docx/pdf/xlsx/图片走
   doc_pipeline.ingest_file（图片自动 OCR），入库后标记 ingested=1。

## 三个约束

- **增量**：按 `sessions.kb_cursor` 只扫新消息；块内容再用 sha1 判一次，
  内容没变就不重嵌（活跃会话每次只重嵌最后那块）。
- **不抢机器**：工作时段（周一至五 08:30-12:00、14:30-18:00）每轮最多
  20 块并放慢节奏；其余时间放开到 200 块。嵌入是 CPU 活，这里必须让路给
  正在等着要文件的人。
- **幂等**：块 ID = sha1(source + 内容)，同一个 source 重写自动覆盖，
  重启、重跑都不会产生重复条目。

## 用法

    ./venv/bin/python agent/kb_sync.py --once     # 跑一轮（cron/调试用）
    ./venv/bin/python agent/kb_sync.py --stats    # 看进度
    app.py 启动时会调 start_daemon()，每 90 秒跑一轮

"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
import traceback

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import config
from agent import session as S

CHUNK_MSGS = 6
STATE_FILE = os.path.join(getattr(config, 'AGENT_HOME', 'data/agent'), 'kb_sync_state.json')

CHANNEL_LABEL = {
    'web': '网页', 'wechat': '微信', 'qq': 'QQ', 'feishu': '飞书',
    'wecom': '企微', 'console': '终端', 'telegram': 'TG',
}

# 业务时段：嵌入让路
_BUSY_WINDOWS = ((8 * 60 + 30, 12 * 60), (14 * 60 + 30, 18 * 60))
CAP_BUSY = 20
CAP_IDLE = 200

_daemon_started = False
_daemon_lock = threading.Lock()
_run_lock = threading.Lock()


# --- 状态文件 -------------------------------------------------------------

def _load_state() -> dict:
    try:
        with open(STATE_FILE, encoding='utf-8') as f:
            d = json.load(f)
        if isinstance(d, dict):
            d.setdefault('chunks', {})
            d.setdefault('attachments', {})
            d.setdefault('runs', 0)
            d.setdefault('last_run', 0)
            return d
    except Exception:
        pass
    return {'chunks': {}, 'attachments': {}, 'runs': 0, 'last_run': 0}


def _save_state(st: dict) -> None:
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + '.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(st, f, ensure_ascii=False)
        os.replace(tmp, STATE_FILE)
    except Exception:
        traceback.print_exc()


# --- 时段与配额 -----------------------------------------------------------

def is_busy_now(ts: float | None = None) -> bool:
    t = time.localtime(ts or time.time())
    if t.tm_wday >= 5:          # 周六周日全天可跑
        return False
    minute = t.tm_hour * 60 + t.tm_min
    return any(a <= minute < b for a, b in _BUSY_WINDOWS)


def cap_for_now() -> int:
    return CAP_BUSY if is_busy_now() else CAP_IDLE


# --- 对话回灌 -------------------------------------------------------------

def _role_label(role: str) -> str:
    return {'user': '用户', 'assistant': '助手'}.get(role, role)


def _msg_text(m: dict) -> str:
    """取一条消息的可检索正文。工具结果不入语料——太长、且是过程不是结论。"""
    if m.get('role') not in ('user', 'assistant'):
        return ''
    text = (m.get('content') or '').strip()
    if m.get('attachments'):
        names = [str(a.get('name') or '') for a in m['attachments'] if isinstance(a, dict)]
        names = [n for n in names if n]
        if names:
            text = (text + f'（附件：{"、".join(names)}）').strip()
    return text


def _day_of(ts: int) -> str:
    return time.strftime('%Y-%m-%d', time.localtime(ts or time.time()))


def _source_of(channel: str, day: str, sid: str, k: int) -> str:
    label = CHANNEL_LABEL.get(channel, channel or '未知')
    return f'对话/{label}/{day}#{sid.replace("s_", "")[:8]}-{k:02d}'


def sync_conversations(st: dict, cap: int) -> dict:
    """把新对话切块入库。返回 {'chunks': n, 'skipped': n, 'sessions': n}。"""
    out = {'chunks': 0, 'skipped': 0, 'sessions': 0, 'errors': 0}
    try:
        sessions = S.list_sessions(None, limit=500)
    except Exception:
        traceback.print_exc()
        return out

    import wiki_engine as wiki

    for sess in sessions:
        if out['chunks'] >= cap:
            break
        sid = sess['id']
        channel = sess.get('channel') or 'web'
        cursor = int(sess.get('kb_cursor') or 0)
        try:
            msgs = S.get_messages(sid)
        except Exception:
            out['errors'] += 1
            continue
        usable = [m for m in msgs if _msg_text(m)]
        if not usable:
            continue
        max_seq = max(int(m['seq']) for m in usable)
        if max_seq <= cursor:
            continue
        out['sessions'] += 1

        # 按 6 条一块切；块下标按「可用消息」的序号对齐，追加消息不会错位
        touched = 0
        for k in range(0, len(usable), CHUNK_MSGS):
            if out['chunks'] >= cap:
                break
            part = usable[k:k + CHUNK_MSGS]
            # 最后一块还没攒满、且已入库过，就跳过（等它长齐再重嵌）
            if len(part) < CHUNK_MSGS and k + len(part) < len(usable):
                continue
            lines = []
            for m in part:
                t = time.strftime('%m-%d %H:%M', time.localtime(m.get('created_at') or time.time()))
                lines.append(f'[{t}] {_role_label(m["role"])}: {_msg_text(m)}')
            text = '\n'.join(lines)
            if len(text.strip()) < 12:
                continue
            day = _day_of(part[0].get('created_at') or 0)
            source = _source_of(channel, day, sid, k // CHUNK_MSGS)
            h = hashlib.sha1(text.encode('utf-8')).hexdigest()[:16]
            if st['chunks'].get(source) == h:
                out['skipped'] += 1
                continue
            try:
                wiki.ingest(text, source, 'conversation', {
                    'session': sid, 'channel': channel,
                    'messages': len(part), 'auto': 'kb_sync',
                })
                st['chunks'][source] = h
                out['chunks'] += 1
                touched += 1
            except Exception as e:
                out['errors'] += 1
                log.warning('回灌失败 %s: %s', source, e)

        if touched or max_seq > cursor:
            try:
                S.set_kb_cursor(sid, max_seq)
            except Exception:
                traceback.print_exc()
    return out


# --- 附件回灌 -------------------------------------------------------------

_EXT_OK = {'.md', '.markdown', '.txt', '.csv', '.docx', '.doc', '.pdf',
           '.pptx', '.ppt', '.xlsx', '.xls',
           '.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp'}


def sync_attachments(st: dict, limit: int = 8) -> dict:
    """把 IM/网页上传的附件解析入库，成功的打上 ingested=1。"""
    out = {'ingested': 0, 'failed': 0}
    try:
        conn = S.get_conn()
        rows = conn.execute(
            'SELECT id, session_id, channel, kind, name, path, size FROM attachments'
            ' WHERE ingested=0 ORDER BY created_at ASC LIMIT ?', (int(limit),)).fetchall()
    except Exception:
        traceback.print_exc()
        return out
    if not rows:
        return out

    import doc_pipeline

    for row in rows:
        a = dict(row)
        p = a.get('path') or ''
        ext = os.path.splitext(p)[1].lower()
        ok = False
        if not os.path.isfile(p):
            ok = True  # 文件没了就别再试，标记掉免得永远卡在队列里
        elif ext not in _EXT_OK:
            ok = True
        else:
            try:
                # keep_original=True：ingest_file 给这批内容记的 source 是
                # `YYYY-MM/<文件名>`（相对工作文档目录）。以前传 False，原件只留在
                # data/agent/attachments/ 下，索引里那条 source 在盘上永远不存在 ——
                # 表现为「检索得到、点开说文档不存在」，而且每跑一次体检就多一条
                # 「库跟盘不一致」的幽灵来源（2026-12-12 审计实测）。
                r = doc_pipeline.ingest_file(p, keep_original=True,
                                             allow_ocr=not is_busy_now())
                ok = bool(r.get('ok'))
                if not ok:
                    log.warning('附件解析失败 %s: %s', a.get('name'), r.get('error'))
            except Exception as e:
                log.warning('附件入库异常 %s: %s', a.get('name'), e)
        if ok:
            out['ingested'] += 1
        else:
            out['failed'] += 1
        try:
            with S._lock:
                conn.execute('UPDATE attachments SET ingested=? WHERE id=?',
                             (1 if ok else 0, a['id']))
                conn.commit()
        except Exception:
            traceback.print_exc()
    return out


# --- 入口 -----------------------------------------------------------------

log = None


def _get_log():
    global log
    if log is None:
        import rag_utils as ru
        log = ru.log
    return log


def run_once(cap: int | None = None, att_limit: int = 8) -> dict:
    """跑一轮回灌。带进程内互斥，重复调用直接返回 0。"""
    global log
    _get_log()
    if not _run_lock.acquire(blocking=False):
        return {'skipped': 'already_running'}
    try:
        st = _load_state()
        n = cap if cap is not None else cap_for_now()
        conv = sync_conversations(st, n)
        att = sync_attachments(st, att_limit)
        st['runs'] = int(st.get('runs') or 0) + 1
        st['last_run'] = int(time.time())
        _save_state(st)
        total = conv.get('chunks', 0) + att.get('ingested', 0)
        if total:
            log.info('知识回灌：对话 %s 块、附件 %s 个（跳过 %s 块已是最新）',
                     conv.get('chunks'), att.get('ingested'), conv.get('skipped'))
        return {'conversations': conv, 'attachments': att, 'cap': n}
    finally:
        _run_lock.release()


def start_daemon(interval: int = 90) -> bool:
    """在应用进程里起一个后台线程，定期回灌。重复调用无副作用。"""
    global _daemon_started
    with _daemon_lock:
        if _daemon_started:
            return False
        _daemon_started = True

    def loop():
        time.sleep(20)  # 起来先让主流程把模型/索引加载完
        while True:
            try:
                run_once()
            except Exception:
                traceback.print_exc()
            time.sleep(max(30, int(interval)))

    th = threading.Thread(target=loop, daemon=True, name='kb-sync')
    th.start()
    return True


def stats() -> dict:
    st = _load_state()
    try:
        conn = S.get_conn()
        sess_total = conn.execute('SELECT COUNT(*) n FROM sessions').fetchone()['n']
        att_pending = conn.execute(
            'SELECT COUNT(*) n FROM attachments WHERE ingested=0').fetchone()['n']
        att_total = conn.execute('SELECT COUNT(*) n FROM attachments').fetchone()['n']
    except Exception:
        sess_total = att_pending = att_total = -1
    return {
        'chunk_sources': len(st.get('chunks') or {}),
        'runs': st.get('runs'),
        'last_run': st.get('last_run'),
        'busy_now': is_busy_now(),
        'cap_now': cap_for_now(),
        'sessions': sess_total,
        'attachments': att_total,
        'attachments_pending': att_pending,
    }


if __name__ == '__main__':
    import sys
    args = sys.argv[1:]
    if '--stats' in args:
        print(json.dumps(stats(), ensure_ascii=False, indent=2))
        sys.exit(0)
    cap = None
    for a in args:
        if a.startswith('--cap='):
            cap = int(a.split('=', 1)[1])
    t0 = time.time()
    r = run_once(cap=cap)
    print(json.dumps(r, ensure_ascii=False, indent=2))
    print(f'耗时 {time.time() - t0:.1f}s')
