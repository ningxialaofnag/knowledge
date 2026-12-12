#!/usr/bin/env python3
"""tools/doctor_report.py — 把 doctor.py 的最近一轮结论交给网页看（S-78）。

为什么需要这一层（而不是网页直接跑体检）
---------------------------------------
`doctor.py` 一轮要连十几次本地服务（web/api/健康口/LanceDB/ipc），几秒起步。
网页的仪表盘要轮询刷新，多端同时开就变成反复跑体检，自己把自己拖慢。
所以体检仍旧由 cron 每 30 分钟跑一次，把结论写进 `data/doctor_last.json`，
网页只读这一份结果 —— 顺带回答另一个问题：**体检本身还活着吗**。
文件多久没更新，就说明 cron 里那条 `doctor.py --brief` 多久没跑了；
这正是 ISSUES 里登记的「doctor 自己没有心跳」那条缺口。

读不到 / 太旧时不做任何推测：如实返回 `missing` / `stale`，让页面照实显示。
"""
from __future__ import annotations

import json
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STALE_S = int(os.environ.get('KB_DOCTOR_STALE_S', str(2 * 3600)))


def path_of():
    return (os.environ.get('KB_DOCTOR_LAST')
            or os.path.join(ROOT, 'data', 'doctor_last.json'))


def read(path=None, now=None, stale_s=None):
    """返回网页直接可用的字典；任何异常都变成 `ok: False` + 一句人话。"""
    p = path or path_of()
    now = time.time() if now is None else now
    stale_s = STALE_S if stale_s is None else stale_s
    try:
        with open(p, encoding='utf-8') as f:
            d = json.load(f)
        if not isinstance(d, dict):
            raise ValueError('格式不对')
    except FileNotFoundError:
        return {'ok': False, 'missing': True, 'stale': True, 'age_s': None,
                'verdict': 'unknown', 'items': [], 'total': 0, 'counts': {},
                'ts': '', 'at': 0,
                'hint': '还没跑过体检：./venv/bin/python doctor.py --brief'}
    except Exception as e:  # noqa: BLE001 —— 坏文件不能说成「全部正常」
        return {'ok': False, 'missing': False, 'stale': True, 'age_s': None,
                'verdict': 'unknown', 'items': [], 'total': 0, 'counts': {},
                'ts': '', 'at': 0,
                'hint': '体检结论文件读不出来（%s）：%s' % (p, e)}
    at = int(d.get('at') or 0)
    age = max(0.0, now - at) if at else None
    stale = (age is None) or (age > stale_s)
    items = d.get('items')
    if not isinstance(items, list):
        items = []
    return {
        'ok': True,
        'missing': False,
        'stale': stale,
        'age_s': None if age is None else int(age),
        'ts': str(d.get('ts') or ''),
        'at': at,
        'verdict': str(d.get('verdict') or 'unknown'),
        'total': int(d.get('total') or 0),
        'counts': d.get('counts') or {},
        'items': [{'level': str(x.get('level') or ''),
                   'name': str(x.get('name') or ''),
                   'detail': str(x.get('detail') or '')}
                  for x in items if isinstance(x, dict)],
        'stale_after_s': stale_s,
        'hint': ('体检已经 %d 分钟没更新（cron 里 doctor.py --brief 那条可能没在跑）'
                 % int(age / 60)) if stale else '',
    }
