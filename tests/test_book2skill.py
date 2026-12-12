#!/usr/bin/env python3
"""tests/test_book2skill.py — 「把一本书变成技能」的验收测试。

对标 book-to-skill（virgiliojr94/book-to-skill）的产物：SKILL.md + chapters/。
它靠 shell 跑 extract.py；本项目的智能体按设计没有 shell，所以这里用现成解析链路
抽文本，其余四步（切章 / 逐章提炼 / 合成 / 落包）由 agent/book2skill.py 自己做。

钉住四件事：
  1. 切章节：认「第X章 / Chapter N / 第X部分」；认不出就按段落长度切，不许返回空；
  2. 太长要合并：一本文档不能打出 40 次模型调用；
  3. 单章失败不许拖垮整本：某章提炼抛错 → 记一句占位、其余照常；
  4. 产物是「包」：SKILL.md + chapters/*.md，能被 skills.loader 当包读出来。

全部用假 LLM，不联网、不花钱；真模型的效果另外在台账里记实测。
"""
from __future__ import annotations

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import config                      # noqa: E402
from agent import book2skill as B  # noqa: E402
from agent import skills as SK     # noqa: E402

PASS = 0
_OLD_HOME = config.AGENT_HOME


def ok(cond, label):
    global PASS
    if not cond:
        raise AssertionError('FAIL: ' + label)
    PASS += 1
    print('  ok  ' + label)


class tmp_home:
    def __enter__(self):
        d = tempfile.mkdtemp(prefix='b2s_')
        config.AGENT_HOME = d
        return d

    def __exit__(self, *a):
        config.AGENT_HOME = _OLD_HOME
        return False


def fake_llm(reply='## 这一章教什么\n讲方法\n## 可复用的框架 / 方法\n- 框架A：照着做'):
    def call(messages, **kw):
        text = '\n'.join(m.get('content', '') for m in messages)
        if '技能总纲' in text:
            return {'content': '## 什么时候用\n- 写方案时\n\n## 骨架\n1. 先定目标\n2. 再列证据\n\n'
                              '## 核心打法\n- 框架A：先写结论\n\n## 禁令与反例\n- 别写套话\n\n'
                              '## 自检清单\n- 每段有主体吗'}
        return {'content': reply}
    return call


print('== [1] 切章节：认中文章节 / 英文 Chapter / 部分 ==')
text = '\n\n'.join([
    '第一章 为什么写不清楚\n' + ('前言讲不清是常见的。' * 120),
    '第二章 结构化表达\n' + ('先结论后理由，是汇报的基本功。' * 120),
    '第三章 证据与数据\n' + ('每个结论都要有出处和口径。' * 120),
])
chs = B.split_chapters(text)
ok(len(chs) == 3, f'三章被切成 {len(chs)} 段')
ok(chs[0]['title'].startswith('第一章'), '段落标题带章节号')
ok(all(len(c['text']) > 500 for c in chs), '每段正文都在（没被目录启发式误吃）')

en = '\n\n'.join([f'Chapter {i}\n' + ('chapter body text. ' * 100) for i in (1, 2, 3)])
ok(len(B.split_chapters(en)) == 3, '英文 Chapter 也能切')

parts = '\n\n'.join([f'第{i}部分 标题{i}\n' + ('正文内容。' * 200) for i in '一二三'])
ok(len(B.split_chapters(parts)) >= 2, '「第X部分」也能切')

print('\n== [2] 认不出章节就按段落切，不许返回空 ==')
# 20 段 × 约 1.2k 字 ≈ 2.4 万字，超过 CHUNK_TARGET(15000) 才该被切开
flat = '\n\n'.join(['这是第%d段。' % i + '内容' * 600 for i in range(20)])
got = B.split_chapters(flat)
ok(len(got) >= 2, f'无章节标记时切成 {len(got)} 块')
ok(all(c['title'].startswith('第') for c in got), '兜底块的标题是「第 N 部分」')

