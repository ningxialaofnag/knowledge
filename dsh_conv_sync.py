#!/usr/bin/env python3
"""dsh_conv_sync.py — DSH 会话 / DSH↔小蜜总线消息 → 知识中枢「对话记录」

产出两样东西：
  1. 落盘：data/conversations/YYYY-MM-DD.json
     —— 按天一个文件，与既有对话库同格式（session/seq/role/time/ts/text），
        OpenClaw 的对话已在里面，DSH 的追加进去（session 前缀 dsh:），互不覆盖。
  2. 入库：按「会话×天」切成 6 条一组的块，source = 对话/dsh/{day}#{sid8}-{k}，
     只用内容哈希判变化，活跃会话每次只重嵌最后 1 块。

用法：
  ./venv/bin/python dsh_conv_sync.py            # 增量同步 + 入库
  ./venv/bin/python dsh_conv_sync.py --no-ingest # 只落盘不向量化
  ./venv/bin/python dsh_conv_sync.py --stats     # 只看进度
"""
import os, sys, json, glob, hashlib, subprocess, time
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)
os.environ.setdefault('HF_HUB_OFFLINE', '1')
sys.path.insert(0, BASE)

import config
import rag_utils as ru

DSH_HOME = os.environ.get('DSH_HOME') or os.path.join(config.DSH_HOME, '.dsh')
SESSIONS_DIR = os.path.join(DSH_HOME, 'sessions')
CONV_DIR = config.CONV_DIR
STATE = os.path.join(config.DATA_DIR, 'dsh_conv_state.json')
BUS_LOG = config.WB_BUS_LOG
CHUNK_MSGS = 6
MAX_TEXT = 4000
# 系统注入的噪音（时间戳标记、压缩提示、记忆快照）不进语料
NOISE_PREFIXES = (
    'Time sampled', 'dcp:', '[MNEMON', '<system-reminder>', '[System]', '[Subagent',
    'Current working directory:', 'Environment:', 'You are the root agent',
)


def is_noise(text):
    t = (text or '').lstrip()
    return any(t.startswith(p) for p in NOISE_PREFIXES)


def load_state():
    s = ru.read_json(STATE, None)
    if not isinstance(s, dict):
        s = {}
    s.setdefault('sessions', {})   # sid -> lastSeq
    s.setdefault('chunks', {})     # source -> content hash
    s.setdefault('bus_seen', 0)    # 总线已处理到第几条
    return s


def save_state(s):
    ru.write_json(STATE, s)


def extract_parts(content):
    """取出 text 片段（跳过 reasoning / tool-call / 图片）。"""
    out = []
    if isinstance(content, str):
        return [content]
    if not isinstance(content, list):
        return out
    for x in content:
        if not isinstance(x, dict):
            continue
        if x.get('type') == 'text' and x.get('text'):
            out.append(x['text'])
    return out


def read_session_events(path):
    try:
        p = subprocess.run(['zstd', '-dc', path], capture_output=True, timeout=120)
        raw = p.stdout.decode('utf-8', 'ignore')
    except Exception as e:
        ru.log.warning('读取会话失败 %s: %s', path, e)
        return []
    evs = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            evs.append(json.loads(line))
        except Exception:
            continue
    return evs


def collect_messages(evs):
    """按 seq 顺序取 user/assistant 的文本消息。"""
    msgs = []
    for e in evs:
        t = e.get('type')
        if t not in ('user/message', 'assistant/message'):
            continue
        d = e.get('data') or {}
        if t == 'user/message':
            role = 'user'
            content = d.get('content')
            src = (d.get('source') or {}).get('kind')
            if src in ('system', 'tool'):
                continue
            parts = extract_parts(content)
        else:
            role = 'assistant'
            m = d.get('message') or {}
            parts = extract_parts(m.get('content'))
        text = '\n'.join(p.strip() for p in parts if p and p.strip()).strip()
        if not text:
            continue
        if is_noise(text):
            continue
        ts = e.get('time') or 0
        msgs.append({
            'seq': e.get('seq'),
            'ts': ts,
            'role': role,
            'text': text[:MAX_TEXT],
        })
    msgs.sort(key=lambda m: (m['ts'] or 0, m['seq'] or 0))
    return msgs


