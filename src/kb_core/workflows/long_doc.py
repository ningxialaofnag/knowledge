# 由 scripts/extract_kb_core.py 从 rag-stack/agent/workflows/long_doc.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""agent/workflows/long_doc.py — 长文档编排（大纲 → 分章 → 合并）。

为什么不让模型一次吐出整篇：
  上下文一长，后面章节就开始变虚、跑题、重复。分章生成每章只带
  「本章要点 + 知识库证据 + 上一章结尾」，质量稳定得多。

流程：
  1. 检索知识库，拿真实素材（没有素材也要如实标注，不许编）
  2. 出大纲（可模板约束，也可自由）
  3. 逐章写作，每章带证据
  4. 合并成 docx（封面/目录/页码由 docx_kit 统一处理）

两段式用法（对应「大纲人工确认」）：
  第一次 outline_only=True  → 只出大纲给用户看
  确认后把大纲传回 outline=[...] → 直接写正文
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time

from kb_core import config, model_port
from kb_core.tools.registry import ToolError, progress
from kb_core.workflows import need_spec as NS

MAX_SECTIONS = 16
EVIDENCE_PER_QUERY = 5

WRITER_SYSTEM = (
    '你是一名在电力/能源行业干了二十年的文稿主笔，为机关和企事业单位撰写正式文稿。'
    '写出来的东西要像一个内行起草的，不是一个学生交的作业。硬要求：\n'
    '1. 语言平实、准确、书面化，不用网络词、不用感叹号、不写空话套话。\n'
    '2. **每一条都要能落地**：谁做（部门/岗位）、做什么、什么时候完成（时限）、'
    '做完留什么记录（台账/记录/归档）。四缺一就是没写完。\n'
    '3. 有素材就用素材。绝不编造文件名、政策条款、机构名称、标准号。\n'
    '4. 具体数量指标（份数、百分比、时限）只在素材或用户要求中出现过才能写；\n'
    '   没有依据时写成「（指标待核定）」或定性表述，不得自行拟定具体数字。\n'
    '5. 一段只说一件事，一段不超过 200 字；并列内容用分号列举或交给表格。\n'
    '6. 不用「首先/其次/最后」堆砌，也不写「随着……的快速发展」「在……领导下」。\n'
    '7. 不使用 Markdown 记号，纯中文段落。\n'
    '8. 宁可少写一章，不写一章废话：拿不出具体做法的章节，写短一点、写实一点。'
)

PLANNER_SYSTEM = (
    '你是文稿结构规划专家。你只输出 JSON，不输出任何解释文字。\n'
    '规划时不得虚构具体数字指标；brief 里如需数量，用定性说法。'
)


def _close_truncated_json(frag: str) -> str:
    """把「输出被 max_tokens 截断」的 JSON 补成能解析的样子。

    实测：6 章大纲 + 每章 brief/words/table_hint 写到第 4 章就撞上限，
    末尾停在 "brief": "..." 中间。这种情况不该整份丢掉——已经写出来的
    章节是有效的，把残缺的最后一个成员丢掉、补齐括号即可用。
    """
    s = frag.rstrip().rstrip(',')
    # 丢掉末尾不完整的字符串/成员
    in_str, esc = False, False
    cut = len(s)
    for i, ch in enumerate(s):
        if esc:
            esc = False
            continue
        if ch == '\\':
            esc = True
            continue
        if ch == '"':
            in_str = not in_str
    if in_str:
        cut = s.rfind('"', 0, len(s) - 1)
        cut = cut if cut > 0 else len(s)
        s = s[:cut].rstrip().rstrip(',')
    # 去掉最后一个半截成员（如 `, "words": 800, "need_ta`）
    if s.endswith(','):
        s = s[:-1]
    m = re.search(r',\s*"[^"]*"\s*:\s*$', s)
    if m:
        s = s[:m.start()]
    # 补齐括号
    opens = []
    in_str, esc = False, False
    for ch in s:
        if esc:
            esc = False
            continue
        if ch == '\\':
            esc = True
            continue
        if ch == '"':
            in_str = not in_str
        elif not in_str and ch in '[{':
            opens.append(ch)
        elif not in_str and ch in ']}' and opens:
            opens.pop()
    closers = {'{': '}', '[': ']'}
    return s + ''.join(closers[c] for c in reversed(opens))


def _json_block(text: str):
    """从模型输出里抠出 JSON（容忍 ```json 包裹、前后废话、被截断）。"""
    if not text:
        return None
    t = text.strip()
    fence = re.search(r'```(?:json)?\s*(.+?)```', t, re.S)
    if fence:
        t = fence.group(1).strip()
    start = t.find('{')
    if start < 0:
        return None
    end = t.rfind('}')
    frag = t[start:end + 1] if end > start else t[start:]
    cands = [frag, frag.replace('\u201c', '"').replace('\u201d', '"')]
    repaired = _close_truncated_json(frag)
    cands += [repaired, repaired.replace('\u201c', '"').replace('\u201d', '"')]
    for cand in cands:
        try:
            return json.loads(cand)
        except json.JSONDecodeError:
            continue
    return None


def _llm(system: str, user: str, max_tokens: int = 2000,
         temperature: float = 0.4) -> str:
    return (_llm_msg(system, user, max_tokens, temperature).get('content') or '').strip()


def _llm_json(system: str, user: str, cap: int = 3000,
              temperature: float = 0.2, tries: int = 2) -> dict:
    """要 JSON 的调用统一走这里：给思维链留量 + 空返回翻倍重试。

    这个坑今天踩了四次（正文、表格、定点补写、全篇精修）：推理型模型会把
    max_tokens 全花在 reasoning 上，content 返回空串。分散在各处各修一遍
    必然再漏，收到这一个函数里。
    """
    for i in range(tries):
        try:
            raw = _llm(system, user, max_tokens=cap, temperature=temperature)
        except model_port.ModelPortNotConfigured:
            raise
        except Exception as e:  # noqa: BLE001
            _log(f'ERROR llm_json cap={cap} {type(e).__name__}: {e}')
            raw = ''
        if raw.strip():
            data = _json_block(raw)
            if isinstance(data, dict):
                return data
            _log(f'WARN llm_json unparsable cap={cap} head={raw[:160]}')
        else:
            _log(f'EMPTY llm_json cap={cap} attempt={i + 1}')
        cap = int(cap * 2)
    return {}


def _llm_msg(system: str, user: str, max_tokens: int = 2000,
             temperature: float = 0.4) -> dict:
    return model_port.chat_message(
        [{'role': 'system', 'content': system},
         {'role': 'user', 'content': user}],
        temperature=temperature, max_tokens=max_tokens, retries=2)


# 日志路径写死到仓库根，不跟 cwd 走：服务由 systemd 拉起时 cwd 未必是仓库根，
# 相对路径写不进去还被 except 吞掉，等于没有日志（2026-12-06 实测）。
_REPO = config.KB_ROOT


def _log(msg: str) -> None:
    try:
        os.makedirs(config.KB_LOG_DIR, exist_ok=True)
        with open(os.path.join(config.KB_LOG_DIR, 'long_doc.log'), 'a',
                  encoding='utf-8') as f:
            f.write(f'{time.strftime("%F %T")} {msg}\n')
    except Exception:  # noqa: BLE001
        pass


def gather_evidence(topic: str, extra_queries: list[str] | None = None,
                    k: int = EVIDENCE_PER_QUERY) -> list[dict]:
    """按主题检索素材，去重后返回 [{text, source}]。"""
    queries = [topic]
    for q in (extra_queries or []):
        q = (q or '').strip()
        if q and q not in queries:
            queries.append(q)
    queries = queries[:4]

    seen, out = set(), []
    for q in queries:
        try:
            from kb_core import stats
            hits = stats.relevant_hits(q, k=k) or []
        except Exception:
            hits = []
        for h in hits:
            text = str(h.get('text') or '').strip()
            if not text or text[:50] in seen:
                continue
            seen.add(text[:50])
            out.append({'text': text[:600],
                        'source': str(h.get('source') or '')})
    return out[:10]


