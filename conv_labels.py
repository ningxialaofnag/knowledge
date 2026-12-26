#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S-622：同步到知识中枢后的会话改名 / 备注。

只保存“知识中枢里的显示名与备注”，键是 (origin_id, session)：
  - 重复同步时消息继续带同一个来源 id 与会话 id，所以自定义名字不会丢；
  - 多台设备里恰好同名的会话也靠 origin_id 分开；
  - 不改远端原件，不回写 WorkBuddy/DSH 的会话标题；
  - 配置文件放在知识存储根内：<根>/系统数据/config/conversation_labels.json。

没有配置知识根（旧布局/测试）时退回 config.DATA_DIR/config，保持可运行。
"""
from __future__ import annotations

import json
import os
import re
import time

import config
import conv_origins

LABELS_REL = os.path.join('系统数据', 'config', 'conversation_labels.json')
MAX_NAME = 120
MAX_NOTE = 500
MAX_ORIGIN = 120
MAX_SESSION = 200
_TITLE = re.compile(r'^【([^\n]{1,80})】\n')
_BAD_KEY = re.compile(r'[\x00-\x1f\x7f|]')


def _root(root=None) -> str:
    value = root or getattr(config, 'KNOWLEDGE_ROOT', '') or ''
    return os.path.realpath(os.path.abspath(os.path.expanduser(str(value)))) if value else ''


def labels_path(root=None) -> str:
    root = _root(root)
    if root:
        return os.path.join(root, LABELS_REL)
    return os.path.join(config.DATA_DIR, 'config', 'conversation_labels.json')


def _clean_key_part(value, label, limit):
    s = str(value or '').strip()
    if not s:
        raise ValueError('%s 不能为空' % label)
    if len(s) > limit or _BAD_KEY.search(s):
        raise ValueError('%s 不合法（过长或含控制字符/竖线）' % label)
    return s


def make_key(origin_id, session) -> str:
    oid = _clean_key_part(origin_id, '来源', MAX_ORIGIN)
    sid = _clean_key_part(session, '会话', MAX_SESSION)
    return oid + '|' + sid


def _clean_text(value, limit, label, multiline=False) -> str:
    text = str(value or '').replace('\x00', '')
    if multiline:
        text = text.replace('\r\n', '\n').replace('\r', '\n')
        text = re.sub(r'\n{3,}', '\n\n', text).strip()
    else:
        text = re.sub(r'\s+', ' ', text).strip()
    if len(text) > limit:
        raise ValueError('%s最多 %d 个字' % (label, limit))
    return text


def _empty_record(origin_id='', session=''):
    return {'origin_id': origin_id, 'session': session,
            'display_name': '', 'note': '', 'updated_at': ''}


def load(root=None) -> dict:
    path = labels_path(root)
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    items = data.get('items') if isinstance(data, dict) else {}
    out = {}
    if isinstance(items, dict):
        for key, row in items.items():
            if not isinstance(row, dict):
                continue
            try:
                oid = _clean_key_part(row.get('origin_id'), '来源', MAX_ORIGIN)
                sid = _clean_key_part(row.get('session'), '会话', MAX_SESSION)
                if make_key(oid, sid) != key:
                    continue
                name = _clean_text(row.get('display_name'), MAX_NAME, '显示名')
                note = _clean_text(row.get('note'), MAX_NOTE, '备注', multiline=True)
            except ValueError:
                continue
            if not name and not note:
                continue
            out[key] = {'origin_id': oid, 'session': sid,
                        'display_name': name, 'note': note,
                        'updated_at': str(row.get('updated_at') or '')}
    return {'schema': 1, 'items': out}


def _write(data, root=None):
    path = labels_path(root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def get(origin_id, session, root=None) -> dict:
    key = make_key(origin_id, session)
    row = load(root)['items'].get(key)
    if row:
        return dict(row)
    return _empty_record(key.split('|', 1)[0], key.split('|', 1)[1])


def save_entry(origin_id, session, display_name='', note='', root=None) -> dict:
    """保存或清除一条显示名/备注；两者都为空即恢复默认显示。"""
    key = make_key(origin_id, session)
    oid, sid = key.split('|', 1)
    name = _clean_text(display_name, MAX_NAME, '显示名')
    memo = _clean_text(note, MAX_NOTE, '备注', multiline=True)
    data = load(root)
    if not name and not memo:
        rec = _empty_record(oid, sid)
        data['items'].pop(key, None)
    else:
        rec = {'origin_id': oid, 'session': sid,
               'display_name': name, 'note': memo,
               'updated_at': time.strftime('%Y-%m-%d %H:%M:%S')}
        data['items'][key] = rec
    _write(data, root)
    return dict(rec)


def _default_name(msg: dict) -> str:
    text = str(msg.get('text') or '').strip()
    m = _TITLE.match(text)
    title = m.group(1).strip() if m else text.splitlines()[0].strip() if text else ''
    title = re.sub(r'^[#>*\-\s]+', '', title)
    title = re.sub(r'[*`]', '', title).strip()
    if len(title) > 48:
        title = title[:47].rstrip() + '…'
    return title


def annotate_detail(rows, root=None) -> list[dict]:
    """给对话详情行补上来源/自定义名备注，并返回本日会话摘要。"""
    items = load(root)['items']
    remote_labels = conv_origins.remote_label_map(root)
    sessions = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        sid = str(row.get('session') or '')
        if not sid:
            continue
        oid, label = conv_origins.message_origin(row, remote_labels)
        key = oid + '|' + sid
        rec = items.get(key) or _empty_record(oid, sid)
        row['origin_id'] = oid
        row['origin_label'] = label
        row['display_name'] = rec['display_name']
        row['note'] = rec['note']
        info = sessions.get(key)
        if info is None:
            info = {'key': key, 'origin_id': oid, 'origin_label': label,
                    'session': sid, 'display_name': rec['display_name'],
                    'note': rec['note'], 'count': 0, 'default_name': ''}
            sessions[key] = info
        info['count'] += 1
        if not info['default_name'] and row.get('role') == 'user':
            info['default_name'] = _default_name(row)
    out = list(sessions.values())
    for info in out:
        if not info['default_name']:
            info['default_name'] = info['session']
    return out
