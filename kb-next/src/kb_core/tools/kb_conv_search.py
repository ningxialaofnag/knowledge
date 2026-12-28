# kb-next 新增工具（S-721，2026-12-28）：已登记到 tools/registry.py 的 load_builtin_tools。
#!/usr/bin/env python3
"""kb_conv_search.py — 在知识库的对话归档里检索历史聊天（豆包 / DSH / 巴比等）。

为什么单独做这个工具：
- 知识库的「整理库/对话记录」只覆盖已经整理入库的会话；「对话记录/YYYY-MM-DD.json」
  是每天同步下来的原始归档，可能比向量索引新几天。
- 用户说“我跟豆包的聊天/昨天 DSH 干了什么”时，智能体应该先来这里找，找不到
  再说缺资料，而不是回答“我没有访问豆包的权限”或让用户重新粘贴。
"""
from __future__ import annotations

import glob
import json
import os
import re
from collections import Counter
from datetime import date, timedelta

from kb_core import config
from kb_core.tools.registry import PERM_READ, tool

SOURCE_ALIASES = {
    '': 'all',
    'all': 'all',
    '全部': 'all',
    '豆包': 'doubao',
    'doubao': 'doubao',
    'dsh': 'dsh',
    'deepseek harneess': 'dsh',
    '巴比': 'babi',
    'babi': 'babi',
    '小蜜': 'babi',
    'workbuddy': 'babi',
    '其他': 'other',
    'other': 'other',
}
SOURCE_NAMES = {'doubao': '豆包', 'dsh': 'DSH', 'babi': '巴比', 'other': '其他'}
_UUID = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-', re.I)


def classify_source(session: object) -> str:
    s = str(session or '').strip()
    if not s:
        return 'other'
    if s.startswith('doubao'):
        return 'doubao'
    if s.startswith('dsh:'):
        return 'dsh'
    if s == 'bus' or s.startswith('xiaomi') or _UUID.match(s):
        return 'babi'
    return 'other'


def _norm_source(value: object) -> str:
    raw = str(value or '').strip()
    if raw in SOURCE_ALIASES:
        return SOURCE_ALIASES[raw]
    return SOURCE_ALIASES.get(raw.lower(), 'all')


def _day_files() -> list[tuple[str, str]]:
    pattern = os.path.join(str(config.KB_CONV_DIR or ''), '*.json')
    out: list[tuple[str, str]] = []
    for path in glob.glob(pattern):
        m = re.fullmatch(r'(\d{4}-\d{2}-\d{2})\.json', os.path.basename(path))
        if m:
            out.append((m.group(1), path))
    out.sort()
    return out


def _select_days(files: list[tuple[str, str]], *, day: str, days: int) -> list[tuple[str, str]]:
    if not files:
        return []
    if day:
        exact = [item for item in files if item[0] == day]
        return exact
    n = max(1, min(int(days or 2), 60))
    try:
        today = date.today()
        cutoff = (today - timedelta(days=n - 1)).isoformat()
        recent = [item for item in files if item[0] >= cutoff]
    except Exception:
        recent = []
    # 归档日期晚于本机日期或当天还没同步时，退回最近 n 个有文件的日子。
    return recent if recent else files[-n:]


def _load_day(path: str) -> list[dict]:
    try:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
    except Exception:
        return []
    rows = data if isinstance(data, list) else data.get('messages') if isinstance(data, dict) else []
    return [row for row in rows if isinstance(row, dict)]


def _role_label(role: object) -> str:
    r = str(role or '').lower()
    return {'user': '用户', 'assistant': '助手'}.get(r, r or '消息')


@tool(
    name='kb_conv_search',
    description=(
        '在知识库的对话归档里找用户与各助手的聊天记录（豆包 / DSH / 巴比）。'
        '用户提到“我和豆包/DSH 的聊天”“豆包帮我做过什么”“昨天/这两天的对话”时，'
        '先用它查（可按来源、日期、关键词），不要声称没有访问权限或让用户粘贴已有记录。'
        'mode=digest 看某几天的聊天概况；mode=snippets 按关键词找原话。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'query': {
                'type': 'string',
                'description': '关键词（空格分隔，需全部命中）；留空或 mode=digest 时按日期列概况',
                'default': '',
            },
            'source': {
                'type': 'string',
                'description': '来源：豆包 / DSH / 巴比 / all，默认 all',
                'default': 'all',
            },
            'date': {
                'type': 'string',
                'description': '只看某一天，格式 YYYY-MM-DD；不填按 days 取最近几天',
                'default': '',
            },
            'days': {
                'type': 'integer',
                'description': '最近几天（含今天），默认 2，最大 60',
                'default': 2,
            },
            'mode': {
                'type': 'string',
                'description': 'snippets=按关键词找原话（默认）；digest=按天给聊天概况',
                'default': 'snippets',
            },
            'limit': {
                'type': 'integer',
                'description': '最多返回多少条命中/每天最多列多少条用户消息，默认 8',
                'default': 8,
            },
        },
        'required': [],
    },
    permission=PERM_READ,
)
def kb_conv_search(
    query: str = '',
    source: str = 'all',
    date: str = '',
    days: int = 2,
    mode: str = 'snippets',
    limit: int = 8,
) -> str:
    q = str(query or '').strip()
    src = _norm_source(source)
    day = str(date or '').strip()
    if day and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day):
        return '日期格式应为 YYYY-MM-DD。'
    mode = 'digest' if str(mode or '').strip().lower() == 'digest' or not q else 'snippets'
    try:
        max_rows = max(1, min(int(limit or 8), 30))
    except (TypeError, ValueError):
        max_rows = 8
    files = _day_files()
    if not files:
        return (
            '对话归档目录里没有可读的按天记录（对话记录/YYYY-MM-DD.json）。'
            '这不是“没有权限”；可以改用 kb_search 查已整理入库的对话摘要。'
        )
    picked = _select_days(files, day=day, days=int(days or 2))
    if not picked:
        first, last = files[0][0], files[-1][0]
        return f'对话归档里没有 {day} 的记录（现有归档 {first} ~ {last}）。'

    source_label = '全部来源' if src == 'all' else SOURCE_NAMES.get(src, src)
    if mode == 'digest':
        return _digest(picked, src, source_label, max_rows)
    return _snippets(picked, src, source_label, q, max_rows)