def gather_section_evidence(topic: str, section: dict, k: int = 4) -> list[dict]:
    """每章单独检索。

    全文共用一批素材是「后几章越写越虚」的主因：第一批素材只覆盖主题，
    讲到「监督检查」「进度计划」这类细分章节时，手里根本没有对应材料，
    模型只能编。按章的标题再查一次，让每章手里有自己的证据。
    """
    head = str(section.get('heading') or '').strip()
    brief = str(section.get('brief') or '').strip()
    q = f'{topic} {head}'
    if brief:
        q = f'{head} {brief[:40]}'
    try:
        from kb_core import stats
        hits = stats.relevant_hits(q[:80], k=k) or []
    except Exception:
        return []
    out, seen = [], set()
    for h in hits:
        text = str(h.get('text') or '').strip()
        if not text or text[:50] in seen:
            continue
        seen.add(text[:50])
        out.append({'text': text[:600], 'source': str(h.get('source') or '')})
    return out[:k]


def _evidence_text(items: list[dict], limit: int = 6000) -> str:
    if not items:
        return ('（知识库中没有检索到与本题直接相关的素材。写作时不要编造本项目特有的'
                '金额、日期、文号、人名和承诺；需要这些地方用「视实际情况确定」这类表述，'
                '并在最后提示用户补充。但国家标准、行业标准、通用技术参数属于公开通用知识，'
                '该列的标准号要照常列出来，不要用「符合国家现行标准」一句带过。）')
    lines, used = [], 0
    for i, it in enumerate(items, 1):
        src = it.get('source') or '未标注来源'
        name = src.rsplit('/', 1)[-1]
        chunk = f'【素材{i}｜出处：{name}】\n{it["text"]}'
        if used + len(chunk) > limit:
            break
        lines.append(chunk)
        used += len(chunk)
    return '\n\n'.join(lines)


def make_outline(topic: str, template: dict | None, evidence: list[dict],
                 target_words: int, spec: dict | None = None) -> dict:
    """让模型出大纲；有模板就以模板骨架为约束。

    除了章节，还要模型判断两件事：
      words     —— 本章该占多少字（有模板时按模板给的配比，避免「总则写太长、
                   管理内容写太短」这种头重脚轻）
      need_table—— 本章适不适合用表格承载（职责分工、指标、评分、进度），
                   并给一句表格说明。真实的制度/招标文件里表格是主体，纯文字
                   写出来一眼就假。
    """
    tpl_words = {}
    if template and template.get('outline'):
        skeleton = []
        for sec in template['outline']:
            w = int(sec.get('words') or 0)
            if w:
                tpl_words[str(sec.get('heading') or '')] = w
            skeleton.append({
                'heading': str(sec.get('heading') or ''),
                'level': int(sec.get('level') or 1),
                'guide': str(sec.get('guide') or ''),
                'words': w,
            })
        tpl_part = (
            '必须严格沿用下面的章节骨架，只允许把标题改得更贴合主题，'
            '不得增删章节、不得改动层级；每章的 words 按骨架给的配比，'
            '可按主题微调但总量要接近目标篇幅：\n'
            + json.dumps(skeleton, ensure_ascii=False, indent=1))
    else:
        tpl_part = ('请自行设计 6-9 个一级章节，最多再带 4 个二级章节，'
                    '层级不要超过 2 级。')

    user = (
        f'文档主题：{topic}\n'
        f'目标篇幅：约 {target_words} 字\n\n'
        + (f'用户需求规格（大纲必须为其中每一条硬要求安排落点）：\n'
           f'{NS.spec_brief(spec)}\n\n' if spec and spec.get('constraints') else '')
        + f'{tpl_part}\n\n'
        f'参考资料摘要：\n{_evidence_text(evidence, 2500)}\n\n'
        '请输出 JSON：\n'
        '{"title": "文档主标题", "subtitle": "副标题或空串", '
        '"sections": [{"heading": "章节标题", "level": 1, '
        '"brief": "本章必须落到正文的 3-5 个具体要素，逗号分隔", "words": 800, '
        '"need_table": true, "table_hint": "职责分工表：部门 / 职责 / 责任人", '
        '"covers": ["R1", "R3"]}]}\n'
        'brief 的写法最要紧：要写成「引用标准号清单，供货范围与接口边界，'
        '机器人量程与检测精度，验收指标与整改时限」这种能被逐条核对的要素；'
        '禁止写「目的、意义、原则、总体要求、工作内容」这类放之四海皆准的空话——'
        '后文就是照着 brief 写的，brief 一空，正文必然空。\n'
        '判断 need_table 的标准：本章内容如果是并列的职责、指标、清单、'
        '评分项、进度安排，就该用表格；是叙述性内容（背景、原则、附则）就不要表。\n'
        + ('covers 填本章要落实的硬要求编号（R1/R2…）：同一件事在正文里'
           '通常只在两三章有落点，不要每章都把全部编号抄一遍。\n'
           if spec and spec.get('constraints') else '')
        + '只输出 JSON。'
    )
    raw = _llm(PLANNER_SYSTEM, user, max_tokens=6000, temperature=0.3)
    data = _json_block(raw)
    if not isinstance(data, dict) or not data.get('sections'):
        # 兜底：只要标题清单，输出量小一个数量级，几乎不会再被截断。
        # 大纲这一关不该把整次生成卡死——用户要的是文件，不是完美大纲。
        try:
            raw2 = _llm(
                PLANNER_SYSTEM,
                f'文档主题：{topic}\n'
                f'{tpl_part}\n\n'
                '只输出这种 JSON，不要解释，章节不要重复：'
                '{"title":"主标题","sections":[{"heading":"第一章 ……","level":1,'
                '"words":2000,"brief":"本章必须写到的 3 个具体要素，逗号分隔"},'
                '{"heading":"第二章 ……","level":1,"words":2000,"brief":"……"}]}',
                max_tokens=2000, temperature=0.2)
            data = _json_block(raw2)
        except Exception:  # noqa: BLE001
            data = None
        if not isinstance(data, dict) or not data.get('sections'):
            raise ToolError(f'大纲生成失败，模型两次都没有返回可用结构：{raw[:200]}')

    sections = []
    for sec in data.get('sections') or []:
        if not isinstance(sec, dict):
            continue
        head = str(sec.get('heading') or '').strip()
        if not head:
            continue
        try:
            level = int(sec.get('level') or 1)
        except (TypeError, ValueError):
            level = 1
        try:
            words = int(sec.get('words') or 0)
        except (TypeError, ValueError):
            words = 0
        if not words:
            words = tpl_words.get(head, 0)
        sections.append({
            'heading': head,
            'level': max(1, min(level, 3)),
            'brief': str(sec.get('brief') or '').strip(),
            'words': max(0, min(words, 4000)),
            'need_table': bool(sec.get('need_table')),
            'table_hint': str(sec.get('table_hint') or '').strip()[:120],
            'covers': [str(x).strip() for x in (sec.get('covers') or [])
                       if re.fullmatch(r'R\d+', str(x).strip())],
        })
        if len(sections) >= MAX_SECTIONS:
            break
    # 模型有时把同一章写两遍（大纲被截断后重试、或兜底那次重来），
    # 不去重就会出现两章同名、各写一半，目录里明晃晃两个「第二章」。
    uniq, seen_h = [], set()
    for s in sections:
        k = re.sub(r'\s', '', s['heading'])
        if k in seen_h:
            _log(f'WARN outline dup heading={s["heading"]}')
            continue
        seen_h.add(k)
        uniq.append(s)
    sections = uniq
    # words 全 0 = 大纲降级过，后文只能均分字数，必然出现
    # 「总则三页、核心章一页半」的头重脚轻，这里必须留下痕迹。
    if not any(s['words'] for s in sections):
        _log(f'WARN outline words_all_zero sections={len(sections)}')
    if not sections:
        raise ToolError('大纲解析后没有可用章节')

    return {
        'title': str(data.get('title') or topic).strip(),
        'subtitle': str(data.get('subtitle') or '').strip(),
        'sections': sections,
    }


