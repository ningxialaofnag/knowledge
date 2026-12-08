#!/usr/bin/env python3
"""交付物「能打开」的回归测试：/api/out 在线预览 + 下载链接带 preview。

背景（用户原话 2026-12-08）：
    「他应该在对话框里把原文打出来……如果放在一个文件里边，那么这个文件要能打开啊，
      就是怎么打开，这是个问题。因为现在是远程嘛，不在同一个IP段打开这个文件是有困难的。」

所以这里钉死三件事：
  1. 四类交付物（docx/xlsx/md）都能转成一页 HTML，且**正文真的在里面**（不是空壳）；
  2. /api/out 只认运行记录里登记过的四个键，路径穿越/别的 key 一律拒绝；
  3. 每条交付物链接都同时给「看」（preview）和「下载」（url）。

跑法：./venv/bin/python tests/test_out_view.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import doc_preview as DP  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def _make_files(tmp):
    import docx
    d = docx.Document()
    d.add_heading('关于开展冬季设备安全检查的通知', level=1)
    d.add_paragraph('为防范低温雨雪天气导致的设备故障，决定开展专项检查。')
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text = '检查项'
    t.cell(0, 1).text = '负责部门'
    t.cell(1, 0).text = '变压器油位'
    t.cell(1, 1).text = '运维班'
    p_docx = os.path.join(tmp, '定稿.docx')
    d.save(p_docx)

    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = '核查表'
    ws.append(['原文片段', '规范原文', '不符合点', '修改建议'])
    ws.append(['应定期检查', 'GB/T 1.1—2020', '缺少周期', '补“每季度”'])
    p_xlsx = os.path.join(tmp, '合规差异核查表.xlsx')
    wb.save(p_xlsx)

    p_md = os.path.join(tmp, '素材索引清单.md')
    with open(p_md, 'w', encoding='utf-8') as f:
        f.write('# 本次素材索引清单\n\n- 内部私有库 3 条\n- 行业标准库 1 条\n\n'
                '| 来源 | 条数 |\n|---|---|\n| 私有库 | 3 |\n')
    return p_docx, p_xlsx, p_md


def t_render(tmp):
    p_docx, p_xlsx, p_md = _make_files(tmp)
    for path, want in ((p_docx, '冬季设备安全检查'),
                       (p_xlsx, 'GB/T 1.1'),
                       (p_md, '素材索引清单')):
        html, text = DP.render(path)
        check(f'render {os.path.basename(path)} 有正文',
              want in text and len(text) > 20, f'text={text[:60]!r}')
        check(f'render {os.path.basename(path)} 出 HTML', '<' in html and len(html) > 20, html[:80])
    # 预览页是自包含的：带 viewport（手机上不缩放）、标题、正文片段
    page = DP.paper('定稿.docx', html, '提示')
    check('预览页自带 viewport', 'width=device-width' in page)
    check('预览页带正文', '素材索引清单' in page)
    check('预览页无占位符残留', '__INNER__' not in page and '__TITLE__' not in page)


def t_api(tmp):
    """接口层：合法记录 200，非法参数 400，未登记文件 404。"""
    import app as A
    p_docx, p_xlsx, p_md = _make_files(tmp)
    run = '20261208_101010_abcdef'
    old_data = A.config.DATA_DIR
    A.config.DATA_DIR = tmp
    try:
        runs = os.path.join(tmp, 'writing_v2', 'runs')
        os.makedirs(runs, exist_ok=True)
        with open(os.path.join(runs, run + '.json'), 'w', encoding='utf-8') as f:
            json.dump({'outputs': {'docx': p_docx, 'audit_xlsx': p_xlsx,
                                   'pending_md': p_md}}, f)
        c = A.app.test_client()

        for key, want in (('docx', '冬季设备安全检查'), ('audit_xlsx', 'GB/T 1.1'),
                          ('pending_md', '素材索引清单')):
            r = c.get('/api/out?run=%s&f=%s' % (run, key))
            body = r.get_data(as_text=True)
            check(f'/api/out {key} 200 且能看到正文',
                  r.status_code == 200 and want in body, f'{r.status_code} {body[:80]}')
            check(f'/api/out {key} 是 html、不缓存',
                  r.mimetype == 'text/html' and 'no-store' in (r.headers.get('Cache-Control') or ''))

        r = c.get('/api/out?run=%s&f=docx&fmt=text' % run)
        check('/api/out fmt=text 给纯文本', r.status_code == 200
              and r.mimetype.startswith('text/plain') and '冬季设备安全检查' in r.get_data(as_text=True))

        check('/api/out 拒绝非法 run', c.get('/api/out?run=../../etc&f=docx').status_code == 400)
        check('/api/out 拒绝未登记 key', c.get('/api/out?run=%s&f=evil' % run).status_code == 400)
        check('/api/out 未知运行记录 404',
              c.get('/api/out?run=20260101_000000_aaaaaa&f=docx').status_code == 404)

        # 下载链接必须同时带 preview（「看」和「下」两个入口）
        links = A._dl_links({'run_id': run, 'outputs': {'docx': p_docx, 'audit_xlsx': p_xlsx,
                                                        'pending_md': p_md}})
        check('每条交付物都有 preview', all(x.get('preview') for x in links), str(links))
        check('每条交付物都有下载 url', all(x.get('url') for x in links), str(links))
        check('缺文件时不出链接', A._dl_links({'run_id': run, 'outputs': {}}) == [])
    finally:
        A.config.DATA_DIR = old_data


def t_writing_answer_body(tmp):
    """_writing_answer 必须把正文原样带回（前端靠它铺在对话框里）。"""
    import app as A
    rep = {'ok': True, 'run_id': '20261208_101010_abcdef', 'final_text': '第一段。\n第二段。',
           'spec': {'task_type': '派活', 'genre': '通知', 'audience': '全员'},
           'materials': {'total': 3, 'libs_used': ['内部私有库'], 'libs_disabled': [],
                         'conflicts': 0},
           'draft': {'chars': 10, 'unsupported': 0},
           'audit': {'score': 100, 'rows': 0, 'rows_preview': []},
           'revise': {'applied': 1, 'skipped': 0},
           'workflow': {'name': '通知工作流', 'final': {'verdict': 'pass'}, 'review_rounds': 1},
           'outputs': {'docx': '/vol2/@appdata/trim.knowledgehub/rag-stack/exports/x_定稿.docx'},
           'steps': [], 'evidence': {}}
    d = A._writing_answer(rep, '写个通知')
    check('正文随回答返回', d.get('body') == '第一段。\n第二段。', repr(d.get('body')))
    check('回答里不再印服务器绝对路径',
          '/vol2/' not in (d.get('answer') or ''), d.get('answer')[:120])


def main():
    tmp = tempfile.mkdtemp(prefix='out-view-')
    try:
        t_render(tmp)
        t_api(tmp)
        t_writing_answer_body(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('== FAIL: %d ==' % len(FAILS))
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
