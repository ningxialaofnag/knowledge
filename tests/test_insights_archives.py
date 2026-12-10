#!/usr/bin/env python3
"""tests/test_insights_archives.py — 回归：对话归档里的真附件也要能被判定为「已入库」。

背景（2026-12-10 实际事故）：`insights._docs_ingested()` 为了统计口径剔除了 `对话/` 前缀的
来源，但 `_scan_workdocs()` 会把 `sources/workdocs/对话/<app>/附件/*.pdf` 这类真文件也扫进
文档列表。两边口径不一致 → 这些附件明明在向量库里，状态却永远停在
「已抽取知识，待补向量索引」（processing），首页进度条卡在 99.82%，用户以为入库停了。

判定口径 = 库里有没有这份文件；统计口径 = 不算对话归档。
本测试用一份假的归档附件跑 inventory()，断言它算 completed。

用法：./venv/bin/python tests/test_insights_archives.py   （退出码 0 = 通过）
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import insights  # noqa: E402


def _fake_doc(path):
    return {'path': path, 'name': os.path.basename(path), 'ext': 'pdf', 'type': 'PDF',
            'domain': '对话', 'folder': os.path.dirname(path), 'size': 1024,
            'size_text': '1 KB', 'updated': '2026-12-10 12:00', 'mtime': 1765000000.0}


def main():
    archive = '对话/xiaomi/附件/知识中枢-产品介绍-v5.pdf'
    normal = '办公文件/方案.docx'

    # 1) 函数契约：统计口径剔除归档，判定口径包含归档
    import wiki_engine as wiki
    orig_sources = wiki.all_sources
    wiki.all_sources = lambda: [archive, normal]
    try:
        stat = insights._docs_ingested()
        judge = insights._docs_ingested(include_archives=True)
        assert archive not in stat, '统计口径不应包含对话归档'
        assert normal in stat, '统计口径应包含普通文档'
        assert archive in judge, '判定口径必须包含归档里的真附件（否则进度永远到不了 100%）'

        # 2) 端到端：inventory() 把它判成 completed
        orig_scan = insights._scan_workdocs
        orig_states = insights._load_states
        orig_kpages = insights.load_kpages
        insights._scan_workdocs = lambda: [_fake_doc(archive), _fake_doc(normal)]
        insights._load_states = lambda: ({archive}, set(), {}, {})   # 归档附件曾被列为 compiled
        insights.load_kpages = lambda force=False: []
        try:
            inv = insights.inventory(force=True)
        finally:
            insights._scan_workdocs = orig_scan
            insights._load_states = orig_states
            insights.load_kpages = orig_kpages
    finally:
        wiki.all_sources = orig_sources

    statuses = {d['path']: d['status'] for d in inv['docs']}
    assert statuses[archive] == 'completed', f'归档附件应判 completed，实际 {statuses[archive]}'
    assert statuses[normal] == 'completed', f'普通文档应判 completed，实际 {statuses[normal]}'
    assert inv['counts']['processing'] == 0, f"不应再有 processing：{inv['counts']}"
    assert inv['counts']['completed'] == inv['total'], f"应全部完成：{inv['counts']} total={inv['total']}"

    print(f"OK  total={inv['total']} completed={inv['counts']['completed']} "
          f"processing={inv['counts']['processing']} 归档附件={statuses[archive]}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
