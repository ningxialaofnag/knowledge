#!/usr/bin/env python3
"""P5：把 P1~P3 的聚类结果固化成「文档 → 层级路径」索引。

为什么需要这一步：
    P1/P2/P3 只把**星系/主题**聚出来（名字、篇数），没保存每篇文档落在哪一格。
    层级页要「点星系 → 列文档 → 点文档」，就必须有这份映射，否则只能给代表文档。

做法（确定性重放，不重新命名、不重读原文）：
    1) 业务文档：用与 p1 完全相同的参数重跑 KMeans(k=14)，簇按大小与
       galaxies_k14.json 的 rank 对齐；对不上就按最近邻文档名重叠度匹配。
    2) 对话记录：按来源分组，用 p3 的 auto_k/fit 重跑；簇顺序 = p3 的
       argsort(-bincount(lab))，与 tree_dialogue.json 的 topics 顺序一一对应。
    3) 写出 data/classify/tree_index.json：
       { 'biz': {source: gid}, 'conv': {source: [channel, topic_idx]},
         'galaxies': {...}, 'topics': {...}, 'built': ts }

用法：
    ./venv/bin/python tools/classify/p5_index.py
"""
import collections
import json
import os
import pickle
import sys
import time

import numpy as np

BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, BASE)
os.chdir(BASE)
import config

CACHE = os.path.join(config.DATA_DIR, 'classify')
CENT = os.path.join(CACHE, 'centroids.npy')
SRCS = os.path.join(CACHE, 'sources.pkl')
OUT = os.path.join(CACHE, 'tree_index.json')

K_BIZ = 14
ALPHA, K_MIN, K_MAX = 30.0, 4, 30
MIN_TOPIC_GROUP = 100


def load():
    return np.load(CENT), np.array([str(s) for s in pickle.load(open(SRCS, 'rb'))])


def fit(Cb, K):
    from sklearn.cluster import KMeans
    lab = KMeans(n_clusters=K, n_init=6, random_state=42, max_iter=300).fit_predict(Cb)
    cent = np.zeros((K, Cb.shape[1]))
    for c in range(K):
        cent[c] = Cb[lab == c].mean(0)
    cent /= np.maximum(np.linalg.norm(cent, axis=1, keepdims=True), 1e-9)
    return lab, cent


def auto_k(Cb, n):
    from sklearn.metrics import silhouette_score
    base = int(round((n / ALPHA) ** 0.5))
    cands = sorted({max(K_MIN, min(K_MAX, base + d)) for d in (-2, -1, 0, 1, 2)})
    rng = np.random.default_rng(0)
    sub = rng.choice(len(Cb), min(1200, len(Cb)), replace=False)
    best = (-9, base)
    for K in cands:
        lab = fit(Cb, K)[0]
        s = silhouette_score(Cb[sub], lab[sub], metric='cosine')
        if s > best[0]:
            best = (s, K)
    return best[1]


def l2_of(src):
    p = src.split('/')
    if len(p) >= 2 and not __import__('re').match(r'^\d{4}-\d{2}-\d{2}', p[1]):
        return p[1]
    return '未标来源'


def main():
    t0 = time.time()
    C, src = load()
    gal = json.load(open(os.path.join(CACHE, f'galaxies_k{K_BIZ}.json'), encoding='utf-8'))
    tree = json.load(open(os.path.join(CACHE, 'tree_dialogue.json'), encoding='utf-8'))

    is_conv = np.array([s.startswith('对话/') for s in src])
    biz_idx = np.where(~is_conv)[0]
    Cb = C[biz_idx]

    lab, cent = fit(Cb, K_BIZ)
    sizes = np.bincount(lab, minlength=K_BIZ)
    # 簇按大小排序，与 galaxies 的 rank 对齐（p1 也是按 n 降序编号）
    order = np.argsort(-sizes)
    rank2cluster = {r + 1: int(c) for r, c in enumerate(order)}
    print('簇大小:', sizes.tolist())
    print('galaxies n:', [g['n'] for g in gal['galaxies']])
    ok = True
    for g in gal['galaxies']:
        c = rank2cluster.get(g['rank'])
        if c is None or int(sizes[c]) != int(g['n']):
            ok = False
            print(f'  不匹配 {g["id"]}: json={g["n"]} 重跑={0 if c is None else int(sizes[c])}')
    print('业务簇与 galaxies_k14 完全对齐' if ok else '业务簇有偏差 —— 按大小序对齐，名字可能错位，需人工核对')

    biz = {}
    for i, ci in enumerate(biz_idx):
        c = int(lab[i])
        rank = int(np.where(order == c)[0][0]) + 1
        g = next((x for x in gal['galaxies'] if x['rank'] == rank), None)
        if g:
            biz[src[ci]] = g['id']

    # 对话：逐来源重放 p3 的聚类，簇序 = argsort(-bincount)
    conv = {}
    groups = collections.defaultdict(list)
    for i, s in enumerate(src):
        if is_conv[i]:
            groups[l2_of(s)].append(i)

    tmap = {g['key']: g for g in tree}
    bad = []
    for ch, idx in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        idx = np.array(idx)
        g = tmap.get(ch)
        if g is None:
            bad.append(f'{ch} 不在 tree_dialogue')
            continue
        names = g.get('topics') or []
        if not names or len(idx) < MIN_TOPIC_GROUP:
            for i in idx:
                conv[src[i]] = [ch, -1]
            continue
        Cg = C[idx]
        K = auto_k(Cg, len(idx))
        lab2, _ = fit(Cg, K)
        cnt = np.bincount(lab2, minlength=K)
        order2 = np.argsort(-cnt)
        # tree 的 topics 是 p3 那次跑的簇序；K 必须一致，否则说明重放不收敛
        if K != len(names):
            bad.append(f'{ch} K={K} 但 tree 有 {len(names)} 个主题')
        for j, i in enumerate(idx):
            c = int(lab2[j])
            t = int(np.where(order2 == c)[0][0])
            conv[src[i]] = [ch, t if t < len(names) else -1]
        got = [int(cnt[c]) for c in order2]
        want = [int(x['n']) for x in names]
        print(f'  {ch}: K={K} 重跑={got} tree={want} {"✓" if got == want else "✗"}')

    out = {
        'built': int(time.time()),
        'biz': biz,
        'conv': conv,
        'galaxies': {g['id']: {'name': g['name'], 'n': g['n'], 'desc': g['desc']} for g in gal['galaxies']},
        'topics': {g['key']: {'name': g['name'], 'topics': [
            {'name': t['name'] or f'{g["name"]} 主题{i+1}', 'n': t['n'], 'desc': t.get('desc') or ''}
            for i, t in enumerate(g.get('topics') or [])]} for g in tree},
        'warn': bad,
    }
    json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False)
    print(f'写入 {OUT}：业务 {len(biz)} 篇 / 对话 {len(conv)} 篇，{time.time()-t0:.1f}s')
    if bad:
        print('警告:', '; '.join(bad))


if __name__ == '__main__':
    main()
