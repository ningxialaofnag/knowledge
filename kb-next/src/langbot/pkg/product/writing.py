"""默认写作工作流：5 个角色、强制自检、有界两轮、门禁与文件交付。

本模块把旧 ``writing_v2`` 的确定性门禁/打包能力接到 LangBot Workflow：

- ``ProductWritingService`` 负责建默认写作 Workflow、注入当前模型、运行并
  把步骤/角色进度与最终 ``reply`` 映射为产品事件；
- 角色 Agent 仍走内置 Runner（同进程、无 Plugin Runtime），角色之间
  ``use_history=false``、``deliver=collect``，不写用户 transcript；
- 门禁与打包是产品 operation（见 ``api/application/writing_operations.py``），
  不是提示词里的“请自检”。
"""

from __future__ import annotations

import asyncio
import copy
import difflib
import hashlib
import json
import logging
import os
import re
import time
import unicodedata
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from kb_core import config as kb_config

from ..agent.runner.id import BUILTIN_LOCAL_AGENT_RUNNER_ID
from .files import ProductFileService
from .settings import repo_root
from .skill_injection import estimate_tokens
from .writing_long_draft import (
    LONG_DRAFT_THRESHOLD,
    bounded_preview,
    coverage_entry,
    draft_scope,
    merge_issue_answers,
    preview_for_prompt,
    record_stage_coverage,
    review_chunk_prompts,
    split_spans,
)
from .writing_readiness import build_readiness
from .writing_review import build_review_checklist
from .writing_tool_audit import record_tool_plan
from .writing_tools import (
    ROLE_STAGE,
    build_tool_snapshot,
    plugin_runtime_snapshot,
    role_required_tools,
    role_tool_plan,
)

logger = logging.getLogger(__name__)

WRITING_WORKFLOW_NAME = '知识中枢写作（默认）'
WRITING_WORKFLOW_VERSION = 4
WRITING_WORKFLOW_MARKER = f'writing=v{WRITING_WORKFLOW_VERSION}'
WRITING_WORKFLOW_DESCRIPTION = (
    '知识中枢内置：写前 Grill Me 需求访谈→方案/证据并行；'
    '起草→自检→结构审与事实审并发→修订润色→终审；未通过最多再走一轮。'
    f'{WRITING_WORKFLOW_MARKER}'
)
MAX_ROUNDS = 2
DEFAULT_RUN_TIMEOUT_SECONDS = 3600
MAX_RUN_TIMEOUT_SECONDS = 7200
DEFAULT_AGENT_TIMEOUT_SECONDS = 1800
MAX_AGENT_TIMEOUT_SECONDS = 7200
MAX_CASE_ID_LENGTH = 64
ROLE_ORDER = ('draft', 'initial', 'detailed', 'revise', 'final')
ROLE_LABELS = {
    'draft': '起草',
    'initial': '初审',
    'detailed': '详审',
    'final': '终审',
    'revise': '修订',
}
# T3-5：A5/A6 各自只拿自己那份清单；模板引用在 prepare.result 中取。
REVIEW_A5_REF = (
    '【结构审校清单（A5，只查结构/逻辑/文体，事实由 A6 负责）】\n'
    '{{ prepare.result.review_checklist.a5 }}\n\n'
)
REVIEW_A6_REF = (
    '【事实审校清单（A6，只查事实/数字/引用，结构由 A5 负责）】\n'
    '{{ prepare.result.review_checklist.a6 }}\n\n'
)

# T3-3：任务包决定角色子集；write 仍用完整 A1–A8 主图，其余任务各自
# 组一条独立路径。角色数量不增不减，任务路径不得绕过 A8 或门禁。
TASK_TYPES = ('write', 'revise', 'review', 'polish')
TASK_ROLE_SUBSETS = {
    'write': ('A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7', 'A8'),
    'revise': ('A1', 'A2', 'A4', 'A5', 'A6', 'A7', 'A8'),
    'review': ('A1', 'A5', 'A6', 'A8'),
    'polish': ('A1', 'A7', 'A8'),
}
TASK_LABELS = {
    'write': '写作',
    'revise': '修改',
    'review': '审校',
    'polish': '润色',
}
# 任务路径使用的节点集合；与 write 的固定骨架分开校验，避免把任务分支
# 塞进主图导致 A1–A8 固定校验失败。
TASK_GRAPH_NODE_TYPES = {
    'revise': {
        'start': 'start',
        'prepare': 'operation',
        'has_source': 'condition',
        'task_draft': 'agent',
        'task_capture': 'operation',
        'review_parallel': 'operation',
        'gate_initial': 'operation',
        'gate_detailed': 'operation',
        'task_revise': 'agent',
        'task_collect': 'operation',
        'review_final': 'agent',
        'gate_final': 'operation',
        'round1_pass': 'condition',
        'pack_pass': 'operation',
        'pack_fail': 'operation',
        'reply_pass': 'reply',
        'reply_fail': 'reply',
        'reply_no_source': 'reply',
    },
    'review': {
        'start': 'start',
        'prepare': 'operation',
        'has_source': 'condition',
        'review_parallel': 'operation',
        'gate_initial': 'operation',
        'gate_detailed': 'operation',
        'review_final': 'agent',
        'gate_final': 'operation',
        'round1_pass': 'condition',
        'pack_pass': 'operation',
        'pack_fail': 'operation',
        'reply_pass': 'reply',
        'reply_fail': 'reply',
        'reply_no_source': 'reply',
    },
    'polish': {
        'start': 'start',
        'prepare': 'operation',
        'has_source': 'condition',
        'task_revise': 'agent',
        'task_collect': 'operation',
        'review_final': 'agent',
        'gate_final': 'operation',
        'round1_pass': 'condition',
        'pack_pass': 'operation',
        'pack_fail': 'operation',
        'reply_pass': 'reply',
        'reply_fail': 'reply',
        'reply_no_source': 'reply',
    },
}
ROLE_PROMPT_FILES = {
    'draft': 'draft.md',
    'initial': 'review_initial.md',
    'detailed': 'review_detailed.md',
    'final': 'review_final.md',
    'task_review_final': 'task_review_final.md',
    'task_polish': 'task_polish.md',
    'task_polish_final': 'task_polish_final.md',
    'task_revise_final': 'task_revise_final.md',
    'revise': 'revise.md',
}
# W-13/S-518：仅用于识别“仍是升级前默认提示词”的 A7/A8 角色，
# 升级时换成带逐条闭环/误报留证契约的新默认；用户改过的提示词不覆盖。
REVIEW_CLOSURE_LEGACY_PROMPT_SHA256 = {
    'revise': {'ff448c368ddfcf41aaaa52962bd4c23c4eb99bbe7761fe878bc8f2f686c09e8b'},
    'final': {'467615af6528021d14d6a0a4e59a070c3cb8ed4f11ca0f57509659bf20f7aa3c'},
}
# 只允许角色使用只读/资料类 Host 工具；角色不能直接写文件或改知识库。
ROLE_ALLOWED_TOOLS = {
    'kb_conv_search',
    'kb_search',
    'kb_stats',
    'doc_read',
    'doc_check',
    'doc_rules',
    'doc_template_list',
    'doc_template_outline',
    'std_check',
    'web_search',
    'skill_list',
    'skill_load',
    'skill_read_file',
    'activate',
}
ROLE_TOOL_NAMES = {
    'kb_conv_search',
    'kb_search',
    'kb_ingest',
    'kb_stats',
    'kb_list_folders',
    'doc_read',
    'doc_write',
    'doc_long_write',
    'doc_revise',
    'doc_render',
    'doc_from_template',
    'doc_template_list',
    'doc_template_outline',
    'doc_add_image',
    'doc_check',
    'doc_rules',
    'pdf_write',
    'ppt_write',
    'xlsx_write',
    'diagram_make',
    'skill_list',
    'skill_load',
    'skill_read_file',
    'activate',
    'std_check',
    'web_search',
    'profile_get',
    'profile_set',
}


def _role_base_tools(graph: Any) -> dict[str, list[str]]:
    """T3-4：读取写作骨架里每个角色原本配置的只读工具（不改图）。"""

    out: dict[str, list[str]] = {}
    for node in (graph or {}).get('nodes') or []:
        if not isinstance(node, dict) or node.get('type') != 'agent':
            continue
        config = node.get('config') if isinstance(node.get('config'), dict) else {}
        role = str(config.get('role') or '')
        agent = config.get('agent') if isinstance(config.get('agent'), dict) else {}
        if not role:
            continue
        bucket = out.setdefault(role, [])
        for item in agent.get('allowed_tools') or []:
            name = str(item or '')
            if name and name not in bucket:
                bucket.append(name)
    return out


WRITING_MARK = '【无检索依据，属于推演内容，需人工确认】'

_HEADING_RE = re.compile(
    r'^(?:【小节】\s*\S.*|#{1,6}\s+\S.*|[一二三四五六七八九十百]+[、.]\s*\S.*|'
    r'（[一二三四五六七八九十百]+）\s*\S.*|\d+[、.]\s*\S.*)$'
)
_NUMBER_RE = re.compile(r'\d+(?:\.\d+)?(?:%|％|‰)?')
_PASTED_DRAFT_MARKER = re.compile(
    r'(?im)^[ \t>]*(?:原稿如下|原文如下|以下是原稿|以下是原文|'
    r'待修改原稿|待审原稿|待润色原稿|原稿|原文)[ \t]*[：:][ \t]*(?:\r?\n)?'
)


def _strip_outer_code_fence(text: str) -> str:
    lines = text.strip().splitlines()
    if (
        len(lines) >= 2
        and lines[0].strip().startswith('```')
        and lines[-1].strip() == '```'
    ):
        return '\n'.join(lines[1:-1]).strip()
    return text.strip()


def split_pasted_draft(text: Any) -> tuple[str, str]:
    """把“修改要求 + 原稿如下：…”拆成要求与原稿，避免指令段混进原稿。

    没有明确标记时原样返回，避免误删用户真正要改的正文。
    """

    raw = str(text or '').strip()
    matches = list(_PASTED_DRAFT_MARKER.finditer(raw))
    if not matches:
        return raw, raw
    marker = matches[-1]
    request = raw[: marker.start()].strip()
    draft = raw[marker.end() :].strip()
    if not draft:
        return raw, raw
    return request, _strip_outer_code_fence(draft)


def extract_pasted_draft(text: Any) -> str:
    return split_pasted_draft(text)[1]


def _change_without_trailing_note(text: Any) -> str:
    return re.sub(r'[（(][^（）()]*[）)]\s*$', '', str(text or '')).strip()


def _net_revision_changes(
    original: str,
    revised: str,
    hints: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """任务类修改/润色的对照以原稿→最终稿的真实差异为准。

    单步 A7 的 changes 只记录了 A7 自己的动作；A4 已经落地的修改、A4 引入
    又被 A7 清掉的中间标记，都不该出现在用户对照里。按原稿与最终稿逐行
    比对，既覆盖全部真实改动，也自动排除未变化项。
    """

    def norm(value: Any) -> str:
        return re.sub(r'\s+', '', str(value or ''))

    hints = hints or []
    original_lines = str(original or '').splitlines()
    revised_lines = str(revised or '').splitlines()
    out: list[dict[str, Any]] = []
    matcher = difflib.SequenceMatcher(None, original_lines, revised_lines)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            continue
        before = '\n'.join(original_lines[i1:i2]).strip()
        after = '\n'.join(revised_lines[j1:j2]).strip()
        if not before and not after:
            continue
        if norm(before) == norm(after):
            continue
        why = '原稿与修改稿逐行差异自动核对'
        for hint in hints:
            hint_after = norm(hint.get('after'))
            if hint_after and (
                hint_after == norm(after)
                or hint_after in norm(after)
                or norm(after) in hint_after
            ):
                why = str(hint.get('why') or why)
                break
        out.append(
            {
                'before': before[:160],
                'after': after[:160],
                'why': why[:120],
            }
        )
        if len(out) >= 40:
            break
    return out


def _structure_headings(text: Any) -> list[str]:
    """提取用于润色结构比对的结构标记，不把编号下的正文当成标题。

    章节/条款标题要原样保留，但“一、培训时间地点。……”这类列表项后面的
    正文、以及“3.1 实时数据库 指……”这类术语定义正文属于可润色内容。
    只比较编号加短标题，避免把正文语言改动误判成结构调整。
    """

    out: list[str] = []
    for raw in str(text or '').splitlines():
        line = raw.strip()
        if not line:
            continue
        if re.match(r'^#{1,6}\s+\S', line):
            out.append(line)
            continue
        if line.startswith('【小节】'):
            out.append(line.split('。', 1)[0].strip())
            continue
        m = re.match(
            r'^([一二三四五六七八九十百]+[、.]|（[一二三四五六七八九十百]+）)\s*(.+)$',
            line,
        )
        if m:
            rest = m.group(2).strip()
            title = rest.split('。', 1)[0].split('；', 1)[0].strip()
            if ' ' in title:
                title = title.split(' ', 1)[0].strip()
            if title:
                out.append(f'{m.group(1).strip()} {title}')
            continue
        m = re.match(r'^(\d+(?:\.\d+)*)([、.]|\s+)\s*(.+)$', line)
        if m:
            sep, rest = m.group(2), m.group(3).strip()
            if sep == '、' and rest[:1].isdigit():
                # “5.7、5.8、5.9所列……”是条款引用，不是标题。
                continue
            title = rest.split('。', 1)[0].split('；', 1)[0].strip()
            if ' ' in title:
                title = title.split(' ', 1)[0].strip()
            if title:
                out.append(f'{m.group(1)}{sep.strip()} {title}')
    return out


def _fact_numbers(text: Any) -> Counter[str]:
    return Counter(_NUMBER_RE.findall(str(text or '')))


def _task_case_full_draft(case: dict[str, Any], task: str) -> str:
    """任务路径确定性校验要读的全文稿：审校=原稿，修改/润色=当前稿。"""

    task = canonical_task(task) or 'write'
    original = str(case.get('original_draft') or '')
    current = str((case.get('draft') or {}).get('text') or '')
    if task == 'review':
        return original or current
    return current or original


def _task_draft_needs_case(text: Any, full: str) -> bool:
    """空稿或明确标注的预览稿都要回到 case 读取全文，不能用预览做校验。"""

    raw = str(text or '').strip()
    if not raw:
        return True
    if not full:
        return False
    if raw == preview_for_prompt(full).strip() or raw == bounded_preview(full).strip():
        return True
    return any(
        mark in raw
        for mark in ('【原稿预览】', '【已写内容预览】', '完整原稿由系统按分段输入并合并处理')
    ) and len(raw) < len(full)


def _task_final_guard_items(
    case: dict[str, Any], text: str, task: str, round_no: int
) -> list[dict[str, Any]]:
    """任务路径的确定性门禁；不替代 A8 的模型终审。"""

    items: list[dict[str, Any]] = []
    original = str(case.get('original_draft') or '')
    revision = (case.get('revisions') or {}).get(str(round_no)) or {}
    if task in ('revise', 'polish'):
        if revision and revision.get('applied') is False:
            items.append(
                {
                    'id': 'task-revision-applied',
                    'name': '修订/润色结果已应用',
                    'verdict': 'fail',
                    'note': str(revision.get('error') or '结果未应用'),
                }
            )
        if not original.strip():
            items.append(
                {
                    'id': 'task-original',
                    'name': '保留原稿',
                    'verdict': 'fail',
                    'note': '没有可复核的原稿',
                }
            )
        if not text.strip():
            items.append(
                {
                    'id': 'task-result',
                    'name': '修改/润色结果不为空',
                    'verdict': 'fail',
                    'note': '没有产出新稿',
                }
            )
    if task == 'polish':
        if _fact_numbers(original) != _fact_numbers(text):
            items.append(
                {
                    'id': 'task-facts',
                    'name': '数字和事实未被改动',
                    'verdict': 'fail',
                    'note': '润色前后数字集合不一致',
                }
            )
        if _structure_headings(original) != _structure_headings(text):
            items.append(
                {
                    'id': 'task-structure',
                    'name': '章节结构未被改动',
                    'verdict': 'fail',
                    'note': '润色前后章节标题不一致',
                }
            )
        if text.strip() in ('（无修改）', '本次无需修改。', '本次无需修改'):
            items.append(
                {
                    'id': 'task-placeholder',
                    'name': '不输出占位说明代替正文',
                    'verdict': 'fail',
                    'note': '润色稿必须是完整正文',
                }
            )
    if task == 'review':
        reviews = case.get('reviews') or {}
        if not reviews:
            items.append(
                {
                    'id': 'task-reviews',
                    'name': 'A5/A6 审校意见已产出',
                    'verdict': 'fail',
                    'note': '没有结构审/事实审记录',
                }
            )
        for stage, label in (('initial', 'A5 结构审'), ('detailed', 'A6 事实审')):
            record = (reviews.get(stage) or {}).get(str(round_no)) or {}
            if record.get('parse_error'):
                items.append(
                    {
                        'id': f'task-{stage}-parse',
                        'name': f'{label}意见可解析',
                        'verdict': 'fail',
                        'note': str(record.get('parse_error') or ''),
                    }
                )
            unanchored = [
                issue
                for issue in record.get('issues') or []
                if not issue.get('loc') or not issue.get('problem') or not issue.get('fix')
            ]
            if unanchored:
                items.append(
                    {
                        'id': f'task-{stage}-anchor',
                        'name': f'{label}意见有原文位置与修改建议',
                        'verdict': 'fail',
                        'note': f'{len(unanchored)} 条意见缺少定位/问题/建议',
                    }
                )
    return items


def _task_coverage_lines(case: dict[str, Any], task: str) -> list[str]:
    """任务交付文档里展示覆盖记录；旧 case 无覆盖台账时返回空。"""

    coverage = case.get('coverage') if isinstance(case.get('coverage'), dict) else {}
    stages = coverage.get('stages') if isinstance(coverage.get('stages'), dict) else {}
    if not stages:
        return []
    if task == 'review':
        keys = [
            key
            for key in stages
            if key.startswith('parallel_review.')
            or key.startswith('review.')
            or key.startswith('final.')
        ]
    elif task == 'polish':
        keys = [
            key
            for key in stages
            if key.startswith('polish.') or key.startswith('final.')
        ]
    else:
        keys = [
            key
            for key in stages
            if key.startswith('revise.')
            or key.startswith('parallel_review.')
            or key.startswith('final.')
        ]
    lines: list[str] = []
    for key in sorted(keys):
        row = stages.get(key)
        if not isinstance(row, dict) or row.get('total_chars') is None:
            continue
        ranges = row.get('ranges') if isinstance(row.get('ranges'), list) else []
        ranges_text = '、'.join(
            f'{item[0]}-{item[1]}'
            for item in ranges[:12]
            if isinstance(item, (list, tuple)) and len(item) == 2
        )
        if len(ranges) > 12:
            ranges_text += '…'
        lines.append(
            f'- 覆盖记录 {key}：共 {row.get("total_chars")} 字，'
            f'已覆盖 {row.get("covered_chars")} 字'
            f'（区间 {ranges_text or "无"}），{row.get("segments")} 段，'
            f'截断：{"是" if row.get("truncated") else "否"}'
        )
        if row.get('original_total_chars'):
            lines.append(
                f'  - 原稿全文 {row.get("original_total_chars")} 字；'
                f'原稿覆盖区间：{row.get("original_ranges") or "无"}'
                f'（截断：{"是" if row.get("original_truncated") else "否"}）'
            )
    return lines


REQUIRED_WRITING_NODES = {
    'start': 'start',
    'prepare': 'operation',
    'has_material': 'condition',
    'draft': 'agent',
    'selfcheck': 'operation',
    'gate_draft': 'operation',
    'draft_short': 'condition',
    'review_initial': 'agent',
    'review_parallel': 'operation',
    'gate_initial': 'operation',
    'review_detailed': 'agent',
    'gate_detailed': 'operation',
    'revise1': 'agent',
    'gate_revise1': 'operation',
    'selfcheck_after1': 'operation',
    'gate_draft_after1': 'operation',
    'review_final': 'agent',
    'gate_final': 'operation',
    'round1_pass': 'condition',
    'revise': 'agent',
    'gate_revise': 'operation',
    'selfcheck2': 'operation',
    'gate_draft2': 'operation',
    'review_initial2': 'agent',
    'review_parallel2': 'operation',
    'gate_initial2': 'operation',
    'review_detailed2': 'agent',
    'gate_detailed2': 'operation',
    'review_final2': 'agent',
    'gate_final2': 'operation',
    'round2_pass': 'condition',
    'pack_pass': 'operation',
    'pack_fail': 'operation',
    'reply_pass': 'reply',
    'reply_fail': 'reply',
    'reply_no_material': 'reply',
}
REQUIRED_WRITING_OPERATIONS = {
    'prepare': 'product.writing.prepare',
    'selfcheck': 'product.writing.selfcheck',
    'selfcheck2': 'product.writing.selfcheck',
    'selfcheck_after1': 'product.writing.selfcheck',
    'gate_draft': 'product.writing.gate.draft',
    'gate_draft2': 'product.writing.gate.draft',
    'gate_draft_after1': 'product.writing.gate.draft',
    'gate_initial': 'product.writing.gate.review',
    'gate_initial2': 'product.writing.gate.review',
    'gate_detailed': 'product.writing.gate.review',
    'gate_detailed2': 'product.writing.gate.review',
    'review_parallel': 'product.writing.review.parallel',
    'review_parallel2': 'product.writing.review.parallel',
    'gate_final': 'product.writing.gate.final',
    'gate_final2': 'product.writing.gate.final',
    'gate_revise': 'product.writing.revise.collect',
    'gate_revise1': 'product.writing.revise.collect',
    'pack_pass': 'product.writing.pack.pass',
    'pack_fail': 'product.writing.pack.fail',
}
REQUIRED_WRITING_EDGES = {
    ('start', None, 'prepare'),
    ('prepare', None, 'has_material'),
    ('has_material', 'yes', 'draft'),
    ('has_material', 'no', 'reply_no_material'),
    ('draft', None, 'selfcheck'),
    ('selfcheck', None, 'gate_draft'),
    ('gate_draft', None, 'draft_short'),
    ('draft_short', 'ok', 'review_parallel'),
    ('draft_short', 'short', 'pack_fail'),
    ('review_parallel', None, 'gate_initial'),
    ('gate_initial', None, 'gate_detailed'),
    ('gate_detailed', None, 'revise1'),
    ('revise1', None, 'gate_revise1'),
    ('gate_revise1', None, 'selfcheck_after1'),
    ('selfcheck_after1', None, 'gate_draft_after1'),
    ('gate_draft_after1', None, 'review_final'),
    ('review_final', None, 'gate_final'),
    ('gate_final', None, 'round1_pass'),
    ('round1_pass', 'pass', 'pack_pass'),
    ('round1_pass', 'revise', 'revise'),
    ('round1_pass', 'fail', 'pack_fail'),
    ('revise', None, 'gate_revise'),
    ('gate_revise', None, 'selfcheck2'),
    ('selfcheck2', None, 'gate_draft2'),
    ('gate_draft2', None, 'review_parallel2'),
    ('review_parallel2', None, 'gate_initial2'),
    ('gate_initial2', None, 'gate_detailed2'),
    ('gate_detailed2', None, 'review_final2'),
    ('review_final2', None, 'gate_final2'),
    ('gate_final2', None, 'round2_pass'),
    ('round2_pass', 'pass', 'pack_pass'),
    ('round2_pass', 'fail', 'pack_fail'),
    ('pack_pass', None, 'reply_pass'),
    ('pack_fail', None, 'reply_fail'),
}
REQUIRED_AGENT_ROLES = {
    'draft': 'draft',
    'review_initial': 'initial',
    'review_detailed': 'detailed',
    'review_final': 'final',
    'revise1': 'revise',
    'revise': 'revise',
    'review_initial2': 'initial',
    'review_detailed2': 'detailed',
    'review_final2': 'final',
}

# 短稿快速通道：准备、起草、自检、起草门禁与独立终审；终审未通过时
# 允许一轮只改终审问题的修订（仍不设 A5 结构审/A6 事实审）。
# 正式公文/报告仍使用上面的 A1–A8 完整骨架，两者各自独立校验。
FAST_WRITING_NODE_TYPES = {
    'start': 'start',
    'prepare': 'operation',
    'has_material': 'condition',
    'draft': 'agent',
    'selfcheck': 'operation',
    'gate_draft': 'operation',
    'draft_short': 'condition',
    'review_final': 'agent',
    'gate_final': 'operation',
    'round1_pass': 'condition',
    'revise': 'agent',
    'gate_revise': 'operation',
    'selfcheck2': 'operation',
    'gate_draft2': 'operation',
    'review_final2': 'agent',
    'gate_final2': 'operation',
    'round2_pass': 'condition',
    'pack_pass': 'operation',
    'pack_fail': 'operation',
    'reply_pass': 'reply',
    'reply_fail': 'reply',
    'reply_no_material': 'reply',
}
FAST_WRITING_OPERATIONS = {
    'prepare': 'product.writing.prepare',
    'selfcheck': 'product.writing.selfcheck',
    'selfcheck2': 'product.writing.selfcheck',
    'gate_draft': 'product.writing.gate.draft',
    'gate_draft2': 'product.writing.gate.draft',
    'gate_revise': 'product.writing.revise.collect',
    'gate_final': 'product.writing.gate.final',
    'gate_final2': 'product.writing.gate.final',
    'pack_pass': 'product.writing.pack.pass',
    'pack_fail': 'product.writing.pack.fail',
}
FAST_WRITING_AGENT_ROLES = {
    'draft': 'draft',
    'review_final': 'final',
    'revise': 'revise',
    'review_final2': 'final',
}
FAST_WRITING_EDGES = {
    ('start', None, 'prepare'),
    ('prepare', None, 'has_material'),
    ('has_material', 'yes', 'draft'),
    ('has_material', 'no', 'reply_no_material'),
    ('draft', None, 'selfcheck'),
    ('selfcheck', None, 'gate_draft'),
    ('gate_draft', None, 'draft_short'),
    ('draft_short', 'ok', 'review_final'),
    ('draft_short', 'short', 'pack_fail'),
    ('review_final', None, 'gate_final'),
    ('gate_final', None, 'round1_pass'),
    ('round1_pass', 'pass', 'pack_pass'),
    # 终审失败只做一轮按问题修订；仍不过就走未通过包，不冒充成稿。
    ('round1_pass', 'revise', 'revise'),
    ('round1_pass', 'fail', 'pack_fail'),
    ('revise', None, 'gate_revise'),
    ('gate_revise', None, 'selfcheck2'),
    ('selfcheck2', None, 'gate_draft2'),
    ('gate_draft2', None, 'review_final2'),
    ('review_final2', None, 'gate_final2'),
    ('gate_final2', None, 'round2_pass'),
    ('round2_pass', 'pass', 'pack_pass'),
    ('round2_pass', 'fail', 'pack_fail'),
    ('pack_pass', None, 'reply_pass'),
    ('pack_fail', None, 'reply_fail'),
}

# S-723：轻量成文图。信息已明确时不再跑自检/终审/修订，只做
# 「准备 → 起草 → 轻量门禁（清理标记并补 finals）→ 打包交付」。
QUICK_WRITING_NODE_TYPES = {
    'start': 'start',
    'prepare': 'operation',
    'has_material': 'condition',
    'draft': 'agent',
    'gate_draft': 'operation',
    'pack_pass': 'operation',
    'reply_pass': 'reply',
    'reply_no_material': 'reply',
}
QUICK_WRITING_OPERATIONS = {
    'prepare': 'product.writing.prepare',
    'gate_draft': 'product.writing.gate.draft',
    'pack_pass': 'product.writing.pack.pass',
}
QUICK_WRITING_EDGES = {
    ('start', None, 'prepare'),
    ('prepare', None, 'has_material'),
    ('has_material', 'yes', 'draft'),
    ('has_material', 'no', 'reply_no_material'),
    ('draft', None, 'gate_draft'),
    ('gate_draft', None, 'pack_pass'),
    ('pack_pass', None, 'reply_pass'),
}


class ProductWritingError(RuntimeError):
    """写作工作流配置、门禁或打包失败。"""


class ProductWritingReadinessError(ProductWritingError):
    """T3-6：技能包/写作工具未就绪，本次在调用模型前停止。"""

    def __init__(self, message: str, readiness: dict[str, Any]) -> None:
        super().__init__(message)
        self.readiness = readiness


def builtin_dir() -> Path:
    # A-48：用 kb_core.config 的资源查找（源码树/wheel 安装前缀都能找到），
    # KB_BUILTIN_DIR 仍优先。
    return Path(kb_config.BUILTIN_DIR)


def prompts_dir() -> Path:
    return builtin_dir() / 'prompts'


def profiles_dir() -> Path:
    return builtin_dir() / 'writing_profiles'


def _int_env(name: str, default: int, maximum: int) -> int:
    try:
        value = int(os.environ.get(name, '') or default)
    except (TypeError, ValueError):
        value = default
    return max(1, min(maximum, value))


def run_timeout_seconds() -> int:
    # 第 12B 步：产品设置优先（下次 run 生效），环境变量只作为回退。
    try:
        from .settings.generator import read_product_settings_sync

        configured = read_product_settings_sync().get('run_timeout_seconds')
        if isinstance(configured, int) and not isinstance(configured, bool):
            return max(1, min(MAX_RUN_TIMEOUT_SECONDS, configured))
    except Exception:
        pass
    return _int_env('KB_WORKFLOW_RUN_TIMEOUT_SECONDS', DEFAULT_RUN_TIMEOUT_SECONDS, MAX_RUN_TIMEOUT_SECONDS)


def agent_timeout_seconds() -> int:
    return _int_env('KB_WORKFLOW_AGENT_TIMEOUT_SECONDS', DEFAULT_AGENT_TIMEOUT_SECONDS, MAX_AGENT_TIMEOUT_SECONDS)


def load_prompts() -> dict[str, str]:
    prompts: dict[str, str] = {}
    for role, filename in ROLE_PROMPT_FILES.items():
        path = prompts_dir() / filename
        if not path.is_file():
            raise ProductWritingError(f'缺少写作角色提示词：{path}')
        prompts[role] = path.read_text(encoding='utf-8').strip()
    return prompts


def load_profiles() -> dict[str, dict[str, Any]]:
    root = profiles_dir()
    if not root.is_dir():
        raise ProductWritingError(f'缺少写作 profile 目录：{root}')
    profiles: dict[str, dict[str, Any]] = {}
    for path in sorted(root.glob('*.json')):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as exc:
            raise ProductWritingError(f'写作 profile 无法解析：{path}（{exc}）') from exc
        if not isinstance(data, dict):
            raise ProductWritingError(f'写作 profile 格式错误：{path}')
        profile_id = str(data.get('id') or path.stem)
        data['id'] = profile_id
        max_rounds = min(MAX_ROUNDS, max(1, int(data.get('max_rounds') or MAX_ROUNDS)))
        try:
            from .settings.generator import read_product_settings_sync

            configured = read_product_settings_sync().get('max_audit_rounds')
            if isinstance(configured, int) and not isinstance(configured, bool):
                max_rounds = min(max_rounds, max(1, configured))
        except Exception:
            pass
        data['max_rounds'] = max_rounds
        data['fast'] = bool(data.get('fast'))
        data['max_marked_ratio'] = float(data.get('max_marked_ratio') or 0.35)
        data['sections'] = [str(item) for item in data.get('sections') or []]
        data['must'] = [[str(word) for word in group] for group in data.get('must') or [] if isinstance(group, list)]
        profiles[profile_id] = data
    if 'default' not in profiles:
        raise ProductWritingError('写作 profile 缺少 default')
    return profiles


def select_profile(
    profiles: dict[str, dict[str, Any]],
    spec: dict[str, Any],
    text: str,
    preferred: str = '',
) -> dict[str, Any]:
    wanted = str(preferred or '').strip().removeprefix('write:')
    if wanted:
        profile = profiles.get(wanted)
        if profile is None:
            raise ProductWritingError(f'未知写作 profile：{preferred}')
        return profile
    genre = str((spec or {}).get('genre') or '')
    task_type = str((spec or {}).get('task_type') or '')
    for profile in profiles.values():
        match = profile.get('match') or {}
        if genre and genre in (match.get('genres') or []):
            return profile
    haystack = f'{text or ""} {spec.get("task_text") or ""}'
    for profile in profiles.values():
        match = profile.get('match') or {}
        if any(keyword and keyword in haystack for keyword in match.get('keywords') or []):
            return profile
    if task_type in ('修改', '校对', '润色') and 'polish' in profiles:
        return profiles['polish']
    return profiles['default']


def planned_sections(prep: dict[str, Any] | None) -> list[str]:
    """从已确认写作方案中取章节标题；只用于无固定文种档案的写作体裁。"""
    if not isinstance(prep, dict):
        return []
    plan = prep.get('plan') if isinstance(prep.get('plan'), dict) else {}
    out: list[str] = []
    for item in plan.get('sections') or []:
        title = str((item or {}).get('title') or '').strip() if isinstance(item, dict) else str(item or '').strip()
        if title and title not in out:
            out.append(title)
    return out


def is_fast_profile(profile_id: str) -> bool:
    """文种是否声明可走短稿快速通道（当前只有对外介绍）。"""

    try:
        profile = load_profiles().get(str(profile_id or '').strip())
    except Exception:  # noqa: BLE001 - 配置不可读时按完整 A1–A8 走
        return False
    return bool((profile or {}).get('fast'))


def profile_context(profile: dict[str, Any]) -> str:
    sections = '、'.join(profile.get('sections') or []) or '（沿用任务要求）'
    must = '；'.join(' / '.join(group) for group in profile.get('must') or []) or '无'
    focus = '；'.join(profile.get('review_focus') or []) or '无'
    checks = '；'.join(profile.get('final_checks') or []) or '无'
    avoid = '；'.join(profile.get('must_avoid') or []) or '无'
    min_chars = int(profile.get('min_chars') or 0)
    max_chars = int(profile.get('max_chars') or 0)
    if max_chars:
        length = f'{min_chars}～{max_chars} 字' if min_chars else f'不超过 {max_chars} 字'
    else:
        length = f'至少 {min_chars} 字'
    return (
        f'【文种配置】{profile.get("name") or profile.get("id")}（{profile.get("doc") or ""}）\n'
        f'- 何时使用：{profile.get("when") or ""}\n'
        f'- 必须章节（顺序固定）：{sections}\n'
        f'- 篇幅：{length}\n'
        f'- 必含要素：{must}\n'
        f'- 起草额外要求：{profile.get("draft_extra") or "无"}\n'
        f'- 必须避免：{avoid}\n'
        f'- 审稿重点：{focus}\n'
        f'- 终审检查：{checks}\n'
        f'- 无依据句占比上限：{profile.get("max_marked_ratio")}'
    )


def _clean_draft(text: str) -> str:
    from kb_core.writing import draft as legacy_draft

    cleaned = str(text or '').strip()
    cleaned = re.sub(r'^```(?:markdown|text|txt)?\s*', '', cleaned, flags=re.I)
    cleaned = re.sub(r'\s*```\s*$', '', cleaned)
    for prefix in ('草稿：', '初稿：', '正文：'):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :].lstrip()
    return legacy_draft.normalize_marks(cleaned).strip()


