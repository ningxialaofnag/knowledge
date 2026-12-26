#!/usr/bin/env python3
"""stability.py — 长期稳定性台账（T4.2「连续运行 14 天，记录断线次数与原因」）。

每 10 分钟由 cron 采一个点，追加到 data/stability/YYYY-MM.jsonl；
随时用 --report 出人类可读或机器可读（--json）的报表。

    ./venv/bin/python stability.py --sample          # 采一次（cron 调用）
    ./venv/bin/python stability.py --report          # 默认窗口 14 天
    ./venv/bin/python stability.py --report 30       # 任意天数
    ./venv/bin/python stability.py --report --json   # 给程序看

判定口径（与计划验收对齐）：

    断线   = 某个组件连续 N 个采样点不可用（N≥1），恢复后算一次
    计划内停机 = 落在 restart_app.sh 维护窗口里的不可用样本，不计入断线
               （升级/重启是有意的；但窗口本身照样列出来，看得到次数和时长）
    自动恢复 = 恢复时刻之前没有人工痕迹（进程启动时间晚于故障开始，
               即由 watchdog / start.sh 拉起，而不是我们手敲的）

    重启归因 = 每次进程号变化都要能回答「谁干的」：计划内维护（有窗口记录）、
               内存自愈（RSS>7.8G，reason=rss-*）、守护拉起（guard.log 有过探活失败）、
               无记录（三种都不是 → 可能是崩溃/OOM/被外部 kill，要查 app.log）

退出码：0 健康 / 1 超出验收阈（断线>2 或可用率<99%）/ 2 数据不足
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import socket
import sys
import time
import urllib.error
import urllib.request

import kb_env  # 与 env.sh 同一套配置口径（端口/数据目录）
import config

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = getattr(config, 'DATA_DIR', os.path.join(ROOT, 'data'))
LOG_DIR = getattr(config, 'LOG_DIR', os.path.join(ROOT, 'logs'))
STAB_DIR = os.path.join(DATA_DIR, 'stability')
SAMPLE_INTERVAL_S = 600          # cron 每 10 分钟一次，用于估算漏采
SYS_LOG = os.path.join(LOG_DIR, 'stability.log')   # health_guard 的同期记录
MAINT_PATH = os.path.join(STAB_DIR, 'maintenance.jsonl')  # restart_app.sh 写下的维护窗口
RESTART_LOG = os.path.join(LOG_DIR, 'restart.log')   # 同上，历史来源（本次改动前只有它）
GUARD_LOG = os.path.join(LOG_DIR, 'guard.log')       # health_guard 的拉起记录
GUARD_SPAN = 900                 # 守护日志行与采样点之间允许 15 分钟错位
INCIDENT_DIR = os.path.join(STAB_DIR, 'incidents')  # 故障现场（tools/incident.py 抄的）
INCIDENT_SPAN = 900              # 现场目录与断线事件之间允许 15 分钟错位
INCIDENT_SINCE = '.enabled_since'  # 现场功能上线时刻（health_guard 首次运行时写下）
# 「14 天连续运行」到底跑的是哪一份代码：本机没有 git，进程号只能证明「换过」，
# 证明不了「没换过」。每采一个点记一次关键文件的内容指纹，报表才答得出
# 「这 14 天里代码变了几次、当前这份跑了多久」——否则「连续运行 14 天」这句话无法证伪。
CODE_FILES = ('app.py', 'stability.py', 'health_guard.sh', 'kb_gateway.py',
              'hybrid_search.py', 'llm_client.py', 'config.py',
              # 入库/OCR 这条腿原先不在指纹里：改了 bulk_ingest/ocr_engine，或者只改了
              # env.sh（唯一配置源，HOME 与 paddle 缓存都在里面），照样敢说「同一份代码
              # 跑了 14 天」。ADR-64 之后补上。
              'bulk_ingest.py', 'ocr_engine.py', 'paddle_boot.py', 'env.sh')
# 除了主站，还有两块代码会决定「用户拿到的东西对不对」，同样要算进指纹：
#   * 通道（独立 Node 进程）：改了适配器还宣称「同一份代码跑了 14 天」说不过去；
#   * 出文档的工具（tools/）：PDF/Word/PPT 是用户真正拿走的东西，
#     改了 doc_write / pdf_write 而指纹不动，等于把这半边的交付质量排除在
#     「同一份代码」之外（ADR-63）。
# vendor（第三方）与缓存目录不算，跳掉。
CODE_TREES = {
    'tools': ('.py',),
}
CODE_TREE_SKIP = ('vendor', 'node_modules', '__pycache__')
# T4.2 验收阈值
MAX_OUTAGES = 2
MIN_AVAILABILITY = 99.0
MIN_DAYS_FOR_VERDICT = 14
# 内存自愈（RSS 超 7.8G 由守护主动重启回收）的容忍度。它不是「断线」——
# 服务没失联，是守护怕它 OOM 主动按的开关；但它会把进程打断，所以和断线
# 同一个量级：14 天里超过 2 次，就不能再宣称「连续运行」。
MAX_SELF_HEAL = 2
# 「没采到点」的容忍上限：14 天窗口里 3 小时（≈18 个点）以内可以是 cron 抖动、
# 系统升级重启；超过它就没资格说「连续运行」——那段时间里发生了什么我们不知道。
MAX_UNKNOWN_S = 3 * 3600
STALE_CYCLES = 3                 # 最后一条超过 3 个采样周期没更新 → 台账停更

WEB = kb_env.web_base() + '/health'
API = kb_env.api_base() + '/health'
CHANNEL = kb_env.channel_base() + '/health'

# 组件定义：名字 → (探针 URL, 是否需要「已启用」才参与考核)
COMPONENTS = {
    'web': ('web', True),          # 主站（对话框/网页）
    'api': ('api', True),          # 检索 API
    'channel': ('channel', False),  # IM 通道，未启用时不计入可用率
}


def _now():
    return time.time()


def _iso(ts=None):
    return dt.datetime.fromtimestamp(ts or _now()).strftime('%Y-%m-%dT%H:%M:%S')


def _http_json(url, timeout=5):
    """绕开系统代理直连本机（NAS 上全局 HTTP_PROXY 会让 127.0.0.1 也走代理）。"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    t0 = time.time()
    try:
        with opener.open(url, timeout=timeout) as r:
            body = r.read(65536).decode('utf-8', 'replace')
        return True, json.loads(body), int((time.time() - t0) * 1000)
    except (urllib.error.URLError, socket.timeout, OSError, ValueError) as e:
        return False, {'error': str(e)[:120]}, int((time.time() - t0) * 1000)


def _channel_enabled():
    # 旧 Node 通道随旧智能体移除；新智能体的渠道由 kb-next 自己看护。
    return False


def _pid_of(pattern):
    """从 /proc 找匹配的进程号，找不到返回 None。不依赖 pgrep。

    必须同时匹配「命令行含 pattern」和「工作目录是本项目」——这台 NAS 上
    还有别的 app.py，只看名字会认错进程。
    """
    try:
        names = os.listdir('/proc')
    except OSError:
        # Windows 和 macOS 没有 /proc；由 _pidfile 的启动记录兜底。
        return None
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open('/proc/%s/cmdline' % name, 'rb') as f:
                cmd = f.read().decode('utf-8', 'replace')
            if pattern not in cmd:
                continue
            if os.path.realpath('/proc/%s/cwd' % name) != os.path.realpath(ROOT):
                continue
            return int(name)
        except OSError:
            continue
    return None


def _pidfile(rel):
    """兜底：读启动脚本留下的 pid 文件（/proc 扫描偶尔读不到时用）。"""
    try:
        with open(os.path.join(ROOT, rel), encoding='utf-8') as f:
            pid = int(f.read().strip())
        from rag_utils import pid_alive
        return pid if pid_alive(pid) else None
    except (OSError, ValueError):
        return None


def _proc_start_s(pid):
    """进程启动时刻（epoch 秒），取不到返回 None。"""
    if not pid:
        return None
    try:
        with open('/proc/%d/stat' % pid, encoding='utf-8') as f:
            parts = f.read().rsplit(')', 1)[1].split()
        start_ticks = int(parts[19])
        with open('/proc/uptime', encoding='utf-8') as f:
            uptime = float(f.read().split()[0])
        boot = _now() - uptime
        return boot + start_ticks / os.sysconf('SC_CLK_TCK')
    except (OSError, IndexError, ValueError):
        return None


def _host_uptime_s():
    """主机从开机到现在的秒数；读不到返回 None（不猜）。"""
    try:
        with open('/proc/uptime', encoding='utf-8') as f:
            return round(float(f.read().split()[0]), 1)
    except (OSError, ValueError, IndexError):
        return None


def _boot_id():
    """本次开机身份（内核每次启动换一个），读不到返回 None。"""
    try:
        with open('/proc/sys/kernel/random/boot_id', encoding='utf-8') as f:
            return f.read().strip()[:8]
    except OSError:
        return None


def _code_fp():
    """关键文件的内容指纹（12 位十六进制）。

    只取内容、不取 mtime：改注释也算改代码，但 `cp` 一份同名文件不该被当成升级。
    文件缺失也参与（记一个 -），这样「删掉一个文件」同样会换指纹。
    通道源码与出文档的工具目录按目录整体算（见 CODE_TREES），vendor/缓存除外。
    """
    h = hashlib.sha1()
    for rel in CODE_FILES:
        h.update(rel.encode() + b'\0')
        try:
            with open(os.path.join(ROOT, rel), 'rb') as f:
                h.update(hashlib.sha1(f.read()).hexdigest().encode())
        except OSError:
            h.update(b'-')
        h.update(b'\0')
    for rel, exts in CODE_TREES.items():
        base = os.path.join(ROOT, rel)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d not in CODE_TREE_SKIP)
            for fn in sorted(filenames):
                if not fn.endswith(exts):
                    continue
                p = os.path.join(dirpath, fn)
                h.update(os.path.relpath(p, base).encode() + b'\0')
                try:
                    with open(p, 'rb') as f:
                        h.update(hashlib.sha1(f.read()).hexdigest().encode())
                except OSError:
                    h.update(b'-')
                h.update(b'\0')
    return h.hexdigest()[:12]


