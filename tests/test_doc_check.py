#!/usr/bin/env python3
"""tests/test_doc_check.py — 文档质检器的验收测试。

重点不是「能不能查出问题」，而是：
  1. 故意埋进去的毛病一个不漏；
  2. 干净的公文格式不能报假警（条款号后的空格、目录清单是真冤枉过的两处）。
第二类才是真麻烦——报了假问题，用户就不信这个检查了。
"""
from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from docx import Document          # noqa: E402

from tools.doc_check import check_document, format_report  # noqa: E402


def _build(path: str, paras: list[tuple[str, str]], tables: int = 0):
    doc = Document()
    for text, style in paras:
        doc.add_paragraph(text, style=style) if style else doc.add_paragraph(text)
    for _ in range(tables):
        doc.add_table(rows=2, cols=2)
    doc.save(path)
    return path


def _codes(res: dict) -> set[str]:
    return {i['code'] for i in res['issues']}


def test_detects_seeded_defects():
    """埋 7 类毛病，逐类必须命中。"""
    d = tempfile.mkdtemp()
    p = _build(os.path.join(d, 'bad.docx'), [
        ('第一章 总则', 'Heading 1'),
        ('第一条 为规范管理,制定本制度。', None),
        ('第二条 适用范围:公司各部门。', None),
        ('第四条 职责分工如下:综合部负责日常管理。', None),      # 跳号（三被吃掉）
        ('截止目前，公司共有会议室5间。', None),                  # 错字
        ('## 这是模型漏掉的 Markdown 标题', None),                # Markdown 残留
        ('第七条 会议室的（以下简称会议室使用应当遵守下列规定。', None),  # 括号不配对
        ('第七条 会议室的（以下简称会议室使用应当遵守下列规定。', None),  # 重复段
        ('第八条 使用人应当爱护设备，如有损坏照价赔偿，并在三个工作日内向综合管理部报告。', None),
        ('第八条 使用人应当爱护设备，如有损坏照价赔偿，并在三个工作日内向综合管理部报告。', None),
        ('第二章 附则', 'Heading 1'),
        ('第十条 本制度自发布之日起施行。', None),
    ])
    res = check_document(p, doc_type='zhidu')
    got = _codes(res)
    for code in ('punct_ascii', 'num_gap', 'typo', 'markdown_left',
                 'punct_unpaired', 'para_dup', 'no_table'):
        assert code in got, f'没查出 {code}；实际查出：{sorted(got)}\n' + format_report(res)
    assert res['score'] < 80, f'问题这么多还给了 {res["score"]} 分'


def test_clean_gongwen_no_false_alarm():
    """标准公文格式不能报假警：条款号后的空格、目录清单都合法。"""
    d = tempfile.mkdtemp()
    p = _build(os.path.join(d, 'good.docx'), [
        ('目  录', None),
        ('第一章 总则', None),
        ('第二章 附则', None),
        ('第一章 总则', 'Heading 1'),
        ('第一条 为规范公司会议室使用管理，提高使用效率，制定本制度。', None),
        ('第二条 本制度适用于公司本部各部门及全体在职员工。', None),
        ('第三条 会议室使用实行统一管理、归口调度的原则。', None),
        ('第二章 附则', 'Heading 1'),
        ('第四条 本制度由综合管理部负责解释，自发布之日起施行。', None),
    ], tables=1)
    res = check_document(p, doc_type='gongwen')
    assert res['score'] >= 95, format_report(res)
    assert 'extra_space' not in _codes(res), '把格式空格报成了多余空格'
    assert 'num_back' not in _codes(res), '把目录清单当成了正文编号'


def test_fix_repairs_safe_items():
    """修复只动标点/空格/错字，不该改内容和结构。"""
    d = tempfile.mkdtemp()
    p = _build(os.path.join(d, 'fixme.docx'), [
        ('第一章 总则', 'Heading 1'),
        ('第一条 为规范管理,制定本制度。', None),
        ('第二条 截止目前，公司共有会议室5间。', None),
        ('第三条 经费按１０００元标准执行。', None),
    ])
    res = check_document(p, doc_type='gongwen', fix=True)
    assert res['fixed_path'] and os.path.exists(res['fixed_path']), '没有产出修复文件'
    fixed = Document(res['fixed_path'])
    text = '\n'.join(x.text for x in fixed.paragraphs)
    assert '，制定本制度' in text, '半角逗号没改'
    assert '截至' in text and '截止目前' not in text, '错字没改'
    assert '1000元' in text, '全角数字没改'
    assert '第一条' in text and '第三条' in text, '条款内容被动了'

    # 复检：不可修的项（结构性）仍然保留，分数只升不降
    again = check_document(res['fixed_path'], doc_type='gongwen')
    assert again['score'] >= res['score']


def test_reports_are_actionable():
    """报告要带段落位置和改法，不能只说「有问题」。"""
    d = tempfile.mkdtemp()
    p = _build(os.path.join(d, 'x.docx'), [
        ('第一章 总则', 'Heading 1'),
        ('第一条 为规范管理,制定本制度。', None),
    ])
    res = check_document(p, doc_type='gongwen')
    issue = next(i for i in res['issues'] if i['code'] == 'punct_ascii')
    assert issue['para'] >= 0, '没给段落位置'
    assert issue['suggestion'], '没给修改建议'
    assert '质检结果' in format_report(res)


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print(f'ok  {name}')
    print('all passed')
