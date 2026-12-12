#!/usr/bin/env python3
"""tools/cron_watch.py — 「看护清单」与「实际调度」的对账。

为什么单独一个模块：体检（doctor.py）有两张表在看同一条链路 ——
  * 心跳表 `doctor._CRON_WATCH`：某个日志/心跳文件多久没更新 → 判「跑挂了」
  * 调度表 `/etc/cron.d/trim-kb`：这一条到底有没有被排期 → 判「有没有人叫它跑」
两张表对不上时，症状长得一模一样：**心跳不更新**。体检查的是心跳，所以它只会说
「X 没动静」，永远查不出「X 根本没在 cron 里」。

2026-12-12 实测就踩了这个坑：`scripts/dsh_guard.sh`（DSH 卡死探活 + 自愈，
12-10 为一次真实演示事故写的）**从来不在 cron 里**，而心跳表里有它、要求 2 分钟一次。
于是体检每 30 分钟报一次「dsh_guard 22 分钟没动静」，报了没人动 —— 因为它不是跑挂了，
是没人叫它跑。S-75 修好的自愈逻辑，一次都没被调度过。

所以这里做一次对账：清单里的每一条，去 cron 文件里找它的命令行；找不到就是「没排期」，
体检单独报一行，和「跑挂了」分开。

用法（体检内部调用，也可单独跑）：
    ./venv/bin/python tools/cron_watch.py            # 打印对账结果
    ./venv/bin/python tools/cron_watch.py --json
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

# 体检 _CRON_WATCH 里的名字 → 该名字对应的 cron 命令行里必然出现的片段
# 改 cron 命令行（换脚本名/参数）时这里要跟着改；tests/test_cron_watch.py 会校。
EXPECT = {
    'health_guard': 'health_guard.sh',
    'ingest_daemon': 'kb_ingest_daemon.sh',
    'conv_sync': 'dsh_conv_sync.py',
    'dsh_guard': 'dsh_guard.sh',
    '入口健康': 'kb_entry_health.sh',
    '知识页守护': 'kb_kpage_daemon.sh',
    '老格式重灌': 'kb_reingest_daemon.sh',
    '资料采集': 'kb_collect.py',
    '外部采集': 'extlib.collector',
    '工作文档同步': 'wb_files_sync.py',
    '对话导入': 'conv_import_doubao.py',
    '稳定性采样': 'stability.py',
    '向量库合并': 'compact_db.py',
    '库优化': 'wiki_engine.py',
    'BM25 重建': 'hybrid_search',
    '历史镜像': 'kb_push_mirror.sh',
}

# 默认只看这一份；KB_CRON_SOURCES 可指定（逗号分隔）—— 体检自测、换机器、
# 或者临时核对别处的调度时用，不用改代码。
DEFAULT_SOURCES = tuple(p for p in os.environ.get(
    'KB_CRON_SOURCES', '/etc/cron.d/trim-kb').split(',') if p.strip())


def parse_schedule(text: str) -> list[str]:
    """cron 文件正文 → 真正的调度行（去掉空行、注释、环境变量行）。

    cron.d 的约定：以 # 开头是注释，`SHELL=`/`PATH=` 这类是环境变量，其余每行
    必须是「5 个时间字段 + 用户 + 命令」。空行不算调度。
    """
    out = []
    for raw in (text or '').splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if '=' in line.split(' ', 1)[0]:
            continue          # SHELL=... / PATH=... 这类
        out.append(line)
    return out


def load_schedule(sources=DEFAULT_SOURCES, runner=None):
    """读调度文件。返回 (行列表, 来源说明)；一个都读不到时返回 (None, 说明)。

    用 kevin 的身份跑时这些文件通常不可读，但本机 kevin 有免密 sudo，
    所以退到 `sudo -n cat`。两条都不行就返回 None，由调用方报「读不到」不让体检静默。
    """
    run = runner or (lambda cmd: subprocess.run(
        cmd, capture_output=True, text=True, timeout=10))
    for path in sources:
        text = None
        try:
            with open(path, encoding='utf-8', errors='replace') as f:
                text = f.read()
        except OSError:
            r = run(['sudo', '-n', 'cat', path])
            if getattr(r, 'returncode', 1) == 0:
                text = r.stdout
        if text is not None:
            return parse_schedule(text), path
    return None, ', '.join(sources)


def missing(lines, expect=None) -> list[tuple[str, str]]:
    """清单里有、cron 里没有的条目：[(名字, 命令行应含的片段), …]。"""
    exp = EXPECT if expect is None else expect
    blob = '\n'.join(lines or [])
    return [(name, pat) for name, pat in exp.items() if pat not in blob]


def check(sources=DEFAULT_SOURCES) -> dict:
    lines, src = load_schedule(sources)
    if lines is None:
        return {'ok': False, 'source': src, 'error': '读不到调度文件',
                'missing': [], 'total': len(EXPECT), 'lines': 0}
    miss = missing(lines)
    return {'ok': not miss, 'source': src, 'error': '', 'lines': len(lines),
            'total': len(EXPECT), 'missing': [{'name': n, 'pattern': p} for n, p in miss]}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    res = check()
    if '--json' in argv:
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0 if res['ok'] else 2
    if res['error']:
        print(f"[WARN] {res['error']}：{res['source']}")
        return 1
    print(f"调度文件 {res['source']}：{res['lines']} 行调度，看护清单 {res['total']} 条")
    if res['ok']:
        print('OK 清单里的每一条都能在 cron 里找到')
        return 0
    for item in res['missing']:
        print(f"MISSING {item['name']}（cron 里找不到含 {item['pattern']} 的命令行）")
    return 2


if __name__ == '__main__':
    sys.exit(main())
