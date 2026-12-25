#!/usr/bin/env python3
"""旧 /agent 办公助手巡检入口已退役（2026-12-26）。

办公助手合并进知识中枢后，写作页面的真实 DOM、手动多选技能和发送载荷由
``kb-next/tools/ui/check_writing_composer.py`` 巡检；本脚本只做兼容转接。
"""
from __future__ import annotations

import runpy
from pathlib import Path

if __name__ == '__main__':
    target = Path(__file__).resolve().parents[2] / 'kb-next' / 'tools' / 'ui' / 'check_writing_composer.py'
    runpy.run_path(str(target), run_name='__main__')
