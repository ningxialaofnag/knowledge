# 由 scripts/extract_kb_core.py 从 rag-stack/writing_v2/router.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""writing_v2.router — 步骤2：多库路由检索（内部优先，外部按需）。

规矩（写死在代码里，不靠提示词）：
  1. 内部私有库永远第一顺位、最高权重，一切以它为准；
  2. 行业标准库、学术文献库按需检索，且只有“开着”的库才检索（前端可一键关）；
  3. 每条素材必须带库标识、文档名、定位锚点；
  4. 内部规范与外部标准冲突时，无条件以内部为准，并把冲突证据留在 conflicts 里。

注意：私有库检索直接调用 qa_engine.retrieve()（原有 RAG 逻辑），这里不改它。
"""
from __future__ import annotations

import re

from kb_core import rag_utils as ru

# 中文里常见的标准号形态（GB/NB/DL/JB/行标/企标）
STD_NO_RE = re.compile(
    r'(?:GB(?:/\s*T)?|NB(?:/\s*T)?|DL(?:/\s*T)?|JB(?:/\s*T)?|AQ|CECS|'
    r'Q/GDW|Q/CSG|T/CEC|T/CSEE|YD)(?:\s*[/／]?\s*T)?\s*\d{2,6}(?:[.\-—]\d{1,4})*')

# 外部库的相关度门槛：低于这个分就不再往素材里塞。
# 实测（2026-12-06 立项审查自测）：行业库里只有一篇 ICS 安全工具 README，
# 却被当成「立项审查」的行业标准素材塞进核查表，纯属噪音。
MIN_EXT_SCORE = float(__import__('os').environ.get('RAG_EXT_MIN_SCORE', '0.45'))

LIB_INTERNAL = '内部私有库'
LIB_STD = '行业标准库'
LIB_LIT = '学术文献库'


def _add_retrieval_error(errors, lib: str, query: str, exc: Exception) -> None:
    if errors is None:
        return
    errors.append({
        'lib': lib,
        'query': str(query or '')[:200],
        'error': f'{type(exc).__name__}: {exc}'[:300],
    })


def _retrieval_error_text(errors: list[dict]) -> str:
    return '；'.join(str(item.get('error') or '') for item in errors)[:500]


def _abs(text: str, keywords: list[str], width: int = 60) -> str:
    """截一段带关键词的上下文当锚点，让素材可回溯。"""
    t = re.sub(r'\s+', ' ', text or '')
    for k in keywords or []:
        i = t.find(k)
        if i >= 0:
            a = max(0, i - width // 2)
            return t[a:a + width * 2].strip()
    return t[:width * 2].strip()


def std_nos(text: str) -> list[str]:
    return list(dict.fromkeys(m.group(0).replace(' ', '') for m in STD_NO_RE.finditer(text or '')))


def _internal(spec: dict, k: int, *, errors=None) -> list[dict]:
    from kb_core import qa as qa_engine
    queries = []
    for kw in (spec.get('keywords') or [])[:3]:
        queries.append('%s %s' % (spec.get('genre') or '', kw))
    if not queries:
        queries = [spec.get('task_text') or '']
    out, seen = [], set()
    for q in queries:
        try:
            hits = qa_engine.retrieve(q, k=k)
        except Exception as e:  # noqa: BLE001 检索失败不能让流水线停
            ru.log.warning('内部库检索失败(%s): %s', q, e)
            _add_retrieval_error(errors, LIB_INTERNAL, q, e)
            continue
        for h in hits:
            t = (h.get('text') or '').strip()
            key = t[:60]
            if not t or key in seen:
                continue
            seen.add(key)
            out.append({
                'lib': LIB_INTERNAL,
                'title': h.get('source_name') or h.get('source') or '',
                'source': h.get('source') or '',
                'anchor': '#chunk=%s' % h.get('n', ''),
                'text': t,
                'score': h.get('similarity') or 0,
                'std_no': ','.join(std_nos(t)[:3]),
                'impl_date': '',
                'excerpt': _abs(t, spec.get('keywords') or []),
            })
    # 内部库排前面：先按相似度，再保证内部库不被外部挤掉
    out.sort(key=lambda x: -float(x.get('score') or 0))
    return out[:k * 2]


def _external(cat: str, lib_name: str, spec: dict, k: int,
              *, errors=None) -> tuple[list[dict], bool]:
    """返回 (素材, 是否被禁用)。extlib 缺失/报错都当「取不到」，不编造。"""
    # 先看开关：关了就是关了，跟 store 有没有装好无关（关掉的库不能因为
    # 依赖缺失被误判成「可用」）。
    try:
        from extlib import config as extcfg
        if not extcfg.is_enabled(cat):
            return [], True
    except Exception:  # noqa: BLE001 配置模块不可用时按「开」处理，靠下面 store 兜底
        pass
    try:
        from extlib import store
    except Exception:  # noqa: BLE001 模块还没装
        return [], False
    q = ' '.join((spec.get('keywords') or [])[:3]) or (spec.get('task_text') or '')[:40]
    try:
        hits = store.search(cat, q, top_k=k)
    except Exception as e:  # noqa: BLE001
        ru.log.warning('外部库检索失败(%s): %s', cat, e)
        _add_retrieval_error(errors, lib_name, q, e)
        return [], False
    out = []
    for h in hits or []:
        if float(h.get('score') or 0) < MIN_EXT_SCORE:
            continue
        out.append({
            'lib': lib_name,
            'title': h.get('title') or '',
            'source': h.get('source_url') or '',
            'anchor': h.get('anchor') or '',
            'text': h.get('text') or '',
            'score': h.get('score') or 0,
            'std_no': h.get('std_no') or '',
            'impl_date': h.get('impl_date') or '',
            'status': h.get('status') or '',
            'excerpt': _abs(h.get('text') or '', spec.get('keywords') or []),
        })
    return out, False


DATE_IN_SRC = re.compile(r'20\d\d-\d{2}-\d{2}')
MONTH_IN_SRC = re.compile(r'(20\d\d)-\d{2}(?!-\d)')
CONV_HINT_RE = re.compile(r'豆包|对话|聊天|沟通记录|谈话')


def _date_of(m: dict) -> str:
    """素材日期优先取结构化日期，其次取来源路径里的日期，最后取标题。

    只到月的（对话/豆包/2026-07 豆包.md）按当月 1 日算：这样「这两天」会把它排除，
    而不是因为「没日期」被当成永远有效。
    """
    for key in ('date', 'impl_date'):
        value = str(m.get(key) or '').strip()
        hit = DATE_IN_SRC.search(value)
        if hit:
            return hit.group(0)
        hit = MONTH_IN_SRC.search(value)
        if hit:
            return hit.group(1) + '-01'
    for s in (m.get('source') or '', m.get('title') or ''):
        hit = DATE_IN_SRC.search(s)
        if hit:
            return hit.group(0)
    for s in (m.get('source') or '', m.get('title') or ''):
        hit = MONTH_IN_SRC.search(s)
        if hit:
            return hit.group(1) + '-01'
    return ''


def _is_submitted_material(m: dict) -> bool:
    """用户提交的待审/待改原文不是检索到的历史素材，不参与时间窗裁剪。"""
    return m.get('anchor') == '#submitted' or m.get('source') == '（用户提交）'


def _min_keep(win: dict) -> int:
    try:
        return max(0, int(win.get('min_keep') or 0))
    except (TypeError, ValueError):
        return 0


def _apply_time_window(materials: list[dict], win: dict,
                       min_keep: int = 0) -> list[dict]:
    """按 spec 里的时间范围收窄素材。

    默认严格：只保留有日期且落在区间内的素材；用户提交的待审原文原样保留。
    无日期素材无法证明落在区间内，默认也不使用。只有调用方显式给出 min_keep 时，
    才用日期最近的区间外素材补足，并逐条打 out_of_window 标记供提示和清单显著展示。
    """
    since = win.get('since') or ''
    until = win.get('until') or ''
    if not since:
        return materials
    in_window, submitted, rest, undated = [], [], [], []
    for m in materials:
        if _is_submitted_material(m):
            submitted.append(m)
            continue
        d = _date_of(m)
        if not d:
            undated.append(m)
            continue
        if d >= since and (not until or d <= until):
            in_window.append(m)
        else:
            rest.append(m)
    outside_total = len(rest)
    fill = []
    if min_keep and len(in_window) < min_keep and rest:
        rest.sort(key=lambda m: _date_of(m) or '', reverse=True)
        fill = rest[:max(0, min_keep - len(in_window))]
        for m in fill:
            m['out_of_window'] = True
    kept = in_window + fill + submitted
    win['in_window'] = len(in_window)
    win['submitted'] = len(submitted)
    win['kept'] = len(kept)
    win['outside_total'] = outside_total
    win['dropped'] = outside_total - len(fill)
    win['undated_dropped'] = len(undated)
    win['topped_up'] = len(fill)
    win['fallback'] = bool(fill)
    return kept


def detect_conflicts(materials: list[dict]) -> list[dict]:
    """内部材料 vs 外部标准：同一标准号双出现、或同指标不同值 → 冲突。

    只在有证据时记，不猜。内部优先的结论由 draft/audit 使用。
    """
    internal = [m for m in materials if m['lib'] == LIB_INTERNAL]
    externals = [m for m in materials if m['lib'] != LIB_INTERNAL]
    conflicts = []
    seen = set()
    for ext in externals:
        nos = std_nos(ext.get('text') or '') + ([ext['std_no']] if ext.get('std_no') else [])
        for no in dict.fromkeys(n for n in nos if n):
            no_key = no.replace(' ', '')
            for it in internal:
                # 原文里标准号常带空格（GB/T 22239—2019），比较前统一去掉
                if no_key and no_key in (it.get('text') or '').replace(' ', ''):
                    key = (no, it['source'], ext['source'])
                    if key in seen:
                        continue
                    seen.add(key)
                    conflicts.append({
                        'std_no': no,
                        'internal': {'source': it['source'], 'text': _abs(it['text'], [no])},
                        'external': {'source': ext['source'], 'title': ext.get('title'),
                                     'impl_date': ext.get('impl_date')},
                        'reason': '同一标准号同时出现在内部材料与外部标准库，口径需核对（以内部为准）',
                    })
    return conflicts[:10]


def route(spec: dict, *, k_internal: int = 8, k_std: int = 5, k_lit: int = 3,
          target_text: str = '', target_title: str = '被审查文稿') -> dict:
    """步骤2。返回 {'materials','libs_used','libs_disabled','conflicts'}。"""
    task_text = spec.get('task_text') or ''
    conv_hit = bool(CONV_HINT_RE.search(task_text))
    win = spec.get('time_window') or {}
    retrieval_errors: list[dict] = []
    # 点名了「豆包的对话」又给了时间范围：先把范围钉死再取料，别再用全库检索碰运气。
    # 实测旧路径：同一句话召回 6 条全是 DSH/小蜜/终端的对话，豆包那两天 122 块一块没进。
    if win and conv_hit:
        from kb_core.writing import convfetch as cf
        src = cf.pick_source(task_text) or '对话/'
        avail, docs, conv_mat, days, support = 0, 0, [], [], ''
        try:
            avail, docs = cf.available(src, win['since'], win['until'])
            days = cf.day_counts(src, win['since'], win['until'])
            support = cf.full_text(src, win['since'], win['until'])
            conv_mat = cf.fetch(src, win['since'], win['until'], task_text)
        except Exception as e:  # noqa: BLE001 取不到就退回全库，不许整条流水线挂掉
            ru.log.warning('对话定向取料失败(%s): %s', src, e)
            _add_retrieval_error(retrieval_errors, LIB_INTERNAL, f'对话定向取料 {src}', e)
            avail, docs, conv_mat = 0, 0, []
        if conv_mat:
            win.update({'mode': 'conv', 'source': src, 'available': avail,
                        'docs': docs, 'kept': len(conv_mat), 'in_window': len(conv_mat),
                        'submitted': 1 if (target_text or '').strip() else 0,
                        'dropped': 0, 'topped_up': 0, 'fallback': False,
                        'no_match': False, 'days': days})
            spec.setdefault('time_window', win)
            spec.setdefault('constraints', []).extend([
                '本次素材是用户与「%s」在 %s 至 %s 的对话原文摘录（该区间共 %s 块），'
                '方案须从这些对话里归纳他提出的问题、判断与要求；素材外的指标、数字一律不写'
                % (src.replace('对话/', ''), win.get('since'), win.get('until'), avail),
                # 只有两天的聊天，不可能把标准号/验收流程都聊到；模型凭常识补这些，
                # 正文就变成「通篇推演」。宁可留空，也不许编。
                '对话没提到的条款（外部标准编号与年代号、验收流程、运维指标、采购程序等）'
                '不要凭常识补写；确需保留的，直接写「对话中未涉及，待确定」，不要编具体内容'])
            materials = list(conv_mat)
            if (target_text or '').strip():
                materials.insert(0, {
                    'lib': LIB_INTERNAL, 'title': target_title, 'source': '（用户提交）',
                    'anchor': '#submitted', 'text': target_text.strip()[:20000],
                    'score': 100, 'std_no': '', 'impl_date': '',
                    'excerpt': _abs(target_text, spec.get('keywords') or []),
                })
            return {
                'materials': materials,
                'libs_used': [LIB_INTERNAL],
                'libs_disabled': [LIB_STD, LIB_LIT],
                'conflicts': [],
                # 全区间原文：只用于核对「这句在不在对话里」，不进起草提示词
                'support_text': support,
                'retrieval_errors': list(retrieval_errors),
                'retrieval_error': _retrieval_error_text(retrieval_errors),
            }
        # 默认严格：区间内没有该来源的对话就不补区间外材料。只有调用方显式给出
        # min_keep 时才允许退回同来源最近日期，并逐条标「区间外」。
        top = []
        if _min_keep(win):
            top = cf.nearest(src, win['since'], win['until'], task_text, k=_min_keep(win))
        if top:
            win.update({'mode': 'conv', 'source': src, 'available': avail,
                        'docs': docs, 'kept': 0, 'in_window': 0, 'submitted': 0,
                        'topped_up': len(top), 'dropped': 0, 'days': days,
                        'fallback': True, 'no_match': False})
            spec.setdefault('time_window', win)
            return {'materials': top, 'libs_used': [LIB_INTERNAL],
                    'libs_disabled': [LIB_STD, LIB_LIT], 'conflicts': [],
                    'support_text': support,
                    'retrieval_errors': list(retrieval_errors),
                    'retrieval_error': _retrieval_error_text(retrieval_errors)}
        win.update({'mode': 'conv', 'source': src, 'available': avail,
                    'docs': docs, 'kept': 0, 'in_window': 0, 'submitted': 0,
                    'topped_up': 0, 'dropped': 0, 'days': days,
                    'fallback': False, 'no_match': True})
        spec.setdefault('time_window', win)
        empty: list[dict] = []
        if (target_text or '').strip():
            empty.append({
                'lib': LIB_INTERNAL, 'title': target_title, 'source': '（用户提交）',
                'anchor': '#submitted', 'text': target_text.strip()[:20000],
                'score': 100, 'std_no': '', 'impl_date': '',
                'excerpt': _abs(target_text, spec.get('keywords') or []),
            })
            win['submitted'] = 1
            win['kept'] = 1
        return {'materials': empty,
                'libs_used': [LIB_INTERNAL] if empty else [],
                'libs_disabled': [LIB_STD, LIB_LIT], 'conflicts': [],
                'support_text': support,
                'retrieval_errors': list(retrieval_errors),
                'retrieval_error': _retrieval_error_text(retrieval_errors)}

    materials = _internal(spec, k_internal, errors=retrieval_errors)
    # 问了「豆包的对话」就把对话类素材排前面：这类任务的依据本来就在聊天记录里
    if conv_hit:
        materials.sort(key=lambda m: 0 if '对话' in (m.get('source') or '') else 1)
    if (target_text or '').strip():
        # 被审查文稿排第一：审查意见的每一条都要能指回它的原句
        materials.insert(0, {
            'lib': LIB_INTERNAL, 'title': target_title, 'source': '（用户提交）',
            'anchor': '#submitted', 'text': target_text.strip()[:20000],
            'score': 100, 'std_no': '', 'impl_date': '',
            'excerpt': _abs(target_text, spec.get('keywords') or []),
        })
    libs_used = [LIB_INTERNAL] if materials else []
    libs_disabled = []

    std, std_off = _external('std', LIB_STD, spec, k_std, errors=retrieval_errors)
    lit, lit_off = _external('lit', LIB_LIT, spec, k_lit, errors=retrieval_errors)

    if std:
        materials.extend(std)
        libs_used.append(LIB_STD)
    if std_off:
        libs_disabled.append(LIB_STD)
    if lit:
        materials.extend(lit)
        libs_used.append(LIB_LIT)
    if lit_off:
        libs_disabled.append(LIB_LIT)

    if win:
        if CONV_HINT_RE.search(spec.get('task_text') or ''):
            # 明确要「对话记录」的任务：外部标准/文献只添噪声，不参与行文
            materials = [m for m in materials if m.get('lib') == LIB_INTERNAL]
        materials = _apply_time_window(materials, win, min_keep=_min_keep(win))
        spec.setdefault('time_window', win)
        # 剔掉外部库后，命中库也要跟着改，否则清单上写「命中学术文献库」而素材里一条都没有
        _used = []
        for _m in materials:
            _l = _m.get('lib')
            if _l and _l not in _used:
                _used.append(_l)
        libs_used = [x for x in libs_used if x in _used]
        for _l in (LIB_STD, LIB_LIT):
            if _l in _used and _l not in libs_used:
                libs_used.append(_l)
            if _l not in _used and _l not in libs_disabled:
                libs_disabled.append(_l)

    conflicts = detect_conflicts(materials)
    return {
        'materials': materials,
        'libs_used': libs_used,
        'libs_disabled': libs_disabled,
        'conflicts': conflicts,
        'retrieval_errors': list(retrieval_errors),
        'retrieval_error': _retrieval_error_text(retrieval_errors),
    }
