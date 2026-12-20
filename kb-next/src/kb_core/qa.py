# 由 scripts/extract_kb_core.py 从 rag-stack/qa_engine.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""知识库问答与素材汇编引擎。

与旧 insights.agent_answer 的差别：
- 旧实现是「抽取式」：把最相似的一两段原文拼成一段话，不做综合；
- 本实现先做混合检索 + 去重/多样性，再把证据交给 LLM 合成，
  强制每条结论标注 [n] 引用，证据不足则明确拒答；
  支持多轮上下文、文档类型过滤、追问建议，以及「素材汇编」模式。

对外只暴露 answer() / materials()；任何 LLM 异常都会回退到抽取式，保证不 500。
"""
import json
import os
import re
import time

from kb_core import config, model_port
from kb_core import rag_utils as ru

MAX_EVIDENCE = 14
PER_SOURCE = 2

SYSTEM_ANSWER = """你是企业知识库的问答助手。规则：
1. 只能依据「证据」中的内容作答，不得引入外部知识或编造。
2. 每个结论后面必须标注来源编号，如 [1]、[2][3]；编号必须来自给出的证据。
3. 若证据不足以回答，直接说明「知识库中没有足够信息回答该问题」，并指出缺少什么；
   但**证据里确实有这个数字/事实时，第一句就要给出来**——不许先说「没有直接给出」
   再在后面补上（实测这种自相矛盾的答法会把用户带偏），更不许把别处的数字冒充。
4. 回答用中文，先给结论，再给要点；能分条就分条，避免空话套话。
5. 引用的数字、单位、专有名词必须与原文一致，不得改写。
"""

SYSTEM_MATERIALS = """你是企业写作助手，负责从知识库证据中整理写作素材。规则：
1. 只能使用「证据」中的内容，不得编造；每条要点后标注 [n]。
2. 输出 JSON，结构：
{"title":"建议标题","outline":[{"section":"章节名","points":["要点(含[n]引用)"],"citations":[编号]}],
 "facts":["可引用的关键事实/数据(含[n])"],"gaps":["证据不足、需要补充的资料"]}
