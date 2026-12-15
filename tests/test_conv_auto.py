#!/usr/bin/env python3
"""tests/test_conv_auto.py — B6 对话自动同步开关/间隔/锁/状态回归。

钉住：
  1. auto_sync=false 时自动门控不通过；间隔未到不跑，到点才跑；失败后最多 5 分钟重试；
  2. 实际同步写 conv_sync.json 的 _run.now 与 conv_auto_state（页面「上次同步」不再停）；
  3. cron 进程持有 dsh_conv_sync 锁时，一键同步能识别「在跑」而不是报成功；
  4. 数据更新时间独立于状态文件可算（data_updated）。

跑法：./venv/bin/python tests/test_conv_auto.py
"""
import json
import os
import shutil
import sys
import tempfile
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import config  # noqa: E402
import rag_utils as ru  # noqa: E402
import config_manager as cm  # noqa: E402
import dsh_conv_sync as d  # noqa: E402
import conv_sync as cs  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    tmp = tempfile.mkdtemp(prefix='conv_auto_')
    old_data, old_conv, old_get = config.DATA_DIR, config.CONV_DIR, cm.get
    try:
        config.DATA_DIR = os.path.join(tmp, 'data')
        config.CONV_DIR = os.path.join(tmp, 'conv')
        os.makedirs(config.DATA_DIR, exist_ok=True)
        os.makedirs(config.CONV_DIR, exist_ok=True)
        mm = {'conversation.auto_sync': True, 'conversation.sync_interval_min': 30}
        cm.get = lambda k, default=None: mm.get(k, default)

        allowed, why, interval = d._auto_gate()
        check('没有记录时自动轮该跑', allowed and interval == 30, (allowed, why, interval))

        ru.write_json(os.path.join(config.DATA_DIR, 'conv_auto_state.json'), {
            'last_attempt': time.strftime('%Y-%m-%d %H:%M:%S'), 'last_ok': True})
        allowed, why, _ = d._auto_gate()
        check('刚跑过没过间隔，不跑', not allowed, why)

        ru.write_json(os.path.join(config.DATA_DIR, 'conv_auto_state.json'), {
            'last_attempt': time.strftime('%Y-%m-%d %H:%M:%S',
                                          time.localtime(time.time() - 31 * 60)),
            'last_ok': True})
        allowed, why, _ = d._auto_gate()
        check('过 31 分钟，应跑', allowed, why)

        ru.write_json(os.path.join(config.DATA_DIR, 'conv_auto_state.json'), {
            'last_attempt': time.strftime('%Y-%m-%d %H:%M:%S',
                                          time.localtime(time.time() - 6 * 60)),
            'last_ok': False})
        allowed, why, _ = d._auto_gate()
        check('失败后 5 分钟重试', allowed, why)

        mm['conversation.auto_sync'] = False
        allowed, why, _ = d._auto_gate()
        check('关闭自动同步后不跑', not allowed and '关闭' in why, why)
        mm['conversation.auto_sync'] = True

        # 实际同步后的状态落盘
        at = d._mark_run(True, '新增 2 条消息，索引共 5 块（0.1s）', 0.1,
                         new=2, chunks=5, auto=True)
        st = ru.read_json(os.path.join(config.DATA_DIR, 'conv_sync.json'), {}) or {}
        run = (st.get('_run') or {}).get('now') or {}
        auto = ru.read_json(os.path.join(config.DATA_DIR, 'conv_auto_state.json'), {}) or {}
        check('状态文件写了 _run.now', run.get('at') == at and run.get('ok') is True, run)
        check('状态文件写了 per-source dsh', ((st.get('_run') or {}).get('dsh') or {}).get('at') == at)
        check('auto 状态写了 last_run/last_attempt',
              auto.get('last_run') == at and auto.get('last_attempt') == at, auto)

        ai = cs._auto_info()
        check('_auto_info 读到开关与间隔',
              ai.get('enabled') is True and ai.get('interval_min') == 30, ai)
        check('_auto_info 读到上次成功', ai.get('last_run') == at, ai)

        day = os.path.join(config.CONV_DIR, '2026-12-14.json')
        ru.write_json(day, [])
        check('_data_updated 能算数据新鲜度', bool(cs._data_updated()), cs._data_updated())

        # 锁被 cron 进程占着时一键同步必须报 occupied
        import fcntl
        lockp = os.path.join(config.DATA_DIR, '.dsh_conv_sync.lock')
        fh = open(lockp, 'a+')
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            check('探测到 cron 持有同步锁', cs._sync_lock_busy() is True)
            old_busy = cs._sync_lock_busy
            cs._sync_lock_busy = lambda: True
            try:
                r = cs.run_now()
            finally:
                cs._sync_lock_busy = old_busy
            check('锁占用时一键同步不报成功',
                  r.get('ok') is False and r.get('busy') is True, r)
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
            fh.close()
        check('释放锁后探测为闲', cs._sync_lock_busy() is False)
    finally:
        config.DATA_DIR, config.CONV_DIR, cm.get = old_data, old_conv, old_get
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
