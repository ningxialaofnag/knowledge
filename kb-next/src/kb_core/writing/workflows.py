# 由 scripts/extract_kb_core.py 从 rag-stack/writing_v2/workflows.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""writing_v2.workflows — 按文种的默认工作流（三阶段硬门禁）。

用户口径（2026-12-06 夜）：「这个工作流是来限制他写乱写、写不好的问题。
默认的工作流是什么样子，你要限定。比方说他写文章，第一步先写草稿，
第二步审核修改润色，第三步最终审核修改完善、校核、审计，至少要有这 3 步。
不同的文章、不同的工作有不同的工作流。相当于多个智能体。」

所以这里不是「一条流水线套所有文种」，而是：
  * 每个文种一套预设（章节骨架 / 最短篇幅 / 必含要素 / 审稿重点 / 终审项）；
  * 三个阶段各由一个独立角色的智能体承担（起草 / 审稿 / 终审），
    阶段之间是**代码判定的门禁**，不是模型自己说「我审过了」；
  * 终审不通过就**打回审稿**再改一轮（最多 2 轮），仍不通过就出稿但明确
    标「终审未通过」，并把未闭环项写进「待人工确认」，绝不假装通过。

本模块只放「规则与门禁」，不调模型（模型调用在 agents.py），
好处是门禁可以被单测逐条钉死，模型抖动不会让规矩变形。
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------- 文种预设

_T = '、'

