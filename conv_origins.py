#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""会话来源身份：区分“哪台电脑 / 哪个 WorkBuddy、DSH 来源”。

S-622 前，会话只按类型归到豆包 / 巴比 / DSH；多台电脑或同一台电脑同时开了
WorkBuddy 老版、AI 新版时，同步后的消息无法说明来自哪一份本机记录。这里给
每条新同步消息写入稳定的 origin_id 与显示用 origin_label：

  - 本机 WorkBuddy：wb-local:<目录哈希>，显示如“WorkBuddy 老版（这台 Mac）”
  - 本机 DSH：dsh-local:<目录哈希>，显示“DSH（这台 Mac）”
  - 跨设备来源（remote_sources）：rs:<来源id>，显示用户起的来源名
  - 历史消息没有 origin 字段：按来源类型归到 wb-legacy / dsh-legacy，不猜测设备

origin_id 是改名/备注复用的键的一部分，只由数据目录和来源 id 决定，不随对话
标题变化；它不会写回 WorkBuddy、DSH 或远端原件。
"""
from __future__ import annotations

import hashlib
import os

import config


def _abs(path: str) -> str:
    return os.path.realpath(os.path.abspath(os.path.expanduser(str(path or ''))))


def _path_id(path: str) -> str:
    return hashlib.sha1(_abs(path).encode('utf-8')).hexdigest()[:10]


def _knowledge_root(root=None) -> str:
    value = root or getattr(config, 'KNOWLEDGE_ROOT', '') or ''
    return _abs(value) if value else ''


def remote_label_map(root=None) -> dict:
    """当前远程来源 id → 用户起的名字；来源改名后旧消息也显示新名字。"""
    root = _knowledge_root(root)
    if not root:
        return {}
    try:
        import remote_sources
        cfg = remote_sources.load_config(root)
    except Exception:
        return {}
    out = {}
    for src in cfg.get('sources') or []:
        sid = str(src.get('id') or '')
        name = str(src.get('name') or '').strip()
        if sid and name:
            out['rs:' + sid] = name
    return out


def _remote_origin_for_home(kind: str, home: str, root=None):
    root = _knowledge_root(root)
    if not root:
        return None
    try:
        import remote_sources
        cfg = remote_sources.load_config(root)
    except Exception:
        return None
    target = _abs(home)
    for src in cfg.get('sources') or []:
        if src.get('kind') != kind:
            continue
        staged = _abs(os.path.join(remote_sources.source_stage(root, src), 'home'))
        if staged == target:
            return {'id': 'rs:' + str(src.get('id')),
                    'label': str(src.get('name') or '').strip() or '跨设备来源',
                    'kind': kind, 'remote': True}
    return None


def workbuddy_origin(home: str, root=None) -> dict:
    """WorkBuddy 数据目录对应的稳定来源身份。"""
    home = _abs(home)
    remote = _remote_origin_for_home('workbuddy', home, root)
    if remote:
        return remote
    base = os.path.basename(home.rstrip(os.sep))
    if base == '.workbuddy':
        label = 'WorkBuddy 老版（这台 Mac）'
    elif base == '.workbuddy-ai':
        label = 'WorkBuddy AI 新版（这台 Mac）'
    else:
        label = 'WorkBuddy（%s · 这台 Mac）' % (base or '本机目录')
    return {'id': 'wb-local:' + _path_id(home), 'label': label,
            'kind': 'workbuddy', 'remote': False}


def dsh_origin(home: str, root=None) -> dict:
    """DSH 数据根（含 sessions/ 的 .dsh 目录）对应的稳定来源身份。"""
    home = _abs(home)
    remote = _remote_origin_for_home('dsh', home, root)
    if remote:
        return remote
    return {'id': 'dsh-local:' + _path_id(home), 'label': 'DSH（这台 Mac）',
            'kind': 'dsh', 'remote': False}


def _session_kind(session: str) -> str:
    sid = str(session or '').strip()
    if sid.startswith('doubao'):
        return 'doubao'
    if sid.startswith('dsh:'):
        return 'dsh'
    if sid == 'bus' or sid.startswith('xiaomi'):
        return 'babi'
    if len(sid) >= 36 and sid[8:9] == '-' and sid[13:14] == '-' and sid[18:19] == '-':
        return 'babi'
    return 'other'


_LEGACY = {
    'doubao': ('doubao', '豆包'),
    'babi': ('wb-legacy', 'WorkBuddy（历史归档）'),
    'dsh': ('dsh-legacy', 'DSH（历史归档）'),
    'other': ('other-legacy', '其他来源（历史归档）'),
}


def message_origin(message: dict, remote_labels=None) -> tuple[str, str]:
    """给一条归档消息解析 (origin_id, origin_label)。"""
    msg = message if isinstance(message, dict) else {}
    oid = str(msg.get('origin_id') or '').strip()
    label = str(msg.get('origin_label') or '').strip()
    if not oid:
        oid, label = _LEGACY[_session_kind(msg.get('session'))]
    elif remote_labels:
        label = remote_labels.get(oid) or label
    # 对话记录里的来源软件（Apple Music / 看谱软件 / 知识中枢 …）：跟着会话显示，
    # 不改来源 id，也不影响远程来源改名。
    app = str(msg.get('app_label') or '').strip()
    if app and app not in label:
        label = (label + ' · ' + app) if label else app
    return oid, label
