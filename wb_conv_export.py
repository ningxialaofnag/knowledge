#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wb_conv_export.py — WorkBuddy（巴比/小蜜）本机会话 → 知识中枢「对话记录」

为什么有它
----------
旧机上的链路是：WorkBuddy 里跑 sync-chats.cjs 把会话导出成 md，上传到
sources/workdocs/对话/xiaomi/，再由 conv_import_xiaomi.py 并进按天 json。
搬迁到新机后 sync-chats.cjs 没带过来，WorkBuddy 的版本也换成了 2.176
（会话落地位置全变），于是「巴比」来源在知识中枢里一直是空的。

会话在哪
--------
WorkBuddy 自己把每个会话的完整 transcript 写成 JSONL：
    <WorkBuddy 数据目录>/.workbuddy/projects/<cwd-slug>/<session-uuid>.jsonl
每行一个事件，真正要的是 `"type":"message"` 且 role 为 user/assistant 的行。
会话标题、模型、时间在 `.workbuddy/workbuddy.db` 的 sessions 表里。

目录不写死（2026-12-13）
-----------------------
原来这里硬编码 /vol1/@appdata/workbuddy/.workbuddy，换盘位/换布局就静默归零。
现在按顺序找：WB_HOME 环境变量 → <apps_root>/workbuddy/.workbuddy →
<apps_root>/workbuddy/workbuddy/.workbuddy → /vol1/@appdata/workbuddy/.workbuddy，
取第一个含 projects/ 的。

