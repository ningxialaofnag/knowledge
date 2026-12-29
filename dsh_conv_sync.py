#!/usr/bin/env python3
"""dsh_conv_sync.py — DSH 会话 / DSH↔小蜜总线消息 → 知识中枢「对话记录」

产出两样东西：
  1. 落盘：data/conversations/YYYY-MM-DD.json
     —— 按天一个文件，与既有对话库同格式（session/seq/role/time/ts/text），
        OpenClaw 的对话已在里面，DSH 的追加进去（session 前缀 dsh:），互不覆盖。
  2. 入库：按「会话×天」切成 6 条一组的块，按来源分前缀（与写作取素材的
     convfetch.SOURCE_ALIASES 对齐）：DSH → 对话/dsh/{day}#{sid8}-{k}，
     豆包 → 对话/豆包/{day}#db{hash6}-{k}，小蜜/WorkBuddy → 对话/xiaomi/{day}#xm{sid6}-{k}。
     只用内容哈希判变化，活跃会话每次只重嵌最后 1 块。

用法：
  ./venv/bin/python dsh_conv_sync.py            # 增量同步 + 入库
  ./venv/bin/python dsh_conv_sync.py --no-ingest # 只落盘不向量化
  ./venv/bin/python dsh_conv_sync.py --stats     # 只看进度
"""
import os, re, sys, json, glob, hashlib, subprocess, time
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)
os.environ.setdefault('HF_HUB_OFFLINE', '1')
sys.path.insert(0, BASE)

import config
import conv_origins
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
    # 2026-12-13：这些是宿主每轮注入的上下文，被当成 user 消息收进了对话库，
    # 页面上大段英文/记忆快照淹掉了真正聊的内容（用户看到的「乱糟糟」）。
    'Concise digest contract', 'MNEMON RUNTIME MEMORY SNAPSHOT', 'MNEMON VIEW TOOLS',
    '<runtime-memory-file', 'This is an automatically generated checkpoint',
    'You are an AI agent powered by DeepSeek Harness', 'AgentTeams (Agent Teams) provides',
    'This is an automatically generated checkpoint condensing',
)


AUTO_STATE = 'conv_auto_state.json'      # data/ 下的自动同步门控状态
STATUS_FILE = 'conv_sync.json'           # 与 conv_sync.py 共用的页面状态


def _auto_interval():
    try:
        import config_manager as cm
        v = int(cm.get('conversation.sync_interval_min', 30) or 30)
    except Exception:
        v = 30
    return max(1, min(v, 1440))


