#!/usr/bin/env python3
"""tests/test_diag_cleanup_1212.py — A-34 部署脚本与 diag 不再引用已删旧通道。

A-34：channels/、旧 agent、8767 通道口早被删除，但 deploy 脚本和 diag.py 还在
引用；安装包会去找不存在的 kb-channel.service，诊断恒报「通道未运行」。
这一组验证：
  1. deploy 脚本里没有 channels/channel.sh、kb-channel、8767、RAG_CHANNEL* 旧引用；
  2. diag 检查的是新智能体（KB_AGENT_PORT/healthz），services 不再有 channel；
  3. diag 不再收集旧 agent 库计数与 channel 日志；
  4. fpk 仍保留 kb-next 自己的 KB_AGENT_HOME（技能/草稿目录），不是误删。

跑法：./venv/bin/python tests/test_diag_cleanup_1212.py
"""
from __future__ import annotations

import importlib.util
import os
import sys
from unittest.mock import patch

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []

OLD_TOKENS = ('channels/channel.sh', 'kb-channel', '8767', 'RAG_CHANNEL',
              'RAG_AGENT_HOME', 'CHANNEL_PORT')
SCRIPTS = (
    'deploy/accept.sh',
    'deploy/uninstall.sh',
    'deploy/upgrade.sh',
    'deploy/install.sh',
    'deploy/fpk/cmd/config',
    'deploy/fpk/cmd/package',
    'deploy/fpk/payload/run.sh',
)


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def _load_diag():
    path = os.path.join(BASE, 'tools', 'diag.py')
    spec = importlib.util.spec_from_file_location('diag_under_test', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    print('[1] deploy 脚本无旧通道引用')
    for rel in SCRIPTS:
        with open(os.path.join(BASE, rel), encoding='utf-8') as f:
            text = f.read()
        hits = [t for t in OLD_TOKENS if t in text]
        check(f'{rel} 无旧引用', not hits, hits)

    print('[2] diag 改为检查新智能体')
    diag = _load_diag()
    calls = []

    def fake_http(url, timeout=3.0):
        calls.append(url)
        return {'ok': True, 'body': {}}

    with patch.object(diag, '_http', fake_http), \
            patch.dict(os.environ, {'KB_AGENT_PORT': '8799'}, clear=False):
        data = diag.collect(logs=False)
    svc = data['services']
    check('services 无 channel', 'channel' not in svc, list(svc))
    check('services 有 agent', 'agent' in svc, list(svc))
    check('agent 请求 /healthz 且端口跟随 KB_AGENT_PORT',
          any(u == 'http://127.0.0.1:8799/healthz' for u in calls), calls)
    check('无 channel_pid', 'channel_pid' not in svc, list(svc))
    check('dbs 无旧 agent 计数', set(data.get('dbs', {})) == {'docs'}, data.get('dbs'))

    print('[3] 日志清单无 channel')
    os.environ['KB_AGENT_PORT'] = '8799'
    real_exists = os.path.exists

    def fake_exists(p):
        p = str(p)
        return True if ('/logs/' in p and p.startswith(BASE)) else real_exists(p)

    with patch.object(diag, '_http', fake_http), \
            patch.object(diag, '_tail', lambda p, n=120: ''), \
            patch.object(diag.os.path, 'exists', fake_exists):
        data2 = diag.collect(logs=True)
    logs = list(data2.get('logs', {}))
    check('日志不含 channel', all('channel' not in x for x in logs), logs)

    print('[4] fpk 保留 kb-next 的 KB_AGENT_HOME')
    with open(os.path.join(BASE, 'deploy/fpk/cmd/package'), encoding='utf-8') as f:
        pkg = f.read()
    check('保留 KB_AGENT_HOME（技能/草稿）',
          'KB_AGENT_HOME=${PKGVAR}/data/agent' in pkg)

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('ALL OK')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