3. 章节顺序符合正式技术文件习惯（背景/目标、现状与问题、总体方案、技术要求、实施计划、保障措施等）。
4. 只输出 JSON，不要任何解释文字。
"""


def _norm_filters(filters):
    f = filters or {}
    exts = f.get('ext') or f.get('exts') or []
    if isinstance(exts, str):
        exts = [x.strip() for x in exts.split(',') if x.strip()]
    exts = [('.' + x.lower().lstrip('.')) for x in exts if x]
    path = (f.get('path') or '').strip()
    return {'exts': exts, 'path': path}


def _pass_filter(source, flt):
    s = (source or '').lower()
    if flt['exts'] and not any(s.endswith(e) for e in flt['exts']):
        return False
    if flt['path'] and flt['path'].lower() not in s:
        return False
    return True


def retrieve(query, k=8, filters=None, per_source=PER_SOURCE):
    """混合检索 + 过滤 + 来源多样性。返回证据列表（含 n 编号）。"""
    from kb_core import retrieval as hybrid_search
    flt = _norm_filters(filters)
    # 有类型/路径过滤时, 先取更大的候选池, 否则过滤后可能一条不剩
    want = max(k * 8, 60) if (flt['exts'] or flt['path']) else max(k * 4, 20)
    try:
        rs = hybrid_search.search_hybrid(query, want)
    except Exception as e:
        ru.log.warning('qa 检索失败, 回退向量: %s', e)
        from kb_core import wiki_engine as wiki
        rs = wiki.search(query, want)

    out, per = [], {}
    seen_text = set()
    for r in rs:
        src = r.get('source') or ''
        if not _pass_filter(src, flt):
            continue
        txt = (r.get('text') or '').strip()
        if not txt or txt[:60] in seen_text:
            continue
        if per.get(src, 0) >= per_source:
            continue
        per[src] = per.get(src, 0) + 1
        seen_text.add(txt[:60])
        sim = r.get('vec_score')
        if sim is None:
            try:
                sim = 1 - float(r.get('score') or 1)
            except (TypeError, ValueError):
                sim = 0.0
        out.append({
            'n': len(out) + 1,
            'source': src,
            'source_name': os.path.basename(src),
            'text': txt,
            'similarity': round(float(sim) * 100, 1),
            'kw_score': r.get('kw_score'),
            'matched': r.get('matched'),
        })
        if len(out) >= k:
            break
    return out


NO_THINK = {'thinking': {'type': 'disabled'}}


def rewrite_query(q, history):
    """多轮对话里把"它/这个项目"等指代补全成可独立检索的查询。"""
    if not history:
        return q
    try:
        h = '\n'.join(f"{'用户' if m['role'] == 'user' else '助手'}：{m['content'][:200]}"
                       for m in history[-4:])
        txt = model_port.chat(
            [{'role': 'system',
              'content': '把用户最后一句话改写成一个独立、明确的检索查询：补全指代对象和上下文主题，'
                         '保留原有术语，不要回答问题，只输出这一句查询。'},
             {'role': 'user', 'content': f'对话：\n{h}\n\n最后一句：{q}'}],
            temperature=0.1, max_tokens=120, extra=NO_THINK)
        rq = (txt or '').strip().strip('"').strip('“”').splitlines()[0][:150]
        return rq or q
    except Exception as e:
        ru.log.warning('qa 查询改写失败: %s', e)
        return q


def rerank(query, evidence, keep=8):
    """用模型对候选证据做一次相关性重排（关闭思考链，约 1-2 秒）。

    混合检索只做融合排序，前 10 条常混入不相关段落；这里把候选交给模型排序，
    只保留最相关的 keep 条。失败时原样返回，不影响主流程。
    """
    if len(evidence) <= keep:
        return evidence
    cand = evidence[:14]
    listing = '\n'.join(
        f"[{e['n']}] {e['source_name']} | {e['text'][:110].replace(chr(10), ' ')}"
        for e in cand)
    try:
        txt = model_port.chat(
            [{'role': 'system',
              'content': '你是检索结果重排器。按与问题的相关性给编号排序，只输出编号，'
                         '用逗号分隔，从最相关到最不相关，不要解释。'},
             {'role': 'user', 'content': f'问题：{query}\n\n候选：\n{listing}'}],
            temperature=0.0, max_tokens=80, extra=NO_THINK)
        order = [int(x) for x in re.findall(r'\d+', txt or '')]
        seen, ranked = set(), []
        by_n = {e['n']: e for e in cand}
        for n in order:
            if n in by_n and n not in seen:
                seen.add(n)
                ranked.append(by_n[n])
        for e in cand:
            if e['n'] not in seen:
                ranked.append(e)
        rest = evidence[14:]
        return (ranked + rest)[:keep]
    except Exception as e:
        ru.log.warning('qa 重排失败, 保持原序: %s', e)
        return evidence[:keep]


_TERM_RE = re.compile(r'[\w\u4e00-\u9fa5]{2,}')
# 虚词不参与打分：否则「是多少」这类词在任何段落里都命中，窗口乱跳
_STOP_CH = set('的了着吗呢吧啊呀是多少几哪怎么如何请问一下这那些个我你他它')


def _query_terms(query, max_n=4):
    """把问句切成 2~4 字片段当关键词（中文没有空格，不能按词切）。

    为什么不用「按标点切」：一句话往往就是一个长串，整串去匹配正文永远 0 命中，
    实测就是这么退化回「一律砍前 700 字」的。
    """
    out = set()
    for run in _TERM_RE.findall(query or ''):
        for n in range(2, max_n + 1):
            for i in range(len(run) - n + 1):
                frag = run[i:i + n]
                if all(ch in _STOP_CH for ch in frag):
                    continue
                out.add(frag)
    return out


def _clip_to_query(text, query, limit=700):
    """长证据按【问句里出现的词】取窗口，而不是一律砍前 700 字（Q-61）。

    2026-12-06 实测：问「课题二经费是多少」，检索到的表格块里「课题二…596万元」
    在**第 730 个字符**上，而证据按 `text[:700]` 截断 —— 检索捞到了、模型看不见，
    于是答「知识库中没有足够信息」。截断位置决定「答对答不对」，这是最阴的一种不准。
    """
    text = text or ''
    if len(text) <= limit:
        return text
    terms = _query_terms(query)
    if not terms:
        return text[:limit]
    best, best_score = 0, -1
    stride = max(limit // 4, 1)
    last = max(len(text) - limit, 0)
    # 一定要把「最后一个窗口」算进来：按步长走会跳过结尾，而数字常在结尾
    # （实测 1044 字的长块，596 在 1038 位，步长 175 根本走不到）
    starts = list(range(0, last + 1, stride))
    if starts[-1] != last:
        starts.append(last)
    for start in starts:
        win = text[start:start + limit]
        # 片段越长越具体，按长度加权，避免「项目」「多少」这类泛词带偏窗口
        score = sum(len(t) * win.count(t) for t in terms)
        if score > best_score:
            best, best_score = start, score
    if best_score <= 0:
        return text[:limit]
    # 把命中最重的那个片段挪到窗口中间，前后都有上下文（而不是贴在窗口边上）
    win = text[best:best + limit]
    pivot, weight = -1, 0
    for t in terms:
        i = win.find(t)
        if i >= 0 and len(t) > weight:
            pivot, weight = i, len(t)
    if pivot >= 0:
        start2 = max(0, min(best + pivot - limit // 2, last))
        return ('…' + text[start2:start2 + limit]) if start2 else text[:limit]
    return ('…' + win) if best else text[:limit]


def _evidence_block(evidence, query=''):
    lines = []
    for e in evidence:
        lines.append(f"[{e['n']}] 来源：{e['source']}\n"
                     f"{_clip_to_query(e['text'], query)}")
    return '\n\n'.join(lines)


def _extractive(query, evidence):
    top = evidence[0]
    txt = (f'根据知识库中与「{query}」最相关的 {len(evidence)} 条证据：\n\n'
           f'{top["text"][:400]} [1]\n')
    if len(evidence) > 1:
        txt += f'\n《{evidence[1]["source_name"]}》中也提到：{evidence[1]["text"][:300]} [2]\n'
    return txt


def _followups(query, evidence, limit=3):
    """追问建议：优先让模型给，失败则用模板。"""
    try:
        msg = (f'用户问题：{query}\n可用资料标题：'
               + '、'.join(sorted({e["source_name"] for e in evidence})[:6])
               + '\n请给出3个用户可能继续追问的问题，每行一个，不要编号，不要解释。')
        txt = model_port.chat([{'role': 'user', 'content': msg}], temperature=0.4,
                              max_tokens=180, extra={'thinking': {'type': 'disabled'}})
        items = [x.strip(' -•\t') for x in (txt or '').splitlines() if x.strip()]
        items = [x for x in items if 4 <= len(x) <= 60][:limit]
        if items:
            return items
    except Exception:
        pass
    return [f'{query}的具体要求有哪些？', f'{query}涉及哪些单位？', f'{query}有哪些相关文件？'][:limit]


# --- 「知识库自己有多大 / 入库到哪了」这类元问题 -----------------------------
# 2026-12-06 实测：问「知识中枢现在有多少份资料」，检索把**以前的对话记录**当成
# 证据捞出来，答成「根据检索到的 3 条证据…[12-05 15:51] 用户：知识库里现在有多少
# 资料？」——用户问的是系统状态，系统却在翻旧账。这类问题不该走检索，直接数。
_META_RE = re.compile(
    r'(?:知识库|知识中枢|索引|资料库|文档库|向量库|语料)(?:现在|目前|一共)?'
    r'[^。？?！!]{0,14}?(?:多少|几份|几个|多大|规模|进度|还差|还剩|剩多少|到哪)'
    r'|(?:多少|几)(?:份|篇|个)(?:资料|文档|文件)'
    r'|入库(?:进度|还剩|还差|到哪)'
    r'|OCR(?:队列|进度|还剩|还差|识别)'
    r'|(?:扫描件|扫描文档)[^。？?！!]{0,10}?(?:多少|还剩|剩)')
# 带这些词的其实是在问**内容**（知识库里关于XX的要求有哪些），不能当元问题答总数
_META_NEG = re.compile(r'关于|有关|涉及|哪些|是什么|怎么|如何|为什么')


def meta_answer(query, t0=None):
    """整库统计类问题直接答数字。返回 None 表示「不是这类问题」，交给正常检索。"""
    q = (query or '').strip()
    if not q or not _META_RE.search(q) or _META_NEG.search(q):
        return None
    t0 = t0 or time.time()
    lines = ['知识库现状（实时统计，不是从资料里检索出来的）：']
    try:
        from kb_core import stats
        inv = stats.inventory()
        cnt = inv.get('counts') or {}
        lines.append('· 工作文档 %d 份：已入库 %d 份、待处理 %d 份、失败 %d 条'
                     % (inv.get('total') or 0, cnt.get('completed') or 0,
                        cnt.get('pending') or 0, cnt.get('failed') or 0))
    except Exception as e:                      # noqa: BLE001
        lines.append('· 工作文档统计暂时取不到（%s）' % type(e).__name__)
    try:
        from kb_core import wiki_engine as wiki_engine
        ws = wiki_engine.stats()
        lines.append('· 向量库 %d 个来源 / %d 个检索块'
                     % (int(ws.get('sources') or 0), int(ws.get('chunks') or 0)))
    except Exception as e:                      # noqa: BLE001
        lines.append('· 向量库统计暂时取不到（%s）' % type(e).__name__)
    try:
        from kb_core.tools import ocr_eta
        queue = ru.read_json(os.path.join(config.KB_DATA_ROOT, 'ocr_queue.json'), {}) or {}
        items = queue.get('items') or {}
        states = [ru.read_json(os.path.join(config.KB_DATA_ROOT, 'bulk_ingest_state.shard%d.json' % i), {})
                  for i in (0, 1)]
        est = ocr_eta.estimate(states, items, max_pages=config.KB_OCR_MAX_PAGES)
        lines.append('· 扫描件队列还剩 %d 份、约 %d 页；%s'
                     % (est['pending_files'], est['pending_pages'],
                        ocr_eta.describe(est)))
    except Exception as e:                      # noqa: BLE001
        lines.append('· 扫描件队列进度暂时取不到（%s）' % type(e).__name__)
    return {'ok': True, 'query': q, 'answer': '\n'.join(lines),
            'evidence': [], 'confidence': 1.0, 'mode': 'meta',
            'insufficient': False, 'followups': ['扫描件队列还有多久跑完',
                                                 '哪些文件入库失败了'],
            'elapsed_ms': round((time.time() - t0) * 1000, 1)}


SYSTEM_PROVIDED = """本次提问带有用户自己提供的资料（标记为「你提供的资料」，编号排在最前）。
补规则：
6. 「你提供的资料」优先级最高：能从中回答/取材的，必须以它为准，不能改用别处的说法；
   与知识库证据冲突时，明确写出「你的资料写 X，知识库写 Y」，不要擅自替用户选一个。