def _norm_table(t: dict) -> dict | None:
    """把模型给的表格收敛成 docx_kit 能吃的结构；不合格的返回 None。

    宁可没有表，也不要一张「待定 / 略 / 空单元格」的假表——那比纯文字更难看。
    """
    if not isinstance(t, dict):
        return None
    cols = [str(c).strip() for c in (t.get('columns') or []) if str(c).strip()]
    raw_rows = t.get('rows') or []
    if isinstance(raw_rows, dict):
        raw_rows = list(raw_rows.values())

    def _cells(r):
        if isinstance(r, dict):
            return [str(r.get(c, '') or '').strip() for c in cols]
        if isinstance(r, (list, tuple)):
            return [str(c).strip() for c in r]
        return None

    rows = []
    for r in raw_rows:
        cells = _cells(r)
        if cells is None:
            continue
        if not cols and len(cells) >= 2:
            cols = [f'列{i + 1}' for i in range(len(cells))]
        if not any(cells):
            continue
        if all(c in ('', '待定', '略', '-', '—', '待补充', '视情况') for c in cells):
            continue
        rows.append(cells)

    # 没有表头但第一行看起来像表头：拿第一行当表头
    if rows and not cols:
        cols = rows[0]
        rows = rows[1:]
    if len(cols) < 2:
        return None
    fixed = []
    for cells in rows:
        if len(cells) < len(cols):
            cells = cells + [''] * (len(cols) - len(cells))
        fixed.append(cells[:len(cols)])
    if len(fixed) < 2:
        return None
    return {'caption': str(t.get('caption') or '').strip()[:60],
            'columns': cols[:6], 'rows': fixed[:12]}


_CHAP_LINE = re.compile(r'^第[一二三四五六七八九十百零〇\d]+[章节][\s　]')


def _split_long(text: str, limit: int = 260) -> list[str]:
    """长段按句号切开重排，单段不超过 limit 字。

    模型爱把一整节写成一个 400 字的大段，公文里读起来非常吃力。
    按句号重新分组是安全的：不改一个字，只改分段位置。
    """
    if len(text) <= limit:
        return [text]
    sents = re.findall(r'[^。！？]*[。！？]|[^。！？]+$', text)
    out, buf = [], ''
    for s in sents:
        if buf and len(buf) + len(s) > limit:
            out.append(buf)
            buf = s
        else:
            buf += s
    if buf.strip():
        out.append(buf)
    return [x.strip() for x in out if x.strip()]


def _clean_prose(text: str, heading: str) -> list[str]:
    """把模型输出收拾成正文段落。

    模型偶尔把 JSON、代码围栏、章节标题、半句话漏出来，这些都不能进 Word：
    用户看到一页大括号或一句断头话，这份稿子就废了。
    """
    if not text:
        return []
    t = text.strip()
    if t.startswith('```'):
        t = re.sub(r'^```[a-zA-Z]*\s*', '', t)
        t = re.sub(r'\s*```$', '', t)
    if t.startswith('{') and '"paragraphs"' in t:
        data = _json_block(t)
        if isinstance(data, dict):
            paras = data.get('paragraphs') or []
            t = '\n\n'.join(str(p) for p in paras)
        else:
            t = ''
    t = re.sub(r'^#+\s*', '', t, flags=re.M)
    head = (heading or '').strip()
    if head and t.startswith(head):
        t = t[len(head):].lstrip('：: \n')

    out = []
    for p in re.split(r'\n{2,}|\n', t):
        p = p.strip()
        if not p:
            continue
        # 拆段拆出来的孤立标点（就一个「（」或「、」）：没有任何文字信息，丢掉
        if not re.search(r'[\u4e00-\u9fffA-Za-z0-9]', p):
            continue
        # 正文里冒出章节标题行（模型把小标题也写进了正文）
        if _CHAP_LINE.match(p) and len(p) <= 40:
            continue
        # 模型把表格用 Markdown 管道符写进了正文：表格另有专门调用，
        # 这些残留行进了 Word 就是一堆竖线，宁可丢掉。
        if p.count('|') >= 2 or re.match(r'^[-|:\s]{6,}$', p):
            continue
        if head and p == head:
            continue
        out.extend(_split_long(p))

    # 结尾被截断的半句话：回退到最后一个句号，宁可少一句也不要断头
    if out:
        last = out[-1]
        if len(last) > 40 and last[-1] not in '。！？；：”》）':
            cut = max(last.rfind('。'), last.rfind('！'), last.rfind('？'))
            if cut > 20:
                out[-1] = last[:cut + 1]
            else:
                out.pop()
    return [x for x in out if x.strip()]


PROSE_HINT = (
    '\n本章请分 3-5 个小节写（小节标题用「（一）（二）」或「一是」不用另起标题），'
    '每小节先给一句结论，再展开具体做法、责任岗位、办理时限、留存什么记录。'
    '并列的主体、指标、清单用分号列举，不要写成一大段。'
    '\n本章若涉及其他章已经定下的口径（机构、编号、时限、责任人），'
    '写明「按第X章规定执行」，不要重写一遍；本章新定下的口径，后文要用得上。'
)


# 「标题承诺了什么」→「正文必须交出什么」。
# 不写这一步，模型只知道要写「引用标准」，不知道不列标准号等于没写。
# 实测一份招标文件第五章标题写着「引用标准」，全文标准号 0 个，质检照样 96 分。
_DEMAND_RULES = [
    (r'引用标准|执行标准|技术标准',
     '逐项列出所引用的标准号（如 GB 50054、DL/T 664、IEC 62271），至少 6 项，'
     '并写明每项用在本项目的哪一部分；不允许只写「符合国家现行标准」。'),
    (r'评分|评标办法|分值',
     '给出分值与评分细则：商务、技术、价格三部分的权重，以及每档打分标准，'
     '能用表格表达的用表格。'),
    (r'资格|资质',
     '逐条列出资格条件（一条一段），每条写明核验方式和核验责任人。'),
    (r'技术参数|技术规格|技术指标',
     '给出可验收的量化参数（量程、精度、分辨率、防护等级、响应时间等）；'
     '确实由投标人填报的，写明「由投标人填报并提供检测报告」，不要留空泛描述。'),
    (r'合同|违约|争议',
     '写明违约情形、违约金计算方式、争议解决途径和管辖地。'),
    (r'验收',
     '写明验收阶段、验收内容、验收标准、参加人员和整改时限。'),
    (r'职责|分工|岗位',
     '落到具体岗位或部门（不写「有关部门」），并写明各岗位在各环节的动作。'),
    (r'技术要求|总体技术',
     '写明系统构成的边界（哪些在供货范围、哪些是接口对接），以及各部分的性能底线。'),
]


def _heading_demands(heading: str, brief: str) -> str:
    hits: list[str] = []
    for pat, demand in _DEMAND_RULES:
        if re.search(pat, f'{heading}{brief}') and demand not in hits:
            hits.append(demand)
    if not hits:
        return ''
    return ('\n本章硬性要求（缺一项就算没写完）：\n'
            + '\n'.join(f'- {d}' for d in hits) + '\n')


