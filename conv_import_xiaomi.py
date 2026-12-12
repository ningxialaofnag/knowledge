#!/usr/bin/env python3
"""conv_import_xiaomi.py — 把 WorkBuddy（小蜜）上传的会话 Markdown 并进对话归档。

WorkBuddy 的 ops/sync/sync-chats.cjs 把会话导出并上传到：
    sources/workdocs/对话/xiaomi/YYYY-MM-DD#<会话8位>-pNNN.md

文件格式：
    # WorkBuddy 会话归档

    - 项目：vol2-@appdata-workbuddy-workbuddy-2026-12-08-20-06-07
    - 会话：69b264e2-eea4-4883-88f2-2e31291aa95d
    - 分段：9
    - 时间：2026-12-08T13:19:07.974Z ~ 2026-12-08T13:20:46.608Z
    - 消息数：5

    ---
    ## 小蜜（2026-12-08T13:19:07.974Z）

    …正文…

两个必须注意的坑：
1. md 里的时间是 UTC（结尾 Z）。直接当本地时间用，16:00Z 以后的消息会落到前一天，
   所以先 astimezone() 再按「本地日期」分桶。
2. 一个会话会切成多个 pNNN 文件（分段），彼此独立，按 (session, seq) 去重即可幂等。

session 记 xiaomi:<会话8位>，conv_sources.classify 用 startswith('xiaomi') 归到「巴比」。

用法：
  ./venv/bin/python conv_import_xiaomi.py --stats     # 只看能拆出多少
  ./venv/bin/python conv_import_xiaomi.py             # 导入（幂等）
  ./venv/bin/python conv_import_xiaomi.py --dry-run   # 只报数不落盘
"""
from __future__ import annotations

import glob
import os
import re
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import conv_import_doubao as doubao

MAX_TEXT = 4000
# 目录可配（设置页「对话记录同步」写进 env）；不配就是 WorkBuddy 默认上传目录
SUB_DIR = (os.environ.get('KB_XIAOMI_DIR') or '').strip() or os.path.join(
    BASE, 'sources', 'workdocs', '对话', 'xiaomi')

# 文件名：2026-12-08#69b264e2-p009.md —— 日期与 8 位会话号
_NAME = re.compile(r'^(\d{4}-\d{2}-\d{2})#([0-9a-fA-F]{8})-p\d+\.md$')
# 正文里的会话全 UUID（比文件名里的 8 位更不容易撞）
_SESS = re.compile(r'会话[：:]\s*([0-9a-fA-F][0-9a-fA-F-]{7,})')
# 分段点：「## 小蜜（2026-12-08T13:19:07.974Z）」
_HEAD = re.compile(r'(?m)^##[ \t]+([^（\n]+)（(\d{4}-\d{2}-\d{2}T[\d:.]+Z)）[ \t]*$')


def find_files():
    if not os.path.isdir(SUB_DIR):
        return []
    return sorted(glob.glob(os.path.join(SUB_DIR, '*.md')))


def session_id(text, path):
    """优先正文里的全 UUID；退而用文件名里的 8 位。都没有就跳过这个文件。"""
    m = _SESS.search(text)
    if m:
        return 'xiaomi:' + m.group(1)[:8].lower()
    m = _NAME.match(os.path.basename(path))
    if m:
        return 'xiaomi:' + m.group(2).lower()
    return ''


def _parse_utc(s):
    """'2026-12-08T13:19:07.974Z' → 本地 aware datetime。"""
    dt = datetime.fromisoformat(s.replace('Z', '+00:00'))
    return dt.astimezone()


def parse_file(path):
    """拆出 [(session, role, dt_local, text)]；无法解析返回 []。"""
    try:
        text = open(path, encoding='utf-8', errors='ignore').read()
    except OSError:
        return []
    sid = session_id(text, path)
    if not sid:
        return []
    marks = list(_HEAD.finditer(text))
    out = []
    for i, m in enumerate(marks):
        who = m.group(1).strip()
        try:
            dt = _parse_utc(m.group(2).strip())
        except ValueError:
            continue
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        body = text[m.end():end].strip()
        # 去掉正文里的分隔线，避免每段都带一根 ---
        body = re.sub(r'(?m)^---\s*$', '', body).strip()
        # WorkBuddy 归档里把用户原话包在 <user_query>…</user_query> 里，
        # 那是它内部的标记，界面上露出来很难看，导入时剥掉。
        body = re.sub(r'</?user_query>', '', body).strip()
        if not body:
            continue
        # 小蜜是助手侧；老方/我 等出现时算用户侧
        role = 'assistant' if ('小蜜' in who or 'wb' in who.lower()) else 'user'
        out.append((sid, role, dt, body[:MAX_TEXT]))
    return out


def purge():
    """删掉归档里所有 xiaomi:* 条目（重导前用，正文清洗后 seq 会变）。"""
    import glob as _glob
    import rag_utils as ru
    base = doubao.config.CONV_DIR
    removed = 0
    for path in _glob.glob(os.path.join(base, '*.json')):
        rows = ru.read_json(path, []) or []
        if not isinstance(rows, list):
            continue
        keep = [m for m in rows
                if not str(m.get('session') or '').startswith('xiaomi')]
        if len(keep) != len(rows):
            removed += len(rows) - len(keep)
            ru.write_json(path, keep)
    return removed


def run(dry_run=False, verbose=True):
    files = find_files()
    buckets = {}
    total = 0
    parsed_files = 0
    for f in files:
        rows = parse_file(f)
        if rows:
            parsed_files += 1
        for sid, role, dt, body in rows:
            e = doubao._entry(role, dt, body)
            e['session'] = sid
            buckets.setdefault(dt.strftime('%Y-%m-%d'), []).append(e)
            total += 1
    uniq = len({(e['session'], e['seq']) for arr in buckets.values() for e in arr})
    if verbose:
        print(f'[xiaomi] 文件 {len(files)} 个，可解析 {parsed_files} 个，'
              f'消息 {total} 条（去重后 {uniq}），涉及 {len(buckets)} 天')
    if dry_run:
        return {'files': len(files), 'parsed': parsed_files,
                'messages': total, 'unique': uniq, 'days': len(buckets), 'added': 0}
    added = doubao.merge_days(buckets)
    if verbose:
        print(f'[xiaomi] 新增入库 {added} 条')
    return {'files': len(files), 'parsed': parsed_files, 'messages': total,
            'unique': uniq, 'days': len(buckets), 'added': added}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if '--stats' in argv or '--dry-run' in argv:
        run(dry_run=True)
        return 0
    if '--rebuild' in argv:
        n = purge()
        print(f'[xiaomi] 清理旧条目 {n} 条')
    run(dry_run=False)
    return 0


if __name__ == '__main__':
    sys.exit(main())