7. 用户说要「写/起草/整理成」某个体裁时，就按该体裁直接写成文（通知/方案/纪要/报告等），
   以你提供的资料为主干、知识库证据为补充；仍然逐条标 [n]，没依据的地方直说。
"""


def _trace_step(trace, name, t, detail, status='ok'):
    trace.append({'name': name, 'status': status,
                  'ms': int((time.time() - t) * 1000), 'detail': detail})


def _norm_provided(provided):
    """把 agent_materials 给的片段规范成证据结构；非法输入一律忽略，不影响主流程。"""
    out = []
    for r in provided or []:
        if not isinstance(r, dict):
            continue
        text = str(r.get('text') or '').strip()
        if not text:
            continue
        out.append({
            'n': 0, 'text': text, 'source': str(r.get('source') or '用户资料'),
            'source_name': str(r.get('source_name') or '用户资料'),
            'similarity': int(r.get('similarity') or 90), 'distance': 0.0,
            'source_kind': 'provided', 'kpage': None,
            'item_id': r.get('item_id'), 'chunk_index': r.get('chunk_index'),
        })
    return out


def answer(query, k=8, history=None, filters=None, provided=None):
    t0 = time.time()
    trace = []
    # 页面上配置的问答流程（开关改写/重排、证据条数阈值）
    try:
        from kb_core import workflow_config as WCF
        opts = WCF.ask_opts()
    except Exception:                                     # noqa: BLE001
        opts = {'rewrite': True, 'rerank': True, 'max_evidence': 8, 'min_evidence': 1}
    k = max(1, min(int(opts.get('max_evidence') or k or 8), 20))
    min_ev = max(0, int(opts.get('min_evidence') or 0))
    q = (query or '').strip()
    if not q:
        return {'ok': False, 'error': '问题不能为空'}
    meta = meta_answer(q, t0)          # 「整库多大 / 入库到哪了」直接数，不检索
    if meta:
        meta['trace'] = [{'name': '识别为整库状态问题', 'status': 'ok',
                          'ms': int((time.time() - t0) * 1000),
                          'detail': '直接统计落盘状态，不走向量检索（这类问题检索会命中旧对话）'}]
        return meta
    # 用户自己提供的资料先装配：它们的编号一律排在检索证据前面（[1] 最可信）
    prov = _norm_provided(provided)
    t = time.time()
    hist_early = [{'role': m.get('role'), 'content': str(m.get('content') or '')}
                  for m in (history or [])[-6:] if m.get('role') in ('user', 'assistant')]
    if opts.get('rewrite', True):
        search_q = rewrite_query(q, hist_early)
    else:
        search_q = q
    _trace_step(trace, '1 问题理解', t,
                ('多轮改写为「%s」' % search_q) if search_q != q
                else ('按流程配置跳过改写，原句直接检索' if not opts.get('rewrite', True)
                      else '问题已足够具体，原句直接检索'))
    t = time.time()
    flt = _norm_filters(filters)
    cand = retrieve(search_q, k=max(k * 2, 16), filters=filters)
    scope = '全部文档'
    if flt['exts']:
        scope = '、'.join(x.lstrip('.').upper() for x in flt['exts'])
    if flt['path']:
        scope += ' · 路径含「%s」' % flt['path']
    _trace_step(trace, '2 多库检索', t,
                '混合检索（向量 + BM25）候选 %d 条 · 范围 %s' % (len(cand), scope),
                'ok' if cand or prov else 'warn')
    t = time.time()
    if not opts.get('rerank', True):
        evidence = cand[:k]
        note = '按流程配置不做重排，直接取前 %d 条' % len(evidence)
    elif len(cand) > k:
        evidence = rerank(search_q, cand, keep=k)
        note = '模型相关性重排 %d → %d 条' % (len(cand), len(evidence))
    else:
        evidence = cand[:k]
        note = '候选不足 %d 条，无需重排' % len(cand)
    _trace_step(trace, '3 重排精选', t, note)
    filter_note = ''
    if not evidence and filters:
        # 该类型下确实没有资料时, 退回不限类型并明确告知, 避免用户以为知识库是空的
        evidence = retrieve(search_q, k=k, filters=None)
        if evidence:
            filter_note = '按所选文档类型没有检索到结果，以下为不限类型的相关证据。'
    t = time.time()
    merged = prov + evidence
    for _i, _e in enumerate(merged, 1):      # 合并后统一编号，引用才连续
        _e['n'] = _i
    _trace_step(trace, '4 证据装配', t,
                '你提供的资料 %d 条 + 知识库 %d 条 = %d 条，正文 %d 字'
                % (len(prov), len(evidence), len(merged),
                   sum(len(str(x.get('text') or '')) for x in merged)))
    if merged and len(merged) < min_ev:
        _trace_step(trace, '4b 证据阈值', time.time(),
                    '按流程配置要求至少 %d 条证据，实际只有 %d 条' % (min_ev, len(merged)),
                    'warn')
    if not merged:
        trace.append({'name': '5 生成回答', 'status': 'blocked', 'ms': 0,
                      'detail': '没有任何证据，按规矩不生成（编造内容比拒答更糟）'})
        trace.append({'name': '6 引用核对', 'status': 'skip', 'ms': 0,
                      'detail': '无回答可核对'})
        return {'ok': True, 'query': q, 'answer': '', 'insufficient': True,
                'message': '知识库中没有检索到相关内容。建议换个更具体的说法，'
                           '或在右侧「资料提供区」把相关材料发给它。',
                'evidence': [], 'confidence': 0, 'followups': [], 'mode': 'llm',
                'trace': trace,
                'elapsed_ms': round((time.time() - t0) * 1000, 1)}
    evidence = merged

    hist = []
    for m in (history or [])[-6:]:
        role = m.get('role')
        content = str(m.get('content') or '').strip()
        if role in ('user', 'assistant') and content:
            hist.append({'role': role, 'content': content[:1500]})

    if prov:
        prov_block = '\n\n'.join(
            f"[{e['n']}] 来源（你提供的资料）：{e['source_name']}\n"
            f"{_clip_to_query(e['text'], q)}" for e in prov)
        kb_block = _evidence_block([e for e in evidence if e['n'] > len(prov)], q)
        ev_body = ('你提供的资料：\n' + prov_block +
                   ('\n\n知识库检索证据：\n' + kb_block if kb_block else ''))
        sys_msg = SYSTEM_ANSWER + SYSTEM_PROVIDED
    else:
        ev_body = _evidence_block(evidence, q)
        sys_msg = SYSTEM_ANSWER
    user_msg = (f'证据：\n{ev_body}\n\n'
                f'问题：{q}\n\n请依据上述证据回答。')
    t = time.time()
    mode = 'llm'
    try:
        msgs = [{'role': 'system', 'content': sys_msg}, *hist,
                {'role': 'user', 'content': user_msg}]
        # 本机默认模型是推理型(deepseek-v4-flash): 复杂问题思考链很长,
        # 预算太小会把 token 全花在 reasoning 上, content 直接为空。
        # 实测 2400 会空、6000 正常(思考约 4500 + 正文 1600)。
        NO_THINK = {'thinking': {'type': 'disabled'}}
        text = (model_port.chat(msgs, temperature=0.2, max_tokens=2200,
                                extra=NO_THINK) or '').strip()
        if not text:
            text = (model_port.chat(msgs, temperature=0.2, max_tokens=3000,
                                    extra=NO_THINK) or '').strip()
        if not text:
            raise ValueError('空回答')
    except Exception as e:
        ru.log.warning('qa LLM 合成失败, 回退抽取式: %s', e)
        text = _extractive(q, evidence)
        mode = 'extractive'
    model_name = '本机模型'
    try:
        model_name = model_port._provider().get('model') or model_name
    except Exception:                       # noqa: BLE001
        pass
    _trace_step(trace, '5 生成回答', t,
                ('%s 合成（思考链关闭，max_tokens 2200）' % model_name) if mode == 'llm'
                else '模型调用失败，已降级为原文抽取（不会编内容）',
                'ok' if mode == 'llm' else 'warn')

    t = time.time()
    used = sorted({int(x) for x in re.findall(r'\[(\d{1,2})\]', text)
                   if 1 <= int(x) <= len(evidence)})
    bad = [int(x) for x in re.findall(r'\[(\d{1,2})\]', text)
           if not (1 <= int(x) <= len(evidence))]
    if bad:
        ref = '引用了不存在的编号 %s（已如实列出，请以证据区为准）' % sorted(set(bad))
        st = 'warn'
    elif used:
        pv = len([n for n in used if n <= len(prov)])
        ref = '引用 %d 处：[%s]%s' % (len(used), ']['.join(str(n) for n in used),
                                    '（含你提供的资料 %d 条）' % pv if pv else '')
        st = 'ok'
    else:
        ref = '正文没有出现 [n] 引用标记'
        st = 'warn'
    _trace_step(trace, '6 引用核对', t, ref, st)

    # 置信度按「答案真正引用了的那几条证据」算，而不是按召回相似度最高的前 3 条算。
    # 为什么：用户给的资料和知识库混排时，前 3 条里常掺进与问题无关的检索结果，
    # 答案明明句句有引用（[1] 就是用户那份会议记录），却显示「置信度 21%」，
    # 观感上等于自己否定自己。没引用任何证据时才退回前 3 条。
    cited_sims = [e['similarity'] for i, e in enumerate(evidence, 1) if i in used]
    basis = cited_sims or [e['similarity'] for e in evidence[:3]]
    conf = round(sum(basis) / max(len(basis), 1), 1)
    return {
        'ok': True, 'query': q, 'answer': text, 'insufficient': False, 'message': '',
        'evidence': evidence, 'cited': used, 'confidence': conf, 'mode': mode,
        'search_query': search_q, 'filter_note': filter_note,
        'provided_count': len(prov),
        'followups': _followups(q, evidence),
        'trace': trace,
        'elapsed_ms': round((time.time() - t0) * 1000, 1),
    }


def materials(topic, k=MAX_EVIDENCE, filters=None, sections=6, provided=None):
    """写作素材汇编：主题 -> 结构化大纲 + 可引用事实 + 资料缺口。"""
    t0 = time.time()
    topic = (topic or '').strip()
    if not topic:
        return {'ok': False, 'error': '主题不能为空'}
    prov = _norm_provided(provided)
    evidence = retrieve(topic, k=20, filters=filters, per_source=2)
    evidence = rerank(topic, evidence, keep=min(k, 10))
    evidence = prov + evidence              # 自己的材料优先，编号排最前
    for _i, _e in enumerate(evidence, 1):
        _e['n'] = _i
    if not evidence:
        return {'ok': True, 'topic': topic, 'insufficient': True,
                'message': '没有检索到与该主题相关的资料。', 'evidence': [],
                'outline': [], 'facts': [], 'gaps': [], 'elapsed_ms': round((time.time() - t0) * 1000, 1)}

    if prov:
        ev_body = ('你提供的资料（优先采用）：\n'
                   + '\n\n'.join(f"[{e['n']}] {e['source_name']}\n{e['text']}"
                                  for e in prov)
                   + '\n\n知识库检索证据：\n'
                   + _evidence_block(evidence[len(prov):]))
        sys_mat = SYSTEM_MATERIALS + ('\n5. 「你提供的资料」优先：章节骨架和数据以它为准，'
                                      '知识库证据只作补充；两者冲突时写进 gaps 提示用户。\n')
    else:
        ev_body = _evidence_block(evidence)
        sys_mat = SYSTEM_MATERIALS
    prompt = (f'主题：{topic}\n期望章节数：约{sections}\n\n'
              f'证据：\n{ev_body}\n\n请只输出 JSON，不要解释。')
    data = None
    # 推理型模型可能把预算耗在思考上, 导致 JSON 被截断: 逐步降证据量重试
    for items, mt in ((evidence, 8000), (evidence[:6], 6000)):
        try:
            raw = model_port.chat([{'role': 'system', 'content': sys_mat},
                                   {'role': 'user',
                                    'content': prompt if items is evidence else
                                    f'主题：{topic}\n\n证据：\n{_evidence_block(items)}\n\n请只输出 JSON。'}],
                                  temperature=0.3, max_tokens=mt,
                                  extra={'thinking': {'type': 'disabled'}})
            data = _parse_json(raw)
            if isinstance(data, dict) and (data.get('outline') or data.get('facts')):
                break
        except Exception as e:
            ru.log.warning('qa 素材汇编失败: %s', e)
    if not isinstance(data, dict) or not (data.get('outline') or data.get('facts')):
        data = _fallback_outline(topic, evidence)
        data['gaps'] = list(data.get('gaps') or []) + ['模型未返回可用结构，以下章节由证据直接归纳，建议人工复核。']
    return {
        'ok': True, 'topic': topic, 'insufficient': False,
        'title': data.get('title') or topic,
        'outline': data.get('outline') or [],
        'facts': data.get('facts') or [],
        'gaps': data.get('gaps') or [],
        'evidence': evidence,
        'provided_count': len(prov),
        'sources': sorted({e['source'] for e in evidence}),
        'elapsed_ms': round((time.time() - t0) * 1000, 1),
    }


def _fallback_outline(topic, evidence):
    """LLM 失败时的兜底: 按来源把证据编成章节, 保证功能可用。"""
    groups = {}
    for e in evidence:
        groups.setdefault(e['source'], []).append(e)
    outline, facts = [], []
    for src, items in list(groups.items())[:6]:
        outline.append({
            'section': os.path.splitext(os.path.basename(src))[0][:40] or '相关材料',
            'points': [f"{it['text'][:160]} [{it['n']}]" for it in items[:3]],
            'citations': [it['n'] for it in items[:3]],
        })
        for it in items[:2]:
            facts.append(f"{it['text'][:120]} [{it['n']}]")
    return {'title': topic, 'outline': outline, 'facts': facts,
            'gaps': [] if outline else ['没有可用证据']}


def _parse_json(text):
    text = (text or '').strip()
    text = re.sub(r'^```(?:json)?|```$', '', text, flags=re.M).strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    i, j = text.find('{'), text.rfind('}')
    if i >= 0 and j > i:
        try:
            return json.loads(text[i:j + 1])
        except Exception:
            return None
    return None


if __name__ == '__main__':
    import json as _j
    import sys
    q = sys.argv[1] if len(sys.argv) > 1 else '数据贯通的技术要求'
    print(_j.dumps(answer(q, k=6), ensure_ascii=False, indent=1)[:3000])
