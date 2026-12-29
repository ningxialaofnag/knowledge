#!/usr/bin/env python3
"""conv_sources.py — 对话记录的来源分类（豆包 / 巴比 / DSH / 其他）。

为什么需要它：data/conversations/*.json 是按天的原始消息流，会话 id 五花八门
（dsh:xxx、bus、openclaw 的 UUID、豆包的 doubao:xxx），页面上一锅端，用户既
分不清「这是跟谁聊的」，检索也没法按来源收窄。

分类只认会话 id 前缀，不做内容猜测——猜错比不猜更糟：
  dsh:*             → DSH（本会话）
  bus / xiaomi*     → 巴比（小蜜 / WorkBuddy 总线与导出）
  纯 UUID           → 巴比（openclaw 主 agent 的会话）
  doubao:*          → 豆包
  其余              → 其他

对外只暴露两个函数：
  classify(session) -> key
  summarize(source=None) -> {'sources': [...], 'days': [...], 'total': n}
"""
from __future__ import annotations

import glob
import os
import re
import time

import config
import conv_labels
import rag_utils as ru

# 顺序即页面 Tab 顺序：常用在前
SOURCES = (
    {'key': 'doubao', 'name': '豆包', 'short': '豆', 'color': '#4dabf7',
     'hint': '豆包 App 导出的会话'},
    {'key': 'babi', 'name': '巴比', 'short': '巴', 'color': '#ffd43b',
     'hint': '小蜜 / WorkBuddy 与总线消息'},
    {'key': 'dsh', 'name': 'DSH', 'short': 'D', 'color': '#86cfae',
     'hint': 'DSH 智能体自己的会话'},
    {'key': 'other', 'name': '其他', 'short': '·', 'color': '#a8bdd4',
     'hint': '未识别的会话来源'},
)
KEYS = tuple(s['key'] for s in SOURCES)
SOURCE_NAME = {s['key']: s['name'] for s in SOURCES}

_UUID = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-', re.I)

# (签名, 结果) 的模块级缓存：394 个按天文件每次请求都读一遍会很慢
_cache = {'sig': None, 'data': None}


def classify(session) -> str:
    """把会话 id 归到四类之一。未知一律 other，不乱猜。"""
    s = str(session or '').strip()
    if not s:
        return 'other'
    if s.startswith('doubao'):
        return 'doubao'
    if s.startswith('dsh:'):
        return 'dsh'
    if s == 'bus' or s.startswith('xiaomi') or s.startswith('workbuddy'):
        return 'babi'
    if _UUID.match(s):
        return 'babi'
    return 'other'


def _files():
    return sorted(glob.glob(os.path.join(config.CONV_DIR, '*.json')), reverse=True)


def _signature(files):
    """目录签名：文件名+mtime 变了就重算，省得每次请求扫全量。"""
    return tuple((os.path.basename(f), os.path.getmtime(f)) for f in files)


def summarize(source: str | None = None):
    """按来源汇总。source 为 None/''/'all' 时返回全部（天天都有）。"""
    files = _files()
    sig = _signature(files)
    if _cache['sig'] != sig:
        rows = _scan(files)
        _cache.update({'sig': sig, 'data': rows})
    days_all, counts = _cache['data']
    key = (source or '').strip()
    if key in ('', 'all'):
        days = days_all
    else:
        days = [d for d in days_all
                if d['counts'].get(key)]
        # 只保留该来源的条数与预览
        days = [{'day': d['day'], 'count': d['counts'][key],
                 'sources': {key: d['counts'][key]},
                 'preview': [p for p in d['preview'] if p.get('source') == key][:2]}
                for d in days]
    total = sum(counts.values())
    hit = counts.get(key, total) if key not in ('', 'all') else total
    return {
        'sources': [{'key': s['key'], 'name': s['name'], 'short': s['short'],
                     'color': s['color'], 'hint': s['hint'],
                     'count': counts.get(s['key'], 0)} for s in SOURCES],
        'days': days,
        'total': hit,
        'selected': key if key in KEYS else '',
    }


