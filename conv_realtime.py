#!/usr/bin/env python3
"""对话实时同步: 自动增量同步到知识库(防丢失)

使用 SQLite 在线备份 API(包含 WAL), 避免直接 copy 主库丢失最新事务。
"""
import os, sys, json, sqlite3, shutil, time, tempfile
from datetime import datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('HF_HUB_OFFLINE', '1')

import config
import rag_utils as ru

AGENT_DB = config.AGENT_DB
BASE = os.path.dirname(os.path.abspath(__file__))
CONV_DIR = config.CONV_DIR
STATE = os.path.join(config.DATA_DIR, 'conv_rt_state.json')
LOCK = os.path.join(config.DATA_DIR, '.conv_sync.lock')


def load_state():
    s = ru.read_json(STATE, None)
    if isinstance(s, dict):
        s.setdefault('synced', [])
        return s
    return {'synced': [], 'last_run': None, 'total': 0}


def save_state(s):
    # 限制状态文件无限增长, 仅保留最近 20 万条去重键
    if len(s.get('synced', [])) > 200000:
        s['synced'] = sorted(set(s['synced']))[-200000:]
    ru.write_json(STATE, s)


def extract_text(msg):
    if not isinstance(msg, dict):
        return ''
    c = msg.get('content')
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return '\n'.join(x.get('text', '') for x in c
                         if isinstance(x, dict) and x.get('type') == 'text')
    return ''


def _snapshot_db(tmp):
    """优先 SQLite 在线备份(含 WAL), 失败再退回文件拷贝。"""
    try:
        src = sqlite3.connect(f'file:{AGENT_DB}?mode=ro', uri=True, timeout=10)
        src.execute('PRAGMA temp_store=MEMORY')
        dst = sqlite3.connect(tmp)
        with dst:
            src.backup(dst)
        dst.close()
        src.close()
        return True
    except Exception as e:
        ru.log.warning('SQLite 在线备份失败, 回退文件拷贝: %s', e)
        try:
            shutil.copy2(AGENT_DB, tmp)
            for suffix in ('-wal', '-shm'):
                if os.path.exists(AGENT_DB + suffix):
                    shutil.copy2(AGENT_DB + suffix, tmp + suffix)
            return True
        except Exception as e2:
            ru.log.error('复制对话数据库失败: %s', e2)
            return False


def sync_incremental(verbose=False):
    if not os.path.exists(AGENT_DB):
        if verbose:
            print(f'对话数据库不存在: {AGENT_DB}')
        return 0
    os.makedirs(config.DATA_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=config.DATA_DIR, prefix='.agent_rt_', suffix='.sqlite')
    os.close(fd)
    try:
        if not _snapshot_db(tmp):
            return 0
        try:
            c = sqlite3.connect(tmp)
            c.execute('PRAGMA temp_store=MEMORY')
            rows = c.execute(
                'SELECT session_id, seq, event_json, created_at FROM transcript_events '
                'ORDER BY created_at ASC').fetchall()
            c.close()
        except Exception as e:
            ru.log.error('读取对话事件失败: %s', e)
            return 0
    finally:
        for suffix in ('', '-wal', '-shm'):
            try:
                os.unlink(tmp + suffix)
            except OSError:
                pass

    state = load_state()
    synced = set(state['synced'])
    new_by_day = {}
    for sid, seq, ej, ts in rows:
        key = f'{sid}:{seq}'
        if key in synced:
            continue
        try:
            ev = json.loads(ej)
        except (TypeError, json.JSONDecodeError):
            continue
        if ev.get('type') != 'message':
            continue
        msg = ev.get('message') or {}
        role = msg.get('role')
        if role not in ('user', 'assistant'):
            continue
        text = extract_text(msg).strip()
        if not text or len(text) < 2:
            continue
        if text.startswith('[System]') or text.startswith('[Subagent Task]'):
            continue
        try:
            dt = datetime.fromtimestamp(ts / 1000) if ts > 1e11 else datetime.fromtimestamp(ts)
        except (ValueError, OSError, OverflowError):
            continue
        day = dt.strftime('%Y-%m-%d')
        new_by_day.setdefault(day, []).append({
            'session': sid, 'seq': seq, 'role': role,
            'time': dt.strftime('%H:%M:%S'), 'ts': ts, 'text': text[:4000],
        })
        synced.add(key)

    if not new_by_day:
        state['last_run'] = time.strftime('%Y-%m-%d %H:%M:%S')
        save_state(state)
        if verbose:
            print('没有新对话')
        return 0

    os.makedirs(CONV_DIR, exist_ok=True)
    total_new = 0
    for day, msgs in new_by_day.items():
        path = os.path.join(CONV_DIR, f'{day}.json')
        existing = ru.read_json(path, []) or []
        if not isinstance(existing, list):
            existing = []
        seen = {(m.get('session'), m.get('seq')) for m in existing if isinstance(m, dict)}
        for m in msgs:
            if (m['session'], m['seq']) not in seen:
                existing.append(m)
                seen.add((m['session'], m['seq']))
                total_new += 1
        existing.sort(key=lambda x: x.get('ts', 0))
        ru.write_json(path, existing)

    state['synced'] = sorted(synced)
    state['last_run'] = time.strftime('%Y-%m-%d %H:%M:%S')
    state['total'] = len(synced)
    save_state(state)
    if verbose:
        print(f'新增对话 {total_new} 条')
    return total_new


def ingest_to_kb(limit=20):
    """把新对话摄入向量库(按天整体替换, 统一 source 命名)。"""
    import wiki_engine as wiki
    state = load_state()
    done = set(state.get('ingested', []))
    cnt = 0
    if not os.path.isdir(CONV_DIR):
        return 0
    for f in sorted(os.listdir(CONV_DIR)):
        if not f.endswith('.json'):
            continue
        day = f[:-5]
        if day in done:
            continue
        msgs = ru.read_json(os.path.join(CONV_DIR, f), []) or []
        lines = [f"[{m.get('time', '')}] {'用户' if m.get('role') == 'user' else '助手'}: "
                 f"{m.get('text', '')}" for m in msgs if isinstance(m, dict)]
        if not lines:
            continue
        # 清理历史遗留的 "对话/日期#0" 命名
        try:
            wiki.delete_sources_like(f'对话/{day}#')
        except Exception as e:
            ru.log.warning('清理旧对话向量失败 %s: %s', day, e)
        wiki.ingest('\n'.join(lines), f'对话/{day}', 'conversation',
                    {'day': day, 'messages': len(msgs)})
        state.setdefault('ingested', []).append(day)
        cnt += 1
        if cnt >= limit:
            break
    save_state(state)
    return cnt


if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'sync'
    with ru.FileLock(LOCK, timeout=120):
        if mode == 'sync':
            n = sync_incremental(verbose=True)
            print(f'同步完成: {n} 条新对话')
        elif mode == 'full':
            n = sync_incremental(verbose=True)
            c = ingest_to_kb(50)
            print(f'同步{n}条, 摄入{c}天')
        else:
            st = load_state()
            print(f"上次同步: {st.get('last_run')}, 累计{st.get('total', 0)}条")