def _write_prose(topic: str, outline: dict, section: dict, evidence: list[dict],
                 prev_tail: str, words: int, system: str = WRITER_SYSTEM,
                 ledger: str = '', spec_text: str = '') -> str:
    brief = section.get('brief') or ''
    # 全书大纲卡：写第五章时也要看得见第二章要写什么，否则要么重复、
    # 要么把该留给后文的内容提前说完。原来只给一串标题，等于没说。
    cards = []
    for s in outline['sections']:
        mine = '  ← 本次要写' if s['heading'] == section['heading'] else ''
        w = f'｜约{s["words"]}字' if s.get('words') else ''
        cards.append(f'· {s["heading"]}｜{s.get("brief") or "（按标题展开）"}{w}{mine}')
    others = '\n'.join(cards)
    user = (
        f'正在写作：《{outline["title"]}》\n'
        f'全文结构与各章要点：\n{others}\n\n'
        f'本次只写这一章：{section["heading"]}\n'
        f'本章要点：{brief or "按标题含义展开"}\n'
        f'目标字数：约 {words} 字（不要少于 {int(words * 0.8)} 字）\n'
        + (f'\n本章要落实的用户硬要求（写到的照原话数值写，不许改数、不许漏）：\n'
           f'{spec_text}\n' if spec_text else '')
        + PROSE_HINT
        + _heading_demands(section['heading'], brief)
        + (f'\n前面各章已经写下的内容（口径要沿用，引用时写「按第X章规定」）：'
           f'\n{ledger}\n' if ledger else '')
        + f'\n可用素材：\n{_evidence_text(evidence)}\n\n'
        + (f'上一章结尾（用来衔接，不要重复内容）：\n{prev_tail[-300:]}\n\n' if prev_tail else '')
        + '只输出本章正文段落，段落之间空一行；不要输出章节标题本身，不要输出任何解释说明。'
    )
    # 思维链会白吃一大半 token：实测 cap=3360 时 reasoning_tokens 正好 3360、
    # 正文为空，翻倍后才出字。初始就给够，省掉一次必然失败的重试。
    cap = max(1500, min(8000, int(words * 3.2)))
    head = section.get('heading') or ''
    for attempt in range(3):
        try:
            msg = _llm_msg(system, user, max_tokens=cap,
                           temperature=0.55 if attempt == 0 else 0.65)
        except Exception as e:  # noqa: BLE001
            _log(f'ERROR prose section={head} attempt={attempt + 1} '
                 f'cap={cap} {type(e).__name__}: {e}')
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
            cap = int(cap * 1.4)
            continue
        out = (msg.get('content') or '').strip()
        if out:
            if attempt:
                _log(f'RECOVERED prose section={head} attempt={attempt + 1}')
            return out
        usage = msg.get('_usage') or {}
        _log(f'EMPTY prose section={head} attempt={attempt + 1} cap={cap} '
             f'finish={msg.get("_finish_reason") or "?"} '
             f'usage={json.dumps(usage, ensure_ascii=False)[:220]}')
        # 空返回有三种原因，处理方式不同：
        #   ① 限流/超时        —— 等一会儿再来，调大 max_tokens 没用
        #   ② 内容过滤         —— finish_reason=content_filter，换措辞
        #   ③ 思维链吃满上限   —— finish_reason=length 且 usage 里 reasoning 占大头，
        #                         必须把 max_tokens 调大，原地重试只会一样空
        fr = str(msg.get('_finish_reason') or '')
        cap = cap * 2 if fr in ('length', 'max_tokens') else cap
        if attempt < 2:
            time.sleep(3 * (attempt + 1))
    return ''



def _expand(topic: str, section: dict, body: str, words: int,
            system: str = WRITER_SYSTEM) -> str:
    """字数差太多时补写一轮（只补一轮，不无限重试）。"""
    cur = len(re.sub(r'\s', '', body))
    user = (
        f'《{topic}》中的「{section["heading"]}」一章现在只有 {cur} 字，'
        f'要求约 {words} 字，内容偏薄。\n\n'
        f'现有正文：\n{body[-2000:]}\n\n'
        f'请在保持已有内容和口径不变的前提下补写，补足到 {int(words * 0.9)} 字以上。'
        '补写方向：具体做法、时间节点、责任岗位、表单与台账、检查方式、异常处理。'
        '不要重复已有段落，不要写空话。\n'
        '只输出**新增**的段落（不要重复原文），段落之间空一行。'
    )
    add = _llm(system, user, max_tokens=max(900, min(3000, int(words * 1.8))),
               temperature=0.5)
    add = re.sub(r'^#+\s*', '', add, flags=re.M)
    return (body + '\n\n' + add.strip()) if add.strip() else body


def _contract_items(section: dict) -> list[str]:
    """把「本章要点」拆成一条条能被判定的验收条目。

    这一步是整个闭环的地基：要点是一句话时，没法判断「写完没有」；
    拆成「列出不少于 6 个标准号」「给出三部分权重」这种条目，才能逐条打勾。
    """
    brief = (section.get('brief') or '').strip()
    if not brief:
        return []
    parts = re.split(r'[，,；;。]\s*', brief)
    items = [p.strip() for p in parts if len(p.strip()) >= 4]
    return items[:10]


def _judge_coverage(section: dict, body: str, items: list[str]) -> list[str]:
    """交卷检查：逐条判「写到没有」。返回没写到的条目。

    为什么不让模型自己说「我写完了」：它永远说写完了。判定必须拿正文和
    条目分开喂，让它只做判断题，不做陈述题。
    """
    if not items or not body.strip():
        return []
    # 摘录必须带尾部：定点补写是追加在章末的，只看前 3000 字会永远判「没补上」，
    # 闭环就成了空转（2026-12-06 实测：补写 626 字，判定仍报漏同一项）。
    if len(body) <= 6000:
        excerpt = body
    else:
        excerpt = body[:4000] + '\n……（中间略）……\n' + body[-2000:]
    user = (
        f'下面是《{section["heading"]}》的正文，以及它动笔前承诺要写到的条目。\n'
        '请逐条判断正文是否真的写到了——不要求原词出现，意思到了就算。\n\n'
        '条目：\n' + '\n'.join(f'{i}. {it}' for i, it in enumerate(items, 1))
        + f'\n\n正文：\n{excerpt}\n\n'
        '只输出 JSON：{"missed": [没写到的条目序号]}；全部写到就 {"missed": []}。'
    )
    data = _llm_json('你只输出 JSON，不输出任何解释。', user,
                     cap=1500, temperature=0.1)
    out = []
    for i in (data.get('missed') or []):
        try:
            k = int(i)
        except (TypeError, ValueError):
            continue
        if 1 <= k <= len(items):
            out.append(items[k - 1])
    if out:
        _log(f'COVERAGE section={section.get("heading")} missed={len(out)} '
             f'items={json.dumps(out, ensure_ascii=False)[:300]}')
    return out


def _fill_gaps(topic: str, section: dict, body: str, missed: list[str],
               system: str = WRITER_SYSTEM) -> str:
    """只补漏掉的几项，不重写全章——重写会把已经写对的部分再赌一次。"""
    user = (
        f'《{topic}》的「{section["heading"]}」一章还差下面几项没写到。\n'
        '只补这几项，不要重写全章，不要重复已有内容。\n\n'
        '缺的：\n' + '\n'.join(f'- {m}' for m in missed)
        + f'\n\n已有正文的结尾（接着它往下写）：\n{body[-700:]}\n\n'
        '只输出新增的段落，段落之间空一行；不要写章节标题，不要任何解释。'
    )
    # cap 必须给思维链留量：按 400×条目数给到 800 时，reasoning 刚好吃满、
    # 拿回空串，补写等于没发生（2026-12-06 实测）。空返回再翻倍试一次。
    cap = max(2000, min(4000, 800 * len(missed)))
    for attempt in range(2):
        add = _llm(system, user, max_tokens=cap, temperature=0.5).strip()
        if add:
            if attempt:
                _log(f'RECOVERED fill_gaps section={section.get("heading")}')
            return add
        _log(f'EMPTY fill_gaps section={section.get("heading")} '
             f'attempt={attempt + 1} cap={cap}')
        cap = int(cap * 1.8)
    return ''


def _term_candidates(written: list[dict], n: int = 4,
                     min_freq: int = 4) -> list[tuple[str, int]]:
    """找出全篇反复出现的完整短语，用来看「同一个东西是不是有好几种叫法」。

    直接用 4 字滑窗会把「招标代理机构」切成 招标代理 / 标代理机 / 代理机构
    三个碎片，模型看着一堆碎片根本判不出同义——必须先把碎片向左向右扩成
    出现次数稳定的最长串（2026-12-06 实测：给碎片的版本，精修一个字都没改）。
    """
    text = ''
    for s in written:
        for p in s.get('paragraphs') or []:
            text += re.sub(r'[^\u4e00-\u9fff]', '', p) + '｜'
    pos: dict[str, list[int]] = {}
    for i in range(len(text) - n + 1):
        g = text[i:i + n]
        if '｜' in g:
            continue
        pos.setdefault(g, []).append(i)

    def _extend(g: str) -> str:
        # 注意：pos 里只有 4 字串，扩出来的长串要用 text.count 现数，
        # 否则永远扩不动（2026-12-06 踩过：候选全是 4 字碎片）。
        cnt = text.count(g)
        for side in (0, 1):
            # 每侧最多扩两字：扩太多会把固定句式整句吞进来
            # （实测扩出过「核验责任人为评标委员会」这种非术语）。
            for _ in range(2):
                nxt: dict[str, int] = {}
                for i in [m.start() for m in re.finditer(re.escape(g), text)]:
                    j = i - 1 if side == 0 else i + len(g)
                    if 0 <= j < len(text) and text[j] != '｜':
                        nxt[text[j]] = nxt.get(text[j], 0) + 1
                if not nxt:
                    break
                ch = max(nxt.items(), key=lambda x: x[1])[0]
                cand = ch + g if side == 0 else g + ch
                if text.count(cand) == cnt:
                    g = cand
                else:
                    break
        return g

    top = sorted(((g, len(ix)) for g, ix in pos.items() if len(ix) >= min_freq),
                 key=lambda x: -x[1])[:120]
    full: dict[str, int] = {}
    for g, _ in top:
        w = _extend(g)
        full[w] = text.count(w)

    items = sorted(full.items(), key=lambda x: (-len(x[0]), -x[1]))
    out: list[tuple[str, int]] = []
    skip_head = '由的和与在对按经为是并及或其从向这那该本'
    for w, c in items:
        w = w.rstrip('在的了和与对按经为是并及或其从向这那该本由')
        if not w or w[0] in skip_head:   # 「由招标代理」这类前缀不是术语
            continue
        if re.search(r'(章|条第|条规定|执行$)', w):   # 章节引用不是术语
            continue
        if any(w in kept for kept, _ in out):
            continue
        out.append((w, c))
        if len(out) >= 24:
            break
    return out