def _scan(files):
    counts = {k: 0 for k in KEYS}
    days = []
    for f in files:
        day = os.path.basename(f).replace('.json', '')
        msgs = ru.read_json(f, []) or []
        if not isinstance(msgs, list) or not msgs:
            continue
        per = {}
        preview = []
        prev_n = {}          # 每个来源各留 2 条预览，否则按来源过滤后常常一条不剩
        for m in msgs:
            if not isinstance(m, dict):
                continue
            k = classify(m.get('session'))
            per[k] = per.get(k, 0) + 1
            counts[k] = counts.get(k, 0) + 1
            if prev_n.get(k, 0) < 2:
                prev_n[k] = prev_n.get(k, 0) + 1
                preview.append({'role': m.get('role', ''),
                                'source': k,
                                'sender': SOURCE_NAME.get(k, '其他'),
                                'text': str(m.get('text', ''))[:80]})
        days.append({'day': day, 'count': len(msgs), 'counts': per,
                     'preview': preview})
    return days, counts


def _attach_files(rows, files):
    """把当天产出的文件挂到「提到它」的那条消息上。

    用户 2026-12-08 原话：附件要「在对话的那个位置显示出来，一点就可以下载……
    它本来在什么位置就放在什么位置」，否则文件虽然同步进来了，却跟对话没有
    关联性，回头查的时候找不着。

    匹配只认文件名：完整名优先，其次是不带扩展名的 stem（≥6 字符才算，
    避免 "v5" 这种短名满屏乱挂）。同一文件挂到**第一条提到它的助手消息**
    ——产出/交付通常是助手说的；助手没提过才退回任意消息。长名先匹配，
    免得 v5.1.pptx 被 v5.pptx 抢走。

    返回没挂上任何消息的文件，页面放在「本日其他产出」，不丢。
    """
    files = list(files or [])
    if not files or not rows:
        return files
    items = sorted(files, key=lambda f: len(f.get('name') or ''), reverse=True)
    left = {id(f) for f in items}
    for only_assistant in (True, False):
        for m in rows:
            if only_assistant and m.get('role') != 'assistant':
                continue
            text = m.get('_raw') or ''
            if not text:
                continue
            hit = []
            for f in items:
                if id(f) not in left:
                    continue
                name = (f.get('name') or '').strip()
                if not name:
                    continue
                stem = name.rsplit('.', 1)[0]
                if name in text or (len(stem) >= 6 and stem in text):
                    hit.append(f)
            if hit:
                m.setdefault('files', []).extend(hit)
                left.difference_update(id(f) for f in hit)
        if not left:
            break
    return [f for f in files if id(f) in left]


def detail(day: str, source: str | None = None):
    """某一天的对话详情；带 source 时只回该来源的消息。"""
    if not day or '/' in day or '\\' in day or not day.replace('-', '').isdigit():
        return None
    path = os.path.join(config.CONV_DIR, day + '.json')
    msgs = ru.read_json(path, None)
    if not isinstance(msgs, list):
        return None
    key = (source or '').strip()
    rows = []
    for m in msgs:
        if not isinstance(m, dict):
            continue
        k = classify(m.get('session'))
        if key and key not in ('', 'all') and k != key:
            continue
        # _raw 留着完整正文给 _attach_files 用（页面只显示前 2000 字，
        # 但文件名常出现在末尾），响应用前删掉。
        rows.append({'seq': m.get('seq'), 'role': m.get('role'),
                     'time': m.get('time'), 'session': m.get('session'),
                     'source': k, 'sender': SOURCE_NAME.get(k, '其他'),
                     'origin_id': m.get('origin_id') or '',
                     'origin_label': m.get('origin_label') or '',
                     'text': str(m.get('text') or '')[:2000],
                     '_raw': str(m.get('text') or '')})
    # 2026-12-08：巴比对话里生成的文件（PPT/PDF/表格/图）也挂到当天的对话里，
    # 否则页面上能看到「做好了 v5」，却点不到 v5。清单来自 wb_files_sync.py。
    files, orphan = [], []
    if key in ('', 'all', 'babi'):
        try:
            import wb_files_sync as wf
            files = wf.by_day(day)
        except Exception:
            files = []
    orphan = _attach_files(rows, files)
    for r in rows:
        r.pop('_raw', None)
    if not rows:
        return {'day': day, 'count': 0, 'messages': [], 'source': key,
                'files': files, 'orphan': files, 'sessions': []}
    sessions = conv_labels.annotate_detail(
        rows, root=(getattr(config, 'KNOWLEDGE_ROOT', '') or None))
    return {'day': day, 'count': len(rows), 'messages': rows, 'source': key,
            'files': files, 'orphan': orphan, 'sessions': sessions}
