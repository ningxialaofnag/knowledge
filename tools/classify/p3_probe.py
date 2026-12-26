#!/usr/bin/env python3
"""P3 摸底：对话记录三层结构 + 一条查询路径（只读，不改库）。

用户口径（2026-12-11）：
    一级 = 对话记录
    二级 = 来源客户端（DSH / 豆包 / 终端 / 网页 / 小米 / 企微 / 飞书）
    三级 = 主题（能分就分，分不出来就不分，也可以按日期）

用法：
    ./venv/bin/python tools/classify/p3_probe.py --tree
    ./venv/bin/python tools/classify/p3_probe.py --tree --no-llm     # 只分区、不起名（快）
    ./venv/bin/python tools/classify/p3_probe.py --query 知识中枢部署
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
ALPHA, K_MIN, K_MAX = 30.0, 4, 30

CH_NAME = {'dsh': 'DSH', '终端': '终端', 'xiaomi': '小米', '网页': '网页',
           '豆包': '豆包', '企微': '企微', '飞书': '飞书'}


def load():
    return np.load(CENT), np.array([str(s) for s in pickle.load(open(SRCS, 'rb'))])


def l2_of(src):
    """对话/<channel>/... → channel；对话/2026-08-05 这种没客户端 → 未标来源"""
    p = src.split('/')
    if len(p) >= 2 and not re.match(r'^\d{4}-\d{2}-\d{2}', p[1]):
        return p[1]
    return '未标来源'


def date_of(src):
    m = re.search(r'(\d{4}-\d{2}(?:-\d{2})?)', src)
    return m.group(1) if m else ''


def ask_llm(prompt, max_tokens=1600):
    import llm_client as L
    for _ in range(3):
        try:
            r = L.chat([{'role': 'user', 'content': prompt}], temperature=0.2,
                       max_tokens=max_tokens, retries=2)
        except Exception as e:      # 上游偶发 500，这里重试；别让一次抖动弄丢整轮命名
            print(f'  LLM 异常，重试：{str(e)[:80]}', file=sys.stderr)
            time.sleep(5)
            continue
        if r and r.strip():
            return r.strip()
        max_tokens *= 2
    return ''


def texts_for(sources):
    import lancedb
    import config
    t = lancedb.connect(config.DB_DIR).open_table('documents')
    tb = t.to_arrow().select(['source', 'chunk_idx', 'text'])
    want = set(sources)
    acc = collections.defaultdict(list)
    for s, i, x in zip(tb['source'].to_pylist(), tb['chunk_idx'].to_pylist(), tb['text'].to_pylist()):
        if s in want:
            acc[s].append((i, x or ''))
    return {s: ''.join(x for _, x in sorted(v))[:400] for s, v in acc.items()}


def name_topic(snips, n):
    lines = '\n'.join(f'- {s}' for s in snips)
    prompt = f"""下面是一批个人 AI 助手的历史会话（同一来源客户端，共 {n} 个会话），下面是代表会话的开头：
{lines}

这组会话的共同主题是什么？起一个 4-8 字的中文主题名（例：知识中枢部署、公文写作、日程提醒、
定时任务值守、文件整理）。禁止"其他/杂项/综合/会话/对话/记录"这类空名。

