# 由 scripts/extract_kb_core.py 从 rag-stack/writing_v2/draft.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""writing_v2.draft — 步骤3：初稿生成（只用召回的素材，无依据必须打标）。

两条硬规矩：
  1. 只能拿本次召回的素材支撑行文；素材里没有的观点/结论/指标，一律在句子后面
     标 `【无检索依据，属于推演内容，需人工确认】`；
  2. 不许「为了好看」砍条款、压篇幅：spec 里的章节骨架必须逐节写到，缺一节就是没写完。

「打标」不交给模型自觉：模型写完后由 `mark_unsupported()` 逐句复核，
数字对不上、标准号对不上、断言在素材里找不到落点，都补标。
"""
from __future__ import annotations

import re

from kb_core import model_port
from kb_core.writing import router as R

MARK = '【无检索依据，属于推演内容，需人工确认】'
NUM_RE = re.compile(r'\d+(?:\.\d+)?')
CLAIM_RE = re.compile(r'预计|测算|可达|可达到|可实现|提升|降低|节约|节省|压缩|'
                      r'不低于|不超过|不少于|不得|严禁|必须|应当|须')
# 只按句末标点切句：2026-12-08 实测按「；」切会把半个复句单独标记，
# 交付稿里出现「…兼任审核与终审；【无检索依据…】人员名单与职责分工，待确定。」
# 这种标记钉在句子中间的样子，读者以为是错位。
SENT_SPLIT = re.compile(r'(?<=[。！？])')

# 引用编号/文件名/路径/日期/IP 里的数字不是「事实数字」。
# 2026-12-08 演示事故：草稿按规矩写「依据【内部私有库】2026-12-06#4ba3d996-p019.md 记录」，
# 复核把编号里的 996、019 当成查无的指标，一句话一句地判成「无检索依据」，
# 一次出稿攒出 36 条假差异、合规得分 10/100，终审连着打回两轮——页面全红，用户以为坏了。
REF_RE = re.compile(
    r'https?://[^\s，。；、（）()【】]+'
    # 只摘掉真正的多段路径；A/BC、安全/环保、GB/T 这类正文斜杠不是路径。
    r'|(?<![A-Za-z0-9_])/(?:[^\s/，。；、（）()【】]+/)+[^\s，。；、（）()【】]*'
    r'|\b[\w\-]+\.(?:md|docx?|xlsx?|pdf|txt|csv|json|py|zip)\b'
    r'|#[\w\-]{3,}'
    # 日期前缀常是汉字（「依据2026-12-07对话」），\b 在「据」和「2」之间不成立，
    # 旧写法让日期里的 2026/08 漏进数字核对，一句话一句判成「数字查无」。
    # 实测 2026-12-08：17 条差异全是这个假阳性（原因清一色「数字在素材中查无（2026）」）。
    r'|(?<!\d)20\d{2}\s*[-/.年]\s*\d{1,2}\s*[-/.月]\s*\d{1,2}\s*日?'
    r'|\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b'
    # S-495：arXiv 编号（如 arXiv:2005.11401v4）是文献标识，不是可与会议年份
    # 直接比较的数值指标；不摘掉会把编号和年份误报成“同一指标不一致”。
    r'|(?i:\barxiv)\s*[：:]?\s*\d{4}\.\d{4,5}(?:v\d+)?'
)

GROUND_STOP = frozenset({
    '的', '了', '和', '与', '及', '或', '在', '是', '为', '对', '由', '于', '将', '把', '被',
    '等', '也', '都', '并', '且', '以', '其', '该', '本', '这', '那', '中', '内', '外', '上',
    '下', '一个', '一种', '进行', '有关', '相关', '以下', '如下', '其中', '根据', '按照',
    '通过', '以及', '我们', '我单位', '本次', '有关事项', '事项', '工作', '做好', '进一步',
    '切实', '认真', '组织', '落实', '请', '各单位', '各', '条', '个', '项', '章', '节',
    '年', '月', '日', '时', '分', '元', '万元', '第一', '第二', '第三', '日前', '请于', '定于',
    '加强', '推进', '开展', '确保', '抓好', '有关要求', '工作要求', '主要', '进一步',
})

FORMULAIC_RE = re.compile(
    r'见(?:上述|有关事项|附件|下文)|详见|如下|特此通知|'
    r'现(?:将|予)?[^。！？]{0,12}?(?:通知|说明|报告)如下'
)


MARK_RE = re.compile(r'【\s*无检索依据[^【\n]{0,120}?[）)】]+')


def normalize_marks(text: str) -> str:
    """把模型自写的「无检索依据」标记统一成标准写法。

    模型经常自己加原因、甚至不写收尾括号：
      【无检索依据，属于推演内容，需人工确认（词覆盖 18%））  ← 少一个 】
    这种变体既骗过「MARK in s」的重复标记判断（于是同一句会被再贴一次），
    又会让交付稿里出现坏括号。统一收口成 MARK。
    """
    if not text:
        return text
    return MARK_RE.sub(MARK, text)


def _strip_refs(s: str) -> str:
    """去掉引用编号、文件名、路径、日期、IP：这些片段里的数字不作事实核对。"""
    return REF_RE.sub(' ', s or '')


def _tokens(text: str) -> set[str]:
    """粗粒度词袋：2-4 字滑窗，够用来判「这句在素材里有没有落点」。"""
    t = re.sub(r'[^\u4e00-\u9fffA-Za-z0-9]', ' ', text or '')
    out = set()
    for seg in t.split():
        n = len(seg)
        for size in (2, 3, 4):
            for i in range(0, max(1, n - size + 1)):
                if i + size <= n:
                    out.add(seg[i:i + size])
    return out


def _material_text(materials: list[dict]) -> str:
    return '\n'.join((m.get('text') or '') for m in materials)


def _ground_terms(text: str) -> list[str]:
    """实词级的依据检查入口；不用整句字符滑窗，也避免把虚词/套话当成依据。"""
    try:
        import jieba
        words = jieba.lcut(text or '')
    except Exception:  # noqa: BLE001 - 分词不可用时退回按标点切出的中文片段
        words = re.findall(r'[\u4e00-\u9fff]{2,}|[A-Za-z]{2,}', text or '')
    out = []
    for word in words:
        word = str(word or '').strip()
        if len(word) < 2 or word in GROUND_STOP:
            continue
        if not re.search(r'[\u4e00-\u9fffA-Za-z]', word):
            continue
        out.append(word)
    return out


def _should_check_grounding(sentence: str) -> bool:
    """标题、称谓、落款、短提示语不作事实断言；有句末标点且够长才查依据。"""
    s = re.sub(r'\s', '', sentence or '')
    if not s or s.startswith('【小节】'):
        return False
    if len(s) < 8 or not re.search(r'[。！？]', s):
        return False
    return not FORMULAIC_RE.search(s)


def support_ratio(sentence: str, materials_text: str) -> float:
    toks = _tokens(sentence)
    if not toks:
        return 1.0
    mat = _tokens(materials_text)
    hit = sum(1 for t in toks if t in mat)
    return hit / len(toks)


def mark_unsupported(text: str, materials: list[dict],
                     extra_text: str = '') -> tuple[str, list[dict]]:
    """逐句复核：素材里没有落点的断言，补上无依据标记。"""
    # 先抹掉旧标记再重算：改稿那一步会拿改后正文再跑一遍本函数，
    # 而模型改稿时常把原句连同标记一起抄回来，不先清就会叠成
    # 「…消耗。【无检索依据…】【无检索依据…】」（实测 2026-12-08 定稿出现两处）。
    text = (text or '').replace(MARK, '')
    # extra_text = 区间内没被取样的原文（对话任务给全量）：句子只要在区间原文里出现过，
    # 就不算「推演」。只看取样块会把「确实在对话里、只是没抽到」的句子误标成推演。
    mat = _strip_refs(_material_text(materials) + '\n' + (extra_text or ''))
    mat_nums = set(NUM_RE.findall(mat))
    mat_stds = set(R.std_nos(mat))
    mat_terms = set(_ground_terms(mat))
    unsupported, out = [], []
    for para in (text or '').split('\n'):
        if not para.strip():
            out.append(para)
            continue
        pieces = [p for p in SENT_SPLIT.split(para) if p]
        new_pieces = []
        for s in pieces:
            s = s.strip()
            if not s or MARK in s:
                new_pieces.append(s)
                continue
            reason = ''
            # 核对用的是「去掉引用编号/路径/日期之后」的句子，落在正文里的真数字不动。
            s_chk = _strip_refs(s)
            nums = [n for n in NUM_RE.findall(s_chk) if len(n) >= 1]
            bad_nums = [n for n in nums if n not in mat_nums and n not in ('1', '2', '3')]
            kind, details = '', {}
            if bad_nums:
                reason = '数字在素材中查无（%s）' % '、'.join(bad_nums[:3])
                kind = 'number'
            else:
                bad_stds = [x for x in R.std_nos(s_chk) if x not in mat_stds]
                if bad_stds:
                    reason = '标准号在素材中查无（%s）' % '、'.join(bad_stds[:2])
                    kind = 'standard'
                elif _should_check_grounding(s_chk):
                    terms = _ground_terms(s_chk)
                    missing = [term for term in terms if term not in mat_terms]
                    ratio = (len(terms) - len(missing)) / max(1, len(terms))
                    if missing and ratio < 0.6:
                        reason = (
                            '断言在素材中没有足够依据（实词覆盖 %.0f%%；缺：%s）'
                            % (ratio * 100, '、'.join(missing[:5]))
                        )
                        kind = 'ungrounded'
                        details = {
                            'coverage': round(ratio, 4),
                            'missing_terms': missing[:8],
                        }
            if reason:
                s = s + MARK
                item = {'sentence': s, 'reason': reason, 'kind': kind}
                item.update(details)
                unsupported.append(item)
            new_pieces.append(s)
        out.append(''.join(new_pieces))
    return '\n'.join(out), unsupported


WRITER_SYS = (
    '你是电力/能源行业国企的文稿主笔，按中国党政机关公文与技术文件的规范起草。\n'
    '硬约束（违反任何一条即为不合格）：\n'
    '1. 只能用【素材】里出现的事实、条款、数字、标准号。素材没有的观点、结论、方案，'
    '写完必须在句末加【无检索依据，属于推演内容，需人工确认】，不许当作事实写。\n'
    '2. 不许删减合规要求、不许把条款写成笼统一句「按有关规定执行」，不许为了篇幅砍章节。\n'
    '3. 引用外部标准必须写全标准编号与年代号，例如「GB/T 22239—2019」。\n'
    '4. 语言用正式书面语，不用网络词、不用感叹号、不写套话；一段只说一件事。\n'
    '5. 输出格式固定：每个章节第一行写「【小节】章节名」，其下每段一行，段间空一行。\n'
    '6. 不写 Markdown 记号（#、*、-），不写代码块。\n'
    '7. 内部制度与外部标准冲突时，以【内部私有库】为准，并在正文对应处写明'
    '「按我单位现行规定执行」。'
)


def _materials_block(materials: list[dict], limit_each: int = 900) -> str:
    lines = []
    for i, m in enumerate(materials, 1):
        flag = '【区间外补料｜不得当作所选时间窗内的事实】' if m.get('out_of_window') else ''
        lines.append('[%d]【%s】%s %s%s' % (
            i, m.get('lib'), m.get('title') or '',
            ('（%s）' % m['std_no']) if m.get('std_no') else '', flag))
        lines.append((m.get('text') or '')[:limit_each])
        lines.append('')
    return '\n'.join(lines)


def _parse_sections(text: str, headings: list[str] | None = None) -> list[dict]:
    """把正文还原成章节结构。

    主格式仍是「【小节】x」；模型偶尔会走成「一、x」或直接一行 x。
    打包时传入已确认方案/文种配置的章节名作为允许集合，只有整行精确命中
    才当标题，避免把正文里的同名短句误判成章节。
    """
    expected = [str(item).strip() for item in (headings or []) if str(item).strip()]
    sections, cur = [], None
    for line in (text or '').split('\n'):
        s = line.strip()
        m = re.match(r'^【小节】\s*(.+)$', s)
        if m:
            cur = {'heading': m.group(1).strip(), 'level': 1, 'paragraphs': []}
            sections.append(cur)
            continue
        if expected:
            plain = re.sub(r'^(?:[一二三四五六七八九十]+[、.]|\d+[、.])\s*', '', s).strip()
            if plain in expected:
                cur = {'heading': plain, 'level': 1, 'paragraphs': []}
                sections.append(cur)
                continue
        if s:
            if cur is None:
                cur = {'heading': '', 'level': 1, 'paragraphs': []}
                sections.append(cur)
            cur['paragraphs'].append(s)
    return sections


def _force_missing_sections(text: str, spec: dict) -> tuple[str, list[str]]:
    """模型漏写的章节要补回来（空章节不是「没写完」，是违规）。"""
    have = ' '.join(s.get('heading') or '' for s in _parse_sections(text))
    missing = [h for h in spec.get('sections') or [] if h not in have]
    if not missing:
        return text, []
    tail = '\n'.join('【小节】%s\n本节内容以本次召回的规范原文为准，具体条款待补充核实。'
                     % h for h in missing)
    return (text.rstrip() + '\n\n' + tail), missing


# 本机默认模型是推理型：不关思考链时，token 全烧在 reasoning 上，正文会被拦腰截断
# （2026-12-06 实测：一份会议纪要在「专题」两个字后面断掉，剩下两节变成占位符）。
NO_THINK = {'thinking': {'type': 'disabled'}}


def _ask(prompt: str, max_tokens: int) -> str:
    return model_port.chat(
        [{'role': 'system', 'content': WRITER_SYS},
         {'role': 'user', 'content': prompt}],
        temperature=0.2, max_tokens=max_tokens, retries=2, extra=NO_THINK) or ''


def draft(spec: dict, materials: list[dict], support_text: str = '',
          *, max_tokens: int = 6000, use_llm: bool = True) -> dict:
    """步骤3。返回 {'text','sections','unsupported','materials_used','missing_sections'}。"""
    if not materials:
        # 没有素材还写，就是纯编。如实产出占位，并全部打标。
        body = '\n\n'.join('【小节】%s\n本次检索未召回可支撑本节的素材。%s'
                           % (h, MARK) for h in spec.get('sections') or ['正文'])
        return {'text': body, 'sections': _parse_sections(body),
                'unsupported': [{'sentence': body[:60], 'reason': '无任何素材召回'}],
                'materials_used': [], 'missing_sections': [],
                'llm_used': False}

    text = ''
    llm_used = False
    if use_llm:
        prompt = ('【任务】%s\n【类型】%s｜【体裁】%s｜【受众】%s\n'
                  '【必须先写到的章节（一节都不能少）】%s\n'
                  '【本次要回答的场景】%s\n\n'
                  '【素材】\n%s\n'
                  '【额外要求】%s\n'
                  '现在按【小节】格式写成完整文稿。'
                  % (spec.get('task_text'), spec.get('task_type'), spec.get('genre'),
                     spec.get('audience'), '、'.join(spec.get('sections') or []),
                     spec.get('scenario'), _materials_block(materials),
                     '；'.join(spec.get('constraints') or []) or '无'))
        try:
            text = _ask(prompt, max_tokens)
            llm_used = bool(text.strip())
            # 章节没写全，基本就是输出被截断（或模型偷懒跳节）。补一次更长的预算，
            # 明确要求「一节不许少」，比直接把占位符交付给用户强。
            if llm_used:
                _t, _miss = _force_missing_sections(text, spec)
                if _miss:
                    retry = _ask(prompt + '\n【注意】上一次输出被截断，少了这些章节：%s。'
                                          '请逐节写完，每节可以更短，但不许少一节。'
                                          % '、'.join(_miss), int(max_tokens * 1.6))
                    if retry.strip() and not _force_missing_sections(retry, spec)[1]:
                        text = retry
        except Exception:  # noqa: BLE001 模型不可用时退到素材摘录稿
            text = ''

    if not llm_used:
        text = _extractive_draft(spec, materials)

    text, missing = _force_missing_sections(text, spec)
    text, unsupported = mark_unsupported(text, materials, support_text)
    used = list(range(1, len(materials) + 1))
    return {'text': text, 'sections': _parse_sections(text),
            'unsupported': unsupported, 'materials_used': used,
            'missing_sections': missing, 'llm_used': llm_used}


def _extractive_draft(spec: dict, materials: list[dict]) -> str:
    """模型不可用时的兜底：按章节摘录素材原句，全部标「需人工成文」。"""
    parts = []
    for h in spec.get('sections') or ['正文']:
        parts.append('【小节】%s' % h)
        picked = [m for m in materials if any(k in (m.get('text') or '')
                                              for k in (spec.get('keywords') or []))]
        picked = (picked or materials)[:2]
        for m in picked:
            parts.append('%s（摘自《%s》）%s' % ((m.get('text') or '')[:200],
                                                m.get('title') or '', MARK))
        parts.append('')
    return '\n'.join(parts).strip()
