# ruff: noqa: E501, E702, F841, I001
#!/usr/bin/env python3
"""图谱坐标：在服务端算好力学布局，前端直接画。

为什么要有这个模块（2026-12-10）：
  布局是 260 轮迭代，前端 JS 实测 **899ms**（1160 点 / 4200 边，桌面；手机更久）。
  用户的原话是「打开这个页面非常卡，第一下最卡」—— 这 0.9~2 秒就花在这里。
  布局只跟数据有关、跟视口无关，所以挪到服务端：算一次、缓存住、随数据一起发。
  前端拿到 x/y 就直接画，首屏从 ~1s 降到 ~100ms，且手机和电脑长得一样。

口径与 templates/graph2d.html 的 layout() 完全一致（同一套常数、同一个种子）：
  全局排斥（96px 内，2100/d²，上限 3.4）+ 沿真实连线吸引（目标 46+26/min(3,w)）
  + 轻微向心（0.0022）+ 速度阻尼 .58。唯一差异是牛顿迭代的求和顺序（浮点末位），
  所以同一份数据算出来的图与前端算的几乎重合 —— 先用它，前端的 layout() 只做兜底。
"""
import numpy as np
from scipy.spatial import cKDTree

SEED = 20261209
REP_R = 96.0                 # 排斥只在 96px 内算（网格 cell = 96）
REP_D2 = REP_R * REP_R       # 9216
REP_K = 2100.0
REP_CAP = 3.4
CENTER_K = 0.0022
DAMP = 0.58
LINK_K = 0.035
MAX_STEP = 9.0


def _lcg(seed, count):
    """复刻前端 rnd(seed) 的 LCG，保证初始落点和旧版一致。"""
    s = np.uint64(seed)
    out = np.empty(count, dtype=np.float64)
    mul = np.uint64(1664525)
    add = np.uint64(1013904223)
    mask = np.uint64(0xFFFFFFFF)
    for i in range(count):
        s = (s * mul + add) & mask
        out[i] = float(s) / 4294967296.0
    return out


def compute(nodes, links, steps=None):
    """返回 [(x, y), ...]，与 nodes 同序；退化数据返回 None。"""
    n = len(nodes)
    if n < 2:
        return None
    steps = steps or (260 if n > 700 else 320)
    pos = {nd['id']: i for i, nd in enumerate(nodes)}

    # 与前端 build() 同口径：去重（无向）、跳过自环/缺端
    seen = set()
    ai, bi, wi = [], [], []
    for e in links:
        a, b = e.get('from'), e.get('to')
        if a not in pos or b not in pos or a == b:
            continue
        k = (a, b) if a < b else (b, a)
        if k in seen:
            continue
        seen.add(k)
        ai.append(pos[a]); bi.append(pos[b])
        try:
            wi.append(float(e.get('w') or 1))
        except (TypeError, ValueError):
            wi.append(1.0)
    ai = np.asarray(ai, dtype=np.int32)
    bi = np.asarray(bi, dtype=np.int32)
    w = np.asarray(wi, dtype=np.float64)

    rnd = _lcg(SEED, n * 2)
    ang = rnd[0::2] * (2 * np.pi)
    rad = 120.0 + np.sqrt(rnd[1::2]) * 520.0
    x = (np.cos(ang) * rad).astype(np.float64)
    y = (np.sin(ang) * rad).astype(np.float64)
    vx = np.zeros(n)
    vy = np.zeros(n)

    target = 46.0 + 26.0 / np.minimum(3.0, w) if len(ai) else np.zeros(0)

    for it in range(steps):
        alpha = 1.0 - it / steps
        # —— 排斥：只取 96px 内的点对（与前端网格同口径），稀疏后一次约 3ms
        tree = cKDTree(np.column_stack((x, y)))
        pairs = tree.query_pairs(REP_R, output_type='ndarray')
        pi, pj = pairs[:, 0], pairs[:, 1]
        if len(pi):
            dx = x[pi] - x[pj]
            dy = y[pi] - y[pj]
            d2 = dx * dx + dy * dy
            np.maximum(d2, 1e-4, out=d2)
            d = np.sqrt(d2)
            f = REP_K / d2
            np.minimum(f, REP_CAP, out=f)     # 近距离力封顶，避免数值爆掉
            f *= alpha / d
            fx = dx * f
            fy = dy * f
            vx += np.bincount(pi, weights=fx, minlength=n)
            vx -= np.bincount(pj, weights=fx, minlength=n)
            vy += np.bincount(pi, weights=fy, minlength=n)
            vy -= np.bincount(pj, weights=fy, minlength=n)
        # —— 向心
        vx -= x * CENTER_K * alpha
        vy -= y * CENTER_K * alpha
        # —— 连线弹簧
        if len(ai):
            ux = x[bi] - x[ai]
            uy = y[bi] - y[ai]
            ud = np.sqrt(ux * ux + uy * uy)
            ud = np.where(ud < 0.01, 0.01, ud)
            sf = (ud - target) / ud * LINK_K * alpha
            gx = ux * sf
            gy = uy * sf
            np.add.at(vx, ai, gx); np.add.at(vy, ai, gy)
            np.add.at(vx, bi, -gx); np.add.at(vy, bi, -gy)
        # —— 积分：只夹「这一步走多远」，速度本身不夹（与前端 n.x += clamp(vx) 一致，
        #    先夹速度再阻尼会让轨迹和旧版分叉，实测 260 轮后点位置差到 370px）
        x += np.clip(vx, -MAX_STEP, MAX_STEP)
        y += np.clip(vy, -MAX_STEP, MAX_STEP)
        vx *= DAMP; vy *= DAMP

    return [(float(round(x[i], 1)), float(round(y[i], 1))) for i in range(n)]
