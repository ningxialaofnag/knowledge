#!/usr/bin/env python3
"""tools/pycheck.py — 重启前的静态检查：只拦「会让线上直接报错」的两类问题。

为什么要有它（2026-12-08 事故）：
我在 writing_v2/pipeline.py 里新加了一行 `re.sub(...)`，但那个文件没 import re。
语法没问题、单元测试没覆盖到那个分支，于是代码进了线上；用户手机上点「提问」，
等 24 秒后拿到一句 "问答请求失败: name 're' is not defined" —— 六步流水线白跑。
这类 NameError 只要在重启前扫一遍就能拦住，成本 1 秒。

只报两类，别的（未使用的变量/导入）不报，避免噪音让这个门禁被绕过：
  1. 语法错误（compile）
  2. 未定义的名字（undefined name）—— pyflakes 的 F821 类

用法：
    ./venv/bin/python tools/pycheck.py            # 扫全仓 Python
    ./venv/bin/python tools/pycheck.py a.py b/    # 只扫指定文件/目录
退出码：0 = 干净，1 = 有问题（restart_app.sh 会据此拒绝重启）
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# kb-next 是保留独立历史的随发布树交付子项目，有自己的 scripts/check.sh
# （compileall + ruff + pytest）。它带进来的上游 LangBot 模块不按旧站的
# pyflakes 口径维护；旧站重启门禁仍扫旧站代码，不能把子项目算成旧站回归。
SKIP_DIRS = {'venv', '.venv', 'runtime', 'data', 'sources', 'logs', 'shots', '.git',
             'backups', 'node_modules', '__pycache__', 'inbox', 'exports',
             'kb-next'}


def _iter_py(paths):
    for p in paths:
        p = os.path.abspath(p)
        if os.path.isfile(p) and p.endswith('.py'):
            yield p
            continue
        for dirpath, dirnames, filenames in os.walk(p):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fn in filenames:
                if fn.endswith('.py'):
                    yield os.path.join(dirpath, fn)


def _targets(argv):
    if argv:
        return list(_iter_py(argv))
    return list(_iter_py([ROOT]))


def main(argv: list[str]) -> int:
    files = _targets(argv)
    errors: list[str] = []

    # 1) 语法：所有文件都编译一次，坏一行就报
    for f in files:
        try:
            with open(f, 'rb') as fh:  # noqa: SIM115
                compile(fh.read(), f, 'exec')
        except SyntaxError as e:
            errors.append('%s:%s: 语法错误: %s' % (f, e.lineno, e.msg))

    # 2) 未定义名字：pyflakes 可用就扫；不可用只做语法检查（降级，但不静默）
    try:
        from pyflakes import api as fa
        from pyflakes.reporter import Reporter

        class _Rep(Reporter):
            def __init__(self):
                super().__init__(sys.stdout, sys.stderr)
                self.hits: list[str] = []

            def flake(self, msg):
                text = str(msg)
                if 'undefined name' in text:
                    self.hits.append(text)

        rep = _Rep()
        fa.checkRecursive(files, rep)
        errors.extend(rep.hits)
    except ImportError:
        print('[pycheck] 未安装 pyflakes，只做了语法检查'
              '（装：./venv/bin/python -m pip install pyflakes）')

    if errors:
        print('[pycheck] 发现 %d 处会让线上直接报错的问题：' % len(errors))
        for e in errors:
            print('  ' + e)
        return 1
    print('[pycheck] OK：%d 个文件，无语法错误、无未定义名字' % len(files))
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
