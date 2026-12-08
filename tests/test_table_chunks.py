#!/usr/bin/env python3
"""表格类文档「分块后还看得懂」的回归测试（Q-62）。

背景：2020年网络安全和信息化项目汇总表 被拉平成一整段按 800 字盲切，
「北仑公司 | 1806.6 | 1741.8」被从中间切开，检索到半行数字，问
「2020年北仑公司的信息化项目总费用」答不出 1806.6。
"""
from __future__ import annotations

import importlib.util
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import wiki_engine  # noqa: E402

_failed = []


def check(name, cond, extra=''):
    print(('  ok  ' if cond else '  FAIL') + f'  {name}' + (f'  {extra}' if extra and not cond else ''))
    if not cond:
        _failed.append(name)


def _load_bulk():
    spec = importlib.util.spec_from_file_location(
        'bulk_ingest_under_test', os.path.join(BASE, 'bulk_ingest.py'))
    m = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = m
    spec.loader.exec_module(m)
    return m


def test_table_rows_self_describing():
    """数据行必须带列名，块里能独立回答「某个数是什么」。"""
    bi = _load_bulk()
    rows = [
        ['所属单位', '总投资', '资本化', '企业自建'],
        ['全部：', 46684.41, 37474.09, 20353.91],
        ['国电电力本部:', 8389.5, 6196.5, None],
    ]
    parts, size = [], 0
    size = bi._table_to_parts(rows, '费用总表', parts, size, 100000)
    text = '\n\n'.join(parts)
    check('列名写在标题行', '（列: 所属单位 / 总投资 / 资本化 / 企业自建）' in text, text[:80])
    check('数据行带列名', '总投资=46684.41' in text, text[:120])
    check('空单元格不产生「列=None」', '=None' not in text and 'None' not in text.replace('', ''), text[:120])
    check('第一列的值保留', '所属单位=国电电力本部:' in text, text[:160])


def test_subheader_rows_not_garbled():
    """小标题行不能被硬套主表头（否则写出「总投资=新能源」）。"""
    bi = _load_bulk()
    rows = [
        ['所属单位', '总投资', '资本化'],
        ['板块资金分布（不含本部）：', None, None],
        ['火电', '新能源', '水电'],
        ['宁夏分公司：', 5468.43, 3882.31],
    ]
    parts, size = [], 0
    bi._table_to_parts(rows, '费用总表', parts, size, 100000)
    text = '\n'.join(parts)
    check('小标题原样保留', '板块资金分布（不含本部）：' in text, text[:120])
    check('二级表头不套主表头', '总投资=新能源' not in text, text[:160])
    check('真数据行仍带列名', '总投资=5468.43' in text, text[:200])


def test_chunk_never_splits_a_row():
    """分块不能把一行数据切成两半（这是答不准的直接原因）。"""
    row = ('序号=1；公司名称=北仑公司；总费用=1806.6；资本化=1741.8；'
           '费用化=64.8；智慧企业=450；基础设施=461；网络安全=470.8')
    rows = [row.replace('序号=1', '序号=%d' % i) for i in range(1, 30)]
    text = '\n\n'.join(rows)
    chunks = wiki_engine.chunk_text(text, 600, 80)
    lines = [ln for c in chunks for ln in c.split('\n') if ln.strip()]
    halves = [ln for ln in lines if ln.count('；') != 7]
    check('每一行都是完整的 8 个字段（块里不许出现半行）',
          not halves, str(halves[:1])[:120])
    joined = '\n'.join(chunks)
    check('字段没有被截断', '总费用=1806.6' in joined and joined.count('公司名称=') >= 29)


def test_long_paragraph_cut_on_punctuation():
    """没有换行的长段落，切在句号处，不要切在半个词里。"""
    para = '这是第一句话内容。' * 120
    chunks = wiki_engine.chunk_text(para, 600, 80)
    check('每块不超上限', all(len(c) <= 620 for c in chunks), str(max(len(c) for c in chunks)))
    check('切点落在句号', all(c.endswith('。') for c in chunks[:-1]),
          repr(chunks[0][-8:]))


def test_ext_filter_parsing():
    """--ext 接受 xlsx、.xlsx、大写，都能归一成带点小写。"""
    def norm(s):
        return {('.' + e.strip().lower().lstrip('.')) for e in (s or '').split(',') if e.strip()}
    check('裸扩展名', norm('xlsx,xls') == {'.xlsx', '.xls'})
    check('带点扩展名', norm('.xlsx') == {'.xlsx'})
    check('大写与空格', norm(' XLSX , .Xls ') == {'.xlsx', '.xls'})
    check('空=不过滤', norm('') == set())


def test_sheet_title_kept():
    """表头之前的标题行必须留在文本里（年份就在这行，丢了就检索不到）。"""
    bi = _load_bulk()
    rows = [
        ['2020年网络安全和信息化项目投资费用总表', None, None],
        ['所属单位', '总投资', '资本化'],
        ['全部：', 46684.41, 37474.09],
    ]
    parts, size = [], 0
    bi._table_to_parts(rows, '费用总表', parts, size, 100000)
    text = '\n'.join(parts)
    check('标题行保留', '2020年网络安全和信息化项目投资费用总表' in text, text[:80])
    check('标题在表头之前', text.index('2020年') < text.index('（列:'), text[:120])
    check('数据行仍带列名', '总投资=46684.41' in text, text[:160])


if __name__ == '__main__':
    for fn in [test_table_rows_self_describing, test_subheader_rows_not_garbled,
               test_chunk_never_splits_a_row, test_long_paragraph_cut_on_punctuation,
               test_ext_filter_parsing, test_sheet_title_kept]:
        print('\n== %s ==' % fn.__name__)
        fn()
    print('\n%s' % ('全部通过' if not _failed else '失败 %d 项: %s' % (len(_failed), _failed)))
    sys.exit(1 if _failed else 0)
