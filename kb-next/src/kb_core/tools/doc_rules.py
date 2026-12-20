# 由 scripts/extract_kb_core.py 从 rag-stack/tools/doc_rules.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/doc_rules.py — 写作规范知识（按需取用）。

模型脑子里的「公文格式国标」是模糊的：字号记成三号、行距记成 1.5 倍、
发文字号年份用方括号。这些不是能力问题，是没查资料。

与其把几万字规范全塞进系统提示（每轮都烧 token），不如做成按需检索：
写公文前查格式，写制度前查必备要素，看到表格少查表格规范。
"""
from __future__ import annotations

import os

from kb_core import config
from kb_core.tools.registry import PERM_READ, tool

RULES_DIR = config.KB_WRITING_RULES_DIR

# 每个文件的触发词。宁可多召回一篇，也不要写公文时不查格式。
_INDEX = {
    'master-style': {
        'title': '大师范：正式文稿的写法标准（反例/正例对照）',
        'desc': '落地四要素、句式、禁用清单、必须成表的内容、各文种语体、交付前 12 条自检',
        'keys': ['写法', '怎么', '大师', '内行', '落地', '条文', '条款', '套话',
                 '空话', '反例', '正例', '语体', '句式', '自检', '质量', '写得好',
                 '水平', '专业'],
    },
    'gongwen-format': {
        'title': '党政机关公文格式（GB/T 9704-2012）',
        'desc': '版心尺寸、字体字号、行距、发文字号、成文日期、印章、版记',
        'keys': ['公文', '红头', '版式', '格式', '排版', '字号', '字体', '行距',
                 '版心', '发文字号', '签发人', '版记', '印章', '页码', '红头文件',
                 '通知', '请示', '报告', '函', '纪要', '意见', '批复'],
    },
    'numbers-wording': {
        'title': '数字用法与规范用语',
        'desc': '阿拉伯数字/汉字数字、百分比、日期、称谓、时限、空话替换',
        'keys': ['数字', '百分比', '百分数', '日期', '年份', '称谓', '用语',
                 '口径', '空话', '套话', '时限', '计量单位', '二和两', '数额'],
    },
    'doctypes': {
        'title': '各文种必备要素',
        'desc': '通知/请示/报告/函/纪要/制度/方案/招标文件/技术规范的结构与必备项',
        'keys': ['制度', '办法', '规定', '方案', '招标', '投标', '技术规范',
                 '标准', '立项', '可研', '汇报', '文种', '要素', '结构', '章节',
                 '总则', '附则', '职责', '考核'],
    },
    'tables': {
        'title': '表格：什么内容该做成表',
        'desc': '判断标准、各文种常用表、表格规格与反例',
        'keys': ['表格', '表', '清单', '台账', '分工表', '评分表', '进度表',
                 '指标表', '对比表'],
    },
    'dianli': {
        'title': '电力行业写作常识',
        'desc': '主体称谓、电压等级、设备术语、两票三制、常用指标、标准与政策索引',
        'keys': ['电力', '电网', '变电站', '线路', '配电', '输电', '调度', '供电',
                 '发电', '继电保护', '两票三制', '等保', '电力监控', '新能源',
                 '光伏', '风电', '变压器', 'kV'],
    },
    'common-errors': {
        'title': '高频差错清单',
        'desc': '错别字、标点、编号、结构、内容五类差错 + 30 秒自检清单',
        'keys': ['错别字', '差错', '检查', '校对', '审稿', '错', '病句', '规范',
                 '自检', '质检', '改错'],
    },
}


def _files() -> dict[str, str]:
    out = {}
    try:
        names = sorted(os.listdir(RULES_DIR))
    except OSError:
        return out
    for n in names:
        if n.endswith('.md'):
            out[os.path.splitext(n)[0]] = os.path.join(RULES_DIR, n)
    return out


def _read(path: str) -> str:
    try:
        with open(path, encoding='utf-8') as f:
            return f.read()
    except OSError:
        return ''


def _pick(topic: str) -> list[str]:
    """挑出相关的规范文件，按相关度排序。"""
    t = (topic or '').strip()
    if not t:
        return []
    picked = []
    for key, meta in _INDEX.items():
        hits = sum(1 for k in meta['keys'] if k in t)
        if hits:
            picked.append((hits, key))
    if picked:
        picked.sort(reverse=True)
        return [k for _, k in picked]
    # 触发词没命中：按内容里出现的两字词兜一下
    best = []
    for key, path in _files().items():
        text = _read(path)
        score = sum(text.count(t[i:i + 2]) for i in range(max(1, len(t) - 1)))
        if score:
            best.append((score, key))
    best.sort(reverse=True)
    return [k for _, k in best[:1]]


@tool(
    name='doc_rules',
    description=(
        '查写作规范：公文格式国标、数字与用语规范、各文种必备要素、表格规范、'
        '高频差错清单。写公文/通知/请示/制度/招标文件前，或拿不准字号行距、'
        '数字写法、称谓、某文种该有哪些章节时调用。'
        '不传 topic 则返回规范目录。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'topic': {'type': 'string', 'description': '要查什么，如「公文格式」「制度要素」「数字用法」「表格」「错别字」', 'default': ''},
        },
    },
    permission=PERM_READ,
)
def doc_rules(topic: str = '') -> str:
    files = _files()
    if not files:
        return '写作规范库为空（writing/rules 下没有文件）。'

    keys = _pick(topic)
    if not keys:
        lines = ['写作规范目录（用 topic 指定要查的内容）：', '']
        for key, meta in _INDEX.items():
            if key in files:
                lines.append(f'- {key}：{meta["title"]}——{meta["desc"]}')
        lines.append('')
        lines.append('示例：topic="公文格式"、topic="制度要素"、topic="数字用法"')
        return '\n'.join(lines)

    out = []
    for key in keys[:2]:
        path = files.get(key)
        if not path:
            continue
        text = _read(path)
        if text:
            out.append(text)
    if not out:
        return f'没有找到与「{topic}」对应的规范。'
    return '\n\n---\n\n'.join(out)[:12000]


def rules_summary() -> str:
    """给系统提示用的一句话目录（不展开正文）。"""
    return '；'.join(f'{m["title"]}' for k, m in _INDEX.items() if k in _files())
