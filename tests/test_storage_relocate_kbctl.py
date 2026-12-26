#!/usr/bin/env python3
"""S-625：kbctl 的迁移闸门与停写（用临时端口/临时知识根，绝不碰生产服务）。"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KBCTL = os.path.join(ROOT, 'mac', 'kbctl')
PASS = FAIL = 0


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ok   %s' % name)
    else:
        FAIL += 1
        print('  FAIL %s  %s' % (name, detail))


def free_ports(n=4):
    ss = []
    out = []
    for _ in range(n):
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        out.append(s.getsockname()[1])
        ss.append(s)
    for s in ss:
        s.close()
    return out


def make_root(tmp):
    root = os.path.join(tmp, 'root')
    for rel in ('日志', '系统数据/config', '系统数据/agent', '系统数据/product', '系统数据/wiki',
                '原件库/我的文档', '外部采集/files', '对话记录', '收件箱', '导出', '整理库/待确认'):
        os.makedirs(os.path.join(root, rel), exist_ok=True)
    pointer = os.path.join(tmp, 'pointer.txt')
    with open(pointer, 'w', encoding='utf-8') as f:
        f.write(root + '\n')
    return root, pointer


def main():
    tmp = os.path.realpath(tempfile.mkdtemp(prefix='kb-relocate-kbctl-test-'))
    child = None
    try:
        root, pointer = make_root(tmp)
        http_port, legacy_port, api_port, agent_port = free_ports(4)
        env = os.environ.copy()
        # 即使以后守卫回归，也只让 kbctl 去调用这个立刻退出的假解释器，绝不拉起真实服务。
        fake_rt = os.path.join(tmp, 'fake-runtime')
        os.makedirs(os.path.join(fake_rt, 'venv', 'bin'), exist_ok=True)
        fake_py = os.path.join(fake_rt, 'venv', 'bin', 'python')
        with open(fake_py, 'w', encoding='utf-8') as f:
            f.write('#!/bin/sh\nexit 99\n')
        os.chmod(fake_py, 0o755)
        env.update({'KB_STORAGE_ROOT_FILE': pointer, 'KB_HTTP_PORT': str(http_port),
                    'KB_LEGACY_PORT': str(legacy_port), 'RAG_PORT': str(legacy_port),
                    'RAG_API_PORT': str(api_port), 'KB_AGENT_PORT': str(agent_port),
                    'KB_RUNTIME_DIR': fake_rt, 'KB_AGENT_VENV': '/nonexistent-agent-venv'})
        for k in ('KB_KNOWLEDGE_ROOT', 'KB_STORAGE_ROOT', 'KB_DATA_DIR', 'RAG_DATA_DIR'):
            env.pop(k, None)

        # 1) 有活着的迁移进程时，外部 start 必须被拒绝；不会真的启动服务。
        jobf = os.path.join(tmp, 'storage-relocate-job.json')
        with open(jobf, 'w', encoding='utf-8') as f:
            json.dump({'phase': 'copying', 'pid': os.getpid()}, f)
        p = subprocess.run([KBCTL, 'start'], env=env, capture_output=True, text=True, timeout=15)
        out = (p.stdout or '') + (p.stderr or '')
        check('迁移中拒绝外部 start', p.returncode == 3 and '正在整体迁移' in out, (p.returncode, out))

        # 2) relocation 自己放行时，kbctl 会立即清掉环境变量，服务子进程看不到它。
        #    用一个只读命令（status）验证放行不被闸门挡；不真正启动。
        env2 = dict(env)
        env2['KB_RELOCATE_ALLOW_START'] = '1'
        p = subprocess.run([KBCTL, 'status'], env=env2, capture_output=True, text=True, timeout=15)
        check('放行的命令不被迁移闸门拒绝', p.returncode == 0, (p.returncode, p.stderr[-200:]))
        os.unlink(jobf)

        # 3) quiesce 停掉迁移时不在端口上的后台提取进程
        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)', 'bulk_ingest.py'])
        pidf = os.path.join(root, '日志', 'ingest.pid')
        with open(pidf, 'w') as f:
            f.write(str(child.pid) + '\n')
        p = subprocess.run([KBCTL, 'quiesce'], env=env, capture_output=True, text=True, timeout=60)
        time.sleep(0.4)
        out = (p.stdout or '') + (p.stderr or '')
        check('quiesce 停掉后台提取', p.returncode == 0 and not os.path.exists(pidf)
              and (child.poll() is not None or not _alive(child.pid)), (p.returncode, out))
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except Exception:  # noqa: BLE001
                child.kill()
    finally:
        if child is not None and child.poll() is None:
            try:
                child.kill()
            except Exception:  # noqa: BLE001
                pass
        shutil.rmtree(tmp, ignore_errors=True)
    print('\nRESULT: %d passed, %d failed' % (PASS, FAIL))
    return 0 if FAIL == 0 else 1


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


if __name__ == '__main__':
    sys.exit(main())
