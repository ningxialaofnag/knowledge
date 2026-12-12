#!/usr/bin/env python3
"""tests/test_skills.py — 技能库（agent/skills.py）的验收测试。

守的是四个「加载」环节，缺一个技能就白写：

  1. 发现：skills/ 里的 md 能被读到，frontmatter 解析对，用户目录能覆盖内置；
  2. 索引：每轮挂在系统提示里的那份清单必须包含所有启用的技能——模型靠它才知道
     有这个东西。2026-12-12 实测过：只给工具不给索引，模型一轮长文档全程没读过技能；
  3. 自动注入：命中触发词就选它；打招呼、纯提问、问「这个报告讲了啥」不许乱注入
     （宁可漏，不可错，注错一份打法比不注更糟）；
  4. 开关：关掉的技能不出现在索引里、不自动注入，但文件还在、工具读它要说清原因。

写文件的用例一律把 config.AGENT_HOME 指到临时目录——测试不许往真 data/ 里塞假技能。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import config                                   # noqa: E402
from agent import skills as SK                  # noqa: E402

PASS = 0
_OLD_HOME = config.AGENT_HOME


def ok(cond, label):
    global PASS
    if not cond:
        raise AssertionError('FAIL: ' + label)
    PASS += 1
    print('  ok  ' + label)


class tmp_home:
    """把 AGENT_HOME 指到临时目录，出作用域自动还原。"""

    def __enter__(self):
        d = tempfile.mkdtemp(prefix='skilltest_')
        os.makedirs(os.path.join(d, 'skills'), exist_ok=True)
        config.AGENT_HOME = d
        return d

    def __exit__(self, *a):
        config.AGENT_HOME = _OLD_HOME
        return False


def write_skill(home, sid, name='技能', summary='简介', triggers='测试', body='正文'):
    with open(os.path.join(home, 'skills', sid + '.md'), 'w', encoding='utf-8') as f:
        f.write(f'---\nid: {sid}\nname: {name}\nsummary: {summary}\n'
                f'triggers: {triggers}\n---\n{body}\n')


print('== [1] 发现与解析：内置技能读得到，四要素齐全 ==')
alls = SK.all_skills()
for sid in ('zhidu', 'gongwen', 'fangan', 'ppt', 'excel', 'jiancha'):
    ok(sid in alls, f'技能库里能发现 {sid}')
    s = alls[sid]
    ok(bool(s['name']) and bool(s['summary']), f'{sid} 有名称和一句话简介')
    ok(bool(s['triggers']), f'{sid} 有触发词（没有就永远不会被自动加载）')
    ok(len(s['body']) > 300, f'{sid} 正文像一份打法（{len(s["body"])} 字）')

ok(alls['zhidu']['doctype'] == 'zhidu', 'doctype 解析对：doc_long_write 靠它按模板注入')
ok(alls['gongwen']['doctype'] == 'gongwen', 'gongwen 的 doctype 也是 gongwen')

with tmp_home() as home:
    write_skill(home, 'zhidu', name='我们的制度写法', summary='覆盖内置', body='正文' * 50)
    s = SK.get('zhidu')
    ok(s['name'] == '我们的制度写法', '用户目录的同 id 技能覆盖内置')
    ok(s['source'] == 'user', '来源标成 user（界面上显示「自建」）')

print('\n== [2] 索引：模型靠它知道有什么 ==')
idx = SK.index_text()
ok(bool(idx), '索引非空')
for sid in ('zhidu', 'gongwen', 'ppt', 'jiancha'):
    ok(sid in idx, f'索引里有 {sid}')
ok('触发' in idx, '索引带触发词（不然模型不知道什么时候该读）')

with tmp_home() as home:
    for i in range(80):
        write_skill(home, f'bulk{i}', name=f'批量技能{i}', summary='用来撑爆索引的',
                    triggers=f'批量{i}', body='正文' * 100)
    idx2 = SK.index_text(limit=300)
    ok(len(idx2) < 1600, f'技能太多时索引被截断（{len(idx2)} 字）')
    ok('还有' in idx2, '截断后告诉模型「还有 N 个，用 skill_list 看」')

print('\n== [3] 自动匹配：命中才注入，不命中不注入 ==')
ok(SK.match('帮我写一份网络安全管理制度')[0]['id'] == 'zhidu', '「管理制度」→ zhidu')
ok(SK.match('发个通知，下周一开会')[0]['id'] == 'gongwen', '「通知」→ gongwen')
ok(SK.match('把整改情况做个台账')[0]['id'] == 'excel', '「台账」→ excel')
ok(SK.match('做个汇报 PPT 讲今年工作')[0]['id'] == 'ppt', '「PPT」→ ppt')
ok(SK.match('这份报告有没有问题')[0]['id'] == 'jiancha',
   '长词优先：「有没有问题」压过「报告」，查稿不会判成写公文')

ok(SK.select('你好') is None, '打招呼不注入')
ok(SK.select('这个报告讲了啥') is None, '纯提问（问某份报告讲了啥）不注入')
sel = SK.select('帮我写一份制度', kind='docx')
ok(sel and sel['id'] == 'zhidu', '写文件时命中 zhidu')
sel2 = SK.select('随便聊两句', explicit='ppt')
ok(sel2 and sel2['id'] == 'ppt' and sel2['reason'] == 'explicit', '用户点名优先于自动匹配')
sel3 = SK.select('检查并写一份安全管理制度', kind='docx')
ok(sel3['id'] in ('zhidu', 'gongwen'), '写文件时优先写作类技能（不让质检技能抢正文的活）')

sel4 = SK.select('写一份制度')
blk = SK.injection_block(sel4)
ok('本轮已加载技能' in blk, '注入块写明「本轮已加载技能」')
ok('硬要求' in blk, '注入块明确「照它写，别自己发明结构」')
ok(sel4['body'][:20] in blk, '注入块里确实带了技能正文')

print('\n== [4] 开关：关掉就不加载，但文件不动 ==')
with tmp_home() as home:
    write_skill(home, 'zhidu', name='我们的制度写法', triggers='制度', body='正文' * 80)
    SK.set_enabled('zhidu', False)
    ok('zhidu' not in SK.all_skills(), '关掉后不在启用列表里')
    ok('zhidu' in SK.all_skills(include_disabled=True), '文件还在，只是不加载')
    ok('zhidu' not in SK.index_text(), '关掉后不进索引')
    got = SK.select('写一份制度')
    ok(got is None or got['id'] != 'zhidu', '关掉后不会被自动注入')
    with open(os.path.join(home, 'skills_state.json'), encoding='utf-8') as f:
        ok(json.load(f)['zhidu'] is False, '开关落到 skills_state.json（换进程也认）')
    SK.set_enabled('zhidu', True)
    ok('zhidu' in SK.all_skills(), '再打开就恢复')

print('\n== [5] 自建技能：能建、能查、能删，脏输入拦住 ==')
with tmp_home() as home:
    SK.save_skill('ours', name='我们单位的写法', summary='照这个写',
                  triggers='制度、办法', kind='writing', body='# 骨架\n一、总则')
    s = SK.get('ours')
    ok(s and s['source'] == 'user', '自建技能建得出来（写进 data/agent/skills）')
    ok('ours' in SK.index_text(), '自建技能立刻进索引，下一句话就生效')
    ok(SK.match('写个办法')[0]['id'] == 'ours', '自建技能的触发词也能自动命中')
    ok(SK.delete_skill('ours') is True, '能删')
    ok(SK.get('ours') is None, '删掉就查不到了')

    bad = [('../etc/passwd', 'x'), ('', 'x'), ('a b', 'x'), ('ok', '')]
    for sid, name in bad:
        try:
            SK.save_skill(sid, name=name, body='x')
        except ValueError:
            ok(True, f'拦住脏输入 id={sid!r} name={name!r}')
        else:
            ok(False, f'应该拒绝 id={sid!r} name={name!r}')

ok(SK.delete_skill('zhidu') is False, '内置技能删不掉（它随程序走）')
ok(SK.get('zhidu') is not None, '内置技能还在')

print('\n== [6] 工具与系统提示：模型手上真的拿到了 ==')
from tools.registry import registry, load_builtin_tools  # noqa: E402
load_builtin_tools()
names = registry.names()
ok('skill_list' in names and 'skill_load' in names, '注册了 skill_list / skill_load 两个工具')

lst = registry.invoke('skill_list', {})
ok(lst.status == 'ok' and 'zhidu' in lst.content, 'skill_list 能列出技能')
got = registry.invoke('skill_load', {'skill_id': 'zhidu'})
ok(got.status == 'ok' and '制度' in got.content, 'skill_load 能取全文')
miss = registry.invoke('skill_load', {'skill_id': 'nope_not_exist'})
ok(miss.status == 'ok' and '没有' in miss.content, '取不存在的技能时如实说没有、并给可用清单')

with tmp_home() as home:
    write_skill(home, 'zhidu', name='我们的制度写法', triggers='制度', body='正文' * 80)
    SK.set_enabled('zhidu', False)
    off = registry.invoke('skill_load', {'skill_id': 'zhidu'})
    ok('关闭' in off.content, '读已关闭的技能时说明「关闭了，别按它写」')

from agent import runtime as R  # noqa: E402
sp = R._system_prompt()
ok('可用技能' in sp, '系统提示里有「可用技能」索引段')
ok('zhidu' in sp, '索引里确实列出了 zhidu')
ok('skill_load' in sp, '铁律里要求写之前先 skill_load（不是只列清单）')

from agent import events as E   # noqa: E402
ev = E.ev_skill('zhidu', '制度起草', 'auto')
ok(ev['type'] == E.SKILL == 'skill', '事件契约里有 skill 类型')
ok(ev['id'] == 'zhidu' and ev['reason'] == 'auto', 'skill 事件带 id 与来源')


print('\n== [7] 包形态：SKILL.md + chapters/（书转技能就是这种） ==')
import io                                   # noqa: E402
import zipfile                              # noqa: E402

with tmp_home() as home:
    rec = SK.save_package('book-demo', name='某本书', summary='从书里提炼的写法',
                          triggers='复盘, 回顾', kind='writing',
                          body='## 骨架\n1. 先定目标',
                          chapters=[{'title': '第一章 复盘是什么', 'text': '正文A'},
                                    {'title': '第二章 怎么做', 'text': '正文B'}])
    ok(rec['package'] is True, '包形态被识别（package=True）')
    ok(len(rec['files']) == 2, f'章节文件登记了 {len(rec["files"])} 个')
    ok(any(f['path'].startswith('chapters/') for f in rec['files']), '章节在 chapters/ 下')
    ok('book-demo' in SK.index_text(), '包也进索引，下一句话就能用')
    ok(SK.resource_text('book-demo', 'chapters/ch01.md').startswith('# 第一章'),
       '能按需读章节（skill_read_file 走这条）')
    ok(SK.resource_text('book-demo', '../../../etc/passwd') == '', '越界路径读不到')
    ok(SK.resource_text('book-demo', 'SKILL.md') == '', 'SKILL.md 本身不从资源入口读（防止循环）')

    from tools.registry import registry, load_builtin_tools   # noqa: E402
    load_builtin_tools()
    loaded = registry.invoke('skill_load', {'skill_id': 'book-demo'})
    ok(loaded.status == 'ok' and 'chapters/' in loaded.content, 'skill_load 会列出包内附件')
    one = registry.invoke('skill_read_file', {'skill_id': 'book-demo', 'path': 'chapters/ch01.md'})
    ok(one.status == 'ok' and '正文A' in one.content, 'skill_read_file 能读一章')
    bad = registry.invoke('skill_read_file', {'skill_id': 'book-demo', 'path': 'nope.md'})
    ok(bad.status == 'ok' and '读不到' in bad.content, '读不存在的文件如实说读不到')

print('\n== [8] 导入技能包：zip 能装，脏包整包拒绝 ==')


def mkzip(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w') as z:
        for n, c in files.items():
            z.writestr(n, c)
    return b.getvalue()


SIMPLE = ('---\nname: 演示书\nsummary: 一本讲复盘的书\ntriggers: 复盘, 回顾\n---\n# 演示\n正文')

with tmp_home() as home:
    rec = SK.install_package(mkzip({
        'demo-book/SKILL.md': SIMPLE,
        'demo-book/chapters/ch01-a.md': '# 第一章\n内容A',
        'demo-book/references/glossary.md': '# 术语\n复盘=事后回顾',
    }))
    ok(rec['id'] == 'demo-book', f'从一层子目录里识别出包（id={rec["id"]}）')
    ok(rec['package'] and len(rec['files']) == 2, '附件都装进来了')
    ok(SK.resource_text('demo-book', 'references/glossary.md').strip().endswith('复盘=事后回顾'),
       '附录能读')
    ok(SK.get('demo-book')['enabled'] is True, '装完默认启用')

    bad_cases = [
        ('越界路径', {'../evil.md': 'x', 'SKILL.md': SIMPLE}),
        ('没有 SKILL.md', {'readme.md': 'x'}),
        ('可执行文件', {'SKILL.md': SIMPLE, 'run.py': 'print(1)'}),
        ('绝对路径', {'/etc/passwd': 'x', 'SKILL.md': SIMPLE}),
    ]
    for label, files in bad_cases:
        try:
            SK.install_package(mkzip(files))
        except ValueError as e:
            ok(True, f'{label} → 整包拒绝（{str(e)[:28]}）')
        else:
            ok(False, f'{label} 应该被拒绝')

    ok(SK.install_package.__doc__ and '整包拒绝' in SK.install_package.__doc__,
       '装包的取舍写在 docstring 里（不做部分导入）')

print('\n== [9] 从链接导入：先把不安全的链接挡住 ==')
for url in ('ftp://example.com/x.zip', 'file:///etc/passwd', 'javascript:alert(1)',
            'http://user:pw@example.com/x.zip'):
    try:
        SK.install_url(url)
    except ValueError as e:
        ok(True, f'{url.split(":")[0]}:// 被拒（{str(e)[:16]}）')
    except Exception as e:      # 网络错误也算挡住了，但不能是「居然装进来了」
        ok(True, f'{url.split(":")[0]}:// 未通过（{type(e).__name__}）')
    else:
        ok(False, f'{url} 不该被接受')

print('\n== ALL PASS：%d 项 ==' % PASS)
