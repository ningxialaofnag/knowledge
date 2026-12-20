# 由 scripts/extract_kb_core.py 从 rag-stack/writing_v2/convfetch.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""writing_v2.convfetch — 直接从指定来源、指定日期的对话记录里取素材。

为什么不能只靠向量检索再裁剪：用户说「你用这个豆包这两天跟我的对话，写个方案」，
旧实现拿整句话去全库做向量检索，召回来的是 DSH / 小蜜 / 终端 的对话块，
豆包那两天的 122 个块一个都没进来 —— 日期裁剪只是在错误的结果上再砍一刀，
于是「区间内命中 1 条、区间外补足 5 条」，写出来自然不是他要的东西。

这里的做法是反的：先按「来源 + 日期」把范围钉死，再在这个小范围里按相关度挑块。
范围只由用户的话决定（豆包 → 对话/豆包；这两天 → 2026-12-07~12-08），不猜。

对外只暴露三个函数：
  pick_source(text)  -> 来源路径前缀 or None
  fetch(src, since, until, topic, k) -> 素材列表（字段与 router 里的一致）
  available(src, since, until) -> (块数, 文档数)
"""
from __future__ import annotations

import os
import re
import time

from kb_core import config

# 用户嘴里的名字 → 库里的来源路径前缀。只认明确点名的，不作内容猜测。
SOURCE_ALIASES = (
    (re.compile(r'豆包'), '对话/豆包'),
    (re.compile(r'小蜜|巴比|workbuddy|work\s*buddy', re.I), '对话/xiaomi'),
    (re.compile(r'\bdsh\b', re.I), '对话/dsh'),
)

DATE_RE = re.compile(r'(20\d\d-\d{1,2}-\d{1,2})')

_cache = {'sig': None, 'data': None}


def pick_source(text: str):
    """从一句话里认出用户点名的对话来源；没点名返回 None（由上层决定用哪个）。"""
    t = text or ''
    for pat, src in SOURCE_ALIASES:
        if pat.search(t):
            return src
    return None


def _rows(src: str):
    """取某个来源下的全部块（source, chunk_idx, text），按库文件 mtime 缓存 60 秒。"""
    import lancedb
    dbp = os.path.join(config.KB_DB_DIR, 'documents.lance')
    sig = (src, os.path.getmtime(dbp) if os.path.exists(dbp) else 0)
    if _cache['sig'] and _cache['sig'][0] == src and \
            abs(time.time() - _cache['sig'][1]) < 60 and _cache['data'] is not None:
        return _cache['data']
    db = lancedb.connect(config.KB_DB_DIR)
    tbl = db.open_table('documents')
    try:
        t = tbl.to_lance() if hasattr(tbl, 'to_lance') else None
        ds = tbl.to_lance() if t is not None else None
        if ds is not None:
            rows = ds.to_table(columns=['source', 'chunk_idx', 'text']).to_pylist()
        else:
            rows = tbl.to_pandas()[['source', 'chunk_idx', 'text']].to_dict('records')
    except Exception:  # noqa: BLE001 兜底走 pandas
        rows = tbl.to_pandas()[['source', 'chunk_idx', 'text']].to_dict('records')
    out = []
    for r in rows:
        s = str(r.get('source') or '')
        if not s.startswith(src):
            continue
        m = DATE_RE.search(s)
        if not m:
            continue
        out.append({'source': s, 'chunk_idx': int(r.get('chunk_idx') or 0),
                    'text': str(r.get('text') or ''), 'date': m.group(1)})
    _cache.update({'sig': (src, time.time()), 'data': out})
    return out


_TOPIC_STOP = re.compile(
    r'你用|用这个|这个|帮我|给我|然后|生成|写一?个?|写一份|一份|方案|这两天|这两日|'
    r'最近|几天|对话|聊天|记录|跟我的|我的|的|吧|啊|呢|吗|，|。|、|和|与')


def _topic_words(topic: str):
    t = _TOPIC_STOP.sub(' ', topic or '')
    words = [w for w in re.findall(r'[\u4e00-\u9fa5]{2,}|[A-Za-z]{2,}', t)]
    if not words:
        words = [w for w in re.findall(r'[\u4e00-\u9fa5]{2,}', topic or '')]
    return list(dict.fromkeys(words))[:12]


def _score(text: str, topic: str, words) -> float:
    """相关度：整句里命中主题词的字符占比 + 是否含用户原话（「## 我」）。"""
    if not text:
        return 0.0
    hit = sum(text.count(w) for w in words) if words else 0
    base = min(1.0, hit / 12.0)
    if '## 我（' in text or '## 我(' in text:
        base += 0.25          # 方案要写的是「他这两天在问什么、想干什么」，用户原话优先
    if topic and topic[:12] in text:
        base += 0.2
    return base


