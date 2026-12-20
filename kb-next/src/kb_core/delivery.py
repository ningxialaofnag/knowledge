# 由 scripts/extract_kb_core.py 从 rag-stack/agent/delivery.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""agent/delivery.py — 交付契约：把「写一份东西」锁成「交出什么文件」。

为什么要有这一层：模型天生爱把成篇正文直接贴在对话框里。对办公人员来说
那不是交付物——他要的是能打印、能上报、能贴进 OA 的 Word/Excel/PPT。
只在提示词里写「请输出 Word」靠不住，实测有两种翻车：

  1. 模型说「已为您生成文档」但根本没调工具，用户点开什么都没有；
  2. 模型调了工具，又把全文用 Markdown 重贴一遍，用户复制过去格式全乱。

所以格式约束必须落在代码里，不靠模型自觉。三层：

  事前  detect()      判出本轮该交付什么文种、什么格式
  事中  contract_note() 把契约写进系统提示，规定必须调哪个工具
  事后  enforce()     收尾验收——没有产物就把正文就地成型；产物不合格就
                      挑出问题。绝不让一段裸 Markdown 当交付。

「大师范」不是形容词，是能被机器数的东西：条款里有没有主体、时限、留痕，
段落是不是不超过 260 字，并列内容是否做成表，套话密度多少。这些由
tools/doc_check.py 的 score_professional() 量化，enforce() 拿它当验收线。
"""
from __future__ import annotations

import os
import re
import time
import zipfile

from kb_core import config

EXPORT_DIR = config.KB_OUTPUT_ROOT   # Q-57：一处配置，测试用 RAG_EXPORT_DIR 指到临时目录

# --- 文种判定 -------------------------------------------------------------
# 顺序即优先级：先判具体文种，再判泛化的「方案/报告」。
# 每项：(模板 id, 触发词, 最低字数, 最低表格数, 默认标题词)
DOCTYPE_RULES = [
    ('zhaobiao', ('招标文件', '招标公告', '询价文件', '竞争性谈判文件', '采购文件',
                  '招标技术规范书'), 8000, 4, '招标文件'),
    ('biaoshu', ('投标文件', '投标书', '标书', '应答文件', '响应文件', '投标方案'),
     2500, 2, '投标文件'),
    ('guifan', ('技术规范书', '技术规范', '技术条件', '技术要求', '验收规范',
                '检修规程', '运行规程', '试验规程', '技术协议'), 1500, 2, '技术规范'),
    ('biaozhun', ('管理标准', '技术标准', '工作标准', '企业标准'), 1200, 2, '管理标准'),
    ('zhidu', ('管理制度', '管理办法', '实施细则', '实施细则', '制度', '办法',
               '规定', '细则', '条例', '章程'), 1200, 1, '管理制度'),
    ('fangan', ('实施方案', '建设方案', '技术方案', '工作方案', '应急预案',
                '整改方案', '培训方案', '规划和', '方案', '规划', '策划'), 1500, 1, '方案'),
    ('baogao', ('调研报告', '分析报告', '评估报告', '工作报告', '总结', '汇报',
                '可研报告', '可行性研究', '报告'), 800, 1, '报告'),
    ('gongwen', ('通知', '请示', '批复', '复函', '函', '纪要', '通报', '决定',
                 '意见', '公告', '通告', '命令', '议案'), 200, 0, '公文'),
]
# 没有专属模板、但必须是 Word 的：合同、协议、清单式说明、发言稿。
DOCX_ONLY = ('合同', '协议', '发言稿', '讲话稿', '演讲稿', '主持词', '承诺书',
             '责任书', '说明', '手册', '指南', '白皮书', '工作要点', '任务清单',
             '论文', '技术文档', '设计方案', '技术报告')

XLSX_WORDS = ('excel', 'xlsx', '表格', '台账', '清单', '明细表', '统计表',
              '汇总表', '预算表', '花名册', '排班表', '考核表', '对照表',
              '报价表', '进度表', '资产清单', '设备清单', '数据表', '工作表')
PPTX_WORDS = ('ppt', '幻灯片', '演示文稿', '宣讲材料', '培训课件', '路演材料',
              '汇报课件')
PDF_WORDS = ('pdf',)

# 出现这些词才算「要我做东西」，否则「制度怎么理解」这种提问会被误判成交付
ACTION = ('写', '拟', '起草', '生成', '编制', '整理', '出一份', '做一份', '搞一份',
          '弄一份', '帮我写', '给我写', '帮我拟', '出个', '做个', '来一份', '来个',
          '导出', '导成', '下载', '成稿', '定稿', '改一版', '润色', '修订',
          '做成', '转成', '整理成', '汇总成', '制成', '录入', '排版成', '输出')
QTY = ('一份', '一版', '一稿', '一篇', '一个', '1份', '一个版本')

KIND_EXT = {'docx': '.docx', 'xlsx': '.xlsx', 'pptx': '.pptx', 'pdf': '.pdf'}
KIND_TOOL = {'docx': 'doc_long_write（长稿）或 doc_write（短稿）',
             'xlsx': 'xlsx_write', 'pptx': 'ppt_write', 'pdf': 'pdf_write'}
KIND_NAME = {'docx': 'Word 文档（.docx）', 'xlsx': 'Excel 表格（.xlsx）',
             'pptx': 'PPT 演示文稿（.pptx）', 'pdf': 'PDF 文件（.pdf）'}


def _has(text: str, words) -> str:
    low = (text or '').lower()
    for w in words:
        if w.lower() in low:
            return w
    return ''


def _action_near(text: str, word: str, window: int = 40) -> bool:
    """动作词是否出现在触发词之前的一段里（「写一份制度」而不是「制度解读」）。"""
    idx = text.find(word)
    if idx < 0:
        return False
    head = text[max(0, idx - window):idx]
    seg = text[max(0, idx - window):idx + len(word) + 10]
    return any(a in head for a in ACTION) or any(q in seg for q in QTY)


_DELIVER_VERBS = (r'(做成|整理成|导出成?|转成|转换成|生成|排成|汇总成|制成|'
                  r'导成|改?成|要|给我|出|做)')


def _fmt_as_deliverable(text: str, word: str) -> bool:
    """格式词是「要这个格式的成品」，还是「文档里提到的一张表」。

    「把设备清单做成表格」「导出成 Excel」是前者；
    「招标文件里要有评分标准表」「附备品备件清单」「报表导出 Word 与 Excel」
    是后者——那是 Word 里的一节或一条功能要求，不能因为出现「清单」「Excel」
    就把整份招标文件判成交付 Excel。2026-12-05 实测踩过这个坑。
    """
    if not word:
        return False
    low, w = text.lower(), word.lower()
    idx = low.find(w)
    if idx < 0:
        return False
    head = low[max(0, idx - 16):idx]
    if re.search(_DELIVER_VERBS + r'\s*(一份|一个|个|版的?)?\s*$', head):
        return True
    tail = low[idx + len(w): idx + len(w) + 4]
    if re.match(r'^(格式|文件|版)', tail) and re.search(_DELIVER_VERBS, head):
        return True
    # 句尾的 **英文** 格式名基本就是宾语本身：「出一份年度工作汇报 PPT」。
    # 中文格式词不算——「附备品备件清单」里的「清单」是名词，不是要交表。
    if w.isascii() and idx + len(w) >= len(low.rstrip()) - 6:
        return True
    return False


def detect(text: str, *, attachments=None) -> dict:
    """判定本轮交付契约。返回 dict，kind='chat' 表示不需要文件。"""
    raw = (text or '').strip()
    base = {'kind': 'chat', 'doctype': '', 'template': '', 'title_hint': '',
            'min_chars': 0, 'min_tables': 0, 'matched': '', 'reason': ''}
    if not raw:
        return base

    wants_file = any(a in raw for a in ACTION) or any(q in raw for q in QTY)
    # 用户只是问「怎么写/什么格式/有没有模板」时不该强塞文件
    if re.search(r'(怎么|如何|为什么|是什么|有哪些|能不能解释|讲解一下)', raw) and not wants_file:
        base['reason'] = '提问，不是交付请求'
        return base

    # 先认文种，再谈格式。文种比格式词更能代表意图：「写一份招标文件，
    # 评分标准要做成表格」里的「表格」是文件里的一节，不是要交 Excel。
    doc_rule = None
    for tid, words, min_c, min_t, label in DOCTYPE_RULES:
        hit = _has(raw, words)
        if not hit:
            continue
        if not (wants_file or _action_near(raw, hit)):
            continue
        doc_rule = (tid, min_c, min_t, label, hit)
        break

    fmt_word, kind_hit = '', ''
    for _kind, _words in (('xlsx', XLSX_WORDS), ('pptx', PPTX_WORDS),
                          ('pdf', PDF_WORDS)):
        hit = _has(raw, _words)
        if hit:
            fmt_word, kind_hit = hit, _kind
            break

    if doc_rule:
        tid, min_c, min_t, label, hit = doc_rule
        spec = {'doctype': tid, 'template': tid, 'matched': hit,
                'title_hint': label, 'min_chars': min_c, 'min_tables': min_t}
        # 明确点了 Excel/PPT/PDF，或「整理成表格」这种把格式当交付物的说法，
        # 才按格式走；否则文种优先，表格是正文里的一节。
        if kind_hit and _fmt_as_deliverable(raw, fmt_word):
            spec.update(kind=kind_hit,
                        reason=f'按用户点名的格式出「{label}」（{KIND_NAME[kind_hit]}）')
            return {**base, **spec}
        spec.update(kind='docx',
                    reason=f'判定为「{label}」（命中「{hit}」）')
        return {**base, **spec}

    # 有格式词但完全没动作词，且句子很短（「这个表格是谁做的」）——当提问
    if fmt_word and not wants_file and len(raw) < 40:
        base['reason'] = f'提到「{fmt_word}」但不像交付请求'
        return base

    if kind_hit == 'xlsx':
        base.update(kind='xlsx', matched=fmt_word,
                    reason=f'提到「{fmt_word}」，要的是可编辑表格')
        return base
    if kind_hit == 'pptx':
        base.update(kind='pptx', matched=fmt_word,
                    reason=f'提到「{fmt_word}」，要的是演示文稿')
        return base
    if kind_hit == 'pdf':
        base.update(kind='pdf', matched=fmt_word,
                    reason='点名要 PDF，出正式印发版')
        return base

    hit = _has(raw, DOCX_ONLY)
    if hit and (wants_file or _action_near(raw, hit)):
        base.update(kind='docx', doctype='', template='', matched=hit,
                    min_chars=800, min_tables=0, title_hint=hit,
                    reason=f'要成文的材料（命中「{hit}」）')
        return base

    # 「帮我写份东西 / 出一份汇报材料」这种没点文种的，按 Word 兜住
    if wants_file and re.search(r'(材料|文稿|稿子|东西|文件|东西|文档)', raw):
        base.update(kind='docx', doctype='', template='', min_chars=800,
                    min_tables=0, title_hint='文稿',
                    reason='要成文的材料，按 Word 交付')
        return base

    base['reason'] = '没识别出交付物，按对话处理'
    return base


def contract_note(c: dict) -> str:
    """把契约写成注入系统提示的硬要求。"""
    kind = c.get('kind')
    if kind == 'chat':
        return ''
    ext = KIND_EXT[kind]
    tool = KIND_TOOL[kind]
    lines = [
        '## 本轮交付契约（系统判定，必须遵守）',
        f'- 用户要的是**文件**：{KIND_NAME[kind]}，不是一段聊天回复（{c.get("reason")}）。',
        f'- 必须调用工具产出文件：{tool}。交付物只认 {ext} 文件。',
        f'- 所有文件只能写到交付目录：{EXPORT_DIR}；交付说明里原样给出这个绝对路径。',
        '- 对话里**必须写出能读的内容**（用户在外面用手机看）：开头一句说清写的是什么、'
        '文件叫什么、在哪个目录；短稿（≤1500 字）全文贴出，长稿给「分章要点 + 关键结论」'
        '（每章 1-3 句，关键数字、时限、责任主体照写），不许用「详见文件」糊过去；'
        '结尾写文件路径和需补数据的地方。只回一句「文件已生成」算没交付。',
        '- 不要用 Markdown 排版交付、不要输出 html/纯文本/代码块当成品；正文写进文件。',
    ]
    if kind == 'docx':
        lines.append('- 一次写完就交付。doc_check 是自检，不是让你反复重写的信号：'
                     '没有阻塞级问题就不要再重写，最多改一版。')
        lines.append('- 调 doc_long_write 时 topic 只写「主题 + 关键约束」，'
                     '不要把用户整段需求原文贴进参数：参数过长会被截断，'
                     '整次调用直接失败。用户给的细节点写进 outline 各章的 brief。')
        lines.append('- 机器会算两个分：质检分看「干净」（标点、编号、错字），'
                     '内行度看「专业」（责任主体、时限、留痕、具体数字）。'
                     '内行度低会被如实告诉用户，所以写的时候就把四要素补上。')
        if c.get('min_chars'):
            lines.append(f'- 篇幅不少于 {c["min_chars"]} 字。')
        if c.get('min_tables'):
            lines.append(f'- 至少 {c["min_tables"]} 张表（职责分工、指标、流程、评分这类'
                         '并列内容必须做成表，不许用「一是…二是…」堆成文字）。')
        lines.append('- 要引用标准号时，先把标准号交给 std_check 核一遍现行性：'
                     'GB/T 22239-2008 这类已废止的版本写进去，交付时会被点名。'
                     '拿不准就写「按现行国家标准执行」，不要凭记忆写版本号。')
        lines.append('- 技术方案需要架构图/流程图/进度图时，用 diagram_make 画好，'
                     '再把路径放进 doc_write 章节的 image 段（或 doc_add_image 插到已有文档）。'
                     '不要写「（此处插入架构图）」这种占位。')
        lines.append('- 落款单位、文号、单位简称一律用系统提示里的「本单位固定信息」；'
                     '用户新交代的固定信息用 profile_set 记下来，下一次自动生效。')
        lines.append('- 成品要有封面、目录、页眉页码；章节编号连续；每条写清「谁做、'
                     '做什么、什么时候、留什么记录」。')
        if c.get('doctype') == 'zhaobiao':
            lines.append('- 招标文件必须六章齐全：招标公告、投标人须知、评标办法、'
                         '合同条款及格式、技术规范书（供货要求）、投标文件格式。')
            lines.append('- 评标办法必须给分值构成（商务/技术/价格各占多少）和逐项评分标准，'
                         '做成表；技术规范书的技术参数要逐条可核（指标、单位、数值），'
                         '写「满足国标」这种话没有用，评标打不了分。')
            lines.append('- 引用的标准号、法规名必须是真实存在的；拿不准就写标准名称不写编号，'
                         '不许编号。')
    elif kind == 'xlsx':
        lines.append('- 一个 sheet 一个主题，表头一行说清列含义，数字列不要带单位符号，'
                     '需要合计/占比的写公式。')
        lines.append('- 用户给的是汇总数量（「断路器 8 台」）就写一行、数量填 8，'
                     '不要拆成 8 行每行写 1；用户没给的字段留空，不许编一个型号或年份。')
        lines.append('- 第一张表放明细（一行一台设备/一项事项），第二张放汇总或'
                     '分类统计，字段含义写不下的放最后一张「填写说明」。')
    elif kind == 'pptx':
        lines.append('- 一页一个观点，标题是结论不是栏目名；每页要点不超过 5 条；'
                     '有数据就做图表页。')
    elif kind == 'pdf':
        lines.append('- 直接产出可打印的 PDF，注意分页与页眉页脚。')
    lines.append('- 交付说明末尾补两句：几章几表、哪几处需要用户补数据。可读正文按上面要求给，'
                 '不要只丢一句「已生成」。')
    return '\n'.join(lines)


# --- 校验 -----------------------------------------------------------------

def _ooxml_ok(path: str, kind: str) -> tuple[bool, str]:
    part = {'docx': 'word/document.xml', 'xlsx': 'xl/workbook.xml',
            'pptx': 'ppt/presentation.xml'}.get(kind, '')
    try:
        if not zipfile.is_zipfile(path):
            return False, '不是有效的 Office 文件（zip 结构损坏）'
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
        if part and part not in names:
            return False, f'缺少必需部件 {part}，文件可能只写了一半'
        return True, ''
    except Exception as e:  # noqa: BLE001
        return False, f'文件无法打开：{type(e).__name__}: {e}'


def _docx_facts(path: str) -> dict:
    from kb_core.tools.doc_check import _heading_level, _load, _paras, _toc_range
    doc = _load(path)
    paras = _paras(doc)
    toc = _toc_range(paras)
    body = [p for p in paras if not (toc and toc[0] <= p['i'] <= toc[1])]
    chars = sum(len(re.sub(r'\s', '', p['text'])) for p in body)
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                chars += len(re.sub(r'\s', '', cell.text or ''))
    heads = [p['text'].strip() for p in body if _heading_level(p['style']) > 0]
    return {'chars': chars, 'tables': len(doc.tables), 'headings': len(heads),
            'paragraphs': len([p for p in body if p['text'].strip()]),
            'doc': doc, 'paras': body}


def _xlsx_facts(path: str) -> dict:
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=False)
    rows = filled = cells = 0
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            vals = [v for v in row if v not in (None, '')]
            if not vals:
                continue
            rows += 1
            cells += len(row)
            filled += len(vals)
    return {'sheets': len(wb.worksheets), 'rows': rows,
            'fill_rate': round(filled / cells, 2) if cells else 0,
            'names': [ws.title for ws in wb.worksheets]}


def _pptx_facts(path: str) -> dict:
    from pptx import Presentation
    prs = Presentation(path)
    texts = 0
    for slide in prs.slides:
        for sh in slide.shapes:
            if sh.has_text_frame:
                texts += len(re.sub(r'\s', '', sh.text_frame.text or ''))
    return {'slides': len(prs.slides), 'chars': texts}


def _layout_check(path: str) -> dict:
    """渲染成 PDF 量版式。渲染器不可用时静默跳过，不影响交付。"""
    try:
        from kb_core.tools.doc_render import render_and_inspect
        return render_and_inspect(path, out_dir=os.path.dirname(path))
    except Exception:  # noqa: BLE001 版式预检失败不能挡住交付
        return {}


# 招标文件的法定骨架（缺一章，投标人就没法按文件应答）
TENDER_PARTS = [
    ('招标公告', ('招标公告', '投标邀请书', '采购公告')),
    ('投标人须知', ('投标人须知',)),
    ('评标办法', ('评标办法', '评标标准', '评审办法')),
    ('合同条款', ('合同条款', '合同主要条款', '合同格式')),
    ('技术规范书', ('技术规范', '供货要求', '技术规格', '采购需求')),
    ('投标文件格式', ('投标文件格式', '投标文件组成', '响应文件格式')),
]


def _tender_structure_check(path: str, facts: dict, problems: list) -> None:
    """招标文件少了哪一章：这几章缺一章，供应商就不知道按什么投、按什么评。"""
    try:
        from docx import Document
        doc = Document(path)
    except Exception:  # noqa: BLE001
        return
    heads = '\n'.join(p.text.strip() for p in doc.paragraphs if p.text.strip())
    facts['chapters_present'] = [name for name, keys in TENDER_PARTS
                                 if any(k in heads for k in keys)]
    missing = [name for name, keys in TENDER_PARTS
               if not any(k in heads for k in keys)]
    if missing:
        problems.append({'level': 'high' if len(missing) > 1 else 'warn',
                         'text': '招标文件缺章节：' + '、'.join(missing) +
                                 '（这' + ('几' if len(missing) > 1 else '一') +
                                 '章缺了，投标人无法按统一口径应答）'})


def verify(c: dict, path: str) -> dict:
    """校验一份产物是否满足契约。返回 {ok, problems, facts, quality}。"""
    kind = c.get('kind')
    problems: list[dict] = []
    facts: dict = {}
    quality: dict = {}

    if not path or not os.path.isfile(path):
        return {'ok': False, 'problems': [
            {'level': 'blocker', 'text': '没有生成文件'}], 'facts': {}, 'quality': {}}

    ok, why = _ooxml_ok(path, kind)
    if not ok:
        return {'ok': False, 'problems': [
            {'level': 'blocker', 'text': why}], 'facts': {'bytes': os.path.getsize(path)},
            'quality': {}}

    try:
        if kind == 'docx':
            f = _docx_facts(path)
            facts = {k: f[k] for k in ('chars', 'tables', 'headings', 'paragraphs')}
            if f['chars'] < max(150, int((c.get('min_chars') or 0) * 0.25)):
                problems.append({'level': 'blocker',
                                 'text': f'正文只有 {f["chars"]} 字，内容没写完或没落到文件里'})
            elif c.get('min_chars') and f['chars'] < c['min_chars']:
                problems.append({'level': 'warn',
                                 'text': f'正文 {f["chars"]} 字，低于本类文种常见篇幅'
                                         f'（{c["min_chars"]} 字）'})
            if c.get('min_tables') and f['tables'] < c['min_tables']:
                problems.append({'level': 'warn',
                                 'text': f'只有 {f["tables"]} 张表，并列内容应做成表'
                                         f'（建议 ≥{c["min_tables"]}）'})
            if f['headings'] < 2 and f['chars'] > 1200:
                problems.append({'level': 'warn', 'text': '没有分章标题，长文必须分章'})
            try:
                from kb_core.tools.doc_check import check_document
                qc = check_document(
                    path, doc_type=c.get('doctype') or '',
                    verify_standards=os.environ.get('RAG_VERIFY_STANDARDS',
                                                    '1') not in ('0', 'false', 'no'))
                quality = {
                    'score': qc.get('score'),
                    'issues': len(qc.get('issues') or []),
                    'blocking': [i for i in (qc.get('issues') or [])
                                 if i.get('severity') in ('blocker', 'high')][:5],
                    'professional': qc.get('professional'),
                    'compliance': qc.get('compliance'),
                    'standards': qc.get('standards'),
                }
                if qc.get('score') is not None and qc['score'] < 80:
                    problems.append({'level': 'warn',
                                     'text': f'质检 {qc["score"]} 分（低于 80），'
                                             f'共 {len(qc.get("issues") or [])} 处问题'})
                comp = qc.get('compliance') or {}
                if comp.get('ok') is False and (comp.get('score') or 0) < 70:
                    gaps = '；'.join((comp.get('gaps') or [])[:2])
                    problems.append({'level': 'warn',
                                     'text': f'合规 {comp.get("score")} 分'
                                             + (f'（{gaps}）' if gaps else '')})
                st = qc.get('standards') or {}
                if st.get('problems'):
                    parts = '；'.join(f'{p.get("label") or p["code"]} {p["state"]}'
                                      for p in st['problems'][:3])
                    problems.append({'level': 'warn',
                                     'text': f'引用标准有问题：{parts}'})
                prof = qc.get('professional') or {}
                if prof.get('score') is not None and prof['score'] < 60:
                    gaps = '；'.join((prof.get('gaps') or [])[:3])
                    problems.append({'level': 'warn',
                                     'text': f'内行度 {prof["score"]} 分偏低'
                                             + (f'（{gaps}）' if gaps else '')})
                # 落款/成文日期/文号是占位符：这不是「内容还能改改」，是文件打开
                # 就见不得人（Q-51 / Q-55）。质检分再高也得在交付说明里点出来，
                # 否则用户收到一份印着「××公司设备管理部」的正式通知还以为成了。
                ph = [i for i in (qc.get('issues') or [])
                      if i.get('code') in ('signoff_placeholder', 'date_blank',
                                           'docno_placeholder')]
                if ph:
                    what = '、'.join(sorted({i.get('excerpt') or '' for i in ph})[:3])
                    problems.append({'level': 'warn',
                                     'text': f'落款/日期/文号还是占位符（{what}），'
                                             f'发出去会被人看见；配一次 profile_set 就永久生效'})
            except Exception as e:  # noqa: BLE001
                quality = {'error': f'{type(e).__name__}: {e}'}
            # 版式预检：渲染成 PDF 再量。python-docx 数不出页数，也看不出
            # 文字冲出页边、缺页码、表格把版面撑破——这些只有渲染后才知道。
            lay = _layout_check(path)
            if lay.get('problems'):
                problems.extend(lay['problems'])
            if lay.get('facts'):
                facts['pages'] = lay['facts'].get('pages')
                facts['pdf'] = lay.get('pdf') or ''
                quality['layout'] = {k: lay['facts'].get(k) for k in
                                     ('pages', 'page_numbers', 'empty_pages',
                                      'fonts_used')}
                if c.get('doctype') == 'zhaobiao':
                    _tender_structure_check(path, facts, problems)
        elif kind == 'xlsx':
            facts = _xlsx_facts(path)
            if facts['sheets'] < 1 or facts['rows'] < 3:
                problems.append({'level': 'blocker',
                                 'text': f'表格只有 {facts["rows"]} 行有内容，等于空表'})
            elif facts['fill_rate'] < 0.6:
                problems.append({'level': 'warn',
                                 'text': f'表格空格太多（填充率 {facts["fill_rate"]:.0%}），'
                                         f'列一多就有整列空着，读者不知道填什么'})
        elif kind == 'pptx':
            facts = _pptx_facts(path)
            if facts['slides'] < 3:
                problems.append({'level': 'blocker',
                                 'text': f'只有 {facts["slides"]} 页，不成套'})
        elif kind == 'pdf':
            facts = {'bytes': os.path.getsize(path)}
    except Exception as e:  # noqa: BLE001
        problems.append({'level': 'blocker', 'text': f'读取产物失败：{type(e).__name__}: {e}'})

    blocking = [p for p in problems if p['level'] == 'blocker']
    return {'ok': not blocking, 'problems': problems, 'facts': facts,
            'quality': quality}


# --- Markdown 兜底成型 -----------------------------------------------------
# 模型把成稿写在对话框里时，这些解析器负责把它变成真文件。
# 宁可排版朴素，也不能让用户拿到一段贴不进 Word 的文本。

_TABLE_SEP = re.compile(r'^\s*\|?[\s:|-]+\|[\s:|-]*$')


def _clean_inline(s: str) -> str:
    s = re.sub(r'\*\*(.+?)\*\*', r'\1', s)
    s = re.sub(r'(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)', r'\1', s)
    s = re.sub(r'`([^`]+)`', r'\1', s)
    s = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', s)
    s = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', s)
    return s.strip()


def _split_row(line: str) -> list[str]:
    s = line.strip().strip('|')
    return [_clean_inline(x) for x in s.split('|')]


def parse_markdown(text: str) -> dict:
    """把模型输出的 Markdown 拆成 {blocks, title}。blocks 元素：
    {'type':'h','level':1-4,'text':...} / {'type':'p','text':...} /
    {'type':'li','text':...} / {'type':'table','columns':[],'rows':[[]]}
    """
    lines = (text or '').replace('\r\n', '\n').split('\n')
    blocks: list[dict] = []
    buf: list[str] = []
    in_code = False
    i = 0

    def flush():
        if buf:
            joined = ''.join(x.strip() for x in buf).strip()
            if joined:
                blocks.append({'type': 'p', 'text': _clean_inline(joined)})
            buf.clear()

    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if s.startswith('```'):
            flush()
            in_code = not in_code
            i += 1
            continue
        if in_code:
            i += 1
            continue
        if not s:
            flush()
            i += 1
            continue
        # 表格：连续的 | 行，第二行是分隔行
        if s.startswith('|') and s.count('|') >= 2:
            j = i
            rows = []
            while j < len(lines) and lines[j].strip().startswith('|'):
                rows.append(lines[j])
                j += 1
            if len(rows) >= 2 and _TABLE_SEP.match(rows[1]):
                flush()
                cols = _split_row(rows[0])
                body = [_split_row(r) for r in rows[2:] if r.strip().strip('|')]
                body = [r for r in body if any(x for x in r)]
                if cols and body:
                    blocks.append({'type': 'table', 'columns': cols, 'rows': body})
                i = j
                continue
        m = re.match(r'^(#{1,6})\s*(.+)$', s)
        if m:
            flush()
            blocks.append({'type': 'h', 'level': min(len(m.group(1)), 4),
                           'text': _clean_inline(m.group(2))})
            i += 1
            continue
        m = re.match(r'^([-*+]|\d+[.、)])\s+(.+)$', s)
        if m:
            flush()
            blocks.append({'type': 'li', 'text': _clean_inline(m.group(2))})
            i += 1
            continue
        if re.match(r'^(---+|\*\*\*+|___+)$', s):     # 分隔线
            flush()
            i += 1
            continue
        st = re.sub(r'^>\s*', '', s)
        buf.append(st)
        if len(''.join(buf)) >= 120 and re.search(r'[。！？；：”』）]$', st):
            flush()
        i += 1
    flush()

    title = ''
    for b in blocks:
        if b['type'] == 'h':
            title = b['text'].strip('《》 ')
            break
    if not title:
        for b in blocks:
            if b['type'] == 'p':
                title = b['text'][:30]
                break
    return {'blocks': blocks, 'title': title}


def blocks_to_sections(blocks: list[dict]) -> list[dict]:
    """把解析结果按标题聚成 doc_write 要的 sections 结构。"""
    sections: list[dict] = []
    cur = {'heading': '', 'level': 1, 'paragraphs': [], 'bullets': [],
           'tables': []}

    def close():
        if cur['heading'] or cur['paragraphs'] or cur['bullets'] or cur['tables']:
            sections.append(dict(cur, paragraphs=list(cur['paragraphs']),
                                 bullets=list(cur['bullets']),
                                 tables=list(cur['tables'])))
        cur.update(heading='', level=1, paragraphs=[], bullets=[], tables=[])

    for b in blocks:
        if b['type'] == 'h':
            close()
            cur['heading'] = b['text']
            cur['level'] = max(1, min(int(b['level']), 3))
        elif b['type'] == 'p':
            cur['paragraphs'].append(b['text'])
        elif b['type'] == 'li':
            cur['bullets'].append(b['text'])
        elif b['type'] == 'table' and b.get('columns') and b.get('rows'):
            cur['tables'].append({'columns': b['columns'], 'rows': b['rows'],
                                  'caption': ''})
    close()

    # 一章最多放一张表（doc_write 的 section 结构里 table 是单数），
    # 多出来的表拆成独立小节，别丢。
    out = []
    for sec in sections:
        tables = sec.pop('tables', [])
        if not tables:
            out.append(sec)
            continue
        first = dict(sec, table=tables[0])
        out.append(first)
        for t in tables[1:]:
            out.append({'heading': f'{sec["heading"]}（续）' if sec['heading'] else '',
                        'level': sec['level'], 'paragraphs': [], 'bullets': [],
                        'table': t})
    return out


def _safe_name(s: str) -> str:
    s = re.sub(r'[\\/:*?"<>|\n\r\t]+', '', (s or '').strip())
    return s.strip(' .')[:60]


def materialize_docx(answer_text: str, title_hint: str = '',
                      doctype: str = '') -> str:
    """把对话正文就地做成一份合规 docx。失败返回空串。"""
    parsed = parse_markdown(answer_text)
    sections = blocks_to_sections(parsed['blocks'])
    if not sections:
        return ''
    # 一句「好的，我马上为您生成」也能解析出一个段落，但不能做成文件——
    # 兜底成型只救「正文已经写出来了、只是没落盘」的情况，不救空承诺。
    body_len = sum(len(re.sub(r'\s', '', b.get('text') or ''))
                   for b in parsed['blocks'])
    n_head = sum(1 for b in parsed['blocks'] if b['type'] == 'h')
    n_tab = sum(1 for b in parsed['blocks'] if b['type'] == 'table')
    if body_len < 160 or (n_head < 2 and n_tab == 0):
        return ''
    title = parsed['title'] or title_hint or '文稿'
    title = re.sub(r'^[#\s]*', '', title).strip('《》 ') or '文稿'
    from kb_core.tools.doc_write import build_document, save_document
    style = 'gongwen' if doctype == 'gongwen' else 'default'
    builder, _n = build_document(title, sections, subtitle='', author='',
                                 date_text='', style=style, toc=len(sections) >= 3,
                                 cover=len(sections) >= 3)
    return save_document(builder, title)


def materialize_xlsx(answer_text: str, title_hint: str = '') -> str:
    parsed = parse_markdown(answer_text)
    tables = [b for b in parsed['blocks'] if b['type'] == 'table']
    sheets = []
    if tables:
        for k, t in enumerate(tables[:8], 1):
            sheets.append({'name': f'表{k}', 'title': title_hint or '表格',
                           'columns': t['columns'], 'rows': t['rows']})
    else:
        items = [b['text'] for b in parsed['blocks'] if b['type'] in ('p', 'li')]
        if len(items) < 2:
            return ''
        sheets = [{'name': '清单', 'title': title_hint or '清单',
                   'columns': ['序号', '内容'],
                   'rows': [[k, x] for k, x in enumerate(items, 1)]}]
    from kb_core.tools.xlsx_write import _safe, build_workbook
    wb, _ns, _nr = build_workbook(sheets)
    os.makedirs(EXPORT_DIR, exist_ok=True)
    name = _safe(title_hint or parsed['title'] or '表格')
    out = os.path.join(EXPORT_DIR, f'{name}_{time.strftime("%Y%m%d_%H%M%S")}.xlsx')
    wb.save(out)
    return out


def materialize_pptx(answer_text: str, title_hint: str = '') -> str:
    parsed = parse_markdown(answer_text)
    blocks = parsed['blocks']
    slides = []
    cur = None
    for b in blocks:
        if b['type'] == 'h' and b['level'] <= 2:
            cur = {'title': b['text'], 'bullets': []}
            slides.append(cur)
        elif b['type'] in ('li', 'p'):
            if cur is None:
                cur = {'title': '要点', 'bullets': []}
                slides.append(cur)
            if len(cur['bullets']) < 6:
                cur['bullets'].append(b['text'][:120])
    slides = [s for s in slides if s['bullets']]
    if len(slides) < 2:
        return ''
    from kb_core.tools.ppt_write import Deck, _safe
    deck = Deck()
    deck.footer_text = (parsed['title'] or title_hint or '汇报')[:40]
    deck.cover(parsed['title'] or title_hint or '汇报')
    for s in slides:
        deck.content(s['title'], s['bullets'])
    os.makedirs(EXPORT_DIR, exist_ok=True)
    name = _safe(title_hint or parsed['title'] or '汇报')
    out = os.path.join(EXPORT_DIR, f'{name}_{time.strftime("%Y%m%d_%H%M%S")}.pptx')
    deck.save(out)
    return out


def materialize(c: dict, answer_text: str) -> str:
    """按契约把正文就地成型。返回文件路径（失败为空串）。"""
    kind = c.get('kind')
    hint = c.get('title_hint') or ''
    try:
        if kind in ('docx', 'pdf'):
            return materialize_docx(answer_text, hint, c.get('doctype') or '')
        if kind == 'xlsx':
            return materialize_xlsx(answer_text, hint)
        if kind == 'pptx':
            return materialize_pptx(answer_text, hint)
    except Exception as e:  # noqa: BLE001 兜底成型不能把整轮对话打挂
        print(f'[delivery] 兜底成型失败：{type(e).__name__}: {e}')
    return ''


# --- 收尾验收 -------------------------------------------------------------

# 改稿时 doc_revise 会同时产出「改稿」和「对比稿」。对比稿是给人看改了什么用的
# 附表，不是交付物——2026-12-06 实测：模型用 doc_revise 修完一份 4000 字细则，
# 收尾时把**对比稿**当成交付物发给了用户，质检对着那张两段的对比表打 88 分、
# 还报「没有分章标题」，用户拿到手的是"改了什么"，不是"改成了什么"。
_BYPRODUCT_MARKS = ('对比稿', '差异稿', '修订对照', '对照表')


def is_byproduct(path: str) -> bool:
    name = os.path.basename(str(path or ''))
    return any(k in name for k in _BYPRODUCT_MARKS)


def pick_file(files, kind: str) -> str:
    """挑这一轮的**主交付物**：同扩展名里优先非附表，再按时间取最新。"""
    ext = KIND_EXT.get(kind, '')
    cands = [f for f in (files or []) if str(f).lower().endswith(ext) and os.path.isfile(f)]
    if not cands:
        return ''
    return max(cands, key=lambda p: (not is_byproduct(p), os.path.getmtime(p)))


def enforce(c: dict, files, answer_text: str = '', *, autofix: bool = True) -> dict:
    """收尾验收。返回：
    {kind, path, ok, materialized, problems[], note, quality, facts}
    """
    kind = c.get('kind')
    if kind == 'chat':
        return {'kind': 'chat', 'path': '', 'ok': True, 'materialized': False,
                'problems': [], 'note': '', 'quality': {}, 'facts': {}}

    path = pick_file(files, kind)
    materialized = False
    source_note = ''
    if not path:
        path = materialize(c, answer_text)
        if path:
            materialized = True
            source_note = '（正文原先只在对话里，已自动落成文件）'

    if not path:
        return {'kind': kind, 'path': '', 'ok': False, 'materialized': False,
                'problems': [{'level': 'blocker', 'text': '本轮没有产出文件，'
                                                          '模型也没有给出可成型的内容'}],
                'note': f'这轮没生成文件。要的是{KIND_NAME[kind]}，请再让我写一次，'
                        f'或告诉我具体标题和要点。',
                'quality': {}, 'facts': {}}

    # docx 能机器修的（标点/空格/错字/全角数字）当场修掉，别把脏稿交出去
    if autofix and kind == 'docx':
        try:
            from kb_core.tools.doc_check import check_document
            check_document(path, doc_type=c.get('doctype') or '', fix=True,
                           out_path=path)
        except Exception as e:  # noqa: BLE001
            print(f'[delivery] 自动修复失败：{type(e).__name__}: {e}')

    v = verify(c, path)
    note = _verdict_note(c, path, v, materialized, source_note)
    return {'kind': kind, 'path': path, 'ok': v['ok'],
            'materialized': materialized, 'problems': v['problems'],
            'note': note, 'quality': v['quality'], 'facts': v['facts']}


def _verdict_note(c: dict, path: str, v: dict, materialized: bool,
                  source_note: str) -> str:
    name = os.path.basename(path)
    facts = v.get('facts') or {}
    q = v.get('quality') or {}
    lines = ['', '---', '**交付**：' + name + source_note]
    bits = []
    if facts.get('chars'):
        bits.append(f'正文 {facts["chars"]} 字')
    if facts.get('headings'):
        bits.append(f'{facts["headings"]} 个标题')
    if facts.get('tables'):
        bits.append(f'{facts["tables"]} 张表')
    if facts.get('sheets'):
        bits.append(f'{facts["sheets"]} 个工作表、{facts["rows"]} 行')
    if facts.get('slides'):
        bits.append(f'{facts["slides"]} 页')
    if q.get('score') is not None:
        bits.append(f'质检 {q["score"]} 分')
    prof = q.get('professional') or {}
    if prof.get('score') is not None:
        bits.append(f'内行度 {prof["score"]}')
    comp = q.get('compliance') or {}
    if comp.get('score') is not None:
        bits.append(f'合规 {comp["score"]}')
    st = q.get('standards') or {}
    if st.get('verified') and st.get('total'):
        bad = len(st.get('problems') or [])
        bits.append(f'标准 {st["checked"]}/{st["total"]} 个' +
                    (f'（{bad} 个过期/查无）' if bad else '均为现行'))
    if bits:
        lines.append('；'.join(bits))

    blocking = [p for p in v.get('problems') or [] if p['level'] == 'blocker']
    warns = [p for p in v.get('problems') or [] if p['level'] == 'warn']
    if blocking:
        lines.append('**没能通过交付校验**：' + '；'.join(p['text'] for p in blocking))
    elif warns:
        lines.append('需要你看一眼：' + '；'.join(p['text'] for p in warns))
    if q.get('blocking'):
        for it in q['blocking'][:3]:
            lines.append(f'- [{it.get("severity")}] {it.get("detail")}')
    lines.append(f'文件路径：{path}')
    return '\n'.join(lines)