def day_of(ts_ms):
    try:
        dt = datetime.fromtimestamp(ts_ms / 1000) if ts_ms > 1e11 else datetime.fromtimestamp(ts_ms)
    except Exception:
        return None
    return dt.strftime('%Y-%m-%d'), dt.strftime('%H:%M:%S')


def append_to_day(day, entries):
    """把条目并进按天文件（按 session+seq 去重，按 ts 排序）。返回新增条数。"""
    os.makedirs(CONV_DIR, exist_ok=True)
    path = os.path.join(CONV_DIR, f'{day}.json')
    existing = ru.read_json(path, []) or []
    if not isinstance(existing, list):
        existing = []
    seen = {(m.get('session'), m.get('seq')) for m in existing if isinstance(m, dict)}
    n = 0
    for m in entries:
        if (m['session'], m['seq']) in seen:
            continue
        existing.append(m)
        seen.add((m['session'], m['seq']))
        n += 1
    if n:
        existing.sort(key=lambda x: x.get('ts', 0) or 0)
        ru.write_json(path, existing)
    return n


def sync_sessions(state, verbose=True):
    files = sorted(glob.glob(os.path.join(SESSIONS_DIR, '*', 'session-*', 'session.v4.jsonl.zstd')),
                   key=lambda p: os.path.getmtime(p), reverse=True)
    touched = {}   # (day, sid) -> [msg...]
    total_new = 0
    for f in files:
        sid = os.path.basename(os.path.dirname(f))
        last = state['sessions'].get(sid, -1)
        try:
            mt = os.path.getmtime(f)
        except OSError:
            continue
        # 便宜的短路：文件没变且已处理过就跳过
        if last >= 0 and mt <= state['sessions'].get(sid + ':mtime', 0):
            continue
        evs = read_session_events(f)
        if not evs:
            continue
        msgs = collect_messages(evs)
        if not msgs:
            state['sessions'][sid + ':mtime'] = mt
            continue
        fresh = [m for m in msgs if (m['seq'] or 0) > last]
        # 首次见到的老会话：全部收（last = -1）
        if not fresh:
            state['sessions'][sid + ':mtime'] = mt
            continue
        by_day = {}
        for m in fresh:
            dm = day_of(m['ts'])
            if not dm:
                continue
            day, hhmmss = dm
            by_day.setdefault(day, []).append({
                'session': 'dsh:' + sid.replace('session-', '')[:13],
                'seq': m['seq'], 'role': m['role'], 'time': hhmmss,
                'ts': m['ts'], 'text': m['text'],
            })
        for day, entries in by_day.items():
            n = append_to_day(day, entries)
            total_new += n
            touched.setdefault((day, 'dsh:' + sid.replace('session-', '')[:13]), []).extend(entries)
        state['sessions'][sid] = max(m['seq'] or 0 for m in msgs)
        state['sessions'][sid + ':mtime'] = mt
    if verbose:
        print(f'[sessions] 新增 {total_new} 条消息，涉及 {len(touched)} 个会话日')
    return touched, total_new



def prune_noise(verbose=True):
    """把已经写进按天文件的系统噪音条目清掉（一次性/幂等）。"""
    n = 0
    for path in sorted(glob.glob(os.path.join(CONV_DIR, '*.json'))):
        msgs = ru.read_json(path, []) or []
        if not isinstance(msgs, list):
            continue
        keep = [m for m in msgs if not (isinstance(m, dict) and is_noise(m.get('text', '')))]
        if len(keep) != len(msgs):
            n += len(msgs) - len(keep)
            ru.write_json(path, keep)
    if verbose and n:
        print(f'[prune] 清掉 {n} 条系统噪音')
    return n


