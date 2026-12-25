"""W-14 / S-516：长原稿分段处理、全文覆盖记录与预览标注。

这里的函数只服务任务路径（review/revise/polish）的长原稿：

- 原稿全文由写作 case 持久化，预览只在日志/提示中显式标注；
- 模型处理按字符区间无损分段，覆盖全部原文后再合并结果；
- 结构/数字/差异等确定性校验仍读取全文，本模块只记录覆盖范围。
"""

from __future__ import annotations

import difflib
import json
import math
import re
from datetime import datetime
from typing import Any

LONG_DRAFT_THRESHOLD = 24_000
LONG_DRAFT_CHUNK_CHARS = 12_000
PROMPT_PREVIEW_CHARS = 600
CONTEXT_PREVIEW_CHARS = 16_000

_VERDICT_RANK = {'pass': 0, 'warn': 1, 'fail': 2}
_SEPARATORS = ('\n\n', '\n', '。', '！', '？', '；', '.', '!', '?', ';', '，', ',', '、', ' ')


class LongDraftError(RuntimeError):
    """长原稿无法完整分段/合并时直接失败，不能悄悄退化为截断稿。"""


def preview_for_prompt(
    text: Any,
    *,
    limit: int = LONG_DRAFT_THRESHOLD,
    chars: int = PROMPT_PREVIEW_CHARS,
) -> str:
    """模板里的原稿预览：不超过阈值返回全文，超过时返回带字数标注的预览。"""

    value = str(text or '')
    if len(value) <= limit:
        return value
    return (
        f'{value[:chars]}\n\n'
        f'【原稿预览】仅展示前 {chars} 字，共 {len(value)} 字；'
        '完整原稿由系统按分段输入并合并处理。'
    )


def bounded_preview(
    text: Any,
    *,
    limit: int = CONTEXT_PREVIEW_CHARS,
    label: str = '原稿',
) -> str:
    """日志/上下文中的预览：超过上限必须明确标注总字数与分段处理。"""

    value = str(text or '')
    if len(value) <= limit:
        return value
    return (
        f'{value[:limit]}\n\n'
        f'【{label}预览】仅展示前 {limit} 字，共 {len(value)} 字；'
        '完整内容由系统按分段输入并合并处理，不以本预览代替全文。'
    )


