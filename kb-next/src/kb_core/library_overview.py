"""知识库自述：把「库里有什么、在哪、怎么找」喂给智能体。

用户 2026-12-28 指出：写前智能体不知道「豆包」是什么，也不知道对话记录就在
知识库里，反过来让用户粘贴。根因是提示词只给了文种/技能规则，没给知识库的
结构和来源说明。这里按真实目录生成一段短概览，缓存 30 秒，注入写前与对话
提示词；只做只读扫描，不改任何数据。
"""
from __future__ import annotations

import glob
import json
import os
import re
import time
from collections import Counter

from kb_core import config

_CACHE: dict[str, object] = {'sig': '', 'text': ''}
_TTL = 30.0
_SOURCE_NAMES = {'doubao': '豆包', 'dsh': 'DSH', 'babi': '巴比', 'other': '其他'}
_UUID = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-', re.I)


def _classify(session: object) -> str:
    s = str(session or '').strip()
    if s.startswith('doubao'):
        return 'doubao'
    if s.startswith('dsh:'):
        return 'dsh'
    if s == 'bus' or s.startswith('xiaomi') or _UUID.match(s):
        return 'babi'
    return 'other'


def _knowledge_root() -> str:
    root = str(getattr(config, 'KNOWLEDGE_ROOT', '') or '')
    if root:
        return root
    sources = str(getattr(config, 'KB_SOURCES_ROOT', '') or '')
    return os.path.dirname(sources) if sources else ''


def _conv_files() -> list[str]:
    pattern = os.path.join(str(getattr(config, 'KB_CONV_DIR', '') or ''), '*.json')
    return sorted(glob.glob(pattern), reverse=True)


def _signature(files: list[str]) -> str:
    parts = [str(getattr(config, 'KB_CONV_DIR', '')), str(getattr(config, 'KB_SOURCES_ROOT', ''))]
    for path in files[:3]:
        try:
            parts.append(f'{os.path.basename(path)}:{os.path.getmtime(path)}')
        except OSError:
            parts.append(os.path.basename(path))
    return '|'.join(parts)


def _latest_counts(files: list[str], limit: int = 2) -> list[str]:
    lines: list[str] = []
    for path in files[:limit]:
        day = os.path.basename(path)[:-5]
        try:
            with open(path, encoding='utf-8') as fh:
                rows = json.load(fh)
        except Exception:
            continue
        if not isinstance(rows, list):
            continue
        counts: Counter[str] = Counter()
        for row in rows:
            if not isinstance(row, dict):
                continue
            kind = _classify(row.get('session'))
            if kind in ('doubao', 'dsh', 'babi'):
                counts[kind] += 1
        if counts:
            desc = '、'.join(
                f'{_SOURCE_NAMES[key]} {counts[key]} 条'
                for key in ('doubao', 'dsh', 'babi')
                if counts[key]
            )
            lines.append(f'  · {day}：{desc}')
    return lines


def _subdirs(path: str) -> list[str]:
    try:
        return sorted(
            name for name in os.listdir(path)
            if os.path.isdir(os.path.join(path, name)) and not name.startswith('.')
        )
    except OSError:
        return []


def build_overview(*, refresh: bool = False) -> str:
    """返回给模型看的简短知识库概览；任何读取失败都退回静态说明，不阻断写作。"""
    files = _conv_files()
    sig = _signature(files)
    now = time.time()
    if (
        not refresh
        and _CACHE.get('sig') == sig
        and isinstance(_CACHE.get('text'), str)
        and now - float(_CACHE.get('at') or 0) < _TTL
    ):
        return str(_CACHE['text'])
    lines = ['【知识库概览｜系统自动提供】']
    try:
        parts = [
            '知识库不是空库：用户的文档与聊天记录都持续归档在这里。目录分「原件库」'
            '（原始文档与附件）、「整理库」（已按会议纪要/对话记录/政策法规/方案报告/'
            '标准规范/项目资料/待确认等分类）、「对话记录」（按天的原始对话归档）、'
            '「收件箱」「外部采集」等。'
        ]
        try:
            from kb_core import wiki_engine

            st = wiki_engine.stats() or {}
            if st:
                parts.append(
                    f'当前向量库已入库 {int(st.get("sources") or 0)} 份资料、'
                    f'{int(st.get("chunks") or 0)} 个检索块。'
                )
        except Exception:
            pass
        lines.append('- ' + ''.join(parts))
        raw_days = [os.path.basename(p)[:-5] for p in files if re.fullmatch(r'\d{4}-\d{2}-\d{2}', os.path.basename(p)[:-5])]
        if raw_days:
            lines.append(
                f'- 原始对话归档：共 {len(raw_days)} 天（{raw_days[-1]} ~ {raw_days[0]}），'
                '每天 JSON 里有对话记录；涉及最近几天聊了什么，先查原始归档，因为整理入库可能滞后。'
            )
            lines.extend(_latest_counts(files, 2))
        else:
            lines.append('- 原始对话归档目录当前没有按天 JSON；已整理的对话在「整理库/对话记录」。')
        lines.append(
            '- 对话来源名词：豆包 = 用户与豆包 App 的聊天；DSH = DeepSeek Harness 的会话；'
            '巴比 = 小蜜/WorkBuddy。它们都是知识库里的归档，不是外部系统。'
        )
        lines.append(
            '- 查对话请用 `kb_conv_search`（按来源/日期/关键词；digest 看概况、snippets 找原话），'
            '查文档/整理稿用 `kb_search`，读原文用 `doc_read`。不要回答“没有权限访问豆包”或让用户'
            '重新粘贴库里已有的记录；确实查不到时，说明查了哪里、缺哪一段，再向用户确认。'
        )
        lines.append(
            '- 知识目录是动态的：如果用户问“库里有没有/有什么”，先看这里的目录与规模，再用工具核实。'
        )
    except Exception:
        lines = [
            '【知识库概览｜系统自动提供】',
            '- 知识库包含原件库、整理库（对话记录/会议纪要/政策法规/方案报告/标准规范/项目资料等）、对话记录（按天归档）、收件箱、外部采集。',
            '- 豆包、DSH、巴比的聊天记录已在知识库归档：先查 `kb_conv_search`，再查 `kb_search`；不要说自己没有权限访问豆包，也不要让用户粘贴已有记录。',
        ]
    text = '\n'.join(lines)
    _CACHE.update({'sig': sig, 'text': text, 'at': now})
    return text


__all__ = ['build_overview']
