#!/usr/bin/env python3
"""agent/book2skill.py — 把一本书/一份资料变成技能包（SKILL.md + chapters/）。

对标开源项目 book-to-skill（virgiliojr94/book-to-skill）的思路，但**不装它的脚本**：
那个项目靠 shell 跑 extract.py 抽 PDF，本项目的智能体按设计没有 shell 工具
（见 docs/PLAN-kb-agent.md「不做代码执行」）。这里用现成的解析链路自己抽文本，
产出同样是「一份 SKILL.md + 若干章节文件」，能被 agent/skills.py 直接当包加载。

流程五步，每步都能单独测：
    1) 抽文本    extract_text()      —— docx/pdf/pptx/txt，上限 40 万字
    2) 切章节    split_chapters()    —— 认「第X章 / Chapter N / 第X部分」，认不出就按长度切
    3) 逐章提炼  summarize_chapters()—— 一章一次模型调用，只要结构（框架/规则/反例），不要读书报告
    4) 合成总纲  assemble_body()     —— 把各章提要合成「什么时候用 / 骨架 / 打法 / 禁令 / 自检」
    5) 落成技能  run()               —— skills.save_package()，立刻可被 skill_load 到

原则（抄 book-to-skill 的几条，也符合我们这个项目的一贯口径）：
    - 提炼结构，不做摘要。读书报告谁都能写，能复用的框架才是技能。
    - 不抄原文长句。生成的是别人作品的「结构化衍生」，不是复制。
    - 大书走分段：一章一次调用，成本与产物成正比，不把整本书反复塞进上下文。
"""
from __future__ import annotations

import os
import re
import threading
import time
import traceback
import uuid

import config
import llm_client
from agent import skills as SK

MAX_TEXT = 400000            # 抽文本上限（约 30-40 万字，够一本技术书）
MAX_CHAPTERS = 16            # 一章一次模型调用，太多就合并
CHAPTER_INPUT = 14000        # 单章送进模型的字数
CHUNK_TARGET = 15000         # 认不出章节时，按这个长度切
SUMMARIZE_TOKENS = 900
MERGE_TOKENS = 2200

_JOBS: dict[str, dict] = {}
_JOB_LOCK = threading.Lock()


# --- 1) 抽文本 -------------------------------------------------------------

def extract_text(path: str, *, limit: int = MAX_TEXT) -> str:
    """按扩展名抽全文。走 tools/doc_read 里已经修过年份的解析器，不另起一套。"""
    from tools import doc_read as DR
    p = DR.safe_path(path)
    ext = os.path.splitext(p)[1].lower()
    if ext == '.docx':
        text = DR._read_docx(p, limit)
    elif ext == '.pdf':
        text = DR._read_pdf(p, limit, 400)
    elif ext == '.pptx':
        text = DR._read_pptx(p, limit)
    elif ext in ('.txt', '.md', '.markdown', '.csv'):
        text = DR._read_text(p)
    else:
        raise ValueError(f'暂不支持 {ext}：书转技能现在吃 docx / pdf / pptx / txt / md')
    text = (text or '').strip()
    if len(text) < 2000:
        raise ValueError(f'抽出来只有 {len(text)} 字，太短或者解析失败（扫描件请先 OCR）')
    return text[:limit]


# --- 2) 切章节 -------------------------------------------------------------

_CH_PATTERNS = (
    re.compile(r'^\s*第\s*[一二三四五六七八九十百零〇0-9]{1,4}\s*[章篇]\s*\S?', re.M),
    re.compile(r'^\s*第\s*[一二三四五六七八九十百零〇0-9]{1,4}\s*部分\s*\S?', re.M),
    re.compile(r'^\s*Chapter\s+\d+\b.*$', re.M | re.I),
    re.compile(r'^\s*CHAPTER\s+\d+\b.*$', re.M),
)


def _heading_at(text: str, pos: int) -> str:
    end = text.find('\n', pos)
    line = text[pos:end if end > 0 else pos + 80].strip()
    return line[:60]


