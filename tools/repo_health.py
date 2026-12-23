#!/usr/bin/env python3
"""tools/repo_health.py — 版本库心跳：多久没提交就算「自动存档」坏了（S-81）。

为什么需要（而不是直接看工作区脏不脏）：
  `scripts/kb_snapshot.sh` 由 cron 每 30 分钟自动存档一次。它要是挂了，
  工作区反而是**干净**的（没人改就没人提交），doctor 的「版本库」一行永远显示
  ✓ 工作区干净 —— 一个坏掉的存档机制，看起来很健康。
  所以判据要换成「最近一次提交离现在多久」：超过 3 小时没提交，就是存档没在跑。

单独成模块：doctor.py 一 import 就跑完整个体检再 sys.exit()，没法单测这里。
"""
from __future__ import annotations

import os

LIMIT_H = float(os.environ.get('KB_COMMIT_STALE_H', '3'))


def stale(last_commit_age_h, limit_h=None, heartbeat_age_min=None, heartbeat_limit_min=90):
    """最近提交距今多少小时算「存档机制没在跑」。None（没有提交/取不到）不算。

    2026-12-23：工作区干净时本来就不会产生提交，单看「多久没提交」会误报。
    自动存档脚本每次运行都会打开 data/.kb_snapshot.lock（mtime 即心跳）；心跳还新鲜
    就说明掉档 cron 在跑，只是没有改动可存，不算停摆。
    """
    if last_commit_age_h is None:
        return False
    limit = LIMIT_H if limit_h is None else limit_h
    try:
        if float(last_commit_age_h) <= float(limit):
            return False
        if heartbeat_age_min is not None:
            try:
                if float(heartbeat_age_min) <= float(heartbeat_limit_min):
                    return False
            except (TypeError, ValueError):
                pass
        return True
    except (TypeError, ValueError):
        return False


def describe(age_h, limit_h=None):
    """给人看的一句话。"""
    limit = LIMIT_H if limit_h is None else limit_h
    return ('最近提交 %.1f 小时前（超过 %.0f 小时）→ 每 30 分钟自动存档的 '
            'scripts/kb_snapshot.sh 可能没在跑' % (float(age_h), float(limit)))