PRESETS: dict[str, dict] = {
    'minutes': {
        'id': 'minutes', 'name': '会议纪要工作流', 'doc': '会议纪要',
        'genre': ['会议纪要'], 'detect': ['纪要', '议定事项', '会议记录'],
        'when': '会后把讨论结果落成可执行的议定事项',
        'sections': ['会议基本情况', '议定事项', '责任分工与时限'],
        'min_chars': 420,
        # 每组关键词命中任一即可（纪要没有责任人和时限就等于没开过会）
        'must': [['责任人', '责任部门', '牵头', '负责'],
                 ['时限', '完成时间', '日前', '月底前', '季度']],
        'draft_extra': '议定事项必须写成「谁—做什么—什么时间完成」，'
                       '不许出现「会议研究了…」「原则上同意…」这种没有落点的话。',
        'review_focus': ['议定事项是否可执行（有责任主体和时间节点）',
                         '有没有把「讨论意见」写成「议定事项」',
                         '参会单位名称与会议名称是否前后一致'],
        'final_checks': ['文种要素齐全（会议名称/时间/参会范围/议定事项）',
                         '议定事项可执行（责任人+时限）',
                         '数字与口径前后一致', '引用与依据可核对'],
    },
    'notice': {
        'id': 'notice', 'name': '通知工作流', 'doc': '通知',
        'genre': ['通知', '通报'], 'detect': ['通知', '通报'],
        'when': '把要求、安排、时间节点发到下级或各部门',
        'sections': ['通知缘由', '有关事项', '工作要求', '联系方式'],
        'min_chars': 480,
        'must': [['时限', '日前', '之前', '截止'],
                 ['联系人', '联系方式', '联系电话']],
        'draft_extra': '「有关事项」要逐条列清，每条一件事；'
                       '「工作要求」必须写清报送对象、时间、方式。',
        'review_focus': ['事项是否逐条可照办（每条一件事）',
                         '报送时间/报送方式/联系人是否齐全',
                         '依据文件是否写清名称与文号'],
        'final_checks': ['文种要素齐全（缘由/事项/要求）',
                         '时限与报送要求明确', '数字与口径一致', '引用与依据可核对'],
    },
    'request': {
        'id': 'request', 'name': '请示工作流', 'doc': '请示',
        'genre': ['请示'], 'detect': ['请示', '请予批复', '妥否'],
        'when': '就一个事项请上级批复',
        'sections': ['请示缘由', '请示事项', '具体建议', '请求批复事项'],
        'min_chars': 380,
        'must': [['请予审批', '请批复', '妥否', '请示', '请予批准']],
        'draft_extra': '一文一事；结尾必须有明确的请示语（如「妥否，请批示」）。',
        'review_focus': ['是否一文多事（请示只能一件事）',
                         '请示事项是否明确到可以批复',
                         '结尾请示语是否规范'],
        'final_checks': ['文种要素齐全（缘由/事项/请求语）',
                         '一文一事、事项可批复', '数字与口径一致', '引用与依据可核对'],
    },
    'report': {
        'id': 'report', 'name': '报告工作流', 'doc': '报告',
        'genre': ['报告'], 'detect': ['报告', '汇报', '情况说明'],
        'when': '向上级汇报情况、成效与问题',
        'sections': ['基本情况', '主要工作与成效', '存在问题', '下一步安排'],
        'min_chars': 600,
        'must': [['存在问题', '问题'], ['下一步', '下阶段', '措施']],
        'draft_extra': '成效要带数据；问题不许只写「仍有差距」，要写具体表现；'
                       '下一步要有责任主体。',
        'review_focus': ['成效是否有数据支撑', '问题是否具体、不回避',
                         '下一步是否有举措和时间'],
        'final_checks': ['文种要素齐全（情况/成效/问题/安排）',
                         '问题具体、下一步有抓手', '数字与口径一致', '引用与依据可核对'],
    },
    'plan': {
        'id': 'plan', 'name': '方案/可研工作流', 'doc': '方案',
        'genre': ['技术方案', '立项建议书', '可行性研究报告', '实施方案'], 'detect': ['方案', '可研', '立项'],
        'when': '把一件事的做法、步骤、保障写成可评审的方案',
        'sections': ['现状与问题', '总体思路', '技术路线', '实施步骤', '保障措施'],
        'min_chars': 800,
        'must': [['目标'], ['步骤', '阶段', '进度'], ['保障', '措施']],
        'draft_extra': '目标要可量化；实施步骤要有时间节点和责任部门；'
                       '技术路线写清选型理由，不堆名词。',
        'review_focus': ['目标是否可量化、可验收', '步骤是否有时间与责任',
                         '保障措施是否落地（人/钱/机制）'],
        'final_checks': ['文种要素齐全（现状/思路/路线/步骤/保障）',
                         '目标可量化、步骤可执行', '数字与口径一致', '引用与依据可核对'],
    },
    'summary': {
        'id': 'summary', 'name': '总结/汇报材料工作流', 'doc': '总结',
        'genre': ['总结'], 'detect': ['总结', '汇报材料', '讲话'],
        'when': '阶段总结、汇报材料、讲话稿',
        'sections': ['工作概况', '主要做法', '成效与数据', '存在问题', '下一年度打算'],
        'min_chars': 600,
        'must': [['成效', '成绩'], ['问题'], ['打算', '下一步']],
        'draft_extra': '做法要写「我们怎么干的」，不写「我们高度重视」；数据必须能在素材里找到。',
        'review_focus': ['做法是否具体（可复制）', '数据是否来自素材',
                         '问题与打算是否对应'],
        'final_checks': ['文种要素齐全（概况/做法/成效/问题/打算）',
                         '做法具体、数据可溯', '数字与口径一致', '引用与依据可核对'],
    },
    'standard': {
        'id': 'standard', 'name': '标准编写工作流', 'doc': '标准',
        'genre': ['标准'], 'detect': ['标准编写', '写标准', '标准草案', '技术标准', '企业标准'],
        'when': '起草企业标准 / 技术规范（要能拿去评审、能作为验收依据）',
        'sections': ['范围', '规范性引用文件', '术语和定义', '技术要求', '试验方法', '检验规则'],
        'min_chars': 800,
        'must': [['范围'], ['技术要求']],
        'draft_extra': '条款按「应／宜／可」区分强制与推荐，不用「必须／应当」混着写；'
                       '引用标准必须带编号与年代号（如 GB/T 22239—2019）；每条技术要求都要可检验。',
        'review_focus': ['强制性条款用「应」，与「宜/可」不混用',
                         '引用标准编号与年代号是否完整、是否现行',
                         '技术要求是否可检验（有方法或有判据）'],
        'final_checks': ['结构要素齐全（范围/引用文件/术语/要求/试验/检验）',
                         '要求可检验、条款语气分级正确',
                         '引用标准编号完整有效', '数据与口径一致'],
    },
    'review': {
        'id': 'review', 'name': '审查/审查意见工作流', 'doc': '审查意见',
        'genre': ['审查意见'], 'detect': ['审查', '审查意见', '合规检查'],
        'when': '对送审稿或材料出具审查意见',
        'sections': ['审查依据', '审查范围', '审查发现', '审查结论', '整改要求'],
        'min_chars': 450,
        'must': [['审查发现', '发现的问题'], ['整改', '结论']],
        'draft_extra': '每条问题要有出处（哪份文件哪一条），结论要明确「通过/不通过」。',
        'review_focus': ['问题是否条条有出处', '结论是否明确',
                         '整改要求是否可验收'],
        'final_checks': ['文种要素齐全（依据/范围/发现/结论/整改）',
                         '问题有出处、结论明确', '数字与口径一致', '引用与依据可核对'],
    },
    'polish': {
        'id': 'polish', 'name': '改稿/润色工作流', 'doc': '修改稿',
        # 注意：不能把「其他」当成本文种的 genre——那样所有未知文种都会被判成改稿
        'genre': [], 'detect': ['改一遍', '润色', '压到', '改写', '校对'],
        'when': '对既有文稿做修改、润色、压缩',
        'sections': [],
        'min_chars': 0,
        'must': [],
        'draft_extra': '保留原意与数据，只改该改的地方；改动点逐条列清单。',
        'review_focus': ['原意与关键数据是否保持不变', '是否有为了顺口改动事实',
                         '改动是否逐条可核对'],
        'final_checks': ['原意与数据未被篡改', '改动点逐条可核对',
                         '数字与口径一致', '引用与依据可核对'],
    },
    'default': {
        'id': 'default', 'name': '通用公文工作流', 'doc': '公文',
        'genre': [], 'detect': [],
        'when': '其它文种按通用公文规范走三阶段',
        'sections': [],
        'min_chars': 450,
        'must': [],
        'draft_extra': '',
        'review_focus': ['条款是否被简化成「按有关规定执行」',
                         '标准号是否带年代号且未过期', '必含要素是否缺失'],
        'final_checks': ['文种要素齐全', '数据与口径一致',
                         '标准号时效与写法', '引用与依据可核对'],
    },
}