def available(src: str, since: str, until: str):
    rows = [r for r in _rows(src) if since <= r['date'] <= until]
    return len(rows), len({r['source'] for r in rows})


_HOUR = re.compile(r'(\d{2}:\d{2})')


def day_counts(src: str, since: str, until: str):
    """按天报账：哪天有几块、那天的对话从几点到几点。供答案和素材清单直接展示。"""
    rows = [r for r in _rows(src) if since <= r['date'] <= until]
    by = {}
    for r in rows:
        d = by.setdefault(r['date'], {'date': r['date'], 'chunks': 0, 'first': '',
                                      'last': '', 'doc': r['source']})
        d['chunks'] += 1
        hs = _HOUR.findall(r['text'] or '')
        if hs:
            d['first'] = min([d['first'], hs[0]]) if d['first'] else hs[0]
            d['last'] = max([d['last'], hs[-1]]) if d['last'] else hs[-1]
    return [by[k] for k in sorted(by)]


def fetch(src: str, since: str, until: str, topic: str = '', k: int = 20,
          max_chars: int = 12000):
    """取 [since, until] 区间内指定来源的块，**按时间均匀取样**后返回。

    为什么用均匀取样而不是纯相关度排序：这类任务是「把我这两天跟豆包的对话
    归纳成方案」，要的是这两天聊了什么的全貌。只挑关键词命中的几块，会把
    他真正想解决的那半段对话漏掉（实测：纯按相关度取 6 条，全落在硬件选型上）。
    时间顺序取样 + 相关度只用来在同一天里微调，才是「把这两天的对话读一遍」。

    返回素材 dict 列表（lib/title/source/anchor/text/score/excerpt/date）。
    区间内一条都没有时返回空列表 —— 由上层决定「补足」还是「如实说找不到」。
    """
    rows = [r for r in _rows(src) if since <= r['date'] <= until]
    if not rows:
        return []
    words = _topic_words(topic)
    rows.sort(key=lambda r: (r['date'], r['chunk_idx']))
    n = min(k, max(1, max_chars // max(200, sum(len(r['text']) for r in rows) // len(rows))))
    stride = max(1, len(rows) // n)
    picked = rows[::stride][:n]
    # 均匀取样会跳过「刚开头/刚结尾」的上下文，补首尾各一块，方案的缘起常在这两处
    for edge in (rows[0], rows[-1]):
        if edge not in picked:
            picked.append(edge)
    picked = sorted(picked, key=lambda r: (r['date'], r['chunk_idx']))
    for r in picked:
        r['score'] = _score(r['text'], topic, words)
    out = []
    for r in picked:
        t = r['text'].strip()
        out.append({
            'lib': '内部私有库',
            'title': os.path.basename(r['source']),
            'source': r['source'],
            'anchor': '#chunk=%s' % r['chunk_idx'],
            'text': t,
            'score': round(min(1.0, r['score']) * 100, 1),
            'std_no': '',
            'impl_date': '',
            'excerpt': re.sub(r'\s+', ' ', t)[:120],
            'date': r['date'],
        })
    return out


def nearest(src: str, since: str, until: str, topic: str = '', k: int = 6):
    """区间内没料时的退路：同来源里离区间最近的日期，最多补 k 条。"""
    rows = [r for r in _rows(src) if not (since <= r['date'] <= until)]
    if not rows:
        return []
    rows.sort(key=lambda r: (min(abs(_days(r['date'], since)), abs(_days(r['date'], until))),
                             -r['chunk_idx']))
    near = rows[:k]
    words = _topic_words(topic)
    for r in near:
        r['score'] = _score(r['text'], topic, words)
    near.sort(key=lambda r: (r['date'], r['chunk_idx']))
    out = []
    for r in near:
        t = r['text'].strip()
        out.append({
            'lib': '内部私有库', 'title': os.path.basename(r['source']),
            'source': r['source'], 'anchor': '#chunk=%s' % r['chunk_idx'],
            'text': t, 'score': round(min(1.0, r['score']) * 100, 1),
            'std_no': '', 'impl_date': '', 'excerpt': re.sub(r'\s+', ' ', t)[:120],
            'date': r['date'], 'out_of_window': True,
        })
    return out


def _days(a: str, b: str) -> int:
    import datetime
    try:
        da = datetime.date(*(int(x) for x in a.split('-')))
        db_ = datetime.date(*(int(x) for x in b.split('-')))
        return (da - db_).days
    except Exception:  # noqa: BLE001
        return 0


def full_text(src: str, since: str, until: str) -> str:
    """区间内该来源的全部原文（不取样）。只给「有没有依据」的核对用，不进提示词。"""
    rows = [r for r in _rows(src) if since <= r['date'] <= until]
    rows.sort(key=lambda r: (r['date'], r['chunk_idx']))
    return '\n'.join(r['text'] for r in rows)
