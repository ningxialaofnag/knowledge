#!/usr/bin/env python3
"""tests/test_conv_sync_lock.py — 对话同步必须单实例（cron 每 3 分钟起一次）。

背景（2026-12-06 实测）：入库分片占着 LanceDB 写锁时，一次对话同步能拖到 3 分钟
以上；cron 仍然每 3 分钟起新进程，于是越叠越多（现场看到 5 个同时在跑），每个都往
documents 表追加碎片、互相抢写锁，表碎片从 144 涨到 195，越跑越慢。
修法是 `_single_instance()` 拿 flock，拿不到就安静退出。

这组测试钉住三件事：
  1. 第一次能拿到锁
  2. 同一份锁文件，第二个实例立刻拿不到（不阻塞、不抛异常）
  3. 第一个释放后，第三个又能拿到

跑法：./venv/bin/python tests/test_conv_sync_lock.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import config          # noqa: E402
import dsh_conv_sync as m  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    tmp = tempfile.mkdtemp(prefix='convsync-lock-')
    old = config.DATA_DIR
    config.DATA_DIR = tmp
    try:
        a = m._single_instance()
        check('第一个实例拿到锁', bool(a))
        b = m._single_instance()
        check('第二个实例拿不到锁', b is None, repr(b))
        if a is not None:
            import fcntl
            fcntl.flock(a, fcntl.LOCK_UN)
            a.close()
        c = m._single_instance()
        check('释放后可以再拿', bool(c))
        if c is not None:
            c.close()
    finally:
        config.DATA_DIR = old
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAILS:
        print(f'FAILED: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