def _snippets(
    picked: list[tuple[str, str]],
    src: str,
    source_label: str,
    q: str,
    limit: int,
) -> str:
    tokens = [tok.lower() for tok in q.split() if tok]
    hits: list[dict] = []
    scanned = 0
    for day, path in reversed(picked):
        rows = _load_day(path)
        for seq, row in enumerate(rows):
            session = str(row.get('session') or '')
            kind = classify_source(session)
            if src != 'all' and kind != src:
                continue
            scanned += 1
            text = str(row.get('text') or '')
            low = text.lower()
            if tokens and not all(tok in low for tok in tokens):
                continue
            hits.append(
                {
                    'day': day,
                    'time': str(row.get('time') or ''),
                    'source': SOURCE_NAMES.get(kind, kind),
                    'session': session,
                    'role': _role_label(row.get('role')),
                    'text': text,
                    'seq': seq,
                }
            )
    span = f'{picked[0][0]} ~ {picked[-1][0]}' if len(picked) > 1 else picked[0][0]
    if not hits:
        return (
            f'在对话归档（{source_label}，{span}，{len(picked)} 天 / {scanned} 条消息）'
            f'里没有找到包含「{q}」的消息。可以扩大 days（如 14）、换关键词，'
            '或改用 kb_search 查已整理入库的对话摘要；仍没有再把缺少的内容告诉用户。'
        )
    hits = hits[-limit:]
    lines = [
        f'对话归档检索：来源={source_label}，{span}，扫描 {scanned} 条消息，'
        f'命中含「{q}」的 {len(hits)} 条（最多显示 {limit} 条）：',
        '',
    ]
    for hit in hits:
        text = re.sub(r'\s+', ' ', hit['text']).strip()
        if len(text) > 260:
            text = text[:260] + '…'
        lines.append(
            f'- [{hit["day"]} {hit["time"]} {hit["source"]} {hit["role"]}] {text}'
        )
    lines.append('')
    lines.append('提示：需要更完整的内容时，用 query 缩小到具体话题再查；引用时注明日期与来源。')
    return '\n'.join(lines)


def _digest(
    picked: list[tuple[str, str]],
    src: str,
    source_label: str,
    limit: int,
) -> str:
    lines = [f'对话归档概况：来源={source_label}，共 {len(picked)} 天。', '']
    budget = 3600
    for day, path in reversed(picked):
        rows = _load_day(path)
        counts: Counter[str] = Counter()
        user_msgs: list[dict] = []
        assistant_msgs: list[dict] = []
        for row in rows:
            kind = classify_source(str(row.get('session') or ''))
            if src != 'all' and kind != src:
                continue
            role = str(row.get('role') or '').lower()
            counts[role or 'other'] += 1
            item = {
                'time': str(row.get('time') or ''),
                'text': re.sub(r'\s+', ' ', str(row.get('text') or '')).strip(),
            }
            if role == 'user':
                user_msgs.append(item)
            elif role == 'assistant':
                assistant_msgs.append(item)
        total = sum(counts.values())
        breakdown = '、'.join(
            f'{_role_label(role)} {counts[role]} 条' for role in ('user', 'assistant') if counts[role]
        )
        chunk = f'【{day}】{source_label} {total} 条（{breakdown or "无消息"}）'
        lines.append(chunk)
        if not total:
            continue
        shown = 0
        for item in user_msgs[-limit:]:
            snippet = item['text'][:90] + ('…' if len(item['text']) > 90 else '')
            line = f'  · {item["time"]} 用户：{snippet}'
            if len(line) > budget:
                break
            lines.append(line)
            budget -= len(line) + 1
            shown += 1
        if shown == 0 and assistant_msgs:
            for item in assistant_msgs[-limit:]:
                snippet = item['text'][:90] + ('…' if len(item['text']) > 90 else '')
                line = f'  · {item["time"]} 助手：{snippet}'
                if len(line) > budget:
                    break
                lines.append(line)
                budget -= len(line) + 1
        if budget <= 0:
            lines.append('  （篇幅已截断，可指定更少天数或按关键词用 snippets 查）')
            break
    lines.extend(
        [
            '',
            '提示：这是每天的对话概况（用户话题为主）。要核对“豆包具体做了什么/说了什么”，'
            '请用 mode=snippets 加关键词再查原话，不要凭这些标题扩写事实。',
        ]
    )
    return '\n'.join(lines)