_PUBLIC_NAME_PATTERNS = (
    (re.compile(r'已有的\s*LangBot\s*工作环境', re.I), '现有的工作环境'),
    (re.compile(r'已有的\s*朗布特\s*工作环境'), '现有的工作环境'),
    (re.compile(r'沿用\s*LangBot\s*用户', re.I), '沿用现有账号'),
    (re.compile(r'沿用\s*朗布特\s*用户'), '沿用现有账号'),
    (re.compile(r'LangBot\s*已有', re.I), '现有平台已有'),
    (re.compile(r'朗布特\s*已有'), '现有平台已有'),
    (re.compile(r'LangBot\s*现有', re.I), '现有平台已有'),
    (re.compile(r'朗布特\s*现有'), '现有平台已有'),
    (re.compile(r'在\s*LangBot\s*上', re.I), '在现有平台上'),
    (re.compile(r'在\s*朗布特\s*上'), '在现有平台上'),
    (re.compile(r'LangBot', re.I), '现有平台'),
    (re.compile(r'朗布特'), '现有平台'),
)


def clean_public_product_names(value: Any) -> Any:
    """对外稿不出现上游产品名；只做名称替换，不改变事实与结构。"""

    if isinstance(value, str):
        result = value
        for pattern, replacement in _PUBLIC_NAME_PATTERNS:
            result = pattern.sub(replacement, result)
        return result
    if isinstance(value, list):
        return [clean_public_product_names(item) for item in value]
    if isinstance(value, tuple):
        return tuple(clean_public_product_names(item) for item in value)
    if isinstance(value, dict):
        return {key: clean_public_product_names(item) for key, item in value.items()}
    return value


def _pack_summary(title: str, *, fast: bool = False) -> str:
    if fast:
        return (
            f'《{title}》已通过起草与独立终审（短稿快速通道）并完成交付；'
            '附定稿、合规差异核查表、待人工确认清单、本次素材索引和修订历史。'
        )
    return (
        f'《{title}》已通过起草、初审、详审、终审门禁并完成交付；'
        '附定稿、合规差异核查表、待人工确认清单、本次素材索引和修订历史。'
    )


def _deliverable_fallback_warnings(deliverables: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    if 'docx_fallback_md' in deliverables:
        warnings.append(
            'Word 生成失败：当前交付的是 Markdown 回退稿（docx_fallback_md），不是 Word 文件。'
        )
    if 'audit_xlsx_fallback_csv' in deliverables:
        warnings.append(
            'Excel 生成失败：当前交付的是 CSV 回退核查表（audit_xlsx_fallback_csv），不是 Excel 文件。'
        )
    if 'revised_docx_fallback_md' in deliverables:
        warnings.append(
            'Word 生成失败：当前交付的是修改稿 Markdown 回退（revised_docx_fallback_md），不是 Word 文件。'
        )
    if 'polished_docx_fallback_md' in deliverables:
        warnings.append(
            'Word 生成失败：当前交付的是润色稿 Markdown 回退（polished_docx_fallback_md），不是 Word 文件。'
        )
    return warnings


def _parse_json_object(text: str) -> dict[str, Any] | None:
    raw = str(text or '').strip()
    if not raw:
        return None
    # 约定答复是一个根 JSON 对象。模型若回显了正文里的旧 JSON，优先采用
    # 最后一个 fenced JSON 对象；没有 fence 时取最后一个完整的顶层对象，
    # 不把最先出现的回显碎片当答案。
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
        if isinstance(value, dict):
            return value
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        value = None
    if isinstance(value, dict):
        return value
    decoder = json.JSONDecoder()
    found = None
    index = 0
    while True:
        start = raw.find('{', index)
        if start < 0:
            break
        try:
            value, end = decoder.raw_decode(raw[start:])
        except (TypeError, ValueError):
            index = start + 1
            continue
        if isinstance(value, dict):
            found = value
            index = start + end
        else:
            index = start + 1
    return found


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _severity(value: Any) -> str:
    raw = str(value or '').strip().lower()
    if raw in ('中', 'medium', 'moderate', 'p1'):
        return 'medium'
    if raw in ('低', 'low', 'minor', 'p2', 'p3'):
        return 'low'
    if raw in ('高', 'high', '高风险'):
        return 'high'
    if raw in ('blocker', '阻断', 'critical', 'p0', '严重', '严重问题'):
        return 'blocker'
    # 缺失/未知严重度 fail-closed：按最高阻断级处理，不能静默降成中。
    return 'blocker'


def _issue_rows_checked(text: str) -> tuple[list[dict[str, Any]], str]:
    data = _parse_json_object(text)
    if data is None:
        return [], '审查结果不是有效 JSON'
    issues = data.get('issues')
    if not isinstance(issues, list):
        return [], '审查结果缺少 issues 数组'
    rows: list[dict[str, Any]] = []
    for item in issues:
        if not isinstance(item, dict):
            return [], 'issues 中存在非对象项'
        rows.append(
            {
                'loc': str(item.get('loc') or '')[:80],
                'problem': str(item.get('problem') or '')[:240],
                'severity': _severity(item.get('severity')),
                'fix': str(item.get('fix') or '')[:300],
                # 状态由产品 operation 统一计算，模型自报的 status 一律丢弃。
                'status': 'open',
                'from': '角色审查',
            }
        )
    return rows, ''


def _issue_rows(text: str) -> list[dict[str, Any]]:
    rows, _error = _issue_rows_checked(text)
    return rows


def _final_rows(text: str) -> tuple[list[dict[str, Any]], str, str | None]:
    data = _parse_json_object(text)
    if data is None:
        return [], '', '终审结果不是有效 JSON'
    raw_items = data.get('items')
    if not isinstance(raw_items, list):
        return [], '', '终审结果缺少 items 数组'
    if not raw_items:
        return [], '', '终审结果缺少逐项判定'
    issues: list[dict[str, Any]] = []
    for index, item in enumerate(raw_items):
        if not isinstance(item, dict):
            return [], '', '终审 items 中存在非对象项'
        name = str(item.get('name') or '').strip()
        if not name:
            return [], '', f'终审第 {index + 1} 项缺少名称'
        verdict = str(item.get('verdict') or '').strip().lower()
        if verdict in ('pass', '通过', 'ok'):
            verdict = 'pass'
        elif verdict in ('warn', 'warning', '存疑', '待确认'):
            verdict = 'warn'
        elif verdict in ('fail', '不合规', 'needs_revision', 'needs-revision'):
            verdict = 'fail'
        else:
            return [], '', f'终审第 {index + 1} 项的 verdict 非法'
        issues.append(
            {
                'id': f'llm-{index + 1}',
                'name': name[:80],
                'verdict': verdict,
                'note': str(item.get('note') or '')[:240],
            }
        )
    verdict = str(data.get('verdict') or '').strip().lower()
    if verdict not in ('pass', 'needs_revision', 'needs-revision'):
        return [], '', '终审 verdict 非法'
    if verdict in ('needs_revision', 'needs-revision') and not any(row['verdict'] == 'fail' for row in issues):
        issues.append(
            {
                'id': 'llm-verdict',
                'name': '终审总判定',
                'verdict': 'fail',
                'note': '终审模型返回 needs_revision，不得包装成交付通过',
            }
        )
    return issues, ('pass' if verdict == 'pass' else 'needs_revision'), None


def _final_false_positives(text: str) -> dict[str, dict[str, str]]:
    """A8 对具体 A5/A6 高风险问题给出显式误报确认（缺原因/证据不生效）。"""

    data = _parse_json_object(text)
    if not isinstance(data, dict):
        return {}
    raw_rows = data.get('false_positives')
    if not isinstance(raw_rows, list):
        return {}
    rows: dict[str, dict[str, str]] = {}
    for item in raw_rows:
        if not isinstance(item, dict):
            continue
        issue_id = str(item.get('issue_id') or item.get('id') or '').strip()
        reason = str(item.get('reason') or '').strip()
        evidence = str(item.get('evidence') or '').strip()
        confirmed_by = str(item.get('confirmed_by') or 'final').strip() or 'final'
        if not issue_id or not reason or not evidence:
            continue
        # 审稿/改稿角色不能替自己确认误报；默认由独立 A8 确认。
        if confirmed_by.lower() in ('initial', 'detailed', 'revise', 'a5', 'a6', 'a7'):
            continue
        rows[issue_id] = {
            'issue_id': issue_id,
            'reason': reason[:300],
            'evidence': evidence[:300],
            'confirmed_by': confirmed_by[:40],
        }
    return rows


def _closure_norm(value: Any) -> str:
    return re.sub(r'\s+', '', str(value or ''))


def _closure_overlap(left: str, right: str, *, min_chars: int = 4) -> bool:
    if not left or not right:
        return False
    if len(left) >= min_chars and left in right:
        return True
    if len(right) >= min_chars and right in left:
        return True
    if len(left) < min_chars:
        return False
    return any(
        left[index:index + min_chars] in right
        for index in range(0, len(left) - min_chars + 1)
    )


def _closure_change_matches_issue(
    change: dict[str, Any], issue: dict[str, Any], issue_id: str
) -> bool:
    if issue_id:
        why_raw = str(change.get('why') or '')
        if re.search(
            rf'(?<![A-Za-z0-9_-]){re.escape(issue_id)}(?![A-Za-z0-9_-])',
            why_raw,
        ):
            return True
    issue_text = _closure_norm(
        ' '.join(str(issue.get(key) or '') for key in ('loc', 'problem', 'fix'))
    )
    change_text = _closure_norm(
        ' '.join(str(change.get(key) or '') for key in ('before', 'after', 'why'))
    )
    if _closure_overlap(issue_text, change_text):
        return True
    # 数字、标准号等可核对标识：问题中出现的值必须在本次改动的改前/改后中出现。
    tokens = set(re.findall(r'\d[\d.\-/A-Za-z]*', issue_text)) | set(
        re.findall(r'[A-Za-z]{2,}/[A-Za-z0-9.\-]+', issue_text)
    )
    change_core = _closure_norm(
        f"{change.get('before') or ''} {change.get('after') or ''}"
    )
    return any(len(token) >= 4 and token in change_core for token in tokens)


def _closure_change_verified(
    change: dict[str, Any], base_norm: str, new_norm: str
) -> bool:
    before = _closure_norm(change.get('before'))
    after = _closure_norm(change.get('after'))
    if not before and not after:
        return False
    if after:
        if after == before or after not in new_norm:
            return False
        # 修订稿确实出现改后内容，且不是原稿里本来就有的未变内容。
        if base_norm and after in base_norm and (not before or before in new_norm):
            return False
        return True
    return bool(before and base_norm and before in base_norm and before not in new_norm)


def _closure_issue_anchors(issue: dict[str, Any]) -> list[str]:
    text = _closure_norm(
        ' '.join(str(issue.get(key) or '') for key in ('loc', 'problem', 'fix'))
    )
    patterns = (
        r'\d{4}年\d{1,2}月\d{1,2}日',
        r'(?:\d{4}年)?\d{1,2}月\d{1,2}日',
        r'\d{4}[-/]\d{1,2}[-/]\d{1,2}',
        r'(?:GB(?:/T)?|ISO(?:/IEC)?|IEC|IEEE|JGJ|HJ|NY|AQ|SH|DB\d*)'
        r'\d+(?:[.\-—]\d+)*(?:—\d{4})?',
        r'\d+(?:\.\d+)?(?:%|％|万元|亿元|万|亿|元|公里|千米|米|天|小时|分钟|人|项|台|套|个)',
    )
    anchors: set[str] = set()
    for pattern in patterns:
        anchors.update(re.findall(pattern, text))
    return sorted(token for token in anchors if len(token) >= 3)


def _closure_token_fix_evidence(
    issue: dict[str, Any], base_norm: str, new_norm: str
) -> str:
    """数值/日期/标准号等硬标识：旧值消除或问题要求的新值写入修订稿。"""

    anchors = _closure_issue_anchors(issue)
    if not anchors:
        return ''
    removed = [
        token for token in anchors if base_norm and token in base_norm and token not in new_norm
    ]
    if removed:
        return '原问题数值/日期/标准号已从修订稿消除：' + '、'.join(removed[:2])
    fix_text = _closure_norm(issue.get('fix') or '')
    added = [
        token
        for token in anchors
        if token in fix_text
        and token in new_norm
        and (not base_norm or token not in base_norm)
    ]
    if added:
        return '问题要求的数值/日期/标准号已写入修订稿：' + '、'.join(added[:2])
    return ''


def _review_closure_items(
    case: dict[str, Any],
    draft: str,
    round_no: int,
    task: str,
    final_text: str,
    *,
    fast: bool = False,
    require_reviews: bool = True,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, int]]:
    """A5/A6 blocker/high 问题的逐条闭环账本。

    只有本轮 A5/A6 之后的 A7 真实改动（原问题片段已消除，或
    changes 的改前/改后经修订稿核对成立）或 A8 对具体 issue_id 的显式
    误报记录（原因+证据）才能关闭；其余保持 open 并阻断 all_pass/交付。
    """

    empty_meta = {'total': 0, 'closed': 0, 'false_positive': 0, 'open': 0}
    if task not in ('write', 'revise') or fast:
        return [], [], empty_meta
    reviews = case.get('reviews') if isinstance(case.get('reviews'), dict) else {}
    new_norm = _closure_norm(draft)
    revision: dict[str, Any] = {}
    # 第 1 轮 A5/A6 之后的 A7 改稿记录在第 1 轮；第 2 轮 A5/A6 审的是
    # 第 2 轮改稿本身，其后没有 A7，不能拿产生该稿的旧改动来“证明闭环”。
    if round_no == 1:
        revision = (case.get('revisions') or {}).get('1') or {}
        if not isinstance(revision, dict):
            revision = {}
    revision_applied = bool(revision.get('applied'))
    base_norm = _closure_norm(revision.get('base_text') or '')
    raw_changes = revision.get('raw_changes')
    changes_source = raw_changes if isinstance(raw_changes, list) else revision.get('changes')
    changes = [
        item
        for item in (changes_source or [])
        if isinstance(item, dict)
    ] if revision_applied else []
    false_positives = _final_false_positives(final_text)
    ledger: list[dict[str, Any]] = []
    for stage in ('initial', 'detailed'):
        record = (reviews.get(stage) or {}).get(str(round_no)) if reviews else None
        if not isinstance(record, dict):
            if require_reviews:
                ledger.append(
                    {
                        'issue_id': f'{stage}-{round_no}-missing',
                        'stage': stage,
                        'severity': 'blocker',
                        'loc': '',
                        'problem': '缺少 A5/A6 审校记录，无法确认高强度问题已闭环',
                        'fix': '',
                        'status': 'open',
                        'method': '',
                        'evidence': '',
                    }
                )
            continue
        if record.get('parse_error'):
            ledger.append(
                {
                    'issue_id': f'{stage}-{round_no}-parse',
                    'stage': stage,
                    'severity': 'blocker',
                    'loc': '',
                    'problem': '审校结果无法解析：' + str(record.get('parse_error') or ''),
                    'fix': '',
                    'status': 'open',
                    'method': '',
                    'evidence': '',
                }
            )
        for index, issue in enumerate(record.get('issues') or [], 1):
            if not isinstance(issue, dict):
                continue
            severity = str(issue.get('severity') or '')
            if severity not in ('blocker', 'high'):
                continue
            issue_id = str(issue.get('id') or f'{stage}-{round_no}-{index}')
            entry: dict[str, Any] = {
                'issue_id': issue_id,
                'stage': stage,
                'severity': severity,
                'loc': str(issue.get('loc') or ''),
                'problem': str(issue.get('problem') or ''),
                'fix': str(issue.get('fix') or ''),
                'status': 'open',
                'method': '',
                'evidence': '',
            }
            confirmed = false_positives.get(issue_id)
            if confirmed:
                entry.update(
                    {
                        'status': 'false_positive',
                        'method': 'a8-confirmed-false-positive',
                        'reason': confirmed['reason'],
                        'evidence': confirmed['evidence'],
                        'confirmed_by': confirmed['confirmed_by'],
                    }
                )
                ledger.append(entry)
                continue
            loc_norm = _closure_norm(entry['loc'])
            if revision_applied and round_no == 1:
                loc_removed = (
                    len(loc_norm) >= 2
                    and loc_norm not in ('全文', '无定位')
                    and loc_norm not in new_norm
                )
                if loc_removed:
                    entry.update(
                        {
                            'status': 'closed',
                            'method': 'loc-removed',
                            'evidence': 'A7 修订稿已消除原问题片段：' + entry['loc'][:80],
                        }
                    )
                    ledger.append(entry)
                    continue
                token_evidence = _closure_token_fix_evidence(
                    issue, base_norm, new_norm
                )
                if token_evidence:
                    entry.update(
                        {
                            'status': 'closed',
                            'method': 'token-fixed',
                            'evidence': token_evidence,
                        }
                    )
                    ledger.append(entry)
                    continue
                for change in changes:
                    if not _closure_change_matches_issue(change, issue, issue_id):
                        continue
                    if not _closure_change_verified(change, base_norm, new_norm):
                        continue
                    entry.update(
                        {
                            'status': 'closed',
                            'method': 'change-verified',
                            'evidence': (
                                f'改前「{str(change.get("before") or "")[:60]}」→ '
                                f'改后「{str(change.get("after") or "")[:60]}」；'
                                f'说明：{str(change.get("why") or "")[:80]}'
                            ),
                            'change': {
                                'before': str(change.get('before') or '')[:160],
                                'after': str(change.get('after') or '')[:160],
                                'why': str(change.get('why') or '')[:120],
                            },
                        }
                    )
                    break
                if entry['status'] == 'closed':
                    ledger.append(entry)
                    continue
            ledger.append(entry)
    open_rows = [item for item in ledger if item['status'] == 'open']
    closed_count = sum(1 for item in ledger if item['status'] == 'closed')
    fp_count = sum(1 for item in ledger if item['status'] == 'false_positive')
    meta = {
        'total': len(ledger),
        'closed': closed_count,
        'false_positive': fp_count,
        'open': len(open_rows),
    }
    if open_rows:
        note = '未闭环：' + '；'.join(
            f'{item["issue_id"]}（{item["severity"]}）'
            f'{item["loc"] or item["problem"][:36]}'
            for item in open_rows[:4]
        )
    elif ledger:
        note = f'已闭环 {closed_count} 条，误报放行 {fp_count} 条，均有可核对记录'
    else:
        note = '无 blocker/high 问题'
    items = [
        {
            'id': 'det-review-closures',
            'name': (
                f'A5/A6 高强度问题逐条闭环（待闭环 {len(open_rows)} 条，'
                f'已闭环 {closed_count} 条，误报 {fp_count} 条）'
            ),
            'verdict': 'fail' if open_rows else 'pass',
            'note': note,
        }
    ]
    return items, ledger, meta


def _final_closure_verified(
    case: dict[str, Any],
    final: dict[str, Any],
    round_no: int,
    task: str,
    profile_id: str,
) -> bool:
    """打包前复核闭环；旧版只存了 all_pass、没有账本的 case 重新确定性判定。"""

    ledger = final.get('review_closures') if isinstance(final, dict) else None
    if isinstance(ledger, list):
        return not any(
            isinstance(item, dict) and str(item.get('status')) == 'open'
            for item in ledger
        )
    fast = task == 'write' and is_fast_profile(profile_id)
    draft = str((case.get('draft') or {}).get('text') or '')
    _items, recomputed, _meta = _review_closure_items(
        case,
        draft,
        round_no,
        task,
        '',
        fast=fast,
        require_reviews=False,
    )
    return not any(str(item.get('status')) == 'open' for item in recomputed)


def _summary_from_checks(checks: list[dict[str, Any]], reason: str = '') -> str:
    lines = []
    for check in checks or []:
        mark = '✓' if check.get('ok') else '✗'
        note = str(check.get('note') or '').strip()
        lines.append(f'{mark} {check.get("name") or check.get("id")}{("：" + note) if note else ""}')
    if reason:
        lines.insert(0, reason)
    return '\n'.join(lines) or '（无检查项）'


def _case_dir() -> Path:
    root = os.environ.get('LANGBOT_DATA_ROOT') or str(repo_root().parent / 'kb-next-dev' / 'langbot-data')
    return Path(root).expanduser() / 'writing' / 'cases'


class WritingCaseStore:
    """写作 case 的原子 JSON 存储；只写产品数据根，不写知识库只读根。"""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or _case_dir()

    @staticmethod
    def _validate(case_id: str) -> str:
        value = str(case_id or '')
        if not value or len(value) > MAX_CASE_ID_LENGTH or not re.fullmatch(r'[A-Za-z0-9_-]+', value):
            raise ProductWritingError('写作 case id 非法')
        return value

    def path(self, case_id: str) -> Path:
        return self.root / f'{self._validate(case_id)}.json'

    def save(self, case: dict[str, Any]) -> None:
        case_id = self._validate(str(case.get('case_id') or ''))
        self.root.mkdir(parents=True, exist_ok=True)
        target = self.root / f'{case_id}.json'
        temp = self.root / f'.{case_id}.{uuid.uuid4().hex}.tmp'
        data = json.dumps(case, ensure_ascii=False, indent=1)
        temp.write_text(data, encoding='utf-8')
        os.replace(temp, target)

    def get(self, case_id: str) -> dict[str, Any]:
        path = self.path(case_id)
        if not path.is_file():
            raise ProductWritingError(f'写作 case 不存在：{case_id}')
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as exc:
            raise ProductWritingError(f'写作 case 无法解析：{case_id}（{exc}）') from exc
        if not isinstance(data, dict):
            raise ProductWritingError(f'写作 case 格式错误：{case_id}')
        return data


