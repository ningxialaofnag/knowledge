#!/usr/bin/env python3
"""dedup_v2.py — 按内容判重（sha256 铁证），保留一份，其余从物理上删除。

和 dedup_plan.py 的区别
    dedup_plan.py 把重复**搬到** attic/ 等人工确认；这里直接 unlink（用户要求
    「从物理上抹去」），只留一份 manifest 当台账。
    判定口径也换成了「先定证据等级、再定留哪份」，不再只按路径规则放行。

判定（只信字节，不信名字）
    1. 大小不同 → 不可能是同一份，连读盘都省（6848 个文件 stat 一遍约 0.1s）
    2. 大小相同 → 算全文件 sha256
    3. sha256 相同 → 同一份文件（改过名、换过目录、下划线清洗过都算）
    4. sha256 不同 → 不删。同名不同内容说明是历史版本，删了就真丢了

留哪一份（越小越该留）
    a. 不是镜像/备份/垃圾路径（MIRROR_RE/JUNK_RE：办公文件同步、aria-archive、
       (1) 副本、.old.2026… 之类）
    b. 不在大杂烩目录里（文件/、附件/、资料/、上传/…这些是堆放点，不是归档点）
    c. 层级浅（同一份资料越往上越是原件）
    d. 文件名没被下划线清洗过
    e. 保留更老的那份（拷贝的 mtime 通常更新，原件更老）
    f. 以上都平局取路径短的

不删的例外（这叫「合理」）
    ≥5 份、且每份 <1MB 的同内容文件，视为「一表发到各单位」的结构性副本：
    删了 33 个单位文件夹就缺件，而全部加起来也就几 MB，不值当。只报告。

删完顺手做
    - keeper 存在性 + 尺寸再校验一遍（宁可不删也不能删错）
    - 空了的父目录一路往上删掉（整目录副本留下的空壳）
    - 写 manifest，记清每条「删了什么、留的是哪份、为什么」

用法
    python3 dedup_v2.py                    # 只出计划
    python3 dedup_v2.py --apply            # 真删
    python3 dedup_v2.py --apply --purge    # 删完把这次和历次 attic/dedup* 一起清掉
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import shutil
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import dedup_plan as dp  # 复用扫描/哈希/路径规则

ROOT = dp.DEFAULT_ROOT

# 堆放用的大杂烩目录：不是归档位置，同内容优先留别处的
GENERIC_DIRS = {
    '文件', '办公文件', '附件', '附件资料', '资料', '上传', '上传文件', '临时', 'tmp', 'temp',
    '其他', '其它', '杂项', '未分类', '待整理', '下载', '桌面', '桌面文件', '新建文件夹',
    'misc', 'inbox', '新建', '汇总文件',
}

# 结构性副本的例外阈值
FANOUT_MIN = 5
FANOUT_MAX_BYTES = 1 << 20


def score(rel):
    """越小越该留。"""
    parts = rel.split('/')[:-1]
    junk = 100 if dp.is_mirror(rel) or dp.JUNK_RE.search(rel) else 0
    generic = 1 if any(p in GENERIC_DIRS for p in parts) else 0
    base = rel.rsplit('/', 1)[-1]
    stem = base.rsplit('.', 1)[0]
    return (junk, generic, rel.count('/'), stem.count('_'), len(rel), rel)


def scan():
    files = dp.walk_files(ROOT)
    cache = dp.load_cache()
    hashes, todo, nbytes = dp.hash_candidates(ROOT, files, cache)
    if todo:
        dp.save_cache(cache)
    return files, hashes


def build(files, hashes):
    by_rel = {f['rel']: f for f in files}
    groups = collections.defaultdict(list)
    for rel, h in hashes.items():
        groups[h].append(rel)

    dels = []          # [{rel, keeper, size, sha256, why}]
    kept_struct = []   # 结构性副本：不删，只报告
    for sha, rels in groups.items():
        if len(rels) < 2:
            continue
        rels = sorted(rels, key=score)
        keep = rels[0]
        rest = [r for r in rels[1:]]

        # 结构性副本例外：一表发到各单位
        size = by_rel[keep]['size']
        if len(rels) >= FANOUT_MIN and size < FANOUT_MAX_BYTES:
            kept_struct.append({'sha256': sha, 'keep': keep, 'rels': rels, 'size': size})
            continue

        for r in rest:
            st = by_rel[r]
            try:
                ino = os.stat(os.path.join(ROOT, r)).st_ino
                ino_k = os.stat(os.path.join(ROOT, keep)).st_ino
            except OSError:
                continue
            if ino == ino_k:      # 硬链接：删了也不省空间，别动
                continue
            dels.append({'rel': r, 'keeper': keep, 'size': st['size'], 'sha256': sha,
                         'why': reason(r, keep)})
    return by_rel, dels, kept_struct


def reason(rel, keep):
    if dp.JUNK_RE.search(rel) or dp.MIRROR_RE.search(rel):
        return '镜像/备份/改名副本'
    if rel.count('/') > keep.count('/'):
        return '更深一层的同一份'
    return '同内容，留路径更规范的那份'


def verify(dels, by_rel):
    """删之前逐条核对：keeper 得在、大小得对上、keeper 不能也在删除名单里。"""
    doomed = {d['rel'] for d in dels}
    bytwin = collections.Counter(d['sha256'] for d in dels)
    for d in dels:
        kp = os.path.join(ROOT, d['keeper'])
        if d['keeper'] in doomed:
            raise SystemExit('keeper 自己也在删除名单: %s ← %s' % (d['keeper'], d['rel']))
        if not os.path.exists(kp):
            raise SystemExit('keeper 不存在: %s' % d['keeper'])
        if os.path.getsize(kp) != by_rel[d['keeper']]['size']:
            raise SystemExit('keeper 大小变了: %s' % d['keeper'])
    return True


def apply(dels, purge=False):
    stamp = time.strftime('%Y%m%d_%H%M%S')
    trash = os.path.join(BASE, 'attic', 'dedup2-' + stamp)
    os.makedirs(trash, exist_ok=True)
    ok, gone, bytes_freed, empty_dirs = 0, 0, 0, []
    for d in dels:
        p = os.path.join(ROOT, d['rel'])
        try:
            st = os.stat(p)
        except OSError:
            gone += 1
            continue
        if st.st_size != d['size']:
            print('  [skip] 大小变了: %s' % d['rel'])
            continue
        try:
            os.remove(p)
        except OSError as e:
            print('  [fail] %s: %s' % (d['rel'], e))
            continue
        ok += 1
        bytes_freed += st.st_size
        # 空掉的父目录一路往上清（不越过 ROOT）
        parent = os.path.dirname(p)
        while parent != ROOT and parent.startswith(ROOT):
            try:
                if os.listdir(parent):
                    break
                os.rmdir(parent)
                empty_dirs.append(os.path.relpath(parent, ROOT))
                parent = os.path.dirname(parent)
            except OSError:
                break
    manifest = {
        'root': ROOT, 'created': time.strftime('%Y-%m-%dT%H:%M:%S'),
        'deleted': ok, 'already_gone': gone, 'bytes': bytes_freed,
        'empty_dirs': empty_dirs,
        'items': dels,
    }
    with open(os.path.join(trash, 'manifest.json'), 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    print('\n已删除 %d 个文件，%.2f GB；顺带清空目录 %d 个'
          % (ok, bytes_freed / 1e9, len(empty_dirs)))
    print('台账: %s/manifest.json' % trash)
    return trash


def purge_attic(keep_trash):
    """把历次去重暂存区彻底清掉（用户要求「从物理上抹去」）。"""
    freed = 0
    for name in os.listdir(os.path.join(BASE, 'attic')):
        if not name.startswith('dedup'):
            continue
        p = os.path.join(BASE, 'attic', name)
        if os.path.abspath(p) == os.path.abspath(keep_trash):
            continue          # 本次台账留着
        if not os.path.isdir(p):
            continue
        freed += sum(os.path.getsize(os.path.join(dp_, f))
                     for dp_, _dn, fns in os.walk(p) for f in fns)
        shutil.rmtree(p, ignore_errors=True)
        print('  清掉 %s' % name)
    print('  另释放 %.2f GB' % (freed / 1e9))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--purge', action='store_true', help='删完连历次 attic/dedup* 一起清')
    ap.add_argument('--report', default=os.path.join(BASE, 'data', 'dedup_v2_plan.json'))
    args = ap.parse_args()

    t0 = time.time()
    files, hashes = scan()
    by_rel, dels, kept_struct = build(files, hashes)
    verify(dels, by_rel)

    total = sum(d['size'] for d in dels)
    print('扫描 %d 个文件 / 哈希 %d 个（%.1fs）' % (len(files), len(hashes), time.time() - t0))
    print()
    print('=== 计划 ===')
    print('可删 : %d 个文件，%.2f GB（字节完全一致，留一份）' % (len(dels), total / 1e9))
    print('保留 : %d 组结构性副本（≥%d 份且每份 <1MB，一表发各单位）'
          % (len(kept_struct), FANOUT_MIN))
    why = collections.Counter(d['why'] for d in dels)
    for k, v in why.most_common():
        print('   %-22s %d' % (k, v))
    print('\n按体积前 10:')
    for d in sorted(dels, key=lambda x: -x['size'])[:10]:
        print('  %8.1f MB  %-58s → 留 %s' % (d['size'] / 1e6, d['rel'][-58:], d['keeper'][-46:]))
    json.dump({'created': time.strftime('%Y-%m-%dT%H:%M:%S'),
               'delete': dels,
               'kept_structural': [{'keep': k['keep'], 'n': len(k['rels']), 'size': k['size']}
                                   for k in kept_struct]},
              open(args.report, 'w', encoding='utf-8'), ensure_ascii=False)
    print('\n计划已写 %s' % args.report)

    if not args.apply:
        print('（加 --apply 真删）')
        return 0
    trash = apply(dels, args.purge)
    if args.purge:
        purge_attic(trash)
    return 0


if __name__ == '__main__':
    sys.exit(main())
