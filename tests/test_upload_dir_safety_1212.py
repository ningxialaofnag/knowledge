#!/usr/bin/env python3
"""tests/test_upload_dir_safety_1212.py — A-22 收件箱/文档库目录安全边界。

A-22：upload.inbox_dir/doc_dir 以前只要求 realpath 在 BASE 内，可以指到
templates、data/config、BASE 根，或让两目录相同/互为父子。这一组在临时
BASE 下验证：
  1. apply_patch 拒绝模板/配置/代码/数据目录、BASE 根、相同目录、父子目录；
  2. 合法自定义数据目录仍可保存，set 与 apply_patch 走同一策略；
  3. 运行时遇到非法或重叠配置回退默认目录，不会去搬模板/配置。

跑法：./venv/bin/python tests/test_upload_dir_safety_1212.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import config  # noqa: E402
import config_manager as cm  # noqa: E402
import upload_handler as uh  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def raises(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except ValueError as e:
        return True, str(e)
    return False, ''


def main():
    tmp = tempfile.mkdtemp(prefix='upload-dir-safe-')
    for d in ('templates', 'data', 'sources/workdocs', 'inbox',
              'custom_inbox', 'custom_docs'):
        os.makedirs(os.path.join(tmp, d), exist_ok=True)
    with open(os.path.join(tmp, 'templates', 'index.html'), 'w', encoding='utf-8') as f:
        f.write('template')

    old = {
        'base': cm.BASE,
        'uh_base': uh.BASE,
        'cfg': cm.CFG,
        'get': cm.get,
        'inbox': config.INBOX_DIR,
        'workdocs': config.WORKDOCS_DIR,
    }
    good = {'upload': {
        'inbox_dir': os.path.join(tmp, 'custom_inbox'),
        'doc_dir': os.path.join(tmp, 'custom_docs'),
    }}
    try:
        cm.BASE = tmp
        uh.BASE = tmp
        cm.CFG = os.path.join(tmp, 'data', 'config', 'system.json')
        cfg = cm.apply_patch(good)
        check('合法自定义数据目录可保存',
              cfg['upload']['inbox_dir'] == os.path.realpath(good['upload']['inbox_dir'])
              and cfg['upload']['doc_dir'] == os.path.realpath(good['upload']['doc_dir']),
              str(cfg.get('upload')))

        cases = [
            ('收件箱指 templates', os.path.join(tmp, 'templates'),
             os.path.join(tmp, 'custom_docs')),
            ('文档库指 templates', os.path.join(tmp, 'custom_inbox'),
             os.path.join(tmp, 'templates')),
            ('收件箱指 data/config', os.path.join(tmp, 'data', 'config'),
             os.path.join(tmp, 'custom_docs')),
            ('收件箱指 BASE 根', tmp, os.path.join(tmp, 'custom_docs')),
            ('两目录相同', os.path.join(tmp, 'custom_docs'),
             os.path.join(tmp, 'custom_docs')),
            ('文档库是收件箱子目录', os.path.join(tmp, 'custom_inbox'),
             os.path.join(tmp, 'custom_inbox', 'sub')),
            ('收件箱是文档库子目录', os.path.join(tmp, 'custom_docs', 'sub'),
             os.path.join(tmp, 'custom_docs')),
        ]
        for label, inbox, doc in cases:
            raised, msg = raises(cm.apply_patch, {'upload': {
                'inbox_dir': inbox, 'doc_dir': doc}})
            check(f'apply_patch 拒绝：{label}', raised, msg)

        raised, msg = raises(cm.set, 'upload.inbox_dir',
                             os.path.join(tmp, 'templates'))
        check('set 拒绝 templates', raised, msg)

        cfg = cm.apply_patch(good)
        check('拒绝后合法目录仍可保存',
              cfg['upload']['inbox_dir'] == os.path.realpath(good['upload']['inbox_dir']),
              str(cfg.get('upload')))
        check('非法值没有改坏落盘配置',
              cm.load()['upload']['inbox_dir'] == os.path.realpath(good['upload']['inbox_dir']),
              str(cm.load().get('upload')))

        config.INBOX_DIR = os.path.join(tmp, 'inbox')
        config.WORKDOCS_DIR = os.path.join(tmp, 'sources', 'workdocs')
        cm.get = lambda key, default=None: {
            'upload.inbox_dir': os.path.join(tmp, 'templates'),
            'upload.doc_dir': os.path.join(tmp, 'data', 'config'),
        }.get(key, default)
        check('_inbox 遇到非法配置回退默认',
              uh._inbox() == os.path.abspath(config.INBOX_DIR), uh._inbox())
        check('_docdir 遇到非法配置回退默认',
              uh._docdir() == os.path.abspath(config.WORKDOCS_DIR), uh._docdir())

        cm.get = lambda key, default=None: {
            'upload.inbox_dir': os.path.join(tmp, 'custom_inbox'),
            'upload.doc_dir': os.path.join(tmp, 'custom_inbox'),
        }.get(key, default)
        check('运行时重叠配置回退默认',
              uh._inbox() == os.path.abspath(config.INBOX_DIR)
              and uh._docdir() == os.path.abspath(config.WORKDOCS_DIR),
              f'{uh._inbox()} {uh._docdir()}')

        # S-605：S-589 允许把工作目录选在程序目录外；上传文档库跟随工作目录时
        # 不能再被旧的 BASE 边界判非法并每次都回退。只放行当前工作目录，
        # 其它任意外部目录仍拒绝。
        external = tempfile.mkdtemp(prefix='upload-external-workdir-')
        try:
            ext_inbox = os.path.join(tmp, 'inbox')
            cm.get = lambda key, default=None: {
                'upload.inbox_dir': ext_inbox,
                'upload.doc_dir': external,
            }.get(key, default)
            config.WORKDOCS_DIR = external
            check('外部工作目录作为文档库通过校验',
                  cm.validate_upload_dir(external) == os.path.realpath(external))
            check('外部工作目录下的子目录通过校验',
                  cm.validate_upload_dir(os.path.join(external, '合同'))
                  == os.path.realpath(os.path.join(external, '合同')))
            check('_docdir 不再把外部工作目录判非法回退',
                  uh._docdir() == os.path.realpath(external), uh._docdir())
            other = tempfile.mkdtemp(prefix='upload-outside-')
            try:
                raised, msg = raises(cm.validate_upload_dir, other)
                check('程序目录和工作目录以外的路径仍拒绝', raised, msg)
            finally:
                shutil.rmtree(other, ignore_errors=True)
        finally:
            shutil.rmtree(external, ignore_errors=True)
    finally:
        cm.BASE = old['base']
        uh.BASE = old['uh_base']
        cm.CFG = old['cfg']
        cm.get = old['get']
        config.INBOX_DIR = old['inbox']
        config.WORKDOCS_DIR = old['workdocs']
        shutil.rmtree(tmp, ignore_errors=True)

    print(f'{"ALL PASS" if not FAILS else "FAILED: " + ", ".join(FAILS)}')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