def sync_bus(state, verbose=True):
    """DSH ↔ 小蜜 的总线消息也按天落盘。"""
    if not os.path.exists(BUS_LOG):
        return {}
    try:
        lines = [l for l in open(BUS_LOG, encoding='utf-8').read().splitlines() if l.strip()]
    except Exception:
        return {}
    start = int(state.get('bus_seen') or 0)
    if start >= len(lines):
        return {}
    by_day = {}
    for line in lines[start:]:
        try:
            m = json.loads(line)
        except Exception:
            continue
        ts = 0
        try:
            ts = int(datetime.strptime(m['at'][:19], '%Y-%m-%dT%H:%M:%S').timestamp() * 1000)
        except Exception:
            ts = int(time.time() * 1000)
        day, hhmmss = day_of(ts)
        who = '小蜜' if m.get('from') == 'xiaomi' else 'DSH'
        text = (m.get('subject') or '').strip()
        body = (m.get('body') or '').strip()
        by_day.setdefault(day, []).append({
            'session': 'bus', 'seq': abs(hash(m.get('id') or '')) % 10 ** 9,
            'role': 'user' if who == '小蜜' else 'assistant',
            'time': hhmmss, 'ts': ts,
            'text': (f"[{who}] {text}\n{body}" if text else f"[{who}] {body}")[:MAX_TEXT],
        })
    n = 0
    for day, entries in by_day.items():
        n += append_to_day(day, entries)
    state['bus_seen'] = len(lines)
    if verbose and n:
        print(f'[bus] 新增 {n} 条总线消息')
    return by_day



# config.XIAOMI_OPS 已经由 APPS_ROOT 派生并可用 RAG_XIAOMI_OPS 覆盖；
# 2026-12-07 审计前这里写死 /vol2/@appdata/...，换盘就静默同步不到小蜜的对话。
XIAOMI_CONV_DIR = os.path.join(config.XIAOMI_OPS, 'exchange', 'conversations')


def sync_xiaomi(state, verbose=True):
    """小蜜那边导出的对话（按天 JSON 数组）也并进来，session 记 xiaomi:<日期>。
    对方只要把文件写到 XIAOMI_CONV_DIR/YYYY-MM-DD.json 即可，格式 [{role,time,text,id?}]。"""
    if not os.path.isdir(XIAOMI_CONV_DIR):
        return 0
    n = 0
    for f in sorted(glob.glob(os.path.join(XIAOMI_CONV_DIR, '*.json'))):
        day = os.path.basename(f)[:-5]
        if not day.startswith('20'):
            continue
        try:
            arr = json.load(open(f, encoding='utf-8'))
        except Exception:
            continue
        if not isinstance(arr, list):
            continue
        entries = []
        for i, m in enumerate(arr):
            if not isinstance(m, dict):
                continue
            text = (m.get('text') or m.get('content') or '').strip()
            if not text or is_noise(text):
                continue
            hh = m.get('time') or '00:00:00'
            try:
                ts = int(datetime.strptime(f'{day} {hh}', '%Y-%m-%d %H:%M:%S').timestamp() * 1000)
            except Exception:
                ts = 0
            entries.append({
                'session': 'xiaomi', 'seq': m.get('id') or i,
                'role': m.get('role') or 'user', 'time': hh, 'ts': ts,
                'text': text[:MAX_TEXT],
            })
        n += append_to_day(day, entries)
    if verbose and n:
        print(f'[xiaomi] 新增 {n} 条')
    return n


