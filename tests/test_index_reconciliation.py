#!/usr/bin/env python3
"""tests/test_index_reconciliation.py — B4 异常/索引对账回归。

钉住：
  1. /api/docs 的状态筛选与 /api/doc_inventory 同一状态（设置说异常 0，这里必须也是 0）；
  2. 文本类原文件（.md/.txt/.csv/.html）进入文档清单，但对话/素材库自己的标记页不混入；
  3. 一致性报告的 vector_only_docs/ missing_files 归零，索引来源数=统计接口；
  4. 纯文本扩展名判据与库归属一致（对话/素材的文本页不算私有文档）。

跑法：./venv/bin/python tests/test_index_reconciliation.py
"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import app as app_mod  # noqa: E402
import insights  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    c = app_mod.app.test_client()
    inv = insights.inventory(force=True)
    inv_json = c.get('/api/doc_inventory?page_size=1').get_json() or {}
    stats = c.get('/api/stats').get_json() or {}

    check('文本文件已进入文档清单',
          any(d['ext'] in ('md', 'txt', 'csv', 'html') for d in inv['docs']),
          str([d['ext'] for d in inv['docs'][:5]]))
    check('文档总数与状态 API 一致', inv['total'] == inv_json.get('total'),
          f"{inv['total']} vs {inv_json.get('total')}")
    check('文档总数与统计 API 一致', inv['total'] == stats.get('docs'),
          f"{inv['total']} vs {stats.get('docs')}")
    failed_inv = (inv.get('counts') or {}).get('failed', 0)
    for status in ('failed', 'completed', 'pending', 'processing'):
        d = c.get('/api/docs?status=%s&limit=1' % status).get_json() or {}
        want = (inv.get('counts') or {}).get(status, 0)
        check('/api/docs 状态筛选=%s 与 inventory 一致' % status,
              d.get('filtered') == want, f"{d.get('filtered')} vs {want}")
    check('设置/文档页异常计数一致', failed_inv == (inv_json.get('counts') or {}).get('failed', 0),
          f"{failed_inv} vs {inv_json.get('counts')}")

    # 文本扩展名判据
    check('私有文本文件算文档', insights.is_document_path('写作规范/写作技能-gongwen.md'))
    check('对话文本页不算私有文档', not insights.is_document_path('对话/2026-07-16'))
    check('素材文本页不算私有文档', not insights.is_document_path('素材与成稿/成稿/稿.md'))
    check('对话真实附件仍算文档',
          insights.is_document_path('对话/xiaomi/附件/知识中枢-产品介绍-v5.pdf'))

    import audit_consistency as ac
    rep = ac.report()
    rec = rep.get('reconcile') or {}
    check('向量库没有不在文档清单的来源', rec.get('vector_only_docs') == 0, str(rec))
    check('没有缺文件的向量来源', rec.get('missing_files') == 0, str(rec))
    check('图谱来源都能在向量库找到', rec.get('graph_only_sources') == 0, str(rec))
    check('一致性报告文档总数=统计口径', (rep.get('vector') or {}).get('docs') == stats.get('docs'),
          f"{rep.get('vector')} vs {stats.get('docs')}")
    check('一致性报告索引来源=统计口径',
          (rep.get('vector') or {}).get('index_sources') == stats.get('index_sources'),
          f"{rep.get('vector')} vs {stats.get('index_sources')}")

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
