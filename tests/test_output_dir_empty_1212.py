#!/usr/bin/env python3
"""tests/test_output_dir_empty_1212.py — A-21 空交付目录的钉子。

A-21：set_output_dir 先 abspath 再判空，'' 被解析成当前工作目录，
空串/空白/None 都能通过，交付目录文件会指向 cwd。这一组在临时 cwd
与临时 OUTPUT_DIR_FILE 下验证：
  1. ''、'   '、None 都抛 ValueError，且不写 output_dir.txt；
  2. 合法目录仍能写入，返回绝对路径。

跑法：./venv/bin/python tests/test_output_dir_empty_1212.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import config  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    tmp = tempfile.mkdtemp(prefix='outdir-empty-')
    old_file = config.OUTPUT_DIR_FILE
    old_cwd = os.getcwd()
    cfg_file = os.path.join(tmp, 'config', 'output_dir.txt')
    try:
        os.chdir(tmp)
        config.OUTPUT_DIR_FILE = cfg_file
        for label, value in (('空串', ''), ('空白', '   '), ('None', None)):
            raised = False
            try:
                config.set_output_dir(value)
            except ValueError:
                raised = True
            check(f'{label} 抛 ValueError', raised)
            check(f'{label} 不写 output_dir.txt', not os.path.exists(cfg_file))

        out = os.path.join(tmp, 'out')
        got = config.set_output_dir(out)
        with open(cfg_file, encoding='utf-8') as f:
            written = f.read().strip()
        check('合法目录返回真实路径', got == os.path.abspath(out), got)
        check('合法目录写入 output_dir.txt', written == os.path.abspath(out), written)
    finally:
        config.OUTPUT_DIR_FILE = old_file
        os.chdir(old_cwd)
        shutil.rmtree(tmp, ignore_errors=True)

    print(f'{"ALL PASS" if not FAILS else "FAILED: " + ", ".join(FAILS)}')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