做法
----
1. 扫 projects/*/*.jsonl，取 message 事件；
2. user 消息只留最后一个 <user_query>…</user_query>（前面全是 system-reminder
   注入的上下文，进知识库只会变成噪音）；
3. assistant 消息取正文，跳过「继续基于摘要」这类系统提示；
4. 密钥脱敏（sk-xxxx）后再落库；
5. 复用 conv_import_doubao 的 _entry / merge_days：seq 是 (时间+正文) 的哈希，
   天然幂等，重复跑不会重复入库。

session 记 xiaomi:<uuid8>，conv_sources.classify 据此归到「巴比」，与旧的
md 导入路径完全一致，界面上不会多出一个来源。

用法：
  ./venv/bin/python wb_conv_export.py             # 导出 + 入库
  ./venv/bin/python wb_conv_export.py --dry       # 只报数不落盘
  ./venv/bin/python wb_conv_export.py --quiet     # cron 用
"""
from __future__ import annotations

import glob
import json
import os
import re
import sqlite3
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import conv_import_doubao as doubao

MAX_TEXT = 4000


def _wb_home():
    """找 WorkBuddy 的 .workbuddy 目录（必须含 projects/）。"""
    cands = [os.environ.get('WB_HOME') or '']
    try:
        import config
        root = config.APPS_ROOT
        cands += [
            os.path.join(root, 'workbuddy', '.workbuddy'),
            os.path.join(root, 'workbuddy', 'workbuddy', '.workbuddy'),
        ]
    except Exception:
        pass
    cands.append('/vol1/@appdata/workbuddy/.workbuddy')
    for c in cands:
        if c and os.path.isdir(os.path.join(c, 'projects')):
            return c
    return cands[0] if cands else ''


WB_HOME = _wb_home()
PROJECTS = os.path.join(WB_HOME, 'projects')
DB = os.path.join(WB_HOME, 'workbuddy.db')

# 密钥脱敏：sk- 开头的长串、Bearer token、以及 x-wb-token 值
_SECRET = re.compile(r'(sk-[A-Za-z0-9_\-]{12,}|Bearer\s+[A-Za-z0-9._\-]{16,})')
_UQ = re.compile(r'<user_query>(.*?)</user_query>', re.S)
_TAG = re.compile(r'<[^>]{1,80}>')

# 不是「人说的话」的 assistant 输出（进度播报/系统提示），不入库
_SKIP_ASSIST = (
    'Please continue with the conversation',
)


def redact(s: str) -> str:
    return _SECRET.sub(lambda m: m.group(0)[:5] + '***', s)


def clean_user(text: str) -> str:
    m = _UQ.findall(text or '')
    if m:
        return m[-1].strip()
    # 自动化任务的系统提示不是人说的话（"Do not create a new automation…"）
    if 'Do not create a new automation' in (text or ''):
        return ''
    # 没有 <user_query>：把注入块整体剥掉
    t = re.sub(r'<system-reminder.*?</system-reminder>', '', text or '', flags=re.S)
    t = re.sub(r'<conversation_history_summary>.*?</conversation_history_summary>',
               '', t, flags=re.S)
    t = _TAG.sub(' ', t)
    return re.sub(r'\n{3,}', '\n\n', t).strip().lstrip('. ').strip()


def clean_assistant(text: str) -> str:
    t = (text or '').strip()
    if not t or any(t.startswith(x) for x in _SKIP_ASSIST):
        return ''
    return t


def session_meta(sid: str) -> dict:
    """从 WorkBuddy 自己的库里拿标题/工作区，拿不到不影响导出。"""
    try:
        con = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
        con.row_factory = sqlite3.Row
        row = con.execute('select title, cwd, model, created_at from sessions where id=?',
                          (sid,)).fetchone()
        con.close()
        return dict(row) if row else {}
    except Exception:
        return {}


def parse_jsonl(path: str):
    """→ [(role, dt_local, text)]"""
    out = []
    try:
        fh = open(path, encoding='utf-8', errors='ignore')
    except OSError:
        return out
    with fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            if d.get('type') != 'message':
                continue
            role = d.get('role')
            if role not in ('user', 'assistant'):
                continue
            content = d.get('content')
            if isinstance(content, list):
                text = '\n'.join(x.get('text', '') for x in content
                                 if isinstance(x, dict)
                                 and x.get('type') in ('input_text', 'output_text', 'text'))
            elif isinstance(content, str):
                text = content
            else:
                text = ''
            text = clean_user(text) if role == 'user' else clean_assistant(text)
            if not text:
                continue
            ts = d.get('timestamp')
            if not ts:
                continue
            # jsonl 里的 timestamp 是毫秒
            dt = datetime.fromtimestamp(ts / 1000.0)
            out.append((role, dt, redact(text[:MAX_TEXT])))
    return out


def run(dry_run=False, verbose=True):
    files = sorted(glob.glob(os.path.join(PROJECTS, '*', '*.jsonl')))
    buckets = {}
    sessions = 0
    messages = 0
    for path in files:
        sid = os.path.basename(path)[:-6]
        rows = parse_jsonl(path)
        if not rows:
            continue
        sessions += 1
        meta = session_meta(sid)
        title = (meta.get('title') or '').strip()
        sname = 'xiaomi:' + sid[:8].lower()
        for i, (role, dt, text) in enumerate(rows):
            e = doubao._entry(role, dt, text)
            e['session'] = sname
            # 会话首条挂个标题，页面上能看出「这段在聊什么」
            if i == 0 and title:
                e['text'] = f'【{title}】\n' + e['text']
            buckets.setdefault(dt.strftime('%Y-%m-%d'), []).append(e)
            messages += 1
    if verbose:
        print(f'[wb] 会话文件 {len(files)} 个，有消息 {sessions} 个，'
              f'消息 {messages} 条，涉及 {len(buckets)} 天（{WB_HOME}）')
    if dry_run:
        return {'files': len(files), 'sessions': sessions, 'messages': messages, 'added': 0}
    added = doubao.merge_days(buckets)
    if verbose:
        print(f'[wb] 新增入库 {added} 条')
    return {'files': len(files), 'sessions': sessions, 'messages': messages, 'added': added}


def main():
    args = set(sys.argv[1:])
    run(dry_run='--dry' in args, verbose='--quiet' not in args)


if __name__ == '__main__':
    main()