_CN_DIGIT = {'零': 0, '〇': 0, '一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
             '六': 6, '七': 7, '八': 8, '九': 9}


def cn2int(s: str) -> int:
    """中文数字转整数：一 / 十 / 十二 / 二十一 / 一百零三。认不出返回 0。"""
    s = (s or '').strip()
    if not s:
        return 0
    if s.isdigit():
        return int(s)
    total, section, num = 0, 0, 0
    for ch in s:
        if ch in _CN_DIGIT:
            num = _CN_DIGIT[ch]
        elif ch in ('十', '百', '千'):
            unit = {'十': 10, '百': 100, '千': 1000}[ch]
            if num == 0:
                num = 1
            section += num * unit
            num = 0
        elif ch == '万':
            total += (section + num) * 10000
            section, num = 0, 0
        # 其他字符忽略
    return total + section + num


def _chapter_key(title: str) -> str:
    """同一章在 OCR 里会出现多种写法（收人/收入、多了个字母），按章号去重才稳。"""
    m = re.match(r'\s*第\s*([一二三四五六七八九十百零〇0-9]+)\s*章', title)
    if m:
        return 'ch:%d' % cn2int(m.group(1))
    m = re.match(r'\s*第\s*([一二三四五六七八九十百零〇0-9]+)\s*部分', title)
    if m:
        return 'part:%d' % cn2int(m.group(1))
    m = re.match(r'\s*Chapter\s+(\d+)', title, re.I)
    if m:
        return 'chapter:%s' % m.group(1)
    return 'raw:' + re.sub(r'\s+', '', title)[:12]


def split_chapters(text: str) -> list[dict]:
    """切章节。返回 [{title, text}]，至少 2 段。

    坑：书的**目录页**也长成「第一章 ……」「第二章 ……」的样子，一页能刷出 20 个标题。
    所以先按「相邻标题间距」把目录区剔掉：真正的章标题后面跟着上千字正文，
    目录里的标题彼此只隔一行。剔完不够 3 章，说明这本书没有章标题，按长度切。
    """
    text = text or ''
    if not text.strip():
        return []
    cand: list[tuple[int, str]] = []
    for pat in _CH_PATTERNS:
        for m in pat.finditer(text):
            cand.append((m.start(), _heading_at(text, m.start())))
    cand = sorted(set(cand), key=lambda x: x[0])
    if len(cand) >= 3:
        # 1) 剔掉「挤在一起」的标题（目录条目）
        gaps = [b[0] - a[0] for a, b in zip(cand, cand[1:])]
        keep = []
        for i, (pos, title) in enumerate(cand):
            prev_gap = gaps[i - 1] if i > 0 else 10 ** 9
            next_gap = gaps[i] if i < len(gaps) else 10 ** 9
            if min(prev_gap, next_gap) < 800:
                continue
            keep.append((pos, title))
        if len(keep) >= 3:
            cand = keep
        # 2) 正文里同一章会重复出现（书眉/跨页/OCR 变体），按章号只留第一次
        seen, uniq = set(), []
        for pos, title in cand:
            key = _chapter_key(title)
            if key in seen:
                continue
            seen.add(key)
            uniq.append((pos, title))
        if len(uniq) >= 3:
            cand = uniq
        out = []
        for i, (pos, title) in enumerate(cand):
            end = cand[i + 1][0] if i + 1 < len(cand) else len(text)
            body = text[pos:end].strip()
            if len(body) >= 600:
                out.append({'title': title, 'text': body})
        if len(out) >= 3:
            return out
    return _chunk(text)


