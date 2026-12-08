#!/usr/bin/env python
"""此刻在不在设置页的「夜间窗口」里 —— 各个守护脚本共用的唯一口径。

2026-12-08 审计：以前入库、知识页、老格式重入库三个守护脚本和体检里，各自写死一份
「工作日办公时段暂停」，和设置页的夜间窗口是两套说法。用户决定：办公时段没必要，去掉；
全速 / 轻量只看设置页的夜间窗口（schedule.night_start / night_end，默认 18:00–08:30）。

用法：
    ./venv/bin/python tools/kb_window.py
        只打印一行，四个词：  <night|day> <窗口起> <窗口止> <离切换还剩几分钟>
        例：night 18:00 08:30 511      night = 窗口内（全速），day = 窗口外（轻量）

读不到设置、或出任何异常：一律按 day（轻量）处理，原因打到 stderr —— 宁可慢，
也不在不知道设置的情况下全速。
"""
import os
import sys

# 直接执行时 Python 会把脚本所在的 tools/ 放进搜索路径，tools/ 里有和标准库同名的模块（见 HANDOFF §4 第 7 条），
# 所以先把脚本目录从搜索路径里摘掉，再把项目根目录放进去。
_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in ('', _HERE):
    while _p in sys.path:
        sys.path.remove(_p)
sys.path.insert(0, os.path.dirname(_HERE))

DEFAULT_START, DEFAULT_END = '18:00', '08:30'
DAY_MIN = 24 * 60


def to_min(t):
    """'18:00' → 1080。格式不对就抛 ValueError，由调用方兜底。"""
    parts = str(t).strip().split(':')
    if len(parts) != 2:
        raise ValueError('不是 时:分 —— %r' % (t,))
    h, m = int(parts[0]), int(parts[1])
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError('超出范围 —— %r' % (t,))
    return h * 60 + m


def in_window(now_min, start, end):
    """now_min 是否落在窗口 [start, end] 里（两头都算）；end < start 表示跨午夜（如 18:00–08:30）。

    和 night_run.sh 里的 in_window 是同一个算法，改一处要同时改另一处。
    """
    if start <= end:
        return start <= now_min <= end
    return now_min >= start or now_min <= end


def minutes_left(now_min, start, end):
    """离「全速/轻量切换」还剩几分钟（至少 1）。窗口内算到窗口结束，窗口外算到窗口开始。"""
    if in_window(now_min, start, end):
        if start <= end:
            return max(1, end - now_min + 1)
        if now_min >= start:
            return max(1, DAY_MIN - now_min + end + 1)
        return max(1, end - now_min + 1)
    return max(1, (start - now_min) % DAY_MIN or DAY_MIN)


def now():
    """→ (是否窗口内, 起止字符串, 止字符串, 还剩几分钟)。读不到设置按窗口外处理，不抛异常。"""
    import datetime
    cur = datetime.datetime.now()
    cur_min = cur.hour * 60 + cur.minute
    start, end = DEFAULT_START, DEFAULT_END
    try:
        import config_manager as cm
        start = str(cm.get('schedule.night_start', DEFAULT_START))
        end = str(cm.get('schedule.night_end', DEFAULT_END))
        s, e = to_min(start), to_min(end)
    except Exception as ex:
        print('kb_window: 读不到夜间窗口设置（%s），按窗口外（轻量）处理' % ex, file=sys.stderr)
        return False, DEFAULT_START, DEFAULT_END, minutes_left(cur_min, to_min(DEFAULT_START), to_min(DEFAULT_END))
    return in_window(cur_min, s, e), start, end, minutes_left(cur_min, s, e)


def main():
    night, start, end, left = now()
    print('%s %s %s %d' % ('night' if night else 'day', start, end, left))
    return 0


if __name__ == '__main__':
    sys.exit(main())
