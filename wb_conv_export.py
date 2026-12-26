#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wb_conv_export.py — WorkBuddy（巴比/小蜜）本机会话 → 知识中枢「对话记录」

为什么有它
----------
旧机上的链路是：WorkBuddy 里跑 sync-chats.cjs 把会话导出成 md，上传到
sources/workdocs/对话/xiaomi/，再由 conv_import_xiaomi.py 并进按天 json。
搬迁到新机后 sync-chats.cjs 没带过来，WorkBuddy 的版本也换成了 2.176
（会话落地位置全变），于是「巴比」来源在知识中枢里一直是空的。

这个脚本原来只存在于 1.4 那台机器上（没进主线），2026-12-13 的经历证明那是
S-131 的同一个病：**只在一台机器上存在的东西，一次「代码原地覆盖」升级就没了**。
所以它现在在主线里，并带着自己的状态文件，页面上能看出「最近一次导出跑了没有」。

新机上会话在哪
--------------
WorkBuddy 自己把每个会话的完整 transcript 写成 JSONL：
    <WB_HOME>/projects/<cwd-slug>/<session-uuid>.jsonl
每行一个事件，真正要的是 `"type":"message"` 且 role 为 user/assistant 的行。
会话标题、模型、时间在 `<WB_HOME>/workbuddy.db` 的 sessions 表里。

WB_HOME 是 WorkBuddy 的 `.workbuddy` 目录（里面同时有 projects/ 与 workbuddy.db），
不是它下面的 workbuddy/ 工作区。找不到时按常见布局自动挑，也可用 WB_HOME 覆盖：
    /vol1/@appdata/workbuddy/.workbuddy      （1.4 飞牛，数据卷在 /vol1）
    /vol2/@appdata/workbuddy/.workbuddy
    ~/.workbuddy                             （macOS 桌面版）

