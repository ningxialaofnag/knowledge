#!/usr/bin/env python3
"""tests/test_doc_write_clean.py — 短稿链路的排版干净度（Q-47/Q-48/Q-49）。

这三个毛病是 2026-12-06 在一份真实生成的《关于做好当前重点工作的通知》里
亲眼看到的，不是猜的：

  Q-47 目录里冒出「表1 重点任务清单要素」——模型把表题当章节标题传进来，
       于是目录多一行、正文表题重复一遍；
  Q-48 目录里还有「通知正文」这种伪标题，正常公文目录里不会出现；
  Q-49 封面文号印两遍——模型把文号又塞进 subtitle，而 profile 又补了一次 doc_no。

守的是「打开文件一眼看着像人做的」这件事，分数再高也替代不了。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import docx  # noqa: E402

from tools.doc_write import _normalize_sections, doc_write  # noqa: E402

FAILED = []


def ok(name, cond, detail=''):
    if cond:
        print(f'✓ {name}')
    else:
        FAILED.append(f'{name} {detail}')
        print(f'✗ {name} {detail}')


def eq(name, got, want):
    ok(name, got == want, f'期望 {want!r} 实际 {got!r}')


def _texts(path):
    d = docx.Document(path)
    return [p.text.strip() for p in d.paragraphs if p.text.strip()]


def _path(out):
    return [ln.split('：', 1)[1] for ln in out.splitlines()
            if ln.startswith('已生成 Word 文档')][0].strip()


# --- 1. 表题不当标题 -------------------------------------------------------
print('\n== 表题不当标题 ==')
secs = _normalize_sections([
    {'heading': '一、报送任务清单', 'paragraphs': ['各部门梳理重点任务。']},
    {'heading': '表1 重点任务清单要素',
     'table': {'columns': ['要素', '说明'], 'rows': [['任务事项', '一句话写清']]}},
])
eq('表号章节的 heading 被清掉', secs[1]['heading'], '')
eq('表题落到 table.caption', secs[1]['table']['caption'], '表1 重点任务清单要素')
ok('第一段正常保留', secs[0]['heading'] == '一、报送任务清单', str(secs[0]))

secs2 = _normalize_sections([
    {'heading': '图 2 系统架构', 'image': {'path': '/tmp/x.png'}}])
eq('图号章节也清掉 heading', secs2[0]['heading'], '')

# 已有 caption 的不覆盖
secs3 = _normalize_sections([
    {'heading': '表2 评分标准', 'table': {'columns': ['项'], 'rows': [['a']],
                                        'caption': '评分标准表'}}])
eq('已有表题不被覆盖', secs3[0]['table']['caption'], '评分标准表')


# --- 2. 伪标题不进目录 -----------------------------------------------------
print('\n== 伪标题 ==')
secs4 = _normalize_sections([
    {'heading': '通知正文', 'paragraphs': ['正文第一段。']},
    {'heading': '文件正文', 'paragraphs': ['第二段。']},
    {'heading': '一、总体要求', 'paragraphs': ['要求。']},
])
eq('「通知正文」不进目录', secs4[0]['heading'], '')
eq('「文件正文」不进目录', secs4[1]['heading'], '')
eq('真标题保留', secs4[2]['heading'], '一、总体要求')


# --- 3. 真文件校验：表题只出现一次 -----------------------------------------
print('\n== 生成文件校验 ==')
out = doc_write('关于做好当前重点工作的通知',
                [{'heading': '通知正文',
                  'paragraphs': ['公司各部门：现将有关事项通知如下。']},
                 {'heading': '一、报送任务清单',
                  'paragraphs': ['各部门梳理本季度重点任务。', '表1 重点任务清单要素'],
                  'table': {'columns': ['要素', '说明'],
                            'rows': [['任务事项', '一句话']],
                            'caption': '表1 重点任务清单要素'}},
                 {'heading': '二、报送时限', 'paragraphs': ['5 个工作日内报送。']}],
                doc_no='测试字〔2026〕12号', cover=True)
path = _path(out)
texts = _texts(path)
eq('表题只出现一次', texts.count('表1 重点任务清单要素'), 1)
ok('目录里没有表题', not any(t.startswith('表1') for t in texts[:8]), str(texts[:8]))
ok('目录里没有「通知正文」', '通知正文' not in texts[:8], str(texts[:8]))
ok('真章节都在', '一、报送任务清单' in texts and '二、报送时限' in texts)

# 文号只印一次
eq('文号只印一次', texts.count('测试字〔2026〕12号'), 1)

# subtitle 与 doc_no 相同时不是两行
out2 = doc_write('通知标题', [{'heading': '一、事项', 'paragraphs': ['内容。']}],
                 subtitle='测试字〔2026〕12号', doc_no='测试字〔2026〕12号')
path2 = _path(out2)
t2 = _texts(path2)
eq('副标题与文号重复时只留一处', t2.count('测试字〔2026〕12号'), 1)

# 正常副标题不被误删
out3 = doc_write('方案标题', [{'heading': '一、事项', 'paragraphs': ['内容。']}],
                 subtitle='（送审稿）', doc_no='测试字〔2026〕12号')
t3 = _texts(_path(out3))
ok('正常副标题保留', '（送审稿）' in t3, str(t3[:6]))

# --- 4. 落款/日期占位（Q-51） ----------------------------------------------
print('\n== 落款占位 ==')
from tools.doc_check import check_signoff, Issue  # noqa: E402


def _codes(text):
    iss = []
    check_signoff([{'i': 0, 'text': text}], iss)
    return [i.code for i in iss]


eq('括号里写「发文单位名称」要提示', _codes('（发文单位名称）'), ['signoff_placeholder'])
eq('空白成文日期要提示', _codes('年　　月　　日'), ['date_blank'])
eq('××公司要提示', _codes('××公司'), ['signoff_placeholder'])
eq('某某公司要提示', _codes('某某公司'), ['signoff_placeholder'])
eq('真的日期不误报', _codes('2026年12月6日'), [])
eq('「公司各部门：」不误报', _codes('公司各部门：'), [])
eq('正常落款不误报', _codes('国电电力发展股份有限公司'), [])

# --- 5. 占位符的真实写法（Q-55） -------------------------------------------
# 2026-12-06 实测：模型不会只写「××公司」，而是「××公司设备管理部」；
# 成文日期写「2026年12月×日」；文号写「××设备〔2026〕××号」。
# 三种都被旧正则漏掉，一份通知三处占位符照样 98 分「全部正常」。
print('\n== 占位符的真实写法 ==')
eq('××公司+部门名要提示', _codes('××公司设备管理部'), ['signoff_placeholder'])
eq('×××电力有限公司要提示', _codes('×××电力有限公司'), ['signoff_placeholder'])
eq('XX集团要提示', _codes('XX集团'), ['signoff_placeholder'])
eq('下划线占位要提示', _codes('＿＿公司'), ['signoff_placeholder'])
eq('年份带占位要提示', _codes('2026年12月×日'), ['date_blank'])
eq('月份带占位要提示', _codes('2026年×月6日'), ['date_blank'])
eq('全占位日期要提示', _codes('××××年××月××日'), ['date_blank'])
eq('真日期不带占位不误报', _codes('2026年12月20日'), [])
eq('文号占位要提示', _codes('××设备〔2026〕××号'), ['docno_placeholder'])
eq('真文号不误报', _codes('设备〔2026〕15号'), [])
eq('尺寸里的乘号不误报', _codes('外形尺寸 600×800 毫米'), [])
eq('长句里的××××不误报', _codes('各所属单位要对照××××年下发的管理办法逐条自查'), [])
eq('省市级占位不算落款', _codes('××省××市供电公司'), ['signoff_placeholder'])

for p in (path, path2, _path(out3)):
    try:
        os.unlink(p)
    except OSError:
        pass

print()
if FAILED:
    print(f'FAILED {len(FAILED)}:')
    for f in FAILED:
        print('  -', f)
    sys.exit(1)
print('ALL PASS')
