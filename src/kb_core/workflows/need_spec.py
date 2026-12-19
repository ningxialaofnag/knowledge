# 由 scripts/extract_kb_core.py 从 rag-stack/agent/workflows/need_spec.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""agent/workflows/need_spec.py — 需求规格书（把一句话需求变成可核对的东西）。

为什么要有这一层：
  用户提需求通常只有一句话（「编个机房巡检机器人的招标文件，预算180万，
  国产化，三个月到货」），这句话里有 6 条硬要求。现在的做法是把这句话当
  一坨文本塞进主题，模型在 2 万字的正文里记住几条、丢几条，没人知道。

  更麻烦的是：用户看不到系统理解成了什么。生成完 20 页才发现「预算金额
  没写」「质保年限理解成了一年」，返工成本极高。

这一层做三件事：
  1. 拆：把需求拆成一条条**可核对的约束**（R1 预算180万 / R2 国产化 …），
     同时把「用户没说的、按惯例补的」单独列出来，不混在一起。
  2. 亮：先出一张确认单给用户看一眼——理解对不对，一眼能看出来，改一行就行。
  3. 追：约束逐条贯穿到章节（哪条影响哪章），写完逐条核验，落空的点名。

  约束是「契约」，不是「提示」。写正文时不带它，就等于没提过。
