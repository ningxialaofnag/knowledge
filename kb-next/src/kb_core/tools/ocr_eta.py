# 由 scripts/extract_kb_core.py 从 rag-stack/tools/ocr_eta.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""ocr_eta.py — 估算 OCR 队列还要跑多久。

为什么按「页」不按「份」：队列里 1 页的发票 65 秒、10 页的扫描报告 11 分钟，
按份数外推会把 9 小时说成 4 小时（2026-12-06 实测：doctor 的份数估算法
显示 4.4 小时，而 shard2 单是 490 页就要 9 小时）。页数是与耗时近线性相关的量。

数据来源：
  - 队列 data/ocr_queue.json 的 items[rel]['pages']（入库时数过的页数）
  - 本轮各分片状态 data/bulk_ingest_state.shardN.json 的 ocr_pages / started_at

口径：
  - 单文件最多识别 OCR_MAX_PAGES 页，所以每份按 min(pages, 上限) 计
  - 速率取「本轮已识别的页数 ÷ 本轮已跑的分钟数」，刚起步（<3 分钟或 0 页）不外推
  - 多个分片是并行跑的，所以总速率 = 各分片速率之和（不是相加页数再除最大时间）
"""


def capped_pages(item, max_pages):
    """一份文件最多会识别多少页。"""
    try:
        n = int((item or {}).get('pages') or 1)
    except (TypeError, ValueError):
        n = 1
    n = max(n, 1)
    try:
        cap = int(max_pages or 0)
    except (TypeError, ValueError):
        cap = 0
    return min(n, cap) if cap > 0 else n


def pending_pages(queue_items, max_pages=10, indexed=()):
    """队列里还没入库的那些文件，一共还要识别多少页。"""
    indexed = set(indexed or ())
    return sum(capped_pages(item, max_pages)
               for rel, item in (queue_items or {}).items()
               if rel not in indexed)


def shard_rate_pages(st, now=None):
    """份/分钟 -> 页/分钟。只看明确标了 running 且有 ocr_pages 的分片。"""
    from datetime import datetime
    if not isinstance(st, dict) or st.get('status') != 'running':
        return 0.0
    pages = int(st.get('ocr_pages') or 0)
    if pages <= 0:
        return 0.0
    try:
        started = datetime.fromisoformat(str(st.get('started_at')))
    except (TypeError, ValueError):
        return 0.0
    now = now or datetime.now()
    mins = (now - started).total_seconds() / 60.0
    if mins < 3:            # 刚起步，速率还不稳
        return 0.0
    return pages / mins


def estimate(states, queue_items, max_pages=10, indexed=(), shards_running=None, now=None):
    """返回估算结果 dict。

    keys: pending_pages / pending_files / rate_pages_per_min / eta_hours / mode
    mode: 'pages'（按页外推）| 'starting'（分片刚起）| 'idle'（没在跑）| 'empty'（队列空）
    """
    states = [s for s in (states or []) if isinstance(s, dict)]
    left_pages = pending_pages(queue_items, max_pages, indexed)
    left_files = len([r for r in (queue_items or {}) if r not in set(indexed or ())])
    rate = sum(shard_rate_pages(s, now=now) for s in states)
    out = {'pending_pages': left_pages, 'pending_files': left_files,
           'rate_pages_per_min': rate,
           'shards_running': shards_running if shards_running is not None
           else sum(1 for s in states if s.get('status') == 'running'),
           'eta_hours': None}
    if left_pages <= 0:
        out['mode'] = 'empty'
    elif rate <= 0:
        out['mode'] = 'idle' if not out['shards_running'] else 'starting'
    else:
        out['mode'] = 'pages'
        out['eta_hours'] = left_pages / rate / 60.0
    return out


def describe(est):
    """把估算结果写成 doctor 里那一行的人话。"""
    mode = est.get('mode')
    if mode == 'empty':
        return '已清空'
    if mode == 'idle':
        return f'未在跑（剩 {est["pending_files"]} 份 / {est["pending_pages"]} 页），等守护接手'
    if mode == 'starting':
        return f'刚起，速率待稳（剩 {est["pending_files"]} 份 / {est["pending_pages"]} 页）'
    h = est.get('eta_hours') or 0
    eta = '约 %.1f 小时' % h if h < 24 else '约 %.1f 天' % (h / 24)
    return ('%s（%.1f 页/分 × %d 分片, 剩 %d 页 / %d 份）'
            % (eta, est['rate_pages_per_min'], est['shards_running'],
               est['pending_pages'], est['pending_files']))