def _chunk(text: str) -> list[dict]:
    """认不出章节：按段落边界切成 ~CHUNK_TARGET 字一块，标题用「第 N 部分」。"""
    paras = re.split(r'\n\s*\n', text)
    out, buf = [], ''
    for p in paras:
        if buf and len(buf) + len(p) > CHUNK_TARGET:
            out.append(buf)
            buf = p
        else:
            buf = buf + ('\n\n' if buf else '') + p
    if buf:
        out.append(buf)
    if len(out) < 2 and len(text) > CHUNK_TARGET:      # 没有空行的整块文本
        out = [text[i:i + CHUNK_TARGET] for i in range(0, len(text), CHUNK_TARGET)]
    return [{'title': f'第 {i + 1} 部分', 'text': t.strip()}
            for i, t in enumerate(out) if t.strip()][:MAX_CHAPTERS]


def merge_too_many(chapters: list[dict], limit: int = MAX_CHAPTERS) -> list[dict]:
    """章节太多就等分合并，别一本文档打出 40 次模型调用。"""
    if len(chapters) <= limit:
        return chapters
    size = len(chapters) / limit
    out = []
    for i in range(limit):
        group = chapters[int(i * size):int((i + 1) * size)]
        if not group:
            continue
        title = group[0]['title']
        if len(group) > 1:
            title = f'{title} … {group[-1]["title"]}'
        out.append({'title': title, 'text': '\n\n'.join(g['text'] for g in group)})
    return out


# --- 3) 逐章提炼 -----------------------------------------------------------

_SUM_SYS = ('你是把一本书「编译成可复用技能」的编辑。只提炼结构，不做读书报告，'
            '不抄原文长句。宁可少写三条真能用的，不要凑十条空话。')

_SUM_TPL = '''章节标题：{title}

正文（可能被截断，共 {chars} 字）：
{text}

请只输出下面四段（不要前言、不要总结全书）：
## 这一章教什么
2-3 句，说清它在解决什么问题。
## 可复用的框架 / 方法
- 框架名：怎么用（谁、什么时候、按什么步骤），一条一行，最多 6 条
## 关键规则
- 必须遵守或绝对禁止的，一条一行，最多 6 条
## 常见反例
- 作者明确反对的做法，一条一行，最多 4 条
'''


def summarize_chapters(chapters: list[dict], *, progress=None,
                       llm=None, model: str | None = None) -> list[str]:
    """一章一次调用，返回每章的提炼正文。单章失败不整体失败（记空串并继续）。"""
    llm = llm or llm_client.chat
    out = []
    total = max(1, len(chapters))
    for i, ch in enumerate(chapters, 1):
        if progress:
            progress(f'提炼 {i}/{total}：{ch["title"][:28]}')
        text = ch['text'][:CHAPTER_INPUT]
        try:
            res = llm([
                {'role': 'system', 'content': _SUM_SYS},
                {'role': 'user', 'content': _SUM_TPL.format(
                    title=ch['title'], chars=len(ch['text']), text=text)},
            ], model=model, temperature=0.2, max_tokens=SUMMARIZE_TOKENS)
            body = (res.get('content') if isinstance(res, dict) else str(res)) or ''
        except Exception as e:  # noqa: BLE001 单章失败不能毁掉整本书
            traceback.print_exc()
            body = f'（这一章提炼失败：{type(e).__name__}）'
        out.append(body.strip())
    return out


# --- 4) 合成总纲 -----------------------------------------------------------

def assemble_body(title: str, summaries: list[str], chapters: list[dict], *,
                  llm=None, model: str | None = None) -> str:
    """把各章提要合成一份「能直接照着干」的总纲。模型失败时退化成拼接（不空手）。"""
    llm = llm or llm_client.chat
    joined = '\n\n'.join(f'### {c["title"]}\n{s}'
                         for c, s in zip(chapters, summaries))[:16000]
    prompt = f'''下面是《{title}》各章的提炼。请合成一份「技能总纲」，让人拿着就能干这类活。

{joined}

只输出这五段（中文，每段都用 `## ` 标题；不要前言，不要读书报告）：
## 什么时候用
3-5 条：什么情况下该翻开这份技能（说场景，不说「需要时」）
## 骨架
这类活的标准步骤，1-9 编号，每条一句话，能照着做
## 核心打法
- 一条一行，最多 10 条；从各章框架里合并去重，写清「做什么、什么时候、到什么程度」
## 禁令与反例
- 一条一行，最多 8 条；只留作者明确反对、且换个人容易犯的
## 自检清单
- 一条一行，最多 8 条；每条都能用「是/否」回答
'''
    try:
        res = llm([{'role': 'system', 'content': _SUM_SYS},
                   {'role': 'user', 'content': prompt}],
                  model=model, temperature=0.2, max_tokens=MERGE_TOKENS)
        body = (res.get('content') if isinstance(res, dict) else str(res)) or ''
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        body = ''
    if body.strip():
        return body.strip()
    return ('## 骨架\n' + '\n'.join(f'{i}. {c["title"]}' for i, c in enumerate(chapters, 1))
            + '\n\n## 各章提要\n' + joined)


