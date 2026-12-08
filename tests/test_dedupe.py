#!/usr/bin/env python3
"""tests/test_dedupe.py — 文档管理「查重」的取数与建议层。

用户口径（2026-12-06）：「查重你是查哪些重呢？应该是查当前目录下的重复。
查完了要给建议：哪份保留、哪份删，哪个是最新的、哪个是完整版；不是最大的就留，
要留最后那版。用户也可以自己选。」

这一组钉住五件事：
  1. 文件名归一：v1/v2、定稿/初稿、副本(1) 认成同一份；「正式职工名单」「讨论稿汇编」
     这类标题不能被当成版本标记；尾部日期不剥（周报/月报的日期是内容）。
  2. 完全相同（sha256）→ 一组、safe=True、恰好一个保留 + 其余建议删除。
  3. 多版本 → 保留「最后那版」（版本标记 > 修改时间 > 体积），safe=True。
  4. 同名但内容不同、又没有任何版本标记 → safe=False（交给人确认，默认不勾删除）。
  5. 范围：scope 只查该目录（含/不含子目录），且同一个文件不会同时出现在两个组里。

跑法：./venv/bin/python tests/test_dedupe.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import config          # noqa: E402
import docindex as di  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def touch(root, rel, data: bytes, mtime=None):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb') as f:
        f.write(data)
    if mtime:
        os.utime(p, (mtime, mtime))
    return rel.replace(os.sep, '/')


def main():
    print('\n[1] 文件名归一')
    cases = [
        ('报告v1.docx', '报告v2.docx', True),
        ('报告v2.docx', '报告定稿.docx', True),
        ('项目总结.docx', '项目总结（副本）.docx', True),
        ('项目总结.docx', '项目总结(2).docx', True),
        ('技术方案.pdf', '技术方案_最终版.pdf', True),
        # 这些是真标题，不能合并
        ('正式职工名单.docx', '正式职工名单v2.docx', None),   # 只验「正式」不被剥
        ('讨论稿汇编.docx', '讨论稿汇编v2.docx', None),
        ('20201130总结.docx', '20201130总结（修订版）.docx', True),
        ('周报20201130.docx', '周报20201207.docx', False),
        ('汇报（李巍总）.docx', '汇报（艳亮总）.docx', False),
    ]
    for a, b, same in cases:
        na, ra, ma = di._norm_name(a)
        nb, rb, mb = di._norm_name(b)
        if same is None:
            check(f'{a} 不把「正式/讨论稿」当版本词', ra == 0 and mb == '' and nb.endswith('v2') or
                  (ra == 0 and 'v2' in b), (na, ra, ma, nb, rb, mb))
        else:
            check(f'{a} vs {b} → {"同组" if same else "不同组"}', (na == nb) == same,
                  (na, ra, ma, nb, rb, mb))
    check('尾部日期不当版本标记', di._norm_name('周报20201130.docx')[0].endswith('20201130'))

    print('\n[2] 构造临时文档库')
    tmp = tempfile.mkdtemp(prefix='dedupe_')
    old_root = di.ROOT
    old_smap = di.status_map
    old_snap = dict(di._snap)
    try:
        di.ROOT = tmp
        now = time.time()
        # 完全相同（名字不同、内容一样）
        touch(tmp, '甲/合同正文.docx', b'A' * 500, now - 900)
        touch(tmp, '乙/合同正文-备份.docx', b'A' * 500, now - 500)
        # 多版本：v1 -> v2 -> 定稿（内容不同、越后越大）
        touch(tmp, '丙/年度报告v1.docx', b'B' * 300, now - 5000)
        touch(tmp, '丙/年度报告v2.docx', b'B' * 700, now - 3000)
        touch(tmp, '丙/年度报告定稿.docx', b'B' * 1200, now - 1000)
        # 同名但内容不同、无版本标记
        touch(tmp, '丁/情况说明.docx', b'C' * 400, now - 2000)
        touch(tmp, '戊/情况说明.docx', b'D' * 800, now - 1000)
        # 子目录版（范围测试用）
        touch(tmp, '己/子/资料.docx', b'E' * 300, now - 900)
        touch(tmp, '己/子/资料-副本.docx', b'E' * 300, now - 800)

        di._snap.update({'ts': 0.0, 'dirs': {}, 'files': {}, 'total': 0, 'size': 0})
        di._dupe_cache.clear()
        di.status_map = lambda force=False: {}

        print('\n[3] 完全相同')
        r = di.find_dupes(max_groups=50, refresh=True)
        ident = [g for g in r['groups'] if g['kind'] == 'identical']
        g = next((x for x in ident if '合同正文' in x['keep']), None)
        check('找到内容相同的组', g is not None, [x['title'] for x in ident])
        if g:
            check('组内 2 份', len(g['members']) == 2, len(g['members']))
            check('建议删 1 份', len(g['remove']) == 1, g['remove'])
            check('标记为安全', g['safe'] is True)
            check('保留理由非空', bool(g['keep_reasons']), g['keep_reasons'])
            check('保留的是修改更晚的那份', '合同正文-备份' in g['keep'], g['keep'])

        print('\n[4] 多版本 → 留最后那版')
        v = next((x for x in r['groups'] if any('年度报告' in m['name'] for m in x['members'])
                  and x['kind'] == 'version'), None)
        check('找到版本组', v is not None, [x['title'] for x in r['groups']])
        if v:
            check('组内 3 个版本', len(v['members']) == 3, [m['name'] for m in v['members']])
            check('保留「定稿」', '定稿' in v['keep'], v['keep'])
            check('版本组标为安全', v['safe'] is True)
            rem = [m['name'] for m in v['members'] if m['path'] in v['remove']]
            check('建议删 v1/v2', sorted(rem) == ['年度报告v1.docx', '年度报告v2.docx'], rem)
            why = {x['path']: x['reason'] for x in v['reasons']}
            check('删的理由提到版本更早',
                  all('版本更早' in t for t in why.values()), why)
            check('保留理由提到标了定稿', '定稿' in v['keep_reasons'], v['keep_reasons'])

        print('\n[5] 同名不同内容 → 需人工确认')
        u = next((x for x in r['groups'] if any(m['name'] == '情况说明.docx'
                                                for m in x['members'])), None)
        check('找到同名组', u is not None, [x['title'] for x in r['groups']])
        if u:
            check('标为需确认（safe=False）', u['safe'] is False)
            check('两个都列出来', len(u['members']) == 2, len(u['members']))

        print('\n[6] 同一个文件不会同时出现在两个组里')
        seen = {}
        dup = []
        for g in r['groups']:
            for m in g['members']:
                if m['path'] in seen:
                    dup.append(m['path'])
                seen[m['path']] = g['kind']
        check('没有跨组重复的路径', dup == [], dup)

        print('\n[7] 范围：当前目录（含/不含子目录）')
        r1 = di.find_dupes(max_groups=50, scope='己', deep=True)
        check('含子目录能查到', r1['group_total'] >= 1, r1['group_total'])
        check('统计只算本目录', r1['scan']['files'] == 2, r1['scan'])
        r2 = di.find_dupes(max_groups=50, scope='己/子', deep=True)
        check('指定子目录也能查到', r2['group_total'] >= 1, r2['group_total'])
        r3 = di.find_dupes(max_groups=50, scope='丙', deep=False)
        check('只看本层也算得到', r3['group_total'] >= 1, r3['group_total'])
        r4 = di.find_dupes(max_groups=50, scope='甲', deep=True)
        check('单个目录里没有重复时返回空', r4['group_total'] == 0, r4['group_total'])

        print('\n[8] 接口层')
        import app as app_mod
        c = app_mod.app.test_client()
        resp = c.get('/api/fs/dupes?path=&deep=1')
        body = resp.get_json() or {}
        check('/api/fs/dupes 200', resp.status_code == 200, resp.status_code)
        check('返回 ok + groups', body.get('ok') is True and isinstance(body.get('groups'), list),
              str(body)[:120])
        check('带 scope/deep/remove_total 字段',
              'scope' in body and 'deep' in body and 'remove_total' in body,
              list(body.keys())[:12])
        resp = c.get('/api/fs/dupes?path=%E4%B8%99&deep=0')
        body = resp.get_json() or {}
        check('带 path 参数按目录查', body.get('ok') and body.get('deep') is False,
              (body.get('scope'), body.get('deep')))
    finally:
        di.ROOT = old_root
        di.status_map = old_smap
        di._snap.clear()
        di._snap.update(old_snap)
        di._dupe_cache.clear()
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
