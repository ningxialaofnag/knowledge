#!/usr/bin/env python3
"""tests/test_ux_polish.py — C 轮交互/美观整改的源码约定。

钉住本轮最容易被后续改动碰坏的东西：
  1) 主站有 focus-visible / reduced-motion / 页面入场 / 按钮禁用态；
  2) 知识图谱不再叠 nb-bar，iframe 占满；4 个 tab（含神经图）+ 返回按钮；
  3) 星云：独立静态尘埃层、星核轨道/脉冲、缩放控件、键盘；不再每帧重画整张尘埃贴图；
  4) 星链：可点面包屑、列头计数、悬停链路；关系网：轨道、类别计数、加载 spinner；
  5) 快速跳转：Ctrl/⌘+K、命令优先、检索兜底。

跑法：./venv/bin/python tests/test_ux_polish.py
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
    nexus = open(os.path.join(BASE, 'docs/mock/nexus.html'), encoding='utf-8').read()
    neural = open(os.path.join(BASE, 'templates/neural.html'), encoding='utf-8').read()

    # 主站视觉/交互底座
    check('主站有 focus-visible 焦点态', ':focus-visible' in main)
    check('主站有 prefers-reduced-motion', 'prefers-reduced-motion' in main)
    check('主站有页面入场动画', '@keyframes kbViewIn' in main)
    check('主站按钮有禁用态', '.btn:disabled' in main)

    # 图谱框架
    check('图谱页不再有 nb-bar', 'class="nb-bar"' not in main)
    check('图谱 iframe 占满顶栏以下', 'body.graph-page #nebulaFrame' in main)
    check('nexus 有神经图 tab', 'data-v="neural"' in nexus)
    check('neural 内嵌页有返回星云图谱', 'embed-back' in neural and 'nebulaView(\'graph\')' in neural)

    # 星云
    check('星云有独立尘埃层', 'id="dust"' in nexus and '#dust{' in nexus)
    check('星云不再每帧重画整张贴图', 'ctx.drawImage(G.tex, -G.half' not in nexus)
    check('星云有星核轨道/脉冲', 'function drawCoreRings' in nexus)
    check('星云有缩放/复位控件', 'id="kgZoomIn"' in nexus and 'function zoomBy' in nexus)
    check('星云支持 1/2/3/0 键盘', "e.key === '1'" in nexus and "e.key === '0'" in nexus)

    # 星链与关系网
    check('星链面包屑可点', 'data-cb="dom"' in nexus and "a.dataset.cb" in nexus)
    check('星链列头带计数', "LEVEL 1 · 域 · " in nexus and "L2 · 目录 · " in nexus)
    check('星链悬停链路高亮', "n.chain = selL1" in nexus and "S.hover = n" in nexus)
    check('关系网有轨道动效', 'function drawWebOrbits' in nexus and 'S.orbits = [' in nexus)
    check('关系网类别带计数', "className=\"fc\"" in nexus or "class=\"fc\"" in nexus)
    check('关系网加载有 spinner', '正在展开关系网' in nexus and '.spinner{' in nexus)

    # 快速跳转
    check('主站有快速跳转面板', 'id="cmdkMask"' in main and 'id="cmdkInput"' in main)
    check('快速跳转支持 Ctrl/⌘+K', "e.key==='k'||e.key==='K'" in main and 'e.ctrlKey||e.metaKey' in main)
    check('命令优先、检索兜底', 'list.push({\n        ic:\'⌕\'' in main)
    check('长操作有按钮锁', 'function btnBusy' in main and 'btnBusy(btn' in main)

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
