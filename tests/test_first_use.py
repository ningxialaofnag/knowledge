#!/usr/bin/env python3
"""tests/test_first_use.py — B9 首次使用指路回归。

钉住：
  1. 空 Wiki 有空态 CTA（去文档管理 / 配置目录同步）；
  2. ?page=nexus 深链落到 /nebula/nexus（不再落到 /agent）。

跑法：./venv/bin/python tests/test_first_use.py
"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    main = open(os.path.join(BASE, 'templates/main.html'), encoding='utf-8').read()
    check('空 Wiki 有 CTA', '去文档管理加资料' in main and '配置资料目录' in main
          and "?page=settings#dirsync" in main)
    check('?page=nexus 深链重定向', "q==='nexus'" in main and "nebula/nexus" in main)

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
