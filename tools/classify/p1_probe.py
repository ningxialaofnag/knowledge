#!/usr/bin/env python3
"""P1 摸底：把文档聚成星系，并让模型给每个星系起名（只读，不改库）。

用法：
    ./venv/bin/python tools/classify/p1_probe.py --k 14
    ./venv/bin/python tools/classify/p1_probe.py --k 16 --no-llm          # 只聚类不起名（快）
    ./venv/bin/python tools/classify/p1_probe.py --sweep 10 12 14 16 18   # 跑轮廓系数选 k

输出：
    data/classify/centroids.npy      每篇文档的质心（首次算完缓存，之后秒开）
    data/classify/sources.pkl        质心对应的 source 列表
    data/classify/galaxies_k<K>.json 聚类 + 命名结果
    stdout                           Markdown 表格（直接贴给人看）

口径（重要）：
    --exclude-prefix 对话/  把会话日志排除在"业务文档"之外。实测 9,674 篇里有 3,817 篇是会话，
    混在一起聚，星图上一半的星系会是"2026-12-08"这种名字。
"""
import argparse
import collections
import json
import os
import pickle
import re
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


def build_centroids(force=False):
    """文档质心 = 该文档所有 chunk 向量的加权均值（chunk 0 权重 3）。

    不重读原文：向量库里已有 10 万个 chunk 向量，这里只是做一次 numpy 归并（约 3 秒）。
    """
    if not force and os.path.exists(CENT) and os.path.exists(SRCS):
        return np.load(CENT), pickle.load(open(SRCS, 'rb'))

    import lancedb
    import config
    os.makedirs(CACHE, exist_ok=True)
    db = lancedb.connect(config.DB_DIR)
    t = db.open_table('documents')

    df = t.to_arrow().select(['source', 'chunk_idx']).to_pandas()
    col = t.to_arrow().select(['vector']).column('vector').combine_chunks()
    V = col.flatten().to_numpy(zero_copy_only=False).astype(np.float32).reshape(len(col), -1)

    src = df['source'].to_numpy()
    ci = df['chunk_idx'].to_numpy().astype(np.int32)
    uniq, inv = np.unique(src, return_inverse=True)
    w = np.where(ci == 0, 3.0, 1.0)
    acc = np.zeros((len(uniq), V.shape[1]))
    wsum = np.zeros(len(uniq))
    np.add.at(acc, inv, V.astype(np.float64) * w[:, None])
    np.add.at(wsum, inv, w)
    C = (acc / np.maximum(wsum, 1e-9)[:, None]).astype(np.float32)
    n = np.linalg.norm(C, axis=1, keepdims=True)
    n[n == 0] = 1
    C /= n
    np.save(CENT, C)
    pickle.dump(uniq, open(SRCS, 'wb'))
    return C, uniq


def ask_llm(prompt, max_tokens=1200, retries=2):
    """调模型；content 为空就加倍 max_tokens 重试。

    踩过的坑：deepseek-v4-flash 是推理模型，max_tokens 给小了会全花在 reasoning_content 上，
    content 返回空串——不报错，静默失败。
    """
    import llm_client as L
    for _ in range(3):
        r = L.chat([{'role': 'user', 'content': prompt}],
                   temperature=0.2, max_tokens=max_tokens, retries=retries)
        if r and r.strip():
            return r.strip()
        max_tokens *= 2
    return ''