# --- 5) 编排 ---------------------------------------------------------------

def _slug(name: str, fallback: str = 'book') -> str:
    """书名直接当 id：中文保留（转成拼音没人认得出来），只把空白和符号换成连字符。"""
    s = re.sub(r'[^\w]+', '-', (name or ''), flags=re.UNICODE).strip('-')
    if not s:
        s = fallback + '-' + uuid.uuid4().hex[:6]
    return s[:40]


def run(path: str, *, name: str = '', triggers: str = '', kind: str = 'writing',
        summary: str = '', progress=None, llm=None, model: str | None = None) -> dict:
    """一本书 → 一个技能包。同步执行；HTTP 层用 start_job() 把它放后台。"""
    if progress:
        progress('读全文…')
    text = extract_text(path)
    book = (name or os.path.splitext(os.path.basename(path))[0]).strip()
    if progress:
        progress(f'切章节（{len(text)} 字）…')
    chapters = merge_too_many(split_chapters(text))
    if not chapters:
        raise ValueError('切不出章节，内容可能不是正文')
    if progress:
        progress(f'共 {len(chapters)} 章，逐章提炼…')
    summaries = summarize_chapters(chapters, progress=progress, llm=llm, model=model)
    if progress:
        progress('合成总纲…')
    body = assemble_body(book, summaries, chapters, llm=llm, model=model)
    head = f'# {book}\n\n这份技能把《{book}》里的框架和做法整理成可直接照做的打法，按需读章节看原书细节。\n'
    sid = _slug(book)
    rec = SK.save_package(
        sid, name=book, summary=summary or f'从《{book}》提炼的写法与打法',
        triggers=triggers or book, kind=kind, body=head + '\n' + body,
        chapters=[{'title': c['title'], 'text': s} for c, s in zip(chapters, summaries)])
    if progress:
        progress(f'已生成技能：{rec["name"]}（{rec["id"]}）')
    return rec


def start_job(path: str, **kw) -> str:
    jid = 'b2s_' + uuid.uuid4().hex[:12]
    with _JOB_LOCK:
        _JOBS[jid] = {'id': jid, 'state': 'running', 'stage': '排队', 'pct': 0,
                      't0': time.time(), 'result': None, 'error': ''}

    def progress(msg: str):
        with _JOB_LOCK:
            j = _JOBS.get(jid)
            if not j:
                return
            done = sum(1 for k in ('读全文', '切章节', '逐章', '合成', '已生成')
                       if k in msg)
            j['stage'] = msg
            j['pct'] = min(95, 10 + done * 18)

    def worker():
        try:
            rec = run(path, progress=progress, **kw)
            with _JOB_LOCK:
                _JOBS[jid].update(state='done', pct=100, stage='完成',
                                  result={'id': rec['id'], 'name': rec['name'],
                                          'chapters': len(rec.get('files') or [])})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            with _JOB_LOCK:
                _JOBS[jid].update(state='error', stage='失败',
                                  error=f'{type(e).__name__}: {e}')

    th = threading.Thread(target=worker, daemon=True, name=f'book2skill-{jid}')
    th.start()
    return jid


def job(jid: str) -> dict | None:
    with _JOB_LOCK:
        j = _JOBS.get(jid)
        return dict(j) if j else None