def _normalize_materials(items: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for index, item in enumerate(items or []):
        if not isinstance(item, dict):
            continue
        text = str(item.get('text') or item.get('content') or '').strip()
        if not text:
            continue
        source = str(item.get('source') or item.get('source_name') or '（用户本次提供）')
        title = str(item.get('title') or item.get('name') or item.get('source_name') or f'用户资料{index + 1}')
        result.append(
            {
                'lib': '用户提供资料',
                'title': title[:80],
                'source': source[:160],
                'anchor': f'#provided-{index + 1}',
                'text': text[:20000],
                'score': 100,
                'std_no': '',
                'impl_date': '',
                'excerpt': text[:220],
            }
        )
    return result[:12]


def _writer_prep_view(value: Any) -> Any:
    """给写手/审稿看已经确认的内容，不能把访谈的开放问题、风险和待检索清单带进正文。"""
    if not isinstance(value, dict):
        return value
    drop = {'open_questions', 'risks', 'evidence_queries', 'evidence_needs'}
    return {key: item for key, item in value.items() if key not in drop}


# W-11 / S-515：need_brief.constraints 是 A1 确认的硬约束（字数额度、口径、禁止项、
# 时限等）。这里只做确定性归一与合并；不改 A1–A8 的角色、门禁或路由。
# 去掉常见的“必须/要求/禁止/不要”标签后再比较，使
# “必须包含培训时间”和“培训时间”、“禁止编造标准号”和 must_avoid“编造标准号”
# 能按同一条约束去重，但正负极性不同（“编造标准号” vs “禁止编造标准号”）不误合并。
_CONSTRAINT_NEUTRAL_RE = re.compile(
    r'^(?:硬性约束|硬约束|约束|要求|限制|'
    r'必须(?:包含|包括|写明|写出|写|提到|体现|保留|注明|遵守|满足)?|'
    r'应当(?:包含|包括|写明|写出|写|提到|体现|保留|注明)?|'
    r'需要(?:包含|包括|写明|写出|写)?|'
    r'须(?:包含|包括|写明|写出|写)?)'
    r'\s*(?:[:：]\s*)?'
)
_CONSTRAINT_NEGATIVE_RE = re.compile(
    r'^(?:禁止|严禁|不得|不要|不能|不可|不允许|避免|切勿|杜绝|拒绝)'
    r'\s*(?:[:：]\s*)?'
)
_CONSTRAINT_EDGE_CHARS = '。；;，,、.!！?？:：'


def _constraint_key(text: Any) -> tuple[bool, str]:
    """硬约束语义去重键：(是否禁止, 规范化正文)。"""

    value = unicodedata.normalize('NFKC', str(text or '')).strip()
    for _ in range(3):
        stripped = _CONSTRAINT_NEUTRAL_RE.sub('', value, count=1).strip()
        if stripped == value:
            break
        value = stripped
    negative = bool(_CONSTRAINT_NEGATIVE_RE.match(value))
    body = _CONSTRAINT_NEGATIVE_RE.sub('', value, count=1) if negative else value
    body = re.sub(r'\s+', '', body).casefold().strip(_CONSTRAINT_EDGE_CHARS)
    return negative, body


def _constraint_text(item: Any) -> str:
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        for key in ('text', 'constraint', 'name', 'value'):
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ''


def clean_hard_constraints(value: Any, *, limit: int = 20) -> list[str]:
    """把 A1/旧状态里的脏约束值收成去重字符串列表；非字符串/空项忽略。"""

    if isinstance(value, (str, dict)):
        raw: list[Any] = [value]
    elif isinstance(value, (list, tuple)):
        raw = list(value)
    else:
        raw = []
    out: list[str] = []
    seen: set[tuple[bool, str]] = set()
    for item in raw:
        text = _constraint_text(item)
        text = re.sub(r'\s+', ' ', text).strip()[:500]
        if not text:
            continue
        key = _constraint_key(text)
        if not key[1] or key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= limit:
            break
    return out


def brief_length_text(brief: dict[str, Any] | None) -> str:
    """确认卡/约束用的字数额度文本；非字符串脏值忽略。"""

    brief = brief if isinstance(brief, dict) else {}
    raw = brief.get('length')
    if isinstance(raw, str):
        length = raw.strip()
    elif isinstance(raw, (int, float)) and not isinstance(raw, bool):
        length = str(raw)
    else:
        return ''
    if not length:
        return ''
    return length if re.match(r'^(?:字数|篇幅|全文)\s*[:：]', length) else f'字数：{length}'


def hard_constraints_for(
    brief: dict[str, Any] | None, need_brief: dict[str, Any] | None = None
) -> list[str]:
    """合并 need_brief.constraints、brief.constraints、must_include/must_avoid 与字数。

    顺序：A1 的硬约束优先，其次旧 brief 的约束与 must 项；同一语义只留第一条。
    """

    brief = brief if isinstance(brief, dict) else {}
    need_brief = need_brief if isinstance(need_brief, dict) else {}
    out: list[str] = []
    seen: set[tuple[bool, str]] = set()

    def add(values: Any, *, force_negative: bool = False) -> None:
        if isinstance(values, str):
            rows: list[Any] = [values]
        elif isinstance(values, (list, tuple)):
            rows = list(values)
        else:
            rows = []
        for item in rows:
            text = _constraint_text(item)
            if not text:
                continue
            text = re.sub(r'\s+', ' ', text).strip()[:500]
            negative, body = _constraint_key(text)
            if not body:
                continue
            if force_negative and not negative:
                negative = True
                if not _CONSTRAINT_NEGATIVE_RE.match(text):
                    text = f'不要：{text}'
            key = (negative, body)
            if key in seen:
                continue
            seen.add(key)
            out.append(text)

    add(need_brief.get('constraints'))
    add(brief.get('constraints'))
    add(brief.get('must_include'))
    add(brief.get('must_avoid'), force_negative=True)
    length_text = brief_length_text(brief)
    if length_text:
        add([length_text])
    return out[:20]


def brief_with_hard_constraints(
    brief: dict[str, Any] | None, need_brief: dict[str, Any] | None = None
) -> dict[str, Any]:
    """返回带 canonical ``constraints`` 的 brief 副本；没有约束时不添加该字段。"""

    out = dict(brief) if isinstance(brief, dict) else {}
    constraints = hard_constraints_for(out, need_brief)
    if constraints:
        out['constraints'] = constraints
    else:
        out.pop('constraints', None)
    return out


def _brief(
    spec: dict[str, Any],
    profile: dict[str, Any],
    materials: list[dict[str, Any]],
    skill_block: str = '',
    prep: dict[str, Any] | None = None,
) -> str:
    from kb_core import profile as legacy_profile

    lines = [
        '【任务】',
        str(spec.get('task_text') or ''),
        '',
        profile_context(profile),
    ]
    unit_profile = legacy_profile.prompt_block()
    if unit_profile:
        lines.extend(['', unit_profile])
    if skill_block:
        lines.extend(['', skill_block])
    if isinstance(prep, dict) and prep:
        # 需求单/方案/证据台账是用户确认过的；放在素材前，角色先看约束再看事实。
        hard_constraints = hard_constraints_for(
            prep.get('brief') if isinstance(prep.get('brief'), dict) else None,
            prep.get('need_brief') if isinstance(prep.get('need_brief'), dict) else None,
        )
        if hard_constraints:
            lines.extend(['', '【硬约束（必须逐条遵守，不得遗漏或违背）】'])
            lines.extend(f'- {item[:300]}' for item in hard_constraints)
        for title, key in (
            ('已确认的需求单', 'brief'),
            ('已确认的写作方案', 'plan'),
            ('证据台账', 'evidence'),
        ):
            value = prep.get(key)
            if value in (None, '', [], {}):
                continue
            if key == 'brief' and isinstance(value, dict):
                value = brief_with_hard_constraints(
                    value,
                    prep.get('need_brief') if isinstance(prep.get('need_brief'), dict) else None,
                )
            value = _writer_prep_view(value)
            try:
                rendered = json.dumps(value, ensure_ascii=False, indent=1)
            except (TypeError, ValueError):
                rendered = str(value)
            if len(rendered) > 16000:
                rendered = (
                    f'{rendered[:16000]}\n'
                    f'…（预览：仅前 16000 字，共 {len(rendered)} 字）'
                )
            lines.extend(['', f'【{title}】', rendered])
        base_draft = prep.get('base_draft')
        if isinstance(base_draft, str) and base_draft.strip():
            # T2-6：用户选择“保留已写继续”后，新技能包在原稿基础上继续改；
            # 这里只给写手上下文，不改 A1–A8 角色、节点、门禁或顺序。
            lines.extend(
                [
                    '',
                    '【用户选择保留的已写内容（继续修改，不从头重写）】',
                    bounded_preview(base_draft, limit=16000, label='已写内容'),
                    '',
                    '请在保留上述已写内容的事实、结构和已完成部分的前提下，按新的技能包继续修改，'
                    '输出完整新版本；不要从零重写。旧版本已由系统保留。',
                ]
            )
        review_context = prep.get('review_context')
        if isinstance(review_context, dict) and review_context:
            findings = review_context.get('findings')
            if isinstance(findings, list) and findings:
                findings_text = json.dumps(findings, ensure_ascii=False, indent=1)
                if len(findings_text) > 12000:
                    findings_text = (
                        f'{findings_text[:12000]}\n'
                        f'…（预览：仅前 12000 字，共 {len(findings_text)} 字）'
                    )
                lines.extend(
                    [
                        '',
                        '【审校意见（用户已确认进入修订）】',
                        findings_text,
                        '',
                        '请逐条核对并落实已确认的审校意见；不确定的地方列待核实，不得编造。',
                    ]
                )
    lines.extend(['', '【素材（唯一事实来源）】'])
    if not materials:
        lines.append('（本次没有任何可用素材）')
    for index, material in enumerate(materials[:12], 1):
        title = str(material.get('title') or material.get('source') or '')
        source = str(material.get('source') or '')
        body = str(material.get('text') or '')[:1400]
        flag = (
            '【区间外补料｜不得当作所选时间窗内的事实】'
            if material.get('out_of_window') else ''
        )
        lines.append(
            f'[{index}]《{title}》{("（" + source + "）") if source else ""}{flag}\n{body}'
        )
    return '\n'.join(lines).strip()


def _runner_agent_config(prompt: str, *, model_uuid: str = '', timeout: int | None = None) -> dict[str, Any]:
    timeout = timeout or agent_timeout_seconds()
    runner_config = {
        'model': {'primary': model_uuid, 'fallbacks': [], 'reasoning': {}},
        'box-enabled': False,
        'max-tool-iterations': 4,
        'timeout': timeout,
        'tool-execution-mode': 'serial',
        'remove-think': True,
        'prompt': [{'role': 'system', 'content': prompt}],
    }
    return {
        'runner': {'id': BUILTIN_LOCAL_AGENT_RUNNER_ID},
        'runner_config': {BUILTIN_LOCAL_AGENT_RUNNER_ID: runner_config},
        'allowed_tools': [],
        'allowed_platform_tools': [],
        'allowed_workspace_operations': [],
        'max_concurrent_runs': 0,
    }


def _agent_node(
    node_id: str,
    role: str,
    round_no: int,
    prompt: str,
    input_template: str,
    *,
    model_uuid: str = '',
) -> dict[str, Any]:
    label = ROLE_LABELS.get(role, role)
    return {
        'id': node_id,
        'type': 'agent',
        'name': f'{label}（第 {round_no} 轮）' if round_no > 1 else label,
        'config': {
            'role': role,
            'label': label,
            'round': round_no,
            'instructions': prompt,
            'agent': _runner_agent_config(prompt, model_uuid=model_uuid),
            'input': input_template,
            'deliver': 'collect',
            'use_history': False,
            'timeout_seconds': agent_timeout_seconds(),
        },
    }


def build_writing_graph(prompts: dict[str, str] | None = None) -> dict[str, Any]:
    """构造默认写作 Workflow；模型由运行/启动时注入，角色提示词来自 builtin/prompts。"""

    prompts = prompts or load_prompts()
    task = '【任务、文种配置与素材】\n{{ prepare.result.brief }}'
    draft = '{{ selfcheck.result.text }}'
    draft2 = '{{ selfcheck2.result.text }}'
    audit1 = '【强制自检核查表】\n{{ selfcheck.result.summary }}'
    audit2 = '【强制自检核查表】\n{{ selfcheck2.result.summary }}'
    gate_draft = '【起草门禁】\n{{ gate_draft.result.summary }}'
    gate_draft2 = '【第二轮起草门禁】\n{{ gate_draft2.result.summary }}'
    audit_after1 = '【修订后强制自检核查表】\n{{ selfcheck_after1.result.summary }}'
    gate_after1 = '【修订后起草门禁】\n{{ gate_draft_after1.result.summary }}'
    gate_initial = '【初审问题】\n{{ gate_initial.result.summary }}'
    gate_detailed = '【详审问题】\n{{ gate_detailed.result.summary }}'
    gate_final = '【终审结果】\n{{ gate_final.result.summary }}'
    gate_initial2 = '【初审问题】\n{{ gate_initial2.result.summary }}'
    gate_detailed2 = '【详审问题】\n{{ gate_detailed2.result.summary }}'
    review_initial_input = (
        f'{task}\n\n{gate_draft}\n\n{audit1}\n\n{REVIEW_A5_REF}'
        f'【待审稿】\n{draft}\n\n只输出 JSON issues。'
    )
    review_detailed_input = (
        f'{task}\n\n{audit1}\n\n{gate_draft}\n\n{REVIEW_A6_REF}'
        f'【待审稿】\n{draft}\n\n只输出 JSON issues。'
    )
    review_initial_input2 = (
        f'{task}\n\n{gate_draft2}\n\n{audit2}\n\n{REVIEW_A5_REF}'
        f'【待审稿】\n{draft2}\n\n只输出 JSON issues。'
    )
    review_detailed_input2 = (
        f'{task}\n\n{audit2}\n\n{gate_draft2}\n\n{REVIEW_A6_REF}'
        f'【待审稿】\n{draft2}\n\n只输出 JSON issues。'
    )

    nodes: list[dict[str, Any]] = [
        {'id': 'start', 'type': 'start', 'name': '收到写作任务', 'config': {'type': 'message'}},
        {
            'id': 'prepare',
            'type': 'operation',
            'name': '准备规格、profile 与素材',
            'config': {
                'role': 'prepare',
                'operation': 'product.writing.prepare',
                'params': {
                    'text': '{{ trigger.text }}',
                    'profile': '{{ trigger.payload.profile }}',
                    'materials': '{{ trigger.payload.materials }}',
                    'attachments': '{{ trigger.payload.attachments }}',
                    'conversation_id': '{{ trigger.payload.conversation_id or trigger.chat_id }}',
                    'model_uuid': '{{ trigger.payload.model_uuid }}',
                    'retrieval': '{{ trigger.payload.retrieval }}',
                    'skill': '{{ trigger.payload.skill }}',
                    'prep': '{{ trigger.payload.prep }}',
                },
            },
        },
        {
            'id': 'has_material',
            'type': 'condition',
            'name': '有可用素材？',
            'config': {
                'cases': [
                    {
                        'id': 'yes',
                        'label': '有素材',
                        'match': 'all',
                        'rules': [{'left': '{{ prepare.result.has_materials }}', 'op': 'is_true'}],
                    },
                    {
                        'id': 'no',
                        'label': '无素材',
                        'match': 'all',
                        'rules': [{'left': '{{ prepare.result.has_materials }}', 'op': 'is_false'}],
                    },
                ]
            },
        },
        _agent_node('draft', 'draft', 1, prompts['draft'], f'{task}\n\n请按【小节】输出完整正文，不要 Markdown。'),
        {
            'id': 'selfcheck',
            'type': 'operation',
            'name': '强制自检（核查表）',
            'config': {
                'role': 'selfcheck',
                'operation': 'product.writing.selfcheck',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'draft': '{{ draft.text }}',
                },
            },
        },
        {
            'id': 'gate_draft',
            'type': 'operation',
            'name': '起草门禁',
            'config': {
                'role': 'gate',
                'operation': 'product.writing.gate.draft',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'text': draft,
                    'unsupported': '{{ selfcheck.result.ungrounded }}',
                },
            },
        },
        {
            'id': 'draft_short',
            'type': 'condition',
            'name': '正文是否不足 200 字？',
            'config': {
                'cases': [
                    {
                        'id': 'ok',
                        'label': '可继续审查',
                        'match': 'all',
                        'rules': [{'left': '{{ gate_draft.result.too_short }}', 'op': 'is_false'}],
                    },
                    {
                        'id': 'short',
                        'label': '不足 200 字硬拦',
                        'match': 'all',
                        'rules': [{'left': '{{ gate_draft.result.too_short }}', 'op': 'is_true'}],
                    },
                ],
                'role': 'gate',
            },
        },
        _agent_node(
            'review_initial',
            'initial',
            1,
            prompts['initial'],
            review_initial_input,
        ),
        {
            'id': 'gate_initial',
            'type': 'operation',
            'name': '初审门禁',
            'config': {
                'role': 'gate',
                'operation': 'product.writing.gate.review',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'stage': 'initial',
                    'round': 1,
                    'text': '{{ review_parallel.result.initial }}',
                    'draft': draft,
                },
            },
        },
        _agent_node(
            'review_detailed',
            'detailed',
            1,
            prompts['detailed'],
            review_detailed_input,
        ),
        {
            'id': 'review_parallel',
            'type': 'operation',
            'name': '并发双审（结构审 + 事实审）',
            'config': {
                'operation': 'product.writing.review.parallel',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'round': 1,
                    'initial_input': review_initial_input,
                    'detailed_input': review_detailed_input,
                },
            },
        },
        {
            'id': 'gate_detailed',
            'type': 'operation',
            'name': '详审门禁',
            'config': {
                'role': 'gate',
                'operation': 'product.writing.gate.review',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'stage': 'detailed',
                    'round': 1,
                    'text': '{{ review_parallel.result.detailed }}',
                    'draft': draft,
                },
            },
        },
        _agent_node(
            'revise1',
            'revise',
            1,
            prompts['revise'],
            (
                f'{task}\n\n{audit1}\n\n{gate_initial}\n\n{gate_detailed}\n\n'
                f'【当前正文】\n{draft}\n\n'
                '只按给定问题修订，并做不改变事实、结构、语气和篇幅的轻量润色；'
                '输出 JSON revised/changes。'
            ),
        ),
        {
            'id': 'gate_revise1',
            'type': 'operation',
            'name': '收集第 1 轮修订稿',
            'config': {
                'role': 'gate',
                'operation': 'product.writing.revise.collect',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'round': 1,
                    'text': '{{ revise1.text }}',
                },
            },
        },
        {
            'id': 'selfcheck_after1',
            'type': 'operation',
            'name': '修订后强制自检',
            'config': {
                'role': 'selfcheck',
                'operation': 'product.writing.selfcheck',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'draft': '{{ gate_revise1.result.text }}',
                },
            },
        },
        {
            'id': 'gate_draft_after1',
            'type': 'operation',
            'name': '修订后起草门禁',
            'config': {
                'role': 'gate',
                'operation': 'product.writing.gate.draft',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'text': '{{ selfcheck_after1.result.text }}',
                    'unsupported': '{{ selfcheck_after1.result.ungrounded }}',
                },
            },
        },
        _agent_node(
            'review_final',
            'final',
            1,
            prompts['final'],
            (
                f'{task}\n\n{audit_after1}\n\n{gate_initial}\n\n{gate_detailed}\n\n'
                f'【第 1 轮修订摘要】\n{{{{ gate_revise1.result.summary }}}}\n\n'
                f'{gate_after1}\n\n【待终审稿】\n{{{{ selfcheck_after1.result.text }}}}\n\n'
                '只输出 JSON items/verdict。'
            ),
        ),
        {
            'id': 'gate_final',
            'type': 'operation',
            'name': '终审门禁',
            'config': {
                'role': 'gate',
                'operation': 'product.writing.gate.final',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'round': 1,
                    'items': '{{ review_final.text }}',
                    'draft': '{{ selfcheck_after1.result.text }}',
                },
            },
        },

        {
            'id': 'round1_pass',
            'type': 'condition',
            'name': '第一轮全部通过？',
            'config': {
                'cases': [
                    {
                        'id': 'pass',
                        'label': '通过',
                        'match': 'all',
                        'rules': [{'left': '{{ gate_final.result.all_pass }}', 'op': 'is_true'}],
                    },
                    {
                        'id': 'revise',
                        'label': '需修订',
                        'match': 'all',
                        'rules': [
                            {'left': '{{ gate_final.result.all_pass }}', 'op': 'is_false'},
                            {'left': '{{ gate_final.result.should_revise }}', 'op': 'is_true'},
                        ],
                    },
                    {
                        'id': 'fail',
                        'label': '无修订轮次，直接未通过',
                        'match': 'all',
                        'rules': [
                            {'left': '{{ gate_final.result.all_pass }}', 'op': 'is_false'},
                            {'left': '{{ gate_final.result.should_revise }}', 'op': 'is_false'},
                        ],
                    },
                ],
                'role': 'gate',
            },
        },
        _agent_node(
            'revise',
            'revise',
            2,
            prompts['revise'],
            (
                f'{task}\n\n{audit_after1}\n\n{gate_initial}\n\n{gate_detailed}\n\n'
                f'{gate_final}\n\n【第 1 轮修订摘要】\n{{{{ gate_revise1.result.summary }}}}\n\n'
                f'{gate_after1}\n\n【当前正文】\n{{{{ selfcheck_after1.result.text }}}}\n\n'
                '只修终审指出的问题并保留已修订内容，输出 JSON revised/changes。'
            ),
        ),
        {
            'id': 'gate_revise',
            'type': 'operation',
            'name': '收集修订稿',
            'config': {
                'role': 'gate',
                'operation': 'product.writing.revise.collect',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'round': 2,
                    'text': '{{ revise.text }}',
                },
            },
        },
        {
            'id': 'selfcheck2',
            'type': 'operation',
            'name': '第二轮强制自检',
            'config': {
                'role': 'selfcheck',
                'operation': 'product.writing.selfcheck',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'draft': '{{ gate_revise.result.text }}',
                },
            },
        },
        {
            'id': 'gate_draft2',
            'type': 'operation',
            'name': '第二轮起草门禁',
            'config': {
                'role': 'gate',
                'operation': 'product.writing.gate.draft',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'text': '{{ selfcheck2.result.text }}',
                    'unsupported': '{{ selfcheck2.result.ungrounded }}',
                },
            },
        },
        _agent_node(
            'review_initial2',
            'initial',
            2,
            prompts['initial'],
            review_initial_input2,
        ),
        {
            'id': 'gate_initial2',
            'type': 'operation',
            'name': '第二轮初审门禁',
            'config': {
                'role': 'gate',
                'operation': 'product.writing.gate.review',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'stage': 'initial',
                    'round': 2,
                    'text': '{{ review_parallel2.result.initial }}',
                    'draft': draft2,
                },
            },
        },
        _agent_node(
            'review_detailed2',
            'detailed',
            2,
            prompts['detailed'],
            review_detailed_input2,
        ),
        {
            'id': 'review_parallel2',
            'type': 'operation',
            'name': '第二轮并发双审（结构审 + 事实审）',
            'config': {
                'operation': 'product.writing.review.parallel',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'round': 2,
                    'initial_input': review_initial_input2,
                    'detailed_input': review_detailed_input2,
                },
            },
        },
        {
            'id': 'gate_detailed2',
            'type': 'operation',
            'name': '第二轮详审门禁',
            'config': {
                'role': 'gate',
                'operation': 'product.writing.gate.review',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'stage': 'detailed',
                    'round': 2,
                    'text': '{{ review_parallel2.result.detailed }}',
                    'draft': draft2,
                },
            },
        },
        _agent_node(
            'review_final2',
            'final',
            2,
            prompts['final'],
            (
                f'{task}\n\n{audit2}\n\n{gate_initial2}\n\n{gate_detailed2}\n\n'
                '【上一轮终审】\n' + gate_final + '\n\n'
                f'【待终审稿】\n{draft2}\n\n只输出 JSON items/verdict。'
            ),
        ),
        {
            'id': 'gate_final2',
            'type': 'operation',
            'name': '第二轮终审门禁',
            'config': {
                'role': 'gate',
                'operation': 'product.writing.gate.final',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'round': 2,
                    'items': '{{ review_final2.text }}',
                    'draft': draft2,
                },
            },
        },
        {
            'id': 'round2_pass',
            'type': 'condition',
            'name': '第二轮全部通过？',
            'config': {
                'cases': [
                    {
                        'id': 'pass',
                        'label': '通过',
                        'match': 'all',
                        'rules': [{'left': '{{ gate_final2.result.all_pass }}', 'op': 'is_true'}],
                    },
                    {
                        'id': 'fail',
                        'label': '仍未通过',
                        'match': 'all',
                        'rules': [{'left': '{{ gate_final2.result.all_pass }}', 'op': 'is_false'}],
                    },
                ],
                'role': 'gate',
            },
        },
        {
            'id': 'pack_pass',
            'type': 'operation',
            'name': '打包并登记交付物',
            'config': {
                'role': 'deliver',
                'operation': 'product.writing.pack.pass',
                'params': {'case_id': '{{ prepare.result.case_id }}'},
            },
        },
        {
            'id': 'pack_fail',
            'type': 'operation',
            'name': '打包未通过报告',
            'config': {
                'role': 'deliver',
                'operation': 'product.writing.pack.fail',
                'params': {'case_id': '{{ prepare.result.case_id }}'},
            },
        },
        {
            'id': 'reply_pass',
            'type': 'reply',
            'name': '交付成稿',
            'config': {
                'content': [
                    {'type': 'text', 'text': '{{ pack_pass.result.summary }}'},
                    {'type': 'file', 'artifact_id': '{{ pack_pass.result.deliverables.docx.artifact_id }}'},
                    {'type': 'file', 'artifact_id': '{{ pack_pass.result.deliverables.audit_xlsx.artifact_id }}'},
                    {'type': 'file', 'artifact_id': '{{ pack_pass.result.deliverables.pending_md.artifact_id }}'},
                    {'type': 'file', 'artifact_id': '{{ pack_pass.result.deliverables.materials_md.artifact_id }}'},
                    {'type': 'file', 'artifact_id': '{{ pack_pass.result.deliverables.history_md.artifact_id }}'},
                ]
            },
        },
        {
            'id': 'reply_fail',
            'type': 'reply',
            'name': '交付未通过报告',
            'config': {
                'content': [
                    {'type': 'text', 'text': '{{ pack_fail.result.summary }}'},
                    {'type': 'file', 'artifact_id': '{{ pack_fail.result.deliverables.notice.artifact_id }}'},
                    {'type': 'file', 'artifact_id': '{{ pack_fail.result.deliverables.draft.artifact_id }}'},
                    {'type': 'file', 'artifact_id': '{{ pack_fail.result.deliverables.audit_xlsx.artifact_id }}'},
                ]
            },
        },
        {
            'id': 'reply_no_material',
            'type': 'reply',
            'name': '无素材不出稿',
            'config': {
                'content': [
                    {
                        'type': 'text',
                        'text': (
                            '没有检索到可支撑成稿的素材，本次按规矩不出稿。'
                            '请补充材料或换一个更具体的写作要求后重试。'
                        ),
                    }
                ]
            },
        },
    ]
    edges = [
        {'from': 'start', 'to': 'prepare'},
        {'from': 'prepare', 'to': 'has_material'},
        {'from': 'has_material', 'branch': 'yes', 'to': 'draft'},
        {'from': 'has_material', 'branch': 'no', 'to': 'reply_no_material'},
        {'from': 'draft', 'to': 'selfcheck'},
        {'from': 'selfcheck', 'to': 'gate_draft'},
        {'from': 'gate_draft', 'to': 'draft_short'},
        {'from': 'draft_short', 'branch': 'ok', 'to': 'review_parallel'},
        {'from': 'draft_short', 'branch': 'short', 'to': 'pack_fail'},
        {'from': 'review_parallel', 'to': 'gate_initial'},
        {'from': 'gate_initial', 'to': 'gate_detailed'},
        {'from': 'gate_detailed', 'to': 'revise1'},
        {'from': 'revise1', 'to': 'gate_revise1'},
        {'from': 'gate_revise1', 'to': 'selfcheck_after1'},
        {'from': 'selfcheck_after1', 'to': 'gate_draft_after1'},
        {'from': 'gate_draft_after1', 'to': 'review_final'},
        {'from': 'review_final', 'to': 'gate_final'},
        {'from': 'gate_final', 'to': 'round1_pass'},
        {'from': 'round1_pass', 'branch': 'pass', 'to': 'pack_pass'},
        {'from': 'round1_pass', 'branch': 'revise', 'to': 'revise'},
        {'from': 'round1_pass', 'branch': 'fail', 'to': 'pack_fail'},
        {'from': 'revise', 'to': 'gate_revise'},
        {'from': 'gate_revise', 'to': 'selfcheck2'},
        {'from': 'selfcheck2', 'to': 'gate_draft2'},
        {'from': 'gate_draft2', 'to': 'review_parallel2'},
        {'from': 'review_parallel2', 'to': 'gate_initial2'},
        {'from': 'gate_initial2', 'to': 'gate_detailed2'},
        {'from': 'gate_detailed2', 'to': 'review_final2'},
        {'from': 'review_final2', 'to': 'gate_final2'},
        {'from': 'gate_final2', 'to': 'round2_pass'},
        {'from': 'round2_pass', 'branch': 'pass', 'to': 'pack_pass'},
        {'from': 'round2_pass', 'branch': 'fail', 'to': 'pack_fail'},
        {'from': 'pack_pass', 'to': 'reply_pass'},
        {'from': 'pack_fail', 'to': 'reply_fail'},
    ]
    return {'nodes': nodes, 'edges': edges}