def _numeric_lines(written: list[dict], limit: int = 50) -> list[str]:
    """抽出含数字的句子——金额、期限、份数、比例前后打架，都在这里面。"""
    out = []
    for s in written:
        for p in s.get('paragraphs') or []:
            for sent in re.split(r'[。；]', p):
                if re.search(r'\d', sent) and len(sent.strip()) > 12:
                    out.append(f'[{s["heading"][:8]}] {sent.strip()[:120]}')
    return out[:limit]


def _refine_global(topic: str, plan: dict, written: list[dict],
                   system: str = WRITER_SYSTEM) -> dict:
    """全篇整合精修（借鉴 AutoSurvey 的 Integration & Refinement 阶段）。

    分章写必然留下三类裂痕：同一对象几种叫法、两章对同一个数各说各的、
    章与章之间没有承接。这里一次性收口：
      · 术语统一 —— 自动替换（保守：只换长度≥4 且不是规范词子串的变体）
      · 数值冲突 —— 只报告，不自动改（改错一个金额比不改更糟）
      · 承接句   —— 自动补到章末（已有类似句子就不重复加）
    """
    nums = _numeric_lines(written)
    if not written:
        return {}
    # 不给模型「高频短语统计」——中文没有分词，n-gram 出来全是碎片，
    # 模型看着碎片判不出同义（实测给了碎片，精修一个字都没改）。
    # 改成给它各章开头：同义异写在同一篇里，看开头就够判断了。
    lead = []
    for s in written:
        head = (s.get('paragraphs') or [''])[0][:220]
        lead.append(f'【{s["heading"]}】{head}')
    user = (
        f'《{topic}》各章已分别写完，现在做全书整合。各章开头如下：\n'
        + '\n'.join(lead)
        + '\n\n含数字的句子（重点看金额、期限、份数、比例是否前后一致）：\n'
        + '\n'.join(nums)
        + '\n\n只输出 JSON：\n'
        '{"terms": [{"use": "规范写法", "drop": ["要替换掉的变体"]}], '
        '"conflicts": [{"where": "第X章与第Y章", "note": "什么不一致"}], '
        '"transitions": [{"chapter": "章节名", "sentence": "承接下文的过渡句，30 字内"}]}\n'
        'terms 只收真正指同一对象的写法，「系统」「设备」「单位」这类通用词不要动；'
        'transitions 只给确实需要衔接的章，最多 3 条；没有就输出空数组。'
    )
    data = _llm_json(system, user, cap=6000, temperature=0.2)
    if not data:
        _log('WARN refine empty result')
        return {}

    fixed = 0
    for fix in data.get('terms') or []:
        if not isinstance(fix, dict):
            continue
        use = str(fix.get('use') or '').strip()
        if len(use) < 3:
            continue
        for d in fix.get('drop') or []:
            d = str(d).strip()
            # 变体必须是独立词：比规范词短的子串一律不动，否则「机器人」会把
            # 「智能巡检机器人」改成「智能巡检智能巡检机器人」。
            if len(d) < 4 or d == use or d in use:
                continue
            for s in written:
                for k, p in enumerate(s.get('paragraphs') or []):
                    if d in p:
                        s['paragraphs'][k] = p.replace(d, use)
                        fixed += 1

    added = 0
    for tr in data.get('transitions') or []:
        if not isinstance(tr, dict):
            continue
        ch = str(tr.get('chapter') or '').strip()
        sent = str(tr.get('sentence') or '').strip()
        if not ch or not sent:
            continue
        for s in written:
            if s['heading'] != ch or not s.get('paragraphs'):
                continue
            # 末段常常是表题（「表4-2 …」），过渡句接在表题后面不成话，
            # 往前找最后一个像正文的段落。
            idx = len(s['paragraphs']) - 1
            while idx >= 0 and (len(s['paragraphs'][idx]) < 25
                                or re.match(r'^表\s*\d', s['paragraphs'][idx])):
                idx -= 1
            if idx < 0:
                break
            para = s['paragraphs'][idx]
            if sent[:12] in para:
                break
            s['paragraphs'][idx] = para.rstrip('。') + '。' + sent
            added += 1
            break

    conflicts = [c for c in (data.get('conflicts') or []) if isinstance(c, dict)]
    _log(f'REFINE terms_fixed={fixed} transitions={added} conflicts={len(conflicts)}')
    return {'term_fixed': fixed, 'transition_added': added,
            'conflicts': conflicts[:5]}


def _make_table(topic: str, section: dict, body: str) -> dict | None:
    """单独一次调用做表格。

    为什么不和正文一起出：正文几万字塞进 JSON 里，一个引号出错整章就废了
    （实测过，整章变成一段大括号）。表格单独生成，输出短、出错也只丢一张表。

    为什么要两次尝试：第一次按 3-6 列、3-8 行要，模型有时写得过满，
    JSON 被 max_tokens 截断；第二次收紧规格再来一次，成功率明显提高。
    """
    hint = section.get('table_hint') or ''
    tail = (
        '只输出 JSON，不要解释、不要代码围栏：\n'
        '{"caption": "表1 XXX", "columns": ["列1", "列2", "列3"], '
        '"rows": [["…", "…", "…"], ["…", "…", "…"]]}\n'
    )
    head = (
        f'为《{topic}》的「{section["heading"]}」一章设计一张表格。\n'
        + (f'表格主题：{hint}\n' if hint else '')
        + f'本章内容摘要：\n{body[:1500]}\n\n'
    )
    attempts = [
        (head + tail + '要求：3-6 列、3-8 行；单元格写具体内容（部门名、岗位、时限、'
                       '数值、分值），禁止「待定」「略」「视情况」「根据实际」；'
                       '表头要能看出每列是什么。'
                       '禁止出现「表号」「表格主题」「维度」「说明」这类**描述表格本身**的列：'
                       '这张表要直接给读者能用的事实（评分因素/分值/评分标准，'
                       '或指标/单位/数值/判据），不是表格目录。', 4000),
        # 第二次的收紧规格也要留够量：cap=1200 时思维链刚好吃满，
        # 拿回的是空字符串，等于这一章白丢一张表（2026-12-06 实测 3 章缺表）。
        (head + tail + '要求：控制在 3-5 行、3-4 列，单元格文字简短，'
                       '总长度不超过 500 字，确保 JSON 完整闭合。', 2400),
    ]
    for prompt, cap in attempts:
        try:
            raw = _llm('你只输出 JSON，不输出任何解释文字。', prompt,
                       max_tokens=cap, temperature=0.3)
        except Exception as e:
            progress(f'表格生成失败：{type(e).__name__}')
            continue
        data = _json_block(raw)
        t = _norm_table(data) if isinstance(data, dict) else None
        if t:
            return t
        if raw and not (raw.strip().startswith('{') and raw.strip().endswith('}')):
            progress('表格 JSON 不完整，正在重试…')
    return None


