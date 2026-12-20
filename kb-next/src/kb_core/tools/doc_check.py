# 由 scripts/extract_kb_core.py 从 rag-stack/tools/doc_check.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/doc_check.py — 文档质检（交付前的最后一道关）。

为什么要有它：模型能写出像样的稿子，但一定会留机器能查出来的毛病——
条款编号跳号、中英文标点混用、段落重复、Markdown 记号没清干净、
「截止目前」写成错别字。这些毛病在 Word 里要人一行行看，成本极高，
而机器一秒钟就能全找出来。

这里只查**能客观判定**的项，不做「写得好不好」的主观评价：
  结构：章/条编号连续性、标题层级跳级、空章、无表格、正文过短
  文字：重复段、超长段、Markdown 残留、套话密度
  标点：中英文标点混用、多余空格、括号/书名号不配对
  用词：固定错别字与易混词（截止/截至、帐/账、其它/其他…）
  数字：全角数字、日期格式混用、百分比写法混用
  引用：书号《》里的文件名能不能在知识库查到（可选，慢）

打分是扣分制：100 分起，blocker -15 / high -8 / medium -4 / low -1，
同一类问题最多扣 3 次（避免一个标点错扣光分）。分数只用来排序和拦截，
真正要看的是问题清单。

fix=True 时只做**不会改变原意**的修复：标点、空格、错别字、全角数字。
编号补全、删除重复段这类要判断的，只报告不动手——改错了比不改更糟。
"""
from __future__ import annotations

import os
import re

from kb_core.tools.registry import PERM_WRITE, ToolError, tool

# --- 语料表 ---------------------------------------------------------------

CN_NUM = {'零': 0, '〇': 0, '一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5,
          '六': 6, '七': 7, '八': 8, '九': 9, '十': 10, '百': 100, '千': 1000}

# 固定错用：只在给定上下文里替换，避免误伤（如「截止」单独用是动词）
TYPO_RULES = [
    (r'截止(目前|现在|去年|今年|年底|月底|当日|\d{4}\s*年|\d{1,2}\s*月)', r'截至\1',
     '「截止」是不及物动词（到某日停止），接时间点要用「截至」'),
    (r'(帐号|帐户|帐目|帐单|帐面|记帐|算帐|查帐|对帐)', lambda m: m.group(1).replace('帐', '账'),
     '与钱款、账户有关的用「账」不用「帐」'),
    (r'其它', '其他', '《第一批异形词整理表》推荐「其他」'),
    (r'布署', '部署', '规范写法是「部署」'),
    (r'做为', '作为', '规范写法是「作为」'),
    (r'按排', '安排', '规范写法是「安排」'),
    (r'复盖', '覆盖', '规范写法是「覆盖」'),
    (r'分岐', '分歧', '规范写法是「分歧」'),
    (r'必竟', '毕竟', '规范写法是「毕竟」'),
    (r'既使', '即使', '规范写法是「即使」'),
    (r'严竣', '严峻', '规范写法是「严峻」'),
    (r'松驰', '松弛', '规范写法是「松弛」'),
    (r'需知', '须知', '规范写法是「须知」'),
    (r'交待', '交代', '规范写法是「交代」'),
    (r'不知所措的', '不知所措', '搭配错误'),
]

# 公文里的高频空话。不是禁用，超过密度才提示——制度里「进一步」有时是必要的。
CLICHE = ['高度重视', '切实加强', '进一步加强', '不断提升', '着力', '大力',
          '有效推进', '全面加强', '狠抓落实', '扎实', '稳步推进', '积极推进',
          '深入开展', '认真做好', '充分认识', '增强意识', '提供有力保障',
          '抓好落实', '进一步提升', '持续加强']
CLICHE_PER_1K = 9        # 每千字超过这么多处，判为「套话偏多」

TABLE_REQUIRED = {'zhidu', 'guifan', 'zhaobiao', 'biaoshu', 'fangan'}
MIN_CHARS = {'zhidu': 900, 'guifan': 900, 'zhaobiao': 1500,
             'biaoshu': 1500, 'fangan': 1200, 'baogao': 500, 'gongwen': 200}

SEV_PENALTY = {'blocker': 15, 'high': 8, 'medium': 4, 'low': 1}
SEV_ORDER = {'blocker': 0, 'high': 1, 'medium': 2, 'low': 3}

CJK = r'\u4e00-\u9fff'
_ASCII_PUNCT = r',;:!?'
# 条款/序号前缀：「第一章 」「第三条 」「（一）」「一、」——后面的空格是格式的一部分
_STRUCT_PREFIX = re.compile(
    r'^(第[一二三四五六七八九十百零〇\d]+[章节条]'
    r'|[（(][一二三四五六七八九十\d]+[）)]'
    r'|[一二三四五六七八九十]+、)\s*')
_FULLWIDTH_MAP = {',': '，', ';': '；', ':': '：', '!': '！', '?': '？',
                  '(': '（', ')': '）'}


def _cn_to_int(s: str) -> int | None:
    """把「二十三」「一百零五」这类中文数字转成整数。"""
    if not s:
        return None
    total, section, num = 0, 0, 0
    for ch in s:
        if ch not in CN_NUM:
            return None
        v = CN_NUM[ch]
        if v in (100, 1000):
            section = (section or 1) * v
        elif v == 10:
            num = (num or 1) * 10
            section += num
            num = 0
        else:
            num = v
    total = section + num
    return total or None


class Issue:
    __slots__ = ('severity', 'code', 'para', 'excerpt', 'detail', 'suggestion')

    def __init__(self, severity, code, para, excerpt, detail, suggestion=''):
        self.severity = severity
        self.code = code
        self.para = para
        self.excerpt = excerpt
        self.detail = detail
        self.suggestion = suggestion

    def as_dict(self):
        return {'severity': self.severity, 'code': self.code, 'para': self.para,
                'excerpt': self.excerpt, 'detail': self.detail,
                'suggestion': self.suggestion}


# --- 取文档结构 -----------------------------------------------------------

def _load(path: str):
    from docx import Document
    if not os.path.isfile(path):
        raise ToolError(f'文件不存在：{path}')
    if not path.lower().endswith('.docx'):
        raise ToolError('目前只支持 .docx 的质检；pdf/doc 请先转成 docx')
    return Document(path)


def _paras(doc):
    out = []
    for i, p in enumerate(doc.paragraphs):
        out.append({'i': i, 'text': (p.text or ''), 'style': (p.style.name if p.style else '') or ''})
    return out


def _toc_range(paras) -> tuple[int, int] | None:
    """找出目录区，检查时整段跳过。

    目录是自动生成的清单，里面每一行都长成「第一章 总则」，跟正文标题一模一样。
    不剔出去，就会报「第1章出现在第5章之后」这种假问题。
    """
    start = None
    for p in paras:
        t = re.sub(r'\s', '', p['text'] or '')
        if t in ('目录', '目次', '目錄'):
            start = p['i']
            break
    if start is None:
        return None
    for p in paras:
        if p['i'] <= start:
            continue
        if _heading_level(p['style']) > 0 or len((p['text'] or '').strip()) > 80:
            return start, p['i'] - 1
    return start, len(paras) - 1


def _heading_level(style: str) -> int:
    m = re.search(r'(\d+)', style or '')
    if not m:
        return 0
    if 'Heading' in style or '标题' in style:
        try:
            return max(1, min(int(m.group(1)), 4))
        except ValueError:
            return 0
    return 0


# --- 各项检查 -------------------------------------------------------------

def check_numbering(paras, issues: list[Issue]):
    """第X章 / 第X条 的编号连续性。"""
    seq = {'章': [], '条': []}
    for p in paras:
        t = p['text'].strip()
        m = re.match(r'^第([一二三四五六七八九十百零〇\d]+)([章条])', t)
        if not m:
            continue
        token, kind = m.group(1), m.group(2)
        num = int(token) if token.isdigit() else _cn_to_int(token)
        if num is None:
            continue
        seq[kind].append((num, p['i'], t))
        if token.isdigit():
            issues.append(Issue('medium', 'num_arabic_in_heading', p['i'], t[:40],
                                f'第{num}{kind}用了阿拉伯数字', f'改为「第{_int_to_cn(num)}{kind}」'))

    for kind, items in seq.items():
        prev = None
        for num, idx, text in items:
            if prev is not None:
                if num == prev:
                    issues.append(Issue('high', 'num_dup', idx, text[:40],
                                        f'第{num}{kind}重复出现', '改掉重号，重新顺一遍编号'))
                elif num > prev + 1:
                    issues.append(Issue('high', 'num_gap', idx, text[:40],
                                        f'从第{prev}{kind}直接跳到第{num}{kind}，中间缺号',
                                        f'补齐缺少的{num - prev - 1}条，或把本条改为第{prev + 1}{kind}'))
                elif num < prev:
                    issues.append(Issue('medium', 'num_back', idx, text[:40],
                                        f'第{num}{kind}出现在第{prev}{kind}之后，编号回退',
                                        '确认是否另起一组编号；跨章连续编号更规范'))
            prev = num


def _int_to_cn(n: int) -> str:
    digits = '零一二三四五六七八九'
    if n <= 10:
        return '十' if n == 10 else digits[n]
    if n < 20:
        return '十' + digits[n % 10]
    if n < 100:
        return digits[n // 10] + '十' + (digits[n % 10] if n % 10 else '')
    if n < 1000:
        rest = n % 100
        mid = '' if rest == 0 else ('零' if rest < 10 else _int_to_cn(rest))
        return digits[n // 100] + '百' + mid
    return str(n)



def _body_order(doc) -> list[tuple[str, int]]:
    """按正文真实顺序列出段落(p)和表格(t)，返回 [('p', 段序号), ('t', 表序号)]。

    doc.paragraphs 不含表格，只看它会把「标题 + 表格」的章节误判成空章节。
    """
    out, pi, ti = [], 0, 0
    for child in doc.element.body.iterchildren():
        tag = child.tag
        if tag.endswith('}p'):
            out.append(('p', pi))
            pi += 1
        elif tag.endswith('}tbl'):
            out.append(('t', ti))
            ti += 1
    return out


def check_headings(doc, paras, issues: list[Issue]):
    """标题层级跳级、空章。"""
    heads = [(i, _heading_level(p['style']), p['text'].strip())
             for i, p in enumerate(paras)]
    heads = [(i, lv, t) for i, lv, t in heads if lv > 0 and t]
    prev_lv = 0
    for i, lv, t in heads:
        if prev_lv and lv > prev_lv + 1:
            issues.append(Issue('medium', 'heading_jump', i, t[:40],
                                f'标题从 {prev_lv} 级直接跳到 {lv} 级', '补齐中间层级，或用上一级标题'))
        prev_lv = lv

    # 空章：标题后到下个标题之间既没有正文、也没有表格
    head_idx = {i for i, _, _ in heads}
    order = _body_order(doc)
    pos = {('p', idx): n for n, (kind, idx) in enumerate(order) if kind == 'p'}
    for k, (i, lv, t) in enumerate(heads):
        nxt = heads[k + 1][0] if k + 1 < len(heads) else len(paras)
        body = [p for p in paras[i + 1:nxt]
                if p['text'].strip() and p['i'] not in head_idx]
        has_table = False
        start_n = pos.get(('p', i))
        if start_n is not None:
            for kind, idx in order[start_n + 1:]:
                if kind == 'p' and idx >= nxt:
                    break
                if kind == 't':
                    has_table = True
                    break
        if not body and not has_table:
            issues.append(Issue('high', 'empty_section', i, t[:40],
                                '这一节只有标题、没有正文', '补写正文，或删掉这一节'))


def check_paragraphs(paras, issues: list[Issue]):
    seen = {}
    for p in paras:
        t = p['text'].strip()
        if not t:
            continue
        if len(t) > 320:
            issues.append(Issue('medium', 'para_too_long', p['i'], t[:40],
                                f'单段 {len(t)} 字，读起来吃力', '按语义拆成 2-3 段'))
        # Markdown 残留：模型漏清理
        if re.match(r'^#{1,6}\s', t) or t.startswith('**') or re.match(r'^[-*]\s+', t) \
                or (t.count('|') >= 2 and len(t) > 20):
            issues.append(Issue('high', 'markdown_left', p['i'], t[:40],
                                '正文里残留 Markdown 记号', '清掉 # ** - 等记号'))
        if len(t) >= 24:
            seen.setdefault(t, []).append(p['i'])
    for text, idxs in seen.items():
        if len(idxs) > 1:
            issues.append(Issue('high', 'para_dup', idxs[1], text[:40],
                                f'同一段文字重复出现 {len(idxs)} 次（段落 {", ".join(map(str, idxs))}）',
                                '删掉多余的一份，或改写其中一处'))


def check_punctuation(paras, issues: list[Issue]):
    for p in paras:
        t = p['text']
        if not t.strip():
            continue
        # 中文夹半角标点
        for m in re.finditer(rf'[{CJK}][,;:!?]|[,;:!?][{CJK}]', t):
            issues.append(Issue('medium', 'punct_ascii', p['i'], t[max(0, m.start() - 8):m.end() + 8],
                                f'中文句子里混入半角标点「{m.group(0)}」', '改为全角标点'))
            break
        # 中文夹半角括号且括号内是中文
        if re.search(rf'\([^)]*[{CJK}][^)]*\)', t):
            issues.append(Issue('medium', 'punct_ascii', p['i'], t[:40],
                                '中文内容用了半角括号', '改为全角括号（）'))
        # 多余空格 / 汉字之间夹空格
        # 「第一条　为规范…」里条款号后的那个空格是公文格式的一部分，
        # 「目　录」这类短行的手工居中也是故意的，都不算问题。
        body = _STRUCT_PREFIX.sub('', t)
        if len(body) >= 12:
            m = re.search(r'\s{2,}', body) or re.search(rf'[{CJK}]\s+[{CJK}]', body)
            if m:
                issues.append(Issue('low', 'extra_space', p['i'],
                                    body[max(0, m.start() - 8):m.end() + 8],
                                    '多余空格', '删掉空格'))
        # 括号/书名号/引号配对
        for op, cl, name in (('（', '）', '圆括号'), ('《', '》', '书名号'),
                             ('“', '”', '双引号'), ('【', '】', '方头括号')):
            if t.count(op) != t.count(cl):
                issues.append(Issue('high', 'punct_unpaired', p['i'], t[:40],
                                    f'{name}不配对（{op} {t.count(op)} 个，{cl} {t.count(cl)} 个）',
                                    '补上或删掉多余的半边'))
                break
        # 长段结尾没标点
        if len(t.strip()) > 60 and t.strip()[-1] not in '。！？；：”》）…':
            issues.append(Issue('medium', 'no_end_punct', p['i'], t[-24:],
                                '这一句结尾没有标点', '补句号'))


def check_wording(paras, issues: list[Issue]):
    for p in paras:
        t = p['text']
        if not t.strip():
            continue
        for pat, rep, note in TYPO_RULES:
            m = re.search(pat, t)
            if not m:
                continue
            wrong = m.group(0)
            right = rep(m) if callable(rep) else re.sub(pat, rep, wrong)
            issues.append(Issue('high', 'typo', p['i'], t[max(0, m.start() - 6):m.end() + 6],
                                f'「{wrong}」应为「{right}」：{note}', f'改为「{right}」'))
    # 套话密度
    text = ''.join(p['text'] for p in paras)
    hits = sum(text.count(w) for w in CLICHE)
    if text and hits and hits / max(1, len(text) / 1000) > CLICHE_PER_1K:
        top = sorted(((w, text.count(w)) for w in CLICHE if text.count(w)),
                     key=lambda x: -x[1])[:5]
        issues.append(Issue('low', 'cliche_dense', -1, '、'.join(f'{w}×{n}' for w, n in top),
                            f'全文 {len(text)} 字里出现 {hits} 处常见空话（每千字 {hits / max(1, len(text) / 1000):.0f} 处）',
                            '删掉不承载信息的修饰语，用具体动作和时限替代'))


def check_numbers(paras, issues: list[Issue]):
    date_cn = date_iso = 0
    pct_word = pct_sym = 0
    for p in paras:
        t = p['text']
        if not t.strip():
            continue
        if re.search(r'[\uff10-\uff19]', t):
            issues.append(Issue('medium', 'fullwidth_digit', p['i'], t[:40],
                                '用了全角数字', '改为半角阿拉伯数字'))
        date_cn += len(re.findall(r'\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日', t))
        date_iso += len(re.findall(r'\d{4}-\d{1,2}-\d{1,2}', t))
        pct_word += t.count('百分之')
        pct_sym += t.count('%')
    if date_cn and date_iso:
        issues.append(Issue('low', 'date_mixed', -1, f'{date_cn} 处「2026年12月5日」/ {date_iso} 处「2026-12-05」',
                            '同一份文件里日期写法不统一', '统一成「2026年12月5日」'))
    if pct_word and pct_sym:
        issues.append(Issue('low', 'pct_mixed', -1, f'「百分之」{pct_word} 处 / 「%」{pct_sym} 处',
                            '百分比写法混用', '统一用一种：正文用「%」加阿拉伯数字'))


def check_structure(doc, paras, doc_type: str, issues: list[Issue]):
    total = sum(len(p['text']) for p in paras)
    n_tables = len(doc.tables)
    if doc_type in TABLE_REQUIRED and n_tables == 0:
        issues.append(Issue('medium', 'no_table', -1, f'{doc_type} 类文档',
                            '全文没有一张表格。制度/方案/招标类文档通常要有职责表、'
                            '指标表、评分表或进度表', '把并列关系、量化指标、职责分工做成表格'))
    need = MIN_CHARS.get(doc_type)
    if need and total < need:
        issues.append(Issue('medium', 'too_short', -1, f'正文 {total} 字',
                            f'{doc_type} 类文档正文只有 {total} 字，低于参考下限 {need} 字',
                            '补充实质内容（职责、流程、时限、表单），不要靠凑字数'))


def check_citations(paras, issues: list[Issue], limit: int = 5):
    """《》里提到的文件，能不能在知识库里查到。查不到不等于错，只是提醒。"""
    titles, seen = [], set()
    for p in paras:
        for m in re.finditer(r'《([^》]{2,60})》', p['text']):
            t = m.group(1).strip()
            if t and t not in seen and not t.startswith('本'):
                seen.add(t)
                titles.append((t, p['i']))
    if not titles:
        return
    try:
        from kb_core import stats
    except Exception:
        return
    for title, idx in titles[:limit]:
        try:
            hits = stats.relevant_hits(title, k=3) or []
        except Exception:
            continue
        if not hits:
            issues.append(Issue('low', 'citation_unverified', idx, f'《{title}》',
                                '文件名称在知识库里没有对应资料，无法核实是否真实存在',
                                '确认文件名与发文字号；若无出处，改为「根据有关制度」这类概括表述'))


def check_standard_refs(paras, issues: list[Issue], online: bool = False,
                        limit: int = 6) -> dict:
    """引用标准号的核验：离线只数个数，联网才判「现行/废止/查无」。

    标准号是「看着最内行、实际最容易旧」的东西：GB/T 22239-2008 语法上没毛病，
    但 2019 年就被 22239-2019 代替了。质检分、内行度都发现不了这种错，只能
    拿去官方库比状态。联网失败时只记「未核实」，绝不判成错误。
    """
    text = '\n'.join(p['text'] for p in paras if p.get('text'))
    try:
        from kb_core.tools.std_check import extract_standards
        from kb_core.tools.std_check import note as _note
        from kb_core.tools.std_check import verify as _verify
    except Exception:  # noqa: BLE001
        return {'total': 0, 'verified': False, 'note': ''}
    found = extract_standards(text)
    if not found:
        return {'total': 0, 'verified': False, 'note': ''}
    if not online:
        return {'total': len(found), 'verified': False,
                'note': f'引用 {len(found)} 个标准号，未联网核实'
                        f'（doc_check(verify_standards=true) 可核现行性）'}

    res = _verify(text=text, limit=limit)
    res['verified'] = (not res.get('offline') and not res.get('network_failed')
                       and not res.get('unverified'))
    res['note'] = _note(res)
    idx = 0
    for it in res.get('items') or []:
        label = it.get('label') or it['code']
        if it['state'] == '废止':
            issues.append(Issue('high', 'std_obsolete', idx, label,
                                it.get('note') or f'{label} 已废止',
                                '换成现行版本；若确需引用旧版，写明「（已废止，仅作对照）」'))
        elif it['state'] == '被代替':
            issues.append(Issue('medium', 'std_superseded', idx, label,
                                it.get('note') or f'{label} 已被代替',
                                '改用现行版本号'))
        elif it['state'] == '查无':
            issues.append(Issue('medium', 'std_not_found', idx, label,
                                it.get('note') or f'{label} 在官方平台查不到',
                                '核对标准号；查不到就别写，避免编造依据'))
    return res


# --- 修复（只做安全项） ---------------------------------------------------

def _fix_in_runs(p, pattern, repl, span_only=None) -> bool:
    """在最细的粒度上改：一个 run 能独立匹配就改它，跨 run 的不动。"""
    changed = False
    for run in p.runs:
        old = run.text
        if not old:
            continue
        new = re.sub(pattern, repl, old)
        if new != old:
            run.text = new
            changed = True
    return changed


def apply_fixes(doc) -> tuple[int, list[str]]:
    """执行安全修复，返回 (改了几处, 改了什么的说明)。"""
    notes, n = [], 0
    for p in doc.paragraphs:
        t = (p.text or '')
        if not t.strip():
            continue
        # 1) 中文夹半角标点 → 全角
        def _punct(m):
            return (m.group(0)[0] + _FULLWIDTH_MAP[m.group(0)[1]]) \
                if m.group(0)[1] in _ASCII_PUNCT else m.group(0)
        if re.search(rf'[{CJK}][{_ASCII_PUNCT}]', t):
            if _fix_in_runs(p, rf'([{CJK}])([{_ASCII_PUNCT}])',
                            lambda m: m.group(1) + _FULLWIDTH_MAP[m.group(2)]):
                n += 1
        # 2) 半角括号包中文 → 全角（只处理成对出现的简单情形）
        if re.search(rf'[（(][^（）()]*[{CJK}][^（）()]*[）)]', t):
            if _fix_in_runs(p, r'\(([^()]*)\)', r'（\1）'):
                n += 1
        # 3) 多余空格：只在明确是「多打的空格」时才动，条款号后的单空格属格式
        body = _STRUCT_PREFIX.sub('', t)
        if re.search(r'[ \t]{2,}', body):
            if _fix_in_runs(p, r'[ \t]{2,}', ' '):
                n += 1
        # 5) 固定错字
        for pat, rep, _note in TYPO_RULES:
            if re.search(pat, t):
                if _fix_in_runs(p, pat, rep):
                    n += 1
        # 6) 全角数字
        if re.search(r'[\uff10-\uff19]', t):
            if _fix_in_runs(p, r'[\uff10-\uff19]',
                            lambda m: chr(ord(m.group(0)) - 0xFEE0)):
                n += 1
    if n:
        notes.append(f'修复了 {n} 处标点/空格/错字/全角数字问题')
    return n, notes


# --- 主流程 ---------------------------------------------------------------


_PLACEHOLDER_RE = re.compile(r'(未能生成内容|本章生成失败|此处省略|待补充|'
                             r'【待补】|TODO|请补充。)')


def check_placeholders(paras, issues: list[Issue]):
    """正式文件里出现「（本章未能生成内容，请补充。）」这类占位文＝没写完。

    2026-12-06 实测：一份 82 页招标文件里 9 章是占位符，质检还给 89 分——
    只数段落不判内容，等于给空壳打了高分。这类问题必须按阻塞级报出来。
    """
    hits = [p for p in paras if _PLACEHOLDER_RE.search(p.get('text') or '')]
    for p in hits[:5]:
        issues.append(Issue(
            'blocker', 'placeholder', p['i'],
            (p.get('text') or '')[:40],
            '这一章是占位文，不是正文，读者打开看到的是「请补充」',
            '把这章重写；写不出来就明确告诉用户缺哪章，不要交付空壳'))


# 落款与成文日期没填：不是错别字，是「打开就见不得人」——
# 2026-12-06 实测：没配单位信息时，通知末尾印的是「（发文单位名称）」「年　　月　　日」。
#
# 2026-12-06 补（Q-55）：上面那版只认「××公司」独占一行，模型实际写的是
# 「××公司设备管理部」——占位记号后面还挂着部门名，正则要求行尾，直接漏了；
# 成文日期写成「2026年12月×日」、「文号写成「××设备〔2026〕××号」同样漏。
# 一份通知三处占位符，质检照样 98 分说「全部正常」。所以改成按「形状 + 占位记号」
# 判，不再枚举具体写法。
_PH = r'(?:[×xX]{2,}|某{1,2}|[＿_]{2,})'          # 人还没填的记号
_PH_RE = re.compile(_PH)
_ORG_SUFFIX_RE = re.compile(r'(?:公司|集团|单位|部门|局|处|科|中心|室|部|厂|院|所|站)')

_SIGN_PAREN_RE = re.compile(
    r'[（(]\s*(?:发文单位|单位名称|公司名称|部门名称|落款单位|填写单位|文号)[^）)]{0,10}[）)]')

# 整行就是「年月日」，各段可以是数字、也可以是占位记号/空着
_DATE_SHAPE_RE = re.compile(
    r'^\s*(?:\d{4}|[×xX＿_]{2,4})?\s*年\s*(?:\d{1,2}|[×xX＿_]{1,2})?\s*月'
    r'\s*(?:\d{1,2}|[×xX＿_]{1,2})?\s*日\s*$')

# 发文字号形状：〔2026〕… 号
_DOCNO_SHAPE_RE = re.compile(r'[〔\[［]\s*(?:\d{4}|[×xX＿_]{2,4})\s*[〕\]］][^，。；]{0,16}号\s*$')


def _signoff_placeholder(text: str) -> bool:
    """落款单位是不是还挂着占位记号（××公司…、某某集团…、＿＿单位…）。"""
    s = text.strip().lstrip('（(').rstrip('）)')
    if not s or len(s) > 40:          # 落款行很短；长句里的 ×××× 不算
        return False
    if not _PH_RE.match(s):           # 占位记号得顶在行首
        return False
    return bool(_ORG_SUFFIX_RE.search(s))


def _date_placeholder(text: str) -> bool:
    """成文日期是不是没填数字（2026年12月×日 / ××××年××月××日 / 年　月　日）。"""
    t = text.strip()
    if not t or not _DATE_SHAPE_RE.match(t):
        return False
    if _PH_RE.search(t):
        return True
    return not (re.search(r'\d{1,2}\s*月', t) and re.search(r'\d{1,2}\s*日', t))


def _docno_placeholder(text: str) -> bool:
    """发文字号里的年份或序号还是占位记号（××设备〔2026〕××号）。"""
    t = text.strip()
    return bool(_DOCNO_SHAPE_RE.search(t) and _PH_RE.search(t))


def check_signoff(paras, issues: list[Issue]):
    """落款单位、成文日期、发文字号还是占位符，交付前得说一声。

    这不算「内容错」，但正式文件末尾印着「（发文单位名称）」就没法用。
    根子是系统不知道本单位叫什么——配一次 profile_set 就永远不再出现。
    """
    def _first(pred):
        for p in paras:
            t = (p.get('text') or '').strip()
            if t and pred(t):
                return p, t
        return None, ''

    p, t = _first(lambda x: bool(_SIGN_PAREN_RE.search(x)))
    if p is None:
        p, t = _first(_signoff_placeholder)
    if p is not None:
        issues.append(Issue(
            'medium', 'signoff_placeholder', p['i'], t[:30],
            '落款单位还是占位符，正式发文时会被看见',
            '告诉我单位全称（记一次就行：profile_set），或者直接说「落款写××」'))

    p, t = _first(_date_placeholder)
    if p is not None:
        issues.append(Issue(
            'medium', 'date_blank', p['i'], t[:20],
            '成文日期是空的（年 月 日 没填数字）',
            '填成文日期；不指定时系统会按当天生成'))

    p, t = _first(_docno_placeholder)
    if p is not None:
        issues.append(Issue(
            'medium', 'docno_placeholder', p['i'], t[:24],
            '发文字号里的序号还是占位符（××号），发文登记时会卡住',
            '告诉我文号前缀（profile_set），或者说「文号用设备〔2026〕15号」'))


def check_table_quality(doc, issues: list[Issue]):
    """表格是不是「真表」。

    2026-12-05 实测：一份招标文件的评分章里生成了
    「表号 | 表格主题 | 主要列/维度 | 关键数值」这种表——它在描述表格，
    而不是给出评分标准。评委拿着它没法打分，比没有表更糟。
    """
    META_COLS = ('表号', '表格主题', '表格名称', '维度', '主要列', '表名',
                 '所属章节', '用途说明')
    for ti, table in enumerate(doc.tables):
        try:
            if not table.rows:
                continue
            head = [c.text.strip() for c in table.rows[0].cells]
        except Exception:  # noqa: BLE001
            continue
        if not head:
            continue
        meta = [h for h in head if any(k in h for k in META_COLS)]
        if len(meta) >= 2 and len(meta) * 2 >= len(head):
            issues.append(Issue(
                'medium', 'table_meta', -1,
                ' | '.join(head)[:60],
                f'第 {ti + 1} 张表在「描述表格」而不是给数据（列名：'
                + '、'.join(meta) + '），读者拿不到能用的事实',
                '换成这项工作真正的字段：评分因素/分值/评分标准，'
                '或 指标/单位/数值/判据'))
            continue
        # 空单元格过多的表：一列表头下面全是空，等于没有这一列
        try:
            body_rows = table.rows[1:]
            if len(body_rows) >= 3:
                empty_cols = 0
                for ci in range(len(head)):
                    vals = [r.cells[ci].text.strip() for r in body_rows
                            if ci < len(r.cells)]
                    if vals and sum(1 for v in vals if not v) >= len(vals) * 0.8:
                        empty_cols += 1
                if empty_cols and empty_cols >= len(head) * 0.4:
                    issues.append(Issue(
                        'low', 'table_empty_col', -1, ' | '.join(head)[:60],
                        f'第 {ti + 1} 张表有 {empty_cols} 列基本是空的，'
                        f'读者不知道这一列要填什么',
                        '删掉空列，或给出取值说明/示例'))
        except Exception:  # noqa: BLE001
            continue


def _collect(doc, paras, doc_type: str, verify_citations: bool) -> list[Issue]:
    issues: list[Issue] = []
    check_numbering(paras, issues)
    check_headings(doc, paras, issues)
    check_paragraphs(paras, issues)
    check_punctuation(paras, issues)
    check_wording(paras, issues)
    check_numbers(paras, issues)
    check_structure(doc, paras, (doc_type or '').strip(), issues)
    check_placeholders(paras, issues)
    check_signoff(paras, issues)
    check_table_quality(doc, issues)
    if verify_citations:
        check_citations(paras, issues)
    return issues


# --- 内行度：写得好不好，也要能被数出来 -----------------------------------
# 质检分衡量「干净」，内行度衡量「是不是内行写的」。同一段话：
#   「行政部负责制度管理」        —— 干净、通顺，但落不了地
#   「综合部每季度末核对一次，核对记录归入制度台账并留存 3 年」—— 内行
# 差别不在文采，在四个要素：谁做（主体）、做什么（动作）、何时（时限）、
# 留什么记录（留痕）。这四个要素在条款里的覆盖率，就是能算的东西。

_SUBJECT_RE = re.compile(r'(部门|岗位|责任人|负责人|管理员|专责|班组|中心|科室|'
                         r'车间|站所|人员|领导小组|办公室|委员会|供电所|运维班)')
_ACTION_RE = re.compile(r'(负责|应当|必须|不得|按照|依照|组织|审核|核定|批准|审批|'
                        r'执行|落实|监督|检查|考核|记录|报送|备案|处置|整改|'
                        r'建立|制定|开展|完成|提交|归档|通报|培训)')
_DEADLINE_RE = re.compile(r'(\d+\s*(个)?(工作日|日|天|小时|月|年|周)|'
                          r'每月|每季|每季度|每年|每周|每日|年度|季度|月度|'
                          r'定期|及时|限期|当日|月底|年末|年底|事前|事后|'
                          r'【\d+】)')
_TRACE_RE = re.compile(r'(记录|台账|档案|归档|留档|留存|签字|签认|签收|审批单|'
                       r'备案|清单|报告单|工单|痕迹|凭证|纪要|回执)')
_NUM_RE = re.compile(r'\d+(\.\d+)?\s*(%|％|万千瓦|兆瓦|kW|kV|kWh|MWh|万元|亿元|'
                     r'人|户|台|套|次|项|个|天|小时|年|月|日|条|页)')
_STD_RE = re.compile(r'(GB/?T?\s*\d|DL/?T\s*\d|Q/GDW|NB/T|IEC|ISO|AQ/T|'
                     r'《[^》]{2,40}》|第[一二三四五六七八九十]+条)')


def _clauses(body: list[dict]) -> list[str]:
    """挑出「像条款」的段落：长度适中、不是标题、不是目录行。"""
    out = []
    for p in body:
        t = (p['text'] or '').strip()
        if _heading_level(p['style']) > 0:
            continue
        if len(t) < 12 or len(t) > 500:
            continue
        if re.match(r'^(目录|目次|附件|附表|表\s*\d)', t):
            continue
        out.append(t)
    return out


def score_professional(paras: list[dict], doc=None) -> dict:
    """内行度 0-100。返回 {'score', 'dims', 'gaps'}。

    dims: 落地性 / 具体性 / 结构 / 语体 / 表证 五项，各自 0-100。
    gaps: 给用户看的短板清单（「47% 的条款没写时限」这种）。
    """
    body = [p for p in paras if (p['text'] or '').strip()]
    text = ''.join(p['text'] for p in body)
    chars = len(re.sub(r'\s', '', text))
    if chars < 80:
        return {'score': 0, 'dims': {}, 'gaps': ['内容太少，无法评估']}
    n1k = max(0.2, chars / 1000.0)

    clauses = _clauses(body)
    n = len(clauses) or 1
    has_subj = sum(1 for c in clauses if _SUBJECT_RE.search(c))
    has_act = sum(1 for c in clauses if _ACTION_RE.search(c))
    has_dl = sum(1 for c in clauses if _DEADLINE_RE.search(c))
    has_tr = sum(1 for c in clauses if _TRACE_RE.search(c))
    land = 100.0 * (has_subj + has_act + has_dl + has_tr) / (4.0 * n)

    nums = len(_NUM_RE.findall(text))
    stds = len(_STD_RE.findall(text))
    spec = min(100.0, 100.0 * (nums + stds * 2) / (6.0 * n1k))

    heads = [p for p in body if _heading_level(p['style']) > 0]
    paras_n = max(1, len(body) - len(heads))
    avg_len = chars / paras_n
    struct = 100.0
    if chars > 1200 and len(heads) < 3:
        struct -= 25
    if avg_len > 260:
        struct -= min(35.0, (avg_len - 260) / 6.0)
    if avg_len < 40:
        struct -= 15
    struct = max(0.0, struct)

    cliche = sum(text.count(w) for w in CLICHE)
    voice = max(0.0, 100.0 - max(0.0, cliche / n1k - 1.5) * 14)

    tables = len(doc.tables) if doc is not None else 0
    tab = min(100.0, 100.0 * tables / max(1.0, chars / 3000.0)) if chars > 600 else 60.0

    score = (0.35 * land + 0.20 * spec + 0.15 * struct
             + 0.15 * voice + 0.15 * tab)

    gaps = []
    if clauses:
        for label, cnt in (('时限（几日/每月/每季度）', has_dl),
                           ('留痕（记录/台账/归档）', has_tr),
                           ('责任主体（部门/岗位）', has_subj)):
            miss = 1.0 - cnt / n
            if miss > 0.35:
                gaps.append(f'{miss * 100:.0f}% 的条款没写{label}')
    if nums + stds < n1k * 2:
        gaps.append('具体数字和依据偏少（每千字不足 2 处）')
    if tab < 40 and chars > 1200:
        gaps.append('并列内容没做成表')
    if avg_len > 260:
        gaps.append(f'平均段长 {avg_len:.0f} 字，超过 260 字，一句一段读不动')
    if voice < 70:
        gaps.append('套话密度偏高')
    if not gaps:
        gaps.append('条款要素齐全，没有明显短板')

    return {'score': int(round(score)),
            'dims': {'落地': int(round(land)), '具体': int(round(spec)),
                     '结构': int(round(struct)), '语体': int(round(voice)),
                     '表证': int(round(tab))},
            'gaps': gaps}


# --- 合规性：分数之外的三个「该有」 -----------------------------------------
# Q-42：质检 96 分、内行度 76 分的文件，可以 0 个标准号、跨章引用只有 1 处。
# 内行度回答「写得像不像内行」，合规回答「该引的依据引了没有、章与章接上
# 没有、同一个东西有没有两种叫法」。三项单独出 compliance，不并进 100 分——
# 否则调一次阈值就等于改一次分数，谁也说不清分数是怎么来的。
_STD_STRICT = re.compile(
    r'\b(GB(?:/T)?|DL(?:/T)?|NB(?:/T)?|AQ(?:/T)?|Q/GDW|IEC|ISO|EN)\s*\d{2,}')
_CROSS_REF = re.compile(
    r'(见第[一二三四五六七八九十百零〇\d]+[章节条款]|'
    r'第[一二三四五六七八九十百零〇\d]+章(?:所述|规定|中)|'
    r'如前所述|前文|上文|下文|本章|详见|'
    r'如?[表图]\s*\d+[-－]\d+)')
_ABBR_DEF = re.compile(
    r'([\u4e00-\u9fa5]{4,30})\s*[（(]\s*(?:以下|下)?简称\s*[“"「]?'
    r'([\u4e00-\u9fa5A-Za-z0-9]{2,14})[”"」]?\s*[)）]')
_ACRONYM = re.compile(r'(?<![A-Za-z])([A-Z]{2,6})(?![A-Za-z])')
_ACRONYM_SKIP = {'GB', 'DL', 'NB', 'AQ', 'IEC', 'ISO', 'EN', 'KW', 'KV', 'MW',
                 'MWH', 'KWH', 'ID', 'OK', 'PDF', 'OA', 'AI', 'ERP'}

# 文种 -> (标准号下限, 每千字标准号, 跨章引用下限, 每千字跨章引用)
COMPLIANCE_PROFILE = {
    'zhaobiao': (6, 0.6, 8, 1.0),
    'biaoshu': (3, 0.6, 4, 0.8),
    'guifan': (4, 0.8, 5, 1.0),
    'biaozhun': (3, 0.7, 4, 0.8),
    'zhidu': (2, 0.3, 3, 0.5),
    'fangan': (2, 0.3, 4, 0.6),
    'baogao': (1, 0.2, 2, 0.4),
    'gongwen': (0, 0.0, 1, 0.2),
}
_DEFAULT_PROFILE = (1, 0.25, 2, 0.4)


def compliance(paras: list[dict], doc_type: str = '') -> dict:
    """合规检查：标准号 / 跨章引用 / 术语一致性。

    只报告、不改正文：数值和术语要人判断，机器改错了比不改更糟。
    """
    body = [p for p in paras if (p['text'] or '').strip()]
    text = ''.join(p['text'] for p in body)
    chars = len(re.sub(r'\s', '', text))
    if chars < 200:
        return {'ok': True, 'score': 100, 'chars': chars, 'note': '篇幅过短，不评估合规',
                'dims': {}, 'gaps': []}

    std_floor, std_per_k, cross_floor, cross_per_k = COMPLIANCE_PROFILE.get(
        (doc_type or '').strip().lower(), _DEFAULT_PROFILE)
    n1k = chars / 1000.0
    std = len(_STD_STRICT.findall(text))
    std_need = max(std_floor, int(std_per_k * n1k))
    cross = len(_CROSS_REF.findall(text))
    cross_need = max(cross_floor, int(cross_per_k * n1k))

    term_issues = []
    for m in _ABBR_DEF.finditer(text):
        full, short = m.group(1), m.group(2)
        tail = text[m.end():]
        cf, cs = tail.count(full), tail.count(short)
        if cf >= 2 and cs >= 2:
            term_issues.append(f'「{full}」与简称「{short}」混用（后文各 {cf}/{cs} 处）')
        elif cs == 0:
            term_issues.append(f'定义了简称「{short}」但后文一次没用')
        if len(term_issues) >= 5:
            break
    seen = set()
    for m in _ACRONYM.finditer(text):
        a = m.group(1)
        if a in _ACRONYM_SKIP or a in seen:
            continue
        seen.add(a)
        ctx = text[max(0, m.start() - 24):m.end() + 4]
        if '(' not in ctx and '（' not in ctx:
            term_issues.append(f'缩写「{a}」首次出现没给中文全称')
        if len(seen) >= 4:
            break

    ok_std, ok_cross = std >= std_need, cross >= cross_need
    ok_term = not term_issues
    score = 100
    if not ok_std:
        score -= 40 if std == 0 else 20
    if not ok_cross:
        score -= 30
    score = max(0, score - min(30, 10 * len(term_issues)))

    gaps = []
    if not ok_std:
        gaps.append(f'标准/规范依据 {std} 处，{doc_type or "该文种"} 至少 {std_need} 处')
    if not ok_cross:
        gaps.append(f'跨章引用 {cross} 处，至少 {cross_need} 处（章与章各写各的）')
    gaps.extend(term_issues[:4])

    return {'ok': ok_std and ok_cross and ok_term, 'score': score,
            'chars': chars,
            'dims': {'标准依据': {'count': std, 'need': std_need, 'ok': ok_std},
                     '跨章引用': {'count': cross, 'need': cross_need, 'ok': ok_cross},
                     '术语一致': {'issues': len(term_issues), 'ok': ok_term}},
            'gaps': gaps}


def _score(issues: list[Issue]) -> int:
    # 同一类问题最多扣 3 次：一处错字扣 8 分、五处也扣 8 分，
    # 分数要反映「有几类毛病」，不是「错了多少次」。
    by_code: dict[str, int] = {}
    score = 100
    for it in sorted(issues, key=lambda x: SEV_ORDER[x.severity]):
        k = by_code.get(it.code, 0)
        if k < 3:
            score -= SEV_PENALTY[it.severity]
            by_code[it.code] = k + 1
    return max(0, min(100, score))


def check_document(path: str, doc_type: str = '', verify_citations: bool = False,
                   fix: bool = False, out_path: str = '',
                   verify_standards: bool = False) -> dict:
    doc = _load(path)
    paras = _paras(doc)
    toc = _toc_range(paras)
    if toc:                       # 目录区是自动生成的清单，不参与质检
        paras = [p for p in paras if not (toc[0] <= p['i'] <= toc[1])]

    issues = _collect(doc, paras, doc_type, verify_citations)
    std = check_standard_refs(paras, issues, online=verify_standards)
    score = _score(issues)

    fixed_path, fix_notes, score_after, fix_count = '', [], score, 0
    if fix and issues:
        n, fix_notes = apply_fixes(doc)
        if n:
            base = out_path or os.path.splitext(path)[0] + '_修订.docx'
            doc.save(base)
            fixed_path, fix_count = base, n
            doc2 = _load(base)
            paras2 = _paras(doc2)
            toc2 = _toc_range(paras2)
            if toc2:
                paras2 = [p for p in paras2 if not (toc2[0] <= p['i'] <= toc2[1])]
            score_after = _score(_collect(doc2, paras2, doc_type, verify_citations))
            fix_notes.append(f'复检分数 {score} → {score_after}')

    try:
        prof = score_professional(paras2 if fix_count else paras, doc)
    except Exception:  # noqa: BLE001 内行度算不出来不能影响质检
        prof = {'score': None, 'dims': {}, 'gaps': []}

    try:
        comp = compliance(paras2 if fix_count else paras, doc_type)
    except Exception:  # noqa: BLE001 合规算不出来不能影响质检
        comp = {'ok': True, 'score': None, 'dims': {}, 'gaps': []}

    return {'score': score, 'score_after': score_after, 'fix_count': fix_count,
            'compliance': comp,
            'standards': std,
            'issues': [i.as_dict() for i in issues],
            'path': path, 'fixed_path': fixed_path,
            'fix_notes': fix_notes,
            'professional': prof,
            'chars': sum(len(p['text']) for p in paras),
            'tables': len(doc.tables),
            'paragraphs': len([p for p in paras if p['text'].strip()]),
            'chapters': len([p for p in paras if re.match(r'^第[一二三四五六七八九十百零〇\d]+章',
                                                          p['text'].strip())])}


def format_report(res: dict, limit: int = 40) -> str:
    issues = res.get('issues') or []
    counts = {s: sum(1 for i in issues if i['severity'] == s) for s in SEV_ORDER}
    lines = [f"质检结果：{res['score']} 分"
             f"（阻塞 {counts['blocker']} / 严重 {counts['high']} /"
             f" 一般 {counts['medium']} / 提示 {counts['low']}）"]
    lines.append(f"篇幅 {res.get('chars', 0)} 字，{res.get('paragraphs', 0)} 段，"
                 f"{res.get('chapters', 0)} 章，表格 {res.get('tables', 0)} 张")
    prof = res.get('professional') or {}
    if prof.get('score') is not None:
        dims = prof.get('dims') or {}
        dim_txt = '、'.join(f'{k} {v}' for k, v in dims.items())
        lines.append(f"内行度：{prof['score']} 分" + (f"（{dim_txt}）" if dim_txt else ''))
        for g in (prof.get('gaps') or [])[:4]:
            lines.append(f'  · {g}')
    comp = res.get('compliance') or {}
    if comp.get('score') is not None:
        dims = comp.get('dims') or {}
        bits = []
        for k, v in dims.items():
            if isinstance(v, dict) and 'count' in v:
                bits.append(f"{k} {v['count']}/{v['need']}")
            elif isinstance(v, dict) and 'issues' in v:
                bits.append(f"{k} {'✓' if v['ok'] else str(v['issues']) + ' 处'}")
        lines.append(f"合规：{comp['score']} 分" + (f"（{'，'.join(bits)}）" if bits else ''))
        for g in (comp.get('gaps') or [])[:4]:
            lines.append(f'  · {g}')
    std = res.get('standards') or {}
    if std.get('note'):
        lines.append('标准核验：' + std['note'])
    if not issues:
        lines.append('没有发现可判定的问题。')
    else:
        lines.append('')
        for k, it in enumerate(issues[:limit], 1):
            loc = f'段{it["para"] + 1}' if it['para'] >= 0 else '全文'
            lines.append(f'{k}. [{it["severity"]}] {it["detail"]}')
            if it['excerpt']:
                lines.append(f'   {loc}：…{it["excerpt"]}…')
            if it['suggestion']:
                lines.append(f'   建议：{it["suggestion"]}')
        if len(issues) > limit:
            lines.append(f'…另有 {len(issues) - limit} 条未列出')
    if res.get('fixed_path'):
        lines.append('')
        lines.append('已修复文件：' + res['fixed_path'])
        for n in res.get('fix_notes') or []:
            lines.append('  ' + n)
    return '\n'.join(lines)


@tool(
    name='doc_check',
    description=(
        '文档质检：检查一份 docx 的结构、编号、标点、错别字、数字写法、表格缺失等问题，'
        '给出 0-100 分和逐条问题清单（带段落位置与修改建议）。'
        '交付前、用户说「帮我看看这份稿子有没有问题」、或要核对别人发来的文件时用。'
        'fix=true 会把标点、空格、错别字这类安全项直接改掉并另存一份「_修订.docx」。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'path': {'type': 'string', 'description': '要检查的 docx 路径'},
            'doc_type': {'type': 'string', 'description': '文稿类型（zhidu/guifan/zhaobiao/biaoshu/fangan/baogao/gongwen），用于判断篇幅与表格要求', 'default': ''},
            'fix': {'type': 'boolean', 'description': 'true=自动修复安全项并另存一份', 'default': False},
            'verify_citations': {'type': 'boolean', 'description': 'true=把《》里的文件名拿到知识库里核实（慢一些）', 'default': False},
            'verify_standards': {'type': 'boolean', 'description': 'true=联网核对引用的 GB/DL/T 等标准号是否现行（慢，但能查出引用已废止版本）', 'default': False},
        },
        'required': ['path'],
    },
    permission=PERM_WRITE,
    timeout=180,
)
def doc_check(path: str, doc_type: str = '', fix: bool = False,
              verify_citations: bool = False, verify_standards: bool = False) -> str:
    from kb_core.tools.doc_read import safe_path
    p = safe_path(path)
    res = check_document(p, doc_type=doc_type, verify_citations=verify_citations,
                         fix=fix, verify_standards=verify_standards)
    return format_report(res)