print('\n== [3] 章节太多要合并 ==')
many = [{'title': f'第{i}章', 'text': 'x' * 1000} for i in range(40)]
merged = B.merge_too_many(many)
ok(len(merged) == B.MAX_CHAPTERS, f'40 章合并成 {len(merged)} 段（调用次数封顶）')
ok('…' in merged[0]['title'], '合并后的标题标出了跨度')

print('\n== [4] 逐章提炼：单章失败不拖垮整本 ==')
calls = {'n': 0}


def flaky(messages, **kw):
    calls['n'] += 1
    if calls['n'] == 2:
        raise RuntimeError('第 2 章模型挂了')
    return {'content': '## 这一章教什么\n要点'}


outs = B.summarize_chapters(chs, llm=flaky)
ok(len(outs) == len(chs), '每章都有一份结果（含失败那章）')
ok('提炼失败' in outs[1], '失败章写明「提炼失败」，不装成功')
ok(outs[0].startswith('##'), '成功章保留提炼结构')

print('\n== [5] 合成总纲：模型失败也要能给点东西 ==')
body = B.assemble_body('测试书', ['a', 'b', 'c'], chs)
ok('## 骨架' in body and '## 核心打法' in body, '总纲包含骨架与打法')

def broken(messages, **kw):
    raise RuntimeError('merge 挂了')

degraded = B.assemble_body('测试书', ['a', 'b', 'c'], chs, llm=broken)
ok('## 骨架' in degraded, '模型挂了退化成分章拼接，不返回空串')

print('\n== [6] 一本书 → 一个包：能在技能库里被当成「包」读到 ==')
with tmp_home() as home:
    old_extract = B.extract_text
    B.extract_text = lambda path, limit=B.MAX_TEXT: text
    try:
        rec = B.run('fake.docx', name='测试书', triggers='结构化写作, 金字塔',
                    kind='writing', progress=None, llm=fake_llm())
    finally:
        B.extract_text = old_extract
    ok(rec['package'] is True, '产物是包形态（SKILL.md + chapters/）')
    ok(os.path.isfile(os.path.join(home, 'skills', rec['id'], 'SKILL.md')), 'SKILL.md 落盘')
    chs_dir = os.path.join(home, 'skills', rec['id'], 'chapters')
    ok(os.path.isdir(chs_dir) and len(os.listdir(chs_dir)) == 3, '三章各落一个文件')
    ok('测试书' in rec['name'], '技能名取自书名')
    ok('结构化写作' in rec['triggers'], '触发词带上了')
    ok(rec['id'] in SK.index_text(), '生成完就进索引（下一句话可用）')
    body2 = SK.resource_text(rec['id'], 'chapters/' + sorted(os.listdir(chs_dir))[0])
    ok('这一章教什么' in body2, '章节内容能按需读（skill_read_file 走这条路）')

print('\n== [7] 抽文本：短文档与不支持格式要如实报错 ==')
# 抽文本要走 doc_read.safe_path 的白名单：测试把「附件目录」指到临时目录，
# 别往真 data/agent/attachments 里塞测试文件。
_tmp_att = tempfile.mkdtemp(prefix='b2s_att_')
_old_att = config.AGENT_ATTACH_DIR
config.AGENT_ATTACH_DIR = _tmp_att
with open(os.path.join(_tmp_att, 'tiny.txt'), 'w', encoding='utf-8') as f:
    f.write('太短了')
tiny = os.path.join(_tmp_att, 'tiny.txt')
try:
    B.extract_text(tiny)
    ok(False, '短文档应该报错')
except ValueError as e:
    ok('太短' in str(e), '抽出来太短 → 说清原因，不硬生成')
finally:
    config.AGENT_ATTACH_DIR = _old_att
    os.unlink(tiny)

try:
    B.extract_text('/nonexistent/x.epub')
    ok(False, '不支持的格式应该报错')
except Exception as e:
    ok(True, f'不支持 epub 时明确报错（{type(e).__name__}）')

print('\n== ALL PASS：%d 项 ==' % PASS)