def pick(spec: dict, task_text: str = '') -> dict:
    """按体裁 → 关键词 → 任务类型挑预设。返回预设副本（带 sections 覆盖）。"""
    genre = str((spec or {}).get('genre') or '')
    task_type = str((spec or {}).get('task_type') or '')
    text = '%s %s' % (task_text or '', (spec or {}).get('task_text') or '')
    preset = None
    for p in PRESETS.values():
        if genre and genre in (p.get('genre') or []):
            preset = p
            break
    if preset is None:
        for p in PRESETS.values():
            if any(w and w in text for w in (p.get('detect') or [])):
                preset = p
                break
    if preset is None and task_type in ('修改', '校对', '润色'):
        preset = PRESETS['polish']
    preset = dict(preset or PRESETS['default'])
    # 骨架以 spec 为准（spec 允许模型补全），预设兜底
    secs = [x for x in ((spec or {}).get('sections') or []) if str(x).strip()]
    preset['sections'] = secs or list(preset.get('sections') or [])
    preset['review_focus'] = list(preset.get('review_focus') or [])
    preset['final_checks'] = list(preset.get('final_checks') or [])
    preset['must'] = [list(g) for g in (preset.get('must') or [])]
    return preset


def preset_from_flow(flow: dict, spec: dict) -> dict:
    """把「页面上配置的流程」翻译成运行时预设（没配就用内置预设）。"""
    if not isinstance(flow, dict) or not flow.get('id'):
        return pick(spec, '')
    secs = [x for x in (flow.get('sections') or []) if str(x).strip()]
    spec_secs = [x for x in ((spec or {}).get('sections') or []) if str(x).strip()]
    preset = {
        'id': str(flow.get('id')).replace('write:', ''),
        'name': flow.get('name') or '自定义工作流',
        'doc': flow.get('doc') or '公文',
        'flow_id': flow.get('id'),
        # 骨架：配置里写了就用配置，没写就跟 spec（spec 可能已被模型补全）
        'sections': secs or spec_secs,
        'min_chars': int(flow.get('min_chars') or 0),
        'must': [list(g) for g in (flow.get('must') or [])],
        'draft_extra': str(flow.get('draft_extra') or ''),
        'review_focus': [str(x) for x in (flow.get('review_focus') or [])],
        'final_checks': [str(x) for x in (flow.get('final_checks') or [])],
        'max_rounds': int(flow.get('max_rounds') or 2),
        'max_marked_ratio': float(flow.get('max_marked_ratio') or 0.35),
        'stages_enabled': {str(st.get('key')): bool(st.get('enabled', True))
                           for st in (flow.get('stages') or [])},
        'stage_names': {str(st.get('key')): str(st.get('name') or '')
                        for st in (flow.get('stages') or [])},
    }
    return preset


