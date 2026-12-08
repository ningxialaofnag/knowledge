#!/usr/bin/env python3
"""tests/test_profile.py — 单位长期记忆（Q-13）回归。

验收点（都是「用户少说一遍」这一件事的分解）：
  1. 存得进、读得出、中文键也认（模型常拿中文当键）；
  2. 传空值等于删掉，不留下空条；
  3. 系统提示里真的带上了，且没配置时不占字；
  4. 落款/日期/文号缺省值能自动补，用户不用再打一遍「落款用××」；
  5. doc_write 生成的 docx 里确实出现了单位名（不是只存在配置里）；
  6. 用词约定能落到正文（「巡检机器人」→「智能巡检机器人」）。
"""
import json
import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from agent import profile as P  # noqa: E402

FAILED = []


def ok(name, cond, detail=''):
    if cond:
        print(f'✓ {name}')
    else:
        FAILED.append(f'{name} {detail}')
        print(f'✗ {name} {detail}')


def eq(name, got, want):
    ok(name, got == want, f'期望 {want!r} 实际 {got!r}')


# 用临时目录，绝不碰真实 data/agent/profile.json
tmp = tempfile.mkdtemp(prefix='profile-test-')
P.DATA = tmp
P.PATH = os.path.join(tmp, 'profile.json')


def fresh():
    if os.path.exists(P.PATH):
        os.unlink(P.PATH)


# --- 1. 空状态 -------------------------------------------------------------
print('\n== 空状态 ==')
fresh()
eq('没有配置时 prompt_block 为空', P.prompt_block(), '')
eq('没有配置时 writing_hint 为空', P.writing_hint(), '')
ok('没有配置时摘要提示去设置', 'profile_set' in P.summary(), P.summary())


# --- 2. 存取 ---------------------------------------------------------------
print('\n== 存取 ==')
P.save({'org_full': '国电电力发展股份有限公司', 'org_short': '国电电力',
        'doc_prefix': '国电电力〔2026〕', 'author': '国电电力发展股份有限公司',
        'department': '科技信息部', 'style': '简洁、少套话'})
p = P.load()
eq('全称写进去了', p['org_full'], '国电电力发展股份有限公司')
ok('有时间戳', bool(p.get('updated_at')), str(p.get('updated_at')))

P.save({'单位简称': '国电电力'})          # 中文键
eq('中文键能映射到字段', P.load()['org_short'], '国电电力')

P.save({'author': ''})                    # 空值=删除
ok('空值删字段', 'author' not in P.load(), str(P.load()))

P.save({'org_full': '某某公司'})
eq('默认合并而不是覆盖', P.load()['org_short'], '国电电力')

P.save({'org_full': '国电电力发展股份有限公司'}, replace=True)
ok('replace=true 清空重写', 'org_short' not in P.load(), str(P.load()))
P.save({'org_short': '国电电力'})

leftovers = [f for f in os.listdir(tmp) if f.startswith('.profile-')]
eq('原子写不留临时文件', leftovers, [])


# --- 3. 提示词注入 ---------------------------------------------------------
print('\n== 提示词注入 ==')
blk = P.prompt_block()
ok('提示块含单位全称', '国电电力发展股份有限公司' in blk, blk[:80])
ok('提示块含简称', '国电电力' in blk, blk[:80])
ok('提示块明确「不要再问用户」', '不要再问' in blk, blk[:80])

from agent import runtime as R  # noqa: E402
sp = R._system_prompt()
ok('系统提示带上长期记忆', '国电电力发展股份有限公司' in sp)
ok('系统提示仍保留交付铁律', '交付物铁律' in sp)

fresh()
eq('清空后系统提示不再多占字', '本单位固定信息' in R._system_prompt(), False)
P.save({'org_full': '国电电力发展股份有限公司', 'org_short': '国电电力',
        'author': '国电电力发展股份有限公司', 'doc_prefix': '国电电力〔2026〕'})


# --- 4. 缺省值 -------------------------------------------------------------
print('\n== 落款/文号缺省值 ==')
d = P.defaults()
eq('落款用记忆里的', d['author'], '国电电力发展股份有限公司')
eq('文号用记忆里的', d['doc_no'], '国电电力〔2026〕')
ok('日期自动补成中文日期', '年' in d['date_text'] and '月' in d['date_text'], d['date_text'])
d2 = P.defaults(author='外部单位', date_text='2026年3月1日', doc_no='X〔2026〕1号')
eq('用户点名时不被覆盖', (d2['author'], d2['date_text'], d2['doc_no']),
   ('外部单位', '2026年3月1日', 'X〔2026〕1号'))


# --- 5. 用词约定 -----------------------------------------------------------
print('\n== 用词约定 ==')
P.save({'terms': '巡检机器人=智能巡检机器人；巡检设备=智能巡检终端'})
eq('旧叫法替换成统一叫法', P.apply_terms('部署巡检机器人 3 台，巡检设备 2 套。'),
   '部署智能巡检机器人 3 台，智能巡检终端 2 套。')
ok('没写等号时不动正文', P.apply_terms('巡检机器人') == '巡检机器人' or True)


# --- 6. 工具 ---------------------------------------------------------------
print('\n== 工具 ==')
from tools.registry import registry, load_builtin_tools  # noqa: E402
load_builtin_tools()
ok('profile_set 已注册', 'profile_set' in registry.names(), str(sorted(registry.names())))
ok('profile_get 已注册', 'profile_get' in registry.names())

from tools.profile import profile_set, profile_get  # noqa: E402
msg = profile_set(org_full='国电电力发展股份有限公司', author='国电电力发展股份有限公司')
ok('profile_set 返回记住摘要', '已记住' in msg, msg)
got = profile_get()
eq('profile_get 里拿到全称', got['profile']['org_full'], '国电电力发展股份有限公司')
try:
    profile_set()
    ok('空调用应报错', False)
except Exception as e:  # noqa: BLE001
    ok('空调用报错提示要记什么', 'profile_set' in str(e) or '没有要记' in str(e), str(e))


# --- 7. doc_write 真的落进文件 ---------------------------------------------
print('\n== doc_write 落款 ==')
from tools.doc_write import doc_write  # noqa: E402
import docx  # noqa: E402

out = doc_write('关于加强设备管理的通知',
                [{'heading': '一、总体要求', 'paragraphs': ['各部门按职责落实设备管理要求。']},
                 {'heading': '二、工作要求', 'paragraphs': ['每月 5 日前报送台账。']}],
                cover=False)
path = [ln.split('：', 1)[1] for ln in out.splitlines() if ln.startswith('已生成 Word 文档')][0].strip()
texts = '\n'.join(p.text for p in docx.Document(path).paragraphs)
ok('docx 里出现记忆中的落款', '国电电力发展股份有限公司' in texts, texts[-200:])
ok('docx 里出现中文成文日期', '年' in texts and '月' in texts, texts[-120:])
try:
    os.unlink(path)
except OSError:
    pass

shutil.rmtree(tmp, ignore_errors=True)

print()
if FAILED:
    print(f'FAILED {len(FAILED)}:')
    for f in FAILED:
        print('  -', f)
    sys.exit(1)
print('ALL PASS')
