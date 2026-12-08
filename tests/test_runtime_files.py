#!/usr/bin/env python3
"""tests/test_runtime_files.py — 「哪些文件该发给用户」的验收。

这一组是一个真 bug 逼出来的（2026-12-05）：
    IM 里让它写 Word，助手回复了，但手机上没收到文件。
    —— 文件名是《关于召开XX工作会议的通知（200字简版）.docx》，带**全角括号**，
    而当初用一条「整条路径都被吃掉」的正则去抓路径，()（） 被当成了边界，
    于是这条真产物没被抓到；兜底逻辑又从 kb_search 的检索结果里翻出
    历史对话里提到的**旧**文件路径，结果用户收到的是上周那份。

所以这里验三件事：
    1. 带中文括号的文件名能被认出来（真 bug 的回归）
    2. 夹在句号/括号/Markdown 链接里的路径能被认出来
    3. 不存在的路径、不是这一轮生成的文件、非产出类工具的输出一律不算

跑法：
    ./venv/bin/python tests/test_runtime_files.py
"""
from __future__ import annotations

import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import config                                     # noqa: E402
from agent import runtime                         # noqa: E402
from tools.registry import load_builtin_tools, registry  # noqa: E402

OK = 0
FAIL = 0


def check(name, cond, detail=''):
    global OK, FAIL
    if cond:
        OK += 1
        print(f'  ok   {name}')
    else:
        FAIL += 1
        print(f'  FAIL {name}' + (f'\n       {detail}' if detail else ''))


def main() -> int:
    load_builtin_tools()
    out_dir = os.path.join(config.BASE, 'exports')
    stamp = int(time.time())
    made = []

    print('[1] 真跑一次 doc_write，拿它的真实输出格式')
    tr = registry.invoke('doc_write', {
        'title': '运行时文件事件测试',
        'filename': f'运行时文件事件（全角括号）_{stamp}',
        'sections': [{'heading': '正文', 'paragraphs': ['这一行只用来生成一个文件。']}],
    })
    check('doc_write 成功', tr.status == 'ok', f'{tr.status} {tr.error or ""}')
    real = ''
    if tr.status == 'ok':
        for line in tr.content.splitlines():
            if '.docx' in line:
                real = line.split('：', 1)[-1].strip()
                break
    check('输出里能拿到 docx 路径', bool(real) and os.path.isfile(real), tr.content[:160])
    if real:
        made.append(real)

    print('[2] 全角括号文件名必须认出来（当初的 bug）')
    check('文件名确实带全角括号', '（' in real and '）' in real, real)
    got = runtime._extract_files(tr.content)
    check('从工具输出里提取到了它', got == [real], f'提取结果 {got}')

    print('[3] 夹在正文里的路径也要认出来')
    variants = {
        '尾随中文句号': f'已生成：{real}。',
        '中文括号包裹': f'（见 {real}）',
        'Markdown 链接': f'[下载]({real})',
        '后面跟空格和别的字': f'文件在 {real} 请查收',
    }
    for label, text in variants.items():
        check(label, runtime._extract_files(text) == [real],
              f'提取结果 {runtime._extract_files(text)}')

    print('[4] 不该发的一个都不能发')
    ghost = os.path.join(out_dir, '这份不存在（X）_1.docx')
    check('不存在的路径不算', runtime._extract_files(f'已生成：{ghost}') == [])
    check('不是这一轮生成的旧文件不算',
          runtime._extract_files(f'已生成：{real}', since=os.path.getmtime(real) + 60) == [],
          'mtime 早于本轮开始时间，应该被跳过')
    check('目录不算文件（不带扩展名也不认）',
          runtime._extract_files(f'目录：{out_dir}') == [])

    print('[5] 只有产出类工具的输出才会被扫描（kb_search 里的旧路径是坑）')
    check('doc_write 在白名单', 'doc_write' in runtime._FILE_TOOLS)
    for t in ('doc_revise', 'doc_long_write', 'doc_from_template', 'ppt_write', 'xlsx_write', 'pdf_write'):
        check(f'{t} 在白名单', t in runtime._FILE_TOOLS)
    for t in ('kb_search', 'doc_read', 'kb_stats', 'kb_ingest'):
        check(f'{t} 不在白名单', t not in runtime._FILE_TOOLS)

    print('[6] 历史对话里的旧路径（kb_search 命中）不会被当成产物')
    old_text = ('检索「会议通知」，命中 1 条：\n'
                f'  [1] 来源：网页/2026-12-05#abc  内容：[12-05 16:35] 助手: 已生成：{real}')
    # 提取函数本身仍能认出这个路径（它只是工具），但调用点会因为工具名不在白名单而跳过
    check('提取函数本身认得出', runtime._extract_files(old_text, since=0) == [real])
    check('但调用点不会为 kb_search 发文件事件', 'kb_search' not in runtime._FILE_TOOLS)

    for p in made:
        try:
            os.unlink(p)
        except OSError:
            pass

    print(f'\n结果：{OK} 通过，{FAIL} 失败')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