def name_cluster(files, n, dirs):
    lines = '\n'.join(f'- {f}' for f in files)
    prompt = f"""下面是从企业知识库（国电电力/国家能源集团信息化与数字化部门资料）聚出的一组文档，共 {n} 篇。
主要目录：{'、'.join(dirs)}
代表文件名（最近质心 + 随机抽样，各一半）：
{lines}

请给这组文档起一个业务主题名：4-8 个汉字的名词短语，像真人在归档时写的分类名
（例：项目立项审批、技术方案、工作总结、党建学习）。
禁止用"其他/杂项/综合/文档/资料"这类空名；若确实杂，用其最主要的共同点。

只输出这个 JSON，不要解释：
{{"name":"四到八字","desc":"12-25 字一句话"}}"""
    raw = ask_llm(prompt)
    try:
        d = json.loads(re.search(r'\{.*\}', raw, re.S).group(0))
        return d['name'].strip(), d['desc'].strip()
    except Exception:
        return (raw[:16].replace('\n', ' ') or '（命名失败）'), ''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--k', type=int, default=14)
    ap.add_argument('--sweep', type=int, nargs='*', default=None,
                    help='只评估这些 k 的轮廓系数，不起名')
    ap.add_argument('--exclude-prefix', default='对话/')
    ap.add_argument('--no-llm', action='store_true')
    ap.add_argument('--nearest', type=int, default=5, help='每簇取几篇最近质心')
    ap.add_argument('--random', type=int, default=6, help='每簇再随机抽几篇')
    ap.add_argument('--force', action='store_true', help='强制重算质心')
    args = ap.parse_args()

    C, src = build_centroids(args.force)
    keep = np.array([not str(s).startswith(args.exclude_prefix) for s in src])
    Cb, sb = C[keep], src[keep]
    print(f'文档总数 {len(src)}；排除 {args.exclude_prefix} 后业务文档 {len(sb)} 篇', file=sys.stderr)

    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score

    if args.sweep:
        for K in args.sweep:
            lab = KMeans(n_clusters=K, n_init=6, random_state=42, max_iter=300).fit_predict(Cb)
            sub = np.random.default_rng(0).choice(len(Cb), min(2000, len(Cb)), replace=False)
            s = silhouette_score(Cb[sub], lab[sub], metric='cosine')
            cnt = np.sort(np.bincount(lab))[::-1]
            print(f'k={K:2d}  轮廓系数={s:.3f}  最大簇={cnt[0]}  最小簇={cnt[-1]}')
        return

    K = args.k
    t0 = time.time()
    lab = KMeans(n_clusters=K, n_init=6, random_state=42, max_iter=300).fit_predict(Cb)
    cent = np.zeros((K, Cb.shape[1]))
    for c in range(K):
        cent[c] = Cb[lab == c].mean(0)
    cent /= np.maximum(np.linalg.norm(cent, axis=1, keepdims=True), 1e-9)
    sim = Cb @ cent.T
    print(f'聚类完成 k={K}  用时 {time.time() - t0:.1f}s', file=sys.stderr)

    rng = np.random.default_rng(7)
    order = np.argsort(-np.bincount(lab))
    out = []
    for rank, c in enumerate(order, 1):
        idx = np.where(lab == c)[0]
        nearest = idx[np.argsort(-sim[idx, c])][:args.nearest]
        spare = np.setdiff1d(idx, nearest, assume_unique=True)
        pick = rng.choice(spare, size=min(args.random, len(spare)), replace=False) if len(spare) else []
        files = [os.path.basename(str(sb[i])) for i in list(nearest) + list(pick)]
        dirs = [d for d, _ in collections.Counter(
            os.path.dirname(str(sb[i])).split('/')[0] for i in idx).most_common(4)]

        name, desc = ('', '')
        if not args.no_llm:
            tt = time.time()
            name, desc = name_cluster(files, len(idx), dirs)
            print(f'[{rank:2d}/{K}] {len(idx):5d} 篇  {name}  ({time.time() - tt:.1f}s)', file=sys.stderr)

        # 版本/副本膨胀：去掉版本串后剩几个不同名字
        base = {re.sub(r'[-_ ]?[Vv]?\d+(\.\d+)*-?', '', os.path.basename(str(sb[i]))) for i in idx}
        out.append({
            'rank': rank, 'cluster': int(c), 'id': f'g{rank:02d}', 'n': int(len(idx)),
            'name': name, 'desc': desc, 'dirs': dirs,
            'nearest': [os.path.basename(str(sb[i])) for i in nearest[:3]],
            'distinct_names': len(base),
        })

    path = os.path.join(CACHE, f'galaxies_k{K}.json')
    json.dump({'k': K, 'excluded': args.exclude_prefix, 'doc_total': int(len(sb)),
               'galaxies': out}, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print(f'\n| # | 星系名（AI 原名） | 篇数 | 描述 |\n|---|---|---|---|')
    for o in out:
        print(f"| {o['rank']} | **{o['name']}** | {o['n']} | {o['desc']} |")
    print(f'\n合计 {sum(o["n"] for o in out)} 篇；结果写入 {path}', file=sys.stderr)


if __name__ == '__main__':
    main()