做法
----
1. 扫 projects/*/*.jsonl，取 message 事件；
2. user 消息只留最后一个 <user_query>…</user_query>（前面全是 system-reminder
   注入的上下文，进知识库只会变成噪音）；
3. assistant 消息取正文，跳过「继续基于摘要」这类系统提示；
4. 密钥脱敏（sk-xxxx）后再落库；
5. 复用 conv_import_doubao 的 _entry / merge_days：seq 是 (时间+正文) 的哈希，
   天然幂等，重复跑不会重复入库；
6. 跑完把本次统计写进 data/wb_conv_state.json，供「对话记录同步」页显示。

session 记 xiaomi:<uuid8>，conv_sources.classify 据此归到「巴比」，与旧的
md 导入路径完全一致，界面上不会多出一个来源。

用法
----
    ./venv/bin/python wb_conv_export.py             # 导出并落库
    ./venv/bin/python wb_conv_export.py --dry       # 只统计不写
    ./venv/bin/python wb_conv_export.py --quiet     # cron 用
"""
from __future__ import annotations

import glob
import json
import os
import re
import sqlite3
import sys
import time
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import config
import conv_import_doubao as doubao
import conv_origins

MAX_TEXT = 4000
STATE_NAME = 'wb_conv_state.json'
SELECTION_FILE = os.path.join(config.DATA_DIR, 'config', 'workbuddy_sources.json')
# 补旧消息来源规则变化时 +1：即使来源映射签名没变，也要对旧状态重跑一次。
ORIGINS_BACKFILL_VERSION = 3


def _wb_candidates():
    """WorkBuddy 客户端可能使用的数据根。

    2026-12-25 起 Mac 上同时存在两个客户端：老版 WorkBuddy 用 ~/.workbuddy，
    新版 WorkBuddy AI 用 ~/.workbuddy-ai；两者的 projects/*.jsonl 和
    workbuddy.db 结构相同。自动导出必须把两边都读到，不能只认老目录。
    """
    home = os.path.expanduser('~')
    cands = []
    try:
        cands.append(os.path.join(config.APPS_ROOT, 'workbuddy', '.workbuddy'))
        # 1.4：APPS_ROOT=/vol2/apps，而 WorkBuddy 在 /vol1/@appdata
        cands.append(os.path.join(os.path.dirname(config.APPS_ROOT), '@appdata',
                                  'workbuddy', '.workbuddy'))
    except Exception:
        pass
    cands += [
        '/vol1/@appdata/workbuddy/.workbuddy',
        '/vol2/@appdata/workbuddy/.workbuddy',
        os.path.join(home, '.workbuddy'),
        os.path.join(home, '.workbuddy-ai'),
    ]
    return [c for c in cands if c]


def stored_selection():
    """用户选定的 WorkBuddy 本机数据根；没有选过返回 None（表示自动发现）。"""
    try:
        with open(SELECTION_FILE, encoding='utf-8') as f:
            data = json.load(f)
        homes = data.get('homes')
        if not isinstance(homes, list):
            return None
        out = []
        for h in homes:
            if isinstance(h, str) and h.strip():
                p = os.path.realpath(os.path.abspath(os.path.expanduser(h.strip())))
                if p not in out:
                    out.append(p)
        return out
    except (OSError, ValueError):
        return None


def save_workbuddy_selection(paths):
    """保存“安装后选择/设置页选择”的本机 WorkBuddy 数据根（不读取任何云端）。"""
    picked = []
    for raw in (paths or []):
        if not isinstance(raw, str) or not raw.strip():
            continue
        p = os.path.realpath(os.path.abspath(os.path.expanduser(raw.strip())))
        if not os.path.isdir(p):
            raise ValueError('选中的 WorkBuddy 目录不存在：%s' % p)
        if p not in picked:
            picked.append(p)
    os.makedirs(os.path.dirname(SELECTION_FILE), exist_ok=True)
    payload = {
        'schema': 1,
        'homes': picked,
        'selected_at': time.strftime('%Y-%m-%d %H:%M:%S'),
    }
    tmp = SELECTION_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, SELECTION_FILE)
    return payload


def _discovered_homes():
    found = []
    for c in _wb_candidates():
        try:
            if os.path.isdir(c):
                rp = os.path.realpath(c)
                if rp not in found:
                    found.append(rp)
        except OSError:
            continue
    return found


def workbuddy_candidates():
    """给安装器/设置页看：本机检测到的 WorkBuddy 版本、路径和当前是否选中。"""
    discovered = _discovered_homes()
    all_paths = list(discovered)
    stored = stored_selection()
    env_path = ''
    for key in ('WB_HOME', 'RAG_WB_HOME'):
        v = (os.environ.get(key) or '').strip()
        if v:
            env_path = os.path.realpath(os.path.abspath(os.path.expanduser(v)))
            break
    if env_path and env_path not in all_paths:
        all_paths.append(env_path)
    if stored is not None:
        active = set(stored)
    elif env_path:
        active = {env_path}
    else:
        active = {p for p in discovered if os.path.isdir(os.path.join(p, 'projects'))}
    out = []
    for p in all_paths:
        base = os.path.basename(p.rstrip(os.sep))
        if base == '.workbuddy':
            name = 'WorkBuddy 老版（~/.workbuddy）'
        elif base == '.workbuddy-ai':
            name = 'WorkBuddy AI 新版（~/.workbuddy-ai）'
        else:
            name = 'WorkBuddy（%s）' % p
        projects = os.path.join(p, 'projects')
        n = len(glob.glob(os.path.join(projects, '*', '*.jsonl'))) if os.path.isdir(projects) else 0
        out.append({
            'id': p,
            'name': name,
            'path': p,
            'exists': os.path.isdir(p),
            'has_projects': os.path.isdir(projects),
            'jsonl_files': n,
            'selected': p in active,
        })
    return {
        'ok': True,
        'candidates': out,
        'selected': sorted(active),
        'selection_file': SELECTION_FILE,
        'selection_saved': stored is not None,
        'env_override': bool(env_path),
    }


def wb_homes() -> list[str]:
    """本次要读的 WorkBuddy 数据根列表。

    WB_HOME / RAG_WB_HOME 是手动指定的单目录，优先且只读它（设置页「高级」）；
    否则自动发现本机所有带 projects/ 的 WorkBuddy 根目录。
    """
    local = []
    for key in ('WB_HOME', 'RAG_WB_HOME'):
        v = (os.environ.get(key) or '').strip()
        if v:
            local = [os.path.abspath(os.path.expanduser(v))]
            break
    if not local:
        stored = stored_selection()
        if stored is not None:
            local = stored
        else:
            local = [c for c in _discovered_homes()
                     if os.path.isdir(os.path.join(c, 'projects'))]
            if not local:
                local = [os.path.expanduser('~/.workbuddy')]
    # S-616/S-620 跨设备：NAS/另一台电脑的 WorkBuddy 由 remote_sources 先拉到
    # <知识根>/系统数据/远程同步/<来源>/home，再与本地选中的目录一起导出。
    try:
        import remote_sources
        local.extend(remote_sources.staged_homes('workbuddy'))
    except Exception:
        pass
    out = []
    for h in local:
        rp = os.path.realpath(os.path.expanduser(h))
        if rp not in out:
            out.append(rp)
    return out


def wb_home() -> str:
    """兼容旧调用：返回自动发现列表里的第一个数据根。"""
    homes = wb_homes()
    return homes[0] if homes else os.path.expanduser('~/.workbuddy')


WB_HOMES = wb_homes()
WB_HOME = WB_HOMES[0]
PROJECTS = os.path.join(WB_HOME, 'projects')
DB = os.path.join(WB_HOME, 'workbuddy.db')
STATE = os.path.join(config.DATA_DIR, STATE_NAME)

# 密钥脱敏：sk- 开头的长串、Bearer token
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


def session_meta(sid: str, db: str | None = None) -> dict:
    """从 WorkBuddy 自己的库里拿标题/工作区，拿不到不影响导出。"""
    db = db or DB
    try:
        con = sqlite3.connect('file:%s?mode=ro' % db, uri=True)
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


def _write_state(payload: dict) -> None:
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        tmp = STATE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, STATE)
    except Exception:
        pass


def _legacy_origin_map(use_homes):
    """session 前缀 → 唯一来源。两台客户端恰好同前缀时视为无法判断。"""
    by = {}
    for home in use_homes:
        origin = conv_origins.workbuddy_origin(home)
        for path in glob.glob(os.path.join(home, 'projects', '*', '*.jsonl')):
            sid8 = os.path.basename(path)[:-6][:8].lower()
            by.setdefault('xiaomi:' + sid8, set()).add((origin['id'], origin['label']))
    return {k: next(iter(v)) for k, v in by.items() if len(v) == 1}


def _backfill_legacy(use_homes):
    """旧导出（md/xiaomi 路径）没有来源字段时，按能唯一对应的 session 补一次。

    不按正文猜测：只有当前选中的 WorkBuddy 数据根里确实有同一 session 的唯一
    来源才补；两台电脑恰好同前缀则保留“历史归档”。映射签名不变时不重复扫。
    """
    try:
        with open(STATE, encoding='utf-8') as fh:
            prev = json.load(fh)
    except (OSError, ValueError):
        prev = {}
    mapping = _legacy_origin_map(use_homes)
    sig = json.dumps(sorted((k, v[0], v[1]) for k, v in mapping.items()),
                     ensure_ascii=False)
    old_sig = str(prev.get('origins_backfill_sig') or '')
    old_ver = str(prev.get('origins_backfill_version') or '')
    if old_sig == sig and old_ver == str(ORIGINS_BACKFILL_VERSION):
        return 0, 0, sig
    updated = removed = 0
    if mapping:
        for path in sorted(glob.glob(os.path.join(config.CONV_DIR, '*.json'))):
            try:
                with open(path, encoding='utf-8') as fh:
                    rows = json.load(fh)
            except (OSError, ValueError):
                continue
            if not isinstance(rows, list):
                continue
            # 先对“已经带来源”的消息查重：2.0.27 已把旧消息补成 origin_id，
            # 2.0.29 再补时不能再只检查没有 origin 的行，否则重复副本永远清不掉。
            seen = set()
            kept = []
            dirty = False
            for m in rows:
                if isinstance(m, dict) and m.get('origin_id'):
                    key = (m.get('session'), m.get('seq'), str(m.get('origin_id')))
                    if key in seen:
                        removed += 1
                        dirty = True
                        continue
                    seen.add(key)
                kept.append(m)
            final = []
            for m in kept:
                if not isinstance(m, dict) or m.get('origin_id'):
                    final.append(m)
                    continue
                hit = mapping.get(str(m.get('session') or ''))
                if not hit:
                    final.append(m)
                    continue
                key = (m.get('session'), m.get('seq'), hit[0])
                if key in seen:
                    # 旧导出正文和新 JSONL 是同一句（只差标题前缀）：补来源后
                    # 会与已有来源消息重复，去掉旧副本，避免同一条出现两次。
                    removed += 1
                    dirty = True
                    continue
                seen.add(key)
                m['origin_id'], m['origin_label'] = hit
                updated += 1
                dirty = True
                final.append(m)
            kept = final
            if dirty:
                tmp = path + '.tmp'
                with open(tmp, 'w', encoding='utf-8') as fh:
                    json.dump(kept, fh, ensure_ascii=False)
                os.replace(tmp, path)
    return updated, removed, sig


def run(dry_run=False, verbose=True, homes=None):
    """导出本机所有 WorkBuddy 客户端（老版 + 新版 WorkBuddy AI）。

    homes 显式给出时只读这些目录；否则自动发现 ~/.workbuddy 与
    ~/.workbuddy-ai 等带 projects/ 的数据根。每份会话自带所属目录的 DB 取标题，
    不会拿老库的标题去套新库里同名的 8 位会话前缀。
    """
    use_homes = []
    for h in (homes or wb_homes()):
        if not h:
            continue
        rp = os.path.realpath(os.path.expanduser(h))
        if os.path.isdir(os.path.join(rp, 'projects')) and rp not in use_homes:
            use_homes.append(rp)
    files = []
    for home in use_homes:
        origin = conv_origins.workbuddy_origin(home)
        for path in sorted(glob.glob(os.path.join(home, 'projects', '*', '*.jsonl'))):
            files.append((path, origin))
    buckets = {}
    sessions = 0
    messages = 0
    for path, origin in files:
        sid = os.path.basename(path)[:-6]
        rows = parse_jsonl(path)
        if not rows:
            continue
        sessions += 1
        meta = session_meta(sid, os.path.join(os.path.dirname(os.path.dirname(
            os.path.dirname(path))), 'workbuddy.db'))
        title = (meta.get('title') or '').strip()
        sname = 'xiaomi:' + sid[:8].lower()
        for i, (role, dt, text) in enumerate(rows):
            e = doubao._entry(role, dt, text)
            e['session'] = sname
            # S-622：同一条消息记下来自哪台电脑/哪个 WorkBuddy 客户端。
            e['origin_id'] = origin['id']
            e['origin_label'] = origin['label']
            # 会话首条挂个标题，页面上能看出「这段在聊什么」
            if i == 0 and title:
                e['text'] = '【%s】\n%s' % (title, e['text'])
            buckets.setdefault(dt.strftime('%Y-%m-%d'), []).append(e)
            messages += 1
    if verbose:
        print('[wb] 会话文件 %d 个，有消息 %d 个，消息 %d 条，涉及 %d 天（%s）'
              % (len(files), sessions, messages, len(buckets), ', '.join(use_homes)))
    added = 0
    legacy_updated = legacy_removed = 0
    if not dry_run:
        added = doubao.merge_days(buckets)
        legacy_updated, legacy_removed, sig = _backfill_legacy(use_homes)
        _write_state({
            'at': time.strftime('%Y-%m-%d %H:%M:%S'),
            'home': use_homes[0] if len(use_homes) == 1 else use_homes,
            'homes': use_homes,
            'files': len(files),
            'sessions': sessions,
            'messages': messages,
            'added': added,
            'legacy_origins': legacy_updated,
            'legacy_duplicates_removed': legacy_removed,
            'origins_backfill_sig': sig,
            'origins_backfill_version': ORIGINS_BACKFILL_VERSION,
        })
    if verbose:
        print('[wb] 新增入库 %d 条' % added)
    return {'files': len(files), 'sessions': sessions, 'messages': messages,
            'added': added, 'homes': use_homes, 'legacy_origins': legacy_updated,
            'legacy_duplicates_removed': legacy_removed}


def main():
    args = set(sys.argv[1:])
    if '--list-sources' in args:
        print('KBJSON' + json.dumps(workbuddy_candidates(), ensure_ascii=False))
        return
    if '--select' in args:
        i = sys.argv.index('--select')
        try:
            out = save_workbuddy_selection(sys.argv[i + 1:])
            print('KBJSON' + json.dumps({'ok': True, **out}, ensure_ascii=False))
        except Exception as e:  # noqa: BLE001
            print('KBJSON' + json.dumps({'ok': False, 'error': str(e)}, ensure_ascii=False))
            raise SystemExit(2)
        return
    run(dry_run='--dry' in args, verbose='--quiet' not in args)


if __name__ == '__main__':
    main()
