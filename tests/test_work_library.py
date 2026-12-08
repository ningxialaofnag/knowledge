#!/usr/bin/env python3
"""tests/test_work_library.py — 「素材与成稿」库：自成一类 + 强关联。

用户口径（2026-12-06 夜）：「希望他进到知识库里边自成一类，这样可以检索，
知识会越积越多；最后生成的文档要和这些资料建立一个强的关联关系，
存到文档里边，可以查询、可以找出来。」

这一组钉住五件事：
  1. 材料进库：上传的材料生成「素材」条目 + 知识页，落在「素材与成稿/素材/」
  2. 成稿进库：生成的稿子生成「成稿」条目，落在「素材与成稿/成稿/」
  3. 强关联：成稿页面能列出依据的材料，材料页面能列出被用于哪些成稿
  4. 一次写作 = 一个 work_id：同一会话的材料与成稿归到同一个 work
  5. 不污染正式库：素材来源带前缀，私有库统计会把它刨掉

跑法：./venv/bin/python tests/test_work_library.py
（设 WORKLIB_DISABLE=1 只测记录与关联，不做向量化，避免写真实知识库）
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.chdir(BASE)
os.environ['WORKLIB_DISABLE'] = '1'          # 关键：测试不写真实向量库

import config                       # noqa: E402
import work_library as WL           # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    tmp = tempfile.mkdtemp(prefix='wl_')
    old = {'DATA_DIR': config.DATA_DIR, 'WORKDOCS_DIR': config.WORKDOCS_DIR,
           'KPAGE_DIR': config.KPAGE_DIR}
    config.DATA_DIR = tmp
    config.WORKDOCS_DIR = os.path.join(tmp, 'workdocs')
    config.KPAGE_DIR = os.path.join(tmp, 'kpages')
    os.makedirs(config.WORKDOCS_DIR, exist_ok=True)
    os.makedirs(config.KPAGE_DIR, exist_ok=True)
    WL.DIR = os.path.join(tmp, 'worklib')
    WL.INDEX = os.path.join(WL.DIR, 'index.json')
    print('\n[0] 环境')
    check('测试期关闭向量化（不污染真实库）', WL.enabled() is False)

    print('\n[1] 材料进库')
    sid = 'sess_lib'
    wid = WL.work_id_of(sid, True, '机房扩容纪要')
    check('会话生成 work_id', bool(wid) and wid.startswith('w'), wid)
    check('同一会话复用同一 work_id', WL.work_id_of(sid) == wid)
    m = WL.add_material('机房扩容会议记录', '议定：2027年3月31日前完成扩容，预算860万元。'
                        '信息中心负责方案设计，2027年1月31日前完成。', work_id=wid, sid=sid)
    check('材料条目有 id', bool(m.get('id')), m)
    check('材料来源带库前缀', str(m.get('source', '')).startswith(WL.SRC_MAT), m.get('source'))
    check('材料正文落盘', os.path.isfile(os.path.join(config.WORKDOCS_DIR, m['source'])))
    kp = json.load(open(os.path.join(config.KPAGE_DIR, m['kpage'] + '.json'), encoding='utf-8'))
    check('生成知识页且归类到素材与成稿', kp['category'] == WL.LIB, kp.get('category'))
    check('知识页标记为素材', kp.get('kind') == 'material' and '素材' in kp.get('tags'), kp.get('tags'))
    check('知识页挂上了 work_id', kp.get('work_id') == wid)

    print('\n[2] 成稿进库并强关联')
    out = WL.add_output('机房扩容专题会议纪要_定稿',
                        '【小节】会议基本情况\n2026年12月4日召开扩容专题会。\n'
                        '【小节】议定事项\n2027年3月31日前完成扩容，预算860万元。',
                        work_id=wid, task='写一份机房扩容会议纪要', run_id='run_x',
                        material_names=['机房扩容会议记录'])
    check('成稿来源在成稿目录', str(out.get('source', '')).startswith(WL.SRC_OUT), out.get('source'))
    check('成稿关联到 1 份材料', out.get('materials') == 1, out.get('materials'))
    okp = json.load(open(os.path.join(config.KPAGE_DIR, out['kpage'] + '.json'), encoding='utf-8'))
    rel = okp.get('related') or {}
    check('成稿页列出依据的材料', len(rel.get('materials') or []) == 1
          and rel['materials'][0]['title'] == '机房扩容会议记录', rel)
    mkp = json.load(open(os.path.join(config.KPAGE_DIR, m['kpage'] + '.json'), encoding='utf-8'))
    mrel = mkp.get('related') or {}
    check('材料页反向列出成稿', len(mrel.get('outputs') or []) == 1
          and mrel['outputs'][0]['title'].startswith('机房扩容'), mrel)

    print('\n[3] 查询与统计')
    check('列表能按类型过滤（素材）',
          len(WLIBDOCS := WL.docs(kind='material')) == 1, len(WLIBDOCS))
    check('列表能按类型过滤（成稿）', len(WL.docs(kind='output')) == 1)
    st = WL.stats()
    check('统计口径正确', st['materials'] == 1 and st['outputs'] == 1
          and st['works'] == 1, st)
    check('按 id 取回条目', (WL.get(m['id']) or {}).get('title') == '机房扩容会议记录')
    w = WL.work(wid) or {}
    check('work 里记着材料与成稿', len(w.get('materials') or []) == 1
          and len(w.get('outputs') or []) == 1, w)

    print('\n[4] 同名材料不互相覆盖')
    m2 = WL.add_material('机房扩容会议记录', '另一份不同内容的记录：预算待定。', work_id=wid)
    check('同名的第二份材料单独成条', m2['id'] != m['id'])
    check('两条材料的来源路径不同', m2['source'] != m['source'])

    for k, v in old.items():
        setattr(config, k, v)
    shutil.rmtree(tmp, ignore_errors=True)
    print('\n%s' % ('全部通过' if not FAILS else '失败 %d 项: %s' % (len(FAILS), FAILS)))
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
