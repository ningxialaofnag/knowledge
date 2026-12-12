#!/usr/bin/env python3
"""tools/warn_ledger.py — 体检警告的「去重台账」。

为什么要有它（S-77）
-------------------
cron 每 30 分钟跑一次 `doctor.py`，把整份 40 多行输出追加进 `logs/cron.log`。
实测那份日志里「结论:」出现 **262 次**，而
`! 分片1心跳 8280 分钟没更新状态（卡在 ）` 这条真警告就这样躺在里面 **5 天多**
没人看见 —— 记录是存在的，但没人读得到。刷屏本身就等于沉默。

台账只记四类事件，每类一行：
    新增    这个问题第一次出现
    变化    还是同一个问题，但内容变了（数字抹平后比较）
    仍在    同一个问题超过 24 小时没再记过，提醒一次（带累计次数）
    消失    上一轮还报，这一轮正常了

同一条警告一天最多进台账一次；问题消失时也有记录，所以「什么时候坏的、
什么时候好的」都能反查。状态放在 `data/doctor_warn_state.json`。

单独成模块而不是写在 doctor.py 里：doctor.py 一 import 就会跑完整个体检再
`sys.exit()`，没法单测；这里的逻辑可以拿假数据直接喂。
"""
from __future__ import annotations

import json
import os
import re
import time

REPEAT_S = 86400        # 同一个问题多久提醒一次


def norm_detail(s) -> str:
    """把「8280 分钟」「743.0 GB」这类每次都在变的数字抹平，用来判「内容有没有变」。"""
    return re.sub(r'\d+(?:\.\d+)?', '#', str(s))[:400]


def _load(path):
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save(path, state):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(state, f, ensure_ascii=False, indent=1, sort_keys=True)
        os.replace(tmp, path)
    except Exception:
        pass


def record(rows, log_path, state_path=None, now=None):
    """处理一轮体检结果，返回本轮写进台账的行（list[str]）。

    rows: [(level, name, detail), ...]，level 只认 WARN/FAIL，其余忽略。
    """
    state_path = state_path or os.path.join(os.path.dirname(log_path), '.warn_state.json')
    state = _load(state_path)
    now = time.time() if now is None else now
    stamp = time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(now))
    cur, out = {}, []
    for level, name, detail in rows:
        if level not in ('WARN', 'FAIL'):
            continue
        key = '%s|%s' % (level, name)
        norm = norm_detail(detail)
        cur[key] = norm
        old = state[key] if isinstance(state.get(key), dict) else {}
        count = int(old.get('count') or 0) + 1
        first_at = old.get('first_at') or stamp
        logged = float(old.get('logged_at') or 0)
        if not old:
            tag = '新增'
        elif old.get('norm') != norm:
            tag = '变化'
        elif now - logged >= REPEAT_S:
            tag = '仍在'
        else:
            state[key] = {'norm': norm, 'count': count, 'logged_at': logged,
                          'first_at': first_at, 'detail': str(detail)[:400]}
            continue
        out.append('%s [%s] %s %s | %s（第 %d 次，首次 %s）'
                   % (stamp, tag, level, name, detail, count, first_at))
        state[key] = {'norm': norm, 'count': count, 'logged_at': now,
                      'first_at': first_at, 'detail': str(detail)[:400]}
    for key in [k for k in state if k not in cur]:       # 好了的也留一笔
        rec = state.pop(key) if isinstance(state[key], dict) else {}
        if rec:
            lv, _, name = key.partition('|')
            out.append('%s [消失] %s %s | 本轮已正常（此前共 %d 次）'
                       % (stamp, lv, name, int(rec.get('count') or 0)))
    if out:
        try:
            os.makedirs(os.path.dirname(log_path), exist_ok=True)
            with open(log_path, 'a', encoding='utf-8') as f:
                f.write('\n'.join(out) + '\n')
        except Exception:
            pass
    _save(state_path, state)
    return out