def chunk_and_ingest(state, verbose=True):
    """按 会话×天 切块入库；内容哈希不变就跳过。
    先算「待入库清单」（不加载模型），空则直接返回——空闲轮次 0 模型开销。"""
    files = sorted(glob.glob(os.path.join(CONV_DIR, '*.json')))
    pending = []
    for path in files:
        day = os.path.basename(path)[:-5]
        if not day.startswith('20'):
            continue
        msgs = ru.read_json(path, []) or []
        if not isinstance(msgs, list) or not msgs:
            continue
        groups = {}
        for m in msgs:
            if not isinstance(m, dict):
                continue
            sid = m.get('session') or ''
            if not (sid.startswith('dsh:') or sid in ('bus', 'xiaomi')):
                continue
            groups.setdefault(sid, []).append(m)
        for sid, arr in groups.items():
            arr.sort(key=lambda x: (x.get('ts') or 0, x.get('seq') or 0))
            tag = ('bus' if sid == 'bus' else ('xm' if sid == 'xiaomi' else sid.replace('dsh:', '')[:8]))
            for k in range(0, len(arr), CHUNK_MSGS):
                part = arr[k:k + CHUNK_MSGS]
                text = '\n'.join(
                    f"[{p.get('time', '')}] {'用户' if p.get('role') == 'user' else '助手'}: {p.get('text', '')}"
                    for p in part)
                if len(text.strip()) < 20:
                    continue
                source = f'对话/dsh/{day}#{tag}-{k // CHUNK_MSGS:02d}'
                h = hashlib.sha1(text.encode('utf-8')).hexdigest()[:16]
                if state['chunks'].get(source) == h:
                    continue
                pending.append((source, text, h, {'day': day, 'session': sid, 'start': k, 'messages': len(part)}))
    if not pending:
        if verbose:
            print('[ingest] 没有新块')
        return 0
    if verbose:
        print(f'[ingest] 待写入 {len(pending)} 块，加载模型 ...', flush=True)
    import wiki_engine as wiki
    for i, (source, text, h, meta) in enumerate(pending, 1):
        wiki.ingest(text, source, 'conversation', meta)
        state['chunks'][source] = h
        if i % 20 == 0:
            save_state(state)
            if verbose:
                print(f'  已入库 {i} 块 ...', flush=True)
    if verbose:
        print(f'[ingest] 本次写入 {len(pending)} 块')
    return len(pending)


def _single_instance():
    """单实例锁。

    cron 每 3 分钟起一次；入库期间 LanceDB 写锁被分片任务占着时，一次同步可能拖到
    好几分钟。之前没有互斥 → 进程层层叠加（2026-12-06 实测 5 个同时在跑），
    每个都往 documents 表追加碎片、互相抢写锁，越跑越慢。这里拿不到锁就安静退出。
    """
    try:
        import fcntl
        lock_path = os.path.join(config.DATA_DIR, '.dsh_conv_sync.lock')
        fh = open(lock_path, 'a+')
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return None
        return fh          # 进程存活期间一直持有，退出时自动释放
    except OSError:
        return None        # 拿不到锁文件不阻断主流程（退化为无锁跑）


def main():
    args = set(sys.argv[1:])
    lock = _single_instance()
    if lock is None:
        if '--quiet' not in args:
            print('[skip] 已有同步在跑，本次退出', flush=True)
        return
    state = load_state()
    t0 = time.time()
    prune_noise(verbose='--quiet' not in args)
    touched, new_msgs = sync_sessions(state, verbose='--quiet' not in args)
    sync_bus(state, verbose='--quiet' not in args)
    sync_xiaomi(state, verbose='--quiet' not in args)
    save_state(state)
    if '--no-ingest' not in args:
        chunk_and_ingest(state, verbose='--quiet' not in args)
        save_state(state)
    if '--stats' in args or '--quiet' not in args:
        known = len([k for k in state['chunks']])
        print(f'[done] {time.time() - t0:.1f}s  会话 {len(state["sessions"]) // 2} 个  '
              f'已入库块 {known}  新消息 {new_msgs}')


if __name__ == '__main__':
    main()
