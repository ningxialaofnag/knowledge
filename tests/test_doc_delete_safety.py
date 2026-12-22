#!/usr/bin/env python3
"""tests/test_doc_delete_safety.py — A-01 文档删除路径穿越的钉子。

A-01：/api/docs/delete 以前用 rel.split('/') 判 ..，反斜杠路径可以绕过并删到
工作目录外（delete_files=true 时连目录一起）。这一组在临时 workdocs 中验证：
  1. 反斜杠越界文件/目录被 400 拒绝，外部文件仍在，索引删除不被调用；
  2. 正常文件/目录删除仍通过；
  3. 删除成功后下架名单（临时 unlisted.json）正常落盘。

跑法：./venv/bin/python tests/test_doc_delete_safety.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from contextlib import ExitStack
from unittest.mock import patch

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import app as app_mod  # noqa: E402
import config  # noqa: E402
import docroots  # noqa: E402
import unlisted  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    c = app_mod.app.test_client()
    tmp = tempfile.mkdtemp(prefix='docdel-safety-')
    primary = os.path.join(tmp, 'workdocs')
    data = os.path.join(tmp, 'data')
    os.makedirs(primary)
    os.makedirs(data)

    outside_file = os.path.join(tmp, 'outside.txt')
    with open(outside_file, 'w', encoding='utf-8') as f:
        f.write('outside-secret')
    outside_dir = os.path.join(tmp, 'outside_dir')
    os.makedirs(outside_dir)
    with open(os.path.join(outside_dir, 'secret.txt'), 'w', encoding='utf-8') as f:
        f.write('outside-dir-secret')

    old = {
        'workdocs': config.WORKDOCS_DIR,
        'data': config.DATA_DIR,
        'kpage_glob': app_mod.KPAGE_GLOB,
        'unlisted_file': unlisted.UNLISTED_FILE,
        'unlisted_cache': dict(unlisted._cache),
        'env_list': os.environ.get('RAG_WORKDOCS_LIST'),
    }
    try:
        config.WORKDOCS_DIR = primary
        config.DATA_DIR = data
        os.environ.pop('RAG_WORKDOCS_LIST', None)
        app_mod.KPAGE_GLOB = os.path.join(tmp, 'no-kpages', '*.json')
        unlisted.UNLISTED_FILE = os.path.join(data, 'unlisted.json')
        unlisted._cache.update({'ts': 0.0, 'data': None, 'mtime': 0.0})
        docroots.reset()

        rel_file = os.path.relpath(outside_file, primary).replace(os.sep, '\\')
        rel_dir = os.path.relpath(outside_dir, primary).replace(os.sep, '\\')
        with ExitStack() as stack:
            del_source = stack.enter_context(patch.object(app_mod.wiki, 'delete_source'))
            stack.enter_context(patch.object(app_mod.insights, 'inventory', return_value={}))
            stack.enter_context(patch('graph_tools.notify_removed'))
            stack.enter_context(patch('fileops.invalidate'))
            stack.enter_context(patch('hybrid_search.clear_cache'))

            r = c.post('/api/docs/delete',
                       json={'paths': [rel_file], 'delete_files': True})
            body = r.get_json() or {}
            check('反斜杠越界文件 400', r.status_code == 400, f'{r.status_code} {body}')
            check('越界文件仍在', os.path.isfile(outside_file))
            check('越界文件未调用删索引', del_source.call_count == 0,
                  str(del_source.call_count))

            r = c.post('/api/docs/delete',
                       json={'paths': [rel_dir], 'delete_files': True})
            body = r.get_json() or {}
            check('反斜杠越界目录 400', r.status_code == 400, f'{r.status_code} {body}')
            check('越界目录仍在', os.path.isdir(outside_dir)
                  and os.path.isfile(os.path.join(outside_dir, 'secret.txt')))
            check('越界目录未调用删索引', del_source.call_count == 0,
                  str(del_source.call_count))

            keep = os.path.join(primary, 'keep.txt')
            with open(keep, 'w', encoding='utf-8') as f:
                f.write('ok')
            r = c.post('/api/docs/delete',
                       json={'paths': ['keep.txt'], 'delete_files': True})
            body = r.get_json() or {}
            check('正常文件删除 200', r.status_code == 200 and body.get('deleted') == 1,
                  f'{r.status_code} {body}')
            check('正常文件已删', not os.path.exists(keep))
            check('正常下架名单落盘', unlisted.is_unlisted('keep.txt'), str(unlisted.load()))

            sub = os.path.join(primary, 'sub')
            os.makedirs(sub)
            with open(os.path.join(sub, 'inside.txt'), 'w', encoding='utf-8') as f:
                f.write('ok')
            r = c.post('/api/docs/delete',
                       json={'paths': ['sub'], 'delete_files': True})
            body = r.get_json() or {}
            check('正常目录删除 200', r.status_code == 200 and body.get('deleted') == 1,
                  f'{r.status_code} {body}')
            check('正常目录已删', not os.path.exists(sub))
    finally:
        config.WORKDOCS_DIR = old['workdocs']
        config.DATA_DIR = old['data']
        app_mod.KPAGE_GLOB = old['kpage_glob']
        unlisted.UNLISTED_FILE = old['unlisted_file']
        unlisted._cache.clear()
        unlisted._cache.update(old['unlisted_cache'])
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
