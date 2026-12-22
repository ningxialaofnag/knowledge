#!/usr/bin/env python3
"""tests/test_config_env_1212.py — A-18 RAG_* 环境变量贯穿旧站配置的钉子。

A-18：config_manager 的 CFG 与 DEFAULT 写死 BASE/data、BASE/inbox、
BASE/sources/workdocs，换目录部署时仍读写仓库默认目录。这一组用子进程在
自定义 RAG_* 环境下验证：
  1. CM.CFG、DEFAULT、load() 的 upload 目录跟随环境变量；
  2. upload_handler._inbox()/_docdir() 跟随环境变量；
  3. init() 只写临时数据目录，仓库 data/config/system.json 不被改写。

跑法：./venv/bin/python tests/test_config_env_1212.py
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_CONFIG = os.path.join(BASE, 'data', 'config', 'system.json')
FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def digest(path):
    if not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    tmp = tempfile.mkdtemp(prefix='config-env-')
    data = os.path.join(tmp, 'data')
    sources = os.path.join(tmp, 'sources')
    inbox = os.path.join(tmp, 'inbox')
    logs = os.path.join(tmp, 'logs')
    for p in (data, sources, inbox, logs):
        os.makedirs(p, exist_ok=True)

    before = digest(REPO_CONFIG)
    env = {
        'PATH': os.environ.get('PATH', ''),
        'HOME': os.environ.get('HOME', ''),
        'LANG': os.environ.get('LANG', 'C.UTF-8'),
        'PYTHONIOENCODING': 'utf-8',
        'RAG_DATA_DIR': data,
        'RAG_SOURCES_DIR': sources,
        'RAG_INBOX_DIR': inbox,
        'RAG_LOG_DIR': logs,
    }
    child = r'''
import json, os, sys
sys.path.insert(0, sys.argv[1])
import config
import config_manager as cm
import upload_handler as uh

cfg = cm.load()
out = {
    'cfg': cm.CFG,
    'data': config.DATA_DIR,
    'sources': config.SOURCES_DIR,
    'workdocs': config.WORKDOCS_DIR,
    'default_inbox': cm.DEFAULT['upload']['inbox_dir'],
    'default_doc': cm.DEFAULT['upload']['doc_dir'],
    'load_inbox': cfg['upload']['inbox_dir'],
    'load_doc': cfg['upload']['doc_dir'],
    'inbox': uh._inbox(),
    'docdir': uh._docdir(),
}
cm.init()
with open(cm.CFG, encoding='utf-8') as f:
    out['written'] = json.load(f)['upload']['inbox_dir']
print(json.dumps(out, ensure_ascii=False))
'''
    try:
        r = subprocess.run([sys.executable, '-c', child, BASE], env=env,
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            check('临时 RAG_* 环境可导入旧站配置模块', False, r.stderr[-800:])
            return
        out = json.loads(r.stdout.strip().splitlines()[-1])

        expected_doc = os.path.join(sources, 'workdocs')
        expected_cfg = os.path.join(data, 'config', 'system.json')
        check('config.DATA_DIR 跟随 RAG_DATA_DIR', out['data'] == data, out['data'])
        check('config.SOURCES_DIR 跟随 RAG_SOURCES_DIR',
              out['sources'] == sources, out['sources'])
        check('config.WORKDOCS_DIR 跟随 RAG_SOURCES_DIR',
              out['workdocs'] == expected_doc, out['workdocs'])
        check('CM.CFG 跟随 RAG_DATA_DIR', out['cfg'] == expected_cfg, out['cfg'])
        check('DEFAULT 收件箱跟随 RAG_INBOX_DIR',
              out['default_inbox'] == inbox, out['default_inbox'])
        check('DEFAULT 文档目录跟随 RAG_SOURCES_DIR',
              out['default_doc'] == expected_doc, out['default_doc'])
        check('load() 收件箱跟随 RAG_INBOX_DIR',
              out['load_inbox'] == inbox, out['load_inbox'])
        check('load() 文档目录跟随 RAG_SOURCES_DIR',
              out['load_doc'] == expected_doc, out['load_doc'])
        check('_inbox() 跟随 RAG_INBOX_DIR', out['inbox'] == inbox, out['inbox'])
        check('_docdir() 跟随 RAG_SOURCES_DIR',
              out['docdir'] == expected_doc, out['docdir'])
        check('init() 写入临时数据目录', out['written'] == inbox, out['written'])
        check('init() 写出临时 system.json',
              os.path.isfile(expected_cfg), expected_cfg)
        check('仓库 data/config/system.json 未被改写',
              digest(REPO_CONFIG) == before, REPO_CONFIG)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f'{"ALL PASS" if not FAILS else "FAILED: " + ", ".join(FAILS)}')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
