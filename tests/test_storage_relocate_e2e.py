#!/usr/bin/env python3
"""S-625 隔离端到端：真实 HTTP 路由 → 独立迁移进程 → 停服/复制/切指针/重启 → 轮询恢复。

用最小服务 + 假 kbctl（只停/启这个最小服务），不碰真实生产端口、真实知识根或真实服务。
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import storage_root  # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ok   %s' % name)
    else:
        FAIL += 1
        print('  FAIL %s  %s' % (name, detail))


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def http_json(url, timeout=2.0, method='GET', body=None):
    data = None if body is None else json.dumps(body).encode('utf-8')
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header('Content-Type', 'application/json')
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode('utf-8'))


def wait_health(port, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen('http://127.0.0.1:%d/health' % port, timeout=0.8) as r:
                if r.status == 200:
                    return True
        except Exception:  # noqa: BLE001
            time.sleep(0.15)
    return False


def main():
    tmp = os.path.realpath(tempfile.mkdtemp(prefix='kb-relocate-e2e-'))
    pointer = os.path.join(tmp, 'appdata', '知识存储位置.txt')
    os.environ['KB_STORAGE_ROOT_FILE'] = pointer
    for k in ('KB_KNOWLEDGE_ROOT', 'KB_STORAGE_ROOT'):
        os.environ.pop(k, None)
    old = os.path.join(tmp, 'old-root')
    put(os.path.join(old, '原件库', '我的文档', '文档.md'), '# 文档\n正文\n')
    put(os.path.join(old, '系统数据', 'config', 'system.json'),
        json.dumps({'workdir': old + '/原件库/我的文档'}, ensure_ascii=False))
    put(os.path.join(old, '系统数据', 'config', 'models.json'), '{"x":1}\n')
    storage_root.set_root(old)
    put(os.path.join(old, '知识库位置.txt'), old + '/原件库/我的文档\n')
    new = os.path.join(tmp, 'new-root')
    port = free_port()
    pidfile = os.path.join(tmp, 'stub.pid')
    srvlog = os.path.join(tmp, 'stub.log')
    kbctl = os.path.join(tmp, 'fake-kbctl')
    stub = os.path.join(ROOT, 'tests', '_relocate_stub_server.py')
    fake = '''#!/bin/bash
set -u
PIDFILE=%(pidfile)s
PORT=%(port)d
PY=%(py)s
STUB=%(stub)s
SERVERLOG=%(srvlog)s
stopserver() {
  if [ -f "$PIDFILE" ]; then
    pid=$(cat "$PIDFILE" 2>/dev/null || true)
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      i=0
      while kill -0 "$pid" 2>/dev/null && [ "$i" -lt 50 ]; do sleep 0.1; i=$((i+1)); done
      kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$PIDFILE"
  fi
}
case "${1:-}" in
  quiesce)
    stopserver
    exit 0
    ;;
  start)
    stopserver
    nohup env KB_STORAGE_ROOT_FILE=%(pointer)s KB_LEGACY_PORT=%(port)d RAG_PORT=%(port)d "$PY" "$STUB" >> "$SERVERLOG" 2>&1 < /dev/null &
    echo $! > "$PIDFILE"
    i=0
    while [ "$i" -lt 100 ]; do
      if curl -fsS --max-time 1 "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; then exit 0; fi
      sleep 0.15; i=$((i+1))
    done
    exit 1
    ;;
esac
exit 2
''' % {'pidfile': pidfile, 'port': port, 'py': sys.executable, 'stub': stub,
       'srvlog': srvlog, 'pointer': pointer}
    put(kbctl, fake)
    os.chmod(kbctl, 0o755)
    env = os.environ.copy()
    env.update({'KB_STORAGE_ROOT_FILE': pointer, 'KB_LEGACY_PORT': str(port),
                'RAG_PORT': str(port), 'KB_RELOCATE_KBMCTL': kbctl,
                'KB_RELOCATE_GRACE': '0.4'})
    for k in ('KB_KNOWLEDGE_ROOT', 'KB_STORAGE_ROOT', 'KB_DATA_DIR', 'RAG_DATA_DIR'):
        env.pop(k, None)
    srv = None
    try:
        logf = open(srvlog, 'ab')
        srv = subprocess.Popen([sys.executable, stub], env=env, stdout=logf,
                               stderr=subprocess.STDOUT, start_new_session=True)
        put(pidfile, str(srv.pid) + '\n')
        check('隔离最小服务启动', wait_health(port), open(srvlog, encoding='utf-8', errors='replace').read()[-500:])
        base = 'http://127.0.0.1:%d' % port
        code, st = http_json(base + '/api/storage/relocate/status')
        check('状态接口可用且支持迁移', code == 200 and st['supported'] and st['job'] is None, st)
        code, pv = http_json(base + '/api/storage/relocate/preview?path=' + urllib.request.quote(new, safe=''))
        check('预览接口估算正确', code == 200 and pv['allowed'] and pv['files'] >= 2, pv)
        code, started = http_json(base + '/api/storage/relocate/start', method='POST', body={'path': new})
        check('启动接口排队成功', code == 200 and started['job']['phase'] == 'queued', started)
        # 服务会在复制时被停掉，页面/测试用同一路径重连轮询
        saw_down = False
        final = None
        end = time.time() + 40
        while time.time() < end:
            try:
                code, d = http_json(base + '/api/storage/relocate/status', timeout=1.0)
                if d.get('job') and d['job'].get('phase') in storage_relocate_final():
                    final = d
                    break
            except Exception:  # noqa: BLE001
                saw_down = True
            time.sleep(0.25)
        check('迁移期间观察到服务暂停', saw_down)
        check('旧进程退出、新服务自动恢复', final is not None and wait_health(port),
              srvlog and open(srvlog, encoding='utf-8', errors='replace').read()[-600:])
        if final:
            job = final['job']
            check('任务最终 done', job.get('phase') == 'done', job)
            code, st2 = http_json(base + '/api/storage/status')
            check('实际已使用新知识根', st2.get('root') == new and st2.get('usable') is True,
                  (st2.get('root'), st2.get('usable')))
            check('旧根完整保留', os.path.isfile(os.path.join(old, '原件库', '我的文档', '文档.md'))
                  and os.path.isfile(os.path.join(old, '系统数据', 'config', 'system.json')))
            cfg = json.load(open(os.path.join(new, '系统数据', 'config', 'system.json'), encoding='utf-8'))
            check('新根配置路径已改写', cfg.get('workdir') == new + '/原件库/我的文档', cfg)
            check('新进程 pid 与旧进程不同', os.path.isfile(pidfile) and int(open(pidfile).read().strip()) != srv.pid)
        else:
            check('任务最终 done', False, open(srvlog, encoding='utf-8', errors='replace').read()[-1000:])
            check('实际已使用新知识根', False, 'no final')
            check('旧根完整保留', False, 'no final')
            check('新根配置路径已改写', False, 'no final')
            check('新进程 pid 与旧进程不同', False, 'no final')
    finally:
        try:
            if os.path.exists(pidfile):
                pid = int(open(pidfile).read().strip())
                os.kill(pid, 15)
        except Exception:  # noqa: BLE001
            pass
        try:
            if srv and srv.poll() is None:
                srv.terminate()
        except Exception:  # noqa: BLE001
            pass
        # 清理可能仍在运行的迁移进程（正常已退出）
        try:
            jobf = os.path.join(os.path.dirname(pointer), 'storage-relocate-job.json')
            if os.path.exists(jobf):
                pid = int(json.load(open(jobf, encoding='utf-8')).get('pid') or 0)
                if pid > 1:
                    os.kill(pid, 15)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.3)
        shutil.rmtree(tmp, ignore_errors=True)
    print('\nRESULT: %d passed, %d failed' % (PASS, FAIL))
    return 0 if FAIL == 0 else 1


def storage_relocate_final():
    return ('done', 'failed', 'rolled_back', 'interrupted')


if __name__ == '__main__':
    sys.exit(main())