只输出 JSON：
{{"name":"四到八字","desc":"12-25 字一句话"}}"""
    raw = ask_llm(prompt)
    try:
        d = json.loads(re.search(r'\{.*\}', raw, re.S).group(0))
        return d['name'].strip(), d['desc'].strip()
    except Exception:
        return (raw[:16].replace('\n', ' ') or '（命名失败）'), ''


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
    return best[1], best[0]


def build_tree(no_llm=False, min_group=100):
    C, src = load()
    keep = np.array([s.startswith('对话/') for s in src])
    Cd, sd = C[keep], src[keep]
    groups = collections.defaultdict(list)
    for i, s in enumerate(sd):
        groups[l2_of(s)].append(i)

    tree = []
    for ch, idx in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        g = {'name': CH_NAME.get(ch, ch), 'key': ch, 'n': len(idx), 'topics': [],
             'dates': collections.Counter(date_of(sd[i])[:7] for i in idx)}
        if len(idx) >= min_group:
            Cg = Cd[idx]
            K, sil = auto_k(Cg, len(idx))
            lab, cent = fit(Cg, K)
            sim = Cg @ cent.T
            txt = texts_for([sd[i] for i in idx])
            rng = np.random.default_rng(7)
            order = np.argsort(-np.bincount(lab))
            for rank, c in enumerate(order, 1):
                sub = np.where(lab == c)[0]
                near = sub[np.argsort(-sim[sub, c])][:6]
                spare = np.setdiff1d(sub, near, assume_unique=True)
                pick = rng.choice(spare, size=min(6, len(spare)), replace=False) if len(spare) else []
                snips = [re.sub(r'\s+', ' ', txt.get(sd[idx[i]], ''))[:120] for i in list(near) + list(pick)]
                nm, ds = ('', '') if no_llm else name_topic(snips, len(sub))
                g['topics'].append({'name': nm, 'n': int(len(sub)), 'desc': ds,
                                    'dates': collections.Counter(date_of(sd[idx[i]])[:7] for i in sub)})
                if not no_llm:
                    print(f'  {ch:6s} [{rank:2d}/{K}] {len(sub):5d}  {nm}', file=sys.stderr)
            g['k'] = K
            g['sil'] = round(float(sil), 3)
        tree.append(g)
    return tree, sd, Cd, src


def show_tree(tree):
    tot = sum(g['n'] for g in tree)
    print(f'\n## 对话记录 = {tot} 个会话，{len(tree)} 个来源\n')
    print('| 一级 | 二级（来源） | 会话数 | 占比 | 三级（主题） | 时间跨度 |')
    print('|---|---|---|---|---|---|')
    for g in tree:
        dates = sorted(g['dates'])
        span = f'{dates[0]}~{dates[-1]}' if dates else '-'
        if g['topics']:
            t3 = '、'.join(f"{t['name'] or '（未命名）'}({t['n']})" for t in g['topics'] if t['n'] >= 20)
            if not t3:
                t3 = f"{g['k']} 个（均 <20 会话）"
        else:
            t3 = f'不细分（仅 {g["n"]} 个），按日期'
        print(f'| 对话记录 | **{g["name"]}** | {g["n"]} | {g["n"]/tot*100:.1f}% | {t3} | {span} |')


def show_query(tree, sd, Cd, kw):
    """按名字/主题找一条路径：主题 → 来源 → 会话 → 日期 → 相邻主题。"""
    print(f'\n## 查询：{kw}\n')
    hit = []
    for g in tree:
        for t in g['topics']:
            if kw in (t['name'] or ''):
                hit.append((g['name'], t))
    if not hit:
        print('三级主题里没有匹配；下单子主题时可在检索里命中，这里只演示结构查询。')
        return
    for src_name, t in hit:
        ds = sorted(t['dates'])
        print(f'- 路径：**对话记录 / {src_name} / {t["name"]}** —— {t["n"]} 个会话，'
              f'{ds[0]}~{ds[-1]}（{len(ds)} 个月）')
        print(f'  说明：{t["desc"]}')
        print(f'  按月：' + '、'.join(f'{d} {n} 个' for d, n in sorted(t['dates'].items())))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tree', action='store_true')
    ap.add_argument('--query', default='')
    ap.add_argument('--no-llm', action='store_true')
    a = ap.parse_args()
    tree, sd, Cd, src = build_tree(a.no_llm)
    if a.tree:
        show_tree(tree)
        p = os.path.join(CACHE, 'tree_dialogue.json')
        json.dump(tree, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=dict)
        print(f'\n写入 {p}', file=sys.stderr)
    if a.query:
        show_query(tree, sd, Cd, a.query)


if __name__ == '__main__':
    main()
