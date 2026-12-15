#!/usr/bin/env python3
"""tests/test_first_use.py — B9 首次使用指路回归。

钉住：
  1. /agent 首屏有模型状态/知识库规模/入库进度 + 未就绪时的三步引导与可点入口；
  2. 空 Wiki 有空态 CTA（去文档管理 / 配置目录同步）；
  3. ?page=nexus 深链落到 /nebula/nexus（不再落到 /agent）；
  4. QA 走原文抽取时 UI 明示「模型未调用 · 原文摘录」，不再静默。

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
    agent = open(os.path.join(BASE, 'templates/agent.html'), encoding='utf-8').read()
    main = open(os.path.join(BASE, 'templates/main.html'), encoding='utf-8').read()
    check('agent 首屏有 readiness 面板', 'id="readiness"' in agent)
    check('readiness 查模型状态', '/api/model/status' in agent)
    check('readiness 查知识库规模', '/api/stats' in agent)
    check('readiness 查入库进度', '/api/ingest/progress' in agent)
    check('未就绪时有「第一次使用，三步」', '第一次使用，三步' in agent)
    check('模型入口可点', '/?page=settings#model' in agent)
    check('加资料入口可点', '/?page=docs' in agent and '/?page=settings#dirsync' in agent)
    check('agent 在首屏调用 loadReadiness', 'loadReadiness();' in agent)

    check('空 Wiki 有 CTA', '去文档管理加资料' in main and '配置目录同步' in main)
    check('?page=nexus 深链重定向', "q==='nexus'" in main and "nebula/nexus" in main)
    check('原文抽取降级在 UI 明示', "m.mode==='extractive'" in main and '模型未调用 · 原文摘录' in main)
    check('askAgent 保存 mode', 'mode:d.mode' in main)

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
