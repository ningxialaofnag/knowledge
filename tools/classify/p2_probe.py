#!/usr/bin/env python3
"""P2 摸底：k 不固定 + 对话记录二级分层（只读，不改库）。

三件事，对应三条口径：
  1) 星系数不固定：auto_k(n) 按语料规模给候选，再用轮廓系数选，n 涨 k 涨。
  2) 名字可改、AI 重名也无所谓：名字只显示，机器侧认 name_ai。
  3) 对话记录是"一类信息"：顶层一个«对话记录»星系，下面再分 N 个主题子类。

用法：
    ./venv/bin/python tools/classify/p2_probe.py --dialogues     # 3,820 篇会话 → 子类
    ./venv/bin/python tools/classify/p2_probe.py --business      # 业务文档动态 k
    ./venv/bin/python tools/classify/p2_probe.py --carry         # k 变了名字怎么接上
    ./venv/bin/python tools/classify/p2_probe.py --growth        # 规模→k 映射表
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

ALPHA = 30.0        # k = sqrt(n / ALPHA)：每 30 篇≈1 个星系
K_MIN, K_MAX = 6, 40
MATCH_COS = 0.90    # k 变了以后，老星系质心与新质心的余弦 ≥ 此值即认为"还是那个星系"


def load():
    C = np.load(CENT)
    src = pickle.load(open(SRCS, 'rb'))
    return C, np.array([str(s) for s in src])


def texts_for(sources=None):
    """source -> 前 400 字（按 chunk 顺序拼），只取需要的。"""
    import lancedb
    import config
    t = lancedb.connect(config.DB_DIR).open_table('documents')
    tb = t.to_arrow().select(['source', 'chunk_idx', 'text'])
    src = tb['source'].to_pylist()
    ci = tb['chunk_idx'].to_pylist()
    tx = tb['text'].to_pylist()
    want = set(sources) if sources is not None else None
    order = collections.defaultdict(list)
    for s, i, x in zip(src, ci, tx):
        if want is None or s in want:
            order[s].append((i, x or ''))
    out = {}
    for s, rows in order.items():
        rows.sort()
        out[s] = ''.join(x for _, x in rows)[:400]
    return out


def auto_k(Cb, n, lo=K_MIN, hi=K_MAX, sample=1500, verbose=True):
    """规模给候选，轮廓系数定夺。返回 (k, 表)。"""
    base = int(round((n / ALPHA) ** 0.5))
    cands = sorted({max(lo, min(hi, base + d)) for d in (-2, -1, 0, 1, 2)})
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score
    rng = np.random.default_rng(0)
    sub = rng.choice(len(Cb), min(sample, len(Cb)), replace=False)
    rows = []
    best = (-9, base)
    for K in cands:
        lab = KMeans(n_clusters=K, n_init=6, random_state=42, max_iter=300).fit_predict(Cb)
        s = silhouette_score(Cb[sub], lab[sub], metric='cosine')
        rows.append((K, s))
        if s > best[0]:
            best = (s, K)
        if verbose:
            print(f'  k={K:2d}  轮廓系数={s:.3f}', file=sys.stderr)
    return best[1], rows


def fit(Cb, K):
    from sklearn.cluster import KMeans
    lab = KMeans(n_clusters=K, n_init=6, random_state=42, max_iter=300).fit_predict(Cb)
    cent = np.zeros((K, Cb.shape[1]))
    for c in range(K):
        cent[c] = Cb[lab == c].mean(0)
    cent /= np.maximum(np.linalg.norm(cent, axis=1, keepdims=True), 1e-9)
    return lab, cent


def ask_llm(prompt, max_tokens=1600):
    import llm_client as L
    for _ in range(3):
        r = L.chat([{'role': 'user', 'content': prompt}],
                   temperature=0.2, max_tokens=max_tokens, retries=2)
        if r and r.strip():
            return r.strip()
        max_tokens *= 2
    return ''


def name_cluster(snips, n, path_hint, kind):
    lines = '\n'.join(f'- {s}' for s in snips)
    if kind == 'dialogue':
        prompt = f"""下面是个人 AI 助手的历史会话记录（按主题聚出来的一类，共 {n} 个会话），
来自路径：{path_hint}。每个会话是用户和助手的一次多轮对话，下面是若干代表会话的开头：
{lines}

请概括这组会话在聊什么，起一个 4-8 字的中文主题名（例：知识中枢开发、服务器运维、
文件整理归档、图片生成、公文排版、网络配置、数据备份）。
禁止"其他/杂项/综合/会话/对话/记录"这类空名。

只输出 JSON：
{{"name":"四到八字","desc":"12-25 字一句话"}}"""
    else:
        prompt = f"""下面是从企业知识库（国电电力/国家能源集团信息化与数字化部门资料）聚出的一组文档，共 {n} 篇。
主要目录：{path_hint}
代表文档：
{lines}

请给这组文档起一个业务主题名：4-8 个汉字的名词短语，像真人在归档时写的分类名。
禁止用"其他/杂项/综合/文档/资料"这类空名。

