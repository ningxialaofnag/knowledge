#!/usr/bin/env python3
"""tests/test_dedup_plan.py — 源文件去重计划（dedup_plan.py）的安全边界。

这一组钉的是**真实踩出来过的四个坑**，不是想象的边界：

  1. 目录只比「直接子文件」时，一个只有 1 个直接文件、下面却挂着唯一资料的目录，
     会被判成重复整棵搬走 —— 现在按整棵子树比。
  2. A→B、B→A 互指 keeper，两份目录都以为对方是幸存者，结果两份都搬走。
  3. keeper 落在另一个将被删的目录里（镜像子树），看着有 keeper 实际跟着没了。
  4. `.old.20261205162312` 这类备份副本，改名时间比原件新，按「mtime 越新越像原件」
     会被留下、反而把真文件删掉 —— 现在按垃圾/镜像路径降权。

另外钉住有意的取舍：
  5. 同一份内容出现在两个**干净的项目目录**里（如 16 家单位文件夹里同一份附件模板），
     保留结构不动，只报不删；落在镜像/垃圾路径下的副本才删。
  6. 任何哈希都不许被删到零份，计划自检会直接抛错。

跑法：./venv/bin/python tests/test_dedup_plan.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dedup_plan as dp  # noqa: E402


def mk(root, rel, content, mtime=None):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        f.write(content)
    if mtime is not None:
        os.utime(p, (mtime, mtime))
    return p


def build(root):
    files = dp.walk_files(root)
    hashes, _todo, _n = dp.hash_candidates(root, files, dict(dp.CACHE))
    return files, hashes


def plan(root, cache):
    dp.CACHE_PATH = cache
    files = dp.walk_files(root)
    hashes, _t, _n = dp.hash_candidates(root, files, {})
    red, delf, _by, kept, _var = dp.build_plan(root, files, hashes)
    return red, delf, kept


def case(name):
    print('  · %s' % name)


def t_subtree_not_judged_by_direct_file():
    """坑 1：直接文件相同、子树不同 —— 不能整目录删。"""
    root = tempfile.mkdtemp(prefix='dd1-')
    try:
        # 两个目录各只有 1 个直接文件（内容相同），但 a 下还有一份唯一资料
        mk(root, 'a/附件6.xlsx', 'same')
        mk(root, 'a/子目录/唯一资料.docx', 'unique-content-xyz')
        mk(root, 'b/附件6.xlsx', 'same')
        red, delf, _ = plan(root, os.path.join(root, '.c.json'))
        assert 'a' not in red, '含唯一资料的目录被判成重复目录: %s' % red
        # a 的唯一资料一份都不许动
        for f in delf:
            assert '唯一资料' not in f, '唯一资料被删: %s' % f
    finally:
        shutil.rmtree(root, ignore_errors=True)


def t_mirror_tree_deleted():
    """镜像子树整套删掉，正经目录留。"""
    root = tempfile.mkdtemp(prefix='dd2-')
    try:
        mk(root, '文件/报告.docx', 'body-1')
        mk(root, '办公文件同步/文件/报告.docx', 'body-1')
        red, delf, _ = plan(root, os.path.join(root, '.c.json'))
        assert '办公文件同步/文件' in red, red
        assert red['办公文件同步/文件'][0] == '文件', red
        assert '文件' not in red, '把正经目录删了: %s' % red
    finally:
        shutil.rmtree(root, ignore_errors=True)


def t_keeper_under_deleted_ancestor():
    """坑 2+3：keeper 链条指向镜像子树内部，整条删除决定必须撤销。"""
    root = tempfile.mkdtemp(prefix='dd3-')
    try:
        for d in ('葛永东', '办公文件同步/葛永东'):
            mk(root, d + '/管控/附表.docx', 'x-1')
            mk(root, d + '/科技兴安/说明.docx', 'x-2')
        red, delf, _ = plan(root, os.path.join(root, '.c.json'))
        # 镜像整棵删；葛永东 下的子目录必须留下（它们的 keeper 在镜像里，镜像没了）
        assert '办公文件同步/葛永东' in red, red
        assert not any(k.startswith('葛永东/') for k in red), \
            'keeper 落在被删镜像里却仍然删了: %s' % red
        gone = [r for r in delf if r.startswith('葛永东/')]
        assert not gone, '葛永东下的文件被删: %s' % gone[:3]
    finally:
        shutil.rmtree(root, ignore_errors=True)


def t_old_backup_loses_to_real_file():
    """坑 4：.old.<时间戳> 备份比真文件新，也不能把它当真件留下。"""
    root = tempfile.mkdtemp(prefix='dd4-')
    try:
        mk(root, '档案/身份证.doc', 'id-card', mtime=1600000000)
        mk(root, '档案/身份证.doc.old.20261205162312', 'id-card', mtime=1765000000)
        red, delf, _ = plan(root, os.path.join(root, '.c.json'))
        assert '档案/身份证.doc.old.20261205162312' in delf, delf
        assert delf['档案/身份证.doc.old.20261205162312'] == '档案/身份证.doc'
    finally:
        shutil.rmtree(root, ignore_errors=True)


def t_clean_projects_keep_structure():
    """取舍 5：两个干净项目目录里同一份模板 → 只报不删。"""
    root = tempfile.mkdtemp(prefix='dd5-')
    try:
        mk(root, '16家可研/1-承德热电/附件2费用编制.docx', 'template')
        mk(root, '16家可研/2-怀安热电/附件2费用编制.docx', 'template')
        red, delf, kept = plan(root, os.path.join(root, '.c.json'))
        assert not delf, '把项目结构里的模板删了: %s' % delf
        assert kept and kept[0][0] == 2, kept
    finally:
        shutil.rmtree(root, ignore_errors=True)


def t_mirror_copy_deleted_clean_kept():
    """同一份内容：镜像副本删、干净原件留。"""
    root = tempfile.mkdtemp(prefix='dd6-')
    try:
        mk(root, '宁夏工作资料/鉴定材料.pdf', 'pdf-bytes')
        mk(root, '桌面文件/鉴定材料.pdf', 'pdf-bytes')
        red, delf, _ = plan(root, os.path.join(root, '.c.json'))
        # 单个文件的目录往往在目录层就被判成重复，两种口径都算对
        hit_dir = '桌面文件' in red and red['桌面文件'][0] == '宁夏工作资料'
        hit_file = delf.get('桌面文件/鉴定材料.pdf') == '宁夏工作资料/鉴定材料.pdf'
        assert hit_dir or hit_file, (red, delf)
        assert '宁夏工作资料' not in red, '把原件目录删了: %s' % red
    finally:
        shutil.rmtree(root, ignore_errors=True)


def t_apply_and_restore_roundtrip():
    """搬走 → 还原，字节级回原处。"""
    root = tempfile.mkdtemp(prefix='dd7-')
    trash = tempfile.mkdtemp(prefix='dd7-trash-')
    try:
        mk(root, '文件/报告.docx', 'body-1')
        mk(root, '办公文件同步/文件/报告.docx', 'body-1')
        mk(root, '办公文件同步/文件/附件.xlsx', 'xlsx')
        plan = {
            'root': root,
            'dirs': [{'dir': '办公文件同步/文件', 'keeper': '文件', 'why': 'subset',
                      'files': 2, 'bytes': 17}],
            'files': [],
        }
        dp.do_apply(root, plan, types.SimpleNamespace(trash=trash))
        assert not os.path.exists(os.path.join(root, '办公文件同步/文件/报告.docx'))
        assert os.path.exists(os.path.join(root, '文件/报告.docx'))
        mpath = os.path.join(trash, 'manifest.json')
        m = json.load(open(mpath, encoding='utf-8'))
        assert m['moved'] and not m['failed']
        dp.do_restore(mpath)
        assert os.path.exists(os.path.join(root, '办公文件同步/文件/报告.docx')), '还原失败'
        # 空壳父目录跟着清掉了，还原时能重建
        assert os.path.exists(os.path.join(root, '办公文件同步/文件/附件.xlsx'))
    finally:
        shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(trash, ignore_errors=True)


def main():
    tests = [
        ('子树口径', t_subtree_not_judged_by_direct_file),
        ('镜像整棵删', t_mirror_tree_deleted),
        ('keeper 落在被删目录', t_keeper_under_deleted_ancestor),
        ('.old 备份降权', t_old_backup_loses_to_real_file),
        ('干净项目目录保结构', t_clean_projects_keep_structure),
        ('镜像副本删/原件留', t_mirror_copy_deleted_clean_kept),
        ('搬走+还原', t_apply_and_restore_roundtrip),
    ]
    bad = 0
    for name, fn in tests:
        case(name)
        try:
            fn()
        except AssertionError as e:
            bad += 1
            print('    ✗ %s' % e)
        except Exception as e:                     # noqa: BLE001
            bad += 1
            print('    ✗ 异常 %s: %s' % (type(e).__name__, e))
    print()
    if bad:
        print('%d/%d 项失败' % (bad, len(tests)))
        return 1
    print('全部 %d 项通过' % len(tests))
    return 0


if __name__ == '__main__':
    sys.exit(main())
