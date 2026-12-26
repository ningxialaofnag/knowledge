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


def use_compatible_stdio() -> None:
    """保留当前编码，只把不可编码字符降级为 ?。

    Windows 服务控制器 kbctl 会被**旧版** self_update 用 `text=True` 管道读取：
    旧 worker 在中文 Windows 上按 GBK 解码，而新 worker（2.0.56+）显式按 UTF-8
    解码并允许替换。为了同时兼容两边：新 worker 启动 kbctl 时已设 PYTHONUTF8=1，
    当前编码就是 UTF-8；旧 worker 没有设，当前编码是 GBK，保持 GBK 只做替换，
    这样双方都不会 UnicodeDecodeError/UnicodeEncodeError（S-677）。
    """
    for name in ('stdout', 'stderr'):
        stream = getattr(sys, name, None)
        reconfigure = getattr(stream, 'reconfigure', None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(errors='replace')
        except (AttributeError, OSError, ValueError):
            pass