只输出这个 JSON，不要解释：
{{"name":"四到八字","desc":"12-25 字一句话"}}"""
    raw = ask_llm(prompt)
    try:
        d = json.loads(re.search(r'\{.*\}', raw, re.S).group(0))
        return d['name'].strip(), d['desc'].strip()
    except Exception:
        return (raw[:16].replace('\n', ' ') or '（命名失败）'), ''


def run_dialogues():
    C, src = load()
    keep = np.array([s.startswith('对话/') for s in src])
    Cd, sd = C[keep], src[keep]
    n = len(sd)
    print(f'对话文档 {n} 篇', file=sys.stderr)
    t0 = time.time()
    K, rows = auto_k(Cd, n)
    print(f'自动选 k={K}（{time.time() - t0:.0f}s）', file=sys.stderr)
    lab, cent = fit(Cd, K)
    sim = Cd @ cent.T
    txt = texts_for(sd)
    rng = np.random.default_rng(7)
    order = np.argsort(-np.bincount(lab))
    out = []
    for rank, c in enumerate(order, 1):
        idx = np.where(lab == c)[0]
        near = idx[np.argsort(-sim[idx, c])][:6]
        spare = np.setdiff1d(idx, near, assume_unique=True)
        pick = rng.choice(spare, size=min(6, len(spare)), replace=False) if len(spare) else []
        snips = []
        for i in list(near) + list(pick):
            s = sd[i]
            body = re.sub(r'\s+', ' ', txt.get(s, ''))[:150]
            snips.append(f'{s} | {body}')
        paths = '、'.join(d for d, _ in collections.Counter(
            '/'.join(sd[i].split('/')[:2]) for i in idx).most_common(3))
        name, desc = name_cluster(snips, len(idx), paths, 'dialogue')
        chars = int(sum(len(txt.get(s, '')) for s in sd[idx]))
        out.append({'rank': rank, 'id': f'd{rank:02d}', 'n': int(len(idx)),
                    'name': name, 'desc': desc, 'paths': paths,
                    'samples': [sd[i] for i in near[:3]]})
        print(f'[{rank:2d}/{K}] {len(idx):5d} 会话  {name}', file=sys.stderr)

    path = os.path.join(CACHE, f'dialogues_k{K}.json')
    json.dump({'k': K, 'n': n, 'alpha': ALPHA, 'k_sweep': rows,
               'subs': out}, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('\n## 对话记录下的子类（实测）\n')
    print('| # | 子类名（AI 原名） | 会话数 | 描述 |\n|---|---|---|---|')
    for o in out:
        print(f"| {o['rank']} | **{o['name']}** | {o['n']} | {o['desc']} |")
    print(f'\n合计 {sum(o["n"] for o in out)}；写入 {path}', file=sys.stderr)


def run_business():
    C, src = load()
    keep = np.array([not s.startswith('对话/') for s in src])
    Cb = C[keep]
    K, rows = auto_k(Cb, len(Cb))
    print(f'业务文档 {len(Cb)} 篇 → 自动 k={K}')
    for k, s in rows:
        print(f'  k={k:2d}  {s:.3f}')


def run_growth():
    print('| 文档数 | 公式 k=√(n/30) | 实际取 k |\n|---|---|---|')
    for n in (1000, 3000, 5857, 10000, 20000, 50000, 100000, 300000):
        base = int(round((n / ALPHA) ** 0.5))
        print(f'| {n:,} | {base} | {max(K_MIN, min(K_MAX, base))} |')


def run_carry():
    """k 变了（12→18），用户改过的名字怎么接到新星系上。"""
    C, src = load()
    keep = np.array([not s.startswith('对话/') for s in src])
    Cb, sb = C[keep], src[keep]
    old = json.load(open(os.path.join(CACHE, 'galaxies_k12.json'), encoding='utf-8'))['galaxies']
    lab12, cent12 = fit(Cb, 12)
    lab18, cent18 = fit(Cb, 18)
    S = cent12 @ cent18.T
    used, carried = set(), []
    for o in old:
        sims = S[o['cluster']].copy()
        sims[list(used)] = -9
        j = int(np.argmax(sims))
        if sims[j] >= MATCH_COS:
            used.add(j)
            carried.append((o['name'], o['cluster'], j, float(sims[j])))
    print(f'k=12 → k=18：12 个老星系里 {len(carried)} 个接上了原名字（余弦≥{MATCH_COS}）')
    for name, i, j, s in carried:
        print(f'  {name:12s} g{i:02d} → g{j:02d}  {s:.3f}')
    print(f'  新增 {18 - len(carried)} 个星系（无老名字可接，AI 重新起名）')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dialogues', action='store_true')
    ap.add_argument('--business', action='store_true')
    ap.add_argument('--carry', action='store_true')
    ap.add_argument('--growth', action='store_true')
    a = ap.parse_args()
    if a.dialogues:
        run_dialogues()
    elif a.business:
        run_business()
    elif a.carry:
        run_carry()
    elif a.growth:
        run_growth()
    else:
        ap.error('选一个：--dialogues / --business / --carry / --growth')


if __name__ == '__main__':
    main()
