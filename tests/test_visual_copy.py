#!/usr/bin/env python3
"""tests/test_visual_copy.py — B11 视觉/文案统一回归（源码约定）。

钉住：
  1. 次要文字对比度提亮、正文 12px 底线、手机触控 44px（P5 无障碍层）；
  2. 首页「知识文档」KPI 不再用错误红；
  3. 同一对象一个名字（Wiki知识 / 网络采集），不再有旧编号/内部 PID/彩色 emoji；
  4. nexus 全部正常时不显示调试信息。

跑法：./venv/bin/python tests/test_visual_copy.py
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
    agent = open(os.path.join(BASE, 'templates/agent.html'), encoding='utf-8').read()
    nexus = open(os.path.join(BASE, 'docs/mock/nexus.html'), encoding='utf-8').read()
    a11y = open(os.path.join(BASE, 'static/ui-v2/a11y.css'), encoding='utf-8').read()

    check('次要文字提亮', '--dim2:#b6ab97' in main and '#526a82' not in main)
    check('正文 12px 底线', '.content{font-size:12px}' in main)
    check('手机触控 44px', 'min-height: 44px !important' in a11y
          and '.side .nav-item{min-height:44px}' in main)
    # P1.5：内联色已统一到主题 token；只要不再是红/错误色即可。
    check('知识文档 KPI 不用错误红', 'id="kDoc"' in main
          and 'id="kDoc" data-initial="1" style="color:var(--cyan)"' in main
          and 'id="kDoc" data-initial="1" style="color:#e8c47c"' not in main)
    check('Wiki 名称统一', 'Wiki知识库' not in main and 'Wiki 知识库' not in main and 'Wiki知识' in main)
    check('评估名称统一', '评估与优化' not in main and '评估优化' in main)
    check('采集名称统一', '采集设置与审核' not in main and '网络采集与审核' in main)
    check('无彩色 emoji 图标', not any(x in main for x in ('📎', '💾', '🗑', '👍')))
    check('用户界面不显示 PID', 'PID ' not in main)
    check('agent 不吃旧编号', '第 10 节' not in agent)
    check('agent 文件图标不依赖 emoji', '📄' not in agent and 'pill-ic' in agent and 'fileBtn' in agent)
    check('agent 主页有继续上次卡', 'id="continueCard"' in agent and 'ccTitle' in agent and '继续上次' in agent)
    check('nexus 全部正常时不显示调试行', "ks.every(k => /^ok/.test(DIAG[k]))" in nexus and "d.textContent = ''" in nexus)

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
