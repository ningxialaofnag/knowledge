#!/usr/bin/env python3
"""tests/test_agent_materials_bridge.py — 素材进智能体上下文（S-97）。

2026-12-12 用户要求把两个窗口合成一个：
    第一个窗口能上传材料、结合知识库生成；第二个（办公智能体）没有放材料的地方。
    合并后：对话只有一个（/agent），输入框上多一个「素材」按钮，弹面板放文件/贴文字。

这里守住的几件事：
  1. 素材按会话存（agent_materials），系统提示每轮都把它们的正文带上；
  2. 「先加素材、后建会话」时，草稿名下的素材能搬到正式会话（不搬＝白放）；
  3. 只带 enabled 的，超长截断，不把整本书塞进上下文；
  4. 搬运不会把两份资料变成重复的两条，也不越过单会话 20 份上限。

跑法：
    ./venv/bin/python tests/test_agent_materials_bridge.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

# 测试不许往真实「素材与成稿」库和档案里写（上一版忘了这两行，25 条测试资料
# 真进了库，用 tools/purge_worklib.py 才清掉 —— S-97 记录在案）
os.environ['WORKLIB_DISABLE'] = '1'
os.environ['AGENT_MATERIALS_NO_ARCHIVE'] = '1'

import agent_materials as AM                           # noqa: E402

OK = 0
FAIL = 0


def check(name, cond, detail=''):
    global OK, FAIL
    if cond:
        OK += 1
        print(f'  ok   {name}')
    else:
        FAIL += 1
        print(f'  FAIL {name}  {detail}')


def eq(name, got, want):
    check(name, got == want, f'期望 {want!r} 实际 {got!r}')


def main() -> int:
    global OK, FAIL
    tmp = tempfile.mkdtemp(prefix='kb_mat_')
    saved = AM.BASE_DIR
    AM.BASE_DIR = os.path.join(tmp, 'materials')
    try:
        print('\n== 1. 素材正文会进上下文 ==')
        AM.add_text('s_test001', '会议记录', '一、会议时间：12 月 10 日\n二、议定事项：二期验收。')
        blk = AM.context_block('s_test001')
        check('上下文里有素材名字', '会议记录' in blk, blk)
        check('上下文里有素材正文', '二期验收' in blk, blk)
        check('说明是用户提供的材料', '用户' in blk and '优先引用' in blk, blk)

        print('\n== 2. 没有素材就没有这一段 ==')
        eq('空会话返回空串', AM.context_block('s_empty'), '')

        print('\n== 3. 只带启用的素材 ==')
        it = AM.add_text('s_test002', '参考文件', '这份是参考。')
        AM.set_enabled('s_test002', it['id'], False)
        eq('全部关掉后为空', AM.context_block('s_test002'), '')

        print('\n== 4. 先加素材、后建会话：搬过去 ==')
        AM.add_text('matdraft_x1', '上级通知', '关于做好年度总结的通知。')
        eq('草稿里有一份', AM.summary('matdraft_x1')['count'], 1)
        n = AM.move('matdraft_x1', 's_new999')
        eq('搬运一份', n, 1)
        eq('草稿清空', AM.summary('matdraft_x1')['count'], 0)
        eq('会话拿到一份', AM.summary('s_new999')['count'], 1)
        check('搬过来后上下文可见', '年度总结' in AM.context_block('s_new999'))
        eq('同一会话搬运是空操作', AM.move('s_new999', 's_new999'), 0)

        print('\n== 5. 搬运不会越过 20 份上限 ==')
        big = 's_limits'
        for i in range(AM.MAX_ITEMS):
            AM.add_text(big, f'材料{i}', f'正文{i}')
        AM.add_text('matdraft_y', '多余一份', '装不下了')
        moved = AM.move('matdraft_y', big)
        eq('满了就不搬', moved, 0)
        eq('目标仍是 20 份', AM.summary(big)['count'], AM.MAX_ITEMS)

        print('\n== 6. 超长截断，不把整本书塞进提示 ==')
        AM.add_text('s_long', '很长的材料', '甲' * 40000)
        blk = AM.context_block('s_long', max_chars=1200)
        check('截断生效', len(blk) < 3000, len(blk))
        check('仍带名字', '很长的材料' in blk, blk[:80])

        print('\n== 7. 素材面板接口契约（sid 走 query / form / json 都认） ==')
        # 直接测 Flask 路由太贵（要起整个 app），这里只确认本模块给前端的字段齐全
        s = AM.summary('s_test001')
        for k in ('sid', 'items', 'count', 'enabled', 'total_chars', 'chunks', 'archive_count'):
            check(f'summary 有 {k}', k in s, s)
        item = s['items'][0]
        for k in ('id', 'name', 'kind', 'chars', 'enabled'):
            check(f'item 有 {k}', k in item, item)
    finally:
        AM.BASE_DIR = saved
        shutil.rmtree(tmp, ignore_errors=True)

    print(f'\n{"PASS" if FAIL == 0 else "FAIL"}: {OK} 通过 / {FAIL} 失败')
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