def write_section(topic: str, outline: dict, section: dict, evidence: list[dict],
                  prev_tail: str, words: int, system: str = WRITER_SYSTEM,
                  ledger: str = '', spec: dict | None = None) -> dict:
    """写一章：正文走纯文本，表格单独一次调用。"""
    spec_text = ''
    if spec and spec.get('constraints'):
        # 只带本章认领的编号；大纲没认领（covers 空）时全带——
        # 漏一条约束的代价比多写一句大。
        want = set(section.get('covers') or [])
        picked = [c for c in spec['constraints'] if not want or c['id'] in want]
        spec_text = '\n'.join(f'· {c["text"]}' for c in picked)
    text = _write_prose(topic, outline, section, evidence, prev_tail, words, system,
                        ledger=ledger, spec_text=spec_text)
    body = '\n\n'.join(_clean_prose(text, section['heading']))

    # 字数是硬指标：4000 字的稿子写成 1600 字，结构再对也不像话。
    # 但正文是空的时候不要「补写」——空正文上补写，模型拿不到本章要点，
    # 只会写出一段跑题文字，还白白多花一次调用（2026-12-06 实测）。
    if body.strip() and len(re.sub(r'\s', '', body)) < int(words * 0.6) and words >= 300:
        try:
            body = _expand(topic, section, body, words, system)
        except Exception:
            pass

    paras = _clean_prose(body, section['heading'])
    if not paras:
        # 模型偶发返回空（尤其「附则」这种短章）。补一次明确要求的重写，别让章节空着。
        progress(f'「{section["heading"]}」内容为空，重写一次…')
        try:
            body = _write_prose(topic, outline, section, evidence, prev_tail,
                                max(300, words), system, ledger=ledger,
                                spec_text=spec_text)
            paras = _clean_prose(body, section['heading'])
        except Exception:
            paras = []
    if not paras:
        # 宁可让调用方知道这章是空的，也不能把「（本章未能生成内容）」写进正式文件：
        # 用户拿到一份看着完整、翻开第 1 章写着「请补充」的招标文件，比拿到错误更糟。
        raise RuntimeError(f'empty_section:{section.get("heading") or ""}')

    # 交卷检查：把本章承诺的条目逐条判，漏了只补漏的那几项。
    # 没有这一步，前面把要点写得多具体都没人验收——这就是「写进提示词 ≠ 会做到」。
    items = _contract_items(section)
    coverage = {'items': len(items), 'missed': [], 'filled': False}
    if items and paras:
        try:
            missed = _judge_coverage(section, '\n\n'.join(paras), items)
        except Exception:  # noqa: BLE001
            missed = []
        if missed:
            progress(f'「{section["heading"]}」漏了 {len(missed)} 项，定点补写…')
            try:
                add = _fill_gaps(topic, section, '\n\n'.join(paras), missed)
            except Exception:  # noqa: BLE001
                add = ''
            if add:
                merged = _clean_prose('\n\n'.join(paras) + '\n\n' + add,
                                      section['heading'])
                if merged:
                    paras = merged
                    coverage['filled'] = True
            coverage['missed'] = missed

    table = None
    if section.get('need_table') or section.get('table_hint'):
        table = _make_table(topic, section, body)
        if table and table.get('caption'):
            # 正文里如果已经把表题写了一遍，去掉，免得文档里出现两行表题
            cap = table['caption'].strip()
            paras = [p for p in paras if p.strip() != cap]
    return {'paragraphs': paras, 'table': table,
            'need_table': bool(section.get('need_table')),
            'coverage': coverage}


# ── 逐章落盘与断点续写 ───────────────────────────────────────────────
# 六章跑四到八分钟，中途断一次（限流、服务重启、用户关页面）整篇重来，
# 这是「长文档不敢用」的头号原因。每写完一章就落盘，重跑只补没写成的章。
DRAFT_DIR = os.path.join(config.KB_AGENT_HOME, 'drafts')


def _draft_key(topic: str, title: str, template_id: str | None,
               secs: list[dict]) -> str:
    raw = '|'.join([topic, title or '', template_id or '',
                    *[str(s.get('heading') or '') for s in secs]])
    return hashlib.sha1(raw.encode('utf-8')).hexdigest()[:12]


