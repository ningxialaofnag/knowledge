"""Windows 控制台/管道输出统一为 UTF-8 的小工具（S-671）。

中文 Windows 的 Python stdout 默认可能是 GBK。直接双击 .cmd 时控制台用
Unicode API，通常能显示；但 `setup.py --check > 状态.txt`、自动升级 worker
或 Parallels/CI 的远程管道会把 stdout 变成 GBK 管道，打印 ✓ (U+2713) 等
字符就会 UnicodeEncodeError，安装/预检还没开始就退出。这里是标准库、无
副作用的小函数：只把现有的 stdout/stderr 重新配置为 UTF-8。
"""
from __future__ import annotations

import sys


def use_utf8_stdio() -> None:
    """尽力把 stdout/stderr 设为 UTF-8；pythonw 没有流时静默跳过。"""
    for name in ('stdout', 'stderr'):
        stream = getattr(sys, name, None)
        reconfigure = getattr(stream, 'reconfigure', None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, OSError, ValueError):
            pass