def sample():
    """采一个点。返回写入的记录（字典）。"""
    rec = {'ts': int(_now()), 'iso': _iso(), 'comp': {}, 'lat': {}, 'pid': {}}

    for key, url in (('web', WEB), ('api', API), ('channel', CHANNEL)):
        ok, body, ms = _http_json(url)
        rec['comp'][key] = bool(ok)
        rec['lat'][key] = ms
        if ok:
            rec['up_s_%s' % key] = body.get('uptime_s') if isinstance(body, dict) else None
            if isinstance(body, dict) and body.get('status') not in (None, 'ok'):
                rec['comp'][key] = False
                rec['err_%s' % key] = 'status=%s' % body.get('status')

    rec['channel_enabled'] = _channel_enabled()
    if not rec['channel_enabled']:
        rec['comp']['channel'] = None            # 未启用：不计入可用率
    else:
        # 通道打开了却没有健康口，算未就绪
        rec['comp']['channel'] = bool(rec['comp']['channel'])

    rec['pid']['web'] = _pid_of('app.py') or _pidfile('logs/app.pid')
    rec['pid']['channel'] = None
    rec['proc_start_web'] = _proc_start_s(rec['pid']['web'])

    # 「刚启动」不是「断线」：冷启动实测 20-60s，这期间端口本来就不通。
    # 如果把它记成故障，升级/重启都会被算成一次断线，14 天的台账就不干净了。
    if rec['comp'].get('web') is False and rec.get('proc_start_web'):
        age = _now() - rec['proc_start_web']
        if 0 <= age < 120:
            rec['starting'] = {'web': True, 'age_s': round(age, 1)}

    try:
        # shutil.disk_usage 在 POSIX 走 statvfs，在 Windows 走
        # GetDiskFreeSpaceEx；Windows 没有 os.statvfs。
        rec['disk_free_mb'] = int(shutil.disk_usage(DATA_DIR).free / 1048576)
    except (OSError, AttributeError):
        rec['disk_free_mb'] = None

    rec['code'] = _code_fp()
    # 主机自己的运行时长与本次开机身份。应用层样本只能证明「应用没响应」，
    # 证明不了「整台机器在不在地」——NAS 重启那几分钟里采样脚本也在关机，
    # 台账上只会留一个洞，读起来像「什么都没发生」。
    rec['host_uptime_s'] = _host_uptime_s()
    rec['boot'] = _boot_id()

    ok_all, body, _ = _http_json(WEB)
    if ok_all and isinstance(body, dict):
        rec['rss_mb'] = body.get('rss_mb')
        rec['uptime_s'] = body.get('uptime_s')
        if body.get('warming'):
            # ADR-66: 预热期 /health 秒回 warming，索引指标还没算完。
            # 这里既不能写 0（会画出一条假的"文档归零"），也不能当成一次断线 ——
            # 只标记本轮是热身样本，报表按 starting 同等对待。
            rec['warming'] = True
        else:
            rec['docs'] = body.get('docs')
            rec['chunks'] = body.get('chunks')

    os.makedirs(STAB_DIR, exist_ok=True)
    path = os.path.join(STAB_DIR, dt.datetime.fromtimestamp(rec['ts']).strftime('%Y-%m') + '.jsonl')
    with open(path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    return rec


def _load(days):
    """读回最近 days 天的样本，按时间升序。"""
    if not os.path.isdir(STAB_DIR):
        return []
    since = _now() - days * 86400
    rows = []
    for name in sorted(os.listdir(STAB_DIR)):
        if not name.endswith('.jsonl'):
            continue
        try:
            with open(os.path.join(STAB_DIR, name), encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if r.get('ts', 0) >= since:
                        rows.append(r)
        except OSError:
            continue
    rows.sort(key=lambda r: r['ts'])
    return rows


def _parse_hms(s):
    try:
        return int(dt.datetime.strptime(s, '%Y-%m-%d %H:%M:%S').timestamp())
    except (ValueError, OSError):
        return None


def _read_tail(path, max_lines=6000):
    try:
        with open(path, errors='replace', encoding='utf-8') as f:
            return f.readlines()[-max_lines:]
    except OSError:
        return []


def load_maintenance(days):
    """读维护窗口，返回按时间升序的列表。

    两个来源缺一不可：
      - `data/stability/maintenance.jsonl`：restart_app.sh 现在每次都写，机器可读、精确；
      - `logs/restart.log`：本次改动之前只有它，14 天窗口里已经发生过的重启
        （2026-12-05 就有 7 次开发期重启）只能从这里补，否则新报表会把它们
        全标成「无记录重启（疑似崩溃）」，比不标还糟。
    同一个窗口两边都有时按 (开始时间±120s, 原因) 去重，保留 jsonl 那份。
    """
    since = _now() - days * 86400
    wins = []
    try:
        with open(MAINT_PATH, errors='replace', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    w = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(w, dict):
                    continue
                s, e = w.get('start'), w.get('end')
                if not isinstance(s, int) or not isinstance(e, int) or e < since:
                    continue
                wins.append({'ts_start': s, 'ts_end': e,
                             'reason': str(w.get('reason') or '未注明'),
                             'ok': bool(w.get('ok', True)), 'pid': w.get('pid'),
                             'source': 'jsonl'})
    except OSError:
        pass

    # restart.log 的行：[STOP] 开窗，紧随其后的 [OK]/[ERROR] 关窗。
    # run_app.sh 的 "[run_app] started pid=…" 不是一次重启的开始，别拿它开窗
    # （它在 [OK] 之后还会再出现一次）。
    pend = None
    for line in _read_tail(RESTART_LOG):
        line = line.rstrip('\n')
        m = re.match(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) \[STOP\].*?原因=(.*)$', line)
        if m:
            t = _parse_hms(m.group(1))
            if t is not None:
                pend = {'ts_start': t, 'reason': (m.group(2) or '').strip() or '未注明',
                        'ok': True, 'pid': None, 'source': 'restart.log'}
            continue
        m = re.match(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) \[(OK|ERROR)\](?: 重启| 主站)', line)
        if m and pend is not None:
            t = _parse_hms(m.group(1))
            if t is not None:
                pend['ts_end'] = t
                pend['ok'] = m.group(2) == 'OK'
                if pend['ts_end'] >= since:
                    wins.append(pend)
            pend = None
    if pend is not None:          # 重启途中被 kill：按失败窗口处理，不假装成功
        pend['ts_end'] = pend['ts_start'] + 90
        pend['ok'] = False
        if pend['ts_end'] >= since:
            wins.append(pend)

    merged = []
    for w in wins:
        dup = None
        for i, m in enumerate(merged):
            if abs(m['ts_start'] - w['ts_start']) <= 120 and m['reason'] == w['reason']:
                dup = i
                break
        if dup is None:
            merged.append(w)
        elif w.get('source') == 'jsonl' and merged[dup].get('source') != 'jsonl':
            merged[dup] = w          # 同一窗口两边都有：jsonl 更精确，覆盖 restart.log
    merged.sort(key=lambda w: w['ts_start'])
    out = []
    for w in merged:
        s, e = w['ts_start'], w['ts_end']
        out.append({'ts_start': s, 'ts_end': e, 'from': _iso(s), 'to': _iso(e),
                    'minutes': round(max(0, e - s) / 60.0, 1),
                    'reason': w['reason'], 'ok': w.get('ok', True),
                    'pid': w.get('pid'), 'source': w.get('source', '')})
    return out


def load_guard_restarts(days):
    """health_guard 自己拉起主站的时刻（连续两次探活失败 / RSS>7.8G 主动回收）。

    这类重启没有维护窗口 —— 它恰恰说明「服务当时真的不响应」。归因时单列一档，
    免得和「我敲 restart_app.sh 升级」混成同一个「重启 N 次」。
    """
    since = _now() - days * 86400
    # 两种措辞都在用：旧版「[WARN] 主站无响应, 重启 app.py...」，
    # 新版「[WARN] 主站连续 2 次无响应, 重启 app.py...」。
    # 第一次探活失败（「下一轮仍失败才重启」）不算拉起，不匹配。
    pat = re.compile(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) '
                     r'\[(?:WARN|ALERT)\] 主站(?:[^,，]*无响应| RSS)')
    seen, out = set(), []
    for path in ['%s.%d' % (GUARD_LOG, i) for i in (3, 2, 1)] + [GUARD_LOG]:
        for line in _read_tail(path):
            m = pat.match(line)
            if not m:
                continue
            t = _parse_hms(m.group(1))
            if t is None or t < since or t in seen:
                continue
            seen.add(t)
            out.append(t)
    out.sort()
    return out


def load_incident_since():
    """现场功能上线时刻（epoch 秒）。

    上线之前的那几次计划外中断，本来就不可能留下现场 —— 报表若把它们也算作
    「没留下现场」，交付物上就会出现一条永远消不掉的告警，跟 T4.2 无关。
    没有这个标记（老机器、刚装还没跑过守护）就返回 None，一律按「该有现场」算：
    宁可多报，不可漏报。
    """
    try:
        with open(os.path.join(INCIDENT_DIR, INCIDENT_SINCE), encoding='utf-8') as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def load_incidents(days):
    """故障现场目录（tools/incident.py 在守护重启前抄的日志/进程快照）。

    报表只说「断线 1 次、原因：守护拉起」是不够的 —— 14 天后想追查那一次
    到底为什么挂，靠的是出事那几十秒的 app.log 尾部、dmesg 的 OOM 行和
    探活返回码。这些文件由 `tools/incident.py capture` 留在
    data/stability/incidents/<时间戳>-<原因>/。
    """
    since = _now() - days * 86400
    out = []
    try:
        names = sorted(os.listdir(INCIDENT_DIR))
    except OSError:
        return out
    for name in names:
        meta_p = os.path.join(INCIDENT_DIR, name, 'meta.json')
        try:
            with open(meta_p, encoding='utf-8') as f:
                meta = json.load(f)
        except (OSError, ValueError):
            continue
        ts = int(meta.get('ts') or 0)
        if ts < since:
            continue
        out.append({'ts': ts, 'iso': _iso(ts), 'name': name,
                    'path': os.path.join(INCIDENT_DIR, name),
                    'rel': os.path.join('data', 'stability', 'incidents', name),
                    'reason': meta.get('reason') or '?'})
    out.sort(key=lambda x: x['ts'])
    return out


def _in_windows(ts, windows, pad=0):
    for w in windows:
        if w['ts_start'] - pad <= ts <= w['ts_end'] + pad:
            return True
    return False


def _host_reboots(rows):
    """找出「整台机器重启过」的时刻。

    应用层的读数（端口通不通、进程号、应用 uptime）回答的是「应用在不在」，
    回答不了「机器在不在」：NAS 重启那几分钟里，采样脚本本身也在关机，
    台账上只留一个洞。翻日志的人看到的是一段空白，而不是「机器重启了」。

    判据（两条，任一成立）：
      - boot_id 变了：内核给的本次开机身份，最硬
      - 本样本的主机 uptime 还没「上一次采样到现在」长：说明中间重新开机过
        （时钟回拨会让间隔变短，所以要求 dt > 0；缺一侧字段就不判，宁可不报）

    老样本没有 host_uptime_s / boot（本次改动前采的）→ 不参与判断，
    免得把「加了字段」本身算成一次重启。
    """
    evs = []
    for prev, cur in zip(rows, rows[1:]):
        dt = cur['ts'] - prev['ts']
        if dt <= 0:
            continue
        b0, b1 = prev.get('boot'), cur.get('boot')
        h0, h1 = prev.get('host_uptime_s'), cur.get('host_uptime_s')
        how = None
        if b0 and b1 and b0 != b1:
            how = 'boot-id'
        elif h1 is not None and h0 is not None and h1 + 5 < dt and h1 < h0:
            how = 'uptime'
        if not how:
            continue
        evs.append({
            'from_ts': prev['ts'], 'from': prev['iso'],
            'ts': cur['ts'], 'to': cur['iso'],
            'gap_min': round(dt / 60), 'up_s': h1, 'how': how,
            # 重启后第一条样本的主机 uptime = 到那一刻为止的观测恢复时间
            'since_up_min': round(h1 / 60, 1) if h1 is not None else None,
        })
    return evs


def _reboot_in(reboots, a, b):
    """区间 (a, b] 内有没有机器重启？有就返回那一条。"""
    for e in reboots:
        if a < e['ts'] <= b:
            return e
    return None


def _attribute_restarts(events, windows, guard_times, host_reboots=()):
    """给每一次「进程号变了」找主：计划内 / 内存自愈 / 机器重启 / 守护拉起 / 无记录。"""
    buckets = {'planned': [], 'self_heal': [], 'host_reboot': [],
               'guard': [], 'unrecorded': []}
    for ev in events:
        win = None
        for cand in windows:
            # 窗口要覆盖这次「旧进程→新进程」的区间，或至少与新样本挨着
            if cand['ts_start'] - 120 <= ev['ts'] and cand['ts_end'] + 60 >= ev['prev_ts']:
                if win is None or cand['ts_start'] > win['ts_start']:
                    win = cand
        ev = dict(ev)
        if win is not None:
            ev['window'] = win
            ev['kind'] = 'self_heal' if win['reason'].startswith('rss-') else 'planned'
            buckets[ev['kind']].append(ev)
            continue
        # 机器重启会让所有进程一起换号，也能让守护日志留下一串 [DOWN]。
        # 那不是我按的开关，但根因是「机器不在」，不是「应用崩了」——
        # 归到「无记录」会变成一条要排查的告警，归到「守护拉起」会变成一次应用故障，
        # 两种都不对。机器重启有硬证据（boot_id / 主机 uptime），单列一档。
        host = _reboot_in(host_reboots, ev['prev_ts'] - 60, ev['ts'])
        if host is not None:
            ev['kind'] = 'host_reboot'
            ev['host'] = host
            buckets['host_reboot'].append(ev)
            continue
        hit = next((t for t in guard_times
                    if ev['prev_ts'] - 60 <= t <= ev['ts'] + GUARD_SPAN), None)
        if hit is not None:
            ev['kind'] = 'guard'
            ev['guard_ts'] = hit
            buckets['guard'].append(ev)
        else:
            ev['kind'] = 'unrecorded'
            buckets['unrecorded'].append(ev)
    return buckets



def _code_spans(rows):
    """把样本按代码指纹切成连续段。

    「连续运行 14 天」这句话有两个主语：机器和代码。前 15 轮里我一直在改代码，
    台账只能证明进程活着，证明不了跑的是同一份东西。这里给出：
      - 窗口内换过几次指纹（changes）
      - 当前指纹从哪一刻开始（cur_first / cur_h）
      - 每段的样本数，供 Markdown 表展开
    老样本没有 code 字段（本次改动前采的）→ 记成空串，不参与变更计数，
    免得把「加了字段」本身算成一次升级。
    """
    spans = []
    for r in rows:
        fp = r.get('code') or ''
        if spans and (spans[-1]['fp'] == fp or not fp):
            s = spans[-1]
            s['last'] = r['iso']
            s['last_ts'] = r['ts']
            s['samples'] += 1
            continue
        spans.append({'fp': fp, 'first': r['iso'], 'ts0': r['ts'],
                      'last': r['iso'], 'last_ts': r['ts'], 'samples': 1})
    known = [s for s in spans if s['fp']]
    cur = next((s for s in reversed(spans) if s['fp']), None)
    return {
        'spans': spans,
        'changes': max(0, len(known) - 1),
        'fp': (cur or {}).get('fp', ''),
        'cur_first': (cur or {}).get('first', ''),
        'cur_h': round((rows[-1]['ts'] - cur['ts0']) / 3600, 1) if cur else None,
        'known': len(known),
    }


def _longest_run(rows, events):
    """最长连续运行秒数：中断点把窗口切开，取最长那一段。

    events 只传**计划外**中断（守护拉起/无记录/机器重启/内存自愈）。计划内维护也换进程，
    但那是操作者主动的，不该把「无故障运行」切成 24 小时一段（见 analyse 里的注释）；
    内存自愈不是操作者排的班，它是 RSS 超阈值后保险自己按的开关——进程确实断了一次，
    所以照样切段，只是不记成「断线」。
    """
    pts = sorted({rows[0]['ts'], rows[-1]['ts']} | {e['ts'] for e in events})
    return max((b - a) for a, b in zip(pts, pts[1:])) if len(pts) > 1 else 0


def _sys_log_paths():
    """stability.log 及其轮转备份（copytruncate 产生的 .1…，都是明文），从旧到新。"""
    paths = ['%s.%d' % (SYS_LOG, i) for i in range(5, 0, -1)]
    paths.append(SYS_LOG)
    return [p for p in paths if os.path.exists(p)]


def _sys_events(rows, hi=None):
    """把 health_guard 写的 logs/stability.log 里 [DOWN]/[START]/[ALERT] 行捡出来。

    台账记的是「什么时候不可用」，这里补的是「当时机器怎么说」——
    T4.2 要的「断线原因」大部分答案在这几行里（RSS 超限 / 主站探活失败）。
    [START] 也收：「启动中」是解释 [DOWN] 的关键上下文，缺了它就只能猜。
    """
    if not rows:
        return []
    lo = rows[0]['ts']
    hi = rows[-1]['ts'] if hi is None else max(hi, rows[-1]['ts'])
    out, seen = [], set()
    # 不能只读「最后 2000 行」：这条日志每 2 分钟一行 [HEALTH]，2000 行只够 2.7 天。
    # 14 天窗口读到第 10000 行以后，报表会悄悄只剩最近两三天的证据（还看不出来）。
    # 轮转（copytruncate）会把旧内容搬到 .1/.2…，这些也要读进来。
    for path in _sys_log_paths():
        try:
            f = open(path, errors='replace', encoding='utf-8')
        except OSError:
            continue
        with f:
            for line in f:
                if '[DOWN]' not in line and '[ALERT]' not in line and '[START]' not in line:
                    continue
                m = re.match(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})', line)
                if not m:
                    continue
                try:
                    ts = dt.datetime.strptime(m.group(1), '%Y-%m-%d %H:%M:%S').timestamp()
                except ValueError:
                    continue
                if not (lo <= ts <= hi):
                    continue
                key = (int(ts), line.strip()[:160])
                if key in seen:      # 轮转边界可能重复一行
                    continue
                seen.add(key)
                out.append({'ts': int(ts), 'iso': m.group(1), 'line': line.strip()[:160]})
    out.sort(key=lambda e: e['ts'])
    return out[-400:]


# 「同期系统记录」里每一类原因的固定顺序与中文名（报表按这个顺序排）
SYS_CAUSE_NAMES = [
    ('host-reboot', '机器重启'),
    ('down', '真失联'),
    ('maint', '计划内维护'),
    ('warmup', '重启窗口'),
    ('restart', '重启中'),
    ('blip', '探活抖动'),
    ('lock', '锁竞争'),
    ('rss', '内存告警'),
    ('disk', '磁盘告警'),
    ('ledger', '台账停更'),
    ('api', 'API 服务'),
    ('no-sample', '无法判断'),
    ('unknown', '未归类'),
]


def _pid_changed_near(rows, ts, key='web', win=None):
    """±win 秒内样本的进程号是否换过。换过 = 那一刻正在重启，不是失联。"""
    win = SAMPLE_INTERVAL_S + 120 if win is None else win
    pids = [(r.get('pid') or {}).get(key) for r in rows if abs(r['ts'] - ts) <= win]
    pids = [p for p in pids if p]
    return len(set(pids)) > 1


def _warmup_age_at(ts, rows):
    """这条日志发生的那一刻，主站进程刚起了多少秒；不算「刚起」返回 None。

    只有「启到一半」才能解释一次探活失败：
      · 日志之后一个采样周期内出现「启动中」样本 —— 说明重启就发生在附近（age 为负）；
      · 日志之前 120s 内刚起 —— 进程还在预热。
    若「启动中」的样本比日志早了一个采样周期（比如 10 分钟前就起来了），那就不是
    这次失败的原因，不能拿它当挡箭牌 —— 否则真失联会被写成「重启窗口」。
    """
    cands = []
    for r in rows:
        if abs(r['ts'] - ts) > SAMPLE_INTERVAL_S + 120:
            continue
        ps = r.get('proc_start_web')
        if ps:
            age = ts - ps
        else:
            a = (r.get('starting') or {}).get('age_s')
            if a is None or not _starting(r, 'web'):
                continue
            age = (ts - r['ts']) + a
        # 只认「失败发生在进程起来之后」（age >= 0）：这说明新进程还在预热。
        # age < 0 表示「重启发生在失败之后」——那不是失败的原因，而是失败的结果
        # （守护就是因为这两次探活失败才重启的）。当成预热会把真失联写成
        # 「重启窗口，不计断线」，2026-12-05 18:52 那条就是这么被写错的：
        # 进程当时已经跑了 28 分钟，报表却说它「刚起、端口还没监听」。
        if 0 <= age < 120:
            cands.append(age)
    if not cands:
        return None
    return min(cands)


def _sys_event_cause(ev, rows, outages, host_reboots=(), windows=()):
    """给一条 [DOWN]/[START]/[ALERT] 配上台账视角的原因。

    T4.2 要「断线次数与原因」，可信度全在这个判断上：日志只会说「健康检查失败」，
    但同一行背后可能是三种完全不同的东西 ——
      重启窗口（升级/重启本来就会断几十秒）、探活抖动（台账同期可用）、真失联。
    前两种不计断线，后一种计；分不清就会让 14 天结论要么冤枉服务、要么掩盖故障。
    """
    line = ev.get('line') or ''
    ts = ev.get('ts')
    if '锁' in line:
        return {'kind': 'lock', 'text': '守护锁竞争，本轮自愈被跳过（不是服务故障）'}
    if 'RSS' in line:
        return {'kind': 'rss', 'text': '内存超阈值，触发主动重启回收'}
    if '磁盘' in line:
        return {'kind': 'disk', 'text': '磁盘使用率告警'}
    if '采样台账' in line:
        # 守护自己发现「量具不走了」：这条不是服务故障，但报表数字从此刻起不可信
        return {'kind': 'ledger', 'text': '采样台账停更（量具故障，不是服务故障；先查 cron）'}
    if 'API服务' in line or 'API 服务' in line:
        return {'kind': 'api', 'text': 'API 服务不可用（见 api 行的可用率）'}
    if ts is None:
        return {'kind': 'unknown', 'text': ''}
    # 0) 整台机器重启：这时候的 [DOWN] 不是应用故障，是机器不在。
    #    这条要先于「真失联 / 无法判断」判断，否则守护日志里那几行 [DOWN]
    #    会被当成本地服务崩了，或者「前后没有采样点，无法判断」。
    for h in host_reboots or []:
        if h['from_ts'] - 90 <= ts <= h['ts'] + 90:
            return {'kind': 'host-reboot',
                    'text': '机器重启：整台机器不在（%s→%s），不是应用故障'
                            % (h['from'], h['to'])}
    # 0.5) 计划内维护：主动停/起本来就会让探活失败几次，这不算服务故障。
    #      以前这类行落在「重启窗口（进程刚起）」里，话不算错，但说不清是谁按的开关。
    if _in_windows(ts, windows, pad=90):
        return {'kind': 'maint', 'text': '计划内维护：主动重启/停机（不计断线）'}
    # 1) 落在已统计的断线区间里 —— 这是真失联，报表里已经算过一次。
    #    往前留 180s：守护每 2 分钟探一次、连续两次失败才动手，所以「第一次
    #    探活失败」可能早于「拉起时刻」将近两分钟。90s 的窗口实测漏过 4 秒
    #    （18:52:27 的失败 vs 18:54:01 的拉起），一条真失联被写成了「重启窗口」。
    for e in outages or []:
        end = e.get('end') or rows[-1]['ts']
        if e['start'] - 180 <= ts <= end + 90:
            return {'kind': 'down', 'text': '台账同期不可用，已计入断线'}
    # 2) 重启窗口：进程刚起、端口还没监听（[START] 行就是它自己的说法）
    near = [r for r in rows if abs(r['ts'] - ts) <= SAMPLE_INTERVAL_S + 120]
    age = _warmup_age_at(ts, rows)
    if age is not None or '[START]' in line:
        where = ('，此时已运行 %ds' % max(1, int(round(age)))) if (age is not None and age >= 0) else ''
        return {'kind': 'warmup',
                'text': '重启窗口：进程刚起、端口还没监听%s（不计断线）' % where}
    if _pid_changed_near(rows, ts):
        return {'kind': 'restart', 'text': '进程号刚换过（重启中，不计断线）'}
    # 3) 同期样本都正常 —— 探活那一瞬间抖了一下，不是断线
    if near and all((r.get('comp') or {}).get('web') is not False for r in near):
        return {'kind': 'blip', 'text': '探活抖动：台账同期可用（不计断线）'}
    if not near:
        return {'kind': 'no-sample', 'text': '前后 10 分钟没有采样点，无法判断'}
    return {'kind': 'unknown', 'text': '台账同期不明确'}


def _annotate_sys_events(rows, outages, hi=None, host_reboots=(), windows=()):
    """给每条系统记录补原因，并按类统计条数。

    hi 可以越过最后一条样本：台账停更时，「守护发现台账停了」这条告警写在
    停更之后，不放宽窗口就被裁掉，报表只剩一句「停更」却看不到机器自己怎么说的。
    """
    evs = _sys_events(rows, hi=hi)
    tally = {}
    for e in evs:
        cause = _sys_event_cause(e, rows, outages, host_reboots, windows=windows)
        e['cause'] = cause
        tally[cause['kind']] = tally.get(cause['kind'], 0) + 1
    ordered = [(k, tally[k]) for k, _ in SYS_CAUSE_NAMES if tally.get(k)]
    return evs, {'counts': ordered, 'raw': tally}


_SPARK = '▁▂▃▄▅▆▇█'


def _sparkline(values, lo=0.0, hi=100.0):
    """把一串百分比画成字符条形图，一眼看出哪几天掉下来过。"""
    if not values:
        return ''
    span = (hi - lo) or 1.0
    out = []
    for v in values:
        if v is None:
            out.append(' ')
            continue
        idx = int(round((min(max(v, lo), hi) - lo) / span * (len(_SPARK) - 1)))
        out.append(_SPARK[idx])
    return ''.join(out)


def _daily(rows, windows=()):
    """按天聚合：14 天窗口里，哪一天不太平要能一眼看出来。

    口径必须和 analyse() 完全一致：进程刚起、端口还没监听的样本（_starting）
    以及落在维护窗口里的不可用样本（计划内停机）都不计入可用率。
    以前这里少这一句，同一份台账上面写「web 100.00%」、
    下面按天写「web 83.33%」，两个数字互相打脸（2026-12-05 实跑发现）。
    """
    days, order = {}, []
    for r in rows:
        day = str(r.get('iso', ''))[:10]
        d = days.get(day)
        if d is None:
            d = days[day] = {
                'day': day, 'samples': 0, 'starting': 0, 'planned': 0,
                'known': {'web': 0, 'api': 0, 'channel': 0},
                'down': {'web': 0, 'api': 0, 'channel': 0},
                'skipped': {'web': 0, 'api': 0, 'channel': 0},
            }
            order.append(day)
        d['samples'] += 1
        comp = r.get('comp') or {}
        any_starting = False
        for k in ('web', 'api', 'channel'):
            v = comp.get(k)
            if v is None:
                continue
            if _starting(r, k):
                d['skipped'][k] += 1
                any_starting = True
                continue
            if k == 'web' and _in_windows(r['ts'], windows):
                d['skipped'][k] += 1
                d['planned'] += 1
                continue
            d['known'][k] += 1
            if v is False:
                d['down'][k] += 1
        if any_starting:
            d['starting'] += 1
    out = []
    for day in order:
        d = days[day]
        avail = {}
        for k in ('web', 'api', 'channel'):
            n = d['known'][k]
            avail[k] = round(100.0 * (n - d['down'][k]) / n, 2) if n else None
        out.append({'day': day, 'samples': d['samples'], 'starting': d['starting'],
                    'planned': d['planned'],
                    'known': d['known'], 'skipped': d['skipped'],
                    'availability_pct': avail})
    return out


def _resources(rows):
    """内存/磁盘趋势——14 天跑下来最容易出问题的是「内存一点点涨」。"""
    out = {}

    def pick(key):
        return [(r['ts'], float(r[key])) for r in rows
                if isinstance(r.get(key), (int, float))]

    for key, name in (('rss_mb', 'rss'), ('disk_free_mb', 'disk')):
        s = pick(key)
        if len(s) < 2:
            continue
        days = (s[-1][0] - s[0][0]) / 86400.0
        delta = s[-1][1] - s[0][1]
        rec = {
            'first': round(s[0][1], 1), 'last': round(s[-1][1], 1),
            'min': round(min(v for _, v in s), 1),
            'max': round(max(v for _, v in s), 1),
            'delta': round(delta, 1),
            'window_days': round(days, 2),
            # 窗口不到一天时不做「日均」外推：一小时里重启一次就能算出几千 MB/天，
            # 那种数字只有吓人的作用
            # 但「半天到一天」这一档要算：泄漏判断（见下）就是从半天起才开始看的，
            # 那时候 per_day 若是 None，比较就炸 TypeError（2026-12-06 实测崩在
            # ./kb.sh stability，台账 Q-53）。
            'per_day': round(delta / days, 1) if days >= 0.5 else None,
        }
        out[name] = rec
    r = out.get('rss')
    if r and r['first']:
        pct = r['delta'] / r['first'] * 100
        r['growth_pct'] = round(pct, 1)
        # 一天涨 300MB 以上，或整窗口涨了五成，基本可以当泄漏看；
        # 但窗口不足半天时不下结论（重启、模型加载都会让 RSS 抖一大截）
        r['leak_suspect'] = bool(r['window_days'] >= 0.5
                                 and ((r['per_day'] or 0) > 300 or pct > 50))
    return out


def _starting(r, key):
    """这条样本算不算「刚启动、端口还没监听」。

    两个来源：
      - 采样写入时的标记 `starting`（新样本）
      - 老样本没有这个字段，就用「样本时刻 - 进程启动时刻 < 120s」反推
        （台账里已有的、因为升级/重启而记下的那几条，不用改数据也能正确归类）
    """
    if (r.get('starting') or {}).get(key):
        return True
    if key != 'web' or r.get('comp', {}).get(key) is not False:
        return False
    ps = r.get('proc_start_web')
    if not ps:
        return False
    return 0 <= (r['ts'] - ps) < 120


def analyse(rows, now=None, windows=None, guard_times=None, incidents=None,
            incident_since=None):
    """把样本序列折成可用率 / 断线事件 / 重启次数。

    now 可注入（测试用固定时刻）；不给就取当前时间，用来判断台账是否还在进点。
    windows / guard_times / incidents / incident_since 同样可注入：analyse 保持纯函数，
    不自己去读日志，由 main() 把 load_maintenance() / load_guard_restarts() /
    load_incidents() / load_incident_since() 的结果传进来。
    """
    now = _now() if now is None else now
    windows = list(windows or [])
    guard_times = list(guard_times or [])
    incidents = list(incidents or [])
    out = {'samples': len(rows), 'components': {}, 'outages': [], 'verdict': None}
    if not rows:
        out['verdict'] = {'status': 'no-data', 'reason': '还没有采样点（先跑 --sample）'}
        return out
    # 维护窗口只认落在本观察窗口里的（允许跨过第一条样本 2 分钟的边界重叠）；
    # 更早的窗口哪怕在同一份 14 天日志里，也不该算进这次的「维护 N 次」
    windows = [w for w in windows
               if w['ts_end'] >= rows[0]['ts'] - 120 and w['ts_start'] <= rows[-1]['ts']]

    span_s = max(rows[-1]['ts'] - rows[0]['ts'], SAMPLE_INTERVAL_S)
    out['window'] = {
        'from': rows[0]['iso'], 'to': rows[-1]['iso'],
        'hours': round(span_s / 3600, 1), 'days': round(span_s / 86400, 2),
    }
    # 漏采：间隔超过 3 个周期，说明 cron 或机器断了。
    # unknown_s 是「真正没采到」的时长（扣掉一个正常周期），它是能不能下结论的前提：
    # 之前只把它显示出来、判定完全不看，于是「机器停了 8 天 → 台账里断线 0 次 → 通过」。
    # 机器重启：应用层的洞到底是「应用挂了」还是「机器不在」，只能靠主机自己的
    # 开机身份来分。先算出来，下面采样中断和应用重启归因都要用它。
    host = _host_reboots(rows)
    out['host'] = {'count': len(host), 'events': host,
                   'unobserved_min': round(sum(e['gap_min'] for e in host), 1)}
    gaps = 0
    unknown_s = 0
    for prev, cur in zip(rows, rows[1:]):
        d = cur['ts'] - prev['ts']
        if d > SAMPLE_INTERVAL_S * STALE_CYCLES:
            gaps += 1
            miss = d - SAMPLE_INTERVAL_S
            unknown_s += miss
            gap = {
                'from': prev['iso'], 'to': cur['iso'],
                'minutes': round((cur['ts'] - prev['ts']) / 60),
                'missing_min': round(miss / 60), 'trailing': False,
            }
            if _reboot_in(host, prev['ts'], cur['ts']):
                gap['cause'] = 'host-reboot'
            out.setdefault('sampling_gaps', []).append(gap)
    # 末尾缺失最容易被漏掉：样本只在「两条样本之间」比间隔，最后一条之后到现在的空白
    # 没人看。台账凌晨停了，报表到了晚上还在说「采样点 2000/应有 2001，漏采 0 次」。
    last_age_s = max(0.0, now - rows[-1]['ts'])
    stale = last_age_s > SAMPLE_INTERVAL_S * STALE_CYCLES
    if stale:
        unknown_s += last_age_s
        out.setdefault('sampling_gaps', []).append({
            'from': rows[-1]['iso'], 'to': '（到现在）',
            'minutes': round(last_age_s / 60),
            'missing_min': round(last_age_s / 60), 'trailing': True,
        })
    win_s = max(rows[-1]['ts'], now) - rows[0]['ts']
    out['sampling'] = {
        'interval_s': SAMPLE_INTERVAL_S,
        'gaps': gaps + (1 if stale else 0),
        # 手工补采会让实际点数多于「按间隔应有」，报出 15/11 这种明显不对的组合
        'expected': max(int(span_s / SAMPLE_INTERVAL_S) + 1, len(rows)),
        'unknown_s': round(unknown_s),
        'unknown_h': round(unknown_s / 3600, 1),
        'last_sample_age_s': round(last_age_s),
        'stale': stale,
        'coverage_pct': round(100.0 * (1 - unknown_s / win_s), 1) if win_s > 0 else 100.0,
    }

    restart_events = []
    for key in ('web', 'api', 'channel'):
        # starting 标记的样本（进程刚起、端口还没监听）不计入可用率，
        # 否则「每次升级/重启都算断线」，T4.2 的 14 天台账永远过不了。
        # 维护窗口里的 web 样本同理：那是计划内停机，单独列出，不混进「断线」。
        series = []
        planned_skipped = 0
        for r in rows:
            if _starting(r, key):
                series.append((r['ts'], None))
                continue
            if key == 'web' and _in_windows(r['ts'], windows):
                series.append((r['ts'], None))
                planned_skipped += 1
                continue
            series.append((r['ts'], r.get('comp', {}).get(key)))
        known = [(t, v) for t, v in series if v is not None]
        if not known:
            out['components'][key] = {'tracked': False, 'reason': '未启用'}
            continue
        down = [t for t, v in known if v is False]
        avail = 100.0 * (len(known) - len(down)) / len(known)
        # 连续不可用段 → 一次断线
        events, cur = [], None
        for t, v in known:
            if v is False and cur is None:
                cur = {'start': t, 'start_iso': _iso(t), 'samples': 1}
            elif v is False:
                cur['samples'] += 1
            elif cur is not None:
                cur['end'] = t
                cur['end_iso'] = _iso(t)
                cur['minutes'] = round((t - cur['start']) / 60, 1)
                events.append(cur)
                cur = None
        if cur is not None:      # 到窗口末尾还没恢复
            cur['end'] = None
            cur['end_iso'] = None
            cur['minutes'] = round((rows[-1]['ts'] - cur['start']) / 60, 1)
            cur['open'] = True
            events.append(cur)

        # 重启次数：web 看健康口上报的 uptime 回落；三者都看进程号是否换过
        restarts = 0
        for prev, cur_r in zip(rows, rows[1:]):
            hit = False
            u0, u1 = prev.get('uptime_s'), cur_r.get('uptime_s')
            if key == 'web' and u0 is not None and u1 is not None and u1 < u0 - 30:
                hit = True
            else:
                p0 = (prev.get('pid') or {}).get(key)
                p1 = (cur_r.get('pid') or {}).get(key)
                hit = bool(p0 and p1 and p0 != p1)
            if not hit:
                continue
            restarts += 1
            if key == 'web':
                restart_events.append({'ts': cur_r['ts'], 'prev_ts': prev['ts']})
        out['components'][key] = {
            'tracked': True, 'samples': len(known), 'availability_pct': round(avail, 2),
            'outages': len(events), 'downtime_min': round(sum(e['minutes'] for e in events), 1),
            'restarts': restarts, 'planned_skipped': planned_skipped, 'events': events,
        }
        for e in events:
            e['component'] = key
            out['outages'].append(e)

    out['outages'].sort(key=lambda e: e['start'])
    out['daily'] = _daily(rows, windows)
    out['resources'] = _resources(rows)
    out['code'] = _code_spans(rows)

    # 重启归因：14 天报表不能只写「重启 27 次」——那 27 次里必须分得清
    # 「我在升级」「内存自愈」「守护拉起」和「它自己崩了」。
    attr = _attribute_restarts(restart_events, windows, guard_times, host)
    # 「计划外中断」才是故障：守护拉起 / 无记录 / 机器重启 / 内存自愈。
    # 计划内维护（升级、每日刷新）也会换进程号，但那是操作者按的开关，不该打断
    # 「无故障运行」的连续性。机器重启不是应用故障，但应用确实有一段时间谁都
    # 访问不到。内存自愈最容易骗人：服务一直活着、可用率 100%、断线 0 次，
    # 但它每被 RSS 保险重启一次，进程就真的断了一次——如果只把它写进「重启归因」
    # 那一行的数字里，14 天后报表会一边写着「通过」，一边漏掉「它自己重启了 20 次」。
    unplanned = attr['guard'] + attr['unrecorded'] + attr['host_reboot'] + attr['self_heal']
    faults = attr['guard'] + attr['unrecorded']
    self_heal = len(attr['self_heal'])
    # 把现场目录和计划外中断按时间对上：±15 分钟内算同一次故障。
    out['incidents'] = {'count': len(incidents), 'linked': 0, 'missing': 0,
                        'preexisting': 0, 'dirs': [i['rel'] for i in incidents]}
    for e in faults:
        ref = e.get('guard_ts') or e['ts']
        # 上线之前的计划外中断，那时候还没有这个功能，没现场是必然的。
        # 单独计数、不算「该有却没有」——否则交付物上会挂一条与本轮无关、
        # 又永远消不掉的告警（和「每日 06:00 刷新把告警天天点亮」是同一类错误）。
        if incident_since and ref < incident_since:
            e['pre_incident'] = True
            out['incidents']['preexisting'] += 1
            continue
        hit = next((i for i in incidents if abs(i['ts'] - ref) <= INCIDENT_SPAN), None)
        if hit is None:
            out['incidents']['missing'] += 1
        else:
            e['incident'] = hit['rel']
            out['incidents']['linked'] += 1
    reasons = {}
    for e in attr['planned']:
        rr = e['window']['reason']
        reasons[rr] = reasons.get(rr, 0) + 1
    ev_out = []
    for e in (attr['planned'] + attr['self_heal'] + attr['host_reboot']
              + attr['guard'] + attr['unrecorded']):
        rec = {'ts': e['ts'], 'at': _iso(e['ts']), 'kind': e['kind']}
        if e.get('window'):
            rec['reason'] = e['window']['reason']
        if e.get('guard_ts'):
            rec['guard_ts'] = e['guard_ts']
        if e.get('incident'):
            rec['incident'] = e['incident']
        if e.get('pre_incident'):
            rec['pre_incident'] = True
        ev_out.append(rec)
    out['restarts'] = {
        'total': len(restart_events),
        'planned': len(attr['planned']),
        'self_heal': len(attr['self_heal']),
        'guard': len(attr['guard']),
        'host_reboot': len(attr['host_reboot']),
        'host_reboot_at': ['%s→%s' % (e['host']['from'], e['host']['to'])
                           for e in attr['host_reboot']],
        'unrecorded': len(attr['unrecorded']),
        'self_heal_at': [_iso(e['ts']) for e in attr['self_heal']],
        'reasons': reasons,
        'events': ev_out,
        'unrecorded_at': [_iso(e['ts']) for e in attr['unrecorded']],
    }
    # 「计划内维护」只算操作者排的窗口（升级、每日刷新、修 bug）。rss-* 是内存
    # 保险自动触发的重启，混进「计划内维护 N 次」会让结论行说「另计划内维护 20 次，
    # 不计入断线」——把 20 次自愈重启说成了 20 次正常维护。
    planned_windows = [w for w in windows
                       if not (w.get('reason') or '').startswith('rss-')]
    out['maintenance'] = {
        'windows': planned_windows, 'count': len(planned_windows),
        'minutes': round(sum(w['minutes'] for w in planned_windows), 1),
        'failed': sum(0 if w['ok'] else 1 for w in planned_windows),
    }
    # 守护拉起 = 探活连续失败过 = 服务真的不响应过。采样是 10 分钟一个点，
    # 这种几十秒的故障落不进样本，但它是「断线、已自动恢复」的事实，
    # 必须进断线明细与判定，否则「断线 ≤2」只统计了采到的、漏掉没采到的。
    web = out['components'].get('web') or {}
    for e in attr['guard']:
        # 用守护日志里的时刻（真实故障/拉起时间），而不是下一个采样点的时刻：
        # 采样点只能证明「那时已经换过进程」，守护日志才是故障发生的时刻
        gt = e.get('guard_ts') or e['ts']
        ev = {'component': 'web', 'start': gt, 'start_iso': _iso(gt),
              'end': e['ts'], 'end_iso': _iso(e['ts']), 'minutes': 0.0, 'guard': True}
        if e.get('incident'):
            ev['incident'] = e['incident']
        web.setdefault('events', []).append(ev)
        web['outages'] = web.get('outages', 0) + 1
        out['outages'].append(ev)
    if attr['guard']:
        out['outages'].sort(key=lambda e: e['start'])
    # 归类必须放在「守护拉起合成的断线」之后：守护那份断线是后加的，
    # 先归类就会漏掉它，于是「拉起前 94 秒那次探活失败」找不到归属，
    # 被写成「重启窗口：进程刚起」（2026-12-05 18:52 的实际错法）。
    out['sys_events'], out['sys_causes'] = _annotate_sys_events(
        rows, out['outages'], hi=(now if stale else None), host_reboots=host,
        windows=windows)
    # 只拿计划外中断切段：每日 06:00 的索引刷新重启会把 14 天台账永久切成
    # 一段段 24 小时，于是「最长连续运行」永远只有 1 天，看着像服务不稳，
    # 其实全是我自己按的开关。计划内维护的次数/分钟在下面单独列。
    out['longest_run_h'] = round(_longest_run(rows, unplanned) / 3600.0, 1)

    total_out = sum(c.get('outages', 0) for c in out['components'].values() if c.get('tracked'))
    worst_avail = min((c['availability_pct'] for c in out['components'].values() if c.get('tracked')),
                      default=100.0)
    days = span_s / 86400
    maint = out.get('maintenance') or {}
    extra = ''
    if maint.get('count'):
        extra = '；另计划内维护 %d 次（共 %.0f 分钟，%d 次未能恢复），不计入断线' % (
            maint['count'], maint['minutes'], maint.get('failed', 0))
        if not maint.get('failed'):
            extra = '；另计划内维护 %d 次（共 %.0f 分钟），不计入断线' % (
                maint['count'], maint['minutes'])
    if out.get('longest_run_h'):
        extra += '；最长无计划外中断运行 %.1f 小时' % out['longest_run_h']
    # 「连续运行 14 天」这句话有两个主语：机器和代码。窗口里换过代码，
    # 结论行就必须自己说出来 —— 交付报告只看结论那一行的人，不该被蒙在鼓里。
    cd = out.get('code') or {}
    if cd.get('changes'):
        extra += ('；窗口内代码变过 %d 次，当前这份只跑了 %.1f 小时，'
                  '「同一份代码连续运行」的证据从这里开始算' % (
                      cd['changes'], cd.get('cur_h') or 0))
    hb = len(attr['host_reboot'])
    if hb:
        extra += ('；机器重启 %d 次（非应用故障，但那段时间服务确实访问不到）' % hb)
    sh_note = ''
    if self_heal:
        sh_note = ('；内存自愈 %d 次（RSS 超阈值自动重启，非断线，但进程被打断）'
                   % self_heal)
    # 没数据的地方不能当「没事」：先看证据链完不完整，再谈断线几次。
    # 差一小时以内也算满天数：采样点的抖动不该让 14 天变成「还差一点」
    if stale:
        status = 'insufficient'
        reason = ('台账已停更 %.1f 小时（最后一条 %s，应 %d 分钟一条），'
                  '下面的可用率/断线都不代表现状，先确认 cron 还在跑' % (
                      last_age_s / 3600, rows[-1]['iso'], SAMPLE_INTERVAL_S // 60))
    elif unknown_s > MAX_UNKNOWN_S:
        status = 'insufficient'
        reason = ('窗口内有 %.1f 小时（占 %.0f%%）没采到点，'
                  '无法判断这段时间是否「连续运行」' % (
                      unknown_s / 3600, 100.0 * unknown_s / win_s))
    elif days < MIN_DAYS_FOR_VERDICT - 1 / 24:
        status, reason = 'in-progress', '已连续观察 %.1f 天，需满 %d 天才给 T4.2 结论%s' % (
            days, MIN_DAYS_FOR_VERDICT, extra + sh_note)
    elif (total_out <= MAX_OUTAGES and self_heal <= MAX_SELF_HEAL
          and worst_avail >= MIN_AVAILABILITY):
        status, reason = 'pass', '断线 %d 次（≤%d），最低可用率 %.2f%%%s' % (
            total_out, MAX_OUTAGES, worst_avail, extra + sh_note)
    elif total_out > MAX_OUTAGES:
        status, reason = 'fail', '断线 %d 次（>%d），最低可用率 %.2f%%%s' % (
            total_out, MAX_OUTAGES, worst_avail, extra + sh_note)
    elif self_heal > MAX_SELF_HEAL:
        status, reason = 'fail', (
            '内存自愈重启 %d 次（>%d）：RSS 超阈值由守护反复重启回收，'
            '可用率 %.2f%% 也改变不了「进程被打断过 %d 次」%s' % (
                self_heal, MAX_SELF_HEAL, worst_avail, self_heal, extra))
    else:
        status, reason = 'fail', '可用率 %.2f%%（<%s%%）%s' % (
            worst_avail, MIN_AVAILABILITY, extra + sh_note)
    out['warnings'] = _warnings(out, rows, now, stale, unknown_s, win_s)
    out['verdict'] = {'status': status, 'reason': reason, 'outages': total_out,
                      'planned_maintenance': maint.get('count', 0),
                      'min_availability_pct': round(worst_avail, 2),
                      'days': round(days, 2), 'coverage_pct': out['sampling']['coverage_pct'],
                      'unknown_h': out['sampling']['unknown_h'],
                      'longest_run_h': out.get('longest_run_h'),
                      'host_reboots': hb, 'self_heal': self_heal}
    return out


def _warnings(rep, rows, now, stale, unknown_s, win_s):
    """报表开头要让人一眼看见的「这份报表不可信」的理由。

    以前台账停更三天，报表照样输出「漏采 0 次 / 可用率 100% / 观察中」——
    仪器死了，读数却看着更漂亮。
    """
    warns = []
    if stale:
        age_h = max(0.0, now - rows[-1]['ts']) / 3600
        warns.append('台账已停更 %.1f 小时：最后一条采样在 %s（应每 %d 分钟一条）。'
                     '下面的数字只统计到那一刻，不代表现在。' % (
                         age_h, rows[-1]['iso'], SAMPLE_INTERVAL_S // 60))
    if unknown_s > MAX_UNKNOWN_S:
        warns.append('有 %.1f 小时（%.0f%% 窗口）完全没采到点，'
                     '「14 天连续运行」缺证据，不能据此判通过。' % (
                         unknown_s / 3600, 100.0 * unknown_s / max(win_s, 1)))
    host = rep.get('host') or {}
    if host.get('count'):
        evs = host.get('events') or []
        first = '、'.join('%s→%s' % (e['from'], e['to']) for e in evs[:3])
        warns.append('窗口内机器重启过 %d 次（%s）：这几段里没有观测点，是因为整台机器不在，'
                     '不是应用崩了；但「连续运行」的证据在这里断开，可用率只统计有观测的时段，'
                     '这段时间实际不可达。' % (host['count'], first))
    rr = rep.get('restarts') or {}
    if rr.get('unrecorded'):
        times = '、'.join((rr.get('unrecorded_at') or [])[:3])
        warns.append('有 %d 次重启既没有维护窗口、也不是守护拉起（%s）：'
                     '可能是崩溃 / OOM / 被外部 kill，查 logs/app.log 与 logs/guard.log。' % (
                         rr['unrecorded'], times or '时间未知'))
    if rr.get('self_heal'):
        times = '、'.join((rr.get('self_heal_at') or [])[:3])
        warns.append('窗口内内存自愈 %d 次（%s）：RSS 超 7.8G 由守护主动重启回收。'
                     '这不是断线，进程是被怕它 OOM 的保险打断的；但「连续运行」的证据'
                     '在这些时刻断开——先看资源趋势里的 RSS 增速，再决定调阈值还是减入库压力。'
                     % (rr['self_heal'], times or '时间未知'))
    lr = rep.get('longest_run_h')
    days = (rep.get('window') or {}).get('days') or 0
    n_un = ((rr.get('guard') or 0) + (rr.get('unrecorded') or 0)
            + (rr.get('self_heal') or 0))
    if days >= 7 and n_un and lr is not None and lr < 24 * min(7.0, days):
        warns.append('窗口内有 %d 次计划外中断（守护拉起/无记录/内存自愈），'
                     '最长无计划外中断运行只有 %.1f 小时：「连续运行」的证据在每个'
                     '计划外中断处断开，验收前应让最后一段跑满 7 天。' % (n_un, lr))
    inc = rep.get('incidents') or {}
    if inc.get('missing'):
        times = [e.get('at') or '' for e in (rr.get('events') or [])
                 if e.get('kind') in ('guard', 'unrecorded')
                 and not e.get('incident') and not e.get('pre_incident')]
        warns.append('有 %d 次计划外中断没留下现场（%s）：出事那几十秒的 app.log/dmesg '
                     '可能已被轮转，事后只能看到「进程号变了」。' % (
                         inc['missing'], '、'.join(times[:3]) or '时间未知'))
    cd = rep.get('code') or {}
    if cd.get('changes'):
        warns.append('窗口内代码变过 %d 次（当前指纹 %s，自 %s 起，已 %.1f 小时）：'
                     '这 14 天不是同一份代码跑出来的，「连续运行」的证据要按最后一份代码'
                     '重新累计，验收前先冻结代码。' % (
                         cd['changes'], cd.get('fp') or '?',
                         cd.get('cur_first') or '?', cd.get('cur_h') or 0))
    return warns


def recheck_open(rep, probe=None):
    """报表末尾的「仍在故障中」必须现探一次再说。

    最后一条样本失败 ≠ 现在还在故障：进程可能刚被拉起、或者那一刻只是冷启动。
    之前报表会照着 40 分钟前的样本说「仍在故障中」，看着像服务挂了，实际早好了。
    纯函数 analyse 保持可测（不碰网络），复探只在这里做，且探针可注入。
    """
    open_ev = [e for e in (rep.get('outages') or []) if e.get('open')]
    if not open_ev:
        return rep
    urls = {'web': WEB, 'api': API, 'channel': CHANNEL}
    do_probe = probe or (lambda url: _http_json(url, timeout=8))
    res = {}
    for e in open_ev:
        url = urls.get(e['component'])
        if not url:
            continue
        ok, body, ms = do_probe(url)
        res[e['component']] = {
            'ok': bool(ok), 'ms': ms, 'at': _iso(),
            'error': None if ok else str((body or {}).get('error'))[:120],
        }
    rep['live_recheck'] = res
    return rep


def _outage_tail(rep, e):
    """断线事件的状态词：区分「样本里没恢复」和「现在仍然坏」。"""
    if e.get('guard'):
        return '探活失败后由守护自动拉起（故障短于采样间隔，未落入采样点）'
    if not e.get('open'):
        return '恢复于 %s' % e['end_iso']
    lr = (rep.get('live_recheck') or {}).get(e['component'])
    if lr is None:
        return '到采样末尾未恢复（出报表时未复探）'
    if lr.get('ok'):
        return '采样末尾未恢复，出报表时复探已 OK（%s）' % lr['at']
    return '仍在故障中（复探 %s 仍失败）' % lr['at']


def render_text(rep):
    L = []
    w = rep.get('window')
    if not w:
        L.append('稳定性：还没有数据。先跑 ./venv/bin/python stability.py --sample')
        return '\n'.join(L)
    L.append('稳定性台账  %s → %s（%.1f 天）' % (w['from'], w['to'], w['days']))
    for warn in (rep.get('warnings') or []):
        L.append('⚠ ' + warn)
    s = rep['sampling']
    L.append('采样点 %d / 应有约 %d，漏采 %d 次，无采样 %.1f 小时（覆盖 %.1f%%）' % (
        rep['samples'], s['expected'], s['gaps'], s.get('unknown_h', 0.0),
        s.get('coverage_pct', 100.0)))
    L.append('')
    L.append('%-8s %10s %8s %10s %8s' % ('组件', '可用率', '断线', '停机(分)', '重启'))
    for key, c in rep['components'].items():
        if not c.get('tracked'):
            L.append('%-8s %10s %8s %10s %8s   （%s）' % (key, '—', '—', '—', '—', c.get('reason', '')))
            continue
        L.append('%-8s %9.2f%% %8d %10.1f %8d' % (
            key, c['availability_pct'], c['outages'], c['downtime_min'], c['restarts']))
    rr = rep.get('restarts') or {}
    if rr.get('total'):
        reasons = rr.get('reasons') or {}
        top = sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        detail = '、'.join('%s×%d' % (k, v) for k, v in top)
        if len(reasons) > 3:
            detail += ' 等 %d 种原因' % len(reasons)
        L.append('重启归因：计划内 %d（%s）｜内存自愈 %d｜机器重启 %d｜守护拉起 %d｜无记录 %d' % (
            rr.get('planned', 0), detail or '—', rr.get('self_heal', 0),
            rr.get('host_reboot', 0), rr.get('guard', 0), rr.get('unrecorded', 0)))
        sh = rr.get('self_heal') or 0
        if sh:
            at = '、'.join((rr.get('self_heal_at') or [])[:3])
            L.append('内存自愈：%d 次（RSS 超 7.8G 自动重启，非断线；「连续运行」在这些时刻'
                     '断开%s）' % (sh, '：' + at if at else ''))
    host = rep.get('host') or {}
    if host.get('count'):
        L.append('机器重启：%d 次（整台机器不在，非应用故障；这几段没有观测点，但服务确实不可达）'
                 % host['count'])
        for e in host['events'][-5:]:
            since = ('%.1f 分钟' % e['since_up_min']) if e.get('since_up_min') is not None else '?'
            L.append('  ⟳ %s → %s（间隔 %d 分钟；重启后已运行 %s）' % (
                e['from'], e['to'], e['gap_min'], since))
    lr = rep.get('longest_run_h')
    if lr is not None:
        L.append('最长无计划外中断运行：%.1f 小时（计划内维护不算中断）' % lr)
    m = rep.get('maintenance') or {}
    if m.get('count'):
        L.append('维护窗口：%d 次共 %.0f 分钟（计划内停机，不计入断线；明细见 Markdown 报表）' % (
            m['count'], m['minutes']))
    inc = rep.get('incidents') or {}
    rr_ = rep.get('restarts') or {}
    un_planned = (rr_.get('guard') or 0) + (rr_.get('unrecorded') or 0)
    pre = inc.get('preexisting') or 0
    if inc.get('count') or un_planned:
        line = '故障现场：%d 份留存（data/stability/incidents/），已对上 %d/%d 次计划外中断' % (
            inc.get('count', 0), inc.get('linked', 0), max(0, un_planned - pre))
        if pre:
            line += '；另 %d 次在本功能上线前（未可能留存）' % pre
        L.append(line)
    cd = rep.get('code') or {}
    if cd.get('fp'):
        line = '代码版本：%s（当前这段 %.1f 小时' % (cd['fp'], cd.get('cur_h') or 0)
        line += '，窗口内变更 %d 次）' % cd['changes'] if cd.get('changes') else '，窗口内未变）'
        L.append(line)
    daily = rep.get('daily') or []
    if daily:
        L.append('')
        if len(daily) >= 2:
            L.append('按天趋势（web 可用率，一格一天）：')
            L.append('  ' + _sparkline([d['availability_pct'].get('web') for d in daily]))
        else:
            L.append('按天趋势：目前只有 1 天数据，满两天后这里会出现逐日对比。')
        for d in daily:
            av = d['availability_pct']
            parts = []
            for k in ('web', 'api', 'channel'):
                parts.append('%s %s' % (k, ('%.2f%%' % av[k]) if av[k] is not None else '—'))
            n_start = d.get('starting') or 0
            n_plan = d.get('planned') or 0
            bits = []
            if n_start:
                bits.append('%d 条启动中' % n_start)
            if n_plan:
                bits.append('%d 条维护窗口' % n_plan)
            tail = ('（%s，不计入）' % ' / '.join(bits)) if bits else ''
            L.append('  %s  %3d 样本%s  %s' % (d['day'], d['samples'], tail, '  '.join(parts)))

    res = rep.get('resources') or {}
    if res.get('rss') or res.get('disk'):
        L.append('')
        L.append('资源趋势：')
        r = res.get('rss')
        if r:
            trend = ('日均 %+.1f MB/天' % r['per_day']) if r.get('per_day') is not None \
                else '窗口不足 1 天，暂不给日均'
            L.append('  内存 RSS  %.0f → %.0f MB（%+0.0f，%s，峰值 %.0f）%s' % (
                r['first'], r['last'], r['delta'], trend, r['max'],
                '  ⚠ 疑似泄漏' if r.get('leak_suspect') else ''))
        dk = res.get('disk')
        if dk:
            trend = ('日均 %+.1f MB/天' % dk['per_day']) if dk.get('per_day') is not None \
                else '窗口不足 1 天，暂不给日均'
            L.append('  磁盘可用  %.0f → %.0f MB（%+0.0f，%s）' % (
                dk['first'], dk['last'], dk['delta'], trend))

    if rep['outages']:
        L.append('')
        L.append('断线明细：')
        for e in rep['outages']:
            tail = _outage_tail(rep, e)
            L.append('  ✗ %-7s %s 起，持续 %.0f 分钟，%s' % (
                e['component'], e['start_iso'], e['minutes'], tail))
            if e.get('incident'):
                L.append('      现场：%s（app.log 尾部 / dmesg / 探活结果）' % e['incident'])
    if rep.get('sys_events'):
        L.append('')
        counts = (rep.get('sys_causes') or {}).get('counts') or []
        names = dict(SYS_CAUSE_NAMES)
        tail = ('（%s）' % '，'.join('%s %d' % (names.get(k, k), n) for k, n in counts)) if counts else ''
        L.append('同期系统记录（health_guard）%s：' % tail)
        for e in rep['sys_events'][-8:]:
            cause = (e.get('cause') or {}).get('text') or ''
            L.append('  · ' + e['line'] + (('  → ' + cause) if cause else ''))
    if rep.get('sampling_gaps'):
        L.append('')
        L.append('采样中断：')
        for g in rep['sampling_gaps'][:10]:
            tag = '  ← 到现在还没恢复' if g.get('trailing') else ''
            mark = '⟳ 机器重启' if g.get('cause') == 'host-reboot' else '⋯'
            L.append('  %s %s → %s（%d 分钟，缺约 %d 分钟）%s' % (
                mark, g['from'], g['to'], g['minutes'],
                g.get('missing_min', g['minutes']), tag))
    v = rep['verdict']
    L.append('')
    L.append('结论：%s — %s' % ({'pass': '通过', 'fail': '未通过',
                                  'in-progress': '观察中', 'no-data': '无数据',
                                  'insufficient': '数据不足'}[v['status']],
                                 v['reason']))
    return '\n'.join(L)


def render_markdown(rep):
    """Markdown 版报表：方便贴进周报或存进知识库。"""
    L = ['# 稳定性台账报表', '']
    w = rep.get('window')
    if not w:
        L.append('还没有采样点。先跑 `./venv/bin/python stability.py --sample`。')
        return '\n'.join(L)
    smp = rep.get('sampling') or {}
    for warn in (rep.get('warnings') or []):
        L.append('> ⚠ %s' % warn)
        L.append('')
    L.append('- 窗口：%s → %s（%.1f 天）' % (w['from'], w['to'], w['days']))
    L.append('- 采样：%d 点 / 应有约 %d，漏采 %d 次，无采样 %.1f 小时（覆盖 %.1f%%）' % (
        rep.get('samples', 0), smp.get('expected', 0), smp.get('gaps', 0),
        smp.get('unknown_h', 0.0), smp.get('coverage_pct', 100.0)))
    L.append('')

    L.append('## 组件')
    L.append('')
    L.append('| 组件 | 可用率 | 断线 | 停机(分) | 重启 |')
    L.append('|---|---|---|---|---|')
    for key, c in (rep.get('components') or {}).items():
        if not c.get('tracked'):
            L.append('| %s | — | — | — | — |' % key)
            continue
        L.append('| %s | %.2f%% | %d | %.1f | %d |' % (
            key, c['availability_pct'], c['outages'], c['downtime_min'], c['restarts']))
    L.append('')

    rr = rep.get('restarts') or {}
    if rr.get('total'):
        L.append('## 重启归因')
        L.append('')
        L.append('| 类别 | 次数 | 说明 |')
        L.append('|---|---|---|')
        reasons = rr.get('reasons') or {}
        detail = '、'.join('%s×%d' % (k, v) for k, v in sorted(reasons.items(),
                                                               key=lambda kv: (-kv[1], kv[0])))
        L.append('| 计划内维护 | %d | %s |' % (rr.get('planned', 0), detail or '—'))
        sh = rr.get('self_heal', 0)
        L.append('| 内存自愈 | %d | %s |' % (
            sh, ('RSS 超 7.8G 由守护主动重启回收（reason=rss-*），非断线；'
                 '「连续运行」在这些时刻断开：' +
                 '、'.join((rr.get('self_heal_at') or [])[:5])) if sh
            else '—（RSS 未触发 7.8G 保险）'))
        hb = rr.get('host_reboot', 0)
        L.append('| 机器重启 | %d | %s |' % (
            hb, ('整台机器重启（boot_id / 主机 uptime 变化）：' +
                 '、'.join((rr.get('host_reboot_at') or [])[:5])) if hb
            else '—（非应用故障，服务这段时间同样不可达）'))
        L.append('| 守护拉起 | %d | 连续探活失败后自动重启（见 logs/guard.log） |' % rr.get('guard', 0))
        rec = rr.get('unrecorded', 0)
        L.append('| 无记录 | %d | %s |' % (
            rec, ('**需排查**：' + '、'.join((rr.get('unrecorded_at') or [])[:5]))
            if rec else '—'))
        L.append('')
        m = rep.get('maintenance') or {}
        if m.get('windows'):
            L.append('### 维护窗口')
            L.append('')
            L.append('| 开始 | 结束 | 分钟 | 原因 | 结果 | 来源 |')
            L.append('|---|---|---|---|---|---|')
            for w in m['windows'][-15:]:
                L.append('| %s | %s | %.1f | %s | %s | %s |' % (
                    w['from'], w['to'], w['minutes'],
                    (w.get('reason') or '').replace('|', '\\|'),
                    '正常' if w.get('ok') else '**未恢复**', w.get('source') or '—'))
            if len(m['windows']) > 15:
                L.append('')
                L.append('（共 %d 次维护，上表只列最近 15 次）' % len(m['windows']))
            L.append('')
    host = rep.get('host') or {}
    if host.get('count'):
        L.append('### 机器重启')
        L.append('')
        L.append('应用层读数只能证明「应用没响应」，证明不了「机器不在地」。NAS 重启那几分钟'
                 '采样脚本自己也在关机，台账上只留一个洞——看着像「什么都没发生」。'
                 '每点记主机 uptime 与本次开机 boot_id，这张表把那些洞标成机器重启：'
                 '不是应用故障，但那段时间服务确实访问不到，「连续运行」在这里断开。')
        L.append('')
        L.append('| 从 | 到 | 无观测(分) | 重启后已运行(分) | 判据 |')
        L.append('|---|---|---|---|---|')
        for e in host['events'][-20:]:
            L.append('| %s | %s | %d | %s | %s |' % (
                e['from'], e['to'], e['gap_min'],
                ('%.1f' % e['since_up_min']) if e.get('since_up_min') is not None else '?',
                'boot_id 变化' if e.get('how') == 'boot-id' else '主机 uptime 回落'))
        L.append('')
    lr = rep.get('longest_run_h')
    if lr is not None:
        L.append('- 最长无计划外中断运行：%.1f 小时（计划内维护不计）' % lr)
        L.append('')
    inc = rep.get('incidents') or {}
    rr = rep.get('restarts') or {}
    un_planned = (rr.get('guard') or 0) + (rr.get('unrecorded') or 0)
    pre = inc.get('preexisting') or 0
    if inc.get('count') or un_planned:
        line = ('- 故障现场：%d 份留存（`data/stability/incidents/`），已对上 %d/%d 次计划外中断'
                % (inc.get('count', 0), inc.get('linked', 0), max(0, un_planned - pre)))
        if pre:
            line += '；另 %d 次在本功能上线前（未可能留存）' % pre
        L.append(line)
        L.append('')
    cd = rep.get('code') or {}
    if cd.get('spans'):
        L.append('## 代码版本')
        L.append('')
        L.append('台账每 10 分钟记一次关键文件内容指纹。本机没有 git，进程号只能证明「换过」，'
                 '证明不了「没换过」；这张表回答「14 天里跑的是不是同一份代码」。'
                 '记的是磁盘上的内容——改完还没重启的改动也算一次变更（宁可多报，不可漏报）。')
        L.append('')
        L.append('| 指纹 | 首次 | 末次 | 样本 | 说明 |')
        L.append('|---|---|---|---|---|')
        cur_fp = cd.get('fp')
        for s in cd['spans'][-10:]:
            note = ('**当前**，已 %.1f 小时' % (cd.get('cur_h') or 0)) \
                if s['fp'] and s['fp'] == cur_fp else ('本次改动前（无指纹）' if not s['fp'] else '历史')
            L.append('| `%s` | %s | %s | %d | %s |' % (
                s['fp'] or '—', s['first'], s['last'], s['samples'], note))
        L.append('')

    daily = rep.get('daily') or []
    if daily:
        L.append('## 按天')
        L.append('')
        L.append('| 日期 | 样本 | 启动中 | 维护 | web | api | channel |')
        L.append('|---|---|---|---|---|---|---|')
        for d in daily:
            av = d['availability_pct']
            def fmt(v):
                return '%.2f%%' % v if v is not None else '—'
            L.append('| %s | %d | %d | %d | %s | %s | %s |' % (
                d['day'], d['samples'], d.get('starting') or 0, d.get('planned') or 0,
                fmt(av.get('web')), fmt(av.get('api')), fmt(av.get('channel'))))
        L.append('')

    res = rep.get('resources') or {}
    if res.get('rss') or res.get('disk'):
        L.append('## 资源')
        L.append('')
        r = res.get('rss')
        if r:
            pd = ('%+.1f MB/天' % r['per_day']) if r.get('per_day') is not None else '窗口不足 1 天'
            L.append('- 内存 RSS：%.0f → %.0f MB（%+0.0f，%s，峰值 %.0f）%s' % (
                r['first'], r['last'], r['delta'], pd, r['max'],
                ' **疑似泄漏**' if r.get('leak_suspect') else ''))
        dk = res.get('disk')
        if dk:
            pd = ('%+.1f MB/天' % dk['per_day']) if dk.get('per_day') is not None else '窗口不足 1 天'
            L.append('- 磁盘可用：%.0f → %.0f MB（%+0.0f，%s）' % (
                dk['first'], dk['last'], dk['delta'], pd))
        L.append('')

    if rep.get('outages'):
        L.append('## 断线明细')
        L.append('')
        for e in rep['outages']:
            tail = _outage_tail(rep, e)
            L.append('- **%s** %s 起，持续 %.0f 分钟，%s' % (
                e['component'], e['start_iso'], e['minutes'], tail))
            if e.get('incident'):
                L.append('  - 现场：`%s`（`app.log.tail` / `kernel.txt` / `meta.json`）'
                         % e['incident'])
        L.append('')

    inc = rep.get('incidents') or {}
    if inc.get('dirs'):
        L.append('## 故障现场')
        L.append('')
        L.append('health_guard 决定重启之前抄下的现场，供事后追原因（最近 10 份）：')
        L.append('')
        L.append('| 目录 |')
        L.append('|---|')
        for d in inc['dirs'][-10:]:
            L.append('| `%s` |' % d)
        L.append('')

    if rep.get('sys_events'):
        L.append('## 同期系统记录')
        L.append('')
        counts = (rep.get('sys_causes') or {}).get('counts') or []
        names = dict(SYS_CAUSE_NAMES)
        if counts:
            L.append('归类：' + '，'.join('%s %d 条' % (names.get(k, k), n) for k, n in counts) + '。')
            L.append('')
        L.append('| 时间 | 记录 | 台账归类 |')
        L.append('|---|---|---|')
        for e in rep['sys_events'][-12:]:
            body = e['line']
            if body.startswith(e['iso']):
                body = body[len(e['iso']):].strip()
            cause = ((e.get('cause') or {}).get('text') or '').replace('|', '\\|')
            L.append('| %s | %s | %s |' % (e['iso'], body.replace('|', '\\|'), cause))
        L.append('')

    if rep.get('sampling_gaps'):
        L.append('## 采样中断')
        L.append('')
        L.append('| 从 | 到 | 时长(分) | 缺(分) | 备注 |')
        L.append('|---|---|---|---|---|')
        for g in rep['sampling_gaps'][:20]:
            L.append('| %s | %s | %d | %d | %s |' % (
                g['from'], g['to'], g['minutes'],
                g.get('missing_min', g['minutes']),
                '到现在还没恢复' if g.get('trailing')
                else ('机器重启（见上表）' if g.get('cause') == 'host-reboot'
                      else '机器关机/睡眠/采集中断')))
        L.append('')

    v = rep.get('verdict') or {}
    name = {'pass': '通过', 'fail': '未通过', 'in-progress': '观察中',
            'no-data': '无数据', 'insufficient': '数据不足'}
    L.append('## 结论')
    L.append('')
    L.append('%s — %s' % (name.get(v.get('status'), v.get('status')), v.get('reason', '')))
    return '\n'.join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description='长期稳定性台账')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--sample', action='store_true', help='采一个点（cron 用）')
    g.add_argument('--report', nargs='?', const=14, type=int, metavar='DAYS',
                   help='出报表，默认 14 天')
    ap.add_argument('--json', action='store_true', help='机器可读输出')
    ap.add_argument('--md', metavar='PATH', help='额外写一份 Markdown 报表')
    args = ap.parse_args(argv)

    if args.sample:
        rec = sample()
        ok = all(v for v in rec['comp'].values() if v is not None)
        print('%s sample web=%s api=%s channel=%s%s' % (
            rec['iso'], rec['comp']['web'], rec['comp']['api'],
            rec['comp']['channel'],
            '' if ok else ' [DEGRADED]'))
        return 0

    days = args.report if args.report else 14
    rep = recheck_open(analyse(_load(days),
                               windows=load_maintenance(days),
                               guard_times=load_guard_restarts(days),
                               incidents=load_incidents(days),
                               incident_since=load_incident_since()))
    if args.md:
        try:
            with open(args.md, 'w', encoding='utf-8') as f:
                f.write(render_markdown(rep) + '\n')
            print('Markdown 报表已写入 %s' % args.md)
        except OSError as e:
            print('写 %s 失败：%s' % (args.md, e))
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    elif not args.md:
        print(render_text(rep))
    status = rep['verdict']['status']
    return {'pass': 0, 'in-progress': 0, 'no-data': 2, 'insufficient': 2,
            'fail': 1}.get(status, 1)


if __name__ == '__main__':
    sys.exit(main())