def stage_plan(preset: dict) -> list[dict]:
    """三阶段定义（给页面展示 + 运行时按此执行）。"""
    return [
        {'no': '3', 'key': 'draft', 'name': '起草',
         'agent': '起草智能体', 'role': '主笔',
         'goal': '按骨架一次写全，素材没有的内容必须打标',
         'gate': '章节齐 / 篇幅达标 / 无占位符 / 无依据句 ≤35%'},
        {'no': '4', 'key': 'review', 'name': '审核修改润色',
         'agent': '审稿智能体', 'role': '审稿人',
         'goal': '先出问题清单（对照素材与%s），再逐条改，改动留痕' % preset.get('doc') or '文种规范',
         'gate': 'blocker/high 必须闭环 / 每条问题有处置结论'},
        {'no': '5', 'key': 'final', 'name': '终审校核审计',
         'agent': '终审智能体', 'role': '终审员',
         'goal': '逐项核对：要素、可执行性、数据一致、标准时效、引用可核',
         'gate': '任一项判不合规 → 打回审稿再改（最多 2 轮）'},
    ]


# ---------------------------------------------------------------- 门禁

PLACEHOLDER_RE = re.compile(
    r'(待补充核实|具体条款待补充|本节内容以本?次?召回的规范原文为准|以此为准|此处略|TODO)')
_HEAD_RE = re.compile(r'^\s*(【小节】|#{1,3}\s*|[一二三四五六七八九十]+[、.]|\d+[、.])\s*(.+?)\s*$')


def _headings(text: str) -> list[str]:
    out = []
    for line in (text or '').split('\n'):
        m = _HEAD_RE.match(line)
        if m:
            h = re.sub(r'[（(].*?[)）]', '', m.group(2)).strip()
            out.append(h)
    return out


# 章节名允许的等价说法：模型常把「责任分工与时限」写成「会议要求」，
# 内容其实都在。卡死字面名会误判成「没写完」，进而把好稿拦在门禁外。
SECTION_ALIAS = {
    '责任分工与时限': ['责任分工', '分工与时限', '会议要求', '责任分工与要求', '工作要求'],
    '通知缘由': ['缘由', '依据', '背景'],
    '有关事项': ['事项', '具体事项', '工作事项'],
    '工作要求': ['要求', '执行要求'],
    '请示缘由': ['缘由', '请示理由'],
    '请示事项': ['请示事项', '事项'],
    '具体建议': ['建议', '方案建议'],
    '请求批复事项': ['请予审批', '请求批复', '妥否'],
    '基本情况': ['基本情况', '概况'],
    '主要工作与成效': ['主要工作', '成效', '做法与成效'],
    '存在问题': ['问题', '存在的问题'],
    '下一步安排': ['下一步', '下阶段', '后期安排'],
    '工作概况': ['概况', '工作概况'],
    '主要做法': ['做法', '主要做法'],
    '成效与数据': ['成效', '数据'],
    '下一年度打算': ['打算', '下一步'],
    '现状与问题': ['现状', '问题'],
    '总体思路': ['思路', '总体思路'],
    '技术路线': ['技术路线', '路线'],
    '实施步骤': ['步骤', '实施安排', '进度安排'],
    '保障措施': ['保障', '措施'],
    '审查依据': ['依据'],
    '审查范围': ['范围'],
    '审查发现': ['发现', '问题'],
    '审查结论': ['结论'],
    '整改要求': ['整改', '要求'],
}


