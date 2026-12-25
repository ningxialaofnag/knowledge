# 由 scripts/extract_kb_core.py 从 rag-stack/writing_v2/audit.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""writing_v2.audit — 步骤4：强制自检复核（不可省略）。

这一步是整套流水线的价值所在：把草稿逐句拿去和本次召回的规范原文比对，
输出《合规差异核查表》。五列固定：原文片段 / 规范原文 / 不符合点 / 修改建议 / 来源库。

判据分两半：
  * 确定性判据（不依赖模型，任何情况都跑）：
      - 草稿里带「无检索依据」标记的句子；
      - 引用了已作废版本的标准；
      - 标准号写法缺年代号；
      - 同一指标在草稿与素材里数值不一致；
      - spec 要求的章节没写；
      - 内部材料与外部标准冲突项未在正文声明「按我单位规定执行」。
  * 模型判据（可选，失败不影响结论）：让模型逐条挑「应写而未写」的合规要求。
"""
from __future__ import annotations

import json
import re
import time

from kb_core import model_port
from kb_core.writing import draft as D
from kb_core.writing import router as R

TABLE_COLS = ['原文片段', '规范原文', '不符合点', '修改建议', '来源库']
# 扣分权重：高=6 中=3 低=1，并且总扣分封顶 90。
# 实测：13 条「无依据」按旧权重（12 分/条）直接把分数压到 0，
# 分数失去区分度（有 3 处问题和 20 处问题都是 0 分）。
SEV_PENALTY = {'高': 6, '中': 3, '低': 1}
PENALTY_CAP = 90


def _row(frag, spec_text, problem, fix, lib, sev='中'):
    return {'原文片段': frag, '规范原文': spec_text, '不符合点': problem,
            '修改建议': fix, '来源库': lib, '严重程度': sev}


def _norm_num(s):
    return (s or '').replace(',', '').replace('，', '').strip()


def _check_marked(text, materials):
    rows = []
    for para in (text or '').split('\n'):
        for s in D.SENT_SPLIT.split(para):
            s = s.strip()
            if D.MARK in s:
                r = _row(s[:120], '（无对应规范原文）',
                         '该句在本次召回的素材中找不到依据，属于推演内容',
                         '补检索到原文后改写；无法补到的，删除或改为待核实表述',
                         '—', '低')
                # 打标是「如实交代」不是「违规」：不参与合规扣分，只单列一处计数。
                # 否则越守规矩扣得越狠（旧口径每句 -6，5 句就 70 分）。
                r['无依据'] = True
                rows.append(r)
    return rows


def _check_superseded(text, materials):
    """草稿引用了行业库里已作废版本的标准 → 必须换现行版。"""
    rows = []
    current = {}
    for m in materials:
        if m.get('lib') == R.LIB_STD and m.get('std_no') and m.get('status') == 'current':
            no = str(m.get('std_no') or '')
            base, year = _std_base(no), _std_year(no)
            if not base:
                continue
            previous = current.get(base)
            previous_year = _std_year(str((previous or {}).get('std_no') or ''))
            if previous is None or (year and int(year) > int(previous_year or 0)):
                current[base] = m
    for s in D.SENT_SPLIT.split(text or ''):
        for no in R.std_nos(s):
            base, year = _std_base(no), _std_year(no)
            m = current.get(base)
            if not m or year:
                # 已写年代号时，是否过期由 _check_unverifiable_std 对照全部素材版本统一判断，
                # 这里不重复报，也不再把「基础号—年代号」当成还缺一个年代号。
                continue
            canonical = str(m.get('std_no') or '').strip() or base
            rows.append(_row(
                s.strip()[:120], (m.get('title') or '') + '（现行版）',
                '标准号未标注年代号，无法确认引用的是现行版本；外部标准存在新旧版本',
                '补全年代号，并改用现行有效版本 %s' % canonical,
                R.LIB_STD, '高'))
    return rows


# 数值比对只认这些「指标词」：句子和素材同时出现同一个指标词、且两边都有数字，
# 才判「疑似不一致」。宁可标成待核对，也不要因为一句无关的话乱报。
METRIC_WORDS = ('经费', '预算', '投资', '费用', '工期', '期限', '人数', '数量',
                '比例', '指标', '年限', '装机', '容量', '煤耗', '电价', '收益',
                '回收期', '收益率', '字数', '页数', '项数')


def _metric_hit(sentence, cand):
    for w in METRIC_WORDS:
        if w in sentence and w in cand:
            return w
    return ''


_CLAUSE_SPLIT = re.compile(r'[，,；;。！？!?\n]')


def _metric_clusters(clause: str) -> list[dict]:
    """把同一分句里紧邻的指标词（如「经费预算」）合成一个指标簇。"""
    occurrences = []
    for metric in METRIC_WORDS:
        pos = 0
        while True:
            start = clause.find(metric, pos)
            if start < 0:
                break
            occurrences.append((start, start + len(metric), metric))
            pos = start + len(metric)
    occurrences.sort(key=lambda item: (item[0], -item[1]))
    clusters: list[dict] = []
    for start, end, metric in occurrences:
        if clusters and start <= clusters[-1]['end']:
            clusters[-1]['end'] = max(clusters[-1]['end'], end)
            clusters[-1]['words'].append(metric)
        else:
            clusters.append({'start': start, 'end': end, 'words': [metric]})
    return clusters


def _metric_number_parts(text: str) -> tuple[dict[str, set[str]], list[str]]:
    """按分句把数字归到最近的指标词；同一指标可跨多个素材句汇总。"""
    by_metric: dict[str, set[str]] = {}
    unassigned: list[str] = []
    for clause in _CLAUSE_SPLIT.split(text or ''):
        numbers = list(D.NUM_RE.finditer(clause))
        if not numbers:
            continue
        clusters = _metric_clusters(clause)
        if not clusters:
            unassigned.extend(_norm_num(number.group(0)) for number in numbers)
            continue
        for number in numbers:
            def distance(cluster):
                if number.end() <= cluster['start']:
                    return cluster['start'] - number.end()
                if cluster['end'] <= number.start():
                    return number.start() - cluster['end']
                return 0
            distances = [distance(cluster) for cluster in clusters]
            nearest = min(distances)
            for cluster, dist in zip(clusters, distances):
                if dist != nearest:
                    continue
                for metric in cluster['words']:
                    by_metric.setdefault(metric, set()).add(_norm_num(number.group(0)))
    return by_metric, unassigned


STD_YEAR_RE = re.compile(r'(\d{4})\s*$')


def _plausible_year(y: str) -> bool:
    """年代号合不合理：只认 1960 年到现在 +2 年。

    2026-12-08 实测：库里有一条被写坏的标准号「GB/T22239—2239」（上一轮审稿建议里的
    笔误，被当成成稿入库、这轮又当素材召回），审稿于是给出「改用现行有效版本
    GB/T22239—2239」——把笔误当现行标准推荐给用户。年代号超出常识的一律不参与比较。
    """
    try:
        n = int(y)
    except (TypeError, ValueError):
        return False
    return 1960 <= n <= time.localtime().tm_year + 2


def _std_base(no: str) -> str:
    """GB/T 22239—2008 → GB/T22239（去掉年代号，用于版本比较）。"""
    return re.sub(r'[—\-–]\s*\d{4}$', '', (no or '').replace(' ', ''))


def _std_year(no: str) -> str:
    m = STD_YEAR_RE.search((no or '').replace(' ', ''))
    y = m.group(1) if m else ''
    # 2239 这种「四位数字但不是年份」的，直接当没有年代号：宁可不去比版本，
    # 也不能拿一个不存在的标准去指导用户改稿。
    return y if _plausible_year(y) else ''


def _check_unverifiable_std(text, materials):
    """引用了标准号，但版本对不上：素材里没有、或素材里的现行版更新。

    实测：送审稿写「按 GB/T 22239—2008 执行」，旧版逻辑只要有这个标准号就跳过，
    等于放过了「引用过期标准」这个最常见的坑。
    """
    mat_by_base: dict[str, dict[str, str]] = {}
    for material in materials:
        preferred = str(material.get('std_no') or '').strip()
        preferred_base, preferred_year = _std_base(preferred), _std_year(preferred)
        raw = (material.get('text') or '') + ' ' + preferred
        for no in R.std_nos(raw):
            base, y = _std_base(no), _std_year(no)
            if not base or not y:
                continue
            canonical = (
                preferred if base == preferred_base and y == preferred_year and preferred
                else no
            )
            mat_by_base.setdefault(base, {}).setdefault(y, canonical)
    rows = []
    for para in (text or '').split('\n'):
        for s in D.SENT_SPLIT.split(para):
            s = s.strip()
            for no in R.std_nos(s):
                base, year = _std_base(no), _std_year(no)
                years = mat_by_base.get(base) or {}
                if not years:
                    rows.append(_row(s[:120], '（本次素材中未检索到该标准）',
                                     '引用了标准 %s，素材中没有该标准的任何版本，'
                                     '无法确认是否现行有效' % no,
                                     '核实该标准现行有效版本并补全年代号；'
                                     '或改用本次检索到的现行标准', R.LIB_STD, '高'))
                elif year and max(years) > year:
                    latest = max(years)
                    canonical = years[latest]
                    rows.append(_row(s[:120],
                                     '素材中同号标准最新版为 %s' % canonical,
                                     '引用的是 %s 版，素材中已有更新的 %s 版，可能已作废/被代替'
                                     % (year, latest),
                                     '改用现行有效版本 %s' % canonical,
                                     R.LIB_STD, '高'))
                elif year and _stale(year):
                    rows.append(_row(s[:120], '素材中未出现更新版本',
                                     '引用的是 %s 版，距今年限较长；本项目材料中未检索到'
                                     '该标准的更新版本，建议核实是否已被代替' % year,
                                     '到标准平台核实现行版本；如已更新，改用新版并注明实施日期',
                                     R.LIB_STD, '中'))
    return rows


def _stale(year: str) -> bool:
    """版本偏旧判定：超过 N 年就提示核实（不是断言作废）。

    只在「素材里找不到更新版本」时用，措辞是「建议核实」，避免把仍有效的
    老标准（如 GB 50011—2010）直接判成作废。
    """
    try:
        import datetime
        n = int(__import__('os').environ.get('RAG_STD_STALE_YEARS', '8'))
        return datetime.date.today().year - int(year) >= n
    except Exception:  # noqa: BLE001
        return False


def _check_numbers(text, materials):
    """同指标数值对不上：按指标汇总全部相关素材句，再核草稿的数字。

    旧实现只拿最相似的单条素材句当全集，合并两个正确事实会误报。
    现在按分句把数字归到最近的指标（如经费/工期），再到全部含该指标的素材句
    里对数：同指标任一素材句出现过即可，真正的换值/张冠李戴仍报高风险。
    核对前仍先摘掉引用编号/文件名/路径/日期/IP 里的数字。
    """
    rows = []
    mat = D._strip_refs(D._material_text(materials))
    mat_by_metric, _ = _metric_number_parts(mat)
    mat_nums = {_norm_num(n) for n in D.NUM_RE.findall(mat)}
    cands = [D._strip_refs(c) for c in D.SENT_SPLIT.split(mat) if len(c) >= 8]
    for para in (text or '').split('\n'):
        for s in D.SENT_SPLIT.split(para):
            s = s.strip()
            if len(s) < 8 or D.MARK in s:
                continue
            s_chk = D._strip_refs(s)
            nums = [n for n in D.NUM_RE.findall(s_chk) if len(n) >= 2]
            if not nums:
                continue
            by_metric, unassigned = _metric_number_parts(s_chk)
            bad_metric = []
            for metric, values in by_metric.items():
                allowed = mat_by_metric.get(metric) or set()
                for value in sorted(values):
                    if value not in allowed:
                        bad_metric.append((metric, value, allowed))
            bad_other = [
                n for n in unassigned if _norm_num(n) not in mat_nums
            ]
            if not bad_metric and not bad_other:
                continue
            metric_names = [item[0] for item in bad_metric]
            related = [cand for cand in cands
                       if any(metric in cand for metric in metric_names)]
            if not related:
                related = cands[:1]
            spec_text = ('；'.join(related) or mat)[:200]
            bad_values = list(dict.fromkeys(
                [value for _, value, _ in bad_metric]
                + [_norm_num(n) for n in bad_other]
            ))
            detail = []
            for metric, value, allowed in bad_metric:
                detail.append(
                    '同一指标「%s」素材中为 %s，草稿写 %s'
                    % (metric, '、'.join(sorted(allowed)) or '未出现', value)
                )
            if bad_other:
                detail.append('素材中查无的数字：%s' % '、'.join(bad_other))
            rows.append(_row(
                s[:120], spec_text,
                '草稿数值（%s）与规范/素材原文不一致，同一指标口径需核对（%s）'
                % ('、'.join(bad_values), '；'.join(detail)),
                '按素材原文核对后改写；无法核对则标注待确认',
                R.LIB_INTERNAL, '高' if bad_metric else '中'))
    return rows


def _check_sections(text, spec):
    # 用与起草门禁同一套「章节名 + 等价说法」判定：
    # 卡死字面名会把「会议基本情况」写成「一、会议基本情况」的好稿误判成漏写，
    # 进而让终审永远打回（2026-12-06 实测三节全被判缺失）。
    from kb_core.writing import workflows as _W
    secs = list(spec.get('sections') or [])
    _, miss = _W._section_hits(text, secs)
    return [_row('（缺章节）', '任务要求的章节骨架',
                 '缺少「%s」一节，属于漏写（不许为了篇幅砍章节）' % h,
                 '补写该章节，或说明为何不需要该节（需人工确认）', '—', '高')
            for h in miss]


def _check_conflicts(text, conflicts):
    rows = []
    for c in conflicts or []:
        no = c.get('std_no') or ''
        if no and ('按我单位' in (text or '') or '内部' in (text or '')):
            continue
        rows.append(_row(
            ('涉及标准号 %s 的表述' % no) if no else '（未声明口径）',
            '内部：%s ｜ 外部：%s' % ((c.get('internal') or {}).get('text', '')[:80],
                                   (c.get('external') or {}).get('title') or ''),
            '内部规范与外部标准在 %s 上存在口径差异，正文未声明以内部为准' % (no or '相关要求'),
            '在对应段落写明「按我单位现行规定执行」，并在文末注明依据',
            '%s / %s' % (R.LIB_INTERNAL, R.LIB_STD), '中'))
    return rows


AUDIT_SYS = (
    '你是合规审查专家。逐条比对【草稿】与【规范素材】，只挑两类问题：\n'
    'A. 草稿写了规范明确禁止/未要求的内容（越权表述、擅自压缩条款）；\n'
    'B. 规范里的强制性要求（应/须/不得/不低于/不超过）草稿没写到。\n'
    '只输出 JSON 数组，每项：{"原文片段","规范原文","不符合点","修改建议","来源库",'
    '"严重程度","类型"}\n'
    '「严重程度」只能是 高 / 中 / 低（也可用 blocker|high|medium|low）；'
    '「类型」是 强制遗漏 / 越权表述 / 其他。违反明确禁止、遗漏“应/须/不得/不低于/不超过”的'
    '强制性要求，严重程度必须为 高、类型必须为 强制遗漏；只是措辞或一般性建议才用中/低。\n'
    '规范原文必须从素材里原文摘录，不许改写；找不到对应原文就不要输出这一条。\n'
    '没有问题输出 []。'
)


_HIGH_SEVERITIES = {'高', 'high', 'blocker', 'critical', 'p0', '严重', '高风险', '严重问题'}
_MEDIUM_SEVERITIES = {'中', 'medium', 'moderate', 'p1', '中风险'}
_LOW_SEVERITIES = {'低', 'low', 'minor', 'p2', 'p3', '低风险'}
_NORMATIVE_RE = re.compile(r'强制|必须|应当|应|须|不得|严禁|不低于|不超过|不少于')
_OMISSION_RE = re.compile(
    r'未写|漏写|遗漏|缺失|缺少|未提及|未覆盖|未包含|没有写|未落实|未规定|应写未写'
)


def _normalize_model_severity(value) -> str:
    """按契约归一模型严重度；无法识别或缺失时 fail-closed 为高。"""
    raw = str(value or '').strip().lower()
    raw = raw.strip('`"\'[]【】()（）')
    compact = re.sub(r'[\s_\-]+', '', raw)
    if compact in _HIGH_SEVERITIES:
        return '高'
    if compact in _MEDIUM_SEVERITIES:
        return '中'
    if compact in _LOW_SEVERITIES:
        return '低'
    parts = [part for part in re.split(r'[/|,，;；、]+', compact) if part]
    mapped = set()
    for part in parts:
        if part in _HIGH_SEVERITIES:
            mapped.add('高')
        elif part in _MEDIUM_SEVERITIES:
            mapped.add('中')
        elif part in _LOW_SEVERITIES:
            mapped.add('低')
    if mapped:
        return '高' if '高' in mapped else ('中' if '中' in mapped else '低')
    if any(word in compact for word in ('high', 'blocker', 'critical', 'p0', '严重')):
        return '高'
    if any(word in compact for word in ('medium', 'moderate', 'p1')):
        return '中'
    if any(word in compact for word in ('low', 'minor', 'p2', 'p3')):
        return '低'
    return '高'


def _is_forced_omission(item: dict, problem: str, spec_text: str) -> bool:
    issue_type = str(
        item.get('类型') or item.get('类别') or item.get('type') or ''
    ).strip().lower()
    if any(word in issue_type for word in ('强制', 'mandatory', 'missing')):
        return True
    if item.get('强制性') is True or item.get('强制') is True or item.get('mandatory') is True:
        return True
    if not _OMISSION_RE.search(problem):
        return False
    return bool(_NORMATIVE_RE.search(spec_text + ' ' + problem))


def _model_row(item):
    """把模型输出项转成统一核查行；严重度契约校验 + 强制遗漏直升高风险。"""
    if not isinstance(item, dict):
        return None
    fragment = str(item.get('原文片段') or '').strip()
    if not fragment:
        return None
    spec_text = str(item.get('规范原文') or '')[:200]
    problem = str(item.get('不符合点') or '')[:200]
    severity = _normalize_model_severity(
        item.get('严重程度') if '严重程度' in item else item.get('severity')
    )
    if _is_forced_omission(item, problem, spec_text):
        severity = '高'
    return _row(
        fragment[:120],
        spec_text,
        problem,
        str(item.get('修改建议') or '')[:200],
        str(item.get('来源库') or R.LIB_INTERNAL),
        severity,
    )


SELFCHECK_CHUNK_CHARS = 7000


def _chunk_ranges(length: int, limit: int) -> list[list[int]]:
    length = max(0, int(length or 0))
    limit = max(1, int(limit or SELFCHECK_CHUNK_CHARS))
    return [[start, min(length, start + limit)]
            for start in range(0, length, limit)]


def _selfcheck_plan(text, materials, limit_chars=7000) -> dict:
    """把草稿与完整素材块切成有界字符区间，生成逐对自检提示。"""
    text = str(text or '')
    limit = max(1, int(limit_chars or SELFCHECK_CHUNK_CHARS))
    text_ranges = _chunk_ranges(len(text), limit)
    if not text.strip() or not materials:
        return {
            'prompts': [], 'limit_chars': limit, 'text_chars': len(text),
            'text_ranges': text_ranges, 'material_chars': 0, 'material_ranges': [],
        }
    max_each = max(
        (len(str(item.get('text') or '')) for item in materials if isinstance(item, dict)),
        default=0,
    )
    block = D._materials_block(materials, limit_each=max(200, max_each))
    material_ranges = _chunk_ranges(len(block), limit)
    prompts = []
    for text_index, (ts, te) in enumerate(text_ranges):
        for material_index, (ms, me) in enumerate(material_ranges):
            prompt = (
                '【规范素材（片段 %d/%d，字符区间 [%d,%d)）】\n%s\n\n'
                '【草稿（片段 %d/%d，字符区间 [%d,%d)）】\n%s\n\n只输出 JSON 数组。'
                % (material_index + 1, len(material_ranges), ms, me, block[ms:me],
                   text_index + 1, len(text_ranges), ts, te, text[ts:te])
            )
            prompts.append({
                'text_index': text_index, 'material_index': material_index,
                'text_range': [ts, te], 'material_range': [ms, me],
                'prompt': prompt,
            })
    return {
        'prompts': prompts, 'limit_chars': limit, 'text_chars': len(text),
        'text_ranges': text_ranges, 'material_chars': len(block),
        'material_ranges': material_ranges,
    }


def _model_report_fields(plan: dict, attempts: int, good_pairs, errors: list[dict],
                         *, skip_reason: str = '') -> dict:
    text_ranges = list(plan.get('text_ranges') or [])
    material_ranges = list(plan.get('material_ranges') or [])
    planned = len(plan.get('prompts') or [])
    good = set(good_pairs or ())
    text_covered = [
        item for index, item in enumerate(text_ranges)
        if material_ranges and all((index, mi) in good for mi in range(len(material_ranges)))
    ]
    material_covered = [
        item for index, item in enumerate(material_ranges)
        if text_ranges and all((ti, index) in good for ti in range(len(text_ranges)))
    ]
    covered_text_chars = sum(end - start for start, end in text_covered)
    covered_material_chars = sum(end - start for start, end in material_covered)
    text_chars = int(plan.get('text_chars') or 0)
    material_chars = int(plan.get('material_chars') or 0)
    checked = bool(planned and len(good) == planned and not errors)
    if checked:
        status = 'checked'
    elif good:
        status = 'partial'
    elif attempts or errors:
        status = 'failed'
    else:
        status = 'skipped'
    fields = {
        'model_checked': checked,
        'model_status': status,
        'model_attempts': int(attempts or 0),
        'model_successes': len(good),
        'model_errors': list(errors or []),
        'model_coverage': {
            'text_chars': text_chars,
            'text_ranges': text_ranges,
            'covered_text_ranges': text_covered,
            'covered_text_chars': covered_text_chars,
            'material_chars': material_chars,
            'material_ranges': material_ranges,
            'covered_material_ranges': material_covered,
            'covered_material_chars': covered_material_chars,
            'planned_calls': planned,
            'successful_calls': len(good),
            'failed_calls': len(errors or []),
            'truncated': bool(planned) and (
                covered_text_chars < text_chars
                or covered_material_chars < material_chars
            ),
        },
    }
    if skip_reason:
        fields['model_skip_reason'] = skip_reason
    return fields


def _json_array_checked(text):
    raw = str(text or '').strip()
    if not raw:
        return None, '模型输出不是合法 JSON 数组'
    fenced = [
        item.strip()
        for item in re.findall(r'```(?:json)?\s*(.*?)```', raw, flags=re.I | re.S)
    ]
    for candidate in reversed(fenced):
        if not candidate:
            continue
        try:
            value = json.loads(candidate)
        except (TypeError, ValueError):
            continue
        if isinstance(value, list):
            return value, ''
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        value = None
    if isinstance(value, list):
        return value, ''
    decoder = json.JSONDecoder()
    found = None
    index = 0
    while True:
        start = raw.find('[', index)
        if start < 0:
            break
        try:
            value, end = decoder.raw_decode(raw[start:])
        except (TypeError, ValueError):
            index = start + 1
            continue
        if isinstance(value, list):
            found = value
            index = start + end
        else:
            index = start + 1
    if found is not None:
        return found, ''
    return None, '模型输出不是合法 JSON 数组'


def _json_array(text):
    data, _error = _json_array_checked(text)
    return data if data is not None else []


def _llm_rows_report(text, materials, limit_chars=7000):
    plan = _selfcheck_plan(text, materials, limit_chars)
    if not plan['prompts']:
        reason = 'no_materials_or_text' if not materials or not str(text or '').strip() else 'empty_plan'
        return [], _model_report_fields(plan, 0, set(), [], skip_reason=reason)
    rows = []
    attempts = 0
    good_pairs = set()
    errors = []
    for item in plan['prompts']:
        attempts += 1
        try:
            out = model_port.chat(
                [{'role': 'system', 'content': AUDIT_SYS},
                 {'role': 'user', 'content': item['prompt']}],
                temperature=0.1, max_tokens=3000, retries=1,
                extra={'thinking': {'type': 'disabled'}},
            )
            data, error = _json_array_checked(out)
            if data is None:
                errors.append({
                    'text_range': item['text_range'],
                    'material_range': item['material_range'],
                    'error': error,
                })
                continue
            good_pairs.add((item['text_index'], item['material_index']))
            for raw in data:
                row = _model_row(raw)
                if row is not None:
                    rows.append(row)
        except Exception as exc:  # noqa: BLE001 模型判据失败就用确定性判据
            errors.append({
                'text_range': item['text_range'],
                'material_range': item['material_range'],
                'error': f'{type(exc).__name__}: {exc}'[:300],
            })
    return rows, _model_report_fields(plan, attempts, good_pairs, errors)


def _llm_rows(text, materials, limit_chars=7000, report=None):
    rows, meta = _llm_rows_report(text, materials, limit_chars)
    if report is not None:
        report.update(meta)
    return rows


def _dedupe(rows):
    out, seen = [], set()
    for r in rows:
        key = (r['原文片段'][:40], r['不符合点'][:40])
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def audit(text: str, materials: list[dict], spec: dict | None = None,
          conflicts: list[dict] | None = None, *, use_llm: bool = True) -> dict:
    """步骤4。返回 {'rows','score','checked','by_lib'}。"""
    spec = spec or {'sections': []}
    rows = []
    rows += _check_marked(text, materials)
    rows += _check_superseded(text, materials)
    rows += _check_unverifiable_std(text, materials)
    rows += _check_numbers(text, materials)
    rows += _check_sections(text, spec)
    rows += _check_conflicts(text, conflicts or [])
    model_meta = {}
    if use_llm:
        model_rows, model_meta = _llm_rows_report(text, materials)
        rows += model_rows
    else:
        plan = _selfcheck_plan(text, materials)
        model_meta = _model_report_fields(
            plan, 0, set(), [], skip_reason='disabled'
        )
    rows = _dedupe(rows)

    penalty = sum(SEV_PENALTY.get(r.get('严重程度'), 3) for r in rows
                  if not r.get('无依据'))
    score = max(0, 100 - min(PENALTY_CAP, penalty))
    ungrounded = sum(1 for r in rows if r.get('无依据'))
    by_lib = {}
    for r in rows:
        by_lib[r['来源库']] = by_lib.get(r['来源库'], 0) + 1
    result = {
        'rows': rows, 'score': score, 'checked': len(D.SENT_SPLIT.split(text or '')),
        'by_lib': by_lib, 'passed': not rows, 'ungrounded': ungrounded,
    }
    result.update(model_meta)
    return result


def to_markdown(result: dict) -> str:
    out = ['| # | 原文片段 | 规范原文 | 不符合点 | 修改建议 | 来源库 | 严重程度 |',
           '|---|---|---|---|---|---|---|']
    for i, r in enumerate(result.get('rows') or [], 1):
        out.append('| %d | %s | %s | %s | %s | %s | %s |' % (
            i, _cell(r['原文片段']), _cell(r['规范原文']), _cell(r['不符合点']),
            _cell(r['修改建议']), _cell(r['来源库']), r.get('严重程度', '')))
    if not result.get('rows'):
        out.append('| — | 无差异 | — | 未发现不符合项 | — | — | — |')
    return '\n'.join(out)


def _cell(s):
    return str(s or '').replace('|', '／').replace('\n', ' ')
