#!/usr/bin/env python3
"""conv_dedupe.py — 对话归档去重（按内容身份，不按 seq）。

背景（2026-12-15 审计 DATA-03）：
  同一句「巴比」消息从 WorkBuddy 本机 JSONL 和旧 md 两条路各进一次；
  两边 datetime 一个 naive、一个 aware，seq 不同，按 (session,seq) 去重挡不住。
  2026-12-14 有 242 条重复（另多天也有少量），页面上同一句出现两遍。

判据：
  message_key = 来源 + 毫秒时间 + 角色 + 归一化正文（见 conv_import_doubao）。
  只保留一份；同组里优先保留正文更完整的那份（标题前缀/图片标记不丢）。

用法：
  ./venv/bin/python conv_dedupe.py                # 只扫描（dry-run）
  ./venv/bin/python conv_dedupe.py --apply        # 写回并留备份
  ./venv/bin/python conv_dedupe.py --apply --json
"""
from __future__ import annotations

import glob
import json
import os
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import config
import rag_utils as ru
import conv_import_doubao as imp


def scan(conv_dir=None):
    conv_dir = conv_dir or config.CONV_DIR
    files = sorted(glob.glob(os.path.join(conv_dir, '*.json')))
    messages = unique = 0
    days = []
    for f in files:
        rows = ru.read_json(f, []) or []
        if not isinstance(rows, list):
            continue
        messages += len(rows)
        seen = set()
        for m in rows:
            k = imp.message_key(m)
            if k in seen:
                continue
            seen.add(k)
        unique += len(seen)
        if len(seen) != len(rows):
            days.append({'day': os.path.basename(f)[:-5], 'messages': len(rows),
                         'unique': len(seen), 'removed': len(rows) - len(seen)})
    return {'files': len(files), 'messages': messages, 'unique': unique,
            'removed': messages - unique, 'days': days}


def apply(conv_dir=None, verbose=True):
    conv_dir = conv_dir or config.CONV_DIR
    ts = time.strftime('%Y%m%d_%H%M%S')
    backup = os.path.join(config.DATA_DIR, f'conv_dedupe_{ts}.json')
    report = scan(conv_dir)
    if not report['removed']:
        return {'ok': True, 'removed': 0, 'backup': '', 'report': report}
    removed_rows = []
    changed = []
    for day in sorted({d['day'] for d in report['days']}):
        path = os.path.join(conv_dir, day + '.json')
        rows = ru.read_json(path, []) or []
        if not isinstance(rows, list):
            continue
        best = {}
        for m in rows:
            k = imp.message_key(m)
            # 正文更完整优先；同长取 seq 较小（稳定、可复现）
            cur = best.get(k)
            if cur is None or (len(str(m.get('text') or '')), -int(m.get('ts') or 0)) > \
                    (len(str(cur.get('text') or '')), -int(cur.get('ts') or 0)):
                best[k] = m
        keep = set()
        out = []
        for m in rows:
            k = imp.message_key(m)
            if k in keep:
                removed_rows.append({'day': day, 'message': m})
                continue
            keep.add(k)
            out.append(best[k])
        if len(out) != len(rows):
            ru.write_json(path, out)
            changed.append({'day': day, 'before': len(rows), 'after': len(out)})
    try:
        ru.write_json(backup, {'created': time.strftime('%Y-%m-%d %H:%M:%S'),
                               'removed': removed_rows}, indent=1)
    except OSError:
        backup = ''
    if verbose:
        print(f"[conv_dedupe] {report['messages']} 条消息，{report['unique']} 条唯一，"
              f"去掉 {report['removed']} 条重复；改动 {len(changed)} 天；备份 {backup or '未写'}")
    return {'ok': True, 'removed': len(removed_rows), 'backup': backup,
            'days': changed, 'report': report}


def main():
    args = sys.argv[1:]
    if '--apply' in args:
        r = apply(verbose='--json' not in args)
        if '--json' in args:
            print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        r = scan()
        print(json.dumps(r, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
