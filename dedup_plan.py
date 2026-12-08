#!/usr/bin/env python3
"""dedup_plan.py — 知识中枢源文件去重：先出计划，再按计划搬走（可整体还原）。

为什么单独一个脚本
------------------
2026-12-07 全量扫出 workdocs 下 1606 组重复、2777 份多余拷贝、7.81 GB，约占索引
文档数的 29%。成因不是谁写错了，是同一批资料被反复同步成不同路径
（`办公文件同步/…`、`智慧企业项目1106/新建文件夹/…`、`…_conflict_parent/…`），
外加早期清理脚本把空格换成下划线又存了一份（`17 电子书系列` / `17_电子书系列`）。

去重不能只看「文件名 + 大小」：大小相同、名字相同的两份，内容也可能不同
（改过一版又重新导出，大小恰好一样）。所以本脚本的口径是：

  1. 先按 (文件名, 大小) 分组 —— 便宜，不用读文件；
  2. 只对落进候选组的文件算 **全文件 sha256** —— 只有哈希相同才算重复；
  3. 目录级再看两件事：整棵子树的「相对路径 + 哈希」全等（整目录重复），
     或 A 的每个文件在 B 里都能同路径同哈希找到（A 是 B 的子集，典型如
     `新建文件夹/` 是外面那棵树的副本）；
  4. 层级命中就整目录删，没命中再逐文件删，每个哈希始终留一份。

留下哪一份是打分的，不是随机的：路径里带 `_conflict_parent` / `新建文件夹` /
`副本` / `(1)` 的扣分，层级越深扣分，文件名里下划线越多越可能是清洗版也扣分，
最后按 mtime、路径长度定序。打分保证结果可复现，也保证「留下的是你自己命名的那份」。

安全性
------
- 只搬不删：默认移到 `attic/dedup-<日期>/`（同一文件系统内 rename，秒级、不占额外空间），
  同时写 manifest.json 记下每份的 sha256/size/mtime/keeper，还原就是对着 manifest 搬回去；
- 只处理 `sources/workdocs` 下面、非隐藏、非 `~$` 的普通文件，符号链接一律跳过；
- 任何一个哈希都不会被删到最后零份（keeper 优先于任何删除决定）；
- 空目录在文件搬完后自下而上清理，非空目录不动。

用法
----
    python3 dedup_plan.py                      # 只出计划，打印摘要
    python3 dedup_plan.py --apply              # 按计划搬到 attic/dedup-<日期>/
    python3 dedup_plan.py --apply --restore-manifest attic/dedup-…/manifest.json

搬完文件后要用 `app.py` 的 `/api/docs/delete` 把索引里的对应行摘掉（脚本不碰
向量库，避免和常驻进程抢写），见 docs/ISSUES.md #19。
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import re
import stat
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

DEFAULT_ROOT = os.path.join(BASE, 'sources', 'workdocs')
CACHE_PATH = os.path.join(BASE, 'data', '.dedup_hash_cache.json')

# 明显是「同步/清理产生的垃圾路径」，优先级最低（越该被删）
# 「镜像/垃圾」路径标记：同步盘镜像、桌面快照、同步冲突残留、资源管理器的 (1)(2) 副本。
# 只有落在这些路径下的副本才允许按内容删——干净的项目目录之间即使内容相同也保留，
# 因为一份「附件2模板」出现在 16 家单位的项目文件夹里是结构需要，删掉那 15 个文件夹
# 看着就缺件了（用户是翻目录找材料的，不是在查哈希）。
MIRROR_RE = re.compile(
    r'(^|/)(办公文件同步|桌面文件|我的文件备份|我的私人文件|文件备份|aria-?backup'
    r'|aria-?archive|hermes-backup|源码备份|新建文件夹|副本|下载|Documents|Desktop)(/|$)'
    r'|_conflict_parent|冲突|copy of'
    r'|[（(]\d+[)）]'
    r'|\.(?:old|bak|orig|save)(?:\.\d+)+\b', re.I)

JUNK_RE = re.compile(
    r'(_conflict_parent|冲突|副本|新建文件夹|copy of|未命名|已复制'
    r'|\((?:1|2|3)\)|_bak\b|\.bak\b|_old\b|待整理'
    r'|\.(?:old|bak|orig|save)(?:\.\d+)+)', re.I)

SKIP_PREFIX = ('~$', '.')


# ---------------------------------------------------------------- 扫描与哈希
def walk_files(root):
    """列出 root 下所有普通文件（跳过隐藏文件、Office 锁文件、符号链接）。"""
    out = []
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if not d.startswith('.'))
        for fn in sorted(fns):
            if fn.startswith(SKIP_PREFIX):
                continue
            ap = os.path.join(dp, fn)
            try:
                st = os.lstat(ap)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            out.append({
                'rel': os.path.relpath(ap, root).replace(os.sep, '/'),
                'size': st.st_size,
                'mtime': int(st.st_mtime),
                'ino': (st.st_dev, st.st_ino),
            })
    return out


def sha256_file(path, buf=4 << 20):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(buf)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def load_cache():
    try:
        with open(CACHE_PATH, 'r', encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_cache(cache):
    tmp = CACHE_PATH + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(cache, f)
    os.replace(tmp, CACHE_PATH)


def hash_candidates(root, files, cache):
    """只哈希「size 出现两次以上」的文件 —— 大小唯一的不可能是重复。"""
    by_size = collections.defaultdict(list)
    for f in files:
        by_size[f['size']].append(f)
    # 同一 inode（硬链接）算同一份内容，不重复读盘
    ino_hash = {}
    cand = [f for grp in by_size.values() if len(grp) > 1 for f in grp]
    hashes, todo, done_bytes = {}, 0, 0
    for f in cand:
        key = '%s\x00%d\x00%d' % (f['rel'], f['size'], f['mtime'])
        if f['ino'] in ino_hash:
            hashes[f['rel']] = ino_hash[f['ino']]
            continue
        h = cache.get(key)
        if h:
            hashes[f['rel']] = h
            ino_hash[f['ino']] = h
            continue
        try:
            h = sha256_file(os.path.join(root, f['rel']))
        except OSError as e:
            print('  [skip] 读不出 %s: %s' % (f['rel'], e), file=sys.stderr)
            continue
        hashes[f['rel']] = h
        ino_hash[f['ino']] = h
        cache[key] = h
        todo += 1
        done_bytes += f['size']
    return hashes, todo, done_bytes


# ---------------------------------------------------------------- 打分
def score_path(rel, mtime):
    """越小越该留。分四档：干净路径 > 层级浅 > 文件名没被下划线清洗过 > 原件更老。"""
    junk = 100 if MIRROR_RE.search(rel) or JUNK_RE.search(rel) else 0
    depth = rel.count('/')
    base = rel.rsplit('/', 1)[-1]
    stem = base.rsplit('.', 1)[0]
    underscores = stem.count('_')
    return (junk, depth, underscores, mtime, len(rel), rel)


def dir_score(d):
    base = d.rsplit('/', 1)[-1]
    return (100 if MIRROR_RE.search(d) or JUNK_RE.search(d) else 0,
            d.count('/'), base.count('_'), len(d), d)


def is_mirror(rel):
    return bool(MIRROR_RE.search(rel))


def norm_rel(rel):
    """把空格/全角空格/下划线统一成 `_`，用来认「同一路径被清洗过一版」。"""
    return re.sub(r'[ _\u3000]+', '_', rel)


def _under(rel, dirs):
    """rel 是否落在 dirs 里某个目录（含祖先）之下。"""
    p = os.path.dirname(rel)
    while p:
        if p in dirs:
            return True
        p = os.path.dirname(p)
    return False


def resolve_dir_keepers(redundant):
    """顺着 keeper 链找到真正会留下的目录，直到不再有「keeper 自己也被删」。

    两个坑都真实踩到过：
      1. A→B、B→A 互指——两份都判成对方是幸存者，结果两份都搬走；
      2. keeper 落在另一个将被删的目录里（`葛永东/x` 的 keeper 是
         `办公文件同步/葛永东/x`，而 `办公文件同步/葛永东` 整棵要删）——
         看着有 keeper，实际跟着一起没了。
    遇到环就在环内选打分最优的当幸存者；keeper 被祖先覆盖就把这条删除决定整个撤掉。
    每轮至少删一条，必然收敛。
    """
    for _ in range(len(redundant) + 2):
        resolved, bad = {}, set()
        for start in list(redundant):
            chain, seen, cur = [], set(), start
            while cur in redundant and cur not in seen:
                seen.add(cur)
                chain.append(cur)
                cur = redundant[cur][0]
            if cur in seen:                       # 环
                cyc = chain[chain.index(cur):]
                root = min(cyc, key=dir_score)
            else:
                root = cur
            for x in chain:
                resolved[x] = root
                if _under(root, redundant) or root in redundant:
                    bad.add(x)
        merged = {d: (r, redundant[d][1]) for d, r in resolved.items() if r != d}
        if not bad:
            return merged
        for d in bad:
            redundant.pop(d, None)
    return {}


# ---------------------------------------------------------------- 计划
def build_plan(root, files, hashes, aggressive=False):
    by_rel = {f['rel']: f for f in files}
    hashed = set(hashes)

    # ---- 目录级 ----
    # 按「整棵子树」口径统计，不是只看直接子文件：一个目录只有 1 个直接文件、
    # 下面却挂着子目录时，只比直接文件会把整个子树（含唯一资料）误判成重复。
    sub = collections.defaultdict(list)     # 目录 -> [(目录内相对路径, 文件)]
    for f in files:
        parts = f['rel'].split('/')
        for i in range(1, len(parts)):
            sub['/'.join(parts[:i])].append(('/'.join(parts[i:]), f))

    full_dirs = {}       # 目录 -> 子树文件（只有全部哈希过才参与目录比对）
    for d, pairs in sub.items():
        if all(f['rel'] in hashed for _inner, f in pairs):
            full_dirs[d] = pairs

    # (目录内相对路径, 哈希) -> 出现过它的目录集合
    idx = collections.defaultdict(set)
    sig_cache = {}
    for d, pairs in full_dirs.items():
        sig = tuple(sorted((inner, f['size'], hashes[f['rel']]) for inner, f in pairs))
        sig_cache[d] = sig
        for t in sig:
            idx[t].add(d)

    # 1) 完全相同子树
    by_sig = collections.defaultdict(list)
    for d, sig in sig_cache.items():
        by_sig[sig].append(d)

    redundant = {}       # 目录 -> (keeper 目录, 原因)
    for sig, ds in by_sig.items():
        if len(ds) < 2:
            continue
        clean = [d for d in ds if not is_mirror(d)]
        keep = min(clean or ds, key=dir_score)
        for d in ds:
            if d != keep:
                redundant[d] = (keep, 'identical')

    # 2) 子集：A 的每个文件都能在 B 里同路径同哈希找到（B 比 A 多东西也行）
    order = sorted(full_dirs, key=lambda d: (len(sig_cache[d]), d))
    for a in order:
        if a in redundant:
            continue
        cand = None
        for (inner, size, sha) in sig_cache[a]:
            s = idx.get((inner, size, sha)) or set()
            cand = s if cand is None else (cand & s)
            if cand is not None and not cand:
                break
        if not cand:
            continue
        cand = {b for b in cand if b != a and not (b + '/').startswith(a + '/')}
        if not cand:
            continue
        # 正经目录不能「搬进」镜像：如果只有镜像目录装得下它，就别删——
        # 否则留下来的反而是一条 `办公文件同步/…` 路径，等于把镜像扶正了。
        clean_cand = [b for b in cand if not is_mirror(b)]
        if not is_mirror(a) and not clean_cand:
            continue
        b = min(clean_cand or cand, key=dir_score)
        redundant[a] = (b, 'subset')

    # 3) 嵌套收敛：父目录已被删，子目录不必单列
    pruned = {}
    for d, (keep, why) in redundant.items():
        parent = os.path.dirname(d)
        covered = False
        while parent not in ('', '.'):
            if parent in redundant:
                covered = True
                break
            parent = os.path.dirname(parent)
        if not covered:
            pruned[d] = (keep, why)
    redundant = pruned

    redundant = resolve_dir_keepers(redundant)

    # ---- 文件级（跳过已被整目录覆盖的） ----
    def under_redundant(rel):
        d = os.path.dirname(rel)
        while d not in ('', '.'):
            if d in redundant:
                return True
            d = os.path.dirname(d)
        return False

    groups = collections.defaultdict(list)
    for rel in hashed:
        if under_redundant(rel):
            continue
        groups[hashes[rel]].append(rel)

    delete_files = {}    # rel -> keeper
    kept_same_content = []   # 内容相同但分属不同项目目录：只报不动
    variants = []        # 同一路径被空格→下划线清洗过一版：留人写的那版

    # 先认「命名变体」：`17 电子书系列/x.pdf` 与 `17_电子书系列/x.pdf` 是同一份东西
    # 被清洗脚本换名存了一遍，路径归一后完全一致。这类不看是否镜像路径，直接去重。
    by_norm = collections.defaultdict(list)
    for sha, rels in groups.items():
        for r in rels:
            by_norm[(sha, norm_rel(r))].append(r)
    for (sha, _nr), rs in by_norm.items():
        if len(rs) < 2:
            continue
        keep = min(rs, key=lambda r: score_path(r, by_rel[r]['mtime']))
        for r in rs:
            if r != keep:
                delete_files[r] = keep
        variants.append((len(rs), keep, sorted(rs)))

    for sha, rels in groups.items():
        rels = [r for r in rels if r not in delete_files]
        if len(rels) < 2:
            continue
        mirror = [r for r in rels if is_mirror(r)]
        clean = [r for r in rels if not is_mirror(r)]
        if mirror and clean:
            # 有镜像副本、也有正经原件：留原件，清镜像
            keep = min(clean, key=lambda r: score_path(r, by_rel[r]['mtime']))
            for r in mirror:
                delete_files[r] = keep
        elif mirror:
            # 全在镜像/垃圾路径里：留最干净的那份
            keep = min(mirror, key=lambda r: score_path(r, by_rel[r]['mtime']))
            for r in mirror:
                if r != keep:
                    delete_files[r] = keep
        else:
            # 全是干净的项目目录：同一份附件被复制到多个项目文件夹，属结构需要
            keep = min(clean, key=lambda r: score_path(r, by_rel[r]['mtime']))
            if aggressive:
                for r in clean:
                    if r != keep:
                        delete_files[r] = keep
            else:
                kept_same_content.append((len(clean), keep, clean))

    verify_plan(redundant, delete_files, files, hashes)
    return redundant, delete_files, by_rel, kept_same_content, variants


def verify_plan(redundant, delete_files, files, hashes):
    """任何一条删除决定都不允许把某个哈希删到零份，也不允许 keeper 自己也在删。
    去重是搬用户原始资料，宁可空返也不能算错。"""
    for d, (keep, _why) in redundant.items():
        if (keep + '/').startswith(d + '/'):
            raise AssertionError('keeper 在被删目录里面: %s' % d)
        if keep in redundant or _under(keep, redundant):
            raise AssertionError('keeper 自己也会被删: %s → %s' % (d, keep))
    for rel, keep in delete_files.items():
        if keep in delete_files:
            raise AssertionError('keeper 自己也在删除名单: %s ← %s' % (keep, rel))

    # 每个哈希必须还剩至少一份：先标记会被删掉的文件，再数剩下的
    del_dirs = sorted(redundant, key=len, reverse=True)

    def deleted(rel):
        if rel in delete_files:
            return True
        for d in del_dirs:
            if rel.startswith(d + '/'):
                return True
        return False

    remain = collections.Counter()
    for f in files:
        h = hashes.get(f['rel'])
        if h and not deleted(f['rel']):
            remain[h] += 1
    for rel, h in hashes.items():
        if deleted(rel) and remain[h] < 1:
            raise AssertionError('哈希将被删空: %s' % rel)
    return True


def main():
    ap = argparse.ArgumentParser(description='知识中枢源文件去重（同名同大小 + 全文哈希实证）')
    ap.add_argument('--root', default=DEFAULT_ROOT)
    ap.add_argument('--report', default='')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--aggressive', action='store_true',
                    help='连「干净项目目录之间的同内容副本」也删（默认保留结构）')
    ap.add_argument('--trash', default='')
    ap.add_argument('--restore-manifest', default='')
    ap.add_argument('--limit', type=int, default=0, help='只处理前 N 个文件（演练用）')
    args = ap.parse_args()

    if args.restore_manifest:
        return do_restore(args.restore_manifest)

    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print('目录不存在: %s' % root)
        return 2

    t0 = time.time()
    files = walk_files(root)
    print('扫描 %s：%d 个文件' % (root, len(files)))
    cache = load_cache()
    hashes, todo, nbytes = hash_candidates(root, files, cache)
    if todo:
        save_cache(cache)
    print('哈希：候选 %d 个（实读 %d 个，%.1f GB），用时 %.1fs'
          % (len(hashes), todo, nbytes / 1e9, time.time() - t0))

    redundant, delete_files, by_rel, kept_same, variants = build_plan(
        root, files, hashes, aggressive=args.aggressive)

    # ---- 汇总 ----
    dir_del, dir_files, dir_bytes = [], 0, 0
    for d in sorted(redundant):
        fs = [f for f in files if f['rel'].startswith(d + '/')]
        dir_del.append({'dir': d, 'keeper': redundant[d][0], 'why': redundant[d][1],
                        'files': len(fs), 'bytes': sum(f['size'] for f in fs)})
        dir_files += len(fs)
        dir_bytes += sum(f['size'] for f in fs)

    plan = {
        'root': root,
        'created': time.strftime('%Y-%m-%dT%H:%M:%S'),
        'scanned': len(files),
        'hashed': len(hashes),
        'dirs': dir_del,
        'files': [{'rel': r, 'keeper': k, 'size': by_rel[r]['size'],
                   'mtime': by_rel[r]['mtime'], 'sha256': hashes.get(r, '')}
                  for r, k in sorted(delete_files.items())],
        'kept_same_content': sum(n - 1 for n, _k, _r in kept_same),
        'kept_same_content_bytes': sum(
            sum(by_rel[r]['size'] for r in rels[1:]) for _n, _k, rels in kept_same),
    }
    out = args.report or os.path.join(BASE, 'data', 'dedup_plan.json')
    tmp = out + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(plan, f, ensure_ascii=False)
    os.replace(tmp, out)

    total_files = dir_files + len(delete_files)
    total_bytes = dir_bytes + sum(d['size'] for d in plan['files'])
    print()
    print('=== 去重计划 ===')
    print('整目录重复 : %d 个目录，%d 个文件，%.2f GB'
          % (len(dir_del), dir_files, dir_bytes / 1024 ** 3))
    print('单文件重复 : %d 个文件，%.2f GB'
          % (len(delete_files), sum(d['size'] for d in plan['files']) / 1024 ** 3))
    print('合计清理   : %d 个文件，%.2f GB（占扫描量 %.1f%%）'
          % (total_files, total_bytes / 1024 ** 3,
             100.0 * total_bytes / max(1, sum(f['size'] for f in files))))
    if plan['kept_same_content']:
        print('另保留     : %d 个文件，%.2f GB —— 内容相同但分属不同项目目录'
              '（如各单位项目文件夹里同一份附件模板），按结构需要不动'
              % (plan['kept_same_content'], plan['kept_same_content_bytes'] / 1024 ** 3))
    if variants:
        print('命名变体   : %d 组（空格/下划线清洗版，已含在上面）' % len(variants))
    print('计划已写   : %s' % out)
    if dir_del:
        print('\n整目录将被整体移走（前 10 个，按体积）：')
        for d in sorted(dir_del, key=lambda x: -x['bytes'])[:10]:
            print('  %-58s %5d 个文件 %7.1f MB  → 保留 %s'
                  % (d['dir'][:58], d['files'], d['bytes'] / 1e6, d['keeper'][:50]))
    if plan['files']:
        print('\n单文件将被移走（前 10 个）：')
        for d in sorted(plan['files'], key=lambda x: -x['size'])[:10]:
            print('  %-58s %7.1f MB' % (d['rel'][:58], d['size'] / 1e6))

    if not args.apply:
        print('\n（未加 --apply，只是计划。确认后加 --apply 搬到 attic/ 下，可整体还原。）')
        return 0
    return do_apply(root, plan, args)


def do_apply(root, plan, args):
    stamp = time.strftime('%Y%m%d_%H%M%S')
    trash = os.path.abspath(args.trash or os.path.join(BASE, 'attic', 'dedup-' + stamp))
    os.makedirs(trash, exist_ok=True)
    moved, failed = [], []
    for d in plan['dirs']:
        src = os.path.join(root, d['dir'])
        dst = os.path.join(trash, 'dirs', d['dir'])
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.replace(src, dst)
            moved.append({'kind': 'dir', 'rel': d['dir'], 'keeper': d['keeper'],
                          'files': d['files'], 'bytes': d['bytes']})
        except OSError as e:
            failed.append({'rel': d['dir'], 'error': str(e)})
    for f in plan['files']:
        src = os.path.join(root, f['rel'])
        dst = os.path.join(trash, 'files', f['rel'])
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.replace(src, dst)
            moved.append({'kind': 'file', 'rel': f['rel'], 'keeper': f['keeper'],
                          'size': f['size'], 'sha256': f['sha256']})
        except OSError as e:
            failed.append({'rel': f['rel'], 'error': str(e)})

    # 空目录自下而上清理（只清空目录，非空一律不动）
    removed_dirs = 0
    for dp, dns, fns in os.walk(root, topdown=False):
        if dp == root:
            continue
        if not dns and not fns:
            try:
                os.rmdir(dp)
                removed_dirs += 1
            except OSError:
                pass

    manifest = {'root': root, 'trash': trash, 'created': time.strftime('%Y-%m-%dT%H:%M:%S'),
                'moved': moved, 'failed': failed, 'empty_dirs_removed': removed_dirs}
    mpath = os.path.join(trash, 'manifest.json')
    with open(mpath, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    print('\n=== 已搬移 ===')
    print('成功 %d 项，失败 %d 项，清理空目录 %d 个' % (len(moved), len(failed), removed_dirs))
    print('暂存区: %s' % trash)
    print('清单  : %s' % mpath)
    if failed:
        print('失败样例: %s' % failed[:3])
    return 0


def do_restore(mpath):
    with open(mpath, 'r', encoding='utf-8') as f:
        m = json.load(f)
    root, trash = m['root'], m['trash']
    back = 0
    for it in m.get('moved', []):
        sub = 'dirs' if it['kind'] == 'dir' else 'files'
        src = os.path.join(trash, sub, it['rel'])
        dst = os.path.join(root, it['rel'])
        if not os.path.exists(src):
            print('  [miss] %s' % src)
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        os.replace(src, dst)
        back += 1
    print('已还原 %d 项' % back)
    return 0


if __name__ == '__main__':
    sys.exit(main())
