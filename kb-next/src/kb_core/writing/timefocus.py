# 由 scripts/extract_kb_core.py 从 rag-stack/writing_v2/timefocus.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""writing_v2.timefocus — 从一句话里认出「这两天」「最近三天」「上周」这类时间范围。

为什么要单独抽出来：用户说「你用这个豆包这两天跟我的对话，生成一个方案」，
要的是**这两天的对话**，不是全库 7700 份文档。旧实现把整句话丢进向量检索，
召回的是全库最相似的块，日期完全不看 —— 出来的是知识库通论，不是他要的那两天。

这里只做确定性解析（正则+词表），不调模型：认不出就返回 None，
上层按「不加时间限制」处理，绝不猜一个日期去删材料。
"""
from __future__ import annotations

import datetime
import re

_CN_NUM = {'一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5,
           '六': 6, '七': 7, '八': 8, '九': 9, '十': 10}

# 明确写出的日期区间：2026-12-05 至 2026-12-07 / 12月5日到12月7日
_RANGE_ISO = re.compile(
    r'(20\d\d)[-/.年](\d{1,2})[-/.月](\d{1,2})日?\s*[至到~～—\-]+\s*'
    r'(?:(20\d\d)[-/.年])?(\d{1,2})[-/.月](\d{1,2})日?')
_RANGE_CN = re.compile(r'(\d{1,2})月(\d{1,2})日?\s*[至到~～—\-]+\s*(\d{1,2})月(\d{1,2})日')
_N_DAYS = re.compile(r'(?:最近|近|过去|前|这)\s*([一二两三四五六七八九十\d]+)\s*(天|日|周|星期|个月)')
_BARE_DAYS = re.compile(r'([一二两三四五六七八九十\d]+)\s*天(?:以来|之内|内|的)')
_MONTH_ONLY = re.compile(r'(?:最近|近|过去|上)?\s*([一二两三四五六七八九十\d]+)\s*个月(?:以来|之内|内|的)?')


def _num(s: str) -> int:
    s = (s or '').strip()
    if s.isdigit():
        return int(s)
    if s in _CN_NUM:
        return _CN_NUM[s]
    if len(s) == 2 and s[0] == '十' and s[1] in _CN_NUM:      # 十二
        return 10 + _CN_NUM[s[1]]
    if len(s) == 2 and s[1] == '十' and s[0] in _CN_NUM:      # 二十
        return _CN_NUM[s[0]] * 10
    return 0


def _iso(d: datetime.date) -> str:
    return d.strftime('%Y-%m-%d')


def detect(text: str, today: datetime.date | None = None) -> dict | None:
    """返回 {'label','since','until'} 或 None（认不出就不限制）。"""
    t = (text or '').strip()
    if not t:
        return None
    today = today or datetime.date.today()

    m = _RANGE_ISO.search(t)
    if m:
        y1, mo1, d1 = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y2 = int(m.group(4)) if m.group(4) else y1
        mo2, d2 = int(m.group(5)), int(m.group(6))
        try:
            since, until = datetime.date(y1, mo1, d1), datetime.date(y2, mo2, d2)
            if until < since:
                return None
            return {'label': '%s 至 %s' % (_iso(since), _iso(until)),
                    'since': _iso(since), 'until': _iso(until)}
        except ValueError:
            return None

    m = _RANGE_CN.search(t)
    if m:
        try:
            since = datetime.date(today.year, int(m.group(1)), int(m.group(2)))
            until = datetime.date(today.year, int(m.group(3)), int(m.group(4)))
            if until < since:                     # 跨年（12月30日 至 1月2日）
                until = datetime.date(today.year + 1, int(m.group(3)), int(m.group(4)))
            return {'label': '%s 至 %s' % (_iso(since), _iso(until)),
                    'since': _iso(since), 'until': _iso(until)}
        except ValueError:
            pass

    # 「这两天」「这两日」= 今天和昨天
    if re.search(r'这两天|这两日|这两天里|近两天|最近两天', t):
        since = today - datetime.timedelta(days=1)
        return {'label': '这两天（%s 至 %s）' % (_iso(since), _iso(today)),
                'since': _iso(since), 'until': _iso(today)}
    if re.search(r'这几天|这几日|最近几天|近几天', t):
        since = today - datetime.timedelta(days=2)
        return {'label': '这几天（%s 至 %s）' % (_iso(since), _iso(today)),
                'since': _iso(since), 'until': _iso(today)}
    if re.search(r'今天|今日', t):
        return {'label': '今天', 'since': _iso(today), 'until': _iso(today)}
    if re.search(r'昨天|昨日', t):
        d = today - datetime.timedelta(days=1)
        return {'label': '昨天', 'since': _iso(d), 'until': _iso(d)}

    m = _N_DAYS.search(t)
    if m:
        n, unit = _num(m.group(1)), m.group(2)
        if n:
            if unit in ('天', '日'):
                since = today - datetime.timedelta(days=n - 1)
            elif unit in ('周', '星期'):
                since = today - datetime.timedelta(days=7 * n - 1)
            else:                                  # 个月
                since = today - datetime.timedelta(days=30 * n - 1)
            return {'label': '最近%s%s（%s 至 %s）' % (m.group(1), unit, _iso(since), _iso(today)),
                    'since': _iso(since), 'until': _iso(today)}

    if re.search(r'本周|这周|这个星期|本星期', t):
        since = today - datetime.timedelta(days=today.weekday())
        return {'label': '本周（%s 至 %s）' % (_iso(since), _iso(today)),
                'since': _iso(since), 'until': _iso(today)}
    if re.search(r'上周|上个星期|上星期', t):
        end = today - datetime.timedelta(days=today.weekday() + 1)
        start = end - datetime.timedelta(days=6)
        return {'label': '上周（%s 至 %s）' % (_iso(start), _iso(end)),
                'since': _iso(start), 'until': _iso(end)}
    if re.search(r'本月|这个月|当月', t):
        since = today.replace(day=1)
        return {'label': '本月（%s 至 %s）' % (_iso(since), _iso(today)),
                'since': _iso(since), 'until': _iso(today)}
    if re.search(r'上个月|上月', t):
        first = today.replace(day=1)
        end = first - datetime.timedelta(days=1)
        start = end.replace(day=1)
        return {'label': '上个月（%s 至 %s）' % (_iso(start), _iso(end)),
                'since': _iso(start), 'until': _iso(end)}

    m = _MONTH_ONLY.search(t)
    if m:
        n = _num(m.group(1))
        if n and re.search(r'最近|近|过去|前', t):
            since = today - datetime.timedelta(days=30 * n - 1)
            return {'label': '最近%s个月（%s 至 %s）' % (m.group(1), _iso(since), _iso(today)),
                    'since': _iso(since), 'until': _iso(today)}

    m = _BARE_DAYS.search(t)
    if m:
        n = _num(m.group(1))
        if n:
            since = today - datetime.timedelta(days=n - 1)
            return {'label': '最近%s天（%s 至 %s）' % (m.group(1), _iso(since), _iso(today)),
                    'since': _iso(since), 'until': _iso(today)}
    return None
