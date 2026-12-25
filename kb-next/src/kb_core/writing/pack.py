# 由 scripts/extract_kb_core.py 从 rag-stack/writing_v2/pack.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""writing_v2.pack — 步骤6：最终输出打包（4 件交付物）。

用户要的是「能直接拿去用」的一包东西，不是一段聊天文字：
  ① 定稿文稿（docx，走仓库既有排版 kit）
  ② 合规差异核查表（xlsx，五列固定）
  ③ 待人工确认疑点清单（md）
  ④ 本次素材索引清单（md，区分内部/行业标准/学术文献）

文件落在 exports/writing_v2/<run_id>/ 下，路径写进运行记录，前端直接给下载链接。
"""
from __future__ import annotations

import copy
import json
import os
import re
import time
import uuid

from kb_core import config

RUN_ROOT = os.path.join(config.KB_DATA_ROOT, 'writing_v2', 'runs')
OUT_ROOT = os.path.join(config.KB_OUTPUT_ROOT, 'writing_v2')
FIELDS = ['原文片段', '规范原文', '不符合点', '修改建议', '来源库']

# 正式公文走 gongwen 版式；其它文种继续用通用版式。
_GONGWEN_STYLE_GENRES = {'通知', '通报', '请示', '批复', '函', '意见', '会议纪要',
                         '纪要', '决议', '决定', '公告', '通告', '议案', '报告'}
_PROMO_STYLE_GENRES = {'对外介绍', '宣传介绍', '产品介绍', '企业介绍', '单位介绍'}
_GENERIC_GENRES = {'', '其他', '文稿', '通用', '未知', '未定'}
_DATE_LINE_RE = re.compile(r'^\d{4}年\d{1,2}月\d{1,2}日$')
_RECIPIENT_MARKERS = ('各', '单位', '部门', '公司', '局', '委', '办', '中心', '学校',
                      '学院', '集团', '处', '科', '室', '政府', '党委', '党支部', '总支', '所')


def _doc_style(spec: dict) -> str:
    explicit = str((spec or {}).get('doc_style') or '').strip()
    if explicit:
        return explicit
    genre = str((spec or {}).get('genre') or '').strip()
    if genre in _PROMO_STYLE_GENRES:
        return 'promo'
    return 'gongwen' if genre in _GONGWEN_STYLE_GENRES else 'default'


def _looks_like_title(text: str, genre: str) -> bool:
    s = str(text or '').strip().strip('《》 ')
    if not (4 <= len(s) <= 80):
        return False
    if s.endswith(('：', ':', '。', '；', ';', '！', '!', '？', '?')):
        return False
    if re.match(r'^(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）|\d+[.、])', s):
        return False
    if '关于' not in s:
        return False
    g = str(genre or '').strip()
    return not g or g in _GENERIC_GENRES or g in s


def _reconcile_title(title: str, sections: list, genre: str) -> tuple[str, list]:
    """以正文首行里的正式标题为准，并从正文里去掉重复的标题行。"""
    title = str(title or '').strip()
    for sec in sections or []:
        if sec.get('heading'):
            break
        paras = list(sec.get('paragraphs') or [])
        idx = next((i for i, p in enumerate(paras) if str(p or '').strip()), None)
        if idx is None:
            continue
        raw = str(paras[idx]).strip()
        cand = raw.strip('《》 ')
        if not cand:
            break
        if not (cand == title or (title and (cand.endswith(title) or title.endswith(cand)))
                or _looks_like_title(cand, genre)):
            break
        # 谁包含谁就留更完整的那个：正文的“机关+关于……的通知”优先，
        # 任务原话里的“关于……的通知”不覆盖它。
        if title and (title == cand or title.endswith(cand)) and not cand.endswith(title):
            new_title = title
        else:
            new_title = cand
        paras.pop(idx)
        sec['paragraphs'] = paras
        return (new_title or title or '文稿'), sections
    return title, sections


def _take_recipient(sections: list) -> tuple[str, list]:
    """取标题后首行末尾带冒号的主送机关（“各生产单位：”），顶格排。"""
    for sec in sections or []:
        if sec.get('heading'):
            break
        paras = list(sec.get('paragraphs') or [])
        idx = next((i for i, p in enumerate(paras) if str(p or '').strip()), None)
        if idx is None:
            continue
        cand = str(paras[idx]).strip()
        if not (cand.endswith(('：', ':')) and 2 <= len(cand) <= 30):
            return '', sections
        if any(x in cand for x in ('如下', '现将', '特此', '通知如下')):
            return '', sections
        if '，' in cand or ',' in cand or not any(x in cand for x in _RECIPIENT_MARKERS):
            return '', sections
        paras.pop(idx)
        sec['paragraphs'] = paras
        return cand, sections
    return '', sections


def _take_signoff(sections: list) -> tuple[str, str, list]:
    """取文末“落款单位 + 成文日期”两行，改由版式右对齐，避免正文缩进。"""
    tail = []
    for si, sec in enumerate(sections or []):
        for pi, para in enumerate(sec.get('paragraphs') or []):
            txt = str(para or '').strip()
            if txt:
                tail.append((si, pi, txt))
    if len(tail) < 2:
        return '', '', sections
    (si_date, pi_date, date_text), (si_unit, pi_unit, unit) = tail[-1], tail[-2]
    if not _DATE_LINE_RE.match(date_text):
        return '', '', sections
    if not (2 <= len(unit) <= 40):
        return '', '', sections
    if any(x in unit for x in ('。', '；', ';', '，', ',', '：', ':', '！', '!', '？', '?')):
        return '', '', sections
    for si, pi in sorted(((si_date, pi_date), (si_unit, pi_unit)), reverse=True):
        paras = list(sections[si].get('paragraphs') or [])
        paras.pop(pi)
        sections[si]['paragraphs'] = paras
    return unit, date_text, sections


def _safe(name: str, fallback: str = '文稿') -> str:
    # Windows/macOS 都不接受的文件名字符；全角冒号等也不能进入文件名，
    # 否则下载文件名会带非法字符，旧版路径提取正则也会被冒号截断。
    s = re.sub(r'[\\/:*?"<>|\s：？＊＂＜＞｜／＼\x00-\x1f]+', '_', (name or '').strip())
    return (s[:40] or fallback)


# 公文文种：标题里「关于……的通报/通知」的「的」是规范用法，不能删；
# 方案/报告这类工作文稿删掉「的」更像标题。两套规矩分开。
_GW_GENRES = {'通知', '请示', '批复', '函', '意见', '会议纪要', '纪要', '决议', '决定',
              '公告', '通告', '议案', '报告', '审查意见', '立项建议书', '审查报告'}
_SKIP_GENRE = {'', '其他', '文稿', '通用', '未知', '未定'}
_END_WORDS = ('通知', '请示', '批复', '函', '意见', '纪要', '决议', '决定', '公告', '通告',
              '议案', '报告', '方案', '建议书', '说明', '总结', '计划', '大纲', '开篇', '开头',
              '要点', '清单', '台账')

_FILL = (r'(?:嗯|啊|呃|哎|哦|那个|这个|就是|好吧|好|行|可以|ok|OK|那么|那|然后|接着|'
         r'接下来|另外|此外|同时|并且|并|以及|还有|再|顺便|现在|先|就|要|需要|得|'
         r'请你|请|麻烦你|麻烦|你|您)')
_VERB = (r'(?:帮我|帮我们|帮|给我|帮忙)?(?:生成|撰写|起草|编写|写|做|出|拟|整理|汇总|'
         r'搞|弄|制作|输出|形成|升级改造|改造|优化|改进)')
_QUAN = r'(?:一[份个篇段套张]|个|份|篇|段|套)'
_BASIS_HEAD = (r'(?:请?你?|麻烦你?)?(?:现在)?(?:要)?(?:根据|按照|依据|基于|结合|参考|'
               r'综合|用|拿|从)')
_BASIS_WORDS = r'对话|记录|聊天|通话|素材|材料|资料|文件|文档|知识库|Wiki|库'
# 光秃秃的素材名（「聊天记录」「素材」）不是标题
_MAT_WORDS = {'聊天记录', '对话记录', '通话记录', '记录', '素材', '材料', '资料',
              '文档', '文件', '内容', '聊天'}


def _clean_ask(t: str) -> str:
    """剥掉「好，那你现在帮我写一份」这类引子，只留正文主体。"""
    for _ in range(8):
        before = t
        t = re.sub(r'^[\s，,、。；;：:？！?]+', '', t)
        t = re.sub(r'^' + _FILL + r'[\s，,、]*', '', t)
        t = re.sub(r'^' + _VERB + r'[\s]*', '', t)
        t = re.sub(r'^' + _QUAN + r'[\s]*', '', t)
        if t == before:
            break
    t = re.sub(r'(这个|那个)', '', t)
    t = re.sub(r'^(怎么|如何|怎样|怎么样|能否|能不能|可不可以|是否)', '', t)
    t = re.sub(r'[，,。；;、\s：:！!？?]+$', '', t)
    t = re.sub(r'^(吧|吧，|的话)', '', t)
    return t.strip()


def _clean_title_text(text: str) -> str:
    t = str(text or '').strip().strip('《》「」『』“”"\' ')
    t = re.sub(r'^(?:标题|题目)[：:]\s*', '', t)
    t = t.rstrip('。；;，,：: ')
    return t[:80]


def _plan_title(prep: dict | None) -> str:
    """已确认写作方案里的正式标题；没有就返回空串，交给正文首行/任务原话兜底。"""
    if not isinstance(prep, dict):
        return ''
    plan = prep.get('plan')
    if not isinstance(plan, dict):
        return ''
    return _clean_title_text(plan.get('title') or '')


def _title_of(spec: dict, prep: dict | None = None) -> str:
    """从任务原话里取出一个像标题的短语，别把聊天口语当文稿标题。

    有已确认方案时优先用方案里的正式标题（prep['plan']['title']）；
    只有没有方案时才从任务原话推导，且不再把「发给…」「报送…」等要求从句拼进来。

    语音输入的请求几乎都是「引子 + 依据从句 + 请求动词 + 主体」：
      「好，那你现在根据我和豆包的近几天的通话记录。聊天记录，帮我生成一个知识中枢的升级改造方案。」
      「请你根据我和豆包近几天的对话，以及他提的一些建议以及我的一些想法，然后生成一个智能中枢。升级的一个方案。」
    期望标题是「知识中枢升级改造方案」「智能中枢升级方案」。

    2026-12-08 实测两次翻车（都是把口语整句印上 Word 首页）：
      ① 只按标点切段时，「以及他提的一些建议…」开头不是引子词，整句被当标题；
      ② 「你用这个豆包…」以「你」开头，引子词表里没有，标题 = 原话 45 字。
    所以改成：先按标点 + 连接词（以及/然后/同时…）切细，再逐句判定这一句是
    「依据从句 / 素材名 / 要求从句」还是一句「真正要的东西」，从第一句真正要的
    开始往后拼，遇到要求从句就停；最后剥引子、去指示代词、按文种决定留不留「的」。
    """
    plan_title = _plan_title(prep)
    if plan_title:
        return plan_title
    raw = (spec.get('task_text') or '').strip()
    genre = (spec.get('genre') or '').strip()
    if not raw:
        return genre or '文稿'

    # 1) 切细：标点 + 连接词都当分隔
    parts = re.split(r'[。；;，,、\n？?！!]+|(?=以及|然后|接着|另外|此外|同时)', raw)
    segs = [p.strip() for p in parts if p and p.strip()]

    def _is_basis(c: str) -> bool:
        """依据从句：「根据/综合…对话/记录/素材」；或「他提的一些建议」这类指代内容。"""
        if re.search(r'(我|他|她|咱)(提|说|讲|给|写|发)?的?(一些)?的?'
                     r'(建议|想法|意见|看法|思路|要求)', c):
            return True
        return bool(re.match(r'^' + _BASIS_HEAD, c)) and bool(re.search(_BASIS_WORDS, c))

    def _is_demand(c: str) -> bool:
        """要求/约束从句：「重点核查…」「务必…」「并…」，不进标题。"""
        return bool(re.match(r'^(重点|主要|特别|尤其|务必|一定|请|要|需要|并将|并|同时|'
                             r'另外|以及|还有|即|具体|其余|其他|其余的都|'
                             # 「包括运行控制和经济运行」是在说内容范围，不是标题本身
                             r'包括|涵盖|分为|'
                             # 标题后的补充要求：发给各生产单位、报送名单、抄送…
                             r'发给|发至|发送给|报给|报送|抄送)', c))

    def _is_question(c: str) -> bool:
        return c.endswith(('吗', '呢', '吧')) or bool(
            re.match(r'^(你|您)?(能|可以|会不会|是否)', c))

    # 2) 找「真正要的东西」：跳过引子、依据从句、光杆素材名、强调句
    keep: list[str] = []
    started = False
    for seg in segs:
        c = _clean_ask(seg)      # 先剥掉「那/你现在/帮我/一份」再判性质
        if not c:
            continue
        if not started:
            if _is_basis(c) or c in _MAT_WORDS:
                continue
            if re.fullmatch(_FILL, c) or len(re.sub(r'[^\u4e00-\u9fa5A-Za-z0-9]', '', c)) <= 2:
                continue
            if re.match(r'^(尤其|特别是|主要是|就是|只是|只|单)', c) and len(c) <= 14:
                continue
            started = True
        else:
            if _is_demand(c) or _is_basis(c) or _is_question(c) or c in _MAT_WORDS:
                break
        keep.append(c)
    t = ''.join(keep) if keep else raw

    t = _clean_ask(t)
    # 「以华东公司名义写一份冬季安全生产培训通知」：名义/引子不是标题的一部分
    t = re.sub(r'^以[^，,。；;：:]{1,20}?名义', '', t)
    t = _clean_ask(t)
    # 「你生成一个我看一看效果怎么样」这类尾巴不是标题（2026-12-08 实测：
    # 文件名叫《新能源运行管理方案包括运行控制和经济运行我看一看效果怎么样》）
    t = re.sub(r'(我看一看|我看看|我看下|看看效果|效果怎么样|效果如何|'
               r'行不行|好不好|你看一下).*$', '', t)
    # 3) 「关于」：公文文种保留（关于…的通知），工作文稿去掉（…方案）
    if t.startswith('关于') and genre not in _GW_GENRES:
        t = _clean_ask(t[2:])
    # 4) 「的」：公文规范用法保留，工作文稿删掉更像标题
    if genre not in _GW_GENRES and not t.startswith('关于'):
        t = t.replace('的', '')
    t = re.sub(r'一[份个篇段套]', '', t)   # 「提升的一个方案」→「提升方案」
    if t.startswith('我') and len(t) > 8:
        t = t[1:]
    if len(t) < 4:
        return genre or '文稿'
    t = t[:40]
    # 5) 补文种：只补一次，且不在「其他/文稿」这种通用体裁上乱贴
    if (genre and genre not in _SKIP_GENRE and genre not in t
            and len(t) < 24 and not t.endswith(_END_WORDS)):
        t = t + genre
    return t


_DOC_NUMBER_RE = re.compile(
    r'[〔\[【(（]\s*(?:19|20)\d{2}\s*[〕\]】)）]'
)


def _norm_title_key(text: str) -> str:
    """标题/任务原话比较用的宽松键：去掉空白和常见标点。"""
    return re.sub(r'[\s《》「」『』“”"\'、，,。.；;：:！!？?（）()\[\]【】—\-_/\\]+',
                  '', str(text or ''))


def _is_doc_number_line(text: str) -> bool:
    """发文字号占位行：〔2026〕 号、华东公司〔2026〕12号 等。"""
    s = str(text or '').strip()
    if not s or len(s) > 40 or not _DOC_NUMBER_RE.search(s):
        return False
    return not re.search(r'[。；;，,！!？?]', s)


def _is_task_echo(text: str, task_key: str) -> bool:
    """正文开头把任务原话抄了一遍（S-412 旧样例）。"""
    key = _norm_title_key(text)
    if len(key) < 8 or not task_key:
        return False
    if key == task_key:
        return True
    # 旧模型有时会把长任务原话截断后再抄进首段；只认明确的前缀/等于关系。
    return len(key) >= 12 and (task_key.startswith(key) or key.startswith(task_key))


def _looks_like_body_title(text: str, fallback_title: str, genre: str) -> bool:
    """判断正文开头的一行是不是正式标题（不靠任务原话猜）。"""
    s = str(text or '').strip().strip('《》「」 ')
    if not (4 <= len(s) <= 80):
        return False
    if s.endswith(('：', ':', '。', '；', ';', '！', '!', '？', '?', '，', ',')):
        return False
    if re.match(r'^(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）|\d+[.、])', s):
        return False
    if _looks_like_title(s, genre):
        return True
    key = _norm_title_key(s)
    title_key = _norm_title_key(fallback_title)
    if title_key and key and (key == title_key or key.endswith(title_key)
                              or title_key.endswith(key)):
        return True
    g = str(genre or '').strip()
    if len(key) >= 8 and g and g not in _GENERIC_GENRES and s.endswith(g):
        return True
    return bool(len(key) >= 8 and s.endswith(_END_WORDS))


def _settle_title(spec: dict, sections: list, prep: dict | None) -> tuple[str, list]:
    """定标题，并清掉正文开头的任务原话、发文字号占位和重复标题。

    顺序：已确认方案标题 > 正文首个正式标题 > 任务原话推导。
    正文里出现过的标题行会被移走，由 doc_write 在版心首行统一排一次。
    """
    genre = str((spec or {}).get('genre') or '').strip()
    plan_title = _plan_title(prep)
    fallback = _title_of(spec, prep)
    task_key = _norm_title_key((spec or {}).get('task_text') or '')
    found = ''
    for sec in sections or []:
        if sec.get('heading'):
            break
        paras = list(sec.get('paragraphs') or [])
        i = 0
        while i < len(paras):
            raw = str(paras[i] or '').strip()
            if not raw:
                i += 1
                continue
            if _is_doc_number_line(raw) or _is_task_echo(raw, task_key):
                paras.pop(i)
                continue
            if _looks_like_body_title(raw, fallback, genre):
                if not found:
                    found = _clean_title_text(raw)
                paras.pop(i)
                continue
            break
        sec['paragraphs'] = paras
        break
    title = plan_title or found or fallback
    return (_clean_title_text(title) or '文稿'), sections


def _into(path: str, out_dir: str, want_name: str) -> str:
    """把生成器写到 exports/ 的文件挪进本次运行目录。

    doc_write/xlsx_write 内部的 _safe() 会把传进去的整个路径里的斜杠都换成下划线，
    于是文件跑到 exports/ 根下、名字变成一长串路径拼接（实测：
    「…writing_v2_.._exports_writing_v2_20261206__20261206_131821.xlsx」）。
    所以这里只传文件名，生成后再挪进 run 目录。
    """
    if not path or not os.path.exists(path):
        return path or ''
    target = os.path.join(out_dir, want_name + os.path.splitext(path)[1])
    if os.path.abspath(path) == os.path.abspath(target):
        return target
    try:
        import shutil
        os.makedirs(out_dir, exist_ok=True)
        tmp_target = f'{target}.tmp-{uuid.uuid4().hex[:12]}'
        try:
            # S-553：先复制到同目录唯一临时件，再原子替换目标，避免中途失败
            # 留下半成品或覆盖另一个任务的成品。
            shutil.copy2(path, tmp_target)
            os.replace(tmp_target, target)
            try:
                os.unlink(path)
            except OSError:
                pass
        except Exception:
            try:
                os.unlink(tmp_target)
            except OSError:
                pass
            raise
        return target
    except Exception:  # noqa: BLE001 挪不动就留在原地，至少不丢文件
        return path


def _output_path(result, suffix: str) -> str:
    """从写文件工具的中文摘要里取产物路径；文件名里允许有全角冒号等字符。"""
    text = str(result or '').strip()
    if not text:
        return ''
    if text.endswith(suffix) and os.path.isfile(text):
        return text
    first = text.splitlines()[0].strip()
    if first.startswith(('/', '~')) and first.endswith(suffix):
        return first
    # 已知返回格式：「已生成 Word 文档：/path/a：b.docx」；冒号不能作为路径终止符。
    m = re.search(r'[：:]\s*(.+?%s)\s*$' % re.escape(suffix), first)
    return m.group(1).strip() if m else ''


def _docx(spec, sections, title, out_dir, *, style='default',
          recipient='', author='', date_text='') -> str:
    try:
        from kb_core.tools.doc_write import doc_write
        export_name = f'{_safe(title)[:100]}_定稿_{uuid.uuid4().hex[:12]}.docx'
        out = doc_write(title=title, sections=sections or [{'heading': '',
                                                            'paragraphs': ['（无内容）']}],
                        author=author, date_text=date_text,
                        recipient=recipient, style=style, toc=False, cover=False,
                        filename=export_name)
        # doc_write 返回的是一段中文摘要（「已生成 Word 文档：/path/…docx」），
        # 不是路径本身——上个版本直接把它当路径返回，测试里 os.path.exists 直接挂。
        path = _output_path(out, '.docx')
        if path and os.path.exists(path):
            return _into(path, out_dir, _safe(title) + '_定稿')
        # 解析到了路径但文件不存在时返回真实路径，避免把整段中文摘要当路径报错。
        return path or (out if isinstance(out, str) else '')
    except Exception as e:  # noqa: BLE001 docx 失败不能让交付停摆
        from kb_core import rag_utils as ru
        ru.log.warning('定稿 docx 生成失败: %s', e)
        # 退到纯 md，保证内容不丢
        p = os.path.join(out_dir, _safe(title) + '_定稿.md')
        with open(p, 'w', encoding='utf-8') as f:
            f.write('# %s\n\n' % title)
            for s in sections or []:
                f.write('## %s\n\n' % (s.get('heading') or ''))
                for para in s.get('paragraphs') or []:
                    f.write(para + '\n\n')
        return p


def _format_audit(path: str, title: str = '', recipient: str = '',
                  author: str = '', date_text: str = '') -> dict:
    """生成后自动核对公文 DOCX 版式，避免“正文看着对、Word 排版不对”。"""
    if not path or not os.path.exists(path) or not path.endswith('.docx'):
        return {'pass': False, 'issues': ['未找到可检查的 Word 文件']}
    try:
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
        doc = Document(path)
    except Exception as exc:  # noqa: BLE001
        return {'pass': False, 'issues': ['打开 Word 失败：%s' % exc]}
    issues: list[str] = []
    sec = doc.sections[0] if doc.sections else None
    if sec:
        got = (sec.top_margin.cm, sec.bottom_margin.cm, sec.left_margin.cm, sec.right_margin.cm)
        want = (3.7, 3.5, 2.8, 2.6)
        for name, actual, expected in zip(('上', '下', '左', '右'), got, want):
            if abs(actual - expected) > 0.06:
                issues.append('%s边距 %.2fcm，应为 %.1fcm' % (name, actual, expected))
    paras = [p for p in doc.paragraphs if p.text.strip()]
    if not paras:
        issues.append('Word 正文为空')
    if title:
        hits = [p for p in paras if p.text.strip() == title]
        if not hits:
            issues.append('标题缺失或与交付记录不一致')
        elif len(hits) > 1:
            issues.append('标题在正文中出现 %d 次（重复）' % len(hits))
        if paras and paras[0].text.strip() != title:
            issues.append('标题不在正文首段')
    if title and paras:
        title_para = paras[0]
        if title_para.alignment != WD_ALIGN_PARAGRAPH.CENTER:
            issues.append('标题未居中')
        runs = [r for r in title_para.runs if str(r.text or '').strip()]
        if not runs:
            issues.append('标题没有文字段')
        else:
            r = runs[0]
            if r.font.name != '方正小标宋简体':
                issues.append('标题字体不是方正小标宋简体')
            if not r.font.size or abs(r.font.size.pt - 22) > 0.1:
                issues.append('标题不是 2 号（22pt）')
            if r.bold:
                issues.append('标题不应加粗')
    signoff = {x for x in (author, date_text) if x}
    for i, p in enumerate(paras):
        if i == 0:
            continue
        text = p.text.strip()
        runs = [r for r in p.runs if str(r.text or '').strip()]
        if not runs:
            continue
        font = runs[0].font.name
        size = runs[0].font.size.pt if runs[0].font.size else None
        if p.style.name.startswith('Heading'):
            if font != '黑体' or size is None or abs(size - 16) > 0.1:
                issues.append('章节标题字体/字号不符：%s' % text[:20])
            continue
        if recipient and text == recipient:
            indent = p.paragraph_format.first_line_indent
            if indent is not None and indent.pt > 0.05:
                issues.append('主送机关未顶格：%s' % text[:20])
            if p.alignment not in (WD_ALIGN_PARAGRAPH.LEFT, None):
                issues.append('主送机关未左对齐')
        elif text in signoff:
            if p.alignment != WD_ALIGN_PARAGRAPH.RIGHT:
                issues.append('落款/成文日期未右对齐：%s' % text[:20])
        else:
            indent = p.paragraph_format.first_line_indent
            if indent is not None and indent.pt > 0.05 and abs(indent.pt - 32) > 0.5:
                issues.append('正文首行缩进不是 2 字：%s' % text[:20])
            pf = p.paragraph_format
            if (pf.line_spacing_rule != WD_LINE_SPACING.EXACTLY
                    or pf.line_spacing is None
                    or abs(pf.line_spacing.pt - 28) > 0.5):
                issues.append('正文行距不是固定 28 磅：%s' % text[:20])
        if font != '仿宋_GB2312' or size is None or abs(size - 16) > 0.1:
            issues.append('正文字体/字号不符（应为仿宋_GB2312 三号）：%s' % text[:20])
    return {'pass': not issues, 'issues': issues}


def _xlsx(audit_result, out_dir) -> str:
    rows = [[i] + [r.get(k) or '' for k in FIELDS] + [r.get('严重程度') or '']
            for i, r in enumerate(audit_result.get('rows') or [], 1)]
    if not rows:
        rows = [['1', '（无差异）', '—', '未发现不符合项', '—', '—', '—']]
    try:
        from kb_core.tools.xlsx_write import xlsx_write
        export_name = f'合规差异核查表_{uuid.uuid4().hex[:12]}'
        out = xlsx_write([{'name': '合规差异核查表',
                           'columns': ['序号'] + FIELDS + ['严重程度'],
                           'rows': rows,
                         'title': '合规差异核查表（本次流水线自动生成）'}],
                         filename=export_name, force_text=True)
        path = _output_path(out, '.xlsx')
        return _into(path, out_dir, '合规差异核查表') if path else out
    except Exception as e:  # noqa: BLE001
        from kb_core import rag_utils as ru
        ru.log.warning('核查表 xlsx 生成失败: %s', e)
        p = os.path.join(out_dir, '合规差异核查表.csv')
        with open(p, 'w', encoding='utf-8-sig') as f:
            f.write(','.join(['序号'] + FIELDS + ['严重程度']) + '\n')
            for r in rows:
                f.write(','.join('"%s"' % str(x).replace('"', "'") for x in r) + '\n')
        return p


def _pending_md(spec, draft_res, audit_result, revise_res, materials, out_dir,
                format_audit=None, final_res=None) -> str:
    lines = ['# 待人工确认疑点清单', '',
             '- 任务：%s' % (spec.get('task_text') or ''),
             '- 类型：%s ｜ 体裁：%s' % (spec.get('task_type'), spec.get('genre')),
             '- 核查结论：%s 条差异，合规得分 %s' % (len(audit_result.get('rows') or []),
                                             audit_result.get('score')),
             # 两件事别混成一个数：核查表查的是「与规范不符」，
             # 下面列的是「正文里没有素材依据、已加标记的句子」。
             '- 无依据标记：%s 处（句后已标，需你判断留不留）'
             % len(draft_res.get('unsupported') or []), '']
    n = 0
    for u in draft_res.get('unsupported') or []:
        n += 1
        lines.append('%d. **无检索依据**：%s  \n   - 原因：%s' % (n, u.get('sentence', '')[:160],
                                                         u.get('reason', '')))
    for r in draft_res.get('gate_failed') or []:
        n += 1
        lines.append('%d. **起草门禁未过**：%s  \n   - 处理：已照常出稿，请在定稿里补足该项'
                     % (n, str(r)[:160]))
    for w in draft_res.get('gate_warns') or []:
        n += 1
        lines.append('%d. **起草门禁警告**：%s  \n   - 处理：已照常出稿，请在定稿里核对'
                     % (n, str(w)[:160]))
    for s in revise_res.get('skipped') or []:
        n += 1
        lines.append('%d. **核查表第 %s 条未能自动改**：%s  \n   - 原因：%s'
                     % (n, s.get('row'), (s.get('frag') or '')[:120], s.get('reason')))
    final_items = list((final_res or {}).get('items') or [])
    final_names: set[str] = set()
    for item in final_items:
        if not isinstance(item, dict):
            continue
        verdict = str(item.get('verdict') or '').strip().lower()
        severity = str(item.get('severity') or '').strip().lower()
        if verdict in ('pass', 'passed', '通过', '') and severity not in (
            'warn', 'warning', 'low', 'medium', '低', '中'
        ):
            continue
        name = str(item.get('name') or item.get('id') or '终审项')
        if name in final_names:
            continue
        final_names.add(name)
        n += 1
        lines.append(
            '%d. **终审待确认项**：%s（%s）  \n   - 说明：%s'
            % (n, name[:80], str(item.get('verdict') or 'warning')[:30],
               str(item.get('note') or '请人工核对')[:200])
        )
    for warn in (final_res or {}).get('warns') or []:
        if isinstance(warn, dict):
            name = str(warn.get('name') or '').strip()
            note = str(warn.get('note') or '').strip()
        else:
            name = str(warn).strip()
            note = ''
        if not name or name in final_names:
            continue
        final_names.add(name)
        n += 1
        lines.append(
            '%d. **终审警告**：%s%s'
            % (n, name[:120], ('  \n   - 说明：%s' % note[:200]) if note else '')
        )
    for row in audit_result.get('rows') or []:
        if not isinstance(row, dict):
            continue
        sev = str(row.get('严重程度') or row.get('severity') or '').strip()
        detail = str(row.get('不符合点') or row.get('问题') or row.get('problem') or '')
        fragment = str(row.get('原文片段') or row.get('原文') or row.get('loc') or '')
        fix = str(row.get('修改建议') or row.get('建议') or '')
        n += 1
        lines.append(
            '%d. **合规差异（%s）**：%s  \n   - 原文：%s  \n   - 建议：%s'
            % (n, sev or '需确认', detail[:200] or '请人工核对',
               fragment[:160] or '—', fix[:200] or '—')
        )
    if draft_res.get('missing_sections'):
        n += 1
        lines.append('%d. **漏写章节已补占位**：%s（内容待补）'
                     % (n, '、'.join(draft_res['missing_sections'])))
    if format_audit is not None:
        fmt_issues = list(format_audit.get('issues') or [])
        if fmt_issues:
            n += 1
            lines.append('%d. **公文版式自动校验未通过**（%d 项）'
                         % (n, len(fmt_issues)))
            for issue in fmt_issues[:12]:
                lines.append('   - %s' % issue)
        else:
            lines.append('- 公文版式自动校验：通过')
    if not n:
        lines.append('本轮未发现需要人工确认的疑点（仍建议通读一遍）。')
    p = os.path.join(out_dir, '待人工确认疑点清单.md')
    with open(p, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return p


def _materials_md(materials, route_res, out_dir, spec=None) -> str:
    groups = {'内部私有库': [], '行业标准库': [], '学术文献库': []}
    for m in materials:
        groups.setdefault(m.get('lib'), []).append(m)
    lines = ['# 本次素材索引清单', '',
             '- 启用/命中库：%s' % ('、'.join(route_res.get('libs_used') or ['无'])),
             '- 被关闭的库：%s' % ('、'.join(route_res.get('libs_disabled') or ['无']))]
    retrieval_errors = list(route_res.get('retrieval_errors') or [])
    if not retrieval_errors and route_res.get('retrieval_error'):
        retrieval_errors = [{
            'lib': '检索后端', 'query': '',
            'error': str(route_res.get('retrieval_error') or '')[:300],
        }]
    if retrieval_errors:
        lines.append(
            '- 检索异常：%d 条（后端检索失败，不等同于正常无命中）'
            % len(retrieval_errors)
        )
        for item in retrieval_errors[:10]:
            lines.append(
                '  - [%s] %s：%s'
                % (item.get('lib') or '检索后端', item.get('query') or '—',
                   item.get('error') or '未知错误')
            )
        if len(retrieval_errors) > 10:
            lines.append('  - 其余 %d 条见运行日志' % (len(retrieval_errors) - 10))
    # 用户指定了时间范围就把账算清楚：区间内几条、区间外补了几条、剔掉几条
    win = (spec or {}).get('time_window') or {}
    if win:
        lines.append('- 时间范围：%s' % (win.get('label') or ''))
        if win.get('mode') == 'conv':
            source = win.get('source') or '对话记录'
            if win.get('no_match') or (
                    not win.get('kept') and not win.get('topped_up')):
                lines.append('- 取料方式：只从「%s」按日期取，区间内共 %s 块 / %s 个文档；'
                             '区间内未取到可用素材'
                             % (source, win.get('available', 0), win.get('docs', 0)))
            elif win.get('topped_up') or win.get('fallback'):
                lines.append('- 取料方式：只从「%s」按日期取，区间内共 %s 块 / %s 个文档；'
                             '区间内取样 %s 条，区间外补料 %s 条'
                             '（已在模型提示和本清单标注「区间外」，不得当作时间窗内事实）'
                             % (source, win.get('available', 0), win.get('docs', 0),
                                win.get('kept', 0), win.get('topped_up', 0)))
            else:
                lines.append('- 取料方式：只从「%s」按日期取，区间内共 %s 块 / %s 个文档；'
                             '本次取样 %s 条进稿（均在时间窗内）'
                             % (source, win.get('available', 0), win.get('docs', 0),
                                win.get('kept', 0)))
            if win.get('submitted'):
                lines.append('- 另随任务提交待审原文 %s 条（不计入区间检索取样）'
                             % win.get('submitted'))
            for d in (win.get('days') or []):
                lines.append('- 命中：%s · %s 块%s'
                             % (d.get('date'), d.get('chunks'),
                                ('（%s–%s）' % (d.get('first'), d.get('last')))
                                if d.get('first') and d.get('last') and
                                d.get('first') != d.get('last') else ''))
            if win.get('no_match') or (
                    not win.get('kept') and not win.get('topped_up')):
                lines.append('- 注意：区间内没有可用记录；未用区间外材料顶替，请补料后重试或明确放宽时间范围')
            elif win.get('fallback'):
                lines.append('- 注意：该来源在区间内没有记录，已按显式补料设置使用最近日期 %s 条'
                             '（标「区间外」，仅作参考，不得当作时间窗内事实）'
                             % win.get('topped_up', 0))
        else:
            lines.append('- 区间内命中 %s 条；用户提交 %s 条；区间外补足 %s 条'
                         '（模型提示和本清单均标「区间外」）；剔除区间外 %s 条'
                         % (win.get('in_window', win.get('kept', 0)),
                            win.get('submitted', 0), win.get('topped_up', 0),
                            win.get('dropped', 0)))
            if win.get('undated_dropped'):
                lines.append('- 无日期 %s 条未使用（无法证明落在时间窗内）'
                             % win.get('undated_dropped'))
            if win.get('fallback'):
                lines.append('- 注意：指定区间内没有命中，已按显式补料设置使用区间外材料 %s 条'
                             '（仅作参考，不得当作时间窗内事实）' % win.get('topped_up', 0))
    lines.append('')
    for lib, items in groups.items():
        lines.append('## %s（%d 条）' % (lib, len(items)))
        if not items:
            lines.append('（本次未取到素材）')
            lines.append('')
            continue
        for i, m in enumerate(items, 1):
            flag = '  【区间外补料｜不得当作时间窗内事实】' if m.get('out_of_window') else ''
            lines.append('%d. 《%s》%s%s  \n   - 来源：%s%s  \n   - 摘要：%s'
                         % (i, m.get('title') or '（未命名）',
                            (' 标准号：%s' % m['std_no']) if m.get('std_no') else '',
                            flag,
                            m.get('source') or '（内部库）', m.get('anchor') or '',
                            (m.get('excerpt') or (m.get('text') or '')[:100]).replace('\n', ' ')))
        lines.append('')
    if route_res.get('conflicts'):
        lines += ['## 内部与外部口径冲突（已按内部为准）', '']
        for c in route_res['conflicts']:
            lines.append('- 标准号 %s：内部「%s」／外部「%s」'
                         % (c.get('std_no') or '—',
                            ((c.get('internal') or {}).get('text') or '')[:80],
                            (c.get('external') or {}).get('title') or ''))
    p = os.path.join(out_dir, '素材索引清单.md')
    with open(p, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return p


def pack(run_id: str, spec: dict, route_res: dict, draft_res: dict,
         audit_result: dict, revise_res: dict, out_dir: str | None = None,
         run_root: str | None = None, prep: dict | None = None,
         final_res: dict | None = None) -> dict:
    """步骤6。返回 4 个交付物路径 + 运行记录路径。"""
    materials = route_res.get('materials') or []
    out_dir = out_dir or os.path.join(OUT_ROOT, run_id)
    os.makedirs(out_dir, exist_ok=True)
    run_root = run_root or RUN_ROOT
    os.makedirs(run_root, exist_ok=True)
    sections = draft_res.get('sections') or []
    # 定稿用修订后的正文；章节结构按修订文本重新解析，保证一致
    if revise_res.get('text'):
        sections = draft_res.get('sections') or []
        from kb_core.writing.draft import _parse_sections
        sections = _parse_sections(revise_res['text'], list(spec.get('sections') or []))

    sections = copy.deepcopy(sections)
    style = _doc_style(spec)
    title, sections = _settle_title(spec, sections, prep)
    recipient, author, date_text = '', '', ''
    if style == 'gongwen':
        recipient, sections = _take_recipient(sections)
        author, date_text, sections = _take_signoff(sections)

    docx_path = _docx(spec, sections, title, out_dir, style=style,
                      recipient=recipient, author=author, date_text=date_text)
    format_audit = (_format_audit(docx_path, title, recipient, author, date_text)
                    if style == 'gongwen' else None)
    audit_xlsx = _xlsx(audit_result, out_dir)
    docx_is_word = str(docx_path).lower().endswith('.docx')
    audit_is_xlsx = str(audit_xlsx).lower().endswith('.xlsx')
    docx_key = 'docx' if docx_is_word else 'docx_fallback_md'
    audit_key = 'audit_xlsx' if audit_is_xlsx else 'audit_xlsx_fallback_csv'
    fallback_warnings = []
    if not docx_is_word:
        fallback_warnings.append(
            'Word（.docx）生成失败：当前是 Markdown 回退稿（docx_fallback_md），不是 Word 定稿。'
        )
    if not audit_is_xlsx:
        fallback_warnings.append(
            'Excel（.xlsx）生成失败：当前是 CSV 回退核查表（audit_xlsx_fallback_csv），不是 Excel 文件。'
        )
    pending_md = _pending_md(spec, draft_res, audit_result, revise_res, materials, out_dir,
                             format_audit=format_audit, final_res=final_res)
    materials_md = _materials_md(materials, route_res, out_dir, spec)

    record = {
        'run_id': run_id, 'created': time.strftime('%Y-%m-%d %H:%M:%S'),
        'title': title, 'doc_style': style, 'doc_recipient': recipient,
        'doc_author': author, 'doc_date': date_text, 'spec': spec,
        'format_audit': format_audit,
        'delivery_blocked': bool(
            isinstance(format_audit, dict) and format_audit.get('pass') is False
        ),
        'outputs': {docx_key: docx_path, audit_key: audit_xlsx,
                    'pending_md': pending_md, 'materials_md': materials_md,
                    'dir': os.path.abspath(out_dir)},
        'fallback_warnings': fallback_warnings,
        'audit': {'score': audit_result.get('score'),
                  'rows': len(audit_result.get('rows') or []),
                  'by_lib': audit_result.get('by_lib') or {}},
        'revise': {'applied': revise_res.get('applied'),
                   'skipped': len(revise_res.get('skipped') or [])},
        'materials': [{'lib': m.get('lib'), 'title': m.get('title'),
                       'source': m.get('source'), 'anchor': m.get('anchor'),
                       'std_no': m.get('std_no')} for m in materials],
        'libs_used': route_res.get('libs_used') or [],
        'conflicts': route_res.get('conflicts') or [],
        'retrieval_errors': route_res.get('retrieval_errors') or [],
    }
    run_json = os.path.join(run_root, '%s.json' % run_id)
    with open(run_json, 'w', encoding='utf-8') as f:
        json.dump(record, f, ensure_ascii=False, indent=1)
    record['run_json'] = run_json
    return record
