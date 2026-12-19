#!/usr/bin/env python3
"""tests/test_mobile_ui.py — B10 手机可用/对话可读回归（源码约定）。

钉住：
  1. 对话归档用 convMD 渲染 Markdown（不再原样显示 > **摘要：** / 反引号 / **）；
  2. 手机对话消息区有高度上限并内部滚动（不再撑出几万像素）；
  3. 手机设置页有自己的分节导航，点系统设置可展开/收起分项且不自动关抽屉；
  4. /nebula/nexus 左侧旧壳（知识工作台/知识问答/v1211）清理；
  5. 手机文档工具条换行不横滑、列表改卡片、目录树进抽屉（P3，详见 tools/ui/docs_check.py）。

跑法：./venv/bin/python tests/test_mobile_ui.py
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
    docs = open(os.path.join(BASE, 'static/ui-v2/docs.css'), encoding='utf-8').read()
    nexus = open(os.path.join(BASE, 'docs/mock/nexus.html'), encoding='utf-8').read()
    check('对话页用 convMD', main.count('convMD(m.text') >= 2)
    check('Wiki 对话库用 convMD', 'point-text conv-md' in main)
    check('最近对话预览去 Markdown', 'stripMD(' in main)
    check('手机对话区限高内部滚动', '.conv-msgs{max-height:62dvh' in main)
    check('手机设置分节导航存在', 'id="setMobileNav"' in main and 'renderSetMobileNav' in main)
    check('手机系统设置可展开可收起（不自动关抽屉）', "nav-item[data-page=\"settings\"]" in main
          and 'setSubOpen(!SET_SUB_OPEN);' in main
          and 'if(window.innerWidth<=900){setSubOpen(true);return;}' not in main)
    check('手机文档工具条换行不横滑', '#v-docs .fs-ops { flex-wrap: wrap; overflow: visible;' in docs)
    check('手机文档列表改卡片', '#v-docs .fs-main .table { display: block;' in docs and '#v-docs .doc-meta' in docs)
    check('手机文档目录树有抽屉入口', 'fs-tree-toggle' in main and 'fsTreeToggle' in main and '.fs-wrap.tree-open .fs-tree' in docs)

    check('nexus 无旧「知识工作台」', '知识工作台' not in nexus)
    check('nexus 无旧「知识问答」', '知识问答' not in nexus)
    check('nexus 无写死 v1211-2115', 'v1211-2115' not in nexus)
    check('nexus 版本改取 /api/version', "/api/version" in nexus)
    check('nexus 有知识概览入口', "['?page=dash', '◫', '知识概览']" in nexus)

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
