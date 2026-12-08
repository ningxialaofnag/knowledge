#!/usr/bin/env python3
"""分片均衡回归测试：按「页数」而不是「字节数」分配 OCR 队列。

2026-12-06 实测（台账 Q-54）：队列剩 220 份 / 1258 页，按字节 LPT 分给两片后，
一片分到 192 份文件共 1149 页（约 20 小时），另一片分到 28 份共 109 页
（约 2 小时）—— 两小时后一半机器就闲下来了，整体反而更慢。
根因：OCR 耗时跟页数线性相关，跟字节数几乎无关（扫描件压缩率差得很远）。

跑法：./venv/bin/python tests/test_shard_balance.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bulk_ingest as bi

FAIL = []


def check(name, ok, detail=''):
    if ok:
        print('  ✓ ' + name)
    else:
        print('  ✗ ' + name + ('  ' + str(detail) if detail else ''))
        FAIL.append(name)


def build(pairs):
    """pairs = [(名字, 字节数, 页数)] -> (files, weights)"""
    files, weights = [], {}
    for name, size, pages in pairs:
        p = os.path.join(bi.WORKDOCS, name)
        rel = bi.rel_of(p)              # 和进程里同一套相对路径口径
        files.append((p, '.pdf', size))
        weights[rel] = 40000000.0 * pages
    return files, weights


def pages_of(owner, weights):
    per = {0: 0.0, 1: 0.0}
    for rel, k in owner.items():
        per[k] = per.get(k, 0) + weights.get(rel, 0) / 40000000.0
    return per


def uneven_percent(per):
    total = sum(per.values()) or 1
    return abs(per[0] - per[1]) / total * 100


def main():
    # 反相关样本：大文件页数少（高压缩扫描）、小文件页数多（文字密集 PDF）
    pairs = []
    for i in range(120):
        pairs.append(('项目/扫描件/%03d.pdf' % i, 4_000_000, 2))
    for i in range(120):
        pairs.append(('项目/文字稿/%03d.pdf' % i, 200_000, 9))
    files, weights = build(pairs)
    total_pages = sum(w / 40000000.0 for w in weights.values())

    print('[1] 按页数分配：两端页数差不超过 15%')
    owner = bi.assign_shards(files, 2, weights=weights)
    per = pages_of(owner, weights)
    check('两片都被分到活', per[0] > 0 and per[1] > 0, per)
    check('页数差 ≤15%', uneven_percent(per) <= 15,
          '%.0f vs %.0f (%.1f%%)' % (per[0], per[1], uneven_percent(per)))
    check('总页数守恒', abs(sum(per.values()) - total_pages) < 0.01,
          '%s vs %s' % (sum(per.values()), total_pages))

    print('[2] 确定性：两次计算结果完全一致')
    check('同输入同输出', bi.assign_shards(files, 2, weights=weights) == owner)

    print('[3] 互斥且不漏：每个文件恰好属于一个分片')
    check('文件数不变', len(owner) == len(files), '%d/%d' % (len(owner), len(files)))
    check('分片号合法', all(k in (0, 1) for k in owner.values()))

    print('[4] 冻结映射跑歪之后：判为失衡 -> 按剩余重算 -> 回到均衡')
    # 复刻真实场景：映射是几天前按「全量清单」冻结的，今天只剩下一页子集，
    # 而且这一子集的页数都落在一个分片上（1149 页 vs 109 页就是这么来的）。
    stale = {}
    for name, _size, pages in pairs:
        stale[bi.rel_of(os.path.join(bi.WORKDOCS, name))] = 1 if pages == 2 else 0
    bad = pages_of(stale, weights)
    from bulk_ingest import balance_skew, needs_rebalance
    check('冻结映射确实歪（>50%）', uneven_percent(bad) > 50,
          '%.0f vs %.0f' % (bad[0], bad[1]))
    check('这种歪会被判为需要重算', needs_rebalance([bad[0], bad[1]], 2))
    fixed = pages_of(bi.assign_shards(files, 2, weights=weights), weights)
    check('重算后回到 ≤15%', uneven_percent(fixed) <= 15,
          '%.0f vs %.0f' % (fixed[0], fixed[1]))
    check('重算后失衡度大幅下降',
          balance_skew([fixed[0], fixed[1]], 2) < balance_skew([bad[0], bad[1]], 2) / 3)

    print('[5] 失衡判据：多大的歪才值得重算映射')
    from bulk_ingest import balance_skew, needs_rebalance
    check('实测事故分布 1149/109 判为失衡', needs_rebalance([1149, 109], 2),
          round(balance_skew([1149, 109], 2), 2))
    check('一片没活干也判失衡', needs_rebalance([1000, 0], 2))
    check('800/600（14%）不动它', not needs_rebalance([800, 600], 2))
    check('完全均衡不重算', not needs_rebalance([660, 660], 2))
    check('空队列不重算', not needs_rebalance([0, 0], 2))
    check('单片模式不重算', not needs_rebalance([1000], 1))

    print('[6] 单分片与边界')
    check('1 分片全归 0', set(bi.assign_shards(files, 1).values()) == {0})
    check('空清单不炸', bi.assign_shards([], 3) == {})
    check('权重缺某文件时退回字节数（不炸、不漏）',
          len(bi.assign_shards(files, 2, weights={'不存在.pdf': 1.0})) == len(files))

    print()
    if FAIL:
        print('失败 %d 项: %s' % (len(FAIL), ', '.join(FAIL)))
        return 1
    print('ALL PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
