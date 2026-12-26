#!/usr/bin/env python3
"""tools/incident.py — 故障现场留存（T4.2「断线原因」的证据）。

为什么要有这个
--------------
T4.2 的交付物是「断线次数**与原因**」。真挂的那一刻，唯一能说明原因的
东西就在接下来 30 秒的日志里：进程 traceback、OOM 的 dmesg 行、探活
返回码、当时的内存。等 14 天后再回看，`app.log` 早被 log_rotate.py 轮转
（默认 10MB × 6 份）冲掉，`dmesg` 也被后续内核消息挤走 —— 台账里只剩
一句「进程号变了」，原因永远查不出来。

所以在 health_guard.sh 决定重启之前，先把现场抄一份到
`data/stability/incidents/<YYYYmmdd-HHMMSS>-<reason>/`：

    meta.json          时间/原因/pid/uptime/RSS/探活结果/机器 uptime/最后采样
    app.log.tail       主站日志末尾 400 行（traceback 就在这）
    guard.log.tail     守护日志末尾 200 行
    api.log.tail       API 服务日志末尾 100 行
    ledger.tail        台账最后 3 条样本（断线从哪一刻开始）
    kernel.txt         dmesg / journalctl -k 末尾（OOM kill 线索，读不到就写明）
    system.txt         uptime / loadavg / free / df

设计约束
--------
- **绝不能拖慢重启**：只做本地文件尾部读取 + 一次 3 秒探活，失败即放弃，
  任何异常都吞掉（`|| true` 调用）。现场留存是锦上添花，救服务是主线。
- **有上限**：默认留最近 60 份，超了删最旧的（一次故障约几十 KB）。
- 目录名带时间戳和原因，报表靠时间戳把它和断线事件对起来（±15 分钟）。

用法
----
    ./venv/bin/python tools/incident.py capture --reason web-unresponsive
    ./venv/bin/python tools/incident.py capture --reason oom --fails 3 --keep 20
    ./venv/bin/python tools/incident.py list
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import kb_env  # noqa: E402  配置口径与 env.sh 一致
DEFAULT_DIR = os.path.join(ROOT, 'data/stability/incidents')
LOGS = os.environ.get('RAG_LOG_DIR') or os.path.join(ROOT, 'logs')
HEALTH_URL = os.environ.get('KB_HEALTH_URL') or (kb_env.web_base() + '/health')
DIR_RE = re.compile(r'^\d{8}-\d{6}-[A-Za-z0-9_.-]+$')


def _ts() -> int:
    return int(time.time())


def _iso(t: int | None = None) -> str:
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(t if t else _ts()))


def tail_lines(path: str, n: int = 200, max_bytes: int = 4 * 1024 * 1024) -> str:
    """读文件末尾 n 行（从尾部 seek，不整个读进来）。读不到返回空串。"""
    try:
        size = os.path.getsize(path)
        with open(path, 'rb') as f:
            if size > max_bytes:
                f.seek(-max_bytes, os.SEEK_END)
                f.readline()          # 丢掉半行
            data = f.read().decode('utf-8', 'replace')
    except OSError:
        return ''
    lines = data.splitlines()
    return '\n'.join(lines[-n:]) + ('\n' if lines else '')


def _proc_bits(pid: int | None) -> dict:
    out = {'pid': pid, 'alive': False, 'uptime_s': None, 'rss_mb': None}
    if not pid:
        return out
    base = '/proc/%d' % pid
    if not os.path.isdir(base):
        return out
    out['alive'] = True
    try:
        with open(base + '/status', encoding='utf-8') as f:
            for line in f:
                if line.startswith('VmRSS:'):
                    out['rss_mb'] = round(int(line.split()[1]) / 1024)
    except OSError:
        pass
    try:
        with open(base + '/stat', encoding='utf-8') as f:
            parts = f.read().rsplit(')', 1)[-1].split()
        start_ticks = int(parts[19])          # 第 22 个字段：starttime
        with open('/proc/uptime', encoding='utf-8') as f:
            uptime = float(f.read().split()[0])
        out['uptime_s'] = round(uptime - start_ticks / os.sysconf('SC_CLK_TCK'))
    except (OSError, ValueError, IndexError):
        pass
    return out


def _boot_iso() -> str | None:
    try:
        with open('/proc/uptime', encoding='utf-8') as f:
            up = float(f.read().split()[0])
        return _iso(_ts() - int(up))
    except (OSError, ValueError):
        return None


def _probe(url: str = HEALTH_URL, timeout: float = 3.0) -> str:
    """探活一次，把结果写成一行（成功是 JSON 片段，失败是错误）。"""
    import urllib.error
    import urllib.request
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            body = r.read(2000).decode('utf-8', 'replace')
            return 'HTTP %d %s' % (r.status, body.replace('\n', ' ')[:300])
    except urllib.error.HTTPError as e:
        return 'HTTPError %s %s' % (e.code, e.reason)
    except Exception as e:                     # noqa: BLE001 —— 现场尽量记下来
        return '%s: %s' % (type(e).__name__, e)


def _sysinfo() -> str:
    bits = ['time: %s' % _iso(), 'boot: %s' % (_boot_iso() or '?'),
            'host: %s' % os.uname().nodename]
    try:
        with open('/proc/loadavg', encoding='utf-8') as f:
            bits.append('loadavg: ' + f.read().strip())
        with open('/proc/meminfo', encoding='utf-8') as f:
            for line in f:
                if line.startswith(('MemTotal:', 'MemAvailable:', 'SwapFree:')):
                    bits.append(line.strip())
    except OSError:
        pass
    for cmd in (['free', '-m'], ['df', '-h', '/vol2']):
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            if p.returncode == 0 and p.stdout.strip():
                bits.append('$ ' + ' '.join(cmd) + '\n' + p.stdout.strip())
        except (OSError, subprocess.SubprocessError):
            pass
    return '\n'.join(bits) + '\n'


def _kernel() -> str:
    """内核日志：OOM kill 只在这里留名。读不到（非 root）就写明原因。

    两条路都试：本机 trim.openclaw 读 dmesg 是 EPERM（实测），但 journalctl -k
    在部分发行版对普通用户可读；只试第一条就等于默认「永远拿不到内核日志」。
    """
    errs = []
    for cmd in (['dmesg'], ['journalctl', '-k', '-n', '80', '--no-pager']):
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
        except (OSError, subprocess.SubprocessError) as e:
            errs.append('%s: %s' % (cmd[0], e))
            continue
        text = (p.stdout or '').strip()
        if text:
            return '\n'.join(text.splitlines()[-80:]) + '\n'
        err = (p.stderr or '').strip().splitlines()
        errs.append('%s: %s' % (cmd[0], (err[0][:160] if err else '空输出')))
    return '# 内核日志不可读（%s）；OOM 线索需用 root 另查\n' % '；'.join(errs)


def _ledger_tail(n: int = 3) -> list:
    """台账最后 n 条样本：断线究竟从哪一刻开始，采样点说了算。"""
    stab = os.environ.get('RAG_STAB_DIR') or os.path.join(ROOT, 'data/stability')
    try:
        files = sorted(f for f in os.listdir(stab) if f.endswith('.jsonl'))
    except OSError:
        return []
    out = []
    for fn in files:
        for line in tail_lines(os.path.join(stab, fn), n).splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out[-n:]


def prune(root: str, keep: int) -> list:
    """只保留最近 keep 份现场；返回被删的目录名。"""
    if keep <= 0 or not os.path.isdir(root):
        return []
    names = sorted(n for n in os.listdir(root) if DIR_RE.match(n))
    gone = names[:-keep] if len(names) > keep else []
    for n in gone:
        shutil.rmtree(os.path.join(root, n), ignore_errors=True)
    return gone


def capture(reason: str = 'unknown', fails: int | None = None, out_dir: str | None = None,
            keep: int = 60, probe_url: str | None = None, ledger: bool = True) -> str:
    """抄一份现场，返回目录路径。任何一步失败都不影响其它步。"""
    root = out_dir or os.environ.get('RAG_INCIDENT_DIR') or DEFAULT_DIR
    ts = _ts()
    safe = re.sub(r'[^A-Za-z0-9_.-]+', '-', reason)[:40] or 'unknown'
    name = time.strftime('%Y%m%d-%H%M%S', time.localtime(ts)) + '-' + safe
    path = os.path.join(root, name)
    try:
        os.makedirs(path, exist_ok=True)
    except OSError as e:
        print('incident: 建目录失败 %s: %s' % (path, e), file=sys.stderr)
        return ''

    pidfile = os.path.join(LOGS, 'app.pid')
    pid = None
    try:
        pid = int(open(pidfile, encoding='utf-8').read().strip())
    except (OSError, ValueError):
        pass
    proc = _proc_bits(pid)

    meta = {
        'ts': ts, 'iso': _iso(ts), 'reason': reason, 'fails': fails,
        'pid': pid, 'pid_alive': proc['alive'], 'uptime_s': proc['uptime_s'],
        'rss_mb': proc['rss_mb'], 'boot_iso': _boot_iso(),
        'probe': _probe(probe_url or HEALTH_URL), 'host': os.uname().nodename,
        'dir': name,
    }
    files = {
        'app.log.tail': tail_lines(os.path.join(LOGS, 'app.log'), 400),
        'guard.log.tail': tail_lines(os.environ.get('RAG_GUARD_LOG') or os.path.join(LOGS, 'guard.log'), 200),
        'api.log.tail': tail_lines(os.path.join(LOGS, 'api.log'), 100),
        'kernel.txt': _kernel(),
        'system.txt': _sysinfo(),
    }
    if ledger:
        files['ledger.tail'] = ''.join(
            json.dumps(r, ensure_ascii=False) + '\n' for r in _ledger_tail(3))
    for fn, body in files.items():
        try:
            with open(os.path.join(path, fn), 'w', encoding='utf-8') as f:
                f.write(body or '')
        except OSError:
            pass
    try:
        with open(os.path.join(path, 'meta.json'), 'w', encoding='utf-8') as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
    except OSError:
        pass
    prune(root, keep)
    return path


def list_incidents(root: str | None = None) -> list:
    root = root or os.environ.get('RAG_INCIDENT_DIR') or DEFAULT_DIR
    out = []
    try:
        names = sorted(n for n in os.listdir(root) if DIR_RE.match(n))
    except OSError:
        return out
    for n in names:
        try:
            with open(os.path.join(root, n, 'meta.json'), encoding='utf-8') as f:
                meta = json.load(f)
        except (OSError, ValueError):
            meta = {}
        out.append({'name': n, 'path': os.path.join(root, n),
                    'ts': meta.get('ts'), 'iso': meta.get('iso') or n[:17],
                    'reason': meta.get('reason') or '?',
                    'probe': meta.get('probe') or '',
                    'rss_mb': meta.get('rss_mb'), 'pid_alive': meta.get('pid_alive')})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='故障现场留存（T4.2 断线原因证据）')
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('capture', help='现在抄一份现场')
    c.add_argument('--reason', default='unknown')
    c.add_argument('--fails', type=int, default=None)
    c.add_argument('--out', default=None)
    c.add_argument('--keep', type=int, default=60)
    c.add_argument('--no-ledger', action='store_true')
    l = sub.add_parser('list', help='列出现有现场')
    l.add_argument('--out', default=None)
    args = ap.parse_args(argv)

    if args.cmd == 'capture':
        path = capture(args.reason, fails=args.fails, out_dir=args.out,
                       keep=args.keep, ledger=not args.no_ledger)
        print(path or 'capture-failed')
        return 0 if path else 1
    rows = list_incidents(args.out)
    for r in rows:
        print('%s  %-18s %s  rss=%s  %s' % (
            r['iso'], r['reason'], r['name'], r['rss_mb'], (r['probe'] or '')[:60]))
    print('共 %d 份现场' % len(rows))
    return 0


if __name__ == '__main__':
    sys.exit(main())
