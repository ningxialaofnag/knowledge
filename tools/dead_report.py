#!/usr/bin/env python3
"""dead_report.py — 夜间编译「死信」台账。

    ./venv/bin/python tools/dead_report.py             # 看：谁被放弃了、为什么
    ./venv/bin/python tools/dead_report.py --revive-all   # 一次性全放行重试
    ./venv/bin/python tools/dead_report.py --revive json  # 只放行某类原因

背景（2026-12-07）：夜里编译失败的文档试满 3 次就被拉黑，之后永远不再进图谱。
可 12-06 迁移目录后正文重新清洗过一批，这些文档其实已经能过了 —— 却没人放行。
所以「放弃」不该是终点，得有个能查、能放行的台账。
"""
import argparse
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import config  # noqa: E402
import rag_utils as ru  # noqa: E402

STATE = os.path.join(config.DATA_DIR, 'night_state.json')
MAX_ATTEMPTS = int(os.environ.get('RAG_MAX_COMPILE_ATTEMPTS', '3'))

REASON_TXT = {
    'json': 'LLM 没吐出合法 JSON',
    'short': '正文太短（OCR 后仍不足 100 字）',
    'convert': '文档转不出文本',
    'llm': '调用大模型失败',
    'other': '其他异常',
    'unknown': '历史记录（当时还没记原因）',
}


def load_state():
    return ru.read_json(STATE, {}) or {}


def save_state(s):
    ru.write_json(STATE, s)


def collect(s):
    attempts = s.get('failed_attempts', {}) or {}
    reasons = s.get('fail_reason', {}) or {}
    dead = [(p, int(n or 0)) for p, n in attempts.items()
            if int(n or 0) >= MAX_ATTEMPTS]
    dead.sort(key=lambda x: (reasons.get(x[0], 'unknown'), x[0]))
    return dead, reasons


def show(s):
    dead, reasons = collect(s)
    live = [(p, n) for p, n in dead if os.path.exists(p)]
    stale = [(p, n) for p, n in dead if not os.path.exists(p)]
    if dead:
        print(f'死信记录 {len(dead)} 条：真死信 {len(live)} 条，'
              f'旧路径残留 {len(stale)} 条（目录迁移留下，永远重试不到）')
    if not live:
        print('盘上没有真死信。' + ('旧记录可用 --purge-stale 清掉。' if stale else ''))
        return 0
    dead = live
    by = collections.Counter(reasons.get(p, 'unknown') for p, _ in dead)
    print('按原因：')
    for r, n in by.most_common():
        print(f'  {r:<8} {n:>4} 篇  {REASON_TXT.get(r, "")}')
    print()
    for r, n in by.most_common():
        print(f'—— {REASON_TXT.get(r, r)}（{n} 篇）')
        for p, _ in [x for x in dead if reasons.get(x[0], 'unknown') == r][:8]:
            mark = '' if os.path.exists(p) else '  [文件已不在]'
            print('   ', os.path.basename(p)[:60], mark)
        if n > 8:
            print(f'    …还有 {n - 8} 篇')
    return 0


def revive(s, reason=None, limit=0):
    dead, reasons = collect(s)
    attempts = s.setdefault('failed_attempts', {})
    failed_sha = s.setdefault('failed_sha', {})
    fail_reason = s.setdefault('fail_reason', {})
    picked = [p for p, _ in dead
              if (reason is None or reasons.get(p, 'unknown') == reason)]
    if limit:
        picked = picked[:limit]
    on_disk = [p for p in picked if os.path.exists(p)]
    for p in picked:
        attempts.pop(p, None)
        failed_sha.pop(p, None)
        fail_reason.pop(p, None)
    s['revived_at'] = __import__('time').strftime('%Y-%m-%d %H:%M:%S')
    s['revived_n'] = len(picked)
    save_state(s)
    print(f'已放行 {len(picked)} 篇（其中文件还在盘上的 {len(on_disk)} 篇），下次夜间编译会重试它们。')
    if len(picked) != len(on_disk):
        print(f'注：{len(picked) - len(on_disk)} 篇路径已不存在，放行后会被自动忽略。')
    return 0


def purge_stale(s):
    """清掉指向已不存在路径的旧记录。目录迁移后这些键永远对不上盘，只会把计数搅乱。"""
    attempts = s.get('failed_attempts', {}) or {}
    failed = s.get('failed', []) or []
    sha = s.get('failed_sha', {}) or {}
    reasons = s.get('fail_reason', {}) or {}
    bad = [p for p in attempts if not os.path.exists(p)]
    bad_set = set(bad)
    for p in bad:
        attempts.pop(p, None)
        sha.pop(p, None)
        reasons.pop(p, None)
    s['failed'] = [p for p in failed if p not in bad_set and os.path.exists(p)]
    s['failed_attempts'] = attempts
    save_state(s)
    print(f'已清掉 {len(bad)} 条旧路径记录（盘上不存在，永远重试不到）。')
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description='夜间编译死信台账')
    ap.add_argument('--revive-all', action='store_true', help='所有死信放行重试一次')
    ap.add_argument('--revive', metavar='REASON', help='只放行某类原因：' + '/'.join(REASON_TXT))
    ap.add_argument('--limit', type=int, default=0, help='最多放行几篇')
    ap.add_argument('--purge-stale', action='store_true',
                    help='清掉指向已不存在路径的旧记录（目录迁移残留）')
    a = ap.parse_args(argv)
    s = load_state()
    if a.purge_stale:
        return purge_stale(s)
    if a.revive_all:
        return revive(s)
    if a.revive:
        return revive(s, a.revive, a.limit)
    return show(s)


if __name__ == '__main__':
    sys.exit(main())
