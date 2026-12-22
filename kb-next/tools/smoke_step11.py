#!/usr/bin/env python3
"""A-07 后 MCP 已恢复。

第 11 步的“MCP 清退”冒烟已被 ``smoke_a07_mcp.py`` 取代；保留旧脚本入口，
直接转交给新的 MCP 恢复冒烟，避免旧断言与当前口径冲突。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def main() -> int:
    tool = Path(__file__).resolve().with_name('smoke_a07_mcp.py')
    return subprocess.call([sys.executable, str(tool), *sys.argv[1:]])


if __name__ == '__main__':
    raise SystemExit(main())
