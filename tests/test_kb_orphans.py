#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_kb_orphans.py — 盘上文件删了，库里引用必须跟着清

钉住五件事（都在临时目录里跑，不碰真实知识库）：
    1. 向量库里 source 不在盘上 → 删这些行，盘上还在的一行不动
    2. 知识页原文路径没了、但同名文件还在别处 → **重指向**，别把知识页白删
    3. 知识页原文连同名文件都没有了 → 整页删掉
    4. 图谱里找不到同名文件的来源节点连边一起删，能对上的留着
    5. 夜间台账存的是绝对路径：应用搬家后的旧前缀要重写；按同名改指；
       确实没了才丢——不能把「编译过」的台账整批丢掉导致全部重编

跑法：./venv/bin/python tests/test_kb_orphans.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault('HF_HUB_OFFLINE', '1')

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


class FakeTable:
    """只认 clean() 用到的那几个动作：count_rows / delete('source IN (...)')。"""

    def __init__(self, sources):
        self.sources = list(sources)
        self.deleted = []

    def count_rows(self):
        return len(self.sources)

    def delete(self, pred):
        assert 'source IN (' in pred, pred
        body = pred.split('source IN (', 1)[1].rsplit(')', 1)[0]
        names = [x.strip().strip("'").replace("''", "'") for x in body.split(',') if x.strip()]
        self.deleted.extend(names)
        self.sources = [s for s in self.sources if s not in names]


def build_fixture(tmp):
    src = os.path.join(tmp, 'sources')
    wd = os.path.join(src, 'workdocs')
    os.makedirs(os.path.join(wd, '项目A'), exist_ok=True)
    os.makedirs(os.path.join(src, '2026-12'), exist_ok=True)
    open(os.path.join(wd, '项目A', '留着.docx'), 'w').write('x')
    # 去重后留下的那一份在别的目录，名字一样、路径不同
    open(os.path.join(src, '2026-12', '同名.docx'), 'w').write('x')

    data = os.path.join(tmp, 'data')
    os.makedirs(os.path.join(data, 'knowledge_pages'), exist_ok=True)
    kp = os.path.join(data, 'knowledge_pages')

    def page(pid, source):
        json.dump({'id': pid, 'source': source, 'source_name': os.path.basename(source)},
                  open(os.path.join(kp, pid + '.json'), 'w'), ensure_ascii=False)

    page('p_ok', '项目A/留着.docx')
    page('p_move', '项目A/同名.docx')                # 路径没了，同名文件在 2026-12
    page('p_gone', '项目A/彻底没了.docx')

    json.dump({'nodes': {
        'src:ok': {'id': 'src:ok', 'type': 'source', 'label': '留着.docx'},
        'src:bad': {'id': 'src:bad', 'type': 'source', 'label': '彻底没了.docx'},
        'ent:x': {'id': 'ent:x', 'type': 'entity', 'label': '某公司'},
    }, 'edges': [
        {'from': 'src:ok', 'to': 'ent:x', 'type': 'mentions'},
        {'from': 'src:bad', 'to': 'ent:x', 'type': 'mentions'},
    ]}, open(os.path.join(data, 'graph.json'), 'w'), ensure_ascii=False)

    old = os.path.join('/vol2/@appdata/trim.openclaw/rag-stack', 'sources', 'workdocs', '项目A')
    json.dump({'compiled': [
        os.path.join(old, '留着.docx'),            # 旧前缀 → 重写后存在
        os.path.join(old, '同名.docx'),             # 旧前缀 → 重写后不存在，同名在 2026-12
        os.path.join(old, '彻底没了.docx'),         # 旧前缀 → 重写后也没有 → 丢
        os.path.join(wd, '项目A', '留着.docx'),     # 本来就是新路径
    ], 'failed': []}, open(os.path.join(data, 'night_state.json'), 'w'), ensure_ascii=False)
    return src, wd, data


def main():
    import kb_orphans as ko

    tmp = tempfile.mkdtemp(prefix='kborph-')
    try:
        src, wd, data = build_fixture(tmp)
        ko.SRC_ROOTS = (src, wd, src)
        ko.HERE = tmp
        ko.config.SOURCES_DIR = src
        ko.config.WORKDOCS_DIR = wd
        ko.config.INBOX_DIR = os.path.join(tmp, 'inbox')
        ko.config.DATA_DIR = data
        ko.config.KPAGE_DIR = os.path.join(data, 'knowledge_pages')

        tbl = FakeTable(['项目A/留着.docx', '项目A/彻底没了.docx'])
        ko.vec_sources = lambda: (tbl, list(tbl.sources))

        d = ko.report()
        check('报告：向量库幽灵 1 个', d['vec_ghosts'] == 1, d['vec_ghosts'])
        check('报告：知识页幽灵 2 个', d['kpage_ghosts'] == 2, d['kpage_ghosts'])
        check('报告：图谱幽灵 1 个', d['graph_ghosts'] == 1, d['graph_ghosts'])
        check('报告：悬空边 1 条', d['graph_dangling_edges'] == 1, d['graph_dangling_edges'])

        ko.wiki_engine = type('W', (), {'bump_version': staticmethod(lambda: None)})
        out = ko.clean(rebuild_bm25=False)
        check('向量库删掉 1 行', out['vec_chunks'] == 1, out)
        check('盘上还在的那份没被删', '项目A/留着.docx' in tbl.sources, tbl.sources)

        kp = os.path.join(data, 'knowledge_pages')
        check('同名可救的知识页还在', os.path.exists(os.path.join(kp, 'p_move.json')))
        moved = json.load(open(os.path.join(kp, 'p_move.json'), encoding='utf-8'))
        check('知识页 source 改指到同名文件', moved['source'].endswith('2026-12/同名.docx'),
              moved['source'])
        check('同名也没有的知识页被删', not os.path.exists(os.path.join(kp, 'p_gone.json')))
        check('原文还在的知识页不动', os.path.exists(os.path.join(kp, 'p_ok.json')))

        g = json.load(open(os.path.join(data, 'graph.json'), encoding='utf-8'))
        check('图谱删掉悬空来源节点', 'src:bad' not in g['nodes'])
        check('图谱留着有效节点', 'src:ok' in g['nodes'] and 'ent:x' in g['nodes'])
        check('连着的边一起删', len(g['edges']) == 1 and g['edges'][0]['from'] == 'src:ok',
              g['edges'])

        ns = json.load(open(os.path.join(data, 'night_state.json'), encoding='utf-8'))
        check('台账重写旧前缀', os.path.join(wd, '项目A', '留着.docx') in ns['compiled'],
              ns['compiled'])
        check('台账按同名改指', any(p.endswith('2026-12/同名.docx') for p in ns['compiled']),
              ns['compiled'])
        check('确实没了的才丢', not any('彻底没了' in p for p in ns['compiled']), ns['compiled'])
        check('台账不留旧前缀', not any('trim.openclaw' in p for p in ns['compiled']),
              ns['compiled'])
        check('重跑一次没有可删的', ko.report()['vec_ghosts'] == 0
              and ko.report()['graph_ghosts'] == 0)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f'\n通过 {OK} / 失败 {FAIL}')
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