def _section_hits(text: str, sections: list[str]) -> tuple[int, list[str]]:
    heads = _headings(text)
    lines = [line.strip() for line in (text or '').split('\n') if line.strip()]
    candidates: list[tuple[str, list[str]]] = []
    for s in sections:
        if not s:
            continue
        cands = [s] + list(SECTION_ALIAS.get(s) or [])
        if '与' in s:
            cands.append(s.split('与')[0])
        candidates.append((s, cands))
    # 无编号/无【小节】的纯行只在整行正好是受控章节名或其同义标题时才算标题；
    # 正文句子不参与匹配（否则“对问题进行了研究”会假装存在“存在问题”一节）。
    controlled = {c for _, cands in candidates for c in cands if c}
    plain_heads = []
    for line in lines:
        if line in controlled:
            plain_heads.append(line)
            continue
        for sep in ('：', ':'):
            if sep in line:
                label = line.split(sep, 1)[0].strip()
                if label in controlled:
                    plain_heads.append(label)
                break
    heads = heads + plain_heads
    miss = []
    for s, cands in candidates:
        if not any(c == h or c in h for h in heads for c in cands if c):
            miss.append(s)
    return len(candidates) - len(miss), miss


def _must_hits(text: str, must: list[list[str]]) -> list[str]:
    miss = []
    for group in must or []:
        if not any(str(k) and str(k) in (text or '') for k in group):
            miss.append('/'.join(str(k) for k in group))
    return miss


def count_marked(text: str, mark: str) -> int:
    return (text or '').count(mark)


_SENT_SPLIT = re.compile(r'(?<=[。！？])')


def _sentence_count(text: str) -> int:
    """与无依据打标同一把尺：按句末标点切句、按行分段，得到句数分母。"""
    count = 0
    for line in (text or '').split('\n'):
        if not line.strip():
            continue
        count += sum(1 for piece in _SENT_SPLIT.split(line) if piece.strip())
    return max(count, 1)


def draft_gate(text: str, preset: dict, unsupported: int = 0) -> dict:
    """起草门禁：确定性判定，模型说什么都不作数。"""
    checks = []
    secs = list(preset.get('sections') or [])
    if secs:
        got, miss = _section_hits(text, secs)
        checks.append({'id': 'sections', 'name': '章节齐全（%d/%d）' % (got, len(secs)),
                       'ok': not miss, 'blocking': True,
                       'note': ('缺：' + _T.join(miss)) if miss else ''})
    ph = sorted(set(m.group(0) for m in PLACEHOLDER_RE.finditer(text or '')))
    checks.append({'id': 'placeholder', 'name': '无占位符', 'ok': not ph, 'blocking': True,
                   'note': _T.join(ph[:4]) if ph else ''})
    min_chars = int(preset.get('min_chars') or 0)
    n = len(re.sub(r'\s', '', text or ''))
    # 篇幅：低于 55% 才算硬伤（没写完）；55%-100% 只提醒，免得把短通知误杀
    checks.append({'id': 'length', 'name': '篇幅 ≥%d 字（实际 %d）' % (min_chars, n),
                   'ok': n >= min_chars, 'blocking': n < int(min_chars * 0.55),
                   'note': '' if n >= min_chars else '低于预设篇幅'})
    if preset.get('must'):
        miss = _must_hits(text, preset['must'])
        checks.append({'id': 'must', 'name': '必含要素', 'ok': not miss, 'blocking': True,
                       'note': ('缺：' + _T.join(miss)) if miss else ''})
    try:
        unsupported_count = max(0, int(unsupported or 0))
    except (TypeError, ValueError):
        unsupported_count = 0
    ratio = min(1.0, unsupported_count / _sentence_count(text))
    cap = float(preset.get('max_marked_ratio') or 0.35)
    checks.append({'id': 'grounded',
                   'name': '无依据句占比 ≤%.0f%%（实际 %.0f%%）' % (cap * 100, ratio * 100),
                   'ok': ratio <= cap, 'blocking': False,
                   'note': '' if ratio <= cap else '素材支撑不足'})
    bad = [c for c in checks if not c['ok'] and c.get('blocking')]
    warn = [c for c in checks if not c['ok'] and not c.get('blocking')]
    return {'pass': not bad, 'checks': checks,
            'reasons': [('%s %s' % (c['name'], c['note'])).strip() for c in bad],
            'warns': [('%s %s' % (c['name'], c['note'])).strip() for c in warn]}