def _auto_gate(now_ts=None):
    """自动轮是否该跑。返回 (allowed, reason, interval_min)。

    自动同步开关与间隔是设置页给用户的承诺，不能再由 cron 写死 10 分钟：
    cron 现在每分钟起一次，脚本自己看设置；关掉就不进同步，没到点就安静跳过。
    --force（手动「立即同步」）不经过这里。
    """
    try:
        import config_manager as cm
        enabled = bool(cm.get('conversation.auto_sync', True))
    except Exception:
        enabled = True
    interval = _auto_interval()
    if not enabled:
        return False, '自动同步已关闭（系统设置 → 对话自动同步）', interval
    st = ru.read_json(os.path.join(config.DATA_DIR, AUTO_STATE), {}) or {}
    last = st.get('last_attempt') or st.get('last_run') or ''
    if not last:
        return True, '', interval
    try:
        ts = time.mktime(time.strptime(str(last), '%Y-%m-%d %H:%M:%S'))
    except (ValueError, OverflowError):
        return True, '', interval
    now_ts = time.time() if now_ts is None else now_ts
    wait = interval * 60
    if st.get('last_ok') is False:
        wait = min(wait, 300)          # 失败后最多 5 分钟重试，不等满周期
    remain = int(wait - (now_ts - ts))
    if remain > 0:
        return False, '距上次 %d 分钟，未到 %d 分钟间隔' % (
            max(0, int((now_ts - ts) // 60)), interval), interval
    return True, '', interval


def _mark_run(ok, msg, secs, new=0, chunks=0, auto=True,
              track_auto=True, source_keys=None):
    """同步结束后写页面状态（cron 与手动都走这里）。

    DATA-04：以前只有页面按钮写 data/conv_sync.json，cron 永远不写，页面
    「上次同步」停在两天前；现在每次实际同步都写 _run.now / _run.dsh，并记
    conv_auto_state 的下次门控时间。跳过（未到间隔/关闭）不写，避免伪造成功。
    """
    at = time.strftime('%Y-%m-%d %H:%M:%S')
    interval = _auto_interval()
    if track_auto:
        auto_path = os.path.join(config.DATA_DIR, AUTO_STATE)
        st = ru.read_json(auto_path, {}) or {}
        st.update({'last_attempt': at, 'last_ok': bool(ok),
                   'last_msg': str(msg or '')[:300], 'interval_min': interval})
        if ok:
            st.update({'last_run': at, 'new': int(new), 'chunks': int(chunks)})
        try:
            ru.write_json(auto_path, st)
        except OSError:
            pass
    status_path = os.path.join(config.DATA_DIR, STATUS_FILE)
    try:
        cfg = ru.read_json(status_path, {}) or {}
        runs = cfg.setdefault('_run', {})
        rec = {'at': at, 'ok': bool(ok), 'msg': str(msg or '')[:300],
               'new': int(new), 'chunks': int(chunks), 'secs': secs,
               'auto': bool(auto), 'interval_min': interval}
        runs['now'] = dict(rec)
        # 一轮自动同步覆盖 DSH / 巴比 / 豆包；三个来源的「最后同步」一起推进，
        # 设置页按来源显示时不再出现豆包停在几天前、实际却已同步的假象。
        for _k in (source_keys or ('dsh', 'babi', 'doubao')):
            runs[_k] = dict(rec)
        ru.write_json(status_path, cfg)
    except OSError:
        pass
    return at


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


def iter_session_events(path):
    """流式读取 DSH 会话事件。

    2026-12-29：飞牛 NAS 只有 8GB 内存，DSH 单个大会话压缩后可达 397MB，
    旧实现用 capture_output 把整包解压进内存，同步进程被内核 OOM 杀掉。
    这里按行流式解压，只保留解析出来的消息，内存不再随会话原文件体积线性膨胀。
    """
    try:
        p = subprocess.Popen(
            ['zstd', '-dc', path],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding='utf-8', errors='ignore')
    except Exception as e:
        ru.log.warning('读取会话失败 %s: %s', path, e)
        return
    try:
        for line in p.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except Exception:
                continue
    finally:
        try:
            p.stdout.close()
        except Exception:
            pass
        try:
            p.wait(timeout=10)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass


def read_session_events(path):
    """兼容旧接口；同步主流程改用 iter_session_events 流式读取。"""
    return list(iter_session_events(path))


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


_APP_ALIASES = {
    'Aria Music Server': 'Apple Music',
    'AriaPad': 'Apple Music',
    'aria-music-server': 'Apple Music',
    'aria-server': 'Apple Music',
    'wenya': '文砚',
    'knowledge-hub': '知识中枢',
}


def app_label_from_session_path(path):
    """从 DSH 会话路径读出所属项目/软件名（对话按软件分文件夹用）。

    DSH 把工作目录编码成 sessions/--Users-kevin-~XXXX...--/ 的目录名：
    ~XXXX 是 Unicode 码点（看谱软件 → ~770B~8C31~8F6F~4EF6），'-' 代表 '/'。
    取 /Users/kevin/<项目> 的第一段作为软件名；Aria Music Server 归到用户叫的
    Apple Music；临时目录（/tmp、/private/tmp）、家目录根、隐藏目录这些不是
    软件名，返回空串（整理时归到 DSH 文件夹，不硬塞 test/kevin/dsh 之类的目录）。
    """
    parts = os.path.normpath(str(path or '')).split(os.sep)
    if 'sessions' not in parts:
        return ''
    i = parts.index('sessions')
    if i + 1 >= len(parts) - 2:
        return ''
    raw = str(parts[i + 1] or '').strip('-')
    if not raw:
        return ''
    dec = re.sub(r'~([0-9A-Fa-f]{4})', lambda m: chr(int(m.group(1), 16)), raw)
    path_txt = dec.replace('-', '/')
    app = ''
    if path_txt.startswith('Users/kevin/'):
        rel = path_txt.split('Users/kevin/', 1)[1]
        segs = [x for x in rel.split('/') if x]
        app = segs[0] if segs else ''
        if app in ('Documents', 'Downloads', 'Desktop'):
            app = segs[1] if len(segs) > 1 else ''
    else:
        app = ''
    if app.startswith('.'):
        app = ''
    app = _APP_ALIASES.get(app, app)
    app = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', '-', app).strip('. ')[:40]
    return app or ''


def append_to_day(day, entries):
    """把条目并进按天文件（按 session+seq+来源 去重，按 ts 排序）。返回新增条数。"""
    os.makedirs(CONV_DIR, exist_ok=True)
    path = os.path.join(CONV_DIR, f'{day}.json')
    existing = ru.read_json(path, []) or []
    if not isinstance(existing, list):
        existing = []
    seen_origin = set()
    seen_any = set()
    legacy = {}
    for m in existing:
        if not isinstance(m, dict):
            continue
        k = (m.get('session'), m.get('seq'))
        seen_any.add(k)
        oid = str(m.get('origin_id') or '').strip()
        if oid:
            seen_origin.add((k, oid))
        else:
            legacy.setdefault(k, []).append(m)
    n = 0
    dirty = False
    for m in entries:
        k = (m.get('session'), m.get('seq'))
        oid = str(m.get('origin_id') or '').strip()
        if oid:
            if (k, oid) in seen_origin:
                continue
            pending = legacy.get(k)
            if pending:
                old = pending.pop(0)
                if not pending:
                    legacy.pop(k, None)
                old['origin_id'] = oid
                if m.get('origin_label'):
                    old['origin_label'] = m.get('origin_label')
                seen_origin.add((k, oid))
                dirty = True
                continue
            seen_origin.add((k, oid))
            seen_any.add(k)
            existing.append(m)
            n += 1
        else:
            if k in seen_any:
                continue
            seen_any.add(k)
            existing.append(m)
            n += 1
    if n:
        existing.sort(key=lambda x: x.get('ts', 0) or 0)
        ru.write_json(path, existing)
    elif dirty:
        ru.write_json(path, existing)
    return n


def _session_entries():
    """本机 DSH + 已拉回的跨设备 DSH staging：(文件, 来源身份, 数据根)。"""
    homes = [(DSH_HOME, conv_origins.dsh_origin(DSH_HOME))]
    try:
        import remote_sources
        for home in remote_sources.staged_homes('dsh'):
            homes.append((home, conv_origins.dsh_origin(home)))
    except Exception:
        pass
    out = []
    seen = set()
    for home, origin in homes:
        sessions = os.path.join(home, 'sessions')
        for p in glob.glob(os.path.join(sessions, '*', 'session-*', 'session.v4.jsonl.zstd')):
            rp = os.path.realpath(p)
            if rp not in seen and not os.path.islink(p):
                seen.add(rp)
                out.append((p, origin, home))
    return sorted(out, key=lambda x: os.path.getmtime(x[0]), reverse=True)


def _session_files():
    """兼容旧调用：只返回会话文件路径。"""
    return [p for p, _origin, _home in _session_entries()]


def backfill_origins(state, verbose=True):
    """S-622：把历史 DSH 归档尽量补上本机/跨设备来源身份（只做一次）。

    只有当前仍能唯一对应到一个来源的会话才补；两台电脑恰好同名的历史会话
    无法判断归属，保留“历史归档”，不猜测。旧 message 的 session 不变。
    """
    if state.get('origins_backfilled'):
        return 0
    by_session = {}
    for f, origin, _home in _session_entries():
        sid = os.path.basename(os.path.dirname(f))
        sname = 'dsh:' + sid.replace('session-', '')[:13]
        by_session.setdefault(sname, set()).add((origin['id'], origin['label']))
    unique = {k: next(iter(v)) for k, v in by_session.items() if len(v) == 1}
    n = removed = 0
    if unique:
        for path in sorted(glob.glob(os.path.join(CONV_DIR, '*.json'))):
            msgs = ru.read_json(path, []) or []
            if not isinstance(msgs, list):
                continue
            seen = {(m.get('session'), m.get('seq'), str(m.get('origin_id') or ''))
                    for m in msgs if isinstance(m, dict) and m.get('origin_id')}
            kept = []
            dirty = False
            for m in msgs:
                if not isinstance(m, dict):
                    kept.append(m)
                    continue
                if m.get('origin_id'):
                    kept.append(m)
                    continue
                hit = unique.get(str(m.get('session') or ''))
                if not hit:
                    kept.append(m)
                    continue
                key = (m.get('session'), m.get('seq'), hit[0])
                if key in seen:
                    # 旧归档里与有来源消息内容身份相同的副本，补来源后会重复，
                    # 去掉旧副本；不删任何唯一消息。
                    removed += 1
                    dirty = True
                    continue
                seen.add(key)
                m['origin_id'], m['origin_label'] = hit
                dirty = True
                kept.append(m)
                n += 1
            if dirty:
                ru.write_json(path, kept)
    state['origins_backfilled'] = True
    state['origin_duplicates_removed'] = removed
    if verbose and (n or removed):
        print(f'[sessions] 历史归档补来源身份 {n} 条，去掉重复旧副本 {removed} 条')
    return n


def sync_sessions(state, verbose=True):
    files = _session_entries()
    touched = {}   # (day, sid) -> [msg...]
    total_new = 0
    for f, origin, _home in files:
        sid = os.path.basename(os.path.dirname(f))
        # 本机沿用旧 state 的裸 sid，避免已有会话重新扫一遍；跨设备按来源分开，
        # 不同电脑恰好同 sid 时不互相推进进度。
        stkey = sid if not origin.get('remote') else origin['id'] + ':' + sid
        last = state['sessions'].get(stkey, -1)
        try:
            mt = os.path.getmtime(f)
        except OSError:
            continue
        # 便宜的短路：文件没变且已处理过就跳过
        if last >= 0 and mt <= state['sessions'].get(stkey + ':mtime', 0):
            continue
        evs = iter_session_events(f)
        if not evs:
            continue
        msgs = collect_messages(evs)
        if not msgs:
            state['sessions'][stkey + ':mtime'] = mt
            continue
        fresh = [m for m in msgs if (m['seq'] or 0) > last]
        # 首次见到的老会话：全部收（last = -1）
        if not fresh:
            state['sessions'][stkey + ':mtime'] = mt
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
                'origin_id': origin['id'], 'origin_label': origin['label'],
                'app_label': app_label_from_session_path(f),
            })
        for day, entries in by_day.items():
            n = append_to_day(day, entries)
            total_new += n
            touched.setdefault((day, 'dsh:' + sid.replace('session-', '')[:13]), []).extend(entries)
        state['sessions'][stkey] = max(m['seq'] or 0 for m in msgs)
        state['sessions'][stkey + ':mtime'] = mt
    if verbose:
        print(f'[sessions] 新增 {total_new} 条消息，涉及 {len(touched)} 个会话日')
    return touched, total_new



def backfill_app_labels(state=None, verbose=True):
    """给已归档的 DSH 消息补「来源软件」（按当前 DSH 会话所在项目目录）。

    只补知识中枢自己的按天归档 JSON 里的 app_label，不改 DSH 原件。
    会话 id 沿用归档里的 short id（uuid 前 13 位），与 dsh:<short> 对应。
    """
    homes = [DSH_HOME]
    try:
        import remote_sources
        homes.extend(remote_sources.staged_homes('dsh') or [])
    except Exception:
        pass
    mapping = {}
    for home in homes:
        try:
            files = glob.glob(os.path.join(home, 'sessions', '*', '*', 'session.v4.jsonl.zstd'))
        except Exception:
            files = []
        for p in files:
            sid = os.path.basename(os.path.dirname(p))
            key = sid.replace('session-', '')[:13]
            app = app_label_from_session_path(p)
            if key:
                mapping[key] = app
    if not mapping:
        return 0
    changed = 0
    for fp in glob.glob(os.path.join(CONV_DIR, '*.json')):
        try:
            with open(fp, encoding='utf-8') as f:
                rows = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(rows, list):
            continue
        dirty = False
        for m in rows:
            if not isinstance(m, dict):
                continue
            s = str(m.get('session') or '')
            if not s.startswith('dsh:'):
                continue
            app = mapping.get(s.split(':', 1)[1])
            if app:
                if m.get('app_label') != app:
                    m['app_label'] = app
                    changed += 1
                    dirty = True
            elif app == '' and m.get('app_label'):
                # 2.0.89 曾把 bucket / test / kevin 这类目录名写成来源软件；
                # 会话路径明确不是软件（临时目录、家目录根、隐藏目录）时清掉。
                m.pop('app_label', None)
                changed += 1
                dirty = True
        if dirty:
            try:
                ru.write_json(fp, rows)
            except Exception:
                pass
    if changed and verbose:
        print(f'[sessions] 补对话来源软件 {changed} 条')
    return changed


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
        return {}, 0
    try:
        lines = [l for l in open(BUS_LOG, encoding='utf-8').read().splitlines() if l.strip()]
    except Exception:
        return {}, 0
    start = int(state.get('bus_seen') or 0)
    if start >= len(lines):
        return {}, 0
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
    return by_day, n



def sync_wb(state, verbose=True):
    """WorkBuddy 本机会话（.workbuddy/projects/*.jsonl）→ 对话记录「巴比」。

    2026-12-13 用户问「为什么刚才跟 WorkBuddy 聊的没进知识中枢」时查出来的：
    导出这条原来单独挂在 cron（wb_conv_export.py 每 10 分钟），而本脚本每 3 分钟
    一轮 —— 于是「巴比」最多比 DSH 晚 13 分钟，页面上就看着像没同步。
    现在每轮先导一次（幂等：seq 是内容哈希），cron 那条留着也不重复计数。
    """
    try:
        import wb_conv_export as wbx
        r = wbx.run(dry_run=False, verbose=False)
    except Exception as e:          # 导出器自身出错不能拖垮 DSH/总线同步
        if verbose:
            print(f'[wb] 导出失败：{e}')
        return 0
    n = int(r.get('added') or 0)
    if verbose and n:
        print(f'[wb] 新增 {n} 条')
    return n


def sync_xiaomi(state, verbose=True):
    """WorkBuddy（小蜜）的会话归档并进「对话记录」的「巴比」来源。

    2026-12-08 查出的缺陷：这里原来读 XIAOMI_OPS/exchange/conversations/*.json，
    但 WorkBuddy 后来改成把会话导出成 md、POST /api/upload 到
    sources/workdocs/对话/xiaomi/，那个 exchange/conversations 目录根本不存在——
    于是 12-07、12-08 每天静默返回 0 条，界面上「巴比」空的。

    现在改为解析真正落地的 md（conv_import_xiaomi.py），和豆包导入器同构：
    幂等（session+seq 去重）、UTC 转本地后再分天。
    """
    try:
        import conv_import_xiaomi as xm
        r = xm.run(dry_run=False, verbose=False)
    except Exception as e:          # 导入器自身出错不能拖垮 DSH/总线同步
        if verbose:
            print(f'[xiaomi] 导入失败：{e}')
        return 0
    n = int(r.get('added') or 0)
    if verbose and n:
        print(f'[xiaomi] 新增 {n} 条')
    return n


def sync_doubao(state, verbose=True):
    """豆包导出并入（与 wb/xiaomi 一起挂在同一轮自动同步/手动同步下）。

    以前豆包单独一条 cron，auto_sync 关掉后它还会继续自动导入，设置开关
    就名不副实；现在由本脚本统一按开关/间隔跑。
    """
    try:
        import conv_import_doubao as db
        r = db.run(dry_run=False, verbose=False)
    except Exception as e:
        if verbose:
            print(f'[doubao] 导入失败：{e}')
        return 0
    n = int(r.get('added') or 0)
    if verbose and n:
        print(f'[doubao] 新增 {n} 条')
    return n


def chunk_and_ingest(state, verbose=True):
    """按 会话×天 切块入库；内容哈希不变就跳过。
    先算「待入库清单」（不加载模型），空则直接返回——空闲轮次 0 模型开销。"""
    # 2.0.83 迁移：旧版把 xiaomi/bus 也写进了 对话/dsh/ 前缀，与写作检索点名的
    # 对话/xiaomi 不一致，那些块按来源取素材时永远取不到。这里先摘掉旧块，
    # 随后按正确前缀重新生成（内容哈希未变也会因 source 变化重新入库一遍）。
    legacy = []
    for key in list((state.get('chunks') or {}).keys()):
        if not key.startswith('对话/dsh/') or '#' not in key:
            continue
        tag = key.split('#', 1)[1]
        if tag.startswith('xm') or tag.startswith('bus-'):
            legacy.append(key)
    if legacy:
        import wiki_engine as wiki
        for key in legacy:
            try:
                wiki.delete_source(key)
            except Exception:
                continue
            state['chunks'].pop(key, None)
        save_state(state)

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
            if not (sid.startswith('dsh:') or sid == 'bus'
                    or sid.startswith('xiaomi') or sid.startswith('doubao')):
                continue
            groups.setdefault(sid, []).append(m)
        for sid, arr in groups.items():
            arr.sort(key=lambda x: (x.get('ts') or 0, x.get('seq') or 0))
            if sid == 'bus':
                tag = 'bus'
                prefix = '对话/xiaomi'
            elif sid.startswith('xiaomi'):
                tag = 'xm' + (sid.split(':', 1)[1][:6] if ':' in sid else '')
                prefix = '对话/xiaomi'
            elif sid.startswith('doubao'):
                tag = 'db' + hashlib.sha1(sid.encode('utf-8')).hexdigest()[:6]
                prefix = '对话/豆包'
            else:
                tag = sid.replace('dsh:', '')[:8]
                prefix = '对话/dsh'
            for k in range(0, len(arr), CHUNK_MSGS):
                part = arr[k:k + CHUNK_MSGS]
                text = '\n'.join(
                    f"[{p.get('time', '')}] {'用户' if p.get('role') == 'user' else '助手'}: {p.get('text', '')}"
                    for p in part)
                if len(text.strip()) < 20:
                    continue
                source = f'{prefix}/{day}#{tag}-{k // CHUNK_MSGS:02d}'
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
        lock_path = os.path.join(config.DATA_DIR, '.dsh_conv_sync.lock')
        lock = ru.FileLock(lock_path, timeout=0)
        lock.acquire()      # 返回的 FileLock 在进程存活期间一直持有
        return lock
    except (TimeoutError, OSError):
        return None        # 拿不到锁文件不阻断主流程（退化为无锁跑）


def _organize_conversations():
    """S-617：对话归档更新后，同步更新整理库里的可读 Markdown 副本。"""
    if not getattr(config, 'KNOWLEDGE_ROOT', ''):
        return
    try:
        import organizer
        organizer.organize_conversations(root=config.KNOWLEDGE_ROOT)
    except Exception as e:  # noqa: BLE001
        if '--quiet' not in sys.argv:
            print(f'[organize] 对话整理副本更新失败：{e}', flush=True)


def _sync_remote_sources():
    """跨设备来源：NAS/另一台电脑上的 WorkBuddy/DSH 先只读拉回 staging。"""
    if not getattr(config, 'KNOWLEDGE_ROOT', ''):
        return
    try:
        import remote_sources
        r = remote_sources.sync_all(config.KNOWLEDGE_ROOT)
        if '--quiet' not in sys.argv:
            for x in r.get('results') or []:
                print('[remote] %s: %s' % (
                    x.get('name') or x.get('id'),
                    ('ok %s 个文件' % x.get('files')) if x.get('ok') else ('失败 ' + (x.get('error') or ''))),
                    flush=True)
    except Exception as e:  # noqa: BLE001
        if '--quiet' not in sys.argv:
            print(f'[remote] 拉取跨设备来源失败：{e}', flush=True)


def main():
    args = set(sys.argv[1:])
    force = '--force' in args
    stats = '--stats' in args
    wb_only = '--wb-only' in args
    t0 = time.time()
    lock = _single_instance()
    if lock is None:
        # 手动路径给一个可识别的非零码（conv_sync.run_now 看到 2 会报忙碌，
        # 不会把「被锁挡住没执行」当成成功）；cron 的 --quiet 仍返回 0，免得
        # 每分钟一次的重叠给 cron 发一堆非零退出的邮件。
        print('[skip] 已有同步在跑，本次退出', flush=True)
        return 0 if '--quiet' in args else 2
    if not force and not stats:
        allowed, why, interval = _auto_gate()
        if not allowed:
            if '--quiet' not in args:
                print('[skip] ' + why, flush=True)
            return 0
    state = load_state()
    if wb_only:
        # 2026-12-26：WorkBuddy 实时同步专用，只导出并入库 WorkBuddy，
        # 不重复扫描 DSH/豆包，也不动它们的状态和自动门控时间。
        wb_new = sync_wb(state, verbose='--quiet' not in args)
        save_state(state)
        chunks_added = 0
        if '--no-ingest' not in args:
            chunks_added = chunk_and_ingest(state, verbose='--quiet' not in args) or 0
            save_state(state)
        _organize_conversations()
        known = len(state['chunks'])
        secs = round(time.time() - t0, 1)
        msg = f'WorkBuddy 实时新增 {wb_new} 条消息，索引共 {known} 块（{secs}s）'
        auto = ('--live' in args) or (not force)
        _mark_run(True, msg, secs, new=wb_new, chunks=known, auto=auto,
                  track_auto=False, source_keys=('babi',))
        if stats or '--quiet' not in args:
            print(f'[done-wb] {secs}s  已入库块 {known}  新消息 {wb_new}')
        return 0
    if '--no-remote' not in args:
        _sync_remote_sources()
    prune_noise(verbose='--quiet' not in args)
    touched, new_msgs = sync_sessions(state, verbose='--quiet' not in args)
    backfill_origins(state, verbose='--quiet' not in args)
    backfill_app_labels(state, verbose='--quiet' not in args)
    _, bus_new = sync_bus(state, verbose='--quiet' not in args)
    wb_new = sync_wb(state, verbose='--quiet' not in args)
    xmi_new = sync_xiaomi(state, verbose='--quiet' not in args)
    db_new = sync_doubao(state, verbose='--quiet' not in args)
    total_new = new_msgs + bus_new + wb_new + xmi_new + db_new
    save_state(state)
    chunks_added = 0
    if '--no-ingest' not in args:
        chunks_added = chunk_and_ingest(state, verbose='--quiet' not in args) or 0
        save_state(state)
    _organize_conversations()
    known = len(state['chunks'])
    secs = round(time.time() - t0, 1)
    msg = f'新增 {total_new} 条消息，索引共 {known} 块（{secs}s）'
    auto = not force
    _mark_run(True, msg, secs, new=total_new, chunks=known, auto=auto)
    if stats or '--quiet' not in args:
        print(f'[done] {secs}s  会话 {len(state["sessions"]) // 2} 个  '
              f'已入库块 {known}  新消息 {total_new}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
