#!/usr/bin/env python3
"""tools/diag.py — 一键诊断包（施工计划 T3.9「日志诊断」）。

装到别人 NAS 上以后，用户说不清楚"为什么不能用"，远程也看不到屏幕。
这个工具把排障需要的东西一次收齐，打成 zip 发回来即可：

    版本/平台/依赖        —— 到底跑的是什么
    端口健康              —— 主服务、通道、网关能不能连
    配额用量              —— 是不是磁盘满了
    数据库计数            —— 文档/块/会话/消息有没有丢
    最近日志尾部          —— app.log / channel.out / watchdog.log
    脱敏后的配置          —— 路径和开关，token 类一律打码

用法：
    ./venv/bin/python tools/diag.py              # 生成 zip（exports/diag-*.zip）
    ./venv/bin/python tools/diag.py --json       # 只打印摘要 JSON
    ./venv/bin/python tools/diag.py --out /tmp/d.zip
    ./venv/bin/python tools/diag.py --no-logs    # 不带日志（日志大时用）

注意：诊断包只在本机生成，不会外发；发给别人前请自己看一眼 logs 里有没有敏感内容。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import traceback
import urllib.request
import zipfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

try:
    import config
except Exception:                                    # pragma: no cover
    config = None

SECRET_RE = re.compile(
    r'(?i)(api[_-]?key|token|secret|password|passwd|authorization)'
    r'(["\']?\s*[:=]\s*["\']?)([A-Za-z0-9_\-\.\+/=%]{8,})')
SK_RE = re.compile(r'\bsk-[A-Za-z0-9_\-]{8,}')


def redact(text: str) -> str:
    text = SECRET_RE.sub(lambda m: f'{m.group(1)}{m.group(2)}***', text)
    text = SK_RE.sub('sk-***', text)
    return text


def _http(url: str, timeout: float = 3.0) -> dict:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=timeout) as r:
            body = r.read(4000).decode('utf-8', 'replace')
        try:
            return {'ok': True, 'body': json.loads(body)}
        except Exception:
            return {'ok': True, 'body': body[:1000]}
    except Exception as e:
        return {'ok': False, 'error': f'{type(e).__name__}: {e}'}


def _db_count(path: str, table: str) -> int | None:
    if not path or not os.path.exists(path):
        return None
    try:
        with sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=3) as c:
            return int(c.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0])
    except Exception:
        return None


def _dir_mb(path: str) -> float:
    total = 0
    if not path or not os.path.isdir(path):
        return 0.0
    for root, dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return round(total / 1024 / 1024, 1)


def _tail(path: str, n: int = 120) -> str:
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            lines = f.readlines()
        return redact(''.join(lines[-n:]))
    except Exception:
        return ''


def _pkg_versions() -> dict:
    out = {}
    try:
        from importlib.metadata import version
        for p in ('flask', 'lancedb', 'onnxruntime', 'torch',
                  'sentence-transformers', 'numpy', 'pyarrow'):
            try:
                out[p] = version(p)
            except Exception:
                pass
    except Exception:
        pass
    return out


def _env_masked() -> dict:
    keys = ('RAG_HOST', 'RAG_PORT', 'RAG_DATA_DIR', 'RAG_SOURCES_DIR',
            'RAG_MODEL_PATH', 'RAG_AGENT_HOME', 'RAG_CHANNEL_HOME',
            'RAG_QUOTA_ATTACH_MB', 'RAG_QUOTA_INBOX_MB', 'RAG_QUOTA_DATA_MB',
            'RAG_QUOTA_MAX_SESSIONS', 'RAG_AUTH_USER', 'KB_NODE')
    env = {k: str(os.environ.get(k, '')) for k in keys if os.environ.get(k)}
    for k in ('RAG_AUTH_PASS', 'DEEPSEEK_API_KEY', 'RAG_LLM_PROXY'):
        if os.environ.get(k):
            env[k] = '***'
    return env


def _proc_alive(pidfile: str) -> dict:
    try:
        pid = int(open(pidfile).read().strip())
    except Exception:
        return {'pid': None, 'alive': False}
    alive = os.path.exists(f'/proc/{pid}')
    return {'pid': pid, 'alive': alive}


def collect(logs: bool = True) -> dict:
    port = int(os.environ.get('RAG_PORT', getattr(config, 'PORT', 8765)))
    cport = int(os.environ.get('RAG_CHANNEL_HEALTH_PORT',
                               getattr(config, 'CHANNEL_HEALTH_PORT', 8767)))
    data = {
        'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'version': _version(),
        'platform': {
            'system': platform.platform(),
            'python': sys.version.split()[0],
            'cpu': os.cpu_count(),
            'disk_free_gb': _disk_free(),
        },
        'services': {
            'app': _http(f'http://127.0.0.1:{port}/health'),
            'channel': _http(f'http://127.0.0.1:{cport}/health'),
            'app_pid': _proc_alive(os.path.join(BASE, 'logs/app.pid')),
            'channel_pid': _proc_alive(os.path.join(BASE, 'logs/channel.pid')),
        },
        'env': _env_masked(),
        'deps': _pkg_versions(),
        'sizes_mb': {},
        'dbs': {},
    }
    try:
        import quota
        data['quota'] = quota.summary()
    except Exception as e:
        data['quota'] = {'error': str(e)[:200]}
    try:
        import config as cfg
        for name, path in (('data', cfg.DATA_DIR), ('sources', cfg.SOURCES_DIR),
                           ('inbox', cfg.INBOX_DIR), ('logs', cfg.LOG_DIR)):
            data['sizes_mb'][name] = _dir_mb(path)
        data['dbs'] = {
            'docs': _db_count(os.path.join(cfg.DATA_DIR, 'kb.sqlite'), 'documents'),
            'agent_sessions': _db_count(cfg.AGENT_STATE_DB, 'sessions'),
            'agent_messages': _db_count(cfg.AGENT_STATE_DB, 'messages'),
            'attachments': _db_count(cfg.AGENT_STATE_DB, 'attachments'),
        }
    except Exception:
        data['collect_error'] = traceback.format_exc(limit=3)

    if logs:
        data['logs'] = {}
        for rel in ('logs/app.log', 'logs/channel.out', 'logs/channel.log',
                    'logs/watchdog.log', 'logs/service.log'):
            p = os.path.join(BASE, rel)
            if os.path.exists(p):
                data['logs'][rel] = _tail(p, 150)
    return data


def _version() -> dict:
    v = {}
    for rel in ('VERSION', 'BUILD_INFO'):
        p = os.path.join(BASE, rel)
        if os.path.exists(p):
            v[rel] = open(p, encoding='utf-8', errors='replace').read().strip()[:500]
    try:
        v['git'] = subprocess.check_output(
            ['git', '-C', BASE, 'rev-parse', '--short', 'HEAD'],
            stderr=subprocess.DEVNULL, timeout=5).decode().strip()
    except Exception:
        pass
    return v


def _disk_free() -> float:
    try:
        return round(shutil.disk_usage(BASE).free / 1024 ** 3, 1)
    except Exception:
        return 0.0


def write_zip(data: dict, out: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2, default=str)
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('diag.json', text)
        # logs 单独放，方便人直接翻
        for rel, body in (data.get('logs') or {}).items():
            z.writestr('logs/' + os.path.basename(rel), body)
        # 配置文件副本（脱敏）
        for rel in ('.env', 'deploy/.env'):
            p = os.path.join(BASE, rel)
            if os.path.exists(p):
                z.writestr('config/' + os.path.basename(rel),
                           redact(open(p, encoding='utf-8', errors='replace').read()))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='生成知识中枢诊断包')
    ap.add_argument('--json', action='store_true', help='只打印摘要 JSON')
    ap.add_argument('--out', help='zip 输出路径')
    ap.add_argument('--no-logs', action='store_true', help='不收集日志尾部')
    args = ap.parse_args(argv)

    data = collect(logs=not args.no_logs)
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
        return 0

    out = args.out or os.path.join(
        getattr(config, 'EXPORT_DIR', None) or os.path.join(BASE, 'exports'),
        'diag-' + time.strftime('%Y%m%d_%H%M%S') + '.zip')
    write_zip(data, out)
    app = data['services']['app']
    print(f"诊断包: {out}")
    print(f"主服务 : {'正常' if app.get('ok') else '异常 ' + str(app.get('error'))}")
    print(f"通道   : {'正常' if data['services']['channel'].get('ok') else '未运行'}")
    q = data.get('quota', {})
    if 'usage' in q:
        u, l = q['usage'], q['limits']
        print(f"用量   : 数据 {u['data_mb']}/{l['data_mb']} MB，"
              f"收件箱 {u['inbox_mb']}/{l['inbox_mb']} MB，会话 {u['sessions']}/{l['sessions']}")
    for k, v in (data.get('dbs') or {}).items():
        if v is not None:
            print(f"  {k}: {v}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