def build_fast_writing_graph(
    prompts: dict[str, str] | None = None,
    base_graph: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """构造对外介绍等短稿的快速通道：准备→起草→自检→独立终审→打包；
    独立终审未通过时只做一轮按问题修订，再独立复核。

    从当前完整 Workflow 复制节点，保留用户对起草/终审角色、模型与超时的
    配置；只改变快速骨架、终审输入与终审失败后的修订输入，不改变正式
    公文使用的完整图。
    """

    full = base_graph if isinstance(base_graph, dict) else build_writing_graph(prompts)
    nodes_by_id = {
        str(node.get('id')): copy.deepcopy(node)
        for node in full.get('nodes') or []
        if isinstance(node, dict) and node.get('id')
    }
    for node_id in FAST_WRITING_NODE_TYPES:
        if node_id not in nodes_by_id:
            raise ProductWritingError(f'完整写作 Workflow 缺少快速通道节点：{node_id}')
    fast_final_input = (
        '【任务、文种配置与素材】\n{{ prepare.result.brief }}\n\n'
        '【强制自检核查表】\n{{ selfcheck.result.summary }}\n\n'
        '【起草门禁】\n{{ gate_draft.result.summary }}\n\n'
        '【结构审校问题】\n（快速通道未设独立结构审；请按需求单、方案与文种配置自行审查结构、完整性、受众与重复。）\n\n'
        '【事实审校问题】\n（快速通道未设独立事实审；请按证据台账、素材与自检核查表核对事实、数字、标准号与口径。）\n\n'
        '【待终审稿】\n{{ selfcheck.result.text }}\n\n'
        '只输出 JSON items/verdict。'
    )
    review = nodes_by_id['review_final']
    review.setdefault('config', {})['input'] = fast_final_input
    gate = nodes_by_id['gate_final']
    params = gate.setdefault('config', {}).setdefault('params', {})
    params['draft'] = '{{ selfcheck.result.text }}'
    params['items'] = '{{ review_final.text }}'
    params['round'] = 1
    params.pop('ignore_reviews', None)

    fast_revise_input = (
        '【任务、文种配置与素材】\n{{ prepare.result.brief }}\n\n'
        '【终审结果】\n{{ gate_final.result.summary }}\n\n'
        '【当前正文】\n{{ selfcheck.result.text }}\n\n'
        '只修终审指出的问题；若终审指出篇幅低于下限，可在已确认需求、方案、'
        '证据台账和素材范围内补充细节，不得编造或加入无依据事实。'
        '保留章节标题与顺序；输出 JSON revised/changes。'
    )
    revise = nodes_by_id['revise']
    revise.setdefault('config', {})['input'] = fast_revise_input
    revise.setdefault('config', {})['round'] = 2

    fast_final2_input = (
        '【任务、文种配置与素材】\n{{ prepare.result.brief }}\n\n'
        '【强制自检核查表】\n{{ selfcheck2.result.summary }}\n\n'
        '【起草门禁】\n{{ gate_draft2.result.summary }}\n\n'
        '【上一轮终审】\n{{ gate_final.result.summary }}\n\n'
        '【待终审稿】\n{{ selfcheck2.result.text }}\n\n'
        '只输出 JSON items/verdict。'
    )
    review2 = nodes_by_id['review_final2']
    review2.setdefault('config', {})['input'] = fast_final2_input
    gate2 = nodes_by_id['gate_final2']
    params2 = gate2.setdefault('config', {}).setdefault('params', {})
    params2['draft'] = '{{ selfcheck2.result.text }}'
    params2['items'] = '{{ review_final2.text }}'
    params2['round'] = 2
    params2.pop('ignore_reviews', None)

    # 快速通道仍不跑 A5 结构审 / A6 事实审；A7 只作为终审失败后的
    # 一轮修订，不是常规链路的一部分。
    nodes = [nodes_by_id[node_id] for node_id in FAST_WRITING_NODE_TYPES]
    edges = []
    for source, branch, target in FAST_WRITING_EDGES:
        edge: dict[str, Any] = {'from': source, 'to': target}
        if branch:
            edge['branch'] = branch
        edges.append(edge)
    return {'nodes': nodes, 'edges': edges}


def validate_writing_fast_skeleton(graph: dict[str, Any]) -> None:
    """短稿快速通道的固定骨架校验，不能让正式 A1–A8 被悄悄替换。"""

    nodes = {}
    for node in (graph or {}).get('nodes') or []:
        if isinstance(node, dict) and isinstance(node.get('id'), str):
            nodes[node['id']] = node
    missing = sorted(set(FAST_WRITING_NODE_TYPES) - set(nodes))
    extra = sorted(set(nodes) - set(FAST_WRITING_NODE_TYPES))
    if missing or extra:
        raise ProductWritingError(
            '短稿快速通道骨架被改动：缺失=%s 新增=%s' % (missing[:8], extra[:8])
        )
    for node_id, kind in FAST_WRITING_NODE_TYPES.items():
        node = nodes[node_id]
        if node.get('type') != kind:
            raise ProductWritingError(f'短稿快速通道节点 {node_id} 类型被改动，应为 {kind}')
    if (nodes['start'].get('config') or {}).get('type') not in (None, 'message'):
        raise ProductWritingError('短稿快速通道 start 不再接收消息')
    for node_id, operation_id in FAST_WRITING_OPERATIONS.items():
        actual = str(((nodes[node_id].get('config') or {}).get('operation')) or '')
        if actual != operation_id:
            raise ProductWritingError(
                f'短稿快速通道门禁 {node_id} 被替换（{actual or "空"}），应为 {operation_id}'
            )
    for node_id, role in FAST_WRITING_AGENT_ROLES.items():
        config = nodes[node_id].get('config') or {}
        if str(config.get('role') or '') != role:
            raise ProductWritingError(f'短稿快速通道角色 {node_id} 被替换，应为 {role}')
        if config.get('deliver') != 'collect' or config.get('use_history') is not False:
            raise ProductWritingError(f'短稿快速通道角色 {node_id} 必须 collect 且不继承历史')
        if not str(config.get('instructions') or '').strip():
            raise ProductWritingError(f'短稿快速通道角色 {node_id} 的提示词不能为空')
        agent = config.get('agent') or {}
        runner_id = str((agent.get('runner') or {}).get('id') or '')
        if runner_id != BUILTIN_LOCAL_AGENT_RUNNER_ID:
            raise ProductWritingError(f'短稿快速通道角色 {node_id} 必须使用内置 Runner')
        if agent.get('allowed_platform_tools') or agent.get('allowed_workspace_operations'):
            raise ProductWritingError(f'短稿快速通道角色 {node_id} 不能启用平台工具或写操作')
        tools = agent.get('allowed_tools')
        if not isinstance(tools, list) or any(
            not isinstance(item, str) or item not in ROLE_ALLOWED_TOOLS for item in tools
        ):
            raise ProductWritingError(f'短稿快速通道角色 {node_id} 只能使用只读角色工具')
        timeout = _as_int(config.get('timeout_seconds'), agent_timeout_seconds())
        if not 60 <= timeout <= MAX_AGENT_TIMEOUT_SECONDS:
            raise ProductWritingError(f'短稿快速通道角色 {node_id} 的超时超出允许范围')
        prompt = ((agent.get('runner_config') or {}).get(runner_id) or {}).get('prompt')
        if not isinstance(prompt, list) or not prompt or not str(prompt[0].get('content') or '').strip():
            raise ProductWritingError(f'短稿快速通道角色 {node_id} 的 Runner 提示词缺失')
    actual_edges = {
        (str(edge.get('from')), edge.get('branch'), str(edge.get('to')))
        for edge in (graph or {}).get('edges') or []
        if isinstance(edge, dict)
    }
    missing_edges = sorted(FAST_WRITING_EDGES - actual_edges)
    extra_edges = sorted(actual_edges - FAST_WRITING_EDGES)
    if missing_edges or extra_edges:
        raise ProductWritingError(
            '短稿快速通道连接被改动：缺失=%s 新增=%s'
            % (missing_edges[:6], extra_edges[:6])
        )
    gate_input = str((nodes['review_final'].get('config') or {}).get('input') or '')
    if '{{ selfcheck.result.text }}' not in gate_input or '{{ prepare.result.brief }}' not in gate_input:
        raise ProductWritingError('短稿快速通道终审输入被改动')
    gate_params = (nodes['gate_final'].get('config') or {}).get('params') or {}
    if gate_params.get('ignore_reviews') is True:
        raise ProductWritingError('短稿快速通道终审门禁不得忽略 A5/A6 审校结论')
    if gate_params.get('draft') != '{{ selfcheck.result.text }}':
        raise ProductWritingError('短稿快速通道终审门禁未使用快速稿')
    revise_input = str((nodes['revise'].get('config') or {}).get('input') or '')
    if '{{ gate_final.result.summary }}' not in revise_input or '{{ selfcheck.result.text }}' not in revise_input:
        raise ProductWritingError('短稿快速通道修订输入被改动')
    gate_revise_params = (nodes['gate_revise'].get('config') or {}).get('params') or {}
    if gate_revise_params.get('round') != 2 or gate_revise_params.get('text') != '{{ revise.text }}':
        raise ProductWritingError('短稿快速通道修订收集被改动')
    selfcheck2_params = (nodes['selfcheck2'].get('config') or {}).get('params') or {}
    if selfcheck2_params.get('draft') != '{{ gate_revise.result.text }}':
        raise ProductWritingError('短稿快速通道第二轮自检未使用修订稿')
    final2_input = str((nodes['review_final2'].get('config') or {}).get('input') or '')
    if '{{ selfcheck2.result.text }}' not in final2_input or '{{ gate_final.result.summary }}' not in final2_input:
        raise ProductWritingError('短稿快速通道第二轮终审输入被改动')
    gate2_params = (nodes['gate_final2'].get('config') or {}).get('params') or {}
    if (
        gate2_params.get('ignore_reviews') is True
        or gate2_params.get('draft') != '{{ selfcheck2.result.text }}'
        or gate2_params.get('round') != 2
    ):
        raise ProductWritingError('短稿快速通道第二轮终审门禁被改动')


def build_quick_writing_graph(
    prompts: dict[str, str] | None = None,
    base_graph: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """S-723：轻量成文图，只保留准备→起草→轻量门禁→打包交付。"""

    full = base_graph if isinstance(base_graph, dict) else build_writing_graph(prompts)
    nodes_by_id = {
        str(node.get('id')): copy.deepcopy(node)
        for node in full.get('nodes') or []
        if isinstance(node, dict) and node.get('id')
    }
    for node_id in QUICK_WRITING_NODE_TYPES:
        if node_id not in nodes_by_id:
            raise ProductWritingError(f'完整写作 Workflow 缺少轻量通道节点：{node_id}')
    gate = nodes_by_id['gate_draft'].setdefault('config', {}).setdefault('params', {})
    gate['unsupported'] = 0
    gate['text'] = '{{ draft.text }}'
    nodes = [nodes_by_id[node_id] for node_id in QUICK_WRITING_NODE_TYPES]
    edges = []
    for source, branch, target in QUICK_WRITING_EDGES:
        edge: dict[str, Any] = {'from': source, 'to': target}
        if branch:
            edge['branch'] = branch
        edges.append(edge)
    return {'nodes': nodes, 'edges': edges}


def validate_writing_quick_skeleton(graph: dict[str, Any]) -> None:
    nodes = {}
    for node in (graph or {}).get('nodes') or []:
        if isinstance(node, dict) and isinstance(node.get('id'), str):
            nodes[node['id']] = node
    missing = sorted(set(QUICK_WRITING_NODE_TYPES) - set(nodes))
    extra = sorted(set(nodes) - set(QUICK_WRITING_NODE_TYPES))
    if missing or extra:
        raise ProductWritingError(
            '轻量成文图骨架被改动：缺失=%s 新增=%s' % (missing[:8], extra[:8])
        )
    for node_id, kind in QUICK_WRITING_NODE_TYPES.items():
        if nodes[node_id].get('type') != kind:
            raise ProductWritingError(f'轻量成文图节点 {node_id} 类型被改动，应为 {kind}')
    for node_id, operation_id in QUICK_WRITING_OPERATIONS.items():
        actual = str(((nodes[node_id].get('config') or {}).get('operation')) or '')
        if actual != operation_id:
            raise ProductWritingError(
                f'轻量成文图操作 {node_id} 被替换（{actual or "空"}），应为 {operation_id}'
            )
    actual_edges = {
        (str(edge.get('from') or ''), edge.get('branch'), str(edge.get('to') or ''))
        for edge in (graph or {}).get('edges') or []
        if isinstance(edge, dict)
    }
    if actual_edges != QUICK_WRITING_EDGES:
        raise ProductWritingError('轻量成文图连接被改动')
    gate_params = (nodes['gate_draft'].get('config') or {}).get('params') or {}
    if (
        gate_params.get('unsupported') != 0
        or gate_params.get('text') != '{{ draft.text }}'
    ):
        raise ProductWritingError('轻量成文图门禁参数被改动')


_TASK_ALIASES = {
    'write': 'write',
    'writing': 'write',
    'draft': 'write',
    '写作': 'write',
    '新写': 'write',
    '起草': 'write',
    'revise': 'revise',
    'revision': 'revise',
    '修改': 'revise',
    '修订': 'revise',
    '改写': 'revise',
    'review': 'review',
    '审核': 'review',
    '审查': 'review',
    '审校': 'review',
    '审阅': 'review',
    '校对': 'review',
    'polish': 'polish',
    '润色': 'polish',
    '润饰': 'polish',
}


def canonical_task(value: Any) -> str:
    """把 task_type / 任务包 task 字段归一为 write/revise/review/polish。"""

    if isinstance(value, (list, tuple, set)):
        for item in value:
            found = canonical_task(item)
            if found:
                return found
        return ''
    if isinstance(value, dict):
        for key in ('id', 'type', 'task', 'name', 'label'):
            found = canonical_task(value.get(key))
            if found:
                return found
        return ''
    raw = str(value or '').strip()
    if not raw:
        return ''
    folded = raw.casefold()
    if folded in _TASK_ALIASES:
        return _TASK_ALIASES[folded]
    for key, target in _TASK_ALIASES.items():
        if key and key in raw:
            return target
    return ''


def task_roles(task: str) -> list[str]:
    return list(TASK_ROLE_SUBSETS.get(canonical_task(task) or 'write', ()))


def _canonical_task_options(value: Any) -> list[str]:
    """把一个任务包的 task 字段（可能是多值列表）归一为全部可选任务。"""

    items = value if isinstance(value, (list, tuple, set)) else [value]
    out: list[str] = []
    for item in items:
        found = canonical_task(item)
        if found and found not in out:
            out.append(found)
    return out


def task_from_route_plan(
    route_plan: Any, *, preferred: Any = ''
) -> tuple[str, dict[str, Any]]:
    """读取已确认 route_plan 里的任务包；返回（任务类型，任务包行）。"""

    if not isinstance(route_plan, dict):
        return '', {}
    preferred_task = canonical_task(preferred)
    for item in route_plan.get('skills') or []:
        if not isinstance(item, dict) or str(item.get('role') or '') != 'task':
            continue
        options = _canonical_task_options(item.get('task'))
        if not options:
            continue
        # S-556：多任务包声明了多个可用任务时，不用 canonical_task(list)
        # 的第一个值覆盖 A1 已经判定的 review/revise/polish；单任务包保持
        # 原“任务包决定任务类型”的兼容语义。
        chosen = preferred_task if len(options) > 1 and preferred_task else options[0]
        return chosen, dict(item)
    return '', {}


def task_from_prep(prep: Any, skills: Any = None) -> tuple[str, dict[str, Any]]:
    """确认后的任务类型；优先 route_plan 的任务包，其次 prep.task_type。"""

    prep = prep if isinstance(prep, dict) else {}
    preferred = canonical_task(prep.get('task_type'))
    task, row = task_from_route_plan(prep.get('route_plan'), preferred=preferred)
    if task:
        return task, row
    for item in skills or []:
        if not isinstance(item, dict) or str(item.get('role') or '') != 'task':
            continue
        options = _canonical_task_options(item.get('task'))
        if options:
            chosen = preferred if len(options) > 1 and preferred else options[0]
            return chosen, dict(item)
    return canonical_task(prep.get('task_type')) or 'write', {}


def _task_source_condition(base_nodes: dict[str, dict[str, Any]]) -> dict[str, Any]:
    node = copy.deepcopy(base_nodes.get('has_material') or {})
    node['id'] = 'has_source'
    node['name'] = '有可处理的原文或素材？'
    cases = node.setdefault('config', {}).setdefault('cases', [])
    for case in cases:
        for rule in case.get('rules') or []:
            rule['left'] = '{{ prepare.result.has_source }}'
    if not cases:
        node['config']['cases'] = [
            {
                'id': 'yes',
                'label': '有原文',
                'match': 'all',
                'rules': [{'left': '{{ prepare.result.has_source }}', 'op': 'is_true'}],
            },
            {
                'id': 'no',
                'label': '无原文',
                'match': 'all',
                'rules': [{'left': '{{ prepare.result.has_source }}', 'op': 'is_false'}],
            },
        ]
    return node


def _task_reply_no_source() -> dict[str, Any]:
    return {
        'id': 'reply_no_source',
        'type': 'reply',
        'name': '缺少原文',
        'config': {
            'content': [
                {
                    'type': 'text',
                    'text': (
                        '没有读到需要处理的原稿。请把原稿贴在对话里，'
                        '或先上传原稿后再试；本次没有生成任何结论。'
                    ),
                }
            ]
        },
    }


def _task_pack_node(task: str) -> dict[str, Any]:
    return {
        'id': 'pack_pass',
        'type': 'operation',
        'name': '生成任务交付物',
        'config': {
            'role': 'deliver',
            'operation': 'product.writing.task.pack',
            'params': {'case_id': '{{ prepare.result.case_id }}', 'task': task},
        },
    }


def _task_pack_fail_node(task: str) -> dict[str, Any]:
    return {
        'id': 'pack_fail',
        'type': 'operation',
        'name': '生成任务未通过说明',
        'config': {
            'role': 'deliver',
            'operation': 'product.writing.task.pack.fail',
            'params': {'case_id': '{{ prepare.result.case_id }}', 'task': task},
        },
    }


def _task_reply_pass(task: str) -> dict[str, Any]:
    keys = {
        'review': ['review_md'],
        'revise': ['revised_docx', 'diff_md', 'original_md', 'task_history_md'],
        'polish': ['polished_docx', 'diff_md', 'original_md', 'task_history_md'],
    }.get(task, [])
    content: list[dict[str, Any]] = [{'type': 'text', 'text': '{{ pack_pass.result.summary }}'}]
    content.extend(
        {'type': 'file', 'artifact_id': f'{{{{ pack_pass.result.deliverables.{key}.artifact_id }}}}'}
        for key in keys
    )
    return {'id': 'reply_pass', 'type': 'reply', 'name': '交付任务结果', 'config': {'content': content}}


def _task_reply_fail(task: str) -> dict[str, Any]:
    return {
        'id': 'reply_fail',
        'type': 'reply',
        'name': '交付任务未通过说明',
        'config': {
            'content': [
                {'type': 'text', 'text': '{{ pack_fail.result.summary }}'},
                {
                    'type': 'file',
                    'artifact_id': '{{ pack_fail.result.deliverables.task_notice_md.artifact_id }}',
                },
                {
                    'type': 'file',
                    'artifact_id': '{{ pack_fail.result.deliverables.draft_md.artifact_id }}',
                },
            ]
        },
    }


def _set_agent_system_prompt(node: dict[str, Any], prompt: str) -> None:
    """Replace a node's system prompt while keeping its model/tool/timeout config."""

    if not prompt:
        return
    config = node.setdefault('config', {})
    config['instructions'] = prompt
    agent = config.get('agent') if isinstance(config.get('agent'), dict) else None
    if not isinstance(agent, dict):
        return
    runner_id = str((agent.get('runner') or {}).get('id') or '')
    runner_config = (agent.get('runner_config') or {}).get(runner_id) if runner_id else None
    if isinstance(runner_config, dict):
        runner_config['prompt'] = [{'role': 'system', 'content': prompt}]


def _task_long_draft_marker(stage: str, source: str, strategy: str) -> dict[str, Any]:
    """任务图角色节点的长稿分段标记；短稿由 helper 记录全文覆盖后走原调用。"""

    return {
        'case_id': '{{ prepare.result.case_id }}',
        'stage': stage,
        'source': source,
        'strategy': strategy,
        'round': 1,
    }


def _task_final_node(
    base_nodes: dict[str, dict[str, Any]],
    prompts: dict[str, str],
    task: str,
    *,
    final_ref: str,
) -> dict[str, Any]:
    node = copy.deepcopy(base_nodes['review_final'])
    node['id'] = 'review_final'
    if task == 'review':
        input_text = (
            '【任务、任务包规则与已确认需求】\n{{ prepare.result.brief }}\n\n'
            '【待审校原稿】\n{{ prepare.result.original_draft_preview }}\n\n'
            '【A5 结构审意见】\n{{ gate_initial.result.summary }}\n\n'
            '【A6 事实审意见】\n{{ gate_detailed.result.summary }}\n\n'
            '你不改写原稿，只对《审校意见》签字：问题是否定位到原文位置、是否有依据、'
            '待核实项是否明确、结论是否清楚。只输出 JSON items/verdict。'
        )
    elif task == 'revise':
        input_text = (
            '【任务、任务包规则与已确认需求】\n{{ prepare.result.brief }}\n\n'
            '【修改前原稿】\n{{ prepare.result.original_draft_preview }}\n\n'
            '【A5 结构审意见】\n{{ gate_initial.result.summary }}\n\n'
            '【A6 事实审意见】\n{{ gate_detailed.result.summary }}\n\n'
            '【改动对照】\n{{ task_collect.result.summary }}\n{{ task_collect.result.changes_text }}\n\n'
            f'【修改后稿】\n{final_ref}\n\n'
            '请对修改稿复签：是否保留原意、改动是否有对照、问题是否闭环。'
            '只输出 JSON items/verdict。'
        )
    else:
        input_text = (
            '【任务、任务包规则与已确认需求】\n{{ prepare.result.brief }}\n\n'
            '【润色前原稿】\n{{ prepare.result.original_draft_preview }}\n\n'
            '【改动对照】\n{{ task_collect.result.summary }}\n{{ task_collect.result.changes_text }}\n\n'
            f'【润色后稿】\n{final_ref}\n\n'
            '请对润色稿复签：改动是否只在语言表达与衔接，事实、数字、结构、结论是否未变，'
            '对照是否完整。只输出 JSON items/verdict。'
        )
    if task == 'polish':
        input_text = (
            '【本次任务：润色复签（polish-task）】\n'
            '【已加载技能与任务包规则】\n{{ prepare.result.skill_block }}\n\n'
            '【润色前原稿】\n{{ prepare.result.original_draft_preview }}\n\n'
            '【改动对照】\n{{ task_collect.result.summary }}\n{{ task_collect.result.changes_text }}\n\n'
            f'【润色后稿】\n{final_ref}\n\n'
            '请对润色稿复签：改动是否只在语言表达与衔接，事实、数字、结构、结论是否未变，'
            '对照是否完整。只输出 JSON items/verdict。'
        )
    node.setdefault('config', {})['input'] = input_text
    # W-14 / S-516：任务路径的 A8 在长原稿时按分段核对原稿/最终稿并合并判定；
    # 短稿与旧图仍走原单次调用，不改角色/门禁语义。
    node['config'].setdefault('agent', {})['_writing_long_draft'] = {
        'case_id': '{{ prepare.result.case_id }}',
        'stage': 'final',
        'source': 'pair',
        'strategy': 'verify_pair',
        'round': 1,
    }
    if not str(node['config'].get('instructions') or '').strip():
        node['config']['instructions'] = prompts.get('final') or ''
    if task == 'review':
        # 审校任务的 A8 只签《审校意见》完整性，不把原稿当成稿验收；
        # 原稿的问题正是审校产出，不能因此判本次审校失败。
        _set_agent_system_prompt(node, str(prompts.get('task_review_final') or '').strip())
    elif task == 'revise':
        _set_agent_system_prompt(node, str(prompts.get('task_revise_final') or '').strip())
    elif task == 'polish':
        _set_agent_system_prompt(node, str(prompts.get('task_polish_final') or '').strip())
    return node


def build_task_writing_graph(
    task: str,
    *,
    prompts: dict[str, str] | None = None,
    base_graph: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """T3-3：按任务包角色子集组独立路径；write 仍使用 A1–A8 主图。"""

    task = canonical_task(task)
    if task not in ('revise', 'review', 'polish'):
        raise ProductWritingError(f'没有独立任务路径：{task or "空"}')
    prompts = prompts or load_prompts()
    full = base_graph if isinstance(base_graph, dict) else build_writing_graph(prompts)
    base_nodes = {
        str(node.get('id')): copy.deepcopy(node)
        for node in full.get('nodes') or []
        if isinstance(node, dict) and node.get('id')
    }
    required = {
        'start', 'prepare', 'has_material', 'gate_final', 'round1_pass',
        'review_final', 'revise1', 'draft',
    }
    missing = sorted(item for item in required if item not in base_nodes)
    if missing:
        raise ProductWritingError(f'完整写作 Workflow 缺少任务路径节点：{missing}')

    nodes: dict[str, dict[str, Any]] = {
        'start': copy.deepcopy(base_nodes['start']),
        'prepare': copy.deepcopy(base_nodes['prepare']),
        'has_source': _task_source_condition(base_nodes),
        'reply_no_source': _task_reply_no_source(),
        'review_final': _task_final_node(
            base_nodes,
            prompts,
            task,
            final_ref=(
                '{{ task_collect.result.text_preview }}'
                if task in ('revise', 'polish')
                else '{{ prepare.result.original_draft_preview }}'
            ),
        ),
        'gate_final': copy.deepcopy(base_nodes['gate_final']),
        'round1_pass': copy.deepcopy(base_nodes['round1_pass']),
        'pack_pass': _task_pack_node(task),
        'pack_fail': _task_pack_fail_node(task),
        'reply_pass': _task_reply_pass(task),
        'reply_fail': _task_reply_fail(task),
    }
    gate_params = nodes['gate_final'].setdefault('config', {}).setdefault('params', {})
    gate_params.update(
        {
            'case_id': '{{ prepare.result.case_id }}',
            'round': 1,
            'items': '{{ review_final.text }}',
            'task': task,
            'allow_revise': False,
        }
    )
    # 全文校验由 gate_final_case 按 case_id 读取 case 全文，模板里不再搬运全文。
    gate_params.pop('draft', None)
    gate_params.pop('ignore_reviews', None)
    # 任务路径失败后不回环、不再自动改稿。
    cases = nodes['round1_pass'].setdefault('config', {}).setdefault('cases', [])
    for case in cases:
        if case.get('id') == 'revise':
            case['id'] = 'fail_task'
            case['label'] = '未通过'
            case['rules'] = [{'left': '{{ gate_final.result.all_pass }}', 'op': 'is_false'}]
    nodes['round1_pass']['config']['cases'] = [
        case for case in cases if case.get('id') in ('pass', 'fail_task')
    ]

    edges: list[dict[str, Any]] = [
        {'from': 'start', 'to': 'prepare'},
        {'from': 'prepare', 'to': 'has_source'},
        {'from': 'has_source', 'branch': 'no', 'to': 'reply_no_source'},
        {'from': 'gate_final', 'to': 'round1_pass'},
        {'from': 'round1_pass', 'branch': 'pass', 'to': 'pack_pass'},
        {'from': 'round1_pass', 'branch': 'fail_task', 'to': 'pack_fail'},
        {'from': 'pack_pass', 'to': 'reply_pass'},
        {'from': 'pack_fail', 'to': 'reply_fail'},
    ]

    if task == 'review':
        nodes['review_parallel'] = copy.deepcopy(base_nodes.get('review_parallel') or {})
        if not nodes['review_parallel']:
            raise ProductWritingError('完整写作 Workflow 缺少并发双审节点')
        nodes['gate_initial'] = copy.deepcopy(base_nodes.get('gate_initial') or {})
        nodes['gate_detailed'] = copy.deepcopy(base_nodes.get('gate_detailed') or {})
        initial_input = (
            '【任务、任务包规则与已确认需求】\n{{ prepare.result.brief }}\n\n'
            + REVIEW_A5_REF
            + '【待审校原稿】\n{{ prepare.result.original_draft_preview }}\n\n'
            '只审结构、逻辑、完整性、必写项与文体合规；不要改稿。只输出 JSON issues。'
        )
        detailed_input = (
            '【任务、任务包规则与已确认需求】\n{{ prepare.result.brief }}\n\n'
            + REVIEW_A6_REF
            + '【待审校原稿】\n{{ prepare.result.original_draft_preview }}\n\n'
            '只审事实、数字、引文、法规、来源与前后矛盾；不要改稿。只输出 JSON issues。'
        )
        nodes['review_parallel']['config']['params'] = {
            'case_id': '{{ prepare.result.case_id }}',
            'round': 1,
            'initial_input': initial_input,
            'detailed_input': detailed_input,
        }
        for name, stage in (('gate_initial', 'initial'), ('gate_detailed', 'detailed')):
            params = nodes[name].setdefault('config', {}).setdefault('params', {})
            params.update(
                {
                    'case_id': '{{ prepare.result.case_id }}',
                    'stage': stage,
                    'round': 1,
                    'text': f'{{{{ review_parallel.result.{stage} }}}}',
                    'task': 'review',
                }
            )
            params.pop('draft', None)
        edges.extend(
            [
                {'from': 'has_source', 'branch': 'yes', 'to': 'review_parallel'},
                {'from': 'review_parallel', 'to': 'gate_initial'},
                {'from': 'gate_initial', 'to': 'gate_detailed'},
                {'from': 'gate_detailed', 'to': 'review_final'},
                {'from': 'review_final', 'to': 'gate_final'},
            ]
        )
    else:
        nodes['task_revise'] = copy.deepcopy(
            base_nodes.get('revise1') or base_nodes.get('revise') or {}
        )
        if not nodes['task_revise']:
            raise ProductWritingError('完整写作 Workflow 缺少修订角色')
        nodes['task_revise']['id'] = 'task_revise'
        nodes['task_collect'] = {
            'id': 'task_collect',
            'type': 'operation',
            'name': '收集修订稿与改动对照',
            'config': {
                'role': 'gate',
                'operation': 'product.writing.revise.collect',
                'params': {
                    'case_id': '{{ prepare.result.case_id }}',
                    'round': 1,
                    'text': '{{ task_revise.text }}',
                    'task': task,
                },
            },
        }
        if task == 'revise':
            nodes['task_draft'] = copy.deepcopy(base_nodes['draft'])
            nodes['task_draft']['id'] = 'task_draft'
            nodes['task_draft'].setdefault('config', {})['input'] = (
                '【任务、原稿与已确认修改方案】\n{{ prepare.result.brief }}\n\n'
                '【原稿全文】\n{{ prepare.result.original_draft_preview }}\n\n'
                '请按已确认修改方案执行修改，保留原稿事实与数据，输出完整修改稿；'
                '不要输出 JSON，不要 Markdown。'
            )
            nodes['task_draft'].setdefault('config', {}).setdefault('agent', {})[
                '_writing_long_draft'
            ] = _task_long_draft_marker('revise.draft', 'original_draft', 'text')
            nodes['task_capture'] = {
                'id': 'task_capture',
                'type': 'operation',
                'name': '接收修改稿',
                'config': {
                    'role': 'gate',
                    'operation': 'product.writing.task.capture',
                    'params': {
                        'case_id': '{{ prepare.result.case_id }}',
                        'text': '{{ task_draft.text }}',
                    },
                },
            }
            nodes['review_parallel'] = copy.deepcopy(base_nodes['review_parallel'])
            nodes['gate_initial'] = copy.deepcopy(base_nodes['gate_initial'])
            nodes['gate_detailed'] = copy.deepcopy(base_nodes['gate_detailed'])
            initial_input = (
                '【任务、任务包规则与已确认需求】\n{{ prepare.result.brief }}\n\n'
                + REVIEW_A5_REF
                + '【待审修改稿】\n{{ task_capture.result.text_preview }}\n\n'
                '只审结构、逻辑、完整性、必写项与文体合规；不要改稿。只输出 JSON issues。'
            )
            detailed_input = (
                '【任务、任务包规则与已确认需求】\n{{ prepare.result.brief }}\n\n'
                + REVIEW_A6_REF
                + '【待审修改稿】\n{{ task_capture.result.text_preview }}\n\n'
                '只审事实、数字、引文、法规、来源与前后矛盾；不要改稿。只输出 JSON issues。'
            )
            nodes['review_parallel']['config']['params'] = {
                'case_id': '{{ prepare.result.case_id }}',
                'round': 1,
                'initial_input': initial_input,
                'detailed_input': detailed_input,
            }
            for name, stage in (('gate_initial', 'initial'), ('gate_detailed', 'detailed')):
                params = nodes[name].setdefault('config', {}).setdefault('params', {})
                params.update(
                    {
                        'case_id': '{{ prepare.result.case_id }}',
                        'stage': stage,
                        'round': 1,
                        'text': f'{{{{ review_parallel.result.{stage} }}}}',
                        'task': 'revise',
                    }
                )
                params.pop('draft', None)
            nodes['task_revise'].setdefault('config', {})['input'] = (
                '【任务、任务包规则与已确认需求】\n{{ prepare.result.brief }}\n\n'
                '【A5 结构审意见】\n{{ gate_initial.result.summary }}\n\n'
                '【A6 事实审意见】\n{{ gate_detailed.result.summary }}\n\n'
                '【当前修改稿】\n{{ task_capture.result.text_preview }}\n\n'
                '只按问题清单做必要的修订与润色，保持事实、结构、语气；输出 JSON revised/changes。'
            )
            nodes['task_revise'].setdefault('config', {}).setdefault('agent', {})[
                '_writing_long_draft'
            ] = _task_long_draft_marker('revise.revise', 'current', 'json_revised')
            edges.extend(
                [
                    {'from': 'has_source', 'branch': 'yes', 'to': 'task_draft'},
                    {'from': 'task_draft', 'to': 'task_capture'},
                    {'from': 'task_capture', 'to': 'review_parallel'},
                    {'from': 'review_parallel', 'to': 'gate_initial'},
                    {'from': 'gate_initial', 'to': 'gate_detailed'},
                    {'from': 'gate_detailed', 'to': 'task_revise'},
                    {'from': 'task_revise', 'to': 'task_collect'},
                    {'from': 'task_collect', 'to': 'review_final'},
                    {'from': 'review_final', 'to': 'gate_final'},
                ]
            )
        else:
            nodes['task_revise'].setdefault('config', {})['input'] = (
                '【本次任务：润色（polish-task），不是修改、不是重写、不是审校】\n'
                '【已加载技能与任务包规则】\n{{ prepare.result.skill_block }}\n\n'
                '【润色前原稿】\n{{ prepare.result.original_draft_preview }}\n\n'
                '只改语言表达与衔接，不改事实、数字、结构、结论与引文内容。'
                '标题、章节标题、编号、行内引导词与段落顺序必须与原文一致；'
                '不得新增引用、作者、定义、术语全称，不得修正原稿内容或补写缺失内容。'
                '若原文没有问题，原样返回并给空 changes。'
                '输出 JSON revised/changes（改动对照）。'
            )
            nodes['task_revise'].setdefault('config', {}).setdefault('agent', {})[
                '_writing_long_draft'
            ] = _task_long_draft_marker('polish', 'original_draft', 'json_revised')
            _set_agent_system_prompt(nodes['task_revise'], str(prompts.get('task_polish') or '').strip())
            # 保留节点配置里的模型/工具/超时，只换润色专用提示词。
            nodes['task_revise'].setdefault('config', {})['instructions'] = str(
                prompts.get('task_polish') or ''
            ).strip() or nodes['task_revise'].setdefault('config', {}).get('instructions', '')
            edges.extend(
                [
                    {'from': 'has_source', 'branch': 'yes', 'to': 'task_revise'},
                    {'from': 'task_revise', 'to': 'task_collect'},
                    {'from': 'task_collect', 'to': 'review_final'},
                    {'from': 'review_final', 'to': 'gate_final'},
                ]
            )

    node_order = list(TASK_GRAPH_NODE_TYPES[task])
    graph = {
        'nodes': [nodes[node_id] for node_id in node_order if node_id in nodes],
        'edges': edges,
    }
    validate_task_writing_skeleton(graph, task)
    return graph


def validate_task_writing_skeleton(graph: dict[str, Any], task: str) -> None:
    """T3-3：任务路径独立校验，write 主图固定校验不受影响。"""

    task = canonical_task(task)
    expected = TASK_GRAPH_NODE_TYPES.get(task)
    if not expected:
        raise ProductWritingError(f'未知任务路径：{task or "空"}')
    nodes = {
        str(node.get('id')): node
        for node in (graph or {}).get('nodes') or []
        if isinstance(node, dict) and node.get('id')
    }
    missing = sorted(set(expected) - set(nodes))
    extra = sorted(set(nodes) - set(expected))
    if missing or extra:
        raise ProductWritingError(
            f'{TASK_LABELS[task]}任务路径骨架被改动：缺失={missing[:8]} 新增={extra[:8]}'
        )
    for node_id, kind in expected.items():
        if nodes[node_id].get('type') != kind:
            raise ProductWritingError(
                f'{TASK_LABELS[task]}任务路径节点 {node_id} 类型被改动，应为 {kind}'
            )
    if str(((nodes['prepare'].get('config') or {}).get('operation')) or '') != 'product.writing.prepare':
        raise ProductWritingError('任务路径的准备节点被替换')
    if str(((nodes['pack_pass'].get('config') or {}).get('operation')) or '') != 'product.writing.task.pack':
        raise ProductWritingError('任务路径的交付节点被替换')
    if str(((nodes['pack_fail'].get('config') or {}).get('operation')) or '') != 'product.writing.task.pack.fail':
        raise ProductWritingError('任务路径的未通过交付节点被替换')
    gate = nodes['gate_final'].get('config') or {}
    params = gate.get('params') or {}
    if params.get('task') != task or params.get('ignore_reviews') is True:
        raise ProductWritingError('任务路径的 A8 门禁参数被改动')
    if params.get('allow_revise') is not False:
        raise ProductWritingError('任务路径不得回环自动改稿')
    # 角色集合：任务路径只允许使用该任务声明的角色，A8 必须在场。
    roles = {
        str((node.get('config') or {}).get('role') or '')
        for node in nodes.values()
        if node.get('type') == 'agent'
    }
    allowed = {
        'write': {'draft', 'initial', 'detailed', 'revise', 'final'},
        # 修改任务的 A5/A6 由并发双审 operation 从主图调用，不在任务图里
        # 再放一份代理节点，避免出现第二套必须保持同步的审稿配置。
        'revise': {'draft', 'revise', 'final'},
        'review': {'final'},
        'polish': {'revise', 'final'},
    }[task]
    if roles != allowed:
        raise ProductWritingError(f'任务路径角色集合被改动：{sorted(roles)}')
    if 'final' not in roles:
        raise ProductWritingError('任务路径必须保留 A8 终审')
    for node_id, node in nodes.items():
        if node.get('type') != 'agent':
            continue
        config = node.get('config') or {}
        if config.get('deliver') != 'collect' or config.get('use_history') is not False:
            raise ProductWritingError(f'任务路径角色 {node_id} 必须 collect 且不继承历史')
        if not str(config.get('instructions') or '').strip():
            raise ProductWritingError(f'任务路径角色 {node_id} 的提示词不能为空')
        agent = config.get('agent') or {}
        runner_id = str((agent.get('runner') or {}).get('id') or '')
        if runner_id != BUILTIN_LOCAL_AGENT_RUNNER_ID:
            raise ProductWritingError(f'任务路径角色 {node_id} 必须使用内置 Runner')
        tools = agent.get('allowed_tools')
        if not isinstance(tools, list) or any(
            not isinstance(item, str) or item not in ROLE_ALLOWED_TOOLS for item in tools
        ):
            raise ProductWritingError(f'任务路径角色 {node_id} 只能使用只读角色工具')
        if agent.get('allowed_platform_tools') or agent.get('allowed_workspace_operations'):
            raise ProductWritingError(f'任务路径角色 {node_id} 不能启用平台工具或写操作')
    if task == 'review':
        if any(role in roles for role in ('draft', 'revise')):
            raise ProductWritingError('审校任务不得包含改稿角色')
        if 'gate_initial' not in nodes or 'gate_detailed' not in nodes or 'review_parallel' not in nodes:
            raise ProductWritingError('审校任务缺少 A5/A6 盲审')
    if task == 'polish':
        if any(role in roles for role in ('draft', 'initial', 'detailed')):
            raise ProductWritingError('润色任务不得包含起草或独立审校角色')
    targets = {
        (str(edge.get('from')), str(edge.get('to')), edge.get('branch'))
        for edge in (graph or {}).get('edges') or []
        if isinstance(edge, dict)
    }
    required_edges = {
        ('start', 'prepare', None),
        ('prepare', 'has_source', None),
        ('has_source', 'reply_no_source', 'no'),
        ('gate_final', 'round1_pass', None),
        ('round1_pass', 'pack_pass', 'pass'),
        ('round1_pass', 'pack_fail', 'fail_task'),
        ('pack_pass', 'reply_pass', None),
        ('pack_fail', 'reply_fail', None),
        ('review_final', 'gate_final', None),
    }
    missing_edges = sorted(required_edges - targets)
    if missing_edges:
        raise ProductWritingError(f'任务路径连接被改动：{missing_edges[:6]}')


def _ensure_prepare_skill_param(graph: dict[str, Any]) -> bool:
    """给旧的默认写作 Workflow 补齐 prepare 的新参数（固定骨架升级）。

    只补缺失的 skill/prep，不覆盖用户能改的角色/模型字段；补完仍要过
    ``validate_writing_skeleton``，其他改动照旧会被拒绝。
    """
    changed = False
    for node in (graph or {}).get('nodes') or []:
        if not isinstance(node, dict) or node.get('id') != 'prepare':
            continue
        config = node.get('config') or {}
        if config.get('operation') != 'product.writing.prepare':
            return False
        params = config.get('params')
        if not isinstance(params, dict):
            return False
        if 'skill' not in params:
            params['skill'] = '{{ trigger.payload.skill }}'
            changed = True
        if 'prep' not in params:
            params['prep'] = '{{ trigger.payload.prep }}'
            changed = True
    return changed


def _ensure_review_checklist_inputs(graph: dict[str, Any]) -> bool:
    """给旧的默认写作 Workflow 补 T3-5 的 A5/A6 清单引用。

    节点输入属于固定骨架，用户不能编辑；只从内置新图回填，避免旧库里的
    A5/A6 看不到本轮清单。角色提示词/模型/只读工具仍保留原配置。
    """

    defaults = {
        str(node.get('id')): node
        for node in build_writing_graph().get('nodes') or []
        if isinstance(node, dict)
    }
    changed = False
    for node in (graph or {}).get('nodes') or []:
        if not isinstance(node, dict):
            continue
        node_id = str(node.get('id') or '')
        default_node = defaults.get(node_id) or {}
        if node_id in ('review_initial', 'review_detailed', 'review_initial2', 'review_detailed2'):
            config = node.setdefault('config', {})
            expected = str((default_node.get('config') or {}).get('input') or '')
            if expected and str(config.get('input') or '') != expected:
                config['input'] = expected
                changed = True
            continue
        if node_id not in ('review_parallel', 'review_parallel2'):
            continue
        expected_params = (
            (default_node.get('config') or {}).get('params')
            if isinstance((default_node.get('config') or {}).get('params'), dict)
            else {}
        )
        config = node.setdefault('config', {})
        params = config.setdefault('params', {})
        if not isinstance(params, dict):
            continue
        for key in ('initial_input', 'detailed_input'):
            if key in expected_params and params.get(key) != expected_params[key]:
                params[key] = expected_params[key]
                changed = True
    return changed


def _ensure_review_closure_prompts(graph: dict[str, Any]) -> bool:
    """把仍是旧默认的 A7/A8 提示词升到逐条闭环契约，保留用户改过的版本。"""

    prompts = load_prompts()
    changed = False
    for node in (graph or {}).get('nodes') or []:
        if not isinstance(node, dict) or node.get('type') != 'agent':
            continue
        config = node.get('config') if isinstance(node.get('config'), dict) else {}
        role = str(config.get('role') or '')
        legacy = REVIEW_CLOSURE_LEGACY_PROMPT_SHA256.get(role)
        if not legacy:
            continue
        new_prompt = str(prompts.get(role) or '').strip()
        if not new_prompt:
            continue
        agent = config.get('agent') if isinstance(config.get('agent'), dict) else {}
        runner_id = str((agent.get('runner') or {}).get('id') or '')
        values = (
            (agent.get('runner_config') or {}).get(runner_id)
            if runner_id and isinstance(agent.get('runner_config'), dict)
            else None
        )
        runner_prompt = values.get('prompt') if isinstance(values, dict) else None
        runner_text = ''
        if isinstance(runner_prompt, list) and runner_prompt:
            first = runner_prompt[0] if isinstance(runner_prompt[0], dict) else {}
            runner_text = str(first.get('content') or '').strip()
        instructions = str(config.get('instructions') or '').strip()
        check_text = instructions or runner_text
        digest = hashlib.sha256(check_text.encode('utf-8')).hexdigest()
        if digest not in legacy:
            continue
        if instructions != new_prompt:
            config['instructions'] = new_prompt
            changed = True
        if isinstance(values, dict) and runner_text != new_prompt:
            values['prompt'] = [{'role': 'system', 'content': new_prompt}]
            changed = True
    return changed


def validate_writing_skeleton(graph: dict[str, Any]) -> None:
    """固定骨架校验：角色/门禁/自检/两轮不能被改图绕过。"""

    nodes = {}
    for node in (graph or {}).get('nodes') or []:
        if isinstance(node, dict) and isinstance(node.get('id'), str):
            nodes[node['id']] = node
    missing = sorted(set(REQUIRED_WRITING_NODES) - set(nodes))
    extra = sorted(set(nodes) - set(REQUIRED_WRITING_NODES))
    if missing or extra:
        raise ProductWritingError(
            '默认写作 Workflow 骨架被改动（固定阶段不可删改）：'
            f'缺失={missing[:8]} 新增={extra[:8]}'
        )
    for node_id, kind in REQUIRED_WRITING_NODES.items():
        node = nodes[node_id]
        if node.get('type') != kind:
            raise ProductWritingError(f'默认写作 Workflow 节点 {node_id} 类型被改动，应为 {kind}')
    if (nodes['start'].get('config') or {}).get('type') not in (None, 'message'):
        raise ProductWritingError('默认写作 Workflow 的 start 不再接收消息，固定骨架被改动')
    for node_id, operation_id in REQUIRED_WRITING_OPERATIONS.items():
        actual = str(((nodes[node_id].get('config') or {}).get('operation')) or '')
        if actual != operation_id:
            raise ProductWritingError(
                f'默认写作 Workflow 门禁 {node_id} 被替换（{actual or "空"}），应为 {operation_id}'
            )
    for node_id, role in REQUIRED_AGENT_ROLES.items():
        config = nodes[node_id].get('config') or {}
        if str(config.get('role') or '') != role:
            raise ProductWritingError(f'默认写作 Workflow 角色 {node_id} 被替换，应为 {role}')
        if config.get('deliver') != 'collect' or config.get('use_history') is not False:
            raise ProductWritingError(f'默认写作 Workflow 角色 {node_id} 必须 collect 且不继承历史')
        if not str(config.get('instructions') or '').strip():
            raise ProductWritingError(f'默认写作 Workflow 角色 {node_id} 的提示词不能为空')
        agent = config.get('agent') or {}
        runner_id = str((agent.get('runner') or {}).get('id') or '')
        if runner_id != BUILTIN_LOCAL_AGENT_RUNNER_ID:
            raise ProductWritingError(f'默认写作 Workflow 角色 {node_id} 必须使用内置 Runner')
        if agent.get('allowed_platform_tools') or agent.get('allowed_workspace_operations'):
            raise ProductWritingError(f'默认写作 Workflow 角色 {node_id} 不能启用平台工具或写操作')
        tools = agent.get('allowed_tools')
        if not isinstance(tools, list) or any(
            not isinstance(item, str) or item not in ROLE_ALLOWED_TOOLS for item in tools
        ):
            raise ProductWritingError(f'默认写作 Workflow 角色 {node_id} 只能使用只读角色工具')
        timeout = _as_int(config.get('timeout_seconds'), agent_timeout_seconds())
        if not 60 <= timeout <= MAX_AGENT_TIMEOUT_SECONDS:
            raise ProductWritingError(f'默认写作 Workflow 角色 {node_id} 的超时超出允许范围')
        prompt = ((agent.get('runner_config') or {}).get(runner_id) or {}).get('prompt')
        if not isinstance(prompt, list) or not prompt or not str(prompt[0].get('content') or '').strip():
            raise ProductWritingError(f'默认写作 Workflow 角色 {node_id} 的 Runner 提示词缺失')
    expected_edges = set(REQUIRED_WRITING_EDGES)
    actual_edges = {
        (str(edge.get('from')), edge.get('branch'), str(edge.get('to')))
        for edge in (graph or {}).get('edges') or []
        if isinstance(edge, dict)
    }
    missing_edges = sorted(expected_edges - actual_edges)
    extra_edges = sorted(actual_edges - expected_edges)
    if missing_edges or extra_edges:
        raise ProductWritingError(
            '默认写作 Workflow 连接被改动（强制门禁不可绕过）：'
            f'缺失={missing_edges[:6]} 新增={extra_edges[:6]}'
        )
    # 除角色提示词/模型/只读工具/超时以外，节点输入、门禁参数、条件规则、
    # 回复内容和 start 配置都必须与内置骨架一致；改图不能移动门禁的判据。
    expected = _normalized_writing_graph(build_writing_graph())
    actual = _normalized_writing_graph(graph)
    changed = sorted(
        node_id
        for node_id in set(expected['nodes_by_id']) | set(actual['nodes_by_id'])
        if expected['nodes_by_id'].get(node_id) != actual['nodes_by_id'].get(node_id)
    )
    if changed:
        raise ProductWritingError(f'默认写作 Workflow 节点配置被改动（固定骨架不可改参）：{changed[:8]}')


def _normalized_writing_graph(graph: dict[str, Any]) -> dict[str, Any]:
    """归一化出只允许编辑的角色字段，用于固定骨架比较。"""

    copy_graph = copy.deepcopy(graph or {})
    for node in copy_graph.get('nodes') or []:
        if not isinstance(node, dict) or node.get('type') != 'agent':
            continue
        config = node.setdefault('config', {})
        config.pop('instructions', None)
        config.pop('timeout_seconds', None)
        agent = config.get('agent') if isinstance(config.get('agent'), dict) else {}
        agent.pop('allowed_tools', None)
        runner_id = str((agent.get('runner') or {}).get('id') or '')
        values = (agent.get('runner_config') or {}).get(runner_id)
        if isinstance(values, dict):
            for key in ('prompt', 'model', 'timeout'):
                values.pop(key, None)
    nodes_by_id = {
        str(node.get('id')): node
        for node in copy_graph.get('nodes') or []
        if isinstance(node, dict) and node.get('id')
    }
    return {'nodes_by_id': nodes_by_id}


def _event(type_: str, **fields: Any) -> dict[str, Any]:
    event = {'type': type_, 'ts': int(time.time() * 1000)}
    event.update(fields)
    return event


def _agent_model_uuid(agent: Any) -> str:
    """Return an Agent config's configured primary model UUID."""

    if not isinstance(agent, dict):
        return ''
    runner_id = str((agent.get('runner') or {}).get('id') or '')
    values = (agent.get('runner_config') or {}).get(runner_id) if runner_id else None
    if not isinstance(values, dict):
        return ''
    selection = values.get('model')
    if isinstance(selection, dict):
        selection = selection.get('primary')
    return str(selection or '')


def _node_model_uuid(node: dict[str, Any]) -> str:
    """Return the node's configured primary model UUID (for execution logs)."""

    config = node.get('config') if isinstance(node.get('config'), dict) else {}
    return _agent_model_uuid(config.get('agent'))


def _run_role_models(graph: dict[str, Any], *, fill_review_model: str = '') -> dict[str, str]:
    """S-517：记录本次运行解析后的角色模型（键 ``<round>:<role>``）。

    并发审校 operation 运行在本次 Workflow 执行里，必须使用本次运行解析后的
    角色模型，而不是重新从持久化 Workflow 读取旧模型。任务路径/快速通道只
    复制用到的角色节点，A5/A6 角色节点可能不在图中；显式选模型时
    ``_graph_for_run`` 已在基础图上把所有角色覆盖为同一模型，这里补齐审校
    角色，避免任务路径退回持久化旧模型。
    """

    models: dict[str, str] = {}
    for node in (graph or {}).get('nodes') or []:
        if not isinstance(node, dict) or node.get('type') != 'agent':
            continue
        config = node.get('config') if isinstance(node.get('config'), dict) else {}
        role = str(config.get('role') or '')
        if not role:
            continue
        model = _node_model_uuid(node)
        if model:
            models[f'{_as_int(config.get("round"), 0)}:{role}'] = model
    if fill_review_model:
        for round_no in (1, 2):
            for role in ('initial', 'detailed'):
                models.setdefault(f'{round_no}:{role}', fill_review_model)
    return models


def _review_role_nodes(
    graph: dict[str, Any], round_no: int
) -> dict[str, dict[str, Any]]:
    """Select one round's A5/A6 agent nodes from a graph."""

    result: dict[str, dict[str, Any]] = {}
    for node in (graph or {}).get('nodes') or []:
        if not isinstance(node, dict) or node.get('type') != 'agent':
            continue
        config = node.get('config') if isinstance(node.get('config'), dict) else {}
        role = str(config.get('role') or '')
        if role in ('initial', 'detailed') and _as_int(config.get('round'), 0) == round_no:
            result.setdefault(role, node)
    return result


def _role_progress_payload(event: dict[str, Any], node: dict[str, Any]) -> dict[str, Any] | None:
    """Build the role progress event, including the configured model UUID."""

    state = str(event.get('state') or '')
    role, label, round_no = _stage_label(node)
    if role in ('', 'start') or state not in ('started', 'completed', 'failed'):
        return None
    payload: dict[str, Any] = {
        'role': role,
        'label': label,
        'state': state,
        'node_id': str(event.get('node_id') or ''),
    }
    node_model = _node_model_uuid(node)
    if node_model:
        payload['model_uuid'] = node_model
    if round_no is not None:
        payload['round'] = round_no
    if event.get('elapsed_ms') is not None:
        payload['elapsed_ms'] = event['elapsed_ms']
    if event.get('error'):
        payload['error'] = str(event['error'])[:300]
    return payload


def _stage_label(node: dict[str, Any]) -> tuple[str, str, int | None]:
    config = node.get('config') if isinstance(node.get('config'), dict) else {}
    role = str(config.get('role') or '')
    label = str(config.get('label') or node.get('name') or node.get('id') or '')
    round_no = config.get('round')
    if isinstance(round_no, int):
        return role or node.get('id') or '', label, round_no
    return role or node.get('id') or '', label, None


class ProductWritingService:
    """写作 Workflow 的产品侧运行器（由 ``ProductWebChatService`` 持有）。"""

    def __init__(self, ap, webchat, *, cases: WritingCaseStore | None = None) -> None:
        self.ap = ap
        self.webchat = webchat
        self.skill_preloader = getattr(webchat, 'skill_preloader', None)
        self.cases = cases or WritingCaseStore()
        self._workflow_uuid: str | None = None
        self._workflow_lock = asyncio.Lock()
        self._routes_registered = False
        self._file_service: ProductFileService | None = None

    # ------------------------------------------------------------------ 文件/上下文
    def file_service(self) -> ProductFileService:
        if self._file_service is None:
            existing = getattr(self.ap, 'product_files', None)
            if isinstance(existing, ProductFileService):
                self._file_service = existing
            else:
                self._file_service = ProductFileService.from_env()
                self.ap.product_files = self._file_service
        return self._file_service

    async def _request_context(self):
        return await self.webchat._request_context()

    async def _execution_context(self, workspace_uuid: str):
        return await self.webchat._execution_context(workspace_uuid=workspace_uuid)

    # ------------------------------------------------------------------ Workflow
    def _backup_workflow(
        self, workflow_uuid: str, stored: dict[str, Any], filename: str
    ) -> None:
        try:
            target = self.cases.root.parent / filename
            if target.exists():
                return
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                json.dumps(
                    {
                        'workflow_uuid': workflow_uuid,
                        'description': str(stored.get('description') or ''),
                        'graph': stored.get('graph') or {},
                    },
                    ensure_ascii=False,
                    indent=1,
                ),
                encoding='utf-8',
            )
        except Exception as exc:  # noqa: BLE001 - 留档失败不阻塞升级，但记日志
            logger.warning('写作 Workflow 留档失败：%s', exc)

    def _backup_v1_workflow(self, workflow_uuid: str, stored: dict[str, Any]) -> None:
        """Upgrade 前把旧图留档；备份出现在产品数据根，不进 git。"""

        self._backup_workflow(workflow_uuid, stored, 'writing-workflow-v1-backup.json')

    def _migrate_v1_graph(self, old_graph: dict[str, Any]) -> dict[str, Any]:
        """v1→v2：保留角色模型/只读工具/超时，提示词按新角色契约升级。"""

        graph = build_writing_graph()
        old_by_role: dict[str, dict[str, Any]] = {}
        for node in (old_graph or {}).get('nodes') or []:
            if not isinstance(node, dict) or node.get('type') != 'agent':
                continue
            role = str((node.get('config') or {}).get('role') or '')
            if role and role not in old_by_role:
                old_by_role[role] = node
        for node in graph.get('nodes') or []:
            if not isinstance(node, dict) or node.get('type') != 'agent':
                continue
            config = node.get('config') or {}
            role = str(config.get('role') or '')
            old = old_by_role.get(role)
            if not old:
                continue
            old_config = old.get('config') or {}
            old_agent = old_config.get('agent') if isinstance(old_config.get('agent'), dict) else {}
            old_runner_id = str((old_agent.get('runner') or {}).get('id') or '')
            old_values = (old_agent.get('runner_config') or {}).get(old_runner_id) or {}
            agent = config.get('agent') if isinstance(config.get('agent'), dict) else {}
            runner_id = str((agent.get('runner') or {}).get('id') or '')
            values = (agent.get('runner_config') or {}).get(runner_id) or {}
            if isinstance(old_values, dict) and old_values.get('model'):
                values['model'] = copy.deepcopy(old_values['model'])
            old_tools = old_agent.get('allowed_tools')
            if isinstance(old_tools, list):
                agent['allowed_tools'] = [
                    str(item) for item in old_tools if str(item) in ROLE_ALLOWED_TOOLS
                ]
            old_timeout = _as_int(old_config.get('timeout_seconds'), 0)
            if old_timeout:
                config['timeout_seconds'] = max(60, min(MAX_AGENT_TIMEOUT_SECONDS, old_timeout))
                if runner_id:
                    values['timeout'] = config['timeout_seconds']
        return graph

    def _migrate_v2_review_parallel_graph(
        self, old_graph: dict[str, Any]
    ) -> dict[str, Any]:
        """v2→v3：保留角色配置，把 A5/A6 串行直审改为并发双审操作。"""

        graph = copy.deepcopy(old_graph or {})
        default_graph = build_writing_graph()
        nodes = {
            str(node.get('id')): node
            for node in graph.get('nodes') or []
            if isinstance(node, dict) and node.get('id')
        }
        default_nodes = {
            str(node.get('id')): node
            for node in default_graph.get('nodes') or []
            if isinstance(node, dict) and node.get('id')
        }
        for node_id in ('review_parallel', 'review_parallel2'):
            if node_id not in nodes and node_id in default_nodes:
                nodes[node_id] = copy.deepcopy(default_nodes[node_id])
                graph.setdefault('nodes', []).append(nodes[node_id])
        gate_refs = {
            'gate_initial': '{{ review_parallel.result.initial }}',
            'gate_detailed': '{{ review_parallel.result.detailed }}',
            'gate_initial2': '{{ review_parallel2.result.initial }}',
            'gate_detailed2': '{{ review_parallel2.result.detailed }}',
        }
        for node_id, ref in gate_refs.items():
            node = nodes.get(node_id)
            if not isinstance(node, dict):
                continue
            node.setdefault('config', {}).setdefault('params', {})['text'] = ref
        # 固定骨架不允许用户改边；用默认新边替换，移除 A5/A6 串行直连。
        graph['edges'] = copy.deepcopy(default_graph.get('edges') or [])
        return graph

    @staticmethod
    def _strip_legacy_ignore_reviews(graph: dict[str, Any]) -> bool:
        """旧图的 ignore_reviews=True 只保留作历史，不再允许跳过 A5/A6 闭环。"""

        changed = False
        for node in graph.get('nodes') or []:
            if not isinstance(node, dict) or node.get('id') not in ('gate_final', 'gate_final2'):
                continue
            config = node.get('config')
            params = config.get('params') if isinstance(config, dict) else None
            if isinstance(params, dict) and 'ignore_reviews' in params:
                params.pop('ignore_reviews', None)
                changed = True
        return changed

    def _migrate_v3_review_closure_graph(
        self, old_graph: dict[str, Any]
    ) -> dict[str, Any]:
        """v3→v4：移除旧终审门禁的 ignore_reviews 绕过，保留角色配置。"""

        graph = copy.deepcopy(old_graph or {})
        self._strip_legacy_ignore_reviews(graph)
        return graph

    async def ensure_workflow(self) -> str:
        if self._workflow_uuid:
            return self._workflow_uuid
        async with self._workflow_lock:
            if self._workflow_uuid:
                return self._workflow_uuid
            context = await self._request_context()
            workflows = await self.ap.workflow_service.get_workflows(context)
            for item in workflows:
                if item.get('name') != WRITING_WORKFLOW_NAME:
                    continue
                uuid_value = str(item.get('uuid') or '')
                stored = await self.ap.workflow_service.get_workflow(context, uuid_value)
                description = str((stored or {}).get('description') or '')
                graph = (stored or {}).get('graph') or {}
                migrated = False
                if WRITING_WORKFLOW_MARKER not in description:
                    if 'writing=v1' in description:
                        self._backup_v1_workflow(uuid_value, stored)
                        graph = self._migrate_v1_graph(graph)
                    elif 'writing=v2' in description:
                        self._backup_workflow(
                            uuid_value, stored, 'writing-workflow-v2-backup.json'
                        )
                        graph = self._migrate_v2_review_parallel_graph(graph)
                    elif 'writing=v3' in description:
                        self._backup_workflow(
                            uuid_value, stored, 'writing-workflow-v3-backup.json'
                        )
                        graph = self._migrate_v3_review_closure_graph(graph)
                    else:
                        raise ProductWritingError(
                            f'默认写作 Workflow 版本不一致（缺少 {WRITING_WORKFLOW_MARKER}），请由产品升级流程重建'
                        )
                    # v2 迁移沿用旧 gate 节点时也会带 ignore_reviews；统一清掉。
                    self._strip_legacy_ignore_reviews(graph)
                    # 旧 v2/v3 还缺 prepare 新参数与 A5/A6 清单输入；同轮补齐后
                    # 才做固定骨架校验，避免升级首次 ensure_workflow 直接 503。
                    _ensure_prepare_skill_param(graph)
                    _ensure_review_checklist_inputs(graph)
                    _ensure_review_closure_prompts(graph)
                    description = WRITING_WORKFLOW_DESCRIPTION
                    migrated = True
                else:
                    migrated = _ensure_prepare_skill_param(graph)
                    if _ensure_review_checklist_inputs(graph):
                        migrated = True
                    if _ensure_review_closure_prompts(graph):
                        migrated = True
                validate_writing_skeleton(graph)
                issues = await self.ap.workflow_service.validate_graph(context, graph)
                errors = [issue for issue in issues if issue.get('severity') == 'error']
                if errors:
                    raise ProductWritingError(f'默认写作 Workflow 校验失败：{errors[:3]}')
                model_uuid = await self._default_model()
                model_changed = bool(
                    model_uuid and self._set_role_models(graph, model_uuid)
                )
                if migrated or model_changed:
                    payload: dict[str, Any] = {'graph': graph}
                    if migrated:
                        payload['description'] = description
                    await self.ap.workflow_service.update_workflow(context, uuid_value, payload)
                self._workflow_uuid = uuid_value
                return uuid_value
            graph = build_writing_graph()
            model_uuid = await self._default_model()
            if model_uuid:
                self._set_role_models(graph, model_uuid)
            validate_writing_skeleton(graph)
            issues = await self.ap.workflow_service.validate_graph(context, graph)
            errors = [issue for issue in issues if issue.get('severity') == 'error']
            if errors:
                raise ProductWritingError(f'默认写作 Workflow 校验失败：{errors[:3]}')
            workflow_uuid = await self.ap.workflow_service.create_workflow(
                context,
                {
                    'name': WRITING_WORKFLOW_NAME,
                    'description': WRITING_WORKFLOW_DESCRIPTION,
                    'emoji': '✍️',
                    'graph': graph,
                    'is_enabled': True,
                },
            )
            self._workflow_uuid = str(workflow_uuid)
            return self._workflow_uuid

    async def apply_default_model_to_unset_roles(self, model_uuid: str = '') -> bool:
        """Fill empty role selectors with the chosen/workspace default model.

        Existing per-role models are preserved; this is never a role override.
        """

        workflow_uuid, stored = await self._stored_workflow()
        graph = copy.deepcopy(stored.get('graph') or {})
        validate_writing_skeleton(graph)
        chosen = str(model_uuid or '').strip() or await self._default_model()
        if not chosen:
            return False
        if not self._set_role_models(graph, chosen):
            return False
        await self.ap.workflow_service.update_workflow(
            await self._request_context(), workflow_uuid, {'graph': graph}
        )
        return True

    async def _stored_workflow(self) -> tuple[str, dict[str, Any]]:
        workflow_uuid = await self.ensure_workflow()
        context = await self._request_context()
        stored = await self.ap.workflow_service.get_workflow(context, workflow_uuid)
        if stored is None:
            raise ProductWritingError('默认写作 Workflow 不存在')
        return workflow_uuid, stored

    async def _default_model(self) -> str:
        from ..api.http.service.workflow_builder import default_model

        return str(await default_model(self.ap, await self._request_context()) or '')

    def _fallback_model(self, graph: dict[str, Any]) -> str:
        for node in graph.get('nodes') or []:
            if node.get('type') != 'agent':
                continue
            agent = (node.get('config') or {}).get('agent') or {}
            runner_id = str((agent.get('runner') or {}).get('id') or '')
            values = (agent.get('runner_config') or {}).get(runner_id) or {}
            primary = values.get('model')
            if isinstance(primary, dict):
                primary = primary.get('primary')
            if primary:
                return str(primary)
        return ''

    def _set_role_models(self, graph: dict[str, Any], model_uuid: str, *, override: bool = False) -> bool:
        changed = False
        for node in graph.get('nodes') or []:
            if node.get('type') != 'agent':
                continue
            config = node.get('config') or {}
            agent = config.get('agent') or {}
            runner_id = str((agent.get('runner') or {}).get('id') or '')
            if not runner_id:
                continue
            values = (agent.setdefault('runner_config', {})).setdefault(runner_id, {})
            current = values.get('model')
            selection = current if isinstance(current, dict) else {}
            primary = selection.get('primary') if selection else current
            if primary and not override:
                continue
            if primary == model_uuid and not override:
                continue
            fallbacks = [
                item
                for item in (selection.get('fallbacks') or [])
                if isinstance(item, str) and item != model_uuid
            ]
            reasoning = selection.get('reasoning')
            new_model: dict[str, Any] = {
                'primary': model_uuid,
                'fallbacks': fallbacks,
            }
            if isinstance(reasoning, dict):
                new_model['reasoning'] = reasoning
            else:
                new_model['reasoning'] = {}
            if values.get('model') != new_model:
                values['model'] = new_model
                changed = True
        return changed

    async def _graph_for_run(
        self,
        model_uuid: str = '',
        *,
        fast: bool = False,
        quick: bool = False,
        task: str = 'write',
    ) -> tuple[dict[str, Any], str]:
        workflow_uuid, stored = await self._stored_workflow()
        graph = copy.deepcopy(stored.get('graph') or {})
        validate_writing_skeleton(graph)
        explicit = str(model_uuid or '').strip()
        chosen = explicit or await self._default_model()
        if not chosen:
            chosen = self._fallback_model(graph)
        if not chosen:
            raise ProductWritingError('默认写作流程尚未配置模型（模型导入归第 13 步）')
        if explicit:
            self._set_role_models(graph, chosen, override=True)
        elif self._set_role_models(graph, chosen):
            # 第一次拿到工作区默认模型时把缺失的角色模型写回流程，编辑器/角色接口
            # 才能看到实际使用的模型；已单独配置的角色模型不覆盖。
            await self.ap.workflow_service.update_workflow(
                await self._request_context(), workflow_uuid, {'graph': graph}
            )
        task = canonical_task(task) or 'write'
        if task != 'write':
            task_graph = build_task_writing_graph(task, base_graph=graph)
            validate_task_writing_skeleton(task_graph, task)
            return task_graph, chosen
        if quick:
            quick_graph = build_quick_writing_graph(base_graph=graph)
            validate_writing_quick_skeleton(quick_graph)
            return quick_graph, chosen
        if fast:
            fast_graph = build_fast_writing_graph(base_graph=graph)
            validate_writing_fast_skeleton(fast_graph)
            return fast_graph, chosen
        return graph, chosen

    async def _prepare_run_tools(
        self,
        graph: dict[str, Any],
        prep: dict[str, Any],
        execution: Any,
        conversation: dict[str, Any],
        *,
        skill_catalog: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """T3-4：按角色计算基础只读集 ∪ 本次声明且已授权的插件工具。

        只在本次运行的 graph 副本上追加，不写回持久化 Workflow，也不放宽
        validate_writing_skeleton 的固定骨架校验。
        """

        roles = ('draft', 'initial', 'detailed', 'revise', 'final')
        route_plan = prep.get('route_plan') if isinstance(prep.get('route_plan'), dict) else None
        base_tools = _role_base_tools(graph)
        stored_base: dict[str, list[str]] = {}
        if any(not base_tools.get(role) for role in roles):
            try:
                _workflow_uuid, stored = await self._stored_workflow()
                stored_base = _role_base_tools((stored or {}).get('graph') or {})
            except Exception as exc:  # noqa: BLE001 - 读不到持久化骨架时沿用当前图
                logger.warning('读取写作角色基础工具失败：%s', exc)
        for role in roles:
            if not base_tools.get(role):
                base_tools[role] = list(stored_base.get(role) or [])

        required: list[str] = []
        for role in roles:
            for tool in role_required_tools(route_plan, ROLE_STAGE.get(role, ''), skill_catalog):
                if tool not in required:
                    required.append(tool)
        if any(tool not in ROLE_TOOL_NAMES for tool in required):
            plugin_snapshot = await plugin_runtime_snapshot(self.ap)
        else:
            plugin_snapshot = {'grants': {}, 'plugins': {}, 'runtime': {}}

        role_plans: dict[str, dict[str, Any]] = {}
        for role in roles:
            role_plans[role] = role_tool_plan(
                role,
                base_tools.get(role, []),
                route_plan,
                plugin_snapshot,
                host_tool_names=ROLE_TOOL_NAMES,
                role_host_allowed=ROLE_ALLOWED_TOOLS,
                catalog=skill_catalog,
            )

        run_id = str(prep.get('prep_id') or '')
        conversation_id = str(conversation.get('uuid') or '')
        case_id = str(prep.get('case_id') or '')
        for node in graph.get('nodes') or []:
            if not isinstance(node, dict) or node.get('type') != 'agent':
                continue
            config = node.get('config') if isinstance(node.get('config'), dict) else {}
            role = str(config.get('role') or '')
            agent = config.get('agent') if isinstance(config.get('agent'), dict) else None
            if agent is None:
                continue
            plan = role_plans.get(role)
            if plan is not None:
                node_tools = [str(item) for item in agent.get('allowed_tools') or [] if str(item)]
                for item in plan.get('plugin') or []:
                    if item not in node_tools:
                        node_tools.append(str(item))
                agent['allowed_tools'] = node_tools
            agent['_writing_audit'] = {
                'run_id': run_id,
                'role': role,
                'role_stage': ROLE_STAGE.get(role, ''),
                'case_id': case_id,
                'conversation_id': conversation_id,
            }

        snapshot = build_tool_snapshot(
            role_plans,
            route_plan,
            plugin_snapshot,
            ((prep.get('skill_snapshot') or {}).get('skills') or []),
            conversation_id=conversation_id,
        )
        try:
            record_tool_plan(
                self.ap,
                execution,
                role_plans,
                run_id=run_id,
                case_id=case_id,
                conversation_id=conversation_id,
            )
        except Exception as exc:  # noqa: BLE001 - 审计失败不阻断写作主链路
            logger.warning('写作角色工具授权审计失败：%s', exc)
        return snapshot

    # ------------------------------------------------------------------ 准备与门禁
    async def prepare_case(self, payload: dict[str, Any]) -> dict[str, Any]:
        from kb_core.writing import pack as legacy_pack
        from kb_core.writing import router as legacy_router
        from kb_core.writing import spec as legacy_spec

        text = str(payload.get('text') or '').strip()
        if not text:
            raise ProductWritingError('写作任务不能为空')
        profiles = load_profiles()
        spec = await legacy_spec.parse_async(text)
        profile = select_profile(profiles, spec, text, str(payload.get('profile') or ''))
        if profile.get('sections'):
            spec['sections'] = list(profile['sections'])
        if profile.get('doc_style'):
            spec['doc_style'] = str(profile['doc_style'])
        if profile.get('max_chars'):
            spec['max_chars'] = int(profile['max_chars'])
        provided = _normalize_materials(payload.get('materials'))
        for attachment in payload.get('attachments') or []:
            if not isinstance(attachment, dict):
                continue
            material = _normalize_materials([attachment])
            provided.extend(material)
        provided = provided[:12]
        route_result: dict[str, Any] = {
            'materials': [],
            'libs_used': [],
            'libs_disabled': [],
            'conflicts': [],
            'retrieval_error': '',
            'retrieval_errors': [],
        }
        model_uuid = str(payload.get('model_uuid') or '').strip()
        if not model_uuid and hasattr(self.webchat, '_request_context'):
            try:
                model_uuid = await self._default_model()
            except Exception:  # noqa: BLE001 - 测试替身或模型尚未配置时保持空
                model_uuid = ''
        if not model_uuid and hasattr(self.ap, 'workflow_service') and hasattr(self.webchat, '_request_context'):
            try:
                _workflow_uuid, stored = await self._stored_workflow()
                model_uuid = self._fallback_model((stored or {}).get('graph') or {})
            except Exception:  # noqa: BLE001
                model_uuid = ''
        retrieval = payload.get('retrieval')
        if retrieval is not False:
            try:
                routed = legacy_router.route(spec, k_internal=8, k_std=5, k_lit=3)
                if isinstance(routed, dict):
                    routed_errors = list(routed.get('retrieval_errors') or [])
                    routed_legacy = str(routed.get('retrieval_error') or '')
                    if not routed_errors and routed_legacy:
                        routed_errors = [{
                            'lib': '检索路由', 'query': '',
                            'error': routed_legacy[:300],
                        }]
                    route_result.update(
                        {
                            'materials': list(routed.get('materials') or []),
                            'libs_used': list(routed.get('libs_used') or []),
                            'libs_disabled': list(routed.get('libs_disabled') or []),
                            'conflicts': list(routed.get('conflicts') or []),
                            'support_text': str(routed.get('support_text') or ''),
                            'retrieval_errors': routed_errors,
                            'retrieval_error': routed_legacy or (
                                '；'.join(str(item.get('error') or '') for item in routed_errors)[:500]
                            ),
                        }
                    )
            except Exception as exc:  # noqa: BLE001 - 检索失败如实记录，不阻断用户提供材料的写作
                message = f'{type(exc).__name__}: {exc}'[:300]
                route_result['retrieval_error'] = message
                route_result['retrieval_errors'] = [{
                    'lib': '检索路由', 'query': '', 'error': message,
                }]
                logger.warning('写作素材检索失败：%s', exc)
        materials = provided + [item for item in route_result['materials'] if isinstance(item, dict)]
        if provided:
            route_result['libs_used'] = list(dict.fromkeys(['用户提供资料', *route_result['libs_used']]))
        route_result['materials'] = materials
        prep_payload = payload.get('prep') if isinstance(payload.get('prep'), dict) else {}
        case_id = str(prep_payload.get('case_id') or payload.get('case_id') or uuid.uuid4().hex)
        explicit_skill = str(payload.get('skill') or '').strip()
        prep = prep_payload
        if prep:
            # W-11：旧会话/旧 prep 可能只有 need_brief.constraints 或旧 brief 的
            # must_include/must_avoid；写手运行前统一补齐到 brief 的 canonical
            # constraints（只影响本次内存中的 payload，不改历史状态/数据库）。
            prep = dict(prep)
            prep['brief'] = brief_with_hard_constraints(
                prep.get('brief') if isinstance(prep.get('brief'), dict) else {},
                prep.get('need_brief') if isinstance(prep.get('need_brief'), dict) else {},
            )
        need_brief = (
            prep.get('need_brief')
            if isinstance(prep.get('need_brief'), dict)
            else {}
        )
        genre_name = str((need_brief.get('genre') or {}).get('name') or '').strip()
        if (
            genre_name
            and genre_name != '其他'
            and str(spec.get('genre') or '').strip() in ('', '其他')
        ):
            # S-494：A1 已识别学术论文/技术规范等新体裁时，用它稳定交付物头部。
            spec['genre'] = genre_name
        # A2 已按选中的文种包写出章节；没有固定文种档案（如论文/技术规范/技术文档/
        # 招标文件）时，门禁与打包必须用已确认方案，而不是通用公文默认四节。
        if not (profile.get('sections') or []):
            chosen_sections = planned_sections(prep)
            if chosen_sections:
                spec['sections'] = chosen_sections
        route_plan = prep.get('route_plan') if isinstance(prep.get('route_plan'), dict) else None
        frozen = prep.get('skill_snapshot') if isinstance(prep.get('skill_snapshot'), dict) else None
        skill_hits: list[dict[str, Any]] = []
        skill_block = ''
        skill_snapshot_meta: dict[str, Any] = {}
        skill_missing: list[dict[str, Any]] = []
        skill_budget: dict[str, Any] = {}
        review_checklist: dict[str, Any] = {}
        if frozen is not None and 'text' in frozen:
            # T3-1：run() 已在运行开始冻结正文、目录和每包 revision，这里只消费。
            skill_block = str(frozen.get('text') or '')
            skill_hits = [
                dict(item) for item in (frozen.get('skills') or []) if isinstance(item, dict)
            ]
            skill_snapshot_meta = (
                frozen.get('snapshot') if isinstance(frozen.get('snapshot'), dict) else {}
            )
            skill_missing = [
                dict(item) for item in (frozen.get('missing') or []) if isinstance(item, dict)
            ]
            if isinstance(frozen.get('budget'), dict):
                skill_budget = dict(frozen['budget'])
            elif isinstance(skill_snapshot_meta.get('budget'), dict):
                skill_budget = dict(skill_snapshot_meta['budget'])
            if isinstance(frozen.get('review_checklist'), dict):
                review_checklist = dict(frozen['review_checklist'])
        elif self.skill_preloader is not None:
            try:
                prepared_skill = await self.skill_preloader.prepare(
                    text,
                    kind='docx',
                    explicit=explicit_skill,
                    route_plan=route_plan,
                    skills=(prep.get('skills') if isinstance(prep, dict) else None),
                )
                skill_block = str(prepared_skill.get('text') or '')
                skill_hits = [
                    dict(item)
                    for item in (prepared_skill.get('skills') or [])
                    if isinstance(item, dict)
                ]
                skill_snapshot_meta = (
                    prepared_skill.get('snapshot')
                    if isinstance(prepared_skill.get('snapshot'), dict)
                    else {}
                )
                skill_missing = [
                    dict(item)
                    for item in (prepared_skill.get('missing') or [])
                    if isinstance(item, dict)
                ]
                if isinstance(prepared_skill.get('budget'), dict):
                    skill_budget = dict(prepared_skill['budget'])
                elif isinstance(skill_snapshot_meta.get('budget'), dict):
                    skill_budget = dict(skill_snapshot_meta['budget'])
                review_checklist = build_review_checklist(
                    route_plan,
                    skill_rows=prepared_skill.get('skills'),
                    catalog=prepared_skill.get('catalog'),
                )
            except Exception as exc:  # noqa: BLE001 - 缺 Skill 不阻断写作，必须留痕
                logger.warning('写作 Skill 预加载失败：%s', exc)
                skill_hits = [{'error': f'{type(exc).__name__}: {exc}'[:200]}]
        if not review_checklist:
            review_checklist = build_review_checklist(route_plan, skill_rows=skill_hits)
        brief = _brief(spec, profile, materials, skill_block=skill_block, prep=prep)
        task, task_row = task_from_prep(prep, skill_hits)
        original_draft = ''
        if task != 'write':
            # T3-3：修改/审校/润色必须有一份原文。优先用用户确认保留的旧稿；
            # 直接贴稿时退回本次任务文本，仍由 A1/方案/审校先读原文。
            original_draft = str(
                prep.get('base_draft')
                or prep.get('source_draft')
                or ''
            )
            if not original_draft.strip():
                original_draft = text
            # S-503：直接贴稿时去掉“修改要求/原稿如下”等指令段，只留干净原稿。
            original_draft = extract_pasted_draft(original_draft)
        # W-14 / S-516：原稿全文入 case，不做 24000 字硬截；长稿只在
        # 日志/提示里使用明确标注的预览，实际处理按分段输入并记录覆盖。
        original_preview = preview_for_prompt(original_draft)
        original_scope = draft_scope(original_draft)
        task_roles = list(
            task_row.get('roles')
            or TASK_ROLE_SUBSETS.get(task, TASK_ROLE_SUBSETS['write'])
        )
        has_source = bool(materials) or bool(original_draft) or bool(
            (prep.get('base_draft') or '').strip()
        )
        case = {
            'case_id': case_id,
            'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'conversation_id': str(payload.get('conversation_id') or ''),
            'task_text': text,
            'model_uuid': model_uuid,
            'profile_id': profile['id'],
            'profile': profile,
            'task_type': task,
            'task_package': str(task_row.get('id') or ''),
            'task_roles': task_roles,
            'task_deliverable': str(task_row.get('deliverable') or ''),
            'original_draft': original_draft,
            'original_draft_chars': len(original_draft),
            'original_draft_coverage': original_scope,
            'coverage': {
                'original_draft': dict(original_scope),
                'stages': {},
            },
            'skills': skill_hits,
            'skill_snapshot': skill_snapshot_meta,
            'review_checklist': review_checklist,
            'skill_injection': {
                'ids': [
                    str(item.get('id') or '')
                    for item in skill_hits
                    if str(item.get('id') or '').strip()
                ],
                'names': [
                    str(item.get('name') or '')
                    for item in skill_hits
                    if str(item.get('name') or '').strip()
                ],
                'roles': [
                    str(item.get('role') or '')
                    for item in skill_hits
                    if str(item.get('role') or '').strip()
                ],
                'source': (
                    'route_plan'
                    if route_plan is not None
                    else ('frozen' if frozen is not None else 'legacy')
                ),
                'brief_has_skill': bool(skill_block),
                'brief_chars': len(skill_block),
                'brief_tokens': estimate_tokens(skill_block),
                'budget': skill_budget,
                'snapshot': skill_snapshot_meta,
                'missing': skill_missing,
            },
            'tool_snapshot': copy.deepcopy(
                prep.get('tool_snapshot')
                if isinstance(prep.get('tool_snapshot'), dict)
                else {}
            ),
            'spec': spec,
            'route': route_result,
            'prep': prep,
            'materials': materials,
            'draft': (
                {'text': original_draft} if task != 'write' else {}
            ),
            'audit': {},
            'gates': {},
            'reviews': {},
            'round': 1,
            'status': 'prepared',
            'quick': str(prep.get('mode') or '') == 'quick',
        }
        self.cases.save(case)
        title = legacy_pack._title_of(spec, prep)
        retrieval_errors = list(route_result.get('retrieval_errors') or [])
        summary = (
            f'已准备《{title}》写作任务：'
            f'{profile.get("name") or profile["id"]}，素材 {len(materials)} 条'
        )
        if retrieval_errors:
            first_error = str(retrieval_errors[0].get('error') or '')[:120]
            summary += (
                f'；检索异常 {len(retrieval_errors)} 条'
                f'（后端失败，不等同于无命中，已保留可用素材）：{first_error}'
            )
        return {
            'case_id': case_id,
            'profile_id': profile['id'],
            'profile_name': profile.get('name') or profile['id'],
            'title': title,
            'has_materials': bool(materials),
            'has_source': has_source,
            'materials_count': len(materials),
            'has_retrieval_errors': bool(retrieval_errors),
            'retrieval_errors': retrieval_errors,
            'retrieval_error': str(route_result.get('retrieval_error') or ''),
            'task_type': task,
            'task_roles': task_roles,
            'original_draft': original_draft,
            'original_draft_chars': len(original_draft),
            'original_draft_preview': original_preview,
            'original_draft_coverage': original_scope,
            'review_checklist': review_checklist,
            'spec': spec,
            'brief': brief,
            'skill_block': skill_block,
            'summary': summary,
        }

    async def selfcheck_case(self, payload: dict[str, Any]) -> dict[str, Any]:
        from kb_core.writing import audit as legacy_audit
        from kb_core.writing import draft as legacy_draft

        case = self.cases.get(str(payload.get('case_id') or ''))
        text = _clean_draft(str(payload.get('draft') or ''))
        profile_id = str(
            case.get('profile_id') or (case.get('profile') or {}).get('id') or ''
        )
        if is_fast_profile(profile_id):
            text = clean_public_product_names(text)
        text, recomputed_unsupported = legacy_draft.mark_unsupported(
            text,
            case.get('materials') or [],
            str((case.get('route') or {}).get('support_text') or ''),
        )
        audit = legacy_audit.audit(
            text,
            case.get('materials') or [],
            case.get('spec') or {},
            (case.get('route') or {}).get('conflicts') or [],
            use_llm=False,
        )
        model_report: dict[str, Any] = {}
        model_rows = await self._model_audit_rows(
            case, text, legacy_audit, legacy_draft, report=model_report
        )
        if model_rows:
            rows = legacy_audit._dedupe([*(audit.get('rows') or []), *model_rows])
            penalty = sum(
                legacy_audit.SEV_PENALTY.get(row.get('严重程度'), 3) for row in rows if not row.get('无依据')
            )
            by_lib: dict[str, int] = {}
            for row in rows:
                by_lib[row['来源库']] = by_lib.get(row['来源库'], 0) + 1
            audit = {
                **audit,
                'rows': rows,
                'score': max(0, 100 - min(legacy_audit.PENALTY_CAP, penalty)),
                'by_lib': by_lib,
                'passed': not rows,
                'ungrounded': sum(1 for row in rows if row.get('无依据')),
            }
        audit.update(model_report)
        # 自检以本次重新计算的未依据集合为准，不继承历史 marker 或旧 unsupported。
        audit['ungrounded'] = len(recomputed_unsupported)
        unsupported = recomputed_unsupported
        draft_record = dict(case.get('draft') or {})
        draft_record.update({'text': text, 'unsupported': unsupported})
        case['draft'] = draft_record
        case['audit'] = audit
        case.setdefault('draft_history', {})[str(case.get('round') or 1)] = {
            'text': text,
            'round': case.get('round') or 1,
            'at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        }
        case['status'] = 'selfchecked'
        self.cases.save(case)
        model_labels = {
            'checked': '已覆盖全文',
            'partial': '部分覆盖（有失败/坏 JSON）',
            'failed': '失败（有失败/坏 JSON）',
            'skipped': '未执行',
        }
        model_cov = audit.get('model_coverage') or {}
        summary = '\n'.join(
            [
                f'- 检查句数：{audit.get("checked", 0)}',
                f'- 差异条数：{len(audit.get("rows") or [])}',
                f'- 无依据标记：{audit.get("ungrounded", 0)}',
                f'- 合规得分：{audit.get("score", 0)}',
                f'- 模型自检：{model_labels.get(str(audit.get("model_status") or "skipped"), "未执行")}'
                f'（尝试 {audit.get("model_attempts", 0)} 次，成功 {audit.get("model_successes", 0)} 次，'
                f'错误 {len(audit.get("model_errors") or [])} 条，'
                f'草稿覆盖 {model_cov.get("covered_text_chars", 0)}/{model_cov.get("text_chars", 0)} 字）',
                legacy_audit.to_markdown(audit),
            ]
        )
        return {
            'text': text,
            'summary': summary,
            'ungrounded': int(audit.get('ungrounded') or 0),
            'score': int(audit.get('score') or 0),
            'rows': audit.get('rows') or [],
            'passed': not (audit.get('rows') or []),
            'model_checked': bool(audit.get('model_checked')),
            'model_status': str(audit.get('model_status') or 'skipped'),
            'model_attempts': int(audit.get('model_attempts') or 0),
            'model_errors': audit.get('model_errors') or [],
            'model_coverage': model_cov,
        }

    async def _model_audit_rows(
        self, case: dict[str, Any], text: str, legacy_audit, legacy_draft,
        report: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """用当前工作区模型补「应写而未写」判据；分块覆盖，失败与通过分开记录。"""

        if report is not None:
            report.clear()
        model_uuid = str(case.get('model_uuid') or '')
        materials = case.get('materials') or []
        plan = legacy_audit._selfcheck_plan(text, materials)
        if not model_uuid or not materials or not text or not plan['prompts']:
            reason = 'model_not_configured' if not model_uuid else 'no_materials_or_text'
            if report is not None:
                report.update(legacy_audit._model_report_fields(
                    plan, 0, set(), [], skip_reason=reason
                ))
            return []
        try:
            from ..api.application import capabilities

            context = await self._request_context()
            model = await capabilities.llm_model(self.ap, context, model_uuid)
        except Exception as exc:  # noqa: BLE001 - 模型自检失败不阻断确定性自检
            logger.warning('写作强制自检模型初始化失败（退回确定性结果）：%s', exc)
            if report is not None:
                report.update(legacy_audit._model_report_fields(
                    plan, 0, set(),
                    [{'text_range': [0, len(text)], 'material_range': [0, plan['material_chars']],
                      'error': f'{type(exc).__name__}: {exc}'[:300]}],
                ))
            return []
        attempts = 0
        good_pairs = set()
        errors: list[dict[str, Any]] = []
        rows: list[dict[str, Any]] = []
        for item in plan['prompts']:
            attempts += 1
            try:
                message = await capabilities.invoke_llm(
                    self.ap,
                    context,
                    model,
                    [
                        {'role': 'system', 'content': legacy_audit.AUDIT_SYS},
                        {'role': 'user', 'content': item['prompt']},
                    ],
                    extra_args={'temperature': 0.1, 'max_tokens': 3000},
                    remove_think=True,
                )
                if isinstance(message, tuple):
                    message = message[0]
                content = getattr(message, 'content', message)
                if isinstance(content, list):
                    content = ''.join(
                        str(getattr(part, 'text', '') or (part.get('text') if isinstance(part, dict) else ''))
                        for part in content
                    )
                data, error = legacy_audit._json_array_checked(str(content or ''))
                if data is None:
                    errors.append({
                        'text_range': item['text_range'],
                        'material_range': item['material_range'],
                        'error': error,
                    })
                    continue
                good_pairs.add((item['text_index'], item['material_index']))
                for raw in data:
                    row = legacy_audit._model_row(raw)
                    if row is not None:
                        rows.append(row)
            except Exception as exc:  # noqa: BLE001 - 模型自检失败不阻断确定性自检
                logger.warning('写作强制自检模型调用失败（退回确定性结果）：%s', exc)
                errors.append({
                    'text_range': item['text_range'],
                    'material_range': item['material_range'],
                    'error': f'{type(exc).__name__}: {exc}'[:300],
                })
        if report is not None:
            report.update(legacy_audit._model_report_fields(
                plan, attempts, good_pairs, errors
            ))
        return legacy_audit._dedupe(rows)

    async def gate_draft_case(self, payload: dict[str, Any]) -> dict[str, Any]:
        from kb_core.writing import workflows as legacy_workflows

        case = self.cases.get(str(payload.get('case_id') or ''))
        text = _clean_draft(str(payload.get('text') or ''))
        unsupported = _as_int(payload.get('unsupported'), 0)
        if bool(case.get('quick')):
            # S-723：轻量成文不做 A1–A8 审校；清理内部标记、写盘最小审计字段
            # 并补一份确定的 finals 记录，让 pack_case 可以正常打包交付。
            from kb_core.writing import draft as legacy_draft
            from kb_core.writing import workflows as legacy_workflows

            raw_text = str(text or '')
            sections = legacy_draft._parse_sections(raw_text)
            _got, missing = legacy_workflows._section_hits(
                raw_text, list((case.get('profile') or {}).get('sections') or [])
            )
            text = raw_text.replace(WRITING_MARK, '')
            text = re.sub(r'(?m)^\s*【小节】\s*', '', text).strip()
            non_space = len(re.sub(r'\s', '', text))
            gate = {
                'pass': bool(non_space),
                'checks': [],
                'reasons': [] if non_space else ['正文为空'],
                'warns': [],
                'too_short': False,
            }
            draft_record = dict(case.get('draft') or {})
            draft_record.update(
                {
                    'text': text,
                    'unsupported': [],
                    'sections': sections,
                    'missing_sections': missing,
                    'gate_failed': [],
                    'gate_warns': [],
                }
            )
            case['draft'] = draft_record
            case['audit'] = {
                'rows': [],
                'score': 100,
                'passed': True,
                'by_lib': {},
                'ungrounded': 0,
                'model_checked': False,
                'model_status': 'skipped',
                'model_attempts': 0,
                'model_errors': [],
            }
            case['gates'] = {**(case.get('gates') or {}), 'draft': gate}
            case['round'] = 1
            case['status'] = 'final_passed'
            case['finals'] = {
                '1': {
                    'round': 1,
                    'pass': True,
                    'all_pass': True,
                    'can_revise': False,
                    'should_revise': False,
                    'items': [],
                    'fails': [],
                    'warns': [],
                    'parse_error': '',
                    'summary': '轻量成文：按已确认需求直接成稿，未执行 A5/A6/A8 审校',
                    'review_closures': [],
                    'review_closure_summary': {
                        'total': 0,
                        'closed': 0,
                        'false_positive': 0,
                        'open': 0,
                    },
                }
            }
            case['review_closures'] = {'1': []}
            self.cases.save(case)
            return {
                'text': text,
                'pass': True,
                'too_short': False,
                'reasons': [],
                'warns': [],
                'summary': '轻量成文：按已确认需求直接成稿',
            }
        gate = legacy_workflows.draft_gate(text, case.get('profile') or {}, unsupported)
        non_space = len(re.sub(r'\s', '', text))
        too_short = non_space < 200
        gate = dict(gate)
        gate['too_short'] = too_short
        if too_short:
            gate['pass'] = False
            gate['reasons'] = list(gate.get('reasons') or [])
            gate['reasons'].append(f'正文 {non_space} 字，少于 200 字硬门槛')
        case.setdefault('gates', {})['draft'] = gate
        draft_record = dict(case.get('draft') or {})
        draft_record['text'] = text
        from kb_core.writing import draft as legacy_draft

        sections = legacy_draft._parse_sections(text)
        _got, missing = legacy_workflows._section_hits(
            text, list((case.get('profile') or {}).get('sections') or [])
        )
        draft_record['sections'] = sections
        draft_record['missing_sections'] = missing
        draft_record['gate_failed'] = list(gate.get('reasons') or [])
        draft_record['gate_warns'] = list(gate.get('warns') or [])
        case['draft'] = draft_record
        case['status'] = 'draft_gated'
        self.cases.save(case)
        summary = _summary_from_checks(gate.get('checks') or [], '起草门禁：' + ('通过' if gate['pass'] else '未通过'))
        if gate.get('reasons'):
            summary += '\n未通过项：' + '；'.join(gate['reasons'])
        return {
            'text': text,
            'pass': bool(gate.get('pass')),
            'too_short': too_short,
            'reasons': gate.get('reasons') or [],
            'warns': gate.get('warns') or [],
            'summary': summary,
        }

    async def gate_review_case(self, payload: dict[str, Any]) -> dict[str, Any]:
        from kb_core.writing import workflows as legacy_workflows

        case = self.cases.get(str(payload.get('case_id') or ''))
        stage = 'initial' if str(payload.get('stage')) == 'initial' else 'detailed'
        round_no = 1 if _as_int(payload.get('round'), 1) <= 1 else 2
        task = canonical_task(payload.get('task') or case.get('task_type')) or 'write'
        raw = str(payload.get('text') or '')
        text = _clean_draft(str(payload.get('draft') or ''))
        if task != 'write':
            full_draft = _task_case_full_draft(case, task)
            if _task_draft_needs_case(text, full_draft):
                text = _clean_draft(full_draft)
        issues, parse_error = _issue_rows_checked(raw)
        for index, issue in enumerate(issues, 1):
            issue['id'] = f'{stage}-{round_no}-{index}'
        gate = legacy_workflows.review_gate(issues, [], text)
        checks = list(gate.get('checks') or [])
        missing: list[str] = []
        if task == 'write':
            _got, missing = legacy_workflows._section_hits(
                text, list((case.get('profile') or {}).get('sections') or [])
            )
            checks.append(
                {
                    'id': 'sections',
                    'name': '改稿保留全部章节',
                    'ok': not missing,
                    'blocking': True,
                    'note': ('缺：' + '、'.join(missing)) if missing else '',
                }
            )
        elif task == 'review':
            unanchored = [
                issue
                for issue in issues
                if not issue.get('loc') or not issue.get('problem') or not issue.get('fix')
            ]
            checks.append(
                {
                    'id': 'anchored',
                    'name': '审校意见有原文位置、问题与修改建议',
                    'ok': not unanchored,
                    'blocking': True,
                    'note': f'{len(unanchored)} 条意见缺少定位/问题/建议' if unanchored else '',
                }
            )
        high = [item for item in issues if item['severity'] in ('blocker', 'high')]
        if parse_error:
            checks.append(
                {'id': 'parse', 'name': '审查结果可解析', 'ok': False, 'blocking': True, 'note': parse_error}
            )
        if task == 'review':
            # 审校任务的产出就是问题清单：高风险问题必须保留，不能因为
            # “问题未修”而判审校失败；只校验意见本身可解析、有定位与建议。
            checks = [check for check in checks if check.get('id') in ('anchored', 'parse')]
        pass_value = not any(check.get('blocking') and not check.get('ok') for check in checks)
        result = {
            'stage': stage,
            'round': round_no,
            'pass': pass_value,
            'issues': issues,
            'high_count': len(high),
            'missing_sections': missing,
            'parse_error': parse_error,
            'checks': checks,
            'summary': '',
        }
        cases = case.setdefault('reviews', {}).setdefault(stage, {})
        cases[str(round_no)] = result
        if task != 'write' and text:
            record_stage_coverage(
                case,
                f'{task}.gate_review.round{round_no}.{stage}',
                coverage_entry(
                    len(text),
                    [[0, len(text)]],
                    segments=1,
                    mode='full',
                    source='case_draft',
                ),
            )
        case['round'] = round_no
        case['status'] = f'{stage}_reviewed'
        self.cases.save(case)
        lines = [
            f'{"通过" if pass_value else "未通过"}：{stage}（第 {round_no} 轮）',
            f'问题 {len(issues)} 条，其中高风险 {len(high)} 条',
        ]
        for index, issue in enumerate(issues, 1):
            lines.append(
                f'{index}. ({issue["id"]}) [{issue["severity"]}] '
                f'{issue["loc"] or "全文"}：{issue["problem"]}（建议：{issue["fix"]}）'
            )
        if parse_error:
            lines.append(f'解析错误：{parse_error}')
        if missing:
            lines.append('丢失章节：' + '、'.join(missing))
        result['summary'] = '\n'.join(lines)
        return result

    async def parallel_review_case(
        self,
        payload: dict[str, Any],
        *,
        runtime: Any = None,
        message: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """22B：并发运行 A5 结构审与 A6 事实审，两路互不读取对方结论。"""
        if runtime is None:
            raise ProductWritingError('并发双审缺少 Workflow 运行时')
        round_no = 1 if _as_int(payload.get('round'), 1) <= 1 else 2
        initial_input = str(payload.get('initial_input') or '')
        detailed_input = str(payload.get('detailed_input') or '')
        if not initial_input.strip() or not detailed_input.strip():
            raise ProductWritingError('并发双审缺少审稿输入')
        run_graph = getattr(runtime, 'writing_run_graph', None)
        raw_role_models = getattr(runtime, 'writing_role_models', None)
        role_models = (
            {
                str(key): str(value)
                for key, value in raw_role_models.items()
                if isinstance(key, str) and str(value)
            }
            if isinstance(raw_role_models, dict)
            else {}
        )
        graph: dict[str, Any] | None = None
        if isinstance(run_graph, dict) and len(_review_role_nodes(run_graph, round_no)) == 2:
            candidate = copy.deepcopy(run_graph)
            try:
                validate_writing_skeleton(candidate)
            except ProductWritingError:
                # 任务路径/快速通道图不满足主图固定骨架：结构仍取持久化主图，
                # 但 A5/A6 的角色模型使用本次运行解析结果（见下）。
                candidate = None
            graph = candidate
        if graph is None:
            _workflow_uuid, stored = await self._stored_workflow()
            graph = copy.deepcopy(stored.get('graph') or {})
            validate_writing_skeleton(graph)
        role_nodes = _review_role_nodes(graph, round_no)
        initial_node = role_nodes.get('initial')
        detailed_node = role_nodes.get('detailed')
        if not initial_node or not detailed_node:
            raise ProductWritingError(f'默认写作 Workflow 缺少第 {round_no} 轮结构审/事实审角色')
        resolved_models: dict[str, str] = {}
        for role_name, node in (('initial', initial_node), ('detailed', detailed_node)):
            expected = role_models.get(f'{round_no}:{role_name}') or ''
            if expected and _node_model_uuid(node) != expected:
                self._set_role_models({'nodes': [node]}, expected, override=True)
            actual = _node_model_uuid(node)
            if expected and actual != expected:
                raise ProductWritingError(
                    f'并发审校 {role_name} 角色模型不一致：预期 {expected}，实际 {actual or "空"}'
                )
            resolved_models[role_name] = expected or actual
        case_id = str(payload.get('case_id') or '')
        case_row = self.cases.get(case_id) if case_id else {}
        task_type = (
            canonical_task(case_row.get('task_type')) if isinstance(case_row, dict) else ''
        ) or ''
        task_draft = ''
        if isinstance(case_row, dict):
            if task_type == 'review':
                task_draft = str(case_row.get('original_draft') or '')
            elif task_type == 'revise':
                task_draft = str((case_row.get('draft') or {}).get('text') or '')
        long_task_draft = bool(task_draft) and len(task_draft) > LONG_DRAFT_THRESHOLD
        review_label = '待审校原稿' if task_type == 'review' else '待审修改稿'
        tool_roles = (
            (case_row.get('tool_snapshot') or {}).get('roles')
            if isinstance(case_row, dict)
            else {}
        )
        if not isinstance(tool_roles, dict):
            tool_roles = {}
        for role_name, node in (('initial', initial_node), ('detailed', detailed_node)):
            plan = tool_roles.get(role_name)
            agent = (node.get('config') or {}).get('agent')
            if not isinstance(agent, dict):
                continue
            if isinstance(plan, dict):
                node_tools = [str(item) for item in agent.get('allowed_tools') or [] if str(item)]
                for item in plan.get('plugin') or []:
                    if item not in node_tools:
                        node_tools.append(str(item))
                agent['allowed_tools'] = node_tools
            agent['_writing_audit'] = {
                'run_id': str((case_row.get('prep') or {}).get('prep_id') or '') if isinstance(case_row, dict) else '',
                'role': role_name,
                'role_stage': ROLE_STAGE.get(role_name, ''),
                'case_id': case_id,
                'conversation_id': str(case_row.get('conversation_id') or '') if isinstance(case_row, dict) else '',
            }
        from langbot.pkg.workflow import access

        used_models: dict[str, str] = {}

        async def notify(
            node: dict[str, Any],
            state: str,
            started: datetime,
            finished: datetime | None = None,
            error: str = '',
        ) -> None:
            listener = getattr(runtime, 'step_listener', None)
            if listener is None:
                return
            event = {
                'state': state,
                'node_id': node.get('id'),
                'node_type': 'agent',
                'node_name': node.get('name') or node.get('id'),
                'error': error,
                'started_at': started,
                'finished_at': finished,
            }
            if finished is not None:
                event['elapsed_ms'] = int(max(0.0, (finished - started).total_seconds()) * 1000)
            result = listener(event)
            if asyncio.iscoroutine(result):
                await result

        async def run_one(
            node: dict[str, Any], role: str, prompt: str, segment: int, total: int
        ) -> str:
            started = datetime.now(timezone.utc).replace(tzinfo=None)
            await notify(node, 'started', started)
            try:
                try:
                    timeout = int(
                        (node.get('config') or {}).get('timeout_seconds')
                        or os.environ.get('KB_WORKFLOW_AGENT_TIMEOUT_SECONDS')
                        or 1800
                    )
                except (TypeError, ValueError):
                    timeout = 1800
                timeout = max(1, min(7200, timeout))
                payload_agent = (node.get('config') or {}).get('agent') or {}
                payload_model = _agent_model_uuid(payload_agent)
                expected_model = resolved_models.get(role) or ''
                if expected_model and payload_model != expected_model:
                    raise ProductWritingError(
                        f'并发审校 {role} 模型断言失败：'
                        f'预期 {expected_model}，实际 payload {payload_model or "空"}'
                    )
                used_models[role] = payload_model
                step_id = f'parallel_review:{round_no}:{role}'
                if total > 1:
                    step_id = f'{step_id}:seg{segment}'
                result = await asyncio.wait_for(
                    access.invoke(
                        self.ap,
                        runtime,
                        'run_agent',
                        {
                            'agent': payload_agent,
                            'text': prompt,
                            'deliver': False,
                            'use_history': False,
                            'step_id': step_id,
                        },
                        message=message or {},
                    ),
                    timeout=timeout,
                )
                answer = str((result or {}).get('text') or '')
            except Exception as exc:  # noqa: BLE001 - 等两路收尾后再抛出
                finished = datetime.now(timezone.utc).replace(tzinfo=None)
                await notify(node, 'failed', started, finished, error=str(exc))
                raise
            finished = datetime.now(timezone.utc).replace(tzinfo=None)
            await notify(node, 'completed', started, finished)
            return answer

        async def run_review(
            node: dict[str, Any], role: str, text: str
        ) -> str:
            if not long_task_draft:
                return await run_one(node, role, text, 1, 1)
            try:
                prompts = review_chunk_prompts(text, task_draft, label=review_label)
            except Exception as exc:  # noqa: BLE001 - 构建分段失败必须阻断
                raise ProductWritingError(f'长原稿分段审校提示构建失败：{exc}') from exc
            answers: list[str] = []
            for item in prompts:
                answers.append(
                    await run_one(
                        node,
                        role,
                        str(item['prompt']),
                        int(item['index']),
                        len(prompts),
                    )
                )
            return merge_issue_answers(answers)

        results = await asyncio.gather(
            run_review(initial_node, 'initial', initial_input),
            run_review(detailed_node, 'detailed', detailed_input),
            return_exceptions=True,
        )
        failures = [item for item in results if isinstance(item, BaseException)]
        if failures:
            error = failures[0]
            raise ProductWritingError(f'并发双审失败：{error}') from error
        initial_answer = str(results[0])
        detailed_answer = str(results[1])
        review_models = {
            'initial': used_models.get('initial') or resolved_models.get('initial') or '',
            'detailed': used_models.get('detailed') or resolved_models.get('detailed') or '',
        }
        coverage: dict[str, Any] = {}
        if case_id and task_type in ('review', 'revise') and task_draft:
            if long_task_draft:
                spans = split_spans(task_draft)
                base_coverage = coverage_entry(
                    len(task_draft),
                    [(span['start'], span['end']) for span in spans],
                    source='original_draft' if task_type == 'review' else 'draft',
                    mode='chunked',
                )
            else:
                base_coverage = coverage_entry(
                    len(task_draft),
                    [[0, len(task_draft)]],
                    source='original_draft' if task_type == 'review' else 'draft',
                    mode='full',
                )
            for role_name in ('initial', 'detailed'):
                entry = dict(base_coverage)
                entry['role'] = role_name
                entry['round'] = round_no
                coverage[role_name] = entry
        if case_id:
            case = self.cases.get(case_id)
            record = case.setdefault('parallel_reviews', {}).setdefault(str(round_no), {})
            record.update({
                'initial_chars': len(initial_answer),
                'detailed_chars': len(detailed_answer),
                'saved_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'models': dict(review_models),
            })
            if coverage:
                record['coverage'] = coverage
                for role_name, entry in coverage.items():
                    record_stage_coverage(
                        case,
                        f'parallel_review.round{round_no}.{role_name}',
                        entry,
                    )
            self.cases.save(case)
        summary = (
            f'并发双审完成（第 {round_no} 轮）：'
            f'结构审 {len(initial_answer)} 字，事实审 {len(detailed_answer)} 字'
        )
        if long_task_draft:
            summary += f'（分段 {len(split_spans(task_draft))} 段，覆盖全文 {len(task_draft)} 字）'
        return {
            'initial': initial_answer,
            'detailed': detailed_answer,
            'models': dict(review_models),
            'summary': summary,
            'coverage': coverage or None,
        }

    async def capture_task_draft(self, payload: dict[str, Any]) -> dict[str, Any]:
        """T3-3：A4 执行修改后先接收全文，再交给 A5/A6 审校。"""

        case = self.cases.get(str(payload.get('case_id') or ''))
        text = _clean_draft(str(payload.get('text') or ''))
        if not text.strip():
            raise ProductWritingError('修改执行没有返回正文')
        draft = dict(case.get('draft') or {})
        draft['text'] = text
        case['draft'] = draft
        case.setdefault('task_versions', []).append(
            {
                'stage': 'A4',
                'text': text,
                'chars': len(re.sub(r'\s', '', text)),
                'at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            }
        )
        case['status'] = 'task_drafted'
        self.cases.save(case)
        chars = len(re.sub(r'\s', '', text))
        return {
            'text': text,
            'text_preview': preview_for_prompt(text),
            'text_chars': len(text),
            'chars': chars,
            'summary': f'已接收修改稿：{chars} 字',
        }

    async def collect_revision(self, payload: dict[str, Any]) -> dict[str, Any]:
        from kb_core.writing import workflows as legacy_workflows

        case = self.cases.get(str(payload.get('case_id') or ''))
        raw = str(payload.get('text') or '')
        data = _parse_json_object(raw)
        error = ''
        revised = ''
        changes: list[dict[str, Any]] = []
        if data is None:
            error = '修订结果不是有效 JSON'
        else:
            revised = _clean_draft(str(data.get('revised') or ''))
            for item in data.get('changes') or []:
                if isinstance(item, dict):
                    before_full = str(item.get('before') or '')
                    after_full = str(item.get('after') or '')
                    if re.sub(r'\s+', '', before_full) == re.sub(
                        r'\s+', '', after_full
                    ):
                        # S-503：改前=改后只是模型复述现状，不进入对照，避免 A8 误报。
                        continue
                    before_core = _change_without_trailing_note(before_full)
                    after_core = _change_without_trailing_note(after_full)
                    if (
                        before_core
                        and after_core
                        and re.sub(r'\s+', '', before_core)
                        == re.sub(r'\s+', '', after_core)
                    ):
                        # 改后只多了“标题未改/未补文号”等括注，仍属未变化项。
                        continue
                    changes.append(
                        {
                            'before': before_full[:160],
                            'after': after_full[:160],
                            'why': str(item.get('why') or '')[:120],
                        }
                    )
        current = str((case.get('draft') or {}).get('text') or '')
        original = str(case.get('original_draft') or '')
        task = canonical_task(payload.get('task') or case.get('task_type')) or 'write'
        revision_round = 1 if _as_int(payload.get('round'), 1) <= 1 else 2
        prior_round = str(revision_round)
        applied = bool(revised) and not error
        fallback = ''
        if applied:
            min_length = max(120, int(len(current) * 0.4)) if task == 'write' else max(1, int(len(current) * 0.4))
            if len(revised) < min_length:
                applied = False
                fallback = '修订稿比当前稿短太多，已回退到当前稿'
            elif task == 'write':
                _got, missing = legacy_workflows._section_hits(
                    revised, list((case.get('profile') or {}).get('sections') or [])
                )
                if missing:
                    applied = False
                    fallback = '修订稿丢失章节（' + '、'.join(missing) + '），已回退到当前稿'
            elif task == 'polish':
                if _structure_headings(revised) != _structure_headings(original):
                    applied = False
                    fallback = '润色稿改动了章节结构，已回退到原稿'
        if not applied:
            revised = current
        # A7 本次真实列出的改动（改稿前→改稿后）；任务对照可能被原稿净差异
        # 覆盖，但逐条闭环必须核对 A7 针对本轮问题的实际改动。
        raw_changes = [dict(item) for item in changes]
        if task != 'write' and applied:
            changes = _net_revision_changes(
                original, revised, changes
            )
        if task in ('review', 'revise', 'polish'):
            # W-14 / S-516：长度/结构/差异校验都基于全文 original_draft 与 revised，
            # 回退目标 current 也是全文；这里记录所用全文范围，不用预览。
            revision_chars = len(revised)
            original_chars = len(original)
            record_stage_coverage(
                case,
                f'{task}.collect.round{revision_round}',
                coverage_entry(
                    revision_chars,
                    [[0, revision_chars]] if revision_chars else [],
                    segments=1,
                    mode='full_compare',
                    source='original_draft+draft',
                    original_total_chars=original_chars,
                    original_ranges=[[0, original_chars]] if original_chars else [],
                    original_covered_chars=original_chars,
                    original_truncated=False,
                    applied=applied,
                    structure_checked=task == 'polish',
                    structure_ranges=(
                        [[0, original_chars]]
                        if task == 'polish' and original_chars
                        else []
                    ),
                    numbers_checked=False,
                    changes_returned=len(changes),
                    changes_capped=len(changes) >= 40,
                ),
            )
        record = {
            'text': revised,
            'changes': changes,
            'raw_changes': raw_changes,
            'applied': applied,
            'error': error or fallback,
            # W-13/S-518：保留改稿前全文，供 A8 门禁核对 A7 的改动确已发生。
            'base_text': current,
        }
        case.setdefault('revisions', {})[prior_round] = record
        case['round'] = revision_round
        case['status'] = 'revised' if applied else 'revision_failed'
        draft_record = dict(case.get('draft') or {})
        draft_record['text'] = revised
        # 修订稿会由第二轮 selfcheck/gate_draft 重新计算；先清掉第一轮的
        # 门禁结论，避免把已补齐的旧缺陷带进待确认清单。
        draft_record['gate_failed'] = []
        draft_record['gate_warns'] = []
        draft_record['missing_sections'] = []
        from kb_core.writing import draft as legacy_draft

        draft_record['sections'] = legacy_draft._parse_sections(revised)
        case['draft'] = draft_record
        self.cases.save(case)
        summary = '修订已应用' if applied else f'修订未应用：{error or fallback}'
        if changes:
            summary += f'；改动 {len(changes)} 处'
        changes_text = '\n'.join(
            f'- 改前：{item.get("before") or ""} → 改后：{item.get("after") or ""}'
            f'（{item.get("why") or ""}）'
            for item in changes
        ) or '（模型未列出逐条改动，以下按文本差异核对）'
        return {
            'text': revised,
            'text_preview': preview_for_prompt(revised),
            'text_chars': len(revised),
            'changes': changes,
            'applied': applied,
            'summary': summary,
            'changes_text': changes_text,
        }

    @staticmethod
    def _task_title(case: dict[str, Any], task: str) -> str:
        plan = (case.get('prep') or {}).get('plan') or {}
        title = str(plan.get('title') or '').strip()
        if title:
            return title[:80]
        if task == 'review':
            return '审校意见'
        return '修改稿' if task == 'revise' else '润色稿'

    @staticmethod
    def _task_issue_section(case: dict[str, Any], stage: str, label: str) -> list[str]:
        record = ((case.get('reviews') or {}).get(stage) or {}).get('1') or {}
        lines = [f'## {label}', '']
        if record.get('parse_error'):
            lines.append(f'- 意见解析失败：{record.get("parse_error")}')
        issues = record.get('issues') or []
        if not issues:
            lines.append('- 未发现需要列出的问题。')
        for index, issue in enumerate(issues, 1):
            lines.append(
                f'{index}. [{issue.get("severity") or "中"}] '
                f'{issue.get("loc") or "全文"}：{issue.get("problem") or ""}'
                f'（建议：{issue.get("fix") or "无"}）'
            )
        lines.append('')
        return lines

    @staticmethod
    def _task_final_section(case: dict[str, Any], task: str = '') -> list[str]:
        final = ((case.get('finals') or {}).get('1') or {})
        review = task == 'review'
        lines = [
            '## A8 终审（签意见完整性）' if review else '## A8 终审',
            '',
            (
                f'- 审校意见完整性：{"通过" if final.get("all_pass") else "未通过"}'
                if review
                else f'- 结论：{"通过" if final.get("all_pass") else "未通过"}'
            ),
        ]
        for index, item in enumerate(final.get('items') or [], 1):
            lines.append(
                f'- {index}. {item.get("name") or ""}：{item.get("verdict") or ""}'
                f'（{item.get("note") or "无说明"}）'
            )
        if final.get('parse_error'):
            lines.append(f'- 终审解析错误：{final.get("parse_error")}')
        lines.append('')
        return lines

    def _task_run_dir(self, case: dict[str, Any], name: str) -> Path:
        out_dir = Path(self.cases.root).parent / 'runs' / str(case.get('case_id') or '') / name
        out_dir.mkdir(parents=True, exist_ok=True)
        return out_dir

    async def _pack_task_review(self, case: dict[str, Any]) -> dict[str, Any]:
        task_text = str(case.get('task_text') or '')
        original = str(case.get('original_draft') or '')
        final = ((case.get('finals') or {}).get('1') or {})
        out_dir = self._task_run_dir(case, 'review')
        path = out_dir / '审校意见.md'
        original_chars = len(re.sub(r'\s', '', original))
        lines = [
            '# 审校意见',
            '',
            f'- 任务：{task_text}',
            f'- 原稿字数：{original_chars} 字',
            '- 说明：本意见只针对原稿，不改动原稿正文，也不作为定稿交付。',
            '',
        ]
        lines.extend(_task_coverage_lines(case, 'review'))
        if _task_coverage_lines(case, 'review'):
            lines.append('')
        lines.extend(self._task_issue_section(case, 'initial', 'A5 结构审'))
        lines.extend(self._task_issue_section(case, 'detailed', 'A6 事实审'))
        lines.extend(self._task_final_section(case, 'review'))
        path.write_text('\n'.join(lines).rstrip() + '\n', encoding='utf-8')
        deliverables = {'review_md': self._register_file(str(path), case)}
        summary = (
            '已生成《审校意见》：只列问题、位置与建议，没有改动原稿；'
            f'A8 {"已签字认定意见完整" if final.get("all_pass") else "判定意见不完整"}。'
        )
        case['status'] = 'delivered'
        case['deliverables'] = deliverables
        self.cases.save(case)
        return {
            'summary': summary,
            'deliverables': deliverables,
            'title': '审校意见',
            'run_id': case.get('case_id') or '',
        }

    async def _pack_task_changed(self, case: dict[str, Any], task: str) -> dict[str, Any]:
        from kb_core.tools.doc_write import doc_write
        from kb_core.writing import draft as legacy_draft
        from kb_core.writing import pack as legacy_pack

        original = str(case.get('original_draft') or '')
        final_text = _clean_draft(str((case.get('draft') or {}).get('text') or ''))
        title = self._task_title(case, task)
        task_display = split_pasted_draft(case.get('task_text') or '')[0] or str(
            case.get('task_text') or ''
        )
        out_dir = self._task_run_dir(case, 'revise' if task == 'revise' else 'polish')
        sections = legacy_draft._parse_sections(final_text)
        if not sections:
            sections = [{'heading': '', 'paragraphs': [final_text or '（无内容）']}]
        style = str(
            (case.get('profile') or {}).get('doc_style')
            or (case.get('spec') or {}).get('doc_style')
            or 'default'
        )
        filename = f'{case.get("case_id") or "task"}_{"修改稿" if task == "revise" else "润色稿"}.docx'
        try:
            written = doc_write(
                title=title,
                sections=sections,
                style=style,
                toc=False,
                cover=False,
                filename=filename,
            )
            docx_path = legacy_pack._output_path(str(written), '.docx')
            if docx_path:
                # doc_write 的默认落盘目录是全应用共享的“输出文件”，不归本次
                # 运行；移到本次任务目录，避免测试/未通过稿污染共享输出。
                docx_path = legacy_pack._into(
                    docx_path,
                    str(out_dir),
                    f'{case.get("case_id") or "task"}_{"修改稿" if task == "revise" else "润色稿"}',
                )
        except Exception as exc:  # noqa: BLE001 - 任务结果不能因排版失败丢失
            logger.warning('任务稿 docx 生成失败，退回 Markdown：%s', exc)
            docx_path = ''
        if not docx_path or not Path(docx_path).is_file():
            fallback = out_dir / ('修改稿.md' if task == 'revise' else '润色稿.md')
            fallback.write_text(f'# {title}\n\n{final_text}\n', encoding='utf-8')
            docx_path = str(fallback)

        diff_lines = list(
            difflib.unified_diff(
                original.splitlines(),
                final_text.splitlines(),
                fromfile='原稿',
                tofile='修改稿' if task == 'revise' else '润色稿',
                lineterm='',
            )
        )
        changes: list[str] = []
        for round_key in sorted((case.get('revisions') or {}).keys()):
            record = (case.get('revisions') or {}).get(round_key) or {}
            for change in record.get('changes') or []:
                changes.append(
                    f'- 改前：{change.get("before") or ""} → 改后：{change.get("after") or ""}'
                    f'（{change.get("why") or ""}）'
                )
        diff_path = out_dir / ('修改对照.md' if task == 'revise' else '润色对照.md')
        original_chars = len(re.sub(r'\s', '', original))
        final_chars = len(re.sub(r'\s', '', final_text))
        diff_body = [
            f'# {"修改对照" if task == "revise" else "润色对照"}',
            '',
            f'- 任务：{task_display}',
            f'- 原文：{original_chars} 字；新稿：{final_chars} 字',
            '',
            '## 改动清单',
            '',
        ]
        diff_body.extend(changes or ['- 模型未列出逐条改动，以下用逐行差异兜底。'])
        coverage_lines = _task_coverage_lines(case, task)
        if coverage_lines:
            diff_body.extend(['', '## 覆盖范围', '', *coverage_lines])
        diff_body.extend(['', '## 逐行差异', '', '```diff'])
        if len(diff_lines) > 400:
            diff_body.append(
                f'（逐行差异仅展示前 400 行，共 {len(diff_lines)} 行；'
                '完整原稿与新稿见本节交付文件）'
            )
        diff_body.extend(diff_lines[:400] or ['（原文与新稿没有逐行差异）'])
        diff_body.extend(['```', ''])
        diff_path.write_text('\n'.join(diff_body).rstrip() + '\n', encoding='utf-8')

        original_path = out_dir / '原稿.md'
        original_path.write_text(f'# 原稿\n\n{original}\n', encoding='utf-8')
        history_path = out_dir / '修订历史.md'
        history_lines = [
            f'# {"修改历史" if task == "revise" else "润色历史"}',
            '',
            f'- 任务：{task_display}',
            f'- 角色子集：{"、".join(case.get("task_roles") or [])}',
            '',
        ]
        history_lines.extend(_task_coverage_lines(case, task))
        if _task_coverage_lines(case, task):
            history_lines.append('')
        history_lines.extend(self._task_issue_section(case, 'initial', 'A5 结构审'))
        history_lines.extend(self._task_issue_section(case, 'detailed', 'A6 事实审'))
        history_lines.extend(self._task_final_section(case, task))
        history_path.write_text('\n'.join(history_lines).rstrip() + '\n', encoding='utf-8')

        doc_is_word = str(docx_path).lower().endswith('.docx')
        if task == 'revise':
            doc_key = 'revised_docx' if doc_is_word else 'revised_docx_fallback_md'
        else:
            doc_key = 'polished_docx' if doc_is_word else 'polished_docx_fallback_md'
        deliverables = {
            doc_key: self._register_file(docx_path, case),
            'diff_md': self._register_file(str(diff_path), case),
            'original_md': self._register_file(str(original_path), case),
            'task_history_md': self._register_file(str(history_path), case),
        }
        label = '修改' if task == 'revise' else '润色'
        summary = (
            f'{label}任务已完成：已保留原稿、{label}稿与改动对照；'
            'A8 复签已通过。'
        )
        fallback_warnings = _deliverable_fallback_warnings(deliverables)
        if fallback_warnings:
            summary += '\n注意（格式回退）：' + '；'.join(fallback_warnings)
        case['format_fallback_warnings'] = fallback_warnings
        case['status'] = 'delivered'
        case['deliverables'] = deliverables
        self.cases.save(case)
        return {
            'summary': summary,
            'deliverables': deliverables,
            'title': title,
            'run_id': case.get('case_id') or '',
        }

    async def _pack_task_fail(self, case: dict[str, Any], task: str) -> dict[str, Any]:
        out_dir = self._task_run_dir(case, 'task_not_passed')
        final = ((case.get('finals') or {}).get('1') or {})
        text = _clean_draft(str((case.get('draft') or {}).get('text') or ''))
        original = str(case.get('original_draft') or '')
        lines = [
            '# 任务未通过说明',
            '',
            f'- 任务：{TASK_LABELS.get(task, task)}',
            f'- 说明：{TASK_LABELS.get(task, task)}结果未通过 A8 终审，本包不是最终交付，'
            '不得作为定稿或审校结论使用。',
            '',
        ]
        for item in final.get('items') or []:
            if str(item.get('verdict')) == 'fail':
                lines.append(f'- {item.get("name") or ""}：{item.get("note") or ""}')
        if not any(str(item.get('verdict')) == 'fail' for item in final.get('items') or []):
            lines.append('- 终审判定未通过，详见任务记录。')
        notice = out_dir / '任务未通过说明.md'
        notice.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        draft_path = out_dir / '当前稿.md'
        draft_path.write_text(
            '# 当前稿（未通过）\n\n> 未通过 A8 终审，不得作为最终结果。\n\n'
            + (text or original or '（无正文）')
            + '\n',
            encoding='utf-8',
        )
        deliverables = {
            'task_notice_md': self._register_file(str(notice), case),
            'draft_md': self._register_file(str(draft_path), case),
        }
        case['status'] = 'not_passed'
        case['deliverables'] = deliverables
        self.cases.save(case)
        return {
            'summary': (
                f'{TASK_LABELS.get(task, task)}结果未通过 A8 终审，'
                '已输出未通过说明与当前稿；未通过结果不是最终交付。'
            ),
            'deliverables': deliverables,
            'failed': True,
            'run_id': case.get('case_id') or '',
        }

    async def pack_task_case(
        self, payload: dict[str, Any], *, success: bool | None = None
    ) -> dict[str, Any]:
        case = self.cases.get(str(payload.get('case_id') or ''))
        task = canonical_task(payload.get('task') or case.get('task_type')) or 'write'
        if task == 'write':
            raise ProductWritingError('write 仍走 A1–A8 主流程，不能使用任务交付包')
        if success is None:
            success = bool(payload.get('success'))
        if success:
            final = ((case.get('finals') or {}).get('1') or {})
            if not final.get('all_pass'):
                raise ProductWritingError('终审未通过，不能生成任务交付物')
            if not _final_closure_verified(case, final, 1, task, ''):
                raise ProductWritingError('A5/A6 高风险问题未闭环，不能生成任务交付物')
            if task == 'review':
                return await self._pack_task_review(case)
            return await self._pack_task_changed(case, task)
        return await self._pack_task_fail(case, task)

    async def gate_final_case(self, payload: dict[str, Any]) -> dict[str, Any]:
        from kb_core.writing import agents as legacy_agents
        from kb_core.writing import workflows as legacy_workflows

        case = self.cases.get(str(payload.get('case_id') or ''))
        round_no = 1 if _as_int(payload.get('round'), 1) <= 1 else 2
        task = canonical_task(payload.get('task') or case.get('task_type')) or 'write'
        legacy_ignore_reviews = bool(payload.get('ignore_reviews'))
        text = _clean_draft(str(payload.get('draft') or ''))
        if task != 'write':
            full_draft = _task_case_full_draft(case, task)
            if _task_draft_needs_case(text, full_draft):
                text = _clean_draft(full_draft)
        model_items, model_verdict, parse_error = _final_rows(str(payload.get('items') or ''))
        deterministic = (
            legacy_agents._det_items(text, case.get('profile') or {}, case.get('audit') or {})
            if task == 'write'
            else _task_final_guard_items(case, text, task, round_no)
        )
        profile_id = str(
            case.get('profile_id') or (case.get('profile') or {}).get('id') or ''
        )
        fast = task == 'write' and is_fast_profile(profile_id)
        if fast:
            leaked = [
                term for term in ('LangBot', '朗布特')
                if term.lower() in text.lower()
            ]
            deterministic.append(
                {
                    'id': 'det-public-brand',
                    'name': '对外稿不出现上游产品名',
                    'verdict': 'fail' if leaked else 'pass',
                    'note': ('出现：' + '、'.join(leaked)) if leaked else '',
                }
            )
        non_space = len(re.sub(r'\s', '', text))
        if task == 'write' and non_space < 200:
            deterministic.append(
                {
                    'id': 'det-too-short',
                    'name': '正文不少于 200 字',
                    'verdict': 'fail',
                    'note': f'实际 {non_space} 字',
                }
            )
        closure_items, closure_ledger, closure_meta = _review_closure_items(
            case,
            text,
            round_no,
            task,
            str(payload.get('items') or ''),
            fast=fast,
        )
        items = [*deterministic, *closure_items, *model_items]
        if parse_error:
            items.append(
                {'id': 'final-parse', 'name': '终审结果可解析', 'verdict': 'fail', 'note': parse_error}
            )
        gate = legacy_workflows.final_gate(items)
        reviews = case.get('reviews') or {}
        initial = ((reviews.get('initial') or {}).get(str(round_no)) or {})
        detailed = ((reviews.get('detailed') or {}).get(str(round_no)) or {})
        # W-13/S-518：A5/A6 的 blocker/high 问题必须逐条闭环；旧字段
        # ignore_reviews=True 不再能跳过该判定（兼容读取旧 payload，但不生效）。
        closure_pass = not any(
            str(item.get('status')) == 'open' for item in closure_ledger
        )
        all_pass = bool(gate.get('pass')) and closure_pass
        max_rounds = min(MAX_ROUNDS, max(1, int((case.get('profile') or {}).get('max_rounds') or MAX_ROUNDS)))
        can_revise = task == 'write' and round_no == 1 and max_rounds >= 2
        result = {
            'round': round_no,
            'pass': bool(gate.get('pass')),
            'all_pass': all_pass,
            'can_revise': can_revise,
            'should_revise': (not all_pass) and can_revise,
            'items': items,
            'model_verdict': model_verdict,
            'fails': gate.get('fails') or [],
            'warns': gate.get('warns') or [],
            'parse_error': parse_error,
            'review_closures': closure_ledger,
            'review_closure_summary': closure_meta,
            'legacy_ignore_reviews_ignored': legacy_ignore_reviews,
            'summary': '',
        }
        if task != 'write':
            original = str(case.get('original_draft') or '')
            record_stage_coverage(
                case,
                f'{task}.final_checks.round{round_no}',
                coverage_entry(
                    len(text),
                    [[0, len(text)]] if text else [],
                    segments=1,
                    mode='full_compare',
                    source='original_draft+draft',
                    original_total_chars=len(original),
                    original_ranges=[[0, len(original)]] if original else [],
                    original_covered_chars=len(original),
                    original_truncated=False,
                    structure_checked=task == 'polish',
                    structure_ranges=(
                        [[0, len(original)]]
                        if task == 'polish' and original
                        else []
                    ),
                    numbers_checked=task == 'polish',
                    numbers_ranges=(
                        [[0, len(original)], [0, len(text)]]
                        if task == 'polish'
                        else []
                    ),
                    diff_ranges=(
                        [[0, len(original)], [0, len(text)]]
                        if task == 'revise'
                        else []
                    ),
                ),
            )
        cases = case.setdefault('finals', {})
        cases[str(round_no)] = result
        if closure_ledger or task in ('write', 'revise'):
            case.setdefault('review_closures', {})[str(round_no)] = closure_ledger
        case['round'] = round_no
        case['status'] = 'final_passed' if all_pass else 'final_failed'
        self.cases.save(case)
        lines = [f'终审：{"通过" if gate.get("pass") else "未通过"}（第 {round_no} 轮）']
        if task in ('write', 'revise', 'review'):
            lines.append(
                f'初审门禁：{"通过" if initial.get("pass") else "未通过"}；'
                f'详审门禁：{"通过" if detailed.get("pass") else "未通过"}'
            )
        if closure_items:
            lines.append(
                f'A5/A6 高强度问题闭环：{"通过" if closure_pass else "未通过"}'
                f'（待闭环 {closure_meta.get("open", 0)} 条，'
                f'已闭环 {closure_meta.get("closed", 0)} 条，'
                f'误报放行 {closure_meta.get("false_positive", 0)} 条）'
            )
            for entry in closure_ledger:
                status = str(entry.get('status') or '')
                if status == 'open':
                    lines.append(
                        f'- 未闭环 {entry.get("issue_id")} [{entry.get("severity")}] '
                        f'{entry.get("loc") or "全文"}：{entry.get("problem")}'
                    )
                elif status == 'false_positive':
                    lines.append(
                        f'- 误报放行 {entry.get("issue_id")}：{entry.get("reason")}'
                        f'（证据：{entry.get("evidence")}；确认：{entry.get("confirmed_by")}）'
                    )
                else:
                    lines.append(
                        f'- 已闭环 {entry.get("issue_id")}：{entry.get("evidence")}'
                    )
        for index, item in enumerate(items, 1):
            lines.append(f'{index}. {item.get("name")}：{item.get("verdict")}（{item.get("note") or "无说明"}）')
        if parse_error:
            lines.append(f'解析错误：{parse_error}')
        result['summary'] = '\n'.join(lines)
        return result

    async def pack_case(self, payload: dict[str, Any], success: bool | None = None) -> dict[str, Any]:
        from kb_core.writing import pack as legacy_pack

        if success is None:
            success = bool(payload.get('success'))
        case = self.cases.get(str(payload.get('case_id') or ''))
        if success:
            round_no = _as_int(case.get('round'), 1) or 1
            latest = ((case.get('finals') or {}).get(str(round_no)) or {})
            if not latest.get('all_pass'):
                raise ProductWritingError('终审未通过，不能打包为定稿')
            profile_id = str(
                case.get('profile_id') or (case.get('profile') or {}).get('id') or ''
            )
            if not _final_closure_verified(case, latest, round_no, 'write', profile_id):
                raise ProductWritingError('A5/A6 高风险问题未闭环，不能打包为定稿')
            return await self._pack_pass(case, legacy_pack)
        return await self._pack_fail(case, legacy_pack)

    def _register_file(self, path: str, case: dict[str, Any]) -> dict[str, Any]:
        if not path or not Path(path).is_file():
            raise ProductWritingError(f'交付文件不存在：{path}')
        record = self.file_service().put_path(
            path,
            conversation_id=case.get('conversation_id') or None,
            role='output',
            persist=True,
        )
        suffix = Path(path).suffix.lstrip('.').lower()
        return {
            'path': str(Path(path).resolve()),
            'name': record.get('name') or Path(path).name,
            'kind': suffix,
            'artifact_id': record.get('artifact_id') or record.get('id') or '',
            'size': record.get('size'),
            'sha256': record.get('sha256'),
        }

    async def _pack_pass(self, case: dict[str, Any], legacy_pack) -> dict[str, Any]:
        text = str((case.get('draft') or {}).get('text') or '')
        route_result = dict(case.get('route') or {})
        route_result['materials'] = case.get('materials') or []
        draft_res = dict(case.get('draft') or {})
        draft_res.setdefault('unsupported', [])
        audit_result = case.get('audit') or {}
        revisions = case.get('revisions') or {}
        revise_res = revisions.get('2') or revisions.get('1') or {}
        final_res = ((case.get('finals') or {}).get(str(case.get('round') or 1)) or {})
        record = legacy_pack.pack(
            case['case_id'],
            case.get('spec') or {},
            route_result,
            draft_res,
            audit_result,
            {
                'text': text,
                'changes': revise_res.get('changes') or [],
                'skipped': revise_res.get('skipped') or [],
            },
            run_root=str(self.cases.root.parent / 'runs'),
            prep=case.get('prep') or {},
            final_res=final_res,
        )
        outputs = record.get('outputs') or {}
        history_md = Path(str(outputs.get('dir') or '')) / '修订历史.md'
        history_lines = [
            '# 修订历史',
            '',
            f'- 任务：{case.get("task_text") or ""}',
            f'- 文种：{(case.get("profile") or {}).get("doc") or ""}',
            f'- 最终轮次：第 {case.get("round") or 1} 轮',
            '',
        ]
        for round_key in sorted((case.get('draft_history') or {}).keys(), key=lambda value: int(value)):
            item = (case.get('draft_history') or {}).get(round_key) or {}
            history_lines.extend([f'## 第 {round_key} 轮正文', '', str(item.get('text') or ''), ''])
        revisions = case.get('revisions') or {}
        for round_key in sorted(revisions.keys(), key=lambda value: int(value)):
            revision = revisions.get(round_key) or {}
            history_lines.extend([f'## 第 {round_key} 轮修订记录', ''])
            if revision.get('changes'):
                for change in revision.get('changes') or []:
                    history_lines.append(
                        f'- 改前：{change.get("before") or ""} → 改后：{change.get("after") or ""}'
                        f'（{change.get("why") or ""}）'
                    )
            else:
                history_lines.append('- 本轮没有可列出的逐条改动。')
            history_lines.append('')
        final = ((case.get('finals') or {}).get(str(case.get('round') or 1)) or {})
        closure_rows = final.get('review_closures') or []
        if closure_rows:
            history_lines.extend(['## A5/A6 高强度问题闭环记录', ''])
            for entry in closure_rows:
                status = str(entry.get('status') or '')
                prefix = f'- [{status}] {entry.get("issue_id")} [{entry.get("severity")}] '
                if status == 'false_positive':
                    history_lines.append(
                        prefix
                        + f'误报放行：{entry.get("reason")}（证据：{entry.get("evidence")}；'
                        f'确认：{entry.get("confirmed_by")}）'
                    )
                elif status == 'closed':
                    history_lines.append(prefix + f'已闭环：{entry.get("evidence")}')
                else:
                    history_lines.append(
                        prefix + f'{entry.get("loc") or "全文"}：{entry.get("problem")}'
                    )
            history_lines.append('')
        history_md.write_text('\n'.join(history_lines).rstrip() + '\n', encoding='utf-8')
        record.setdefault('outputs', {})['history_md'] = str(history_md)
        run_json = str(record.get('run_json') or '')
        if run_json:
            Path(run_json).write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding='utf-8')
        deliverables = {}
        for key in ('docx', 'docx_fallback_md'):
            if outputs.get(key):
                deliverables[key] = self._register_file(str(outputs[key]), case)
        for key in ('audit_xlsx', 'audit_xlsx_fallback_csv'):
            if outputs.get(key):
                deliverables[key] = self._register_file(str(outputs[key]), case)
        deliverables.update({
            'pending_md': self._register_file(str(outputs.get('pending_md') or ''), case),
            'materials_md': self._register_file(str(outputs.get('materials_md') or ''), case),
            'history_md': self._register_file(str(history_md), case),
        })
        title = record.get('title') or case.get('task_text') or '文稿'
        summary = _pack_summary(
            title,
            fast=is_fast_profile(
                str(case.get('profile_id') or (case.get('profile') or {}).get('id') or '')
            ),
        )
        if bool(case.get('quick')):
            # S-723：轻量通道没有走初审/详审/终审，摘要不能谎称已通过。
            summary = (
                f'《{title}》已按你的要求直接成文并交付；'
                '附定稿、合规差异核查表、待人工确认清单、本次素材索引和修订历史。'
            )
        fallback_warnings = _deliverable_fallback_warnings(deliverables)
        if not fallback_warnings:
            fallback_warnings = [str(item) for item in (record.get('fallback_warnings') or [])]
        if fallback_warnings:
            summary += '\n注意（格式回退）：' + '；'.join(fallback_warnings)
        case['format_fallback_warnings'] = fallback_warnings
        format_audit = record.get('format_audit')
        format_blocked = isinstance(format_audit, dict) and format_audit.get('pass') is False
        if format_blocked:
            issues = '；'.join(str(item) for item in (format_audit.get('issues') or [])[:8])
            summary = (
                '不可交付：公文版式自动校验未通过'
                + (f'（{issues}）' if issues else '')
                + '。当前文件仅供核对，不是定稿。'
            )
            if fallback_warnings:
                summary += '\n注意（格式回退）：' + '；'.join(fallback_warnings)
        case['format_audit'] = format_audit
        case['delivery_blocked'] = format_blocked
        if format_blocked:
            case['status'] = 'not_passed'
            case['failure_stage'] = 'format'
        else:
            case['status'] = 'delivered'
        case['deliverables'] = deliverables
        case['pack_record'] = record
        self.cases.save(case)
        return {'summary': summary, 'deliverables': deliverables, 'title': title, 'run_id': case['case_id']}

    async def _pack_fail(self, case: dict[str, Any], legacy_pack) -> dict[str, Any]:
        out_dir = Path(legacy_pack.OUT_ROOT) / case['case_id'] / 'not_passed'
        out_dir.mkdir(parents=True, exist_ok=True)
        round_no = case.get('round') or 1
        final = ((case.get('finals') or {}).get(str(round_no)) or {})
        initial = ((case.get('reviews') or {}).get('initial') or {}).get(str(round_no)) or {}
        detailed = ((case.get('reviews') or {}).get('detailed') or {}).get(str(round_no)) or {}
        draft_gate = (case.get('gates') or {}).get('draft') or {}
        review_issues: list[str] = []
        for stage in ('initial', 'detailed'):
            record = ((case.get('reviews') or {}).get(stage) or {}).get(str(round_no)) or {}
            for issue in record.get('issues') or []:
                review_issues.append(
                    f'- [{issue.get("severity")}] {issue.get("loc") or "全文"}：'
                    f'{issue.get("problem")}（建议：{issue.get("fix")}）'
                )
        text = str((case.get('draft') or {}).get('text') or '')
        too_short = len(re.sub(r'\s', '', text)) < 200
        if not final:
            if too_short or draft_gate.get('too_short') or draft_gate.get('pass') is False:
                failure_stage = 'draft'
                stage_label = '起草门禁（正文不足 200 字硬拦）' if too_short else '起草门禁'
            else:
                failure_stage = 'flow'
                stage_label = '流程门禁'
        elif final.get('all_pass'):
            failure_stage = 'review'
            stage_label = '初审/详审门禁'
        elif not final.get('pass') and not final.get('all_pass'):
            failure_stage = 'final'
            stage_label = '终审'
        elif (
            any(str(item.get('status')) == 'open' for item in final.get('review_closures') or [])
            or not initial.get('pass')
            or not detailed.get('pass')
        ):
            failure_stage = 'review'
            stage_label = '初审/详审门禁'
        else:
            failure_stage = 'final'
            stage_label = '终审'
        notice_lines = [
            '# 未通过说明',
            '',
            f'- 任务：{case.get("task_text") or ""}',
            f'- 文种：{(case.get("profile") or {}).get("doc") or ""}',
            f'- 轮次：第 {round_no} 轮（最多两轮）',
            f'- 结论：{stage_label}未通过，本包不是定稿，不得作为最终成稿使用。',
            '',
            f'## {stage_label}未通过项',
            '',
        ]
        if failure_stage == 'final':
            for item in final.get('items') or []:
                if str(item.get('verdict')) == 'fail':
                    notice_lines.append(f'- {item.get("name")}：{item.get("note") or ""}')
            if not any(str(item.get('verdict')) == 'fail' for item in final.get('items') or []):
                notice_lines.append('- 终审判定未通过，详见核查表与问题清单。')
        elif failure_stage == 'review':
            notice_lines.append('- 初审/详审门禁存在未闭环问题，详见下方问题清单与核查表。')
        elif failure_stage == 'draft':
            notice_lines.append('- 起草门禁未通过，未进入或未通过后续审查。')
        else:
            notice_lines.append('- 流程门禁未通过。')
        if review_issues:
            notice_lines.extend(['', '## 初审/详审问题', '', *review_issues])
        closure_rows = final.get('review_closures') or []
        if closure_rows:
            notice_lines.extend(['', '## A5/A6 高强度问题闭环记录', ''])
            for entry in closure_rows:
                status = str(entry.get('status') or '')
                prefix = f'- [{status}] {entry.get("issue_id")} [{entry.get("severity")}] '
                if status == 'false_positive':
                    notice_lines.append(
                        prefix
                        + f'误报放行：{entry.get("reason")}（证据：{entry.get("evidence")}；'
                        f'确认：{entry.get("confirmed_by")}）'
                    )
                elif status == 'closed':
                    notice_lines.append(prefix + f'已闭环：{entry.get("evidence")}')
                else:
                    notice_lines.append(
                        prefix
                        + f'{entry.get("loc") or "全文"}：{entry.get("problem")}'
                    )
        if too_short:
            notice_lines.extend(['', '## 正文不足', '', '- 正文少于 200 字，按硬门槛不形成可审阅稿。'])
        notice = out_dir / '未通过说明.md'
        notice.write_text('\n'.join(notice_lines) + '\n', encoding='utf-8')
        draft_text = (
            text
            if not too_short
            else '（正文少于 200 字，按硬门槛不形成未通过稿；本说明仅记录未通过结论。）'
        )
        draft_file = out_dir / '未通过稿.md'
        draft_file.write_text(
            '# 未通过稿（明确标注：未通过）\n\n'
            f'> 本文未通过{stage_label}，不是定稿，不得用于正式报送。\n\n'
            + draft_text
            + '\n',
            encoding='utf-8',
        )
        audit_xlsx = legacy_pack._xlsx(case.get('audit') or {}, str(out_dir))
        audit_key = (
            'audit_xlsx'
            if str(audit_xlsx).lower().endswith('.xlsx')
            else 'audit_xlsx_fallback_csv'
        )
        deliverables = {
            'notice': self._register_file(str(notice), case),
            'draft': self._register_file(str(draft_file), case),
            audit_key: self._register_file(str(audit_xlsx), case),
        }
        summary = (
            f'本次写作在{stage_label}未通过（第 {round_no} 轮），已输出未通过说明、未通过稿和核查表；'
            '未通过稿不是定稿。'
        )
        fallback_warnings = _deliverable_fallback_warnings(deliverables)
        if fallback_warnings:
            summary += '\n注意（格式回退）：' + '；'.join(fallback_warnings)
        case['format_fallback_warnings'] = fallback_warnings
        case['status'] = 'not_passed'
        case['failure_stage'] = failure_stage
        case['deliverables'] = deliverables
        self.cases.save(case)
        return {'summary': summary, 'deliverables': deliverables, 'failed': True, 'run_id': case['case_id']}

    # ------------------------------------------------------------------ 角色配置接口
    def _role_meta(self, node: dict[str, Any]) -> dict[str, Any]:
        config = node.get('config') or {}
        agent = config.get('agent') or {}
        runner_id = str((agent.get('runner') or {}).get('id') or '')
        values = (agent.get('runner_config') or {}).get(runner_id) or {}
        model = values.get('model')
        if isinstance(model, dict):
            model = model.get('primary')
        return {
            'role': str(config.get('role') or node.get('id') or ''),
            'label': str(config.get('label') or node.get('name') or ''),
            'round': config.get('round'),
            'node_id': str(node.get('id') or ''),
            'instructions': str(config.get('instructions') or ''),
            'model_uuid': str(model or ''),
            'tools': list(agent.get('allowed_tools') or []),
            'timeout_seconds': _as_int(config.get('timeout_seconds'), agent_timeout_seconds()),
        }

    async def list_roles(self) -> list[dict[str, Any]]:
        _, stored = await self._stored_workflow()
        graph = stored.get('graph') or {}
        roles: list[dict[str, Any]] = []
        seen: set[str] = set()
        for node in graph.get('nodes') or []:
            if node.get('type') != 'agent':
                continue
            meta = self._role_meta(node)
            if meta['role'] in seen:
                continue
            seen.add(meta['role'])
            roles.append(meta)
        order = {role: index for index, role in enumerate(ROLE_ORDER)}
        roles.sort(key=lambda item: order.get(item['role'], 99))
        return roles

    async def update_role(
        self,
        role: str,
        *,
        instructions: str | None = None,
        model_uuid: str | None = None,
        tools: list[str] | None = None,
        timeout_seconds: int | None = None,
    ) -> dict[str, Any]:
        if role not in ROLE_ORDER:
            raise ProductWritingError(f'未知写作角色：{role}')
        workflow_uuid, stored = await self._stored_workflow()
        graph = copy.deepcopy(stored.get('graph') or {})
        validate_writing_skeleton(graph)
        matched = 0
        for node in graph.get('nodes') or []:
            if node.get('type') != 'agent':
                continue
            config = node.get('config') or {}
            if str(config.get('role') or '') != role:
                continue
            matched += 1
            if instructions is not None:
                prompt = str(instructions).strip()
                if not prompt:
                    raise ProductWritingError('角色提示词不能为空')
                if len(prompt) > 30000:
                    raise ProductWritingError('角色提示词过长（最多 30000 字）')
                config['instructions'] = prompt
                agent = config.setdefault('agent', {})
                runner_id = str((agent.get('runner') or {}).get('id') or '')
                if runner_id:
                    values = (agent.setdefault('runner_config', {})).setdefault(runner_id, {})
                    values['prompt'] = [{'role': 'system', 'content': prompt}]
            if model_uuid is not None:
                chosen = str(model_uuid).strip()
                if chosen:
                    models = await self.ap.llm_model_service.get_llm_models(await self._request_context())
                    if not any(str(item.get('uuid')) == chosen for item in models):
                        raise ProductWritingError('写作模型不存在')
                agent = config.setdefault('agent', {})
                runner_id = str((agent.get('runner') or {}).get('id') or '')
                if runner_id:
                    values = (agent.setdefault('runner_config', {})).setdefault(runner_id, {})
                    values['model'] = {'primary': chosen, 'fallbacks': [], 'reasoning': {}}
            if tools is not None:
                cleaned = [str(item) for item in tools if str(item)]
                unknown = [item for item in cleaned if item not in ROLE_TOOL_NAMES]
                if unknown:
                    raise ProductWritingError(f'不支持的写作角色工具：{unknown[:3]}')
                disallowed = [item for item in cleaned if item not in ROLE_ALLOWED_TOOLS]
                if disallowed:
                    raise ProductWritingError(f'写作角色不能使用写文件/改知识库工具：{disallowed[:3]}')
                config.setdefault('agent', {})['allowed_tools'] = cleaned
            if timeout_seconds is not None:
                timeout = max(60, min(MAX_AGENT_TIMEOUT_SECONDS, int(timeout_seconds)))
                config['timeout_seconds'] = timeout
                agent = config.setdefault('agent', {})
                runner_id = str((agent.get('runner') or {}).get('id') or '')
                if runner_id:
                    values = (agent.setdefault('runner_config', {})).setdefault(runner_id, {})
                    values['timeout'] = timeout
        if not matched:
            raise ProductWritingError(f'默认写作流程中缺少角色：{role}')
        issues = await self.ap.workflow_service.validate_graph(await self._request_context(), graph)
        errors = [issue for issue in issues if issue.get('severity') == 'error']
        if errors:
            raise ProductWritingError(f'更新后的写作流程校验失败：{errors[:3]}')
        await self.ap.workflow_service.update_workflow(
            await self._request_context(), workflow_uuid, {'graph': graph}
        )
        stored = await self.ap.workflow_service.get_workflow(await self._request_context(), workflow_uuid)
        for node in (stored or {}).get('graph', {}).get('nodes', []):
            if node.get('type') == 'agent' and str((node.get('config') or {}).get('role')) == role:
                return self._role_meta(node)
        return {'role': role, 'updated': True}

    # ------------------------------------------------------------------ 运行
    async def run(
        self,
        request: dict[str, Any],
        emit: Callable[[dict[str, Any]], Awaitable[None]],
    ) -> dict[str, Any]:
        from langbot_plugin.api.entities.builtin.platform.message import File, Plain

        from ..workflow.entities import MessageContext
        from ..workflow.runtime import WorkflowRuntime

        context = request['context']
        conversation = request['conversation']
        text = str(request.get('text') or '').strip()
        attachments = request.get('attachments') or []
        materials = request.get('materials') or []
        profile = str(request.get('profile') or '')
        model_uuid = str(request.get('writing_model_uuid') or '')
        skill = str(request.get('skill') or '').strip()
        prep = request.get('prep') if isinstance(request.get('prep'), dict) else {}
        profile_id = profile or str(prep.get('profile_id') or '')
        task, _task_row = task_from_prep(
            prep, prep.get('skills') if isinstance(prep, dict) else None
        )
        quick = task == 'write' and str(prep.get('mode') or '') == 'quick'
        fast = task == 'write' and (
            is_fast_profile(profile_id) or quick
        )
        workflow_uuid = await self.ensure_workflow()
        if task == 'write':
            if quick:
                graph, chosen_model = await self._graph_for_run(
                    model_uuid, fast=fast, quick=True
                )
            else:
                # 保持对旧测试/调用方的兼容：非轻量运行不新增关键字。
                graph, chosen_model = await self._graph_for_run(
                    model_uuid, fast=fast
                )
        else:
            graph, chosen_model = await self._graph_for_run(model_uuid, task=task)
        # W-12/S-517：并发审校 operation 必须使用本次运行解析后的图/角色模型，
        # 不再从持久化 Workflow 读取旧模型。图在工具准备前冻结，避免后续
        # _prepare_run_tools 的运行期工具字段影响固定骨架校验。
        run_graph = copy.deepcopy(graph)
        run_role_models = _run_role_models(
            graph, fill_review_model=chosen_model if str(model_uuid or '').strip() else ''
        )
        execution = await self._execution_context(str(context.workspace_uuid))
        account_uuid = await self.webchat.ensure_local_owner()
        message = MessageContext(
            message_id=str(uuid.uuid4()),
            message_content=text,
            sender_id=account_uuid,
            sender_name='知识中枢用户',
            platform='web',
            conversation_id=str(conversation.get('uuid') or ''),
        )
        runtime = WorkflowRuntime(
            execution,
            test=False,
            simulate=False,
            depth=0,
            workflow_uuid=workflow_uuid,
            workflow_name=WRITING_WORKFLOW_NAME,
            run_timeout_seconds=run_timeout_seconds(),
            writing_run_graph=run_graph,
            writing_role_models=run_role_models,
        )
        skill_catalog: dict[str, Any] | None = None
        if self.skill_preloader is not None:
            route_plan = prep.get('route_plan') if isinstance(prep, dict) else None
            try:
                prepared_skill = await self.skill_preloader.prepare(
                    text,
                    kind='docx',
                    explicit=skill,
                    route_plan=route_plan,
                    skills=(prep.get('skills') if isinstance(prep, dict) else None),
                )
            except Exception as exc:  # noqa: BLE001 - 缺 Skill 不阻断写作
                logger.warning('写作 Skill 预加载失败：%s', exc)
            else:
                skill_catalog = prepared_skill.get('catalog') or None
                runtime.skill_catalog = skill_catalog
                # T3-1：运行开始冻结的注入正文与目录快照随 prep 传给 prepare 节点，
                # 该节点不再二次读目录，运行中改目录不会影响这一稿。
                prep = dict(prep or {})
                prep['skill_snapshot'] = {
                    'text': prepared_skill.get('text') or '',
                    'skills': prepared_skill.get('skills') or [],
                    'snapshot': prepared_skill.get('snapshot') or {},
                    'missing': prepared_skill.get('missing') or [],
                    'budget': prepared_skill.get('budget') or {},
                    'review_checklist': build_review_checklist(
                        route_plan,
                        skill_rows=prepared_skill.get('skills'),
                        catalog=skill_catalog,
                    ),
                }
                # prepare_case 会把命中 Skill 注入 brief；角色 Agent 不再重复拼接。
                runtime.skill_prompt_injected = True
        # T3-4：运行前冻结工具与技能版本，按角色收敛插件工具；写前 A3 另行处理。
        try:
            prep = dict(prep or {})
            # S-552：case_id 在 prepare 节点建 case 前预分配，工具授权/调用
            # 上下文与随后创建的 case 使用同一个 id，A4/A7/A8 可按案例追溯。
            prep['case_id'] = uuid.uuid4().hex
            tool_snapshot = await self._prepare_run_tools(
                graph,
                prep,
                execution,
                conversation,
                skill_catalog=skill_catalog,
            )
            prep['tool_snapshot'] = tool_snapshot
        except Exception as exc:  # noqa: BLE001 - 记录为未就绪，由 T3-6 统一呈现
            logger.warning('写作工具授权准备失败：%s', exc)
            prep = dict(prep or {})
            prep['tool_snapshot'] = {
                'error': f'{type(exc).__name__}: {exc}'[:300],
                'roles': {},
            }
        # T3-6：缺包/缺工具/无权限在调用模型前给出可操作提示与入口，不能静默跳过。
        readiness = build_readiness(
            tool_snapshot=prep.get('tool_snapshot'),
            skill_missing=(prep.get('skill_snapshot') or {}).get('missing') or [],
        )
        if readiness['blocking']:
            raise ProductWritingReadinessError(readiness['summary'], readiness)
        final_state = {'text': '', 'files': []}
        step_meta: dict[str, dict[str, Any]] = {}
        for node in graph.get('nodes') or []:
            step_meta[str(node.get('id') or '')] = node

        async def on_step(event: dict[str, Any]) -> None:
            if not isinstance(event, dict):
                return
            node_id = str(event.get('node_id') or '')
            payload = _role_progress_payload(event, step_meta.get(node_id) or {})
            if payload is None:
                return
            await emit(_event('role_progress', **payload))

        async def on_reply(chain, quote_origin=False) -> str | None:
            texts: list[str] = []
            for part in getattr(chain, 'root', []):
                if isinstance(part, Plain):
                    texts.append(str(part.text or ''))
                elif isinstance(part, File):
                    name = str(part.name or Path(part.path or '').name)
                    kind = Path(name).suffix.lstrip('.').lower()
                    event = {
                        'path': str(part.path or ''),
                        'name': name,
                        'kind': kind,
                    }
                    if part.id:
                        event['artifact_id'] = str(part.id)
                    final_state['files'].append(event)
                    await emit(_event('file', **event))
            joined = ''.join(texts).strip()
            if joined:
                final_state['text'] = joined
                await emit(_event('text', text=joined))
            return None

        runtime.reply_sender = on_reply
        runtime.step_listener = on_step
        trigger_data = {
            'message': text,
            'payload': {
                'profile': profile,
                'materials': materials,
                'attachments': attachments,
                'conversation_id': str(conversation.get('uuid') or ''),
                'model_uuid': chosen_model,
                'retrieval': request.get('retrieval', True),
                'skill': skill,
                'prep': prep,
            },
        }
        execution_uuid = ''
        try:
            execution_uuid, runtime = await self.ap.workflow_service.execute_workflow(
                execution,
                workflow_uuid,
                trigger_type='webchat',
                graph=graph,
                trigger_data=trigger_data,
                start='start',
                message_context=message,
                session_id=str(conversation.get('uuid') or ''),
                user_id=account_uuid,
                runtime=runtime,
            )
        except Exception as exc:  # noqa: BLE001 - 向上层给出明确的运行失败
            from ..workflow.receipts import WorkflowExecutionFailedError

            if isinstance(exc, WorkflowExecutionFailedError):
                raise ProductWritingError(f'默认写作流程中断：{exc.message}') from exc
            raise
        execution_record = await self.ap.workflow_service.get_execution(
            await self._request_context(), workflow_uuid, execution_uuid
        )
        case_id = ''
        deliverables: dict[str, Any] = {}
        outcome = 'completed'
        for step in execution_record.get('steps') or []:
            node_id = step.get('node_id')
            if node_id == 'prepare':
                output = step.get('outputs') or {}
                result = output.get('result') if isinstance(output, dict) else {}
                if isinstance(result, dict):
                    case_id = str(result.get('case_id') or '')
            elif node_id in ('pack_pass', 'pack_fail'):
                output = step.get('outputs') or {}
                result = output.get('result') if isinstance(output, dict) else {}
                if isinstance(result, dict) and isinstance(result.get('deliverables'), dict):
                    deliverables = result['deliverables']
                if node_id == 'pack_fail':
                    outcome = 'failed'
        first_reply = runtime.replies[-1] if runtime.replies else None
        if first_reply is not None and not final_state['text']:
            final_state['text'] = ''.join(
                str(part.text or '') for part in first_reply.root if isinstance(part, Plain)
            ).strip()
        if not final_state['text']:
            final_state['text'] = '写作流程已结束。'
        return {
            'final_text': final_state['text'],
            'run_id': execution_uuid,
            'files': final_state['files'],
            'case_id': case_id,
            'deliverables': deliverables,
            'outcome': outcome,
            'model_uuid': chosen_model,
            'steps': len(execution_record.get('steps') or []),
            'status': 'completed',
        }

    # ------------------------------------------------------------------ HTTP
    def register_routes(self, app) -> None:
        if self._routes_registered or 'product_writing_routes' in app.extensions:
            return
        app.extensions['product_writing_routes'] = True
        self._routes_registered = True

        from quart import jsonify, request

        @app.get('/api/writing/roles')
        async def writing_roles():
            try:
                roles = await self.list_roles()
            except ProductWritingError as exc:
                return jsonify({'ok': False, 'error': str(exc)}), 400
            return jsonify({'ok': True, 'roles': roles})

        @app.patch('/api/writing/roles/<role>')
        async def writing_role_update(role):
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return jsonify({'ok': False, 'error': '请求体必须是对象'}), 400
            tools = body.get('tools')
            if tools is not None and not isinstance(tools, list):
                return jsonify({'ok': False, 'error': 'tools 必须是数组'}), 400
            timeout = body.get('timeout_seconds')
            if timeout is not None:
                try:
                    timeout = int(timeout)
                except (TypeError, ValueError):
                    return jsonify({'ok': False, 'error': 'timeout_seconds 必须是整数'}), 400
            try:
                updated = await self.update_role(
                    role,
                    instructions=body.get('instructions'),
                    model_uuid=body.get('model_uuid'),
                    tools=tools,
                    timeout_seconds=timeout,
                )
            except ProductWritingError as exc:
                return jsonify({'ok': False, 'error': str(exc)}), 400
            return jsonify({'ok': True, 'role': updated})


__all__ = [
    'DEFAULT_AGENT_TIMEOUT_SECONDS',
    'DEFAULT_RUN_TIMEOUT_SECONDS',
    'ProductWritingError',
    'ProductWritingReadinessError',
    'ProductWritingService',
    'ROLE_ALLOWED_TOOLS',
    'ROLE_LABELS',
    'ROLE_ORDER',
    'TASK_LABELS',
    'TASK_ROLE_SUBSETS',
    'TASK_TYPES',
    'WRITING_WORKFLOW_MARKER',
    'WRITING_WORKFLOW_NAME',
    'WritingCaseStore',
    'agent_timeout_seconds',
    'build_fast_writing_graph',
    'build_task_writing_graph',
    'build_writing_graph',
    'canonical_task',
    'is_fast_profile',
    'load_profiles',
    'load_prompts',
    'run_timeout_seconds',
    'select_profile',
    'task_from_prep',
    'task_from_route_plan',
    'task_roles',
    'validate_writing_fast_skeleton',
    'validate_writing_skeleton',
    'validate_task_writing_skeleton',
]