def _split_end(text: str, start: int, end: int, chunk_chars: int) -> int:
    window = text[start:end]
    best = 0
    for separator in _SEPARATORS:
        position = window.rfind(separator)
        if position < 0:
            continue
        candidate = start + position + len(separator)
        if candidate - start < max(1, chunk_chars // 2):
            continue
        if candidate <= end:
            best = max(best, candidate)
    return best if start < best < end else end


def split_spans(text: Any, chunk_chars: int = LONG_DRAFT_CHUNK_CHARS) -> list[dict[str, Any]]:
    """按字符区间无损分段；所有 span 首尾相接拼回原文，不丢尾、不重复。"""

    value = str(text or '')
    total = len(value)
    if total == 0:
        return []
    size = max(1, int(chunk_chars))
    spans: list[dict[str, Any]] = []
    start = 0
    while start < total:
        end = min(total, start + size)
        if end < total:
            end = _split_end(value, start, end, size)
        spans.append(
            {
                'index': len(spans) + 1,
                'start': start,
                'end': end,
                'text': value[start:end],
            }
        )
        start = end
    return spans


def _covered_length(ranges: list[list[int]]) -> int:
    if not ranges:
        return 0
    ordered = sorted((int(a), int(b)) for a, b in ranges)
    total = 0
    current_start, current_end = ordered[0]
    for start, end in ordered[1:]:
        if start > current_end:
            total += current_end - current_start
            current_start, current_end = start, end
        else:
            current_end = max(current_end, end)
    return total + (current_end - current_start)


def coverage_entry(
    total_chars: int,
    ranges: Any,
    *,
    segments: int | None = None,
    mode: str = 'chunked',
    source: str = '',
    truncated: bool | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """统一的覆盖记录：总长、已覆盖区间、段数、截断情况。"""

    total = max(0, int(total_chars))
    clean: list[list[int]] = []
    for item in ranges or []:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue
        start = max(0, min(total, int(item[0])))
        end = max(0, min(total, int(item[1])))
        if end > start:
            clean.append([start, end])
    covered = _covered_length(clean)
    entry: dict[str, Any] = {
        'total_chars': total,
        'covered_chars': covered,
        'ranges': clean,
        'segments': int(segments) if segments is not None else len(clean),
        'truncated': (covered < total) if truncated is None else bool(truncated),
        'mode': mode,
        'source': source,
        'unit': 'char',
    }
    entry.update(extra)
    return entry


def draft_scope(text: Any) -> dict[str, Any]:
    """prepare 时的原稿范围记录：全文已存 case，长稿记录计划分段区间。"""

    value = str(text or '')
    if not value:
        return coverage_entry(0, [], segments=0, mode='empty', source='original_draft')
    long_draft = len(value) > LONG_DRAFT_THRESHOLD
    spans = split_spans(value) if long_draft else [{'start': 0, 'end': len(value)}]
    entry = coverage_entry(
        len(value),
        [(span['start'], span['end']) for span in spans],
        source='original_draft',
        mode='stored_chunk_plan' if long_draft else 'full',
    )
    entry['stored_chars'] = len(value)
    entry['stored_full'] = True
    entry['chunked_plan'] = bool(long_draft)
    entry['threshold'] = LONG_DRAFT_THRESHOLD
    entry['chunk_chars'] = LONG_DRAFT_CHUNK_CHARS
    entry['preview_chars'] = PROMPT_PREVIEW_CHARS if long_draft else 0
    return entry


def record_stage_coverage(case: dict[str, Any], key: str, entry: dict[str, Any]) -> dict[str, Any]:
    coverage = case.setdefault('coverage', {})
    if not isinstance(coverage, dict):
        coverage = {}
        case['coverage'] = coverage
    stages = coverage.setdefault('stages', {})
    if not isinstance(stages, dict):
        stages = {}
        coverage['stages'] = stages
    row = dict(entry)
    row.setdefault('recorded_at', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    stages[str(key)] = row
    return row


def _json_object(text: Any) -> dict[str, Any] | None:
    raw = str(text or '').strip()
    if not raw:
        return None
    candidates = [raw]
    candidates.extend(re.findall(r'```(?:json)?\s*(.*?)```', raw, flags=re.I | re.S))
    decoder = json.JSONDecoder()
    for candidate in candidates:
        for match in re.finditer(r'\{', candidate):
            try:
                value, _end = decoder.raw_decode(candidate[match.start() :])
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict):
                return value
    return None


def _clean_text_answer(answer: Any) -> str:
    raw = str(answer or '').strip()
    lines = raw.splitlines()
    if len(lines) >= 2 and lines[0].strip().startswith('```') and lines[-1].strip() == '```':
        raw = '\n'.join(lines[1:-1]).strip()
    return raw


def _merge_segment_parts(
    source_text: str, spans: list[dict[str, Any]], parts: list[str]
) -> str:
    """拼接分段正文时沿用每段原稿的尾部空白，避免额外换行影响结构比对。"""

    cleaned = [str(item or '').strip() for item in parts]
    if not cleaned or any(not item for item in cleaned):
        raise LongDraftError('分段结果存在空段，拒绝拼接不完整正文')
    if len(cleaned) != len(spans):
        raise LongDraftError('分段结果数量与原稿分段不一致，拒绝拼接不完整正文')
    out: list[str] = []
    for span, part in zip(spans, cleaned):
        original_part = source_text[span['start'] : span['end']]
        trail = original_part[len(original_part.rstrip()) :]
        out.append(part + trail)
    return ''.join(out)


def _segment_note(
    index: int,
    total_segments: int,
    total_chars: int,
    start: int,
    end: int,
    *,
    strategy: str,
    label: str,
) -> str:
    head = (
        f'【系统分段 {index}/{total_segments}】{label}全文共 {total_chars} 字，'
        f'本段为第 {index} 段，字符区间 [{start}, {end})。'
    )
    if strategy == 'review_issues':
        extra = (
            '本次只审阅本段，loc 请写到本段内可定位的文字；'
            '其余段由系统依次审阅并合并意见，不要伪称看过其他段。'
        )
    elif strategy == 'text':
        extra = (
            '请只输出本段对应的修改后正文（保留本段原有段落/标题/换行，不要输出其他段、'
            '不要 JSON、不要代码块）；系统会按顺序合并各段。'
        )
    elif strategy == 'json_revised':
        extra = (
            '请只输出本段对应的 JSON：{"revised":"本段修改后正文","changes":[...]}；'
            'revised 只包含本段正文，changes 只列本段改动；系统会按顺序合并各段。'
        )
    elif strategy == 'verify_pair':
        extra = (
            '本次只核对本段（结合对应原稿分段与改动对照）；'
            '只对本段能够核对到的内容给出判定，不在本段的意见/内容由其他分段核对，'
            '不要因为没看到其他段而判 fail；'
            '输出 JSON items/verdict（如适用可含 false_positives）；'
            '系统会合并各段判定，任一段 fail 即整体不通过。'
        )
    else:
        extra = '本次只处理本段；系统会按顺序合并各段。'
    return f'{head}{extra}\n'


def review_chunk_prompts(
    base_text: str,
    source_text: str,
    *,
    label: str,
) -> list[dict[str, Any]]:
    """把双审输入中的原稿预览替换为逐段原文；每个字符只出现于一个分段。"""

    spans = split_spans(source_text)
    preview = preview_for_prompt(source_text)
    if preview not in base_text:
        raise LongDraftError('长原稿分段定位失败：审校提示中未找到明确标注的原稿预览')
    prompts: list[dict[str, Any]] = []
    for span in spans:
        note = _segment_note(
            span['index'],
            len(spans),
            len(source_text),
            span['start'],
            span['end'],
            strategy='review_issues',
            label=label,
        )
        block = f'{note}{span["text"]}'
        prompts.append(
            {
                'index': span['index'],
                'start': span['start'],
                'end': span['end'],
                'prompt': base_text.replace(preview, block, 1),
            }
        )
    return prompts


def merge_issue_answers(answers: list[str]) -> str:
    """合并分段 A5/A6 输出；任一段不是有效 JSON 时返回不可解析文本让门禁失败。"""

    issues: list[Any] = []
    for index, answer in enumerate(answers, 1):
        data = _json_object(answer)
        if not isinstance(data, dict) or not isinstance(data.get('issues'), list):
            return f'分段审校第 {index} 段输出不是含 issues 数组的有效 JSON'
        issues.extend(data['issues'])
    return json.dumps({'issues': issues, 'segments': len(answers)}, ensure_ascii=False)


def _line_map(
    original_lines: list[str], final_lines: list[str]
) -> list[tuple[int, int] | None]:
    """把最终稿每一行映射到原稿行区间；删除的行挂到相邻行，保证原稿全行被覆盖。"""

    maps: list[tuple[int, int] | None] = [None] * len(final_lines)
    orphans: list[tuple[int, list[int]]] = []
    matcher = difflib.SequenceMatcher(None, original_lines, final_lines, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            for offset in range(j2 - j1):
                maps[j1 + offset] = (i1 + offset, i1 + offset + 1)
        elif tag == 'replace':
            orig_len = i2 - i1
            final_len = j2 - j1
            if final_len <= 0:
                orphans.append((j1, list(range(i1, i2))))
                continue
            for offset in range(final_len):
                start = i1 + (offset * orig_len) // final_len
                end = i1 + ((offset + 1) * orig_len) // final_len
                if start >= i2:
                    maps[j1 + offset] = None
                    continue
                if end <= start:
                    end = min(i2, start + 1)
                maps[j1 + offset] = (start, end)
        elif tag == 'delete':
            orphans.append((j1, list(range(i1, i2))))
    if not final_lines:
        return maps
    for position, indices in orphans:
        if not indices:
            continue
        target = position - 1 if position > 0 else min(position, len(final_lines) - 1)
        target = max(0, min(target, len(final_lines) - 1))
        current = maps[target]
        if current is None:
            maps[target] = (min(indices), max(indices) + 1)
        else:
            maps[target] = (
                min(current[0], min(indices)),
                max(current[1], max(indices) + 1),
            )
    covered: set[int] = set()
    for item in maps:
        if item:
            covered.update(range(*item))
    missing = [index for index in range(len(original_lines)) if index not in covered]
    if missing:
        target = next(
            (index for index in range(len(maps) - 1, -1, -1) if maps[index] is not None),
            0,
        )
        current = maps[target] or (min(missing), max(missing) + 1)
        maps[target] = (min(current[0], min(missing)), max(current[1], max(missing) + 1))
    return maps


def _line_starts(lines: list[str]) -> list[int]:
    starts: list[int] = []
    position = 0
    for line in lines:
        starts.append(position)
        position += len(line)
    starts.append(position)
    return starts


def _line_range_for_span(
    starts: list[int], span_start: int, span_end: int
) -> tuple[int, int]:
    first = 0
    last = len(starts) - 2
    for index in range(len(starts) - 1):
        line_start = starts[index]
        line_end = starts[index + 1]
        if line_end > span_start and line_start < span_end:
            first = index
            break
    for index in range(len(starts) - 2, -1, -1):
        line_start = starts[index]
        line_end = starts[index + 1]
        if line_end > span_start and line_start < span_end:
            last = index
            break
    return first, last


def pair_segments(original: str, final: str) -> list[dict[str, Any]]:
    """A8 逐段核对用的配对分段：长文档按段覆盖，短文档保留全文上下文。"""

    original = str(original or '')
    final = str(final or '')
    if len(final) > LONG_DRAFT_THRESHOLD:
        final_spans = split_spans(final)
        final_lines = final.splitlines(keepends=True)
        original_lines = original.splitlines(keepends=True)
        final_starts = _line_starts(final_lines)
        original_starts = _line_starts(original_lines)
        maps = _line_map(original_lines, final_lines) if final_lines else []
        chunk_original = len(original) > LONG_DRAFT_THRESHOLD
        segments: list[dict[str, Any]] = []
        for span in final_spans:
            if chunk_original:
                first, last = _line_range_for_span(final_starts, span['start'], span['end'])
                indices: set[int] = set()
                for line_index in range(first, last + 1):
                    mapping = maps[line_index] if line_index < len(maps) else None
                    if mapping:
                        indices.update(range(mapping[0], mapping[1]))
                if indices:
                    orig_first = min(indices)
                    orig_last = max(indices) + 1
                    orig_text = ''.join(original_lines[orig_first:orig_last])
                    orig_start = original_starts[orig_first]
                    orig_end = original_starts[orig_last]
                else:
                    orig_text = ''
                    orig_start = 0
                    orig_end = 0
                if len(orig_text) > LONG_DRAFT_CHUNK_CHARS * 2:
                    # 单行/超长段落会让行映射把整篇原稿贴进每个分段；改用
                    # 比例字符区间，保证每个分段上下文有界且首尾仍覆盖全文。
                    ratio = len(original) / max(1, len(final))
                    orig_start = int(span['start'] * ratio)
                    orig_end = (
                        len(original)
                        if span['end'] >= len(final)
                        else math.ceil(span['end'] * ratio)
                    )
                    orig_start = max(0, min(len(original), orig_start))
                    orig_end = max(orig_start, min(len(original), orig_end))
                    orig_text = original[orig_start:orig_end]
            else:
                orig_text = original
                orig_start = 0
                orig_end = len(original)
            segments.append(
                {
                    'index': span['index'],
                    'final_text': span['text'],
                    'final_start': span['start'],
                    'final_end': span['end'],
                    'orig_text': orig_text,
                    'orig_start': orig_start,
                    'orig_end': orig_end,
                }
            )
        return segments
    if len(original) > LONG_DRAFT_THRESHOLD:
        segments = []
        for span in split_spans(original):
            segments.append(
                {
                    'index': span['index'],
                    'final_text': final,
                    'final_start': 0,
                    'final_end': len(final),
                    'orig_text': span['text'],
                    'orig_start': span['start'],
                    'orig_end': span['end'],
                }
            )
        return segments
    return []


def _pair_coverage(original: str, final: str, segments: list[dict[str, Any]], mode: str) -> dict[str, Any]:
    if segments:
        final_ranges = [[item['final_start'], item['final_end']] for item in segments]
        original_ranges = [
            [item['orig_start'], item['orig_end']]
            for item in segments
            if item['orig_end'] > item['orig_start']
        ]
    else:
        final_ranges = [[0, len(final)]] if final else []
        original_ranges = [[0, len(original)]] if original else []
    entry = coverage_entry(
        len(final),
        final_ranges,
        segments=max(1, len(segments)) if (final or original) else 0,
        mode=mode,
        source='original_draft+draft',
        original_total_chars=len(original),
        original_ranges=original_ranges,
        original_covered_chars=_covered_length(original_ranges),
        original_truncated=_covered_length(original_ranges) < len(original),
    )
    return entry


def merge_verify_answers(answers: list[str]) -> str:
    """合并 A8 逐段 items/verdict；任一段解析失败或 fail 都按失败处理。"""

    merged: dict[str, dict[str, Any]] = {}
    names: list[str] = []
    false_positives: list[dict[str, Any]] = []
    verdicts: list[str] = []
    for index, answer in enumerate(answers, 1):
        data = _json_object(answer)
        if not isinstance(data, dict):
            return f'分段终审第 {index} 段输出不是有效 JSON'
        raw_items = data.get('items')
        if not isinstance(raw_items, list):
            return f'分段终审第 {index} 段缺少 items 数组'
        verdict = str(data.get('verdict') or '').strip().lower()
        if verdict in ('pass', '通过', 'ok'):
            verdict = 'pass'
        elif verdict in ('needs_revision', 'needs-revision', 'fail', '不通过', '不合规'):
            verdict = 'fail'
        else:
            return f'分段终审第 {index} 段 verdict 非法'
        verdicts.append(verdict)
        for item in raw_items:
            if not isinstance(item, dict):
                return f'分段终审第 {index} 段 items 存在非对象项'
            name = str(item.get('name') or '').strip()
            if not name:
                return f'分段终审第 {index} 段 items 缺少名称'
            item_verdict = str(item.get('verdict') or '').strip().lower()
            if item_verdict in ('pass', '通过', 'ok'):
                item_verdict = 'pass'
            elif item_verdict in ('warn', 'warning', '存疑', '待确认'):
                item_verdict = 'warn'
            elif item_verdict in ('fail', '不合规', 'needs_revision', 'needs-revision'):
                item_verdict = 'fail'
            else:
                return f'分段终审第 {index} 段 items.verdict 非法'
            note = str(item.get('note') or '').strip()
            key = name[:80]
            if key not in merged:
                merged[key] = {'name': key, 'verdict': item_verdict, 'note': note[:240]}
                names.append(key)
            else:
                row = merged[key]
                if _VERDICT_RANK[item_verdict] > _VERDICT_RANK[row['verdict']]:
                    row['verdict'] = item_verdict
                if note and note not in row['note']:
                    row['note'] = f'{row["note"]}；{note}'.strip('；')[:240]
        raw_false = data.get('false_positives')
        if isinstance(raw_false, list):
            false_positives.extend(item for item in raw_false if isinstance(item, dict))
    if not names:
        names = ['分段终审复核']
        passed = all(value == 'pass' for value in verdicts)
        merged[names[0]] = {
            'name': names[0],
            'verdict': 'pass' if passed else 'fail',
            'note': f'{len(answers)} 个分段均已核对',
        }
    items = [merged[name] for name in names]
    all_pass = all(value == 'pass' for value in verdicts) and not any(
        row['verdict'] == 'fail' for row in items
    )
    result: dict[str, Any] = {
        'items': items,
        'verdict': 'pass' if all_pass else 'needs_revision',
    }
    if false_positives:
        seen: set[str] = set()
        deduped: list[dict[str, Any]] = []
        for row in false_positives:
            key = str(row.get('issue_id') or row.get('id') or '')
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            deduped.append(row)
        result['false_positives'] = deduped
    return json.dumps(result, ensure_ascii=False)


def _replace_pair_prompt(
    base_text: str,
    original: str,
    final: str,
    segment: dict[str, Any],
    total_segments: int,
) -> str:
    original_preview = preview_for_prompt(original)
    final_preview = preview_for_prompt(final)
    prompt = base_text
    if original_preview and original_preview in prompt:
        if len(original) > LONG_DRAFT_THRESHOLD:
            note = _segment_note(
                segment['index'],
                total_segments,
                len(original),
                segment['orig_start'],
                segment['orig_end'],
                strategy='verify_pair',
                label='原稿',
            )
            original_block = f'{note}{segment["orig_text"]}' if segment['orig_text'] else (
                f'{note}（本段为新增内容，原稿无对应段落）'
            )
        else:
            original_block = f'【原稿全文】\n{original}'
        prompt = prompt.replace(original_preview, original_block, 1)
    if final_preview and final_preview in prompt:
        note = _segment_note(
            segment['index'],
            total_segments,
            len(final),
            segment['final_start'],
            segment['final_end'],
            strategy='verify_pair',
            label='最终稿',
        )
        final_block = f'{note}{segment["final_text"]}'
        prompt = prompt.replace(final_preview, final_block, 1)
    elif not (original_preview and original_preview in base_text):
        raise LongDraftError('长原稿分段定位失败：终审提示中未找到明确标注的原稿预览')
    return prompt


async def run_writing_long_draft(
    ap: Any,
    runtime: Any,
    message: Any,
    *,
    plain_config: dict[str, Any],
    marker: dict[str, Any],
    text: str,
    step_id: str,
    processor_id: str | None,
) -> str | None:
    """任务路径 agent 节点的长稿入口；返回 None 时调用方走原单次调用。"""

    from ..workflow import agents as workflow_agents

    service = getattr(ap, 'product_writing', None)
    cases = getattr(service, 'cases', None) if service is not None else None
    case_id = str(marker.get('case_id') or '')
    if cases is None or not case_id:
        return None
    try:
        case = cases.get(case_id)
    except Exception:  # noqa: BLE001 - 旧调用/测试无 case 时保持原行为
        return None
    task = str(case.get('task_type') or '')
    if task not in ('review', 'revise', 'polish'):
        return None
    stage = str(marker.get('stage') or 'task')
    strategy = str(marker.get('strategy') or 'text')
    try:
        round_no = int(marker.get('round') or 1)
    except (TypeError, ValueError):
        round_no = 1
    coverage_key = f'{stage}.round{round_no}'
    original = str(case.get('original_draft') or '')
    current = str((case.get('draft') or {}).get('text') or '')

    def save_coverage(entry: dict[str, Any]) -> None:
        try:
            latest = cases.get(case_id)
        except Exception:  # noqa: BLE001
            latest = case
        record_stage_coverage(latest, coverage_key, entry)
        try:
            cases.save(latest)
        except Exception:  # noqa: BLE001 - 覆盖记录失败不伪装成功，交给上层报错
            raise

    if strategy == 'verify_pair':
        if not original.strip() and not current.strip():
            return None
        pair_long = len(original) > LONG_DRAFT_THRESHOLD or len(current) > LONG_DRAFT_THRESHOLD
        if not pair_long:
            entry = _pair_coverage(original, current, [], 'full')
            entry['strategy'] = strategy
            save_coverage(entry)
            return None
        segments = pair_segments(original, current)
        if not segments:
            return None
        answers: list[str] = []
        for segment in segments:
            prompt = _replace_pair_prompt(text, original, current, segment, len(segments))
            answer = await workflow_agents.run_agent(
                ap,
                runtime,
                message,
                config=plain_config,
                text=prompt,
                deliver=False,
                use_history=False,
                step_id=f'{step_id}:seg{segment["index"]}',
                processor_id=processor_id,
            )
            answers.append(str(answer or ''))
        entry = _pair_coverage(original, current, segments, 'chunked')
        entry['strategy'] = strategy
        entry['completed_segments'] = len(answers)
        merged = merge_verify_answers(answers)
        save_coverage(entry)
        return merged

    source_name = str(marker.get('source') or 'original_draft')
    source_text = original if source_name == 'original_draft' else current
    if not source_text.strip():
        return None
    if len(source_text) <= LONG_DRAFT_THRESHOLD:
        entry = coverage_entry(
            len(source_text),
            [[0, len(source_text)]],
            segments=1,
            mode='full',
            source=source_name,
        )
        entry['strategy'] = strategy
        save_coverage(entry)
        return None
    spans = split_spans(source_text)
    preview = preview_for_prompt(source_text)
    if preview not in text:
        raise LongDraftError('长原稿分段定位失败：提示词中未找到明确标注的原稿预览')
    label = '原稿' if source_name == 'original_draft' else '当前稿'
    answers = []
    for span in spans:
        note = _segment_note(
            span['index'],
            len(spans),
            len(source_text),
            span['start'],
            span['end'],
            strategy=strategy,
            label=label,
        )
        prompt = text.replace(preview, f'{note}{span["text"]}', 1)
        answer = await workflow_agents.run_agent(
            ap,
            runtime,
            message,
            config=plain_config,
            text=prompt,
            deliver=False,
            use_history=False,
            step_id=f'{step_id}:seg{span["index"]}',
            processor_id=processor_id,
        )
        answers.append(str(answer or ''))
    entry = coverage_entry(
        len(source_text),
        [(span['start'], span['end']) for span in spans],
        source=source_name,
        mode='chunked',
    )
    entry['strategy'] = strategy
    entry['completed_segments'] = len(answers)

    def failed_entry(completed: int) -> dict[str, Any]:
        done = spans[: max(0, completed)]
        failed = coverage_entry(
            len(source_text),
            [(span['start'], span['end']) for span in done],
            segments=len(spans),
            mode='chunked',
            source=source_name,
            truncated=True,
            completed_segments=max(0, completed),
            strategy=strategy,
        )
        return failed

    if strategy == 'text':
        parts: list[str] = []
        for index, answer in enumerate(answers, 1):
            cleaned = _clean_text_answer(answer)
            if not cleaned:
                save_coverage(failed_entry(index - 1))
                raise LongDraftError(
                    f'长原稿分段处理第 {index} 段未返回正文，拒绝拼接不完整结果'
                )
            parts.append(cleaned)
        merged = _merge_segment_parts(source_text, spans, parts)
    elif strategy == 'json_revised':
        revised_parts: list[str] = []
        changes: list[Any] = []
        for index, answer in enumerate(answers, 1):
            data = _json_object(answer)
            if not isinstance(data, dict):
                save_coverage(failed_entry(index - 1))
                raise LongDraftError(
                    f'长原稿分段处理第 {index} 段不是有效 JSON，拒绝拼接不完整结果'
                )
            revised = str(data.get('revised') or '').strip()
            if not revised:
                save_coverage(failed_entry(index - 1))
                raise LongDraftError(
                    f'长原稿分段处理第 {index} 段缺少 revised 正文，拒绝拼接不完整结果'
                )
            revised_parts.append(revised)
            raw_changes = data.get('changes')
            if isinstance(raw_changes, list):
                changes.extend(item for item in raw_changes if isinstance(item, dict))
        merged = json.dumps(
            {
                'revised': _merge_segment_parts(source_text, spans, revised_parts),
                'changes': changes,
            },
            ensure_ascii=False,
        )
    else:
        raise LongDraftError(f'未知长原稿分段策略：{strategy}')
    save_coverage(entry)
    return merged
