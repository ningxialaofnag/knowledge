# 由 scripts/extract_kb_core.py 从 rag-stack/writing_v2/spec.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""writing_v2.spec — 步骤1：需求解析。

流水线的第一步，也是「偷懒」最容易发生的地方：模型拿到一句「写个请示」就
直接开写。这里先把任务拆干净——体裁、场景、受众、强制约束、章节骨架——
后面每一步都只能围绕这份 spec 干活。

实现分两层：
  1. 确定性解析（正则+词表）：不依赖模型，任何情况下都能给出可用结果；
  2. 模型补全（可选）：把一句话里的隐含约束（时限、单位、依据文件）补出来，
     失败就退回第 1 层，绝不让整条流水线因为一次模型抖动停摆。
"""
from __future__ import annotations

import asyncio
import json
import re

from kb_core import model_port
from kb_core.writing import intent as INTENT
from kb_core.writing import timefocus as TF

# 各文种的默认骨架（来自 skills/ 里沉淀的写法，不靠模型即兴发挥）
SKELETON = {
    '请示': ['请示缘由', '请示事项', '具体建议', '请求批复事项'],
    '报告': ['基本情况', '主要工作与成效', '存在问题', '下一步安排'],
    '通知': ['通知缘由', '有关事项', '工作要求', '联系方式'],
    '函': ['发函缘由', '商洽（询问/答复）事项', '回复要求'],
    '会议纪要': ['会议基本情况', '议定事项', '责任分工与时限'],
    '立项建议书': ['项目背景与必要性', '研究内容与技术路线', '考核指标',
                   '进度安排', '经费预算', '预期成果与效益', '风险与保障措施'],
    '可行性研究报告': ['项目概述', '需求分析与必要性', '技术方案', '投资估算',
                       '效益分析', '风险分析', '结论与建议'],
    '技术方案': ['现状与问题', '总体思路', '技术路线', '实施步骤', '保障措施'],
    '审查意见': ['审查依据', '审查范围', '审查发现', '审查结论', '整改要求'],
    '制度': ['总则', '适用范围', '职责分工', '管理要求', '检查与考核', '附则'],
    '总结': ['工作概况', '主要做法', '成效与数据', '存在问题', '下一年度打算'],
    '对外介绍': ['是什么', '解决什么问题', '能带来什么', '怎么做到', '怎么开始'],
    '宣传介绍': ['是什么', '解决什么问题', '能带来什么', '怎么做到', '怎么开始'],
    '产品介绍': ['是什么', '解决什么问题', '能带来什么', '怎么做到', '怎么开始'],
    '企业介绍': ['是什么', '解决什么问题', '能带来什么', '怎么做到', '怎么开始'],
    '单位介绍': ['是什么', '解决什么问题', '能带来什么', '怎么做到', '怎么开始'],
}

AUDIENCE_HINT = {
    '请示': '上级单位（有批复权）',
    '报告': '上级单位（备案/汇报）',
    '通知': '下级单位或本单位各部门',
    '函': '平级单位或外部单位',
    '会议纪要': '参会单位与相关责任部门',
    '立项建议书': '科技/信息主管部门评审专家',
    '审查意见': '被审查单位',
    '制度': '本单位全体人员',
    '对外介绍': '外部客户或潜在用户',
    '宣传介绍': '外部客户或潜在用户',
    '产品介绍': '外部客户或潜在用户',
    '企业介绍': '外部客户或潜在用户',
    '单位介绍': '外部客户或潜在用户',
}

CONSTRAINT_PATTERNS = [
    (r'不(?:超过|多于|少于|低于)\s*([0-9０-９一二三四五六七八九十百千]+)\s*(字|页|条|项)?', '篇幅上限'),
    (r'限\s*([0-9]+)\s*(字|页)', '篇幅上限'),
    (r'([0-9]+)\s*字(?:左右|以内|以上)', '篇幅要求'),
    (r'按(?:照)?(.{2,20}?)(?:的)?(?:格式|模板|体例|要求)', '格式依据'),
    (r'依据(.{2,30}?)(?:文件|规定|办法|标准|通知)', '依据文件'),
    (r'须|必须|不得|严禁|禁止', '强制性要求'),
]


def _constraints(text: str) -> list[str]:
    out = []
    for pat, kind in CONSTRAINT_PATTERNS:
        for m in re.finditer(pat, text or ''):
            frag = m.group(0).strip()
            if frag in ('须', '必须', '不得', '严禁', '禁止'):
                continue
            item = '%s：%s' % (kind, frag)
            if item not in out:
                out.append(item)
    return out[:10]


def _keywords(text: str) -> list[str]:
    """抓主题词：去掉动词与文种，剩下 2~8 字的短语当检索词。"""
    t = text or ''
    for v in INTENT.DO_VERBS + INTENT.FIX_VERBS:
        t = t.replace(v, ' ')
    for g in INTENT.GENRES:
        t = t.replace(g, ' ')
    t = re.sub(r'[，。；、：（）()\[\]【】“”"\'!?！？\s]+', ' ', t)
    words = [w for w in t.split() if 2 <= len(w) <= 18]
    return words[:6] or ([(text or '')[:20]] if text else [])


def skeleton_for(genre: str) -> list[str]:
    if genre in SKELETON:
        return list(SKELETON[genre])
    if '方案' in (genre or ''):
        return list(SKELETON['技术方案'])
    return ['背景与依据', '主要内容', '具体要求', '落实与保障']


async def parse_async(task_text: str, hints: dict | None = None) -> dict:
    """异步调用方入口（A-47/S-424）：把同步 spec.parse 放到工作线程。

    产品层模型端口是「同步桥」：它不能在 LangBot 事件循环线程里阻塞等待；
    放到 to_thread 后可以安全提交异步模型调用并等结果，规格细化真正生效。
    """
    return await asyncio.to_thread(parse, task_text, hints)


def parse(task_text: str, hints: dict | None = None) -> dict:
    """步骤1。返回结构见 docs/WRITING_V2_CONTRACT.md。"""
    text = (task_text or '').strip()
    hints = hints or {}
    task_type = hints.get('task_type') or INTENT.detect_task_type(text) or '起草'
    genre = hints.get('genre') or INTENT.detect_genre(text) or '其他'
    spec = {
        'task_text': text,
        'task_type': task_type,
        'genre': genre,
        'scenario': hints.get('scenario') or _scenario(text, genre, task_type),
        'audience': hints.get('audience') or AUDIENCE_HINT.get(genre, '按任务指定'),
        'constraints': _constraints(text) + list(hints.get('constraints') or []),
        'keywords': _keywords(text) + list(hints.get('keywords') or []),
        'sections': list(hints.get('sections') or skeleton_for(genre)),
        'source': 'rule',
    }
    # 用户说了时间范围（「这两天」「最近三天」「上周」），检索和行文都得守这个范围
    win = hints.get('time_window') or TF.detect(text)
    if win:
        spec['time_window'] = win
        spec['constraints'].append(
            '素材时间范围：%s（%s 至 %s）。只许用这个区间内的事实，'
            '引用时写明日期；区间内找不到的就说明找不到，不许拿区间外的东西顶替'
            % (win.get('label') or '', win.get('since') or '', win.get('until') or ''))
    refined = _refine_with_llm(spec)
    if refined:
        spec.update(refined)
        spec['source'] = 'rule+llm'
    return spec


def _scenario(text, genre, task_type):
    if task_type == '立项审核':
        return '对上报的立项材料做合规与技术审查，出具审查意见'
    if task_type == '合规审查':
        return '对照内部制度与外部标准，检查文稿是否存在违规、缺项、口径错误'
    if task_type in ('修改', '校对'):
        return '对既有文稿做修订，保持原意与体例，只改该改的地方'
    if genre in ('立项建议书', '可行性研究报告'):
        return '申报科技/信息化项目，说服评审通过'
    if genre == '请示':
        return '就某项事项向上级请示，等待批复后方可实施'
    return '按单位公文规范起草正式文稿'


def _refine_with_llm(spec: dict) -> dict | None:
    """让模型补全隐含约束。失败返回 None（不影响主流程）。"""
    prompt = (
        '下面是用户的文稿任务。只输出 JSON，不要解释。\n'
        '任务：%s\n'
        '已知：类型=%s，体裁=%s\n'
        '请补全并返回：{"scenario":"一句话说明这次要办成什么事",'
        '"audience":"给谁看/报给谁","constraints":["从任务里能看出的硬性约束"],'
        '"keywords":["检索用主题词，2-6个，每个2-10字"]}\n'
        '要求：任务里没说的不要编，约束宁可少写；keywords 要能拿去检索资料。'
        % (spec['task_text'][:500], spec['task_type'], spec['genre'])
    )
    try:
        out = model_port.chat([{'role': 'user', 'content': prompt}],
                              temperature=0.1, max_tokens=1200, retries=1,
                              extra={'thinking': {'type': 'disabled'}})
        data = _json_of(out)
    except Exception:  # noqa: BLE001 模型不可用就只用规则结果
        return None
    if not isinstance(data, dict):
        return None
    fixed = {}
    for k in ('scenario', 'audience'):
        v = str(data.get(k) or '').strip()
        if v and len(v) <= 200:
            fixed[k] = v
    for k in ('constraints', 'keywords'):
        v = data.get(k)
        if isinstance(v, list):
            items = [str(x).strip() for x in v if str(x).strip()][:10]
            if items:
                # 合并规则结果，别把规则抓到的东西丢了
                merged = list(dict.fromkeys(list(spec.get(k) or []) + items))
                fixed[k] = merged[:12]
    return fixed or None


def _json_of(text: str):
    s = (text or '').strip()
    s = re.sub(r'^```(?:json)?|```$', '', s, flags=re.M).strip()
    try:
        return json.loads(s)
    except Exception:  # noqa: BLE001 常见：前后带解释
        m = re.search(r'\{.*\}', s, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:  # noqa: BLE001
                return None
    return None
