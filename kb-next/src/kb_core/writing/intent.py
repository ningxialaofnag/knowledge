# 由 scripts/extract_kb_core.py 从 rag-stack/writing_v2/intent.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""writing_v2.intent — 判断一句话是不是「写作/修改/审查」需求。

为什么要有：用户问「怎么写请示」是在问知识，用户说「写一份请示」是给任务。
两者都要走对话窗口，但后者必须进六步流水线（不许直接吐一段稿子）。
判据放在代码里，不靠提示词，否则模型心情好就跳步。
"""
from __future__ import annotations

# 「我要产出一份文稿」的动词
DO_VERBS = ('起草', '撰写', '写一份', '写个', '写篇', '拟一份', '拟个', '拟稿',
            '生成一份', '生成一个', '出一份', '帮我写', '帮忙写', '给我写',
            '代拟', '成稿', '出稿', '写一个', '写一篇', '写一段')
# 「改/审既有文稿」的动词
FIX_VERBS = ('修改', '润色', '校对', '审查', '审核', '审稿', '把关', '复核',
             '合规审查', '立项审核', '退回重写', '改一下', '修订', '核一遍')

GENRES = ('请示', '报告', '通知', '函', '会议纪要', '纪要', '批复', '意见',
          '立项建议书', '可行性研究报告', '可研报告', '技术方案', '审查意见',
          '制度', '办法', '规定', '总结', '计划', '方案', '说明', '汇报材料',
          '对外介绍', '宣传介绍', '产品介绍', '企业介绍', '单位介绍')

# 这些问法是在问「怎么做」，不是派活
ASK_PATTERNS = ('怎么写', '如何写', '怎样写', '怎么写好', '有什么要求', '有什么规范',
                '格式是什么', '需要哪些要素', '能不能写', '可不可以写', '写作要点',
                '什么区别', '模板在哪', '有没有模板')

TASK_TYPES = {
    '立项审核': ('立项审核', '立项审查', '立项评审'),
    '合规审查': ('合规审查', '合规检查', '合规性'),
    '校对': ('校对', '核一遍', '查错', '错别字'),
    '修改': ('修改', '润色', '修订', '改一下', '退回重写', '复核', '审稿', '把关', '审查', '审核'),
    '起草': ('起草', '撰写', '写一份', '写个', '拟一份', '拟稿', '生成一份', '出一份', '代拟'),
}


def detect_genre(text: str) -> str:
    t = text or ''
    # 长的先匹配：「立项建议书」不能被「方案」抢走
    for g in sorted(GENRES, key=len, reverse=True):
        if g in t:
            return g
    # 「给客户/给用户做个介绍」没有点明文种名，但意图已经是对外介绍。
    # 只在出现明确的外部读者指向时命中，避免把「介绍信」等文种抢走。
    if '介绍' in t and any(
        marker in t for marker in
        ('给客户', '给用户', '给外部', '面向客户', '面向用户', '对外', '宣传')
    ):
        return '对外介绍'
    return ''


def detect_task_type(text: str) -> str:
    t = text or ''
    for name, keys in TASK_TYPES.items():
        if any(k in t for k in keys):
            return name
    return ''


def is_writing_request(text: str) -> bool:
    """只有「明确派活」才算，问知识/问格式一律不算。"""
    t = (text or '').strip()
    if not t or len(t) < 4:
        return False
    if any(p in t for p in ASK_PATTERNS):
        return False
    # 以问号结尾且没有产出动词 → 当成提问
    has_do = any(v in t for v in DO_VERBS)
    has_fix = any(v in t for v in FIX_VERBS)
    if not (has_do or has_fix):
        return False
    genre = detect_genre(t)
    if has_fix:
        # 「审查一下这份意见」「修改这段文字」都算；「审查标准有哪些」已被 ASK 拦掉
        return True
    # 起草类：要么点了文种，要么说了要写多长/给谁看
    return bool(genre) or any(k in t for k in ('字', '篇幅', '提纲', '大纲'))


def classify(text: str) -> dict:
    """给上层一个可直接用的结论。"""
    ok = is_writing_request(text)
    return {
        'is_task': ok,
        'task_type': detect_task_type(text) if ok else '',
        'genre': detect_genre(text) if ok else '',
        'reason': '派活' if ok else ('问知识' if any(p in (text or '') for p in ASK_PATTERNS)
                                     else '无产出动词'),
    }
