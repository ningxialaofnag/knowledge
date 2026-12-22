#!/usr/bin/env python3
"""A-04：Flask 请求上限与单文件上限必须同一口径。

修复前：Flask MAX_CONTENT_LENGTH=200MB，而单文件上限 1024MB，201MB 的单文件
在进入业务校验前就被 413 拒绝；整文件夹多文件总量也被 200MB 卡住。
跑法：./venv/bin/python tests/test_upload_limits_1212.py
末行必须是 `== UPLOAD-LIMITS: OK ==`。
"""
import os
import subprocess
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import config          # noqa: E402
import rag_utils as ru  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    mb = 1024 * 1024
    check('请求上限 >= 单文件上限', config.MAX_UPLOAD_MB >= config.MAX_FILE_MB,
          (config.MAX_UPLOAD_MB, config.MAX_FILE_MB))
    check('默认请求总量 4GB >= 2×1GB 单文件', config.MAX_UPLOAD_MB >= 2 * config.MAX_FILE_MB,
          (config.MAX_UPLOAD_MB, config.MAX_FILE_MB))

    from flask import Flask
    app = Flask('upload-limits-test')
    ru.secure_flask_app(app)
    limit = int(app.config['MAX_CONTENT_LENGTH'])
    check('Flask MAX_CONTENT_LENGTH 跟随 config', limit == config.MAX_UPLOAD_MB * mb, limit)
    check('Flask 上限不小于单文件上限', limit >= config.MAX_FILE_MB * mb, limit)
    check('201MB 不会先被 Flask 413 拦住', limit >= 201 * mb, limit)

    import quota
    import upload_handler as uh
    saved = quota.check_upload
    quota.check_upload = lambda size: None
    try:
        uh._check_size(201 * mb)
        accepted = True
    except Exception as exc:  # noqa: BLE001
        accepted = False
        detail = repr(exc)
    finally:
        quota.check_upload = saved
    check('201MB 通过业务大小校验', accepted, '' if accepted else detail)

    # 用户把请求上限调到 200MB 时，程序必须自动夹到 1024MB（不能压到单文件下面）。
    env = dict(os.environ)
    env['RAG_MAX_UPLOAD_MB'] = '200'
    env['RAG_MAX_FILE_MB'] = '1024'
    out = subprocess.run(
        [sys.executable, '-c', 'import config; print(config.MAX_UPLOAD_MB, config.MAX_FILE_MB)'],
        cwd=BASE, env=env, capture_output=True, text=True, timeout=30,
    )
    check('低配 RAG_MAX_UPLOAD_MB 会被夹到单文件上限', out.stdout.strip() == '1024 1024',
          out.stdout + out.stderr)

    print()
    if FAILS:
        print('FAILED %d: %s' % (len(FAILS), FAILS))
        return 1
    print('== UPLOAD-LIMITS: OK ==')
    return 0


if __name__ == '__main__':
    sys.exit(main())