"""
from __future__ import annotations

import re

# 文种 → 模板 id。模板库已有 aliases，这里只做兜底，避免模型没传 template 时
# 走自由大纲（自由的能写，但章节构成不如模板里的稳）。
DOCTYPE_HINTS = {
    '招标文件': 'zhaobiao', '采购文件': 'zhaobiao', '询价文件': 'zhaobiao',
    '竞争性谈判文件': 'zhaobiao', '招标书': 'zhaobiao',
    '投标文件': 'biaoshu', '标书': 'biaoshu', '投标书': 'biaoshu',
    '方案': 'fangan', '实施方案': 'fangan', '工作方案': 'fangan',
    '制度': 'zhidu', '管理办法': 'zhidu', '管理制度': 'zhidu',
    '规定': 'zhidu', '细则': 'zhidu',
    '规范': 'guifan', '技术规范': 'guifan', '技术规范书': 'guifan',
    '标准': 'biaozhun', '管理标准': 'biaozhun',
    '公文': 'gongwen', '通知': 'gongwen', '请示': 'gongwen', '函': 'gongwen',
    '报告': 'baogao', '总结': 'baogao', '汇报材料': 'baogao',
}

# 约束类别：决定它影响哪些章节、以及怎么核验
KIND_KEYWORDS = {
    'amount': ('预算', '限价', '费用', '万元', '金额', '投资', '造价', '报价'),
    'deadline': ('工期', '交货', '到货', '完成时间', '个月内', '天内', '周期',
                 '进度', '截止'),
    'quality': ('质保', '保修', '售后', '维保', '服务期'),
    'technical': ('国产化', '自主可控', '技术参数', '性能', '指标', '精度',
                  '接口', '兼容', '安全', '检测'),
    'commercial': ('资质', '业绩', '保证金', '履约', '付款', '验收'),
    'demo': ('演示', '测试', '试用', '实机', '现场'),
}


def _json_call(system: str, user: str, cap: int = 3000) -> dict:
    """延迟导入 long_doc 的 _llm_json：那边已经处理了「推理吃满 cap、
    content 返回空串」的坑，这里不再重复实现一遍。"""
    from kb_core.workflows.long_doc import _llm_json
    return _llm_json(system, user, cap=cap, temperature=0.1)


SYS = ('你是需求分析员。你只做一件事：把用户一句话里的**硬要求**逐条抠出来，'
       '区分「用户明确说了的」和「用户没说、按惯例要补的」。'
       '你只输出 JSON，不输出解释。')


def _guess_kind(text: str) -> str:
    for kind, kws in KIND_KEYWORDS.items():
        if any(k in text for k in kws):
            return kind
    return 'other'


def _guess_template(text: str) -> tuple[str, str]:
    """规则兜底识别文种：返回 (文种, 模板id)。"""
    for word, tid in DOCTYPE_HINTS.items():
        if word in text:
            # 「采购方案」两个字都在时，方案比采购更准
            if word == '方案' and '招标' in text:
                continue
            return word, tid
    return '', ''


def parse_need(raw: str, *, template_hint: str = '', title_hint: str = '') -> dict:
    """把用户需求解析成规格书。

    返回：
      doctype     文种（招标文件 / 方案 / 制度 …）
      template    模板 id（可为空）
      subject     写什么对象（机房巡检机器人采购）
      audience    给谁看
      purpose     用途
      issuer      发文/招标单位（用户没说就是空，正文用占位符）
      constraints [{id, text, kind}]  用户明确提的硬要求，必须逐条落地
      assumptions [{text, why}]       系统按惯例补的，用户可推翻
      clarify     [{question, default}] 没给但会影响正文的，给默认值让用户确认
    """
    raw = (raw or '').strip()
    if not raw:
        return {'doctype': '', 'template': '', 'subject': '', 'audience': '',
                'purpose': '', 'issuer': '', 'constraints': [], 'assumptions': [],
                'clarify': [], 'title': ''}

    r_doctype, r_tpl = _guess_template(raw)
    if template_hint:
        r_tpl = template_hint

    user = (
        f'用户需求原文：\n{raw}\n\n'
        + (f'（已识别文种：{r_doctype}，模板：{r_tpl}）\n' if r_tpl else '')
        + '请输出 JSON：\n'
        '{\n'
        ' "doctype": "文种，如 招标文件/实施方案/管理制度/工作报告",\n'
        ' "subject": "这份文件的主题对象，一句话，如 机房巡检机器人采购",\n'
        ' "audience": "给谁看/对谁生效，如 潜在投标人 / 各所属单位",\n'
        ' "purpose": "用途，一句话",\n'
        ' "issuer": "发文或招标单位；用户没提就填空串，不要编",\n'
        ' "constraints": [{"text": "用户明确提出的硬要求，一条一个", '
        '"kind": "amount|deadline|quality|technical|commercial|demo|other"}],\n'
        ' "assumptions": [{"text": "用户没说、但这类文件按惯例必须有的事项、'
        '由你按行业常规补的，一条一个", "why": "依据，一句话"}],\n'
        ' "clarify": [{"question": "没给但会影响正文内容的问题", '
        '"default": "你建议的默认答案"}],\n'
        ' "title": "建议的文件标题"\n'
        '}\n\n'
        '规则：\n'
        '1. constraints 只放用户**原话里明确说了**的要求（预算、工期、国产化、'
        '质保年限、必须演示这类）。同一件事只说了一条就一条，不要拆成两条凑数。\n'
        '2. 用户没说的一律不许写进 constraints。你这方面最容易犯的错是'
        '「替用户发明要求」——那是 assumptions 的位置。\n'
        '3. assumptions 最多 5 条，只补这类文件**缺了就写不下去**的：'
        '招标方式、评标办法、资金性质、交付地点这类。\n'
        '4. clarify 最多 3 条，只放真正影响正文方向的（比如「是采购方编的招标文件，'
        '还是投标方写的投标文件」）。能靠 assumptions 合理默认的，就不要问。\n'
        '只输出 JSON。'
    )
    data = _json_call(SYS, user, cap=3000)
    if not isinstance(data, dict):
        data = {}

    doctype = str(data.get('doctype') or r_doctype or '').strip()
    tpl = str(data.get('template') or '').strip() or r_tpl
    if not tpl and doctype:
        for word, tid in DOCTYPE_HINTS.items():
            if word in doctype:
                tpl = tid
                break

    cons = []
    for i, c in enumerate(data.get('constraints') or [], 1):
        if isinstance(c, str):
            c = {'text': c}
        if not isinstance(c, dict):
            continue
        text = str(c.get('text') or '').strip()
        if len(text) < 2:
            continue
        kind = str(c.get('kind') or '').strip()
        if kind not in KIND_KEYWORDS and kind != 'other':
            kind = _guess_kind(text)
        cons.append({'id': f'R{i}', 'text': text, 'kind': kind})

    # 规则兜底：模型漏抠的、原型里明显有时间/金额的短句，按正则补，
    # 漏一条约束的代价（整章白写）远大于多一条。
    if not cons:
        for m in re.finditer(r'[^，,；;。]{2,30}(?:万|个月|年|天|小时|%|％)', raw):
            seg = m.group(0).strip()
            if len(seg) >= 4:
                cons.append({'id': f'R{len(cons) + 1}', 'text': seg,
                             'kind': _guess_kind(seg)})

    asm = []
    for a in (data.get('assumptions') or [])[:5]:
        if isinstance(a, str):
            a = {'text': a}
        text = str((a or {}).get('text') or '').strip() if isinstance(a, dict) else ''
        if text:
            asm.append({'text': text, 'why': str(a.get('why') or '').strip()})

    clr = []
    for c in (data.get('clarify') or [])[:3]:
        if isinstance(c, str):
            c = {'question': c}
        q = str((c or {}).get('question') or '').strip() if isinstance(c, dict) else ''
        if q:
            clr.append({'question': q,
                        'default': str(c.get('default') or '').strip()})

    return {
        'doctype': doctype,
        'template': tpl,
        'subject': str(data.get('subject') or '').strip(),
        'audience': str(data.get('audience') or '').strip(),
        'purpose': str(data.get('purpose') or '').strip(),
        'issuer': str(data.get('issuer') or '').strip(),
        'constraints': cons,
        'assumptions': asm,
        'clarify': clr,
        'title': str(data.get('title') or title_hint or '').strip(),
    }


def spec_brief(spec: dict) -> str:
    """把规格书压成一段注入大纲/写作提示的文字。

    这是「理解」被执行的部分：不给这段，模型写每一章时都不知道用户提过什么，
    只能靠对主题的模糊印象，约束必然随章节往后衰减。
    """
    parts = []
    if spec.get('doctype'):
        parts.append(f'文种：{spec["doctype"]}')
    if spec.get('subject'):
        parts.append(f'主题对象：{spec["subject"]}')
    if spec.get('audience'):
        parts.append(f'受众：{spec["audience"]}')
    if spec.get('purpose'):
        parts.append(f'用途：{spec["purpose"]}')
    if spec.get('constraints'):
        parts.append('用户明确提出的硬要求（每一项都必须在正文对应章节落地，'
                     '不得遗漏、不得改数）：\n'
                     + '\n'.join(f'  · {c["text"]}' for c in spec['constraints']))
    if spec.get('assumptions'):
        parts.append('按行业惯例补的设定（可沿用）：\n'
                     + '\n'.join(f'  · {a["text"]}' for a in spec['assumptions']))
    return '\n'.join(parts)


def render_card(spec: dict) -> str:
    """一行一行给用户看的确认单：理解对不对，扫一眼就知道。"""
    lines = []
    head = spec.get('doctype') or '文件'
    subj = spec.get('subject') or ''
    lines.append(f'我理解你要写的是一份**{head}**'
                 + (f'：{subj}' if subj else '') + '。')
    if spec.get('audience') or spec.get('purpose'):
        bits = []
        if spec.get('audience'):
            bits.append(f'受众 {spec["audience"]}')
        if spec.get('purpose'):
            bits.append(f'用途 {spec["purpose"]}')
        lines.append('　' + '，'.join(bits))
    if spec.get('constraints'):
        lines.append('')
        lines.append(f'你提的 {len(spec["constraints"])} 条硬要求，我会逐条落进正文并核对：')
        for c in spec['constraints']:
            lines.append(f'　{c["id"]}. {c["text"]}')
    if spec.get('assumptions'):
        lines.append('')
        lines.append('你没提、我按惯例先按这样写（不对就说一声）：')
        for a in spec['assumptions']:
            tail = f'（{a["why"]}）' if a.get('why') else ''
            lines.append(f'　· {a["text"]}{tail}')
    if spec.get('clarify'):
        lines.append('')
        lines.append('下面几条影响正文方向，先按默认值写，要改告诉我：')
        for c in spec['clarify']:
            d = f' → 默认：{c["default"]}' if c.get('default') else ''
            lines.append(f'　? {c["question"]}{d}')
    return '\n'.join(lines)


_DIGITS = {'零': 0, '一': 1, '二': 2, '两': 2, '三': 3, '四': 4,
           '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
_UNITS = {'十': 10, '百': 100, '千': 1000}


def _cn_to_int(s: str):
    """中文数字转整数：三十→30、一百八十→180。转不了返回 None。"""
    if not s:
        return None
    if all(c in _DIGITS for c in s):
        return int(''.join(str(_DIGITS[c]) for c in s)) if len(s) <= 6 else None
    total, cur = 0, 0
    for ch in s:
        if ch in _DIGITS:
            cur = _DIGITS[ch]
        elif ch in _UNITS:
            total += (cur or 1) * _UNITS[ch]
            cur = 0
        else:
            return None
    return total + cur


def _num_values(text: str) -> set[str]:
    """抽出文本里的所有数值（阿拉伯 + 中文数字统一成阿拉伯）。

    「质保三年」和「质保 3 年」是同一件事，不归一化就会把写对的判成写错，
    或者把「质保一年」判成写对——两边都得归一到同一把尺子上。
    """
    vals: set[str] = set()
    for m in re.findall(r'\d+(?:\.\d+)?', text):
        v = str(float(m)).rstrip('0').rstrip('.') if '.' in m else str(int(m))
        vals.add(v)
    for m in re.findall(r'[零一二两三四五六七八九十百千]{1,6}', text):
        v = _cn_to_int(m)
        if v is not None:
            vals.add(str(v))
    return vals


def check_coverage(spec: dict, text: str) -> list[dict]:
    """写完后逐条核验约束是否落地。

    先用规则快筛（金额、年限、关键词），筛不出来的再交给模型判语义。
    纯规则会误判（「国产化」写成「自主可控」就漏），纯模型会飘，
    所以先用规则判掉明显的，剩下的让模型只做判断题。
    """
    out = []
    cons = spec.get('constraints') or []
    if not cons:
        return out
    t = text or ''
    t_nums = _num_values(t)

    # 规则层：带数字的约束直接比数值（阿拉伯和中文数字先归一化）
    for c in cons:
        c_nums = _num_values(c['text'])
        if c_nums and c['kind'] in ('amount', 'deadline', 'quality'):
            if c_nums <= t_nums:
                out.append({'id': c['id'], 'text': c['text'], 'covered': True,
                            'how': '数值核对'})
            else:
                # 数值对不上就**绝不能退到关键词**：正文写「预算200万元」
                # 照样含「预算」二字、写「质保一年」照样含「质保」，
                # 退一步就会把最要命的金额和年限不一致判成通过。
                out.append({'id': c['id'], 'text': c['text'], 'covered': None,
                            'how': '待判'})
            continue
        kw = [k for k in KIND_KEYWORDS.get(c['kind'], ()) if k in c['text']]
        if kw and all(k in t for k in kw):
            out.append({'id': c['id'], 'text': c['text'], 'covered': True,
                        'how': '关键词命中'})
            continue
        out.append({'id': c['id'], 'text': c['text'], 'covered': None,
                    'how': '待判'})

    pending = [o for o in out if o['covered'] is None]
    if not pending:
        return out

    excerpt = t[:6000] + ('\n……（中间略）……\n' + t[-3000:] if len(t) > 9000 else '')
    user = (
        '下面是用户对这份文件提出的硬要求，以及写出来的正文。\n'
        '请逐条判断正文有没有真的落实它——意思到了就算，不要求原词出现；'
        '但**数字、年限、明确承诺**被改动或没写，就算没落实。\n\n'
        '要求：\n' + '\n'.join(f'{o["id"]}. {o["text"]}' for o in pending)
        + f'\n\n正文：\n{excerpt}\n\n'
        '只输出 JSON：{"missed": ["R1", "R3"]}；全部落到了就 {"missed": []}。'
    )
    data = _json_call(SYS, user, cap=1200)
    missed = {str(x) for x in (data.get('missed') or [])}
    for o in pending:
        o['covered'] = o['id'] not in missed
        o['how'] = '语义核验'
    return out


def summarize(spec: dict, cov: list[dict]) -> str:
    """给最终报告的一段话：提了几条、落了几条、哪条没落。"""
    total = len(spec.get('constraints') or [])
    if not total:
        return ''
    ok = [c for c in cov if c.get('covered')]
    bad = [c for c in cov if not c.get('covered')]
    line = f'需求核对：你提的 {total} 条硬要求，落实 {len(ok)} 条'
    if bad:
        line += '，**没落实**：' + '；'.join(f'{c["id"]} {c["text"]}' for c in bad)
    return line