def review_gate(issues: list[dict], changes: list[dict], text: str) -> dict:
    """审稿门禁：问题清单要结构化，blocker/high 不能悄悄放过。"""
    checks = []
    seen = set()
    bad_sev = []
    for it in issues or []:
        loc = str(it.get('loc') or '')[:40]
        key = (str(it.get('problem') or '')[:24], loc)
        if key in seen:
            continue
        seen.add(key)
        sev = str(it.get('severity') or '中')
        status = str(it.get('status') or 'open')
        if sev in ('blocker', '高', 'high', 'blocker'.upper()) and status not in ('fixed', 'skipped'):
            bad_sev.append('%s｜%s' % (loc or '全文', str(it.get('problem') or '')[:30]))
    checks.append({'id': 'issues', 'name': '问题清单结构化（%d 条）' % len(issues or []),
                   'ok': True, 'note': ''})
    ph = sorted(set(m.group(0) for m in PLACEHOLDER_RE.finditer(text or '')))
    checks.append({'id': 'placeholder', 'name': '改稿没留下占位符', 'blocking': True,
                   'ok': not ph, 'note': _T.join(ph[:3]) if ph else ''})
    checks.append({'id': 'loop', 'name': '高风险问题均已处置', 'blocking': True,
                   'ok': not bad_sev, 'note': _T.join(bad_sev[:3])})
    checks.append({'id': 'changes', 'name': '改动留痕（%d 处）' % len(changes or []),
                   'ok': bool(changes) or not issues, 'note': '' if changes else '有问题却没改动'})
    leftover = str(text or '').count('【待确认')
    checks.append({'id': 'pending', 'name': '待确认项已落清单（%d）' % leftover,
                   'ok': leftover <= 6, 'blocking': False,
                   'note': '' if leftover <= 6 else '待确认太多，等于没改'})
    bad = [c for c in checks if not c['ok'] and c.get('blocking')]
    warn = [c for c in checks if not c['ok'] and not c.get('blocking')]
    return {'pass': not bad, 'checks': checks,
            'reasons': [('%s %s' % (c['name'], c['note'])).strip() for c in bad],
            'warns': [('%s %s' % (c['name'], c['note'])).strip() for c in warn]}


def final_gate(items: list[dict]) -> dict:
    """终审门禁：有一项判「不合规」就不通过（打回审稿）。"""
    fails = [x for x in (items or []) if str(x.get('verdict') or '') in ('fail', '不合规')]
    warns = [x for x in (items or []) if str(x.get('verdict') or '') in ('warn', '存疑')]
    checks = [{'id': x.get('id') or str(i), 'name': x.get('name') or '',
               'ok': str(x.get('verdict') or '') not in ('fail', '不合规'),
               'note': str(x.get('note') or '')[:120]}
              for i, x in enumerate(items or [], 1)]
    return {'pass': not fails and bool(items), 'checks': checks,
            'fails': [str(x.get('name') or '') for x in fails],
            'warns': [str(x.get('name') or '') for x in warns],
            'reasons': [(str(x.get('name') or '') + ' ' + str(x.get('note') or '')).strip()
                        for x in fails] or ([] if items else ['终审一项都没做'])}
