#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""conv_babi_sync.py — 「巴比（WorkBuddy / 小蜜）」来源的一键同步

为什么要有这一层
----------------
「巴比」的会话有两条落库路径，历史上先后出现过：

  新：WorkBuddy 本机的 projects/*/*.jsonl  → wb_conv_export.py（2.176 起）
  旧：sync-chats.cjs 导出的 YYYY-MM-DD#xxxxxxxx-pNNN.md → conv_import_xiaomi.py

2026-12-13 在 1.4 上暴露的问题：设置页「对话记录同步」里「巴比」这一栏还挂着
旧版 md 导入器，页面显示「目录在，但里面是空的」，点「立即同步」导入 0 条——
而实际在跑的是 cron 里的 wb_conv_export.py。用户看到的就是「WorkBuddy 和知识中枢
的对话记录不能同步」，其实是**入口指错了**，同步本身一直在跑。

所以把两条路合成一个入口：先导本机会话（必做），旧 md 目录里还有文件时顺带导
（幂等，重复跑不会重复计数）。设置页只需要调这一个脚本。

用法：
    ./venv/bin/python conv_babi_sync.py            # 同步（前端「立即同步」走这条）
    ./venv/bin/python conv_babi_sync.py --quiet    # cron 用
    ./venv/bin/python conv_babi_sync.py --dry      # 只统计不写
"""
from __future__ import annotations

import glob
import os
import re
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import wb_conv_export as wb   # noqa: E402

# 旧版 md：2026-12-08#69b264e2-p009.md
_MD = re.compile(r'^\d{4}-\d{2}-\d{2}#[0-9a-fA-F-]{8}-p\d+\.md$')


def legacy_files() -> list:
    d = (os.environ.get('KB_XIAOMI_DIR')
         or os.path.join(BASE, 'sources', 'workdocs', '对话', 'xiaomi'))
    if not os.path.isdir(d):
        return []
    return [f for f in glob.glob(os.path.join(d, '*.md'))
            if _MD.match(os.path.basename(f))]


def main() -> int:
    args = sys.argv[1:]
    quiet = '--quiet' in args
    dry = '--dry' in args

    r = wb.run(dry_run=dry, verbose=not quiet)

    md = legacy_files()
    if md:
        cmd = [sys.executable, os.path.join(BASE, 'conv_import_xiaomi.py')]
        if dry:
            cmd.append('--dry-run')
        if not quiet:
            print('[babi] 旧版 md 导出 %d 个文件，顺带导入' % len(md))
        try:
            subprocess.call(cmd, cwd=BASE)
        except Exception as e:                       # noqa: BLE001
            print('[babi] 旧版 md 导入失败（不影响本机会话）: %s' % e)

    if not quiet:
        print('[babi] 本机会话 %d 个 / 消息 %d 条 / 新增入库 %d 条'
              % (r.get('sessions', 0), r.get('messages', 0), r.get('added', 0)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
