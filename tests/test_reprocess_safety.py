#!/usr/bin/env python3
"""tests/test_reprocess_safety.py — A-23 /api/reprocess 路径校验的钉子。

A-23：/api/reprocess 以前用 rel.split('/') 判 ..，反斜杠路径可绕过，
父接口先返回 ok:true，随后子进程按不存在的路径失败并留下短命进程。
这一组用临时 workdocs + 外部文件验证：
  1. 反斜杠越界返回 400，且不启动子进程；
  2. 正常存在的文件仍返回 200 并启动子进程；
  3. 不存在的正常文件仍返回 404，不启动子进程。

跑法：./venv/bin/python tests/test_reprocess_safety.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from unittest.mock import patch

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import app as app_mod  # noqa: E402
import config  # noqa: E402
import docroots  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    c = app_mod.app.test_client()
    tmp = tempfile.mkdtemp(prefix='reprocess-safety-')
    primary = os.path.join(tmp, 'workdocs')
    data = os.path.join(tmp, 'data')
    logs = os.path.join(tmp, 'logs')
    os.makedirs(primary)
    os.makedirs(data)
    os.makedirs(logs)

    outside = os.path.join(tmp, 'outside.txt')
    with open(outside, 'w', encoding='utf-8') as f:
        f.write('outside-secret')
    ok_file = os.path.join(primary, 'ok.txt')
    with open(ok_file, 'w', encoding='utf-8') as f:
        f.write('ok')

    old = {
        'workdocs': config.WORKDOCS_DIR,
        'data': config.DATA_DIR,
        'logs': config.LOG_DIR,
        'env_list': os.environ.get('RAG_WORKDOCS_LIST'),
    }
    try:
        config.WORKDOCS_DIR = primary
        config.DATA_DIR = data
        config.LOG_DIR = logs
        os.environ.pop('RAG_WORKDOCS_LIST', None)
        docroots.reset()

        with patch.object(app_mod, '_rate_ok', return_value=True), \
                patch.object(app_mod.subprocess, 'Popen') as popen:
            popen.return_value.pid = 4321

            bad = '..\\outside.txt'
            r = c.post('/api/reprocess', json={'path': bad})
            body = r.get_json() or {}
            check('反斜杠越界 400', r.status_code == 400, f'{r.status_code} {body}')
            check('反斜杠越界不启动子进程', popen.call_count == 0,
                  str(popen.call_count))

            r = c.post('/api/reprocess', json={'path': 'ok.txt'})
            body = r.get_json() or {}
            check('正常文件 200', r.status_code == 200 and body.get('ok') is True,
                  f'{r.status_code} {body}')
            check('正常文件启动子进程', popen.call_count == 1, str(popen.call_count))
            if popen.call_count == 1:
                args = popen.call_args.args[0]
                check('子进程参数保留相对路径',
                      args[-1] == 'ok.txt', repr(args))

            r = c.post('/api/reprocess', json={'path': 'missing.txt'})
            body = r.get_json() or {}
            check('不存在文件 404', r.status_code == 404, f'{r.status_code} {body}')
            check('不存在文件不启动子进程', popen.call_count == 1,
                  str(popen.call_count))
    finally:
        config.WORKDOCS_DIR = old['workdocs']
        config.DATA_DIR = old['data']
        config.LOG_DIR = old['logs']
        if old['env_list'] is None:
            os.environ.pop('RAG_WORKDOCS_LIST', None)
        else:
            os.environ['RAG_WORKDOCS_LIST'] = old['env_list']
        docroots.reset()
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