def load_draft(key: str) -> dict:
    try:
        with open(os.path.join(DRAFT_DIR, f'{key}.json'), encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def save_draft(key: str, *, topic: str, plan: dict, written: list[dict],
               failed: list[str]) -> None:
    """原子写：临时文件改名，写到一半崩了也不会拿半截文件盖掉好稿子。"""
    try:
        os.makedirs(DRAFT_DIR, exist_ok=True)
        path = os.path.join(DRAFT_DIR, f'{key}.json')
        tmp = path + '.tmp'
        data = {'topic': topic, 'title': plan.get('title') or '',
                'subtitle': plan.get('subtitle') or '',
                'outline': plan.get('sections') or [],
                'sections': written, 'failed': failed,
                'updated': time.strftime('%F %T')}
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
        _prune_drafts()
    except Exception as e:  # noqa: BLE001
        _log(f'DRAFT save failed {key}: {type(e).__name__}: {e}')


def _prune_drafts(keep: int = 40) -> None:
    try:
        files = [os.path.join(DRAFT_DIR, f) for f in os.listdir(DRAFT_DIR)
                 if f.endswith('.json')]
        if len(files) <= keep:
            return
        files.sort(key=lambda f: os.path.getmtime(f))
        for f in files[:-keep]:
            os.remove(f)
    except Exception:  # noqa: BLE001
        pass


def _spec_has_content(spec: dict) -> bool:
    """确认单至少要有实质内容，模型返回全空字段时视为不可用。"""
    if not spec:
        return False
    text_keys = ('doctype', 'template', 'subject', 'title', 'audience', 'purpose')
    return any(str(spec.get(k) or '').strip() for k in text_keys) or any(
        spec.get(k) for k in ('constraints', 'assumptions', 'clarify'))


def generate(topic: str, *, template_id: str | None = None,
             outline: list | None = None, title: str = '', subtitle: str = '',
             target_words: int = 6000, author: str = '', date_text: str = '',
             style: str | None = None, filename: str = '',
             outline_only: bool = False, rewrite_sections: list | None = None,
             fresh: bool = False, spec: dict | None = None,
             need_only: bool = False) -> dict:
    """生成（或只规划）一篇长文档。返回 {ok, outline?, path?, report?}。

    spec 是需求规格书（need_spec.parse_need 的产物）：给了就直接用，
    没给就先从 topic 里解析。need_only=True 时只回确认单不写文档，
    用户看一眼「理解对不对」再决定要不要开写。
    """
    topic = (topic or '').strip()
    if not topic:
        raise ToolError('请说明要写什么主题')

    # 用户给了大纲 = 想清楚了，不再解析需求（也省一次模型调用）。
    if spec is None:
        if outline:
            spec = {}
        else:
            progress('先确认需求…')
            try:
                spec = NS.parse_need(topic, template_hint=(template_id or ''))
            except model_port.ModelPortNotConfigured as e:
                _log(f'ERROR parse_need {type(e).__name__}: {e}')
                raise ToolError(
                    f'模型端口尚未配置，无法解析需求并生成确认单：{e}') from e
            except Exception as e:  # noqa: BLE001
                _log(f'ERROR parse_need {type(e).__name__}: {e}')
                spec = {}
    if need_only:
        if not spec or not _spec_has_content(spec):
            raise ToolError('没能解析出需求规格（模型不可用或未返回有效结果），'
                            '无法生成确认单；请稍后重试，或直接传 need_spec。')
        return {'ok': True, 'spec': spec, 'report': NS.render_card(spec),
                'note': '确认无误就再次调用并传 need_spec（可改），'
                        '或直接说「开始写」；不对的地方改完再传回来。'}

    tpl = None
    if template_id:
        from kb_core.tools.doc_template import find_template
        tpl = find_template(template_id)

    progress('正在检索知识库素材…')
    evidence = gather_evidence(
        topic, extra_queries=[s.get('heading') for s in (outline or [])][:2])

    # 用户已经给了大纲就直接用，不再问模型
    if outline:
        secs = []
        for s in outline:
            if isinstance(s, str):
                s = {'heading': s}
            if not isinstance(s, dict):
                continue
            head = str(s.get('heading') or '').strip()
            if not head:
                continue
            try:
                w = int(s.get('words') or 0)
            except (TypeError, ValueError):
                w = 0
            secs.append({'heading': head,
                         'level': max(1, min(int(s.get('level') or 1), 3)),
                         'brief': str(s.get('brief') or ''),
                         'words': max(0, min(w, 4000)),
                         'need_table': bool(s.get('need_table')),
                         'table_hint': str(s.get('table_hint') or '')[:120]})
        if not secs:
            raise ToolError('outline 里没有有效章节')
        plan = {'title': title or topic, 'subtitle': subtitle, 'sections': secs}
    else:
        # 模板自带章节骨架时直接采用，不再让模型出一份大纲写进工具参数：
        # 实测模型会把整段需求 + 六章大纲塞进 outline 参数，撞上输出上限被截断，
        # 参数变成非法 JSON，整次调用白跑（2026-12-05 连续失败三次）。
        tpl_secs = (tpl or {}).get('outline') or []
        if tpl_secs:
            progress('套用模板章节骨架…')
            base_total = sum(int(x.get('words') or 0) for x in tpl_secs) or 0
            scale = 1.0
            if base_total > 0 and target_words > 0:
                scale = max(0.6, min(2.0, target_words / base_total))
            plan = {
                'title': (title.strip() if title and title.strip()
                          else (tpl.get('name') or topic)),
                'subtitle': subtitle,
                'sections': [{
                    'heading': str(x.get('heading') or '').strip(),
                    'level': int(x.get('level') or 1),
                    'brief': str(x.get('guide') or '').strip(),
                    'words': int(round(int(x.get('words') or 0) * scale)) or 800,
                    'need_table': ('表' in str(x.get('guide') or '')
                                   or '清单' in str(x.get('guide') or '')),
                    'table_hint': str(x.get('table_hint') or ''),
                } for x in tpl_secs if str(x.get('heading') or '').strip()],
            }
        else:
            progress('正在规划大纲…')
            plan = make_outline(topic, tpl, evidence, target_words, spec=spec)
            if title and title.strip():
                plan['title'] = title.strip()

    if outline_only:
        return {'ok': True, 'outline': plan, 'spec': spec or {},
                'evidence_count': len(evidence),
                'note': '这是大纲。确认后把 sections 作为 outline 传回来即可写正文。'}

    # 按文种加载写作技能，注入到每一章的写作提示里。
    # 这是「像内行」的关键：同一个模型，读过《制度起草》和没读过，写出的条款差一个档次。
    # 单位长期记忆：落款/日期/文号缺省值，以及「简称统一用××」这类约定（Q-13）
    try:
        from kb_core import profile as _P
        _d = _P.defaults(author=author, date_text=date_text)
        author, date_text = _d['author'], _d['date_text']
    except Exception:  # noqa: BLE001
        _P = None

    writer_system = WRITER_SYSTEM
    try:
        if _P is not None:
            _hint = _P.writing_hint()
            if _hint:
                writer_system = WRITER_SYSTEM + '\n\n' + _hint
    except Exception:  # noqa: BLE001
        pass
    # 先注入「大师范」写法标准：反例/正例对照比抽象要求管用，
    # 同一个模型读过与没读过，写出来的条款差一个档次。
    try:
        from kb_core.tools.doc_skill import master_style
        ms = master_style()
        if ms:
            writer_system = (WRITER_SYSTEM + '\n\n以下是本单位正式文稿的写法标准，'
                             '反例是绝对不能出现的写法，正例是要靠拢的写法：\n' + ms)
    except Exception:
        pass
    try:
        from kb_core.tools.doc_skill import skill_for_doctype
        skill = skill_for_doctype((template_id or '').strip())
        if skill:
            writer_system = (WRITER_SYSTEM + '\n\n以下是你必须遵守的专业写作规范，'
                             '结构、体例、用语都要照它来：\n' + skill)
            progress(f'已加载写作技能：{template_id}')
    except Exception:
        pass

    secs = plan['sections']
    budget = max(1200, int(target_words))

    # 按模板给的配比分字数；没给的章节均分剩下的额度。
    # 不这么分，写着写着就变成「总则」占两页、「管理内容」一笔带过。
    fixed_sum = sum(s['words'] for s in secs if s['words'])
    flexible = [s for s in secs if not s['words']]
    share = max(200, (budget - fixed_sum) // len(flexible)) if flexible else 0

    written = []
    failed: list[str] = []
    prev_tail = ''
    ledger_lines: list[str] = []   # 已写章节的交接卡，逐章累积，注入下一章
    table_count, table_missing = 0, []
    cov_items, cov_missed, cov_filled, cov_gap_note = 0, 0, 0, []
    reuse_n = 0

    # 断点续写：同主题 + 同批章节标题 → 复用已落盘的章节。
    # 用户重跑往往只是因为某章空着，不该把写好的五章再花五分钟重写一遍。
    dkey = _draft_key(topic, plan.get('title') or '', template_id, secs)
    reuse: dict[str, dict] = {}
    redo = {str(h).strip() for h in (rewrite_sections or []) if str(h).strip()}
    if redo:
        progress(f'按要求重写 {len(redo)} 章：{"、".join(sorted(redo))}')
    if not fresh:
        for sv in load_draft(dkey).get('sections') or []:
            h = str(sv.get('heading') or '')
            if h and sv.get('paragraphs') and h not in redo:
                reuse[h] = sv

    # ---- 章节并发（Q-17）------------------------------------------------
    # 串行写 6 章要 3-5 分钟，用户全程干等。各章之间其实没有硬依赖，
    # 唯一的软依赖是「上一章结尾」和「已写章节交接卡」——所以按批并发：
    # 同一批 3 章共用「上一批最后一段 + 上几批的交接卡」，批内互不干扰，
    # 批间仍然后接前，跨章承接不会因为并发丢掉。
    # 限流：默认 3 路（RAG_LONGDOC_CONCURRENCY 可调，1=退回串行）。
    try:
        concurrency = int(os.environ.get('RAG_LONGDOC_CONCURRENCY', '3') or 3)
    except ValueError:
        concurrency = 3
    concurrency = max(1, min(concurrency, 6))

    # 子线程默认拿不到进度出口（ContextVar 不跨线程），这里把出口抄过去，
    # 否则并发写的时候前端进度条会卡住不动。
    _sink = None
    try:
        from kb_core.tools import registry as _reg
        _sink = _reg._progress_var.get(None)
    except Exception:  # noqa: BLE001
        _sink = None

    def _write_one(i: int, sec: dict, tail: str, ledger_text: str) -> dict:
        words = sec['words'] or share or max(250, budget // max(1, len(secs)))
        if _sink is not None:
            try:
                from kb_core.tools import registry as _reg2
                _reg2.set_progress_sink(_sink)
            except Exception:  # noqa: BLE001
                pass
        saved = reuse.get(sec['heading'])
        if saved:
            progress(f'续写 {i}/{len(secs)}：{sec["heading"]}（复用已写稿）')
            return {'reuse': True,
                    'piece': {'paragraphs': saved['paragraphs'],
                              'table': saved.get('table'),
                              'need_table': bool(sec.get('need_table'))}}
        tag = '（含表格）' if sec.get('need_table') else ''
        progress(f'撰写 {i}/{len(secs)}：{sec["heading"]}{tag}')
        sec_ev = gather_section_evidence(topic, sec)
        merged, seen = [], set()
        for it in list(sec_ev) + list(evidence):
            k = str(it.get('text') or '')[:50]
            if not k or k in seen:
                continue
            seen.add(k)
            merged.append(it)
        merged = merged[:8]
        try:
            piece = write_section(topic, plan, sec, merged, tail, words,
                                  writer_system, ledger=ledger_text, spec=spec)
        except Exception as e:  # noqa: BLE001
            # 这一章没写成：记录下来，继续写别的章，最后如实告知调用方。
            # 绝不留「本章生成失败」这种字条在正式文件里。
            return {'error': f"{sec['heading']}（{type(e).__name__}: {e}）",
                    'piece': {'paragraphs': [], 'table': None,
                              'need_table': bool(sec.get('need_table'))}}
        return {'piece': piece}

    from concurrent.futures import ThreadPoolExecutor

    for start in range(0, len(secs), concurrency):
        batch = secs[start:start + concurrency]
        ledger_text = '\n'.join(ledger_lines)
        if len(batch) == 1:
            results = [_write_one(start + 1, batch[0], prev_tail, ledger_text)]
        else:
            with ThreadPoolExecutor(max_workers=len(batch),
                                    thread_name_prefix='sec') as ex:
                futs = [ex.submit(_write_one, start + k + 1, sec,
                                  prev_tail, ledger_text)
                        for k, sec in enumerate(batch)]
                results = [f.result() for f in futs]      # 按章节顺序收

        for k, (sec, res) in enumerate(zip(batch, results)):
            i = start + k + 1
            if res.get('error'):
                failed.append(res['error'])
            piece = res['piece']
            if res.get('reuse'):
                reuse_n += 1
            paras = piece['paragraphs']
            cov = piece.get('coverage') or {}
            cov_items += cov.get('items') or 0
            if cov.get('missed'):
                cov_missed += len(cov['missed'])
                cov_gap_note.append(f"{sec['heading']}（{len(cov['missed'])} 项）")
            if cov.get('filled'):
                cov_filled += 1
            written.append({'heading': sec['heading'], 'level': sec['level'],
                            'paragraphs': paras, 'table': piece.get('table')})
            if piece.get('table'):
                table_count += 1
            elif piece.get('need_table'):
                table_missing.append(sec['heading'])
            if paras:
                prev_tail = paras[-1]
                ledger_lines.append(f'· {sec["heading"]}：{paras[0][:100]}')
        # 每批写完落一次盘：进程被杀、限流、用户关页面，重跑只补缺的章
        save_draft(dkey, topic=topic, plan=plan, written=written, failed=failed)

    # 全篇整合精修：分章写留下的裂痕（几种叫法、数不一致、章间没承接），在这里收口。
    progress('全篇整合精修（术语 / 数值 / 承接）…')
    refine: dict = {}
    try:
        refine = _refine_global(topic, plan, written, writer_system)
    except Exception as e:  # noqa: BLE001
        refine = {'error': f'{type(e).__name__}: {e}'}
    if refine.get('term_fixed') or refine.get('transition_added'):
        save_draft(dkey, topic=topic, plan=plan, written=written, failed=failed)

    progress('合并成文并排版…')
    from kb_core.tools.doc_write import build_document, save_document
    builder, n = build_document(
        plan['title'], written,
        subtitle=plan.get('subtitle') or '',
        author=author, date_text=date_text,
        style=style or (tpl.get('style') if tpl else 'default'),
        toc=bool(tpl.get('toc', True)) if tpl else True,
        cover=bool(tpl.get('cover', True)) if tpl else True)
    path = save_document(builder, plan['title'], filename)

    # 交付前质检：能机器改的（标点、空格、错字、全角数字）当场改掉，
    # 改不了的（编号跳号、缺表、内容偏短）写进报告让用户看见。
    progress('交付前质检…')
    qc = {}
    try:
        from kb_core.tools.doc_check import check_document
        qc = check_document(path, doc_type=(template_id or ''), fix=True,
                            out_path=path)
    except Exception as e:
        qc = {'error': f'{type(e).__name__}: {e}'}

    total_chars = sum(len(p) for s in written for p in s['paragraphs'])
    score = qc.get('score_after', qc.get('score'))

    # 引用标准核验（Q-12）：标准号最容易「写对格式、背错年份」。
    # 联网失败只记「未核实」，绝不当成引用错误。
    std = {}
    if os.environ.get('RAG_VERIFY_STANDARDS', '1') not in ('0', 'false', 'no'):
        try:
            progress('核对引用标准是否现行…')
            from kb_core.tools.doc_check import check_standard_refs
            paras = [{'i': i, 'text': t} for i, t in enumerate(
                p for sec in written for p in sec['paragraphs'])]
            _issues = []          # 这里只要统计结论，问题由 long_doc 自己报
            std = check_standard_refs(paras, _issues, online=True, limit=8)
        except Exception as e:  # noqa: BLE001
            std = {'total': 0, 'verified': False,
                   'note': f'标准核验未完成（{type(e).__name__}）'}

    # 需求核对：用户提的每条硬要求，逐条看正文里到底落了没有。
    # 前面的「要点核对」查的是我给自己定的 brief，这一层查的是**用户原话**——
    # 两个不是一回事，用户只认后者。
    need_cov: list[dict] = []
    if spec and spec.get('constraints'):
        try:
            full_text = '\n'.join(p for s in written for p in s['paragraphs'])
            need_cov = NS.check_coverage(spec, full_text)
        except Exception as e:  # noqa: BLE001
            _log(f'ERROR check_coverage {type(e).__name__}: {e}')

    lines = [f'已生成《{plan["title"]}》',
             f'文件：{path}',
             f'章节 {n} 个，正文约 {total_chars} 字，表格 {table_count} 张，'
             f'引用素材 {len(evidence)} 条']
    if spec and spec.get('doctype'):
        lines.append(f'按你的要求写成{spec["doctype"]}'
                     + (f'（{spec["subject"]}）' if spec.get('subject') else ''))
    if need_cov:
        lines.append(NS.summarize(spec, need_cov))
        for c in need_cov:
            if not c.get('covered'):
                lines.append(f'  ✗ {c["id"]} {c["text"]}')
    if score is not None:
        lines.append(f'质检：{score} 分'
                     + (f'（原文 {qc.get("score")} 分，已自动修复 {qc.get("fix_count", 0)} 处）'
                        if qc.get('fixed_path') else '（无可机器修复的问题）'))
        rest = [i for i in qc.get('issues') or [] if i.get('severity') in ('blocker', 'high')]
        if rest:
            lines.append('需要人工看一眼：')
            for it in rest[:5]:
                loc = f'段{it["para"] + 1}' if it.get('para', -1) >= 0 else '全文'
                lines.append(f'  - [{loc}] {it["detail"]}')
    if cov_items:
        line = f'要点核对：{cov_items} 项承诺，落空 {cov_missed} 项'
        if cov_filled:
            line += f'（{cov_filled} 章已定点补写）'
        lines.append(line)
        if cov_gap_note:
            lines.append('补写后仍可能偏薄的章：' + '、'.join(cov_gap_note))
    if std.get('note'):
        lines.append(std['note'])
        for it in (std.get('items') or []):
            if it.get('state') in ('废止', '被代替', '查无'):
                lines.append(f'  ✗ {it["code"]}：{it.get("note") or it["state"]}')
    if refine.get('term_fixed') or refine.get('transition_added'):
        lines.append(f'全篇整合：术语统一 {refine.get("term_fixed", 0)} 处，'
                     f'补承接句 {refine.get("transition_added", 0)} 条')
    for c in refine.get('conflicts') or []:
        lines.append(f'⚠ 数值可能前后不一致（未自动改，请人工核）：'
                     f'{c.get("where") or ""} {c.get("note") or ""}')
    if table_missing:
        lines.append('以下章节计划排表格但模型没给出合格内容（可能偏空或太少）：'
                     + '、'.join(table_missing))
    if qc.get('error'):
        lines.append(f'（质检未完成：{qc["error"]}）')

    if reuse_n:
        lines.append(f'续写：{reuse_n}/{len(secs)} 章复用上次落盘的稿件，'
                     '只有没写成的章重跑了')
    if failed:
        lines.insert(0, f'⚠ 有 {len(failed)} 章没写成，文件内容不全，不要直接交付：'
                        + '；'.join(failed[:5]))
        lines.insert(1, '（已写好的章会复用；直接再说一次「继续写」即可只补这几章，'
                        '也可以用 rewrite_sections 点名重写某几章）')

    return {'ok': True, 'path': path, 'title': plan['title'],
            'sections': n, 'chars': total_chars,
            'failed': failed, 'reused': reuse_n,
            'tables': table_count, 'evidence_count': len(evidence),
            'spec': spec or {}, 'need_coverage': need_cov,
            'quality': {'score': score, 'issues': len(qc.get('issues') or []),
                        'fixed': qc.get('fix_count', 0),
                        'standards': std.get('note') or '',
                        'standards_problems': len(std.get('problems') or [])},
            'report': '\n'.join(lines)}
