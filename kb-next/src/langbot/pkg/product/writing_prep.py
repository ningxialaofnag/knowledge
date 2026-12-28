"""写作前访谈（Grill Me）与方案/证据准备。

产品层负责跨消息的访谈状态、确认门和 3 个写前智能体；不把长时间等待塞进
写作 Workflow。访谈官、方案官、证据官各自是独立的 LangBot Agent，有独立
提示词、工具和模型选择；方案与证据并行执行，确认前绝不启动写作。

状态保存在 ``product_conversations.meta_json.writing_prep``，不新增表。
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import math
import re
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, AsyncIterator

from kb_core import materials as kb_materials
from kb_core.writing import spec as legacy_spec

from .writing import (
    ROLE_TOOL_NAMES,
    TASK_LABELS,
    TASK_ROLE_SUBSETS,
    _constraint_key,
    _parse_json_object,
    brief_length_text,
    brief_with_hard_constraints,
    canonical_task,
    clean_hard_constraints,
    clean_public_product_names,
    extract_pasted_draft,
    hard_constraints_for,
    load_profiles,
    prompts_dir,
    run_timeout_seconds,
    select_profile,
    task_from_route_plan,
)
from .writing_long_draft import bounded_preview
from .writing_pipeline import (
    PIPELINE_META_KEY,
    apply_prep_result,
    apply_run_end,
    begin_prep,
    normalize_pipeline,
)
from .writing_readiness import build_readiness
from .writing_review import domain_retrieval_scope

logger = logging.getLogger(__name__)

STATE_KEY = 'writing_prep'
STATE_SENTINEL = '【访谈状态】'
# S-513：writing 状态租约 = 本次工作流允许的最长运行时间 + 清理/落库缓冲，
# 不是写死的 5 分钟锁；仍在租约内的正常运行不得被回收。
WRITING_LEASE_GRACE_SECONDS = 300
WRITING_RECOVER_NOTICE = '写作运行中断或超时，已恢复为确认卡，可重新确认开始。'
WRITING_CANCELLED_NOTICE = '已取消本次写作，方案和旧版本仍保留，可重新确认开始。'
# S-514：请求幂等键只作用于同一会话；记录有界保留，随状态一起落库，不新增表。
MAX_CLIENT_MSG_ID_LENGTH = 128
MAX_PROCESSED_MESSAGES = 20
CLIENT_MSG_CONFLICT_ERROR = (
    '同一幂等键已用于不同的消息内容（文本、技能或附件），'
    '请使用新的 client_msg_id 重新发送'
)
SKILL_ID = 'grilling'
PREP_ROLE_ORDER = ('interview', 'plan', 'evidence')
PREP_LABELS = {
    'interview': '需求访谈官',
    'plan': '方案架构师',
    'evidence': '证据资料官',
}
PREP_AGENT_NAMES = {
    'interview': '知识中枢写作·需求访谈官',
    'plan': '知识中枢写作·方案架构师',
    'evidence': '知识中枢写作·证据资料官',
}
PREP_PROMPT_FILES = {
    'interview': 'writing_interview.md',
    'plan': 'writing_plan.md',
    'evidence': 'writing_evidence.md',
}
# 写前智能体只需要读资料；绝不授予写文件、改知识库或出站平台权限。
PREP_ALLOWED_TOOLS = {
    'interview': (
        'kb_conv_search',
        'kb_search',
        'kb_stats',
        'doc_read',
        'doc_rules',
        'std_check',
        'profile_get',
    ),
    'plan': (),
    'evidence': (
        'kb_conv_search',
        'kb_search',
        'doc_read',
        'std_check',
    ),
}
PREP_MAX_TOOL_ITERATIONS = {'interview': 4, 'plan': 1, 'evidence': 3}
DEFAULT_MIN_ROUNDS = 0
DEFAULT_MAX_ROUNDS = 3
MAX_AGENT_TOOLS_ITERATIONS = 3
PREP_AGENT_VERSION = '20261228-4'
# 2026-12-20 首次发布的三只写前 Agent 的提示词指纹；仅当指令仍是旧默认时迁移，
# 用户手工改过的提示词保留（版本标记后不再自动覆盖）。
PREP_LEGACY_PROMPT_SHA256 = {
    'interview': {
        '714943d67ee29fe4a6e544220b9ed492ac6c014a67ce174d646a7ebf3d707384',
        '828219b95eef8cdf573923f776a663c6b49ae3097e2414652d47b18310db5b07',
        'a2f3f11e6c7cbe7f0df673555dbe06366301b692397f062e8fecedc015463c22',
        'a28214b0c13874adca85375bef8e74e0d89c9bf1a9f8cf1b1c55d35c2bd13b58',
        '6c23b960ba130a7973288f73c5d20f97e730b95ae2206e43dbc47a71236b6cf8',
        '92ee4913928d7a435021fc0aca8b6cfa81edcf023195247492484f5df46fa349',
    },
    'plan': {
        'bf70bb552929427c61e05d7a988cbe8a7234994d5e122c3068cbce22f4990140',
        'f8e08bc2e3256a11b0e051f1e0afbe0d317c302ca86628482826adca00f3ca21',
        'f87dfc35d9bb6eecfb0efc4c5c2fc5086819898c568b2e361d997cc531e9db3b',
        'af4d58eae73c1b4e77cea60ced89052802e782ef5e0967e9a7469463257c520c',
    },
    'evidence': {
        '9b5eb1c24f923851a23bdd6bbb3a064b8acd2f6ace08f6166de74e5e6c0c0849',
        '7f2e58ebe1c2a63e4748d2fcc24c2307403a4e0668280d1ea6c05346c1798869',
        'f4bf86c2842946806b0f1e44f067e511eb22188f1f164f9ba3d8dfe1797f3b28',
    },
}
PREP_AGENT_TIMEOUT_SECONDS = 180
MAX_INTERVIEW_INPUT = 18000
MAX_MATERIAL_CHARS = 14000
CONFIRM_RE = re.compile(r'^\s*(确认|开始写|开始写作|确认并开始写作|可以[，, ]?开始)\s*[。.!！]?\s*$')
ACCEPT_RE = re.compile(
    r'^\s*(?:'
    r'(?:是|对|好|可以|行|同意|没问题)(?:\s*[，,。.!！]\s*|\s+)?'
    r'(?:(?:就|都|全部)?按(?:你的|您的|你|您)?推荐(?:的)?(?:来)?|按此|按以上|确认理解)?'
    r'|(?:就|都|全部)?按(?:你的|您的|你|您)?推荐(?:的)?(?:来)?'
    r'|按此|按以上|确认理解'
    r')\s*[。.!！]?\s*$'
)


class ProductWritingPrepError(RuntimeError):
    """写作前访谈或准备失败。"""


class ProductWritingPrepReadinessError(ProductWritingPrepError):
    """T3-6：写前角色所需技能/工具未就绪，本次在调用角色前停下。"""

    def __init__(self, message: str, readiness: dict[str, Any]) -> None:
        super().__init__(message)
        self.readiness = readiness


def _now() -> str:
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _format_time(value: datetime) -> str:
    return value.strftime('%Y-%m-%d %H:%M:%S')


def _parse_time(value: Any) -> datetime | None:
    text = str(value or '').strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, '%Y-%m-%d %H:%M:%S')
    except ValueError:
        return None


def writing_lease_seconds() -> int:
    """S-513：写入租约时长，沿用既有产品设置/环境变量的运行超时并加缓冲。"""

    try:
        base = int(run_timeout_seconds())
    except Exception:  # noqa: BLE001 - 读不到设置时用既有默认运行超时
        base = 3600
    base = max(1, min(7200, base))
    return base + WRITING_LEASE_GRACE_SECONDS


def _writing_lease_expired(state: dict[str, Any] | None, now: datetime | None = None) -> bool:
    """S-513：仅当会话仍在 writing 且本次租约已过期时返回 True。

    旧会话没有 lease_until/started_at/run_id 时，用 confirmed_at 加当前租约判断，
    既不误回收仍在有效期内的旧格式运行，也不让没有任何时间戳的旧 writing 永久锁死。
    """

    if not isinstance(state, dict) or state.get('status') != 'writing':
        return False
    moment = now or datetime.now()
    lease_until = _parse_time(state.get('lease_until'))
    if lease_until is None:
        started = _parse_time(state.get('started_at') or state.get('confirmed_at'))
        if started is None:
            return True
        try:
            lease_until = started + timedelta(seconds=writing_lease_seconds())
        except Exception:  # noqa: BLE001 - 时间计算异常时保留运行，避免误回收
            return False
    return moment >= lease_until


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or '').strip().lower() in ('1', 'true', 'yes', 'y')


def _attachment_keys(rows: Any) -> list[Any]:
    """附件语义指纹：同一附件引用可跨重试复用，不因瞬态字段变化换轮。"""
    if not isinstance(rows, list):
        return []
    keys: list[Any] = []
    for item in rows:
        if not isinstance(item, dict):
            keys.append(('raw', str(item)))
            continue
        artifact = str(item.get('artifact_id') or item.get('id') or '').strip()
        if artifact:
            keys.append(('artifact', artifact))
            continue
        digest = str(item.get('sha256') or '').strip()
        if digest:
            keys.append(('sha256', digest, str(item.get('name') or '').strip()))
            continue
        path = str(item.get('path') or item.get('url') or item.get('name') or '').strip()
        if path:
            keys.append(('path', path))
            continue
        keys.append(('json', json.dumps(item, sort_keys=True, ensure_ascii=False, default=str)))
    return keys


def _same_attachments(left: Any, right: Any) -> bool:
    return _attachment_keys(left) == _attachment_keys(right)


def clean_client_msg_id(value: Any) -> str:
    """S-514：可选客户端幂等键；空值/缺省返回空串，旧客户端保持原行为。"""

    if value is None:
        return ''
    if not isinstance(value, str):
        raise ValueError('client_msg_id 必须是字符串')
    text = value.strip()
    if len(text) > MAX_CLIENT_MSG_ID_LENGTH:
        raise ValueError(f'client_msg_id 过长（最多 {MAX_CLIENT_MSG_ID_LENGTH} 个字符）')
    return text


def client_msg_fingerprint(
    *,
    text: Any,
    skills: Any,
    skill: Any,
    attachments: Any,
) -> str:
    """S-514：同键请求语义指纹；文本/技能选择/附件任一变化都算冲突。"""

    payload = {
        'text': str(text or ''),
        'skills': list(skills) if isinstance(skills, (list, tuple)) else None,
        'skill': str(skill or ''),
        'attachments': _attachment_keys(attachments or []),
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def _outputs_have_content(outputs: Any) -> bool:
    """是否有真正可交付的文件行；空字典、纯空白名字不算交付物。"""

    if not isinstance(outputs, list):
        return False
    for row in outputs:
        if not isinstance(row, dict):
            continue
        if any(str(row.get(key) or '').strip() for key in ('artifact_id', 'path', 'name')):
            return True
    return False


def _str_list(value: Any, limit: int = 20) -> list[str]:
    if isinstance(value, str):
        raw = [value]
    elif isinstance(value, list):
        raw = value
    else:
        raw = []
    out: list[str] = []
    for item in raw:
        text = str(item or '').strip()
        if text and text not in out:
            out.append(text[:500])
        if len(out) >= limit:
            break
    return out


def parse_state(text: Any) -> tuple[str, dict[str, Any] | None]:
    """Return the visible interview message and the trailing state object."""

    raw = str(text or '')
    index = raw.rfind(STATE_SENTINEL)
    if index >= 0:
        visible = raw[:index].rstrip()
        state_text = raw[index + len(STATE_SENTINEL) :].strip()
        state = _parse_json_object(state_text)
        if state is not None:
            return visible, state
        return raw, None
    # 上游偶尔会用代码块包住 JSON；只在没有状态标记时做一次容错，
    # 并且只接受带 ready / brief 的对象，避免把正文示例中的 JSON 当成状态。
    blocks = list(re.finditer(r'```(?:json)?\s*(.*?)```', raw, re.I | re.S))
    for match in reversed(blocks):
        state = _parse_json_object(match.group(1))
        if isinstance(state, dict) and ('ready' in state or 'brief' in state or 'frontier' in state):
            return (raw[: match.start()] + raw[match.end() :]).strip(), state
    return raw, None


def _normalize_brief(value: Any, previous: dict[str, Any] | None = None) -> dict[str, Any]:
    base = dict(previous or {})
    data = value if isinstance(value, dict) else {}
    for key in (
        'task',
        'doc_type',
        'audience',
        'purpose',
        'reader_action',
        'length',
        'tone',
        'format',
    ):
        current = str(data.get(key) or '').strip()
        if current:
            base[key] = current[:2000]
    for key in ('must_include', 'must_avoid', 'evidence_queries', 'open_questions'):
        if key in data:
            base[key] = _str_list(data.get(key), limit=20)
    if not base.get('task'):
        base['task'] = str(base.get('original_task') or '')[:2000]
    return base


# T2-1：need_brief 的路由输入字段。已知档案/文体包会归一；模型给出的安全
# 自定义 id 先保留，T2-2 路由时再按真实目录校验；非法格式不落状态。
TASK_TYPE_LABELS = {
    'write': '写作',
    'revise': '修改',
    'review': '审校',
    'polish': '润色',
}
TASK_TYPE_ALIASES = {
    'write': 'write',
    'writing': 'write',
    'draft': 'write',
    '起草': 'write',
    '撰写': 'write',
    '写作': 'write',
    '新写': 'write',
    '从头写': 'write',
    '写一篇': 'write',
    '写一份': 'write',
    'revise': 'revise',
    'revision': 'revise',
    '修改': 'revise',
    '修订': 'revise',
    '改写': 'revise',
    '改稿': 'revise',
    'review': 'review',
    '审核': 'review',
    '审查': 'review',
    '审校': 'review',
    '审稿': 'review',
    '复核': 'review',
    '合规审查': 'review',
    '立项审核': 'review',
    'polish': 'polish',
    '润色': 'polish',
    '校对': 'polish',
}
# 当前写作档案 → 文体包。promo 不是技能包，沿用独立档案 id；polish 没有文种包。
PROFILE_GENRE = {
    'minutes': ('gongwen', '会议纪要'),
    'notice': ('gongwen', '通知'),
    'plan': ('fangan', '方案'),
    'polish': ('', '修改稿'),
    'promo': ('promo', '对外介绍'),
    'report': ('gongwen', '报告'),
    'request': ('gongwen', '请示'),
    'review': ('gongwen', '审查意见'),
    'standard': ('guifan', '标准'),
    'summary': ('gongwen', '总结'),
    'default': ('gongwen', '公文'),
}
GENRE_ALIASES = {
    'gongwen': ('gongwen', '公文'),
    '公文': ('gongwen', '公文'),
    '通知': ('gongwen', '通知'),
    '通报': ('gongwen', '通报'),
    '报告': ('gongwen', '报告'),
    '请示': ('gongwen', '请示'),
    '函': ('gongwen', '函'),
    '会议纪要': ('gongwen', '会议纪要'),
    '纪要': ('gongwen', '会议纪要'),
    '批复': ('gongwen', '批复'),
    '意见': ('gongwen', '意见'),
    '总结': ('gongwen', '总结'),
    '审查意见': ('gongwen', '审查意见'),
    '方案': ('fangan', '方案'),
    '技术方案': ('fangan', '技术方案'),
    '实施方案': ('fangan', '实施方案'),
    '立项建议书': ('fangan', '立项建议书'),
    '可行性研究报告': ('fangan', '可行性研究报告'),
    '可研报告': ('fangan', '可研报告'),
    '标准': ('guifan', '标准'),
    '技术标准': ('guifan', '技术标准'),
    '技术规范': ('guifan', '技术规范'),
    'lunwen': ('lunwen', '论文'),
    '论文': ('lunwen', '论文'),
    '学术论文': ('lunwen', '学术论文'),
    '研究报告': ('lunwen', '研究报告'),
    'jishu-wendang': ('jishu-wendang', '技术文档'),
    '技术文档': ('jishu-wendang', '技术文档'),
    'zhidu': ('zhidu', '制度'),
    '制度': ('zhidu', '制度'),
    '办法': ('zhidu', '办法'),
    '规定': ('zhidu', '规定'),
    'zhaobiao': ('zhaobiao', '招标文件'),
    '招标文件': ('zhaobiao', '招标文件'),
    'biaoshu': ('biaoshu', '投标文件'),
    '投标文件': ('biaoshu', '投标文件'),
    'promo': ('promo', '对外介绍'),
    '对外介绍': ('promo', '对外介绍'),
    '宣传介绍': ('promo', '宣传介绍'),
    '产品介绍': ('promo', '产品介绍'),
    '企业介绍': ('promo', '企业介绍'),
    '单位介绍': ('promo', '单位介绍'),
    '修改稿': ('', '修改稿'),
}
# 模型如果输出旧档案 id，先映射到当前文体包。
GENRE_PROFILE_IDS = {
    'minutes': ('gongwen', '会议纪要'),
    'notice': ('gongwen', '通知'),
    'plan': ('fangan', '方案'),
    'polish': ('', '修改稿'),
    'promo': ('promo', '对外介绍'),
    'report': ('gongwen', '报告'),
    'request': ('gongwen', '请示'),
    'review': ('gongwen', '审查意见'),
    'standard': ('guifan', '标准'),
    'summary': ('gongwen', '总结'),
    'default': ('gongwen', '公文'),
}
DOMAIN_ALIASES = {
    'ehs-expert': ('ehs-expert', '安全环保'),
    'anquan-huanbao': ('ehs-expert', '安全环保'),
    '安全环保': ('ehs-expert', '安全环保'),
    '安全': ('ehs-expert', '安全'),
    '环保': ('ehs-expert', '环保'),
    'computer-expert': ('computer-expert', '计算机'),
    'jisuanji': ('computer-expert', '计算机'),
    '计算机': ('computer-expert', '计算机'),
    '软件': ('computer-expert', '软件'),
    '人工智能': ('computer-expert', '人工智能'),
    '算法': ('computer-expert', '算法'),
    'legal-finance-expert': ('legal-finance-expert', '法律财务'),
    'falv-caiwu': ('legal-finance-expert', '法律财务'),
    '法律财务': ('legal-finance-expert', '法律财务'),
    '法律': ('legal-finance-expert', '法律'),
    '财务': ('legal-finance-expert', '财务'),
}
FORMAT_ALIASES = {
    'word': 'docx',
    'doc': 'docx',
    'wps': 'docx',
    'docx': 'docx',
    'pdf': 'pdf',
    'md': 'markdown',
    'markdown': 'markdown',
    'txt': 'txt',
    'text': 'txt',
    'html': 'html',
}
_SAFE_GENRE_ID = re.compile(r'^[a-z0-9][a-z0-9-]{0,63}$')


def _known_genre(value: Any) -> tuple[str, str] | None:
    """把模型给的 id/名称映射到当前档案或已知文体包。"""

    raw = str(value or '').strip()
    if not raw:
        return None
    folded = raw.casefold()
    if folded in GENRE_ALIASES:
        return GENRE_ALIASES[folded]
    if folded in GENRE_PROFILE_IDS:
        return GENRE_PROFILE_IDS[folded]
    return None


def _genre_name_to_known(name: str) -> tuple[str, str] | None:
    text = str(name or '').strip()
    if not text:
        return None
    for candidate in (text, text.removesuffix('工作流')):
        found = _known_genre(candidate)
        if found:
            return found
    # A1 偶尔写“关于……的通知”或带修饰的文种名；按最长匹配，避免“意见”
    # 抢在“审查意见”前面、或“报告”抢在“可行性研究报告”前面。
    matches = [(key, value) for key, value in GENRE_ALIASES.items() if len(key) >= 2 and key in text]
    if matches:
        return max(matches, key=lambda item: len(item[0]))[1]
    return None


def _canonical_task_type(value: Any) -> str:
    if isinstance(value, dict):
        for key in ('id', 'type', 'name', 'label', 'task'):
            found = _canonical_task_type(value.get(key))
            if found:
                return found
        return ''
    raw = str(value or '').strip()
    if not raw:
        return ''
    folded = raw.casefold()
    if folded in TASK_TYPE_ALIASES:
        return TASK_TYPE_ALIASES[folded]
    # 形如 “write / 写作” 或 “A1：起草” 的输出
    for key, target in TASK_TYPE_ALIASES.items():
        if key and key in raw:
            return target
    return ''


def _seed_task_type(profile: dict[str, Any], spec_task_type: Any = '', previous: Any = '') -> str:
    profile_id = str((profile or {}).get('id') or '')
    if profile_id == 'review':
        return 'review'
    if profile_id == 'polish':
        found = _canonical_task_type(spec_task_type) or _canonical_task_type(previous)
        return found if found in ('revise', 'review', 'polish') else 'polish'
    found = _canonical_task_type(spec_task_type) or _canonical_task_type(previous)
    if found:
        return found
    if profile_id == 'default':
        return 'write'
    return 'write'


def _seed_genre(
    profile: dict[str, Any], *, spec_genre: Any = '', brief: dict[str, Any] | None = None
) -> dict[str, Any]:
    profile = profile if isinstance(profile, dict) else {}
    brief = brief if isinstance(brief, dict) else {}
    profile_id = str(profile.get('id') or '')
    spec_name = str(spec_genre or '').strip()
    brief_name = str(brief.get('doc_type') or '').strip()
    candidate_name = spec_name if spec_name and spec_name != '其他' else brief_name
    if not candidate_name:
        candidate_name = str(profile.get('doc') or '').strip()
    known = _genre_name_to_known(candidate_name)
    if known is None and profile_id in PROFILE_GENRE:
        known = PROFILE_GENRE[profile_id]
    if known is None:
        known = ('', candidate_name)
    genre_id, mapped_name = known
    name = candidate_name or mapped_name
    confidence = 0.85 if (spec_name and spec_name != '其他') or brief_name else 0.6
    return {'id': genre_id, 'name': name, 'confidence': confidence}


def _constraints_from_brief(brief: dict[str, Any] | None) -> list[str]:
    """从旧 brief 的约束字段推回 A1 constraints（W-11 统一口径）。"""

    return hard_constraints_for(brief if isinstance(brief, dict) else None, None)[:20]


def _clean_constraints(value: Any, limit: int = 20) -> list[str]:
    return clean_hard_constraints(value, limit=limit)


def _normalize_domains(value: Any, previous: Any) -> list[dict[str, str]]:
    if value is None:
        return [dict(item) for item in previous or [] if isinstance(item, dict)]
    rows = value if isinstance(value, list) else [value]
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in rows:
        raw_id = raw_name = ''
        if isinstance(item, dict):
            raw_id = str(item.get('id') or '').strip()
            raw_name = str(item.get('name') or item.get('label') or '').strip()
        else:
            raw_name = str(item or '').strip()
        known = DOMAIN_ALIASES.get(raw_id.casefold()) or DOMAIN_ALIASES.get(raw_name.casefold())
        if known is None:
            known = DOMAIN_ALIASES.get(raw_name)
        if known is not None:
            domain_id, default_name = known
            # A1 有时只回 id（或回 domain 别名）；不要把 ehs-expert 原样当展示名。
            if raw_name and not re.fullmatch(r'[A-Za-z0-9_.-]+', raw_name):
                name = raw_name
            else:
                name = default_name
        else:
            domain_id = raw_id if _SAFE_GENRE_ID.match(raw_id) else ''
            name = raw_name
        if not name and not domain_id:
            continue
        if not name:
            name = domain_id
        key = domain_id or name.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append({'id': domain_id, 'name': name[:100]})
        if len(out) >= 3:
            break
    return out


def _clean_format(value: Any, fallback: str = '') -> str:
    raw = str(value or '').strip().casefold()
    if raw in FORMAT_ALIASES:
        return FORMAT_ALIASES[raw]
    if re.fullmatch(r'[a-z0-9][a-z0-9.+-]{0,15}', raw):
        return raw
    return fallback


def _seed_need_brief(
    profile: dict[str, Any],
    *,
    brief: dict[str, Any] | None = None,
    spec: dict[str, Any] | None = None,
    task_type: Any = '',
) -> dict[str, Any]:
    profile = profile if isinstance(profile, dict) else {}
    brief = brief if isinstance(brief, dict) else {}
    spec = spec if isinstance(spec, dict) else {}
    resolved = _seed_task_type(profile, spec.get('task_type') or task_type)
    genre = _seed_genre(profile, spec_genre=spec.get('genre') or '', brief=brief)
    audience = str(spec.get('audience') or brief.get('audience') or '').strip()[:500]
    constraints = _clean_constraints(spec.get('constraints')) or _constraints_from_brief(brief)
    return {
        'genre': genre,
        'domains': [],
        'task': {'id': resolved, 'name': TASK_TYPE_LABELS[resolved]},
        'audience': audience,
        'format': _clean_format(brief.get('format'), 'docx'),
        'constraints': constraints,
    }


def _normalize_genre(value: Any, previous: Any, profile: dict[str, Any], brief: dict[str, Any]) -> dict[str, Any]:
    seed = _seed_genre(profile, brief=brief)
    base = dict(previous) if isinstance(previous, dict) else dict(seed)
    if not isinstance(value, dict):
        if isinstance(value, str) and value.strip():
            value = {'name': value}
        else:
            return base
    raw_id = str(value.get('id') or value.get('genre_id') or '').strip()
    raw_name = str(value.get('name') or value.get('label') or value.get('doc_type') or '').strip()
    known = None
    if raw_name:
        known = _genre_name_to_known(raw_name)
    if known is None and raw_id:
        known = _known_genre(raw_id)
    if known is None and raw_id and _SAFE_GENRE_ID.match(raw_id.casefold()):
        # 自定义文体包可以在后续路由里再校验；这里只接受可安全存储的 id。
        known = (raw_id.casefold(), raw_name or _seed_genre(profile, brief=brief).get('name') or '')
    if known is not None:
        genre_id, mapped_name = known
        name = raw_name or base.get('name') or mapped_name
        base.update({'id': genre_id, 'name': str(name or mapped_name)[:100]})
    elif raw_name:
        base.update({'name': raw_name[:100]})
    confidence = base.get('confidence', seed.get('confidence', 0.5))
    try:
        numeric = float(value.get('confidence', confidence))
        if math.isfinite(numeric):
            confidence = max(0.0, min(1.0, numeric))
    except (TypeError, ValueError):
        pass
    base['confidence'] = round(float(confidence), 3)
    if not str(base.get('id') or '').strip():
        base['id'] = ''
    if not str(base.get('name') or '').strip():
        base['name'] = str(seed.get('name') or '')
    return base


def _normalize_need_brief(
    value: Any,
    previous: dict[str, Any] | None = None,
    *,
    profile: dict[str, Any] | None = None,
    brief: dict[str, Any] | None = None,
    task_type: Any = '',
) -> dict[str, Any]:
    """把 A1 的 need_brief 与旧需求单收成稳定结构。

    非法/缺字段不抛错：能回退到旧 brief、旧 need_brief 或档案初值。A1 明确给出
    的非空字段优先；旧会话没有 need_brief 时由旧 brief + 档案补出，旧流程继续用
    原 ``brief``，不需要迁移会话。
    """

    profile = profile if isinstance(profile, dict) else {}
    brief = brief if isinstance(brief, dict) else {}
    previous = previous if isinstance(previous, dict) else {}
    data = value if isinstance(value, dict) else {}
    seed = _seed_need_brief(profile, brief=brief, task_type=task_type)
    base = dict(previous) if previous else dict(seed)
    # A1 的 task 字段优先于入口的规则初值；旧字段仍在 brief 里。
    resolved = _canonical_task_type(data.get('task_type') or data.get('task'))
    if not resolved:
        resolved = _canonical_task_type(task_type) or _canonical_task_type(previous.get('task'))
    if not resolved:
        resolved = seed['task']['id']
    base['task'] = {'id': resolved, 'name': TASK_TYPE_LABELS[resolved]}
    if 'genre' in data:
        base['genre'] = _normalize_genre(data.get('genre'), base.get('genre'), profile, brief)
    elif str(brief.get('doc_type') or '').strip():
        # A1 只更新了旧 brief 时，旧文种仍是本轮最终值。
        base['genre'] = _normalize_genre(
            {'name': brief.get('doc_type')}, base.get('genre'), profile, brief
        )
    elif not isinstance(base.get('genre'), dict):
        base['genre'] = seed['genre']
    if 'domains' in data:
        base['domains'] = _normalize_domains(data.get('domains'), base.get('domains') or [])
    elif not isinstance(base.get('domains'), list):
        base['domains'] = []
    for key in ('audience',):
        raw = data.get(key)
        current = raw.strip() if isinstance(raw, str) else ''
        if not current:
            current = str(brief.get(key) or '').strip()
        if current:
            base[key] = current[:500]
        elif not str(base.get(key) or '').strip():
            base[key] = seed.get(key) or ''
    if 'constraints' in data:
        base['constraints'] = _clean_constraints(data.get('constraints'))
    else:
        brief_constraints = _constraints_from_brief(brief)
        if brief_constraints:
            base['constraints'] = brief_constraints
        elif not isinstance(base.get('constraints'), list):
            base['constraints'] = seed.get('constraints') or []
    if not base.get('constraints'):
        base['constraints'] = _constraints_from_brief(brief)
    fmt = _clean_format(data.get('format'), '') or _clean_format(brief.get('format'), '')
    if fmt:
        base['format'] = fmt
    elif not _clean_format(base.get('format'), ''):
        base['format'] = 'docx'
    # 固定字段顺序，便于证据与刷新后的稳定对照。
    genre = base.get('genre') if isinstance(base.get('genre'), dict) else seed['genre']
    try:
        confidence = float(genre.get('confidence') or 0)
        if not math.isfinite(confidence):
            confidence = 0.0
    except (TypeError, ValueError):
        confidence = 0.0
    return {
        'genre': {
            'id': str(genre.get('id') or ''),
            'name': str(genre.get('name') or ''),
            'confidence': round(max(0.0, min(1.0, confidence)), 3),
        },
        'domains': _normalize_domains(base.get('domains'), []),
        'task': {'id': resolved, 'name': TASK_TYPE_LABELS[resolved]},
        'audience': str(base.get('audience') or ''),
        'format': _clean_format(base.get('format'), 'docx'),
        'constraints': _clean_constraints(base.get('constraints')),
    }


def _sync_state_constraints(state: dict[str, Any] | None) -> dict[str, Any]:
    """W-11 旧状态前进兼容：把 need_brief.constraints 与 brief 约束互相同步。

    只在内存中补齐，不批量改写历史；确认/重建/新一轮访谈真正落库时才随状态保存。
    没有任何约束来源时不伪造 ``constraints``（旧会话行为保持原样）。
    """

    state = dict(state) if isinstance(state, dict) else {}
    brief = state.get('brief') if isinstance(state.get('brief'), dict) else {}
    previous = state.get('need_brief') if isinstance(state.get('need_brief'), dict) else None
    if previous is None:
        profile = state.get('profile') if isinstance(state.get('profile'), dict) else {}
        need = _normalize_need_brief(
            None,
            profile=profile,
            brief=brief,
            task_type=canonical_task(state.get('task_type'))
            or _seed_task_type(profile),
        )
    else:
        # 旧 need_brief 已有完整结构时只补 constraints，不重写 genre/domains 等字段，
        # 避免读取/换包顺手改动既有状态形态。
        need = dict(previous)
        constraints = _clean_constraints(need.get('constraints'))
        if not constraints:
            constraints = _constraints_from_brief(brief)
        if constraints:
            need['constraints'] = constraints
        elif 'constraints' in need:
            need['constraints'] = []
    state['need_brief'] = need
    state['brief'] = brief_with_hard_constraints(brief, need)
    return state


def _dialogue_lines(state: dict[str, Any], limit: int = 32) -> str:
    rows = state.get('dialogue') if isinstance(state.get('dialogue'), list) else []
    lines = []
    for item in rows[-limit:]:
        if not isinstance(item, dict):
            continue
        who = '用户' if item.get('role') == 'user' else '访谈官'
        text = str(item.get('text') or '').strip()
        if text:
            lines.append(f'{who}：{text[:1500]}')
    return '\n'.join(lines) or '（还没有问答）'


def _clean_visible(text: Any, limit: int = 12000) -> str:
    value = str(text or '').strip()
    if len(value) > limit:
        value = value[:limit].rstrip() + '\n…'
    return value


def _clip(text: Any, limit: int) -> str:
    value = re.sub(r'\s+', ' ', str(text or '')).strip()
    if len(value) > limit:
        value = value[: max(1, limit - 1)].rstrip() + '…'
    return value


def is_accept_text(text: Any) -> bool:
    """用户是否在整体接受上一轮的推荐答案（不是确认开始写作）。"""

    return bool(ACCEPT_RE.match(str(text or '')))


def _actionable_writing_request(text: Any, attachments: Any) -> bool:
    """S-724：首轮请求是否已经足以直接写（够具体或带了材料）。

    不靠模型“觉得该不该问”：明确请求被模型追问时，后端按用户口径直接
    进入轻量成文。过短的模糊请求（如“帮我写一下”）仍允许先澄清。
    """

    clean = re.sub(r'\s+', '', str(text or ''))
    if attachments:
        return bool(clean)
    return len(clean) >= 12


def _requests_external_intro(text: Any) -> bool:
    """用户是否明确把稿子改成面向客户的介绍。"""

    value = str(text or '')
    if any(marker in value for marker in
           ('对外介绍', '宣传介绍', '产品介绍', '企业介绍', '单位介绍')):
        return True
    return '介绍' in value and any(
        marker in value
        for marker in ('给客户', '给用户', '给外部', '面向客户', '面向用户', '对外', '宣传')
    )


def _maybe_switch_to_intro(state: dict[str, Any], user_text: str) -> tuple[dict[str, Any], bool]:
    """访谈中用户把“总结”改成“给客户介绍”时，切到对外介绍文种。

    文种只在开头选一次；不处理方向变更就会出现用户明确说“给客户看”，
    方案却仍套“总结/汇报材料五节”的问题（U1 基线 bea6f86a）。
    """

    current = state.get('profile') if isinstance(state.get('profile'), dict) else {}
    if str(current.get('id') or '') == 'promo':
        return state, False
    if str(current.get('id') or '') not in ('summary', 'default', ''):
        return state, False
    user_texts = [str(state.get('original_text') or ''), str(user_text or '')]
    for item in state.get('dialogue') or []:
        if isinstance(item, dict) and item.get('role') == 'user':
            user_texts.append(str(item.get('text') or ''))
    if not _requests_external_intro('\n'.join(user_texts)):
        return state, False
    try:
        promo = load_profiles().get('promo')
    except Exception:  # noqa: BLE001 - profile 读取失败不拦住本轮访谈
        return state, False
    if not isinstance(promo, dict):
        return state, False
    switched = dict(state)
    switched['profile_id'] = str(promo.get('id') or 'promo')
    switched['profile'] = promo
    switched['profile_name'] = str(promo.get('name') or promo.get('id') or '')
    brief = dict(switched.get('brief') or {})
    brief['doc_type'] = str(promo.get('doc') or '对外介绍')
    switched['brief'] = clean_public_product_names(brief)
    switched['task_type'] = 'write'
    if isinstance(switched.get('need_brief'), dict):
        switched['need_brief'] = clean_public_product_names(
            _normalize_need_brief(
                {'genre': {'id': 'promo', 'name': '对外介绍', 'confidence': 0.95}},
                switched.get('need_brief'),
                profile=promo,
                brief=switched['brief'],
                task_type='write',
            )
        )
    return switched, True


_PROMO_FORBIDDEN = ('待确认', '待定', '待补', '占位')


def _sanitize_promo_plan(plan: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    """对外介绍方案不把内部占位/待定要求写成必须写项。"""

    if str((profile or {}).get('id') or '') != 'promo':
        return plan

    def bad(value: Any) -> bool:
        return any(marker in str(value or '') for marker in _PROMO_FORBIDDEN)

    cleaned = dict(plan)
    cleaned['must_include'] = [item for item in (plan.get('must_include') or []) if not bad(item)]
    sections = []
    for section in plan.get('sections') or []:
        if not isinstance(section, dict):
            continue
        item = dict(section)
        points = item.get('key_points')
        if isinstance(points, list):
            item['key_points'] = [point for point in points if not bad(point)]
        sections.append(item)
    cleaned['sections'] = sections
    avoid = list(plan.get('must_avoid') or [])
    rule = '不写“待确认/待定/待补/占位/还需要补齐/尚未具备”等内部字样，不留【】占位；信息未定就整句不写'
    if rule not in avoid:
        avoid.append(rule)
    cleaned['must_avoid'] = avoid
    return clean_public_product_names(cleaned)


def _material_text_from_list(materials: Any) -> str:
    rows = materials if isinstance(materials, list) else []
    parts = []
    for index, item in enumerate(rows[:12], 1):
        if not isinstance(item, dict):
            continue
        title = str(item.get('title') or item.get('name') or f'材料{index}')
        source = str(item.get('source') or '')
        body = str(item.get('text') or item.get('content') or '').strip()
        if not body:
            continue
        parts.append(f'[{index}]《{title}》{("（" + source + "）") if source else ""}\n{body[:2000]}')
    return '\n\n'.join(parts)


def _snapshot_plan_materials(materials: Any) -> list[dict[str, str]]:
    """W-52 / S-564：把本轮方案/证据已用的临时 materials 归一到有上限的纯文本快照。

    条数/正文字数与 ``_material_text_from_list`` 同口径（最多 12 条、每条 2000 字），
    无效行保留空占位，保证快照再交给同一函数时编号与渲染结果一致；供换包重算复用。
    """

    rows = materials if isinstance(materials, list) else []
    out: list[dict[str, str]] = []
    for index, item in enumerate(rows[:12], 1):
        if not isinstance(item, dict):
            out.append({})
            continue
        body = str(item.get('text') or item.get('content') or '').strip()
        if not body:
            out.append({})
            continue
        out.append(
            {
                'title': str(item.get('title') or item.get('name') or f'材料{index}'),
                'source': str(item.get('source') or ''),
                'text': body[:2000],
            }
        )
    return out


def _render_plan_text(
    brief: dict[str, Any],
    plan: dict[str, Any],
    evidence: dict[str, Any],
    *,
    task: str = '',
    need_brief: dict[str, Any] | None = None,
    quick: bool = False,
) -> str:
    """Render a readable confirmation card body; no extra model call."""

    # 确认卡只保留用户必须拍板/必须知道的几行；长任务、章节目标、逐条证据
    # 留在 brief/plan 里给写手看，不再整段倒给用户。U1 基线单条曾到 2,158 字。
    task_kind = canonical_task(task) or 'write'
    action = {
        'write': '写正文',
        'revise': '执行修改',
        'review': '开始审校',
        'polish': '开始润色',
    }.get(task_kind, '写正文')
    lines = [f'【方案已备好，确认后{action}】']
    task = _clip(brief.get('task'), 90)
    if task:
        lines.append(f'写什么：{task}')
    meta = []
    doc_type = _clip(brief.get('doc_type'), 20)
    if doc_type:
        meta.append(f'文种：{doc_type}')
    audience = _clip(brief.get('audience'), 30)
    if audience:
        meta.append(f'给谁看：{audience}')
    if meta:
        lines.append('；'.join(meta))
    purpose = _clip(brief.get('purpose'), 50)
    if purpose:
        lines.append(f'要达到：{purpose}')
    length_text = brief_length_text(brief)
    if length_text:
        lines.append(_clip(length_text, 40))
    title = _clip(plan.get('title'), 45)
    if title:
        lines.append(f'拟定标题：{title}')
    sections = plan.get('sections') if isinstance(plan.get('sections'), list) else []
    names = []
    for section in sections[:8]:
        if not isinstance(section, dict):
            continue
        name = _clip(section.get('title'), 16)
        if name:
            names.append(name)
    if names:
        lines.append('结构：' + '；'.join(f'{index}. {name}' for index, name in enumerate(names, 1)))
    must_items = _str_list(brief.get('must_include'), 20)[:4]
    must = [_clip(item, 28) for item in must_items]
    if must:
        lines.append('必须写：' + '；'.join(must))
    avoid_items = _str_list(brief.get('must_avoid'), 20)[:2]
    avoid = [_clip(item, 28) for item in avoid_items]
    if avoid:
        lines.append('不写：' + '；'.join(avoid))
    # W-11：硬约束（A1 need_brief.constraints + 旧 brief 的 must/字数来源）必须在
    # 确认卡明确可见；已经由“字数/必须写/不写”展示过的同一条不重复列。
    hard_constraints = hard_constraints_for(brief, need_brief)
    shown_keys = {_constraint_key(item) for item in (*must_items, *avoid_items)}
    extra_constraints: list[str] = []
    for item in hard_constraints:
        if item == length_text:
            continue
        key = _constraint_key(item)
        if key in shown_keys or not key[1]:
            continue
        shown_keys.add(key)
        extra_constraints.append(_clip(item, 36))
    if extra_constraints:
        lines.append('硬约束：' + '；'.join(extra_constraints[:6]))
    items = evidence.get('items') if isinstance(evidence.get('items'), list) else []
    gaps = evidence.get('gaps') if isinstance(evidence.get('gaps'), list) else []
    if quick:
        # 轻量通道：信息已经够，不再单独检索证据；不显示“没有依据/不会生成
        # 定稿”这种吓人的提示，也不再多写一行废话。
        pass
    elif task_kind != 'write':
        lines.append(
            '原文：'
            + ('已读取，确认后按原稿处理。' if not items else '已读取原稿与可用素材。')
        )
    elif not items:
        lines.append('证据：没有找到可用依据，确认后也不会生成定稿；建议先补素材或放宽依据要求。')
    else:
        suffix = f'，缺口 {len(gaps)} 条' if gaps else '，无缺口'
        lines.append(f'证据：已找到 {len(items)} 条{suffix}')
    open_questions = [_clip(item, 40) for item in _str_list(brief.get('open_questions'), 2)]
    if open_questions:
        lines.append('待确认：' + '；'.join(open_questions))
    button = {
        'write': '确认并开始写作',
        'revise': '确认并开始修改',
        'review': '确认并开始审校',
        'polish': '确认并开始润色',
    }.get(task_kind, '确认并开始写作')
    lines.append(f'点下方「{button}」开始；要改直接回复。')
    return '\n'.join(lines).strip()


def _task_fallback_plan(state: dict[str, Any], task: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """审校/润色不需要 A2/A3 时，给确认卡一个确定性的空计划。"""

    brief = state.get('brief') if isinstance(state.get('brief'), dict) else {}
    title = {
        'review': '审校意见',
        'polish': '润色稿',
        'revise': str(brief.get('doc_type') or '修改稿'),
    }.get(task, str(brief.get('doc_type') or '文稿'))
    plan = {
        'title': title,
        'sections': [],
        'task': task,
        'notes': [
            f'{TASK_LABELS.get(task, task)}任务复用已有原稿，'
            '不重做需求访谈，也不重新生成方案章节骨架。'
        ],
    }
    return plan, {'items': [], 'gaps': []}


def _quick_plan(state: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """S-720：轻量通道不调方案/证据官，按文种配置与需求生成最小可写方案。"""

    profile = state.get('profile') if isinstance(state.get('profile'), dict) else {}
    sections: list[dict[str, Any]] = []
    for name in profile.get('sections') or []:
        title = str(name or '').strip()
        if title:
            sections.append(
                {
                    'title': title,
                    'goal': '',
                    'key_points': [],
                    'evidence_needs': [],
                    'target_words': 0,
                }
            )
    plan = {
        'title': '',
        'sections': sections,
        'task': 'write',
        'quick': True,
        'notes': ['轻量通道：需求已明确，未额外生成方案与证据。'],
    }
    evidence = {'items': [], 'gaps': [], 'skipped': True, 'reason': 'quick'}
    return plan, evidence


def _route_item_tuple(value: Any) -> tuple[str, ...]:
    if isinstance(value, (list, tuple)):
        return tuple(str(item) for item in value)
    return (str(value),) if value else ()


def _route_skill_signature(route_plan: Any) -> tuple[Any, ...]:
    """生效技能集合指纹：任一文体/领域/任务包变化都要让旧方案与证据失效。"""

    if not isinstance(route_plan, dict):
        return ()
    rows: list[tuple[Any, ...]] = []
    for item in route_plan.get('skills') or []:
        if not isinstance(item, dict):
            continue
        rows.append(
            (
                str(item.get('role') or ''),
                str(item.get('id') or ''),
                str(item.get('revision') or ''),
                str(item.get('digest') or ''),
                _route_item_tuple(item.get('task')),
                _route_item_tuple(item.get('roles')),
                str(item.get('kb_scope') or ''),
                str(item.get('preferred_sources') or ''),
            )
        )
    return tuple(sorted(rows))


def _route_writing_genre(route_plan: Any) -> tuple[str, str] | None:
    """从新路线的文种包 id/名称解析出（文体家族 id，文种名）。"""

    if not isinstance(route_plan, dict):
        return None
    writing = next(
        (
            item
            for item in route_plan.get('skills') or []
            if isinstance(item, dict) and str(item.get('role') or '') == 'writing'
        ),
        None,
    )
    if not isinstance(writing, dict):
        return None
    skill_id = str(writing.get('id') or '').strip()
    skill_name = str(writing.get('name') or '').strip()
    for candidate in (skill_id, skill_name):
        known = _known_genre(candidate)
        if known:
            return known
    known = _genre_name_to_known(skill_name) or _genre_name_to_known(skill_id)
    if known:
        return known
    if skill_id or skill_name:
        return skill_id, skill_name or skill_id
    return None


def _select_route_profile(
    profiles: dict[str, dict[str, Any]], family: str, name: str, text: str
) -> dict[str, Any] | None:
    """按换包后的文种确定性选择档案；论文等无固定档案的体裁显式落到 default。"""

    family = str(family or '')
    name = str(name or '')
    if family == 'gongwen':
        if name and name != '公文':
            for profile_id, profile in profiles.items():
                if PROFILE_GENRE.get(profile_id, ('', ''))[0] != 'gongwen':
                    continue
                if name in ((profile.get('match') or {}).get('genres') or []):
                    return profile
        haystack = str(text or '')
        for profile_id, profile in profiles.items():
            if PROFILE_GENRE.get(profile_id, ('', ''))[0] != 'gongwen':
                continue
            if profile_id == 'polish':
                continue
            for keyword in (profile.get('match') or {}).get('keywords') or []:
                if keyword and keyword in haystack:
                    return profile
    for profile_id, profile in profiles.items():
        if PROFILE_GENRE.get(profile_id) == (family, name):
            return profile
    for profile_id, profile in profiles.items():
        if PROFILE_GENRE.get(profile_id, ('', ''))[0] != family:
            continue
        if name and name in ((profile.get('match') or {}).get('genres') or []):
            return profile
    return profiles.get('default')


class ProductWritingPrepService:
    """写作前访谈、方案/证据准备、确认门。"""

    def __init__(self, ap, webchat) -> None:
        self.ap = ap
        self.webchat = webchat
        self.skill_preloader = getattr(webchat, 'skill_preloader', None)
        self._agents: dict[str, str] = {}
        self._agent_lock = asyncio.Lock()
        self._locks: dict[str, asyncio.Lock] = {}
        self._prompt_cache: dict[str, str] = {}
        # T3-4：写前角色按本次运行临时追加的插件工具与审计上下文；
        # 以 conversation_id 为键，避免并发写前会话互相覆盖。
        self._prep_call_overrides: dict[str, dict[str, Any]] = {}
        # S-514：同会话同 client_msg_id 正在执行的首个请求；并发重复请求等待其后重放。
        self._inflight_requests: dict[tuple[str, str], asyncio.Future] = {}

    # ------------------------------------------------------------------ helpers
    def _lock(self, conversation_uuid: str) -> asyncio.Lock:
        lock = self._locks.get(conversation_uuid)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[conversation_uuid] = lock
        return lock

    @staticmethod
    def client_message_record(
        state: dict[str, Any] | None, client_msg_id: str
    ) -> dict[str, Any] | None:
        """S-514：读取已成功处理的消息记录；旧会话无该字段返回 None。"""

        if not isinstance(state, dict) or not client_msg_id:
            return None
        rows = state.get('processed_messages')
        if not isinstance(rows, dict):
            return None
        record = rows.get(client_msg_id)
        return record if isinstance(record, dict) else None

    @staticmethod
    def remember_client_message(
        state: dict[str, Any],
        client_msg_id: str,
        fingerprint: str,
        text: str,
    ) -> None:
        """S-514：把本轮成功结果写进状态（与状态同一次落库，有界保留）。"""

        if not client_msg_id or not isinstance(state, dict):
            return
        rows = state.get('processed_messages')
        processed = dict(rows) if isinstance(rows, dict) else {}
        processed.pop(client_msg_id, None)
        processed[client_msg_id] = {
            'fingerprint': str(fingerprint or ''),
            'text': str(text or ''),
            'status': str(state.get('status') or ''),
            'answer_rounds': _as_int(state.get('answer_rounds'), 0),
            'created_at': _now(),
        }
        while len(processed) > MAX_PROCESSED_MESSAGES:
            processed.pop(next(iter(processed)))
        state['processed_messages'] = processed

    def inflight_future(
        self, conversation_uuid: str, client_msg_id: str
    ) -> asyncio.Future | None:
        if not conversation_uuid or not client_msg_id:
            return None
        return self._inflight_requests.get((conversation_uuid, client_msg_id))

    def claim_inflight(
        self, conversation_uuid: str, client_msg_id: str
    ) -> asyncio.Future | None:
        """占用同会话同键的执行权；已有在途请求时返回 None。"""

        key = (conversation_uuid, client_msg_id)
        if key in self._inflight_requests:
            return None
        future: asyncio.Future = asyncio.get_running_loop().create_future()
        self._inflight_requests[key] = future
        return future

    def release_inflight(
        self,
        conversation_uuid: str,
        client_msg_id: str,
        future: asyncio.Future | None,
    ) -> None:
        key = (conversation_uuid, client_msg_id)
        if self._inflight_requests.get(key) is future:
            self._inflight_requests.pop(key, None)

    @staticmethod
    def _state_from_conversation(conversation: dict[str, Any] | None) -> dict[str, Any] | None:
        meta = (conversation or {}).get('meta')
        if not isinstance(meta, dict):
            return None
        state = meta.get(STATE_KEY)
        return state if isinstance(state, dict) else None

    def get_state(self, conversation: dict[str, Any] | None) -> dict[str, Any] | None:
        return self._state_from_conversation(conversation)

    @staticmethod
    def is_active(state: dict[str, Any] | None) -> bool:
        return bool(state and state.get('status') in ('interviewing', 'planning', 'awaiting_confirm'))

    @staticmethod
    def is_confirm_text(text: str) -> bool:
        return bool(CONFIRM_RE.match(str(text or '')))

    @staticmethod
    def requested_ids(state: dict[str, Any] | None) -> list[str]:
        """回显/切换比较都用同一口径：手工列表优先，旧会话回退到单选 skill。"""

        if not isinstance(state, dict):
            return []
        requested = _str_list(state.get('requested_skills'), 8)
        if 'requested_skills' not in state:
            legacy_skill = str(state.get('skill') or '').strip()
            requested = [legacy_skill] if legacy_skill else []
        return requested

    @staticmethod
    def has_written_body(state: dict[str, Any] | None) -> bool:
        """是否已有真正正文/交付物；不能仅凭 failed/completed + 确认时间判断。"""

        if not isinstance(state, dict):
            return False
        if str(state.get('last_body') or '').strip():
            return True
        if _outputs_have_content(state.get('outputs')):
            return True
        if state.get('body_written'):
            # S-512：旧版成稿前失败也会写 body_written=True（last_body/case_id/
            # outputs 全空）。这种失败态不能继续当已写，否则下一条请求会把确认卡
            # 归档成“旧正文”。真正已有正文/交付物/ case 的失败态仍保留已写。
            if state.get('status') == 'failed' and not str(state.get('case_id') or '').strip():
                return False
            return True
        return False

    @staticmethod
    def switch_guard(
        state: dict[str, Any] | None, requested: list[str] | None
    ) -> tuple[str, str]:
        """写后换包护栏：返回 ``(code, message)``；空 code 表示可以继续。"""

        if not ProductWritingPrepService.has_written_body(state):
            return '', ''
        current = ProductWritingPrepService.requested_ids(state)
        if isinstance((state or {}).get('switch_pending'), dict):
            return (
                'switch_pending',
                '技能切换还未确认，请先选择“按新包重写”或“保留已写继续”。',
            )
        incoming = None if requested is None else _str_list(requested, 8)
        if incoming is None:
            if current:
                return (
                    'switch_required',
                    '这篇稿已有正文，改用自动匹配前请先确认按新包重写或保留已写继续。',
                )
            return '', ''
        # S-558：技能选择语义是集合，顺序不同不算换包；仍能检测增/删。
        if set(incoming) != set(current):
            return (
                'switch_required',
                '这篇稿已有正文，换技能前请先确认“按新包重写”或“保留已写继续”。',
            )
        return '', ''

    @staticmethod
    def _plan_skill_names(plan: Any, fallback: Any = None) -> list[str]:
        names: list[str] = []
        if isinstance(plan, dict):
            for item in plan.get('skills') or []:
                if not isinstance(item, dict):
                    continue
                name = str(item.get('name') or item.get('id') or '').strip()
                if name and name not in names:
                    names.append(name)
        if not names:
            for item in _str_list(fallback, 8):
                if item not in names:
                    names.append(item)
        return names

    @staticmethod
    def _version_view(item: dict[str, Any]) -> dict[str, Any]:
        route_plan = item.get('route_plan') if isinstance(item.get('route_plan'), dict) else None
        skills = _str_list(item.get('skills'), 8)
        body = str(item.get('body') or '')
        outputs = [dict(row) for row in (item.get('outputs') or []) if isinstance(row, dict)]
        return {
            'version': _as_int(item.get('version'), 1),
            'created_at': str(item.get('created_at') or ''),
            'archived_at': str(item.get('archived_at') or ''),
            'archived_reason': str(item.get('archived_reason') or ''),
            'status': str(item.get('status') or ''),
            'route_version': str(item.get('route_version') or ''),
            'route_plan': route_plan,
            'skills': skills,
            'skill_names': ProductWritingPrepService._plan_skill_names(route_plan, skills),
            'requested_skills': _str_list(item.get('requested_skills'), 8),
            'case_id': str(item.get('case_id') or ''),
            'outputs': outputs,
            'body_excerpt': body[:240],
            'body_chars': len(body),
        }

    @staticmethod
    def _switch_view(state: dict[str, Any]) -> dict[str, Any] | None:
        pending = state.get('switch_pending')
        if not isinstance(pending, dict):
            return None
        plan = pending.get('route_plan') if isinstance(pending.get('route_plan'), dict) else {}
        to_skills = _str_list([item.get('id') for item in plan.get('skills') or [] if isinstance(item, dict)], 8)
        current_names = ProductWritingPrepService._plan_skill_names(state.get('route_plan'), state.get('skills'))
        return {
            'status': 'pending',
            'asked_at': str(pending.get('asked_at') or ''),
            'from_version': _as_int(pending.get('from_version'), _as_int(state.get('version_no'), 1)),
            'from_skills': _str_list(state.get('skills'), 8),
            'from_skill_names': current_names,
            'to_skills': to_skills,
            'to_skill_names': ProductWritingPrepService._plan_skill_names(plan, to_skills),
            'route_version': str(plan.get('route_version') or ''),
            'message': '这篇稿已有正文，换技能前请确认：按新包重写，或保留已写继续。旧版本会保留。',
            'actions': [
                {'id': 'rewrite', 'label': '按新包重写'},
                {'id': 'keep', 'label': '保留已写继续'},
                {'id': 'cancel', 'label': '取消'},
            ],
        }

    @staticmethod
    def view(state: dict[str, Any] | None) -> dict[str, Any] | None:
        if not isinstance(state, dict):
            return None
        # W-11：旧会话只有 need_brief.constraints 或只有旧 brief 约束时，读取视图
        # 也给出同步后的 need_brief 与 canonical constraints；不写库、不伪造约束。
        normalized = _sync_state_constraints(state)
        need_brief = (
            normalized.get('need_brief')
            if isinstance(normalized.get('need_brief'), dict)
            else {}
        )
        brief_now = normalized.get('brief') if isinstance(normalized.get('brief'), dict) else {}
        state_task = need_brief.get('task') if isinstance(need_brief.get('task'), dict) else {}
        task_type = str(state.get('task_type') or state_task.get('id') or '')
        requested_skills = _str_list(state.get('requested_skills'), 8)
        if 'requested_skills' not in state:
            # 旧会话只有单选 skill；用同一字段回显，避免刷新后旧选择突然消失。
            legacy_skill = str(state.get('skill') or '').strip()
            requested_skills = [legacy_skill] if legacy_skill else []
        return {
            'status': str(state.get('status') or ''),
            'mode': str(state.get('mode') or 'standard'),
            'round': max(0, _as_int(state.get('answer_rounds'), 0))
            + (1 if state.get('status') == 'interviewing' else 0),
            'min_rounds': _as_int(state.get('min_rounds'), DEFAULT_MIN_ROUNDS),
            'max_rounds': _as_int(state.get('max_rounds'), DEFAULT_MAX_ROUNDS),
            'plan_ready': state.get('status') == 'awaiting_confirm',
            'prep_id': str(state.get('prep_id') or ''),
            # S-513：本次写入运行标识/租约与恢复、取消提示；旧会话缺省为空。
            'run_id': str(state.get('run_id') or ''),
            'started_at': str(state.get('started_at') or ''),
            'lease_until': str(state.get('lease_until') or ''),
            'can_cancel': str(state.get('status') or '') == 'writing',
            'notice': str(state.get('notice') or ''),
            # T2-1 的固化字段：刷新后页面/后续路由从这里恢复，不改旧事件含义。
            'task_type': task_type,
            'task_package': str(state.get('task_package') or ''),
            'task_roles': _str_list(state.get('task_roles'), 8),
            'need_brief': need_brief,
            'constraints': list(brief_now.get('constraints') or []),
            # T2-4：确认卡展示与刷新恢复都读这份持久化结果；旧会话缺省为空。
            'route_plan': state.get('route_plan') if isinstance(state.get('route_plan'), dict) else None,
            'skills': _str_list(state.get('skills'), 8),
            'requested_skills': requested_skills,
            'route_version': str(state.get('route_version') or ''),
            # T2-6：已写正文状态、版本历史与待确认的换技能请求。
            'body_written': ProductWritingPrepService.has_written_body(state),
            'version_no': max(1, _as_int(state.get('version_no'), 1)),
            'versions': [
                ProductWritingPrepService._version_view(item)
                for item in (state.get('versions') or [])
                if isinstance(item, dict)
            ],
            'switch': ProductWritingPrepService._switch_view(state),
        }

    # ------------------------------------------------------------------ agents
    def _prompt(self, role: str) -> str:
        cached = self._prompt_cache.get(role)
        if cached:
            return cached
        filename = PREP_PROMPT_FILES[role]
        path = prompts_dir() / filename
        if not path.is_file():
            raise ProductWritingPrepError(f'缺少写前角色提示词：{path}')
        text = path.read_text(encoding='utf-8').strip()
        self._prompt_cache[role] = text
        return text

    async def _build_agent_config(self, role: str, prompt: str) -> dict[str, Any]:
        from ..api.http.service.workflow_builder import default_agent

        execution = await self.webchat._execution_context()
        config = await default_agent(self.ap, execution)
        runner_id = str((config.get('runner') or {}).get('id') or '')
        if not runner_id:
            raise ProductWritingPrepError(f'写前角色 {role} 没有可用 Runner')
        values = config.setdefault('runner_config', {}).setdefault(runner_id, {})
        values['prompt'] = [{'role': 'system', 'content': prompt}]
        values['box-enabled'] = False
        values['max-tool-iterations'] = PREP_MAX_TOOL_ITERATIONS.get(role, MAX_AGENT_TOOLS_ITERATIONS)
        values['timeout'] = PREP_AGENT_TIMEOUT_SECONDS
        values['remove-think'] = True
        config['allowed_tools'] = list(PREP_ALLOWED_TOOLS.get(role, ()))
        config['allowed_platform_tools'] = []
        config['allowed_workspace_operations'] = []
        config['max_concurrent_runs'] = 0
        config['prep_version'] = PREP_AGENT_VERSION
        return config

    def _instructions_for(self, config: dict[str, Any]) -> str:
        runner_id = str(((config.get('runner') or {}).get('id')) or '')
        values = (config.get('runner_config') or {}).get(runner_id) if runner_id else {}
        prompt = (values or {}).get('prompt') if isinstance(values, dict) else []
        if isinstance(prompt, list) and prompt:
            return str((prompt[0] or {}).get('content') or '')
        return ''

    async def _upgrade_agent(self, execution, role: str, agent_uuid: str, agent: dict[str, Any]) -> None:
        config = json.loads(json.dumps(agent.get('config') or {}))
        if config.get('prep_version') == PREP_AGENT_VERSION:
            return
        instructions = self._instructions_for(config)
        digest = hashlib.sha256(instructions.encode()).hexdigest()
        legacy = digest in PREP_LEGACY_PROMPT_SHA256.get(role, set())
        if legacy:
            # 只迁移仍是旧默认的角色；保留用户已选的模型和超时。
            runner_id = str(((config.get('runner') or {}).get('id')) or '')
            if runner_id:
                values = config.setdefault('runner_config', {}).setdefault(runner_id, {})
                values['prompt'] = [{'role': 'system', 'content': self._prompt(role)}]
                values['max-tool-iterations'] = PREP_MAX_TOOL_ITERATIONS.get(role, MAX_AGENT_TOOLS_ITERATIONS)
                config['allowed_tools'] = list(PREP_ALLOWED_TOOLS.get(role, ()))
                config['allowed_platform_tools'] = []
                config['allowed_workspace_operations'] = []
        # 无论是否迁移，都记下版本，之后用户再改提示词/工具不会被代码升级覆盖。
        config['prep_version'] = PREP_AGENT_VERSION
        await self.ap.agent_service.update_agent(execution, agent_uuid, {'config': config})

    async def ensure_agents(self) -> dict[str, str]:
        async with self._agent_lock:
            if len(self._agents) == len(PREP_ROLE_ORDER):
                return dict(self._agents)
            execution = await self.webchat._execution_context()
            agents = await self.ap.agent_service.get_agents(execution)
            by_name = {str(item.get('name') or ''): item for item in agents if isinstance(item, dict)}
            for role in PREP_ROLE_ORDER:
                name = PREP_AGENT_NAMES[role]
                item = by_name.get(name)
                if item is not None:
                    agent_uuid = str(item.get('uuid') or item.get('id') or '')
                    self._agents[role] = agent_uuid
                    detailed = await self.ap.agent_service.get_agent(execution, agent_uuid)
                    if detailed:
                        await self._upgrade_agent(execution, role, agent_uuid, detailed)
                    continue
                config = await self._build_agent_config(role, self._prompt(role))
                created = await self.ap.agent_service.create_agent(
                    execution,
                    {
                        'name': name,
                        'description': {
                            'interview': '写作前按 Grill Me 决策树问清需求；不写正文。',
                            'plan': '把已确认需求整理成写作方案；不写正文。',
                            'evidence': '检索可核对证据并列出缺口；不写正文。',
                        }.get(role, ''),
                        'emoji': {'interview': '🎯', 'plan': '🧭', 'evidence': '🔎'}.get(role, '🧩'),
                        'kind': 'agent',
                        'config': config,
                    },
                )
                self._agents[role] = str(created['uuid'])
            return dict(self._agents)

    async def _agent_uuid(self, role: str) -> str:
        agents = await self.ensure_agents()
        value = str(agents.get(role) or '')
        if not value:
            raise ProductWritingPrepError(f'写前角色 {role} 尚未初始化')
        return value

    def _agent_meta(self, role: str, agent: dict[str, Any]) -> dict[str, Any]:
        config = agent.get('config') if isinstance(agent.get('config'), dict) else {}
        runner_id = str(((config.get('runner') or {}).get('id')) or '')
        values = (config.get('runner_config') or {}).get(runner_id) if runner_id else {}
        model = (values or {}).get('model') if isinstance(values, dict) else ''
        if isinstance(model, dict):
            model = model.get('primary')
        prompt = ((values or {}).get('prompt') or []) if isinstance(values, dict) else []
        instructions = ''
        if isinstance(prompt, list) and prompt:
            instructions = str((prompt[0] or {}).get('content') or '')
        return {
            'role': role,
            'label': PREP_LABELS.get(role, role),
            'group': 'prep',
            'instructions': instructions,
            'model_uuid': str(model or ''),
            'tools': list(config.get('allowed_tools') or []),
            'timeout_seconds': _as_int((values or {}).get('timeout'), PREP_AGENT_TIMEOUT_SECONDS),
        }

    async def list_roles(self) -> list[dict[str, Any]]:
        await self.ensure_agents()
        execution = await self.webchat._execution_context()
        agents = await self.ap.agent_service.get_agents(execution)
        by_name = {str(item.get('name') or ''): item for item in agents if isinstance(item, dict)}
        rows = []
        for role in PREP_ROLE_ORDER:
            item = by_name.get(PREP_AGENT_NAMES[role]) or {}
            if not item:
                continue
            uuid_value = str(item.get('uuid') or item.get('id') or '')
            detailed = await self.ap.agent_service.get_agent(execution, uuid_value)
            if detailed:
                rows.append(self._agent_meta(role, detailed))
        return rows

    async def update_role(
        self,
        role: str,
        *,
        instructions: str | None = None,
        model_uuid: str | None = None,
        tools: list[str] | None = None,
        timeout_seconds: int | None = None,
    ) -> dict[str, Any]:
        if role not in PREP_ROLE_ORDER:
            raise ProductWritingPrepError(f'未知写前角色：{role}')
        await self.ensure_agents()
        execution = await self.webchat._execution_context()
        agent_uuid = await self._agent_uuid(role)
        agent = await self.ap.agent_service.get_agent(execution, agent_uuid)
        if not agent:
            raise ProductWritingPrepError(f'写前角色 {role} 的 Agent 不存在')
        config = json.loads(json.dumps(agent.get('config') or {}))
        runner_id = str(((config.get('runner') or {}).get('id')) or '')
        values = config.setdefault('runner_config', {}).setdefault(runner_id, {}) if runner_id else {}
        if instructions is not None:
            prompt = str(instructions).strip()
            if not prompt:
                raise ProductWritingPrepError('角色提示词不能为空')
            if len(prompt) > 30000:
                raise ProductWritingPrepError('角色提示词过长（最多 30000 字）')
            values['prompt'] = [{'role': 'system', 'content': prompt}]
        if model_uuid is not None:
            chosen = str(model_uuid or '').strip()
            if chosen:
                models = await self.ap.llm_model_service.get_llm_models(await self.webchat._request_context())
                if not any(str(item.get('uuid')) == chosen for item in models):
                    raise ProductWritingPrepError('模型不存在')
            values['model'] = {'primary': chosen, 'fallbacks': [], 'reasoning': {}}
        if tools is not None:
            allowed = set(PREP_ALLOWED_TOOLS.get(role, ()))
            cleaned = [str(item) for item in tools if str(item)]
            unknown = [item for item in cleaned if item not in allowed]
            if unknown:
                raise ProductWritingPrepError(f'写前角色不能使用这些工具：{unknown[:3]}')
            config['allowed_tools'] = cleaned
        if timeout_seconds is not None:
            value = max(30, min(1800, _as_int(timeout_seconds, PREP_AGENT_TIMEOUT_SECONDS)))
            values['timeout'] = value
        await self.ap.agent_service.update_agent(execution, agent_uuid, {'config': config})
        refreshed = await self.ap.agent_service.get_agent(execution, agent_uuid)
        return self._agent_meta(role, refreshed or {'config': config})

    # ------------------------------------------------------------------ skills/materials
    async def _skill_context(self, text: str, skill: str, *, include_grilling: bool = False) -> tuple[str, str]:
        if self.skill_preloader is None:
            return '', ''
        blocks: list[str] = []
        reason = ''
        try:
            genre = await self.skill_preloader.prepare(text, kind='docx', explicit=skill)
            if genre.get('text'):
                blocks.append(str(genre['text']))
                reason = str(genre.get('reason') or '')
            if include_grilling:
                grill = await self.skill_preloader.prepare('', explicit=SKILL_ID)
                if grill.get('text'):
                    blocks.append(str(grill['text']))
        except Exception as exc:  # noqa: BLE001 - 缺 Skill 不阻断访谈
            logger.warning('写作访谈 Skill 加载失败：%s', exc)
        return '\n\n'.join(blocks), reason

    async def _material_block(self, conversation: dict[str, Any], materials: Any) -> str:
        parts: list[str] = []
        try:
            material_sid = str(conversation.get('material_sid') or conversation.get('uuid') or '')
            if material_sid:
                block = await asyncio.to_thread(kb_materials.context_block, material_sid)
                if str(block or '').strip():
                    parts.append(str(block).strip())
        except Exception as exc:  # noqa: BLE001
            logger.warning('读取写前会话资料失败：%s', exc)
        extra = _material_text_from_list(materials)
        if extra:
            parts.append(extra)
        return '\n\n'.join(parts)[:MAX_MATERIAL_CHARS]

    # ------------------------------------------------------------------ state
    async def _persist(self, conversation_uuid: str, state: dict[str, Any]) -> None:
        execution = await self.webchat._execution_context()

        def _write_prep(meta: dict[str, Any]) -> dict[str, Any]:
            # S-533：只改 writing_prep 这一个键；pipeline 等其他键由 store
            # 的同一 per-conversation 读改写入口保留，不再整份快照覆盖。
            meta[STATE_KEY] = state
            return meta

        await self.webchat.conversations.update_meta(
            execution.workspace_uuid, conversation_uuid, _write_prep
        )

    def _round_policy(self) -> tuple[int, int]:
        try:
            from .settings.generator import read_product_settings_sync

            values = read_product_settings_sync()
            minimum = _as_int(values.get('prep_min_rounds'), DEFAULT_MIN_ROUNDS)
            maximum = _as_int(values.get('prep_max_rounds'), DEFAULT_MAX_ROUNDS)
        except Exception:  # noqa: BLE001 - 设置读取失败用默认值
            minimum, maximum = DEFAULT_MIN_ROUNDS, DEFAULT_MAX_ROUNDS
        # S-720：默认不强制提问（0 轮）；能查到的/能直接写的请求直接进入成文。
        # 设置里显式配置了最少轮数时仍按配置执行（0~5）。
        minimum = max(0, min(5, minimum))
        maximum = max(1, min(8, maximum))
        if maximum < minimum:
            maximum = minimum
        return minimum, maximum

    @staticmethod
    def _new_state(
        *,
        text: str,
        attachments: list[dict[str, Any]],
        model_uuid: str,
        skill: str,
        requested_skills: list[str] | None = None,
        profile_id: str,
        min_rounds: int,
        max_rounds: int,
    ) -> dict[str, Any]:
        return {
            'prep_id': uuid.uuid4().hex,
            'status': 'interviewing',
            'created_at': _now(),
            'original_text': str(text or ''),
            'attachments': attachments,
            'model_uuid': model_uuid,
            'skill': skill,
            'requested_skills': list(requested_skills or []),
            'profile_id': profile_id,
            'answer_rounds': 0,
            'min_rounds': min_rounds,
            'max_rounds': max_rounds,
            'mode': 'standard',
            'brief': {'task': str(text or '')[:2000]},
            'frontier': [],
            'dialogue': [],
            'timings': {},
            'plan_text': '',
            'route_plan': None,
            'skills': [],
            'route_version': '',
            # T2-6：已写正文后的技能切换必须留痕，旧版本与旧 route_plan 都保留。
            'version_no': 1,
            'versions': [],
            'body_written': False,
            'switch_pending': None,
        }

    async def _append(
        self,
        conversation_uuid: str,
        role: str,
        text: str,
        *,
        attachments: list[dict[str, Any]] | None = None,
    ) -> None:
        execution = await self.webchat._execution_context()
        await self.webchat.conversations.append_message(
            execution.workspace_uuid,
            conversation_uuid,
            role=role,
            content=text,
            attachment_refs=attachments if attachments is not None else [],
            metadata={'source': 'writing_prep'},
        )

    # ------------------------------------------------------------------ model calls
    async def _call_agent(
        self,
        role: str,
        *,
        text: str,
        prompt_extra: str,
        model_uuid: str,
        conversation_id: str,
    ) -> str:
        agent_uuid = await self._agent_uuid(role)
        context = await self.webchat._request_context()
        override = self._prep_call_overrides.pop(conversation_id, None)
        allowed_tools = None
        if isinstance(override, dict) and override.get('allowed_tools') is not None:
            allowed_tools = list(override.get('allowed_tools') or [])
        audit_context = override.get('audit_context') if isinstance(override, dict) else None
        kwargs: dict[str, Any] = {
            'prompt_extra': str(prompt_extra or ''),
            'model_uuid': str(model_uuid or ''),
        }
        if allowed_tools is not None:
            kwargs['allowed_tools'] = allowed_tools

        async def call():
            return await self.ap.agent_service.debug_agent(
                context,
                agent_uuid,
                {
                    'text': str(text or '')[:MAX_INTERVIEW_INPUT],
                    'conversation_id': conversation_id,
                    # Prep 不是要回真实平台消息：用非 message 事件，避免 event_reply 把
                    # 正文（问题/JSON）发进模拟渠道而不作为最终文本返回。
                    'event_type': 'prep.turn',
                },
                **kwargs,
            )

        if isinstance(audit_context, dict) and audit_context:
            from .writing_tool_audit import writing_tool_context

            with writing_tool_context(audit_context):
                result = await call()
        else:
            result = await call()
        return str((result or {}).get('final_text') or '')

    async def _configured_prep_tools(self, role: str) -> list[str]:
        allowed = [str(item) for item in PREP_ALLOWED_TOOLS.get(role, ())]
        try:
            agent_uuid = await self._agent_uuid(role)
            execution = await self.webchat._execution_context()
            agent = await self.ap.agent_service.get_agent(execution, agent_uuid)
            config = (agent or {}).get('config') if isinstance(agent, dict) else {}
            tools = [
                str(item)
                for item in (config or {}).get('allowed_tools') or []
                if str(item) in set(allowed)
            ]
            return tools
        except Exception as exc:  # noqa: BLE001 - 读取不到时退回角色默认只读集
            logger.debug('读取写前角色工具配置失败（%s）：%s', role, exc)
            return allowed

    async def _prep_role_tool_plan(self, state: dict[str, Any], role: str) -> dict[str, Any]:
        from .writing_tools import plugin_runtime_snapshot, role_required_tools, role_tool_plan

        base = await self._configured_prep_tools(role)
        stage = 'A3' if role == 'evidence' else ('A1' if role == 'interview' else 'A2')
        required = role_required_tools(state.get('route_plan'), stage)
        if any(tool not in ROLE_TOOL_NAMES for tool in required):
            snapshot = await plugin_runtime_snapshot(self.ap)
        else:
            snapshot = {'grants': {}, 'plugins': {}, 'runtime': {}}
        return role_tool_plan(
            role,
            base,
            state.get('route_plan'),
            snapshot,
            stage=stage,
            host_tool_names=ROLE_TOOL_NAMES,
            role_host_allowed=set(base),
        )

    # ------------------------------------------------------------------ route_plan
    @staticmethod
    def _route_error_plan(error: str, elapsed_ms: int) -> dict[str, Any]:
        """路由服务异常时不阻断旧写作流程，但要在确认卡上明示兜底。"""

        return {
            'route_version': '',
            'skills': [],
            'missing': [],
            'unbound': [],
            'conflicts': [],
            'needs_clarification': False,
            'fallback': {
                'used': True,
                'role': 'writing',
                'kind': 'route_error',
                'profile_id': 'default',
                'name': '现有默认写作档案',
                'reason': (
                    '技能路由暂不可用，先沿用现有默认写作档案继续；'
                    '可稍后在确认卡调整，或到设置检查技能目录。'
                ),
            },
            'tools_needed': [],
            'source': 'fallback',
            'path': 'error',
            'confidence': 0.0,
            'catalog_snapshot': '',
            'catalog_size': 0,
            'model': {
                'uuid': '',
                'name': '',
                'elapsed_ms': 0,
                'attempts': 0,
                'status': 'not_called',
                'reason': '技能路由不可用',
                'failures': [],
            },
            'fallback_reason': str(error or '')[:300],
            'route_ms': max(0, int(elapsed_ms)),
            'error': str(error or '')[:300],
        }

    async def _build_route_plan(
        self,
        state: dict[str, Any],
        *,
        explicit: list[str] | None = None,
        allow_auto: bool = True,
    ) -> dict[str, Any] | None:
        """读当前目录并路由；只在确认前调用，解释文案不另调模型。"""

        route_service = getattr(self.webchat, 'route', None)
        if route_service is None or not callable(getattr(route_service, 'route', None)):
            return None
        ids = explicit
        if ids is None:
            requested = state.get('requested_skills')
            if isinstance(requested, list):
                ids = [str(item or '').strip() for item in requested if str(item or '').strip()]
            else:
                ids = [str(state.get('skill') or '')] if str(state.get('skill') or '').strip() else []
        started = time.monotonic()
        try:
            plan = await route_service.route(
                state.get('need_brief') if isinstance(state.get('need_brief'), dict) else {},
                text=str(state.get('original_text') or ''),
                model_uuid=str(state.get('model_uuid') or ''),
                explicit=ids or None,
                allow_auto=allow_auto,
            )
        except Exception as exc:  # noqa: BLE001 - 路由失败不能阻断旧的写作准备
            logger.exception('技能路由失败，沿用现有默认写作档案')
            return self._route_error_plan(str(exc), int((time.monotonic() - started) * 1000))
        return plan if isinstance(plan, dict) else None

    async def _manual_skill_problems(self, requested: list[str]) -> list[str]:
        """新请求字段 ``skills`` 的选择校验；旧单选 ``skill`` 保持原兼容路径。"""

        route_service = getattr(self.webchat, 'route', None)
        validator = getattr(route_service, 'validate_explicit', None)
        if not callable(validator):
            return []
        try:
            rows = await validator(requested)
        except Exception as exc:  # noqa: BLE001 - 校验服务失败要给明确反馈
            raise ProductWritingPrepError(f'校验技能选择失败：{str(exc)[:200]}') from exc
        return [str(item) for item in (rows or []) if str(item or '').strip()]

    @staticmethod
    def _store_route_plan(state: dict[str, Any], plan: dict[str, Any]) -> None:
        state['route_plan'] = plan
        state['skills'] = [
            str(item.get('id') or '')
            for item in (plan.get('skills') or [])
            if isinstance(item, dict) and str(item.get('id') or '').strip()
        ]
        state['route_version'] = str(plan.get('route_version') or '')

    @staticmethod
    def _apply_route_task_fields(state: dict[str, Any], route_plan: Any) -> dict[str, Any]:
        next_state = dict(state)
        route_task, route_task_row = task_from_route_plan(
            route_plan, preferred=next_state.get('task_type')
        )
        task = route_task or canonical_task(next_state.get('task_type')) or 'write'
        next_state['task_type'] = task
        next_state['task_package'] = str(
            route_task_row.get('id') or next_state.get('task_package') or ''
        )
        next_state['task_roles'] = list(
            route_task_row.get('roles')
            or TASK_ROLE_SUBSETS.get(task, TASK_ROLE_SUBSETS['write'])
        )
        need = dict(next_state.get('need_brief') or {})
        need_task = dict(need.get('task') or {})
        need_task.update({'id': task, 'name': TASK_LABELS.get(task, task)})
        need['task'] = need_task
        next_state['need_brief'] = need
        next_state['brief'] = brief_with_hard_constraints(
            next_state.get('brief') if isinstance(next_state.get('brief'), dict) else {}, need
        )
        return next_state

    def _apply_route_profile(self, state: dict[str, Any], route_plan: Any) -> dict[str, Any]:
        """换文种后同步 profile/need_brief.genre/brief.doc_type，旧通知档案不再冒充新包。"""

        genre = _route_writing_genre(route_plan)
        if genre is None:
            return state
        family, name = genre
        profile_now = state.get('profile') if isinstance(state.get('profile'), dict) else {}
        profile_id = str(state.get('profile_id') or profile_now.get('id') or '')
        if profile_id == 'polish':
            return state
        current_family = PROFILE_GENRE.get(profile_id, ('', ''))[0]
        if current_family and current_family == family:
            return state
        try:
            profiles = load_profiles()
        except Exception as exc:  # noqa: BLE001 - 换包必须给出可重试错误，不能沿用旧档案
            raise ProductWritingPrepError(f'读取写作档案失败：{str(exc)[:200]}') from exc
        target = _select_route_profile(
            profiles, family, name, str(state.get('original_text') or '')
        )
        if not isinstance(target, dict):
            raise ProductWritingPrepError('没有可用的写作档案，无法按新技能包重建方案')
        next_state = dict(state)
        target_id = str(target.get('id') or '')
        next_state['profile_id'] = target_id
        next_state['profile'] = target
        next_state['profile_name'] = str(target.get('name') or target_id)
        need = dict(next_state.get('need_brief') or {})
        old_genre = need.get('genre') if isinstance(need.get('genre'), dict) else {}
        genre_name = str(target.get('doc') or '').strip() if target_id != 'default' else ''
        genre_name = genre_name or name or str(target.get('doc') or '')
        need['genre'] = {
            'id': family,
            'name': genre_name,
            'confidence': float(old_genre.get('confidence') or 0.85),
        }
        next_state['need_brief'] = need
        brief = dict(next_state.get('brief') or {})
        brief['doc_type'] = genre_name
        next_state['brief'] = brief_with_hard_constraints(brief, need)
        return next_state

    @staticmethod
    def _route_profile_mismatch(profile_id: Any, route_plan: Any) -> bool:
        """当前具体文种档案与路线的新文体家族是否冲突；default/promo/polish 为通用档案。"""

        genre = _route_writing_genre(route_plan)
        if genre is None:
            return False
        family = str(genre[0] or '')
        clean_profile = str(profile_id or '')
        if clean_profile in ('default', 'promo', 'polish'):
            return False
        current_family = PROFILE_GENRE.get(clean_profile, ('', ''))[0]
        return bool(current_family) and current_family != family

    async def _rebuild_route_contract(
        self,
        conversation: dict[str, Any],
        state: dict[str, Any],
        previous_route_plan: Any,
        route_plan: Any,
        *,
        previous_task: Any = '',
    ) -> dict[str, Any]:
        """换包后按新路线重建 profile/task/plan/evidence/plan_text；失败时不返回半成品。"""

        # W-11：换包重建前后都使用同一组硬约束（补进 brief，随新确认卡展示）。
        state = _sync_state_constraints(state)
        profile_now = state.get('profile') if isinstance(state.get('profile'), dict) else {}
        profile_id = state.get('profile_id') or profile_now.get('id') or ''
        if (
            _route_skill_signature(previous_route_plan) == _route_skill_signature(route_plan)
            and not self._route_profile_mismatch(profile_id, route_plan)
        ):
            return state
        old_task = canonical_task(previous_task) or canonical_task(state.get('task_type')) or 'write'
        next_state = self._apply_route_task_fields(state, route_plan)
        next_state = self._apply_route_profile(next_state, route_plan)
        new_task = canonical_task(next_state.get('task_type')) or 'write'
        # 换包重建会重新走方案/证据生成，不再沿用轻量通道标记。
        next_state['mode'] = 'standard'
        if new_task != old_task:
            # 保留既有任务切换口径：审校/修改/润色等任务包变化走确定性计划。
            plan, evidence = _task_fallback_plan(next_state, new_task)
        else:
            need_plan = new_task in ('write', 'revise')
            need_evidence = new_task == 'write'
            if need_plan or need_evidence:
                try:
                    plan, evidence = await self._plan_and_evidence(
                        conversation,
                        next_state,
                        next_state.get('plan_materials') or [],
                        include_plan=need_plan,
                        include_evidence=need_evidence,
                    )
                except ProductWritingPrepError:
                    raise
                except Exception as exc:  # noqa: BLE001 - 失败不持久化，保留旧状态可重试
                    raise ProductWritingPrepError(
                        f'按新技能包重算方案与证据失败，请重试：{str(exc)[:200]}'
                    ) from exc
            else:
                plan, evidence = _task_fallback_plan(next_state, new_task)
        next_state['plan'] = plan
        next_state['evidence'] = evidence
        next_state['plan_text'] = _render_plan_text(
            next_state.get('brief') or {},
            plan,
            evidence,
            task=new_task,
            need_brief=next_state.get('need_brief')
            if isinstance(next_state.get('need_brief'), dict)
            else None,
        )
        return next_state

    # ------------------------------------------------------------------ entry points
    async def run_message(
        self,
        conversation: dict[str, Any],
        text: str,
        *,
        attachments: list[dict[str, Any]] | None = None,
        materials: list[dict[str, Any]] | None = None,
        model_uuid: str = '',
        skill: str = '',
        skills: list[str] | None = None,
        client_msg_id: str = '',
    ) -> AsyncIterator[dict[str, Any]]:
        """Handle one user message in the pre-writing conversation.

        Yields ``{'type': 'progress', ...}`` while working and finally
        ``{'type': 'result', 'text': ..., 'prep': ...}``. Messages are written to
        the product transcript here; no writing case is created before confirm.
        """

        conversation_uuid = str(conversation.get('uuid') or '')
        if not conversation_uuid:
            raise ProductWritingPrepError('缺少会话')
        try:
            client_msg_key = clean_client_msg_id(client_msg_id)
        except ValueError as exc:
            raise ProductWritingPrepError(str(exc)) from exc
        provided_skills: list[str] | None = None
        if skills is not None:
            provided_skills = []
            for value in skills:
                if not isinstance(value, str):
                    raise ProductWritingPrepError('skills 每一项必须是技能 id 字符串')
                skill_id = value.strip()
                if skill_id and skill_id not in provided_skills:
                    provided_skills.append(skill_id)
            if len(provided_skills) > 8:
                raise ProductWritingPrepError('一次最多指定 8 个技能包')
        request_fingerprint = client_msg_fingerprint(
            text=text,
            skills=provided_skills,
            skill=skill,
            attachments=attachments or [],
        )
        async with self._lock(conversation_uuid):
            execution = await self.webchat._execution_context()
            current = await self.webchat.conversations.get(execution.workspace_uuid, conversation_uuid)
            if current is None:
                raise ProductWritingPrepError('会话不存在')
            if provided_skills:
                problems = await self._manual_skill_problems(provided_skills)
                if problems:
                    raise ProductWritingPrepError('；'.join(dict.fromkeys(problems))[:500])
            state = self._state_from_conversation(current)
            # S-513：下一次请求/确认/调整前先对账；只恢复租约已过期的 writing。
            state = await self._reconcile_locked(conversation_uuid, current)
            # S-535：skills=None（请求省略）保持会话原手工选择；显式 [] 才是
            # 改回自动，旧单值 skill 映射为单个手工选择。
            explicit_skill = str(skill or '').strip()
            if provided_skills is not None:
                requested = list(provided_skills)
                selected_skill = (
                    explicit_skill
                    if explicit_skill and explicit_skill in provided_skills
                    else (provided_skills[0] if provided_skills else '')
                )
            elif explicit_skill:
                requested = [explicit_skill]
                selected_skill = explicit_skill
            else:
                requested = self.requested_ids(state)
                selected_skill = str((state or {}).get('skill') or '').strip()
            # S-514：锁内按会话幂等键查已处理消息；重复请求只重放原结果，不推进访谈。
            if client_msg_key and isinstance(state, dict):
                record = self.client_message_record(state, client_msg_key)
                if record is not None:
                    if str(record.get('fingerprint') or '') != request_fingerprint:
                        raise ProductWritingPrepError(CLIENT_MSG_CONFLICT_ERROR)
                    yield {
                        'type': 'result',
                        'text': str(record.get('text') or ''),
                        'prep': self.view(state),
                    }
                    return
            if state and state.get('status') == 'writing':
                raise ProductWritingPrepError('这篇稿正在写作中，等当前流程结束再发')
            if self.has_written_body(state):
                incoming = (
                    list(provided_skills)
                    if provided_skills is not None
                    else ([str(skill).strip()] if str(skill or '').strip() else None)
                )
                code, message = self.switch_guard(state, incoming)
                if code:
                    raise ProductWritingPrepError(message)
            active = self.is_active(state)
            existing_pending = (
                dict(state.get('pending_turn'))
                if active and isinstance(state, dict) and isinstance(state.get('pending_turn'), dict)
                else None
            )
            round_increment = (
                _as_bool(existing_pending.get('round_increment'), True)
                if existing_pending is not None
                else bool(active)
            )
            if active:
                # S-534：本轮不先提交有效轮次；只有访谈/方案/证据整轮成功才提交。
                # rollback 是模型失败/进程重启后仍可重试的失败前状态。
                rollback = dict(state or {})
                rollback['status'] = 'interviewing'
                rollback['ready'] = False
                rollback['answer_rounds'] = _as_int(rollback.get('answer_rounds'), 0)
                # S-563：失败前状态保留旧路由与手工选择，只有本轮成功的
                # 工作副本才清旧路由并在 A1 后重算。
                base_rounds = rollback['answer_rounds']
            else:
                # 旧版本历史不随当前版本未写成而丢失（例如 S-512 修复前遗留的
                # failed+body_written 空正文态）：没有新正文就不归档新版本，但
                # 原有 versions/version_no 必须原样带进新会话状态。
                versions = [
                    dict(item)
                    for item in ((state or {}).get('versions') or [])
                    if isinstance(item, dict)
                ]
                previous_processed = (state or {}).get('processed_messages')
                version_no = max(1, _as_int((state or {}).get('version_no'), 1))
                if state and self.has_written_body(state):
                    versions.append(
                        await self._archive_version(state, current, reason='new_request')
                    )
                    version_no = max(1, _as_int(state.get('version_no'), 1)) + 1
                attachments = list(attachments or [])
                route = self.webchat.router.classify(str(text or ''), attachments)
                spec = await legacy_spec.parse_async(str(text or ''))
                profile = select_profile(
                    load_profiles(),
                    {**spec, **route},
                    str(text or ''),
                    '',
                )
                min_rounds, max_rounds = self._round_policy()
                state = self._new_state(
                    text=text,
                    attachments=attachments,
                    model_uuid=str(model_uuid or ''),
                    skill=str(selected_skill or ''),
                    requested_skills=requested,
                    profile_id=str(profile.get('id') or ''),
                    min_rounds=min_rounds,
                    max_rounds=max_rounds,
                )
                state['versions'] = versions
                state['version_no'] = version_no
                if isinstance(previous_processed, dict) and previous_processed:
                    # 新写作周期仍保留本会话的幂等记录，旧键网络重试不会变成新一轮。
                    state['processed_messages'] = copy.deepcopy(previous_processed)
                state['profile_name'] = str(profile.get('name') or profile.get('id') or '')
                state['profile'] = profile
                if str(profile.get('id') or '') == 'promo':
                    state['brief']['doc_type'] = str(profile.get('doc') or '对外介绍')
                state['task_type'] = _seed_task_type(profile, spec.get('task_type') or '')
                state['need_brief'] = _seed_need_brief(profile, brief=state['brief'], spec=spec)
                rollback = state
                base_rounds = 0
            incoming_attachments = list(attachments or [])
            pending_attachments = (
                list(existing_pending.get('attachments') or [])
                if existing_pending is not None
                else []
            )
            same_pending = bool(
                existing_pending is not None
                and str(existing_pending.get('text') or '') == str(text or '')
                # 本次没带附件可沿用 pending；带了附件则必须与 pending 语义一致才算同一轮。
                and (
                    not incoming_attachments
                    or _same_attachments(pending_attachments, incoming_attachments)
                )
            )
            if existing_pending is not None:
                pending = dict(existing_pending)
                pending['round_increment'] = round_increment
                if not same_pending:
                    pending['text'] = str(text or '')
                    pending['attachments'] = incoming_attachments
                    pending['transcript_appended'] = False
            else:
                pending = {
                    'text': str(text or ''),
                    'attachments': incoming_attachments,
                    'round_increment': round_increment,
                    'created_at': _now(),
                    'transcript_appended': False,
                }
            rollback['pending_turn'] = pending
            turn_attachments = incoming_attachments
            if same_pending and not turn_attachments:
                turn_attachments = [
                    dict(row)
                    for row in (pending.get('attachments') or [])
                    if isinstance(row, dict)
                ]
            if not _as_bool(pending.get('transcript_appended'), False):
                await self._append(
                    conversation_uuid,
                    'user',
                    str(text or ''),
                    attachments=turn_attachments,
                )
                pending['transcript_appended'] = True
            # 工作副本带上本轮有效轮次（成功时提交）；失败只落盘 rollback。
            work = copy.deepcopy(rollback)
            if active:
                # 成功提交前清过期路由；rollback 仍保留失败前的 route_plan/skills。
                work['route_plan'] = None
                work['skills'] = []
                work['route_version'] = ''
                work['requested_skills'] = list(requested)
                work['skill'] = selected_skill
            work['answer_rounds'] = base_rounds + (1 if round_increment else 0)
            work, switched_to_intro = _maybe_switch_to_intro(work, str(text or ''))
            if switched_to_intro:
                logger.info('访谈方向切换为对外介绍：%s', work.get('profile_id'))
            # 旧会话没有 need_brief/task_type 时，从旧 brief + 档案补出默认值；
            # 有值则保持，旧流程仍读旧 brief，不迁移历史数据。
            profile_now = work.get('profile') if isinstance(work.get('profile'), dict) else {}
            work_need = work.get('need_brief') if isinstance(work.get('need_brief'), dict) else {}
            work_task = work_need.get('task') if isinstance(work_need.get('task'), dict) else {}
            task_hint = work.get('task_type') or work_task.get('id')
            work['task_type'] = _seed_task_type(profile_now, previous=task_hint)
            work_brief = work.get('brief') if isinstance(work.get('brief'), dict) else {}
            work['need_brief'] = _normalize_need_brief(
                work.get('need_brief'),
                profile=profile_now,
                brief=work_brief,
                task_type=work['task_type'],
            )
            work['brief'] = brief_with_hard_constraints(work_brief, work['need_brief'])
            work['answer_rounds'] = base_rounds + (1 if round_increment else 0)
            if model_uuid:
                work['model_uuid'] = str(model_uuid)
            work['status'] = 'interviewing'
            work['ready'] = False
            yield {'type': 'progress', 'text': '需求访谈官正在整理本轮问题…'}
            yield {
                'type': 'role_progress',
                'role': 'interview',
                'label': PREP_LABELS['interview'],
                'state': 'started',
            }
            t0 = time.monotonic()
            # 先把可重试的失败前状态落盘：模型异常/进程重启后轮次不变、回答仍在。
            await self._persist(conversation_uuid, rollback)
            try:
                visible, next_state = await self._interview_turn(
                    current,
                    work,
                    str(text or ''),
                    turn_attachments,
                    materials or [],
                    force_close=switched_to_intro,
                )
            except Exception:
                try:
                    await self._persist(conversation_uuid, rollback)
                except Exception:  # noqa: BLE001 - 回滚写失败不能掩盖原始模型错误
                    logger.exception('写作访谈失败后回滚状态写入失败')
                raise
            state = next_state
            state.pop('pending_turn', None)
            interview_elapsed_ms = int((time.monotonic() - t0) * 1000)
            state.setdefault('timings', {})['interview_turn_ms'] = interview_elapsed_ms

            ready = _as_bool(state.get('ready'))
            answer_rounds = _as_int(state.get('answer_rounds'), 0)
            min_rounds = _as_int(state.get('min_rounds'), DEFAULT_MIN_ROUNDS)
            max_rounds = _as_int(state.get('max_rounds'), DEFAULT_MAX_ROUNDS)
            # 用户回答不足最少轮数时，只要没有必须问的决策，就用一次“确认理解”
            # 收尾；这是后端兜底，不依赖模型每次都严格守轮数。
            interview_task_now = canonical_task(state.get('task_type')) or 'write'
            # S-724：用户 2026-12-28 再次反馈“明确的通知也要追问地点/议题”。
            # 提示词已写明但不稳定，后端加确定性闸门：首轮、写正文、请求已够
            # 具体（>=12 字或带材料）时，忽略模型的追问，直接按现有 brief
            # 进入轻量成文；缺口仍留在 open_questions，确认卡里可改。
            if (
                not ready
                and answer_rounds == 0
                and min_rounds == 0
                and interview_task_now == 'write'
                and _actionable_writing_request(
                    state.get('original_text') or text, turn_attachments
                )
            ):
                logger.info('首轮可行动写作请求，忽略访谈追问并进入轻量通道：%s', state.get('prep_id'))
                ready = True
                visible = ''
                state['ready'] = True
                state['frontier'] = []
                state['mode'] = 'quick'
                dialogue = [
                    item for item in (state.get('dialogue') or []) if isinstance(item, dict)
                ]
                if dialogue and dialogue[-1].get('role') == 'assistant':
                    dialogue.pop()
                state['dialogue'] = dialogue
            if (
                ready
                and answer_rounds < min_rounds
                and interview_task_now == 'write'
            ):
                ready = False
                state['mode'] = 'standard'
                forced = '在整理方案前，再确认一下：以上需求理解是否准确？回“是”按此整理，或直接说要改的地方。'
                visible = (visible + '\n\n' if visible else '') + forced
                state['frontier'] = ['确认以上需求理解和关键假设']
            if answer_rounds >= max_rounds and not ready:
                ready = True
                state['brief'] = _normalize_brief(
                    {
                        **(state.get('brief') or {}),
                        'open_questions': _str_list(state.get('frontier'), 8),
                    },
                    state.get('brief') if isinstance(state.get('brief'), dict) else None,
                )
                visible = ''
            state['ready'] = ready
            state['status'] = 'interviewing'
            state['dialogue'] = self._append_dialogue(state.get('dialogue'), 'assistant', visible or '')
            if not ready:
                yield {
                    'type': 'role_progress',
                    'role': 'interview',
                    'label': PREP_LABELS['interview'],
                    'state': 'waiting',
                    'elapsed_ms': interview_elapsed_ms,
                }
                state['frontier'] = _str_list(state.get('frontier'), 12)
                await self._append(conversation_uuid, 'assistant', visible or '请继续回答上面的问题。')
                if client_msg_key:
                    self.remember_client_message(
                        state,
                        client_msg_key,
                        request_fingerprint,
                        visible or '请继续回答上面的问题。',
                    )
                await self._persist(conversation_uuid, state)
                yield {'type': 'result', 'text': visible or '请继续回答上面的问题。', 'prep': self.view(state)}
                return
            yield {
                'type': 'role_progress',
                'role': 'interview',
                'label': PREP_LABELS['interview'],
                'state': 'completed',
                'elapsed_ms': interview_elapsed_ms,
            }

            # T2-4：A1 访谈完成、进入 A2/A3 前路由一次；只新增 route_plan，
            # 不改现有的方案/证据提示词与写入逻辑。解释由确定性数据生成。
            route_plan = await self._build_route_plan(state)
            if route_plan is not None:
                self._store_route_plan(state, route_plan)
                if state.get('requested_skills'):
                    writing = next(
                        (
                            item
                            for item in route_plan.get('skills') or []
                            if isinstance(item, dict) and item.get('role') == 'writing'
                        ),
                        None,
                    )
                    state['skill'] = str((writing or {}).get('id') or '')
                # W-51 / S-565：首轮显式技能（论文等）的路由家族可能和文本启发式
                # 选出的旧公文档案冲突；在方案/证据与确认卡生成前按路线家族对齐，
                # 与换包重算同一规则，避免首轮确认时因档案不一致被拒绝。
                state = self._apply_route_profile(state, route_plan)

            # T3-3：已选任务包决定写前角色子集；write 仍跑 A2+A3，修改只跑
            # A2，审校/润色直接进入轻量确认；A1 始终先做需求澄清。
            route_task, route_task_row = task_from_route_plan(
                route_plan, preferred=state.get('task_type')
            )
            prep_task = route_task or canonical_task(state.get('task_type')) or 'write'
            state['task_type'] = prep_task
            state['task_package'] = str(
                route_task_row.get('id') or state.get('task_package') or ''
            )
            state['task_roles'] = list(
                route_task_row.get('roles')
                or TASK_ROLE_SUBSETS.get(prep_task, TASK_ROLE_SUBSETS['write'])
            )
            need = dict(state.get('need_brief') or {})
            need_task = dict(need.get('task') or {})
            need_task.update({'id': prep_task, 'name': TASK_LABELS.get(prep_task, prep_task)})
            need['task'] = need_task
            state['need_brief'] = need
            state['brief'] = brief_with_hard_constraints(
                state.get('brief') if isinstance(state.get('brief'), dict) else {}, need
            )
            # S-720：轻量通道只在「模型判断信息已够 + 首轮直接 ready + 没向用户
            # 提问 + 仍是写正文任务」时生效；需要完整方案/证据的请求照常走完整链。
            quick = (
                str(state.get('mode') or '') == 'quick'
                # answer_rounds 记录的是用户回答轮数；首轮直接 ready 时为 0。
                and _as_int(state.get('answer_rounds'), 0) == 0
                and prep_task == 'write'
            )
            state['mode'] = 'quick' if quick else 'standard'
            need_plan = prep_task in ('write', 'revise') and not quick
            need_evidence = prep_task == 'write' and not quick

            # 需求清空：方案与证据并行；不再询问、不提前写正文。
            state['status'] = 'planning'
            # 不提交 planning/有效轮次：方案或证据失败时数据库仍是可重试的 rollback。
            if route_plan is not None:
                yield {'type': 'route_plan', 'route_plan': route_plan}
                yield {'type': 'writing_prep', 'prep': self.view(state)}
            progress_text = {
                'write': '已理解需求，正在整理成文要点…'
                if quick
                else '方案架构师与证据资料官正在并行准备…',
                'revise': '方案架构师正在整理修改方案…',
                'review': '审校任务不需要重新写方案，准备确认审校范围…',
                'polish': '润色任务不需要重新写方案，准备确认润色范围…',
            }.get(prep_task, '准备确认…')
            yield {'type': 'progress', 'text': progress_text}
            t1 = time.monotonic()
            active_prep_roles = [
                role
                for role, enabled in (('plan', need_plan), ('evidence', need_evidence))
                if enabled
            ]
            for role in ('plan', 'evidence'):
                if role not in active_prep_roles:
                    yield {
                        'type': 'role_progress',
                        'role': role,
                        'label': PREP_LABELS[role],
                        'state': 'skipped',
                    }
            for role in ('plan', 'evidence'):
                if role not in active_prep_roles:
                    continue
                yield {
                    'type': 'role_progress',
                    'role': role,
                    'label': PREP_LABELS[role],
                    'state': 'started',
                }
            try:
                if quick:
                    # 轻量通道：不调方案官/证据官，用文种配置生成最小方案卡。
                    plan, evidence = _quick_plan(state)
                elif active_prep_roles:
                    plan, evidence = await self._plan_and_evidence(
                        current,
                        state,
                        materials or [],
                        include_plan=need_plan,
                        include_evidence=need_evidence,
                    )
                else:
                    plan, evidence = _task_fallback_plan(state, prep_task)
            except Exception:
                plan_elapsed_ms = int((time.monotonic() - t1) * 1000)
                for role in ('plan', 'evidence'):
                    if role not in active_prep_roles:
                        continue
                    yield {
                        'type': 'role_progress',
                        'role': role,
                        'label': PREP_LABELS[role],
                        'state': 'failed',
                        'elapsed_ms': plan_elapsed_ms,
                }
                # S-534：整轮未成功，回滚到失败前状态（轮次不变、本轮回答留在 pending 中），
                # 重试时重新访谈/整理方案，不把状态卡在 planning。
                try:
                    await self._persist(conversation_uuid, rollback)
                except Exception:  # noqa: BLE001 - 回滚写失败不能掩盖原始模型错误
                    logger.exception('方案/证据失败后回滚状态写入失败')
                raise
            plan_elapsed_ms = int((time.monotonic() - t1) * 1000)
            for role in ('plan', 'evidence'):
                if role not in active_prep_roles:
                    continue
                yield {
                    'type': 'role_progress',
                    'role': role,
                    'label': PREP_LABELS[role],
                    'state': 'completed',
                    'elapsed_ms': plan_elapsed_ms,
                }
            state['plan'] = plan
            state['evidence'] = evidence
            state['plan_text'] = _render_plan_text(
                state.get('brief') or {},
                plan,
                evidence,
                task=prep_task,
                need_brief=state.get('need_brief')
                if isinstance(state.get('need_brief'), dict)
                else None,
                quick=quick,
            )
            # W-52 / S-564：方案/证据成功后，把本轮实际使用的临时 materials
            # 以有上限的纯文本快照随 prep state 落库；换包重算走同一份输入。
            # view()/confirm 的 prep_payload 不包含该字段，不向客户端回显原文。
            state['plan_materials'] = (
                _snapshot_plan_materials(materials) if active_prep_roles else []
            )
            state['status'] = 'awaiting_confirm'
            state['timings']['plan_evidence_ms'] = int((time.monotonic() - t1) * 1000)
            state['frontier'] = []
            await self._append(conversation_uuid, 'assistant', state['plan_text'])
            if client_msg_key:
                self.remember_client_message(
                    state,
                    client_msg_key,
                    request_fingerprint,
                    state['plan_text'],
                )
            await self._persist(conversation_uuid, state)
            yield {'type': 'result', 'text': state['plan_text'], 'prep': self.view(state)}
            return

    @staticmethod
    def _append_dialogue(rows: Any, role: str, text: str) -> list[dict[str, Any]]:
        out = [item for item in (rows if isinstance(rows, list) else []) if isinstance(item, dict)]
        if str(text or '').strip():
            out.append({'role': role, 'text': _clean_visible(text, 4000)})
        # max_rounds 最高 8 轮（约 16 条问答）；保留 32 条给 A1 连续上下文，
        # 不再只有 4 轮就丢掉用户已经确认的早期约束。
        return out[-32:]

    async def _interview_turn(
        self,
        conversation: dict[str, Any],
        state: dict[str, Any],
        user_text: str,
        attachments: list[dict[str, Any]],
        materials: list[dict[str, Any]],
        *,
        force_close: bool = False,
    ) -> tuple[str, dict[str, Any]]:
        skill_block, _reason = await self._skill_context(
            str(state.get('original_text') or user_text), str(state.get('skill') or ''), include_grilling=True
        )
        material_block = await self._material_block(conversation, materials)
        try:
            from kb_core.library_overview import build_overview

            knowledge_overview = build_overview()
        except Exception:  # noqa: BLE001 - 概览失败不能阻断访谈
            logger.warning('读取知识库概览失败，访谈不带概览继续')
            knowledge_overview = ''
        prompt_extra = '\n\n'.join(
            part for part in (knowledge_overview, skill_block, material_block) if part
        )
        profile = state.get('profile') if isinstance(state.get('profile'), dict) else {}
        profile_line = (
            f'【文种配置】{profile.get("name") or profile.get("id") or ""}；'
            f'章节：{"、".join(profile.get("sections") or [])}'
        )
        rows = _dialogue_lines(state)
        prior_frontier = _str_list(state.get('frontier'), 12)
        accept_hint = ''
        accepted_previous = bool(prior_frontier and is_accept_text(user_text))
        if accepted_previous:
            accept_hint = (
                '\n【用户已整体接受上一轮推荐】把上一轮推荐答案全部落入 brief，'
                '置 ready=true，不要再提问；只有用户明确提出的新方向才保留为待确认。'
            )
        if force_close:
            accept_hint += (
                '\n【用户已把方向改为对外介绍】本轮直接按“对外介绍”收尾：'
                '把用户新给的要求落入 brief，置 ready=true，不要再向用户提问；'
                '事实性缺口记入 open_questions，交由方案/证据环节处理。'
            )
        interview_task = canonical_task(state.get('task_type')) or 'write'
        task_hint = ''
        if interview_task != 'write':
            task_hint = (
                f'\n【任务类型】{TASK_LABELS.get(interview_task, interview_task)}；'
                '这是基于已有原稿的任务，只做轻量确认（修改目标、约束、不可动项），'
                '最多确认一轮，不要重做完整需求访谈，不要追问文种骨架或重写需求单；'
                '把原稿与不可动项保留在 brief 里。若对话中还没有原稿正文，必须先向用户要原稿，'
                '置 ready=false；不能把“请审校/修改/润色”这句请求本身当成原稿。'
            )
        prompt = '\n\n'.join(
            [
                '【本轮写作访谈输入】',
                f'【原始写作请求】\n{state.get("original_text") or ""}',
                profile_line,
                f'【已完成问答轮次】{_as_int(state.get("answer_rounds"), 0)}'
                f'（最少 {_as_int(state.get("min_rounds"), DEFAULT_MIN_ROUNDS)} 轮，'
                f'最多 {_as_int(state.get("max_rounds"), DEFAULT_MAX_ROUNDS)} 轮）',
                '【当前需求单】\n' + json.dumps(state.get('brief') or {}, ensure_ascii=False),
                '【最近问答】\n' + rows,
                f'【本轮用户输入】\n{user_text}',
                accept_hint,
                task_hint,
                '【本轮判断】先按【知识库概览】与角色规则查资料；信息已够就直接 '
                'ready=true、mode=quick 且不要提问；确有查不到且会写偏的阻断问题才提问，'
                '提问时 mode=standard。',
                '请继续按角色规则访谈；只输出问题或收尾说明，并在末尾附【访谈状态】JSON。',
            ]
        )
        model_uuid = str(state.get('model_uuid') or '')
        conversation_id = f'prep:{state.get("prep_id")}:{uuid.uuid4().hex}'
        raw = await self._call_agent(
            'interview',
            text=prompt,
            prompt_extra=prompt_extra,
            model_uuid=model_uuid,
            conversation_id=conversation_id,
        )
        visible, parsed = parse_state(raw)
        if parsed is None:
            # 一次修复调用：只补状态，不重复问用户；避免偶发格式问题卡住访谈。
            repair = await self._call_agent(
                'interview',
                text=prompt,
                prompt_extra=prompt_extra
                + '\n\n【格式修复】上一次回复没有给出合法的【访谈状态】JSON。'
                  '请基于上面已经给出的原始请求、当前需求单和最近问答，只补输出'
                  '【访谈状态】和合法 JSON；不要重复问题，不要遗漏已确认的决定。',
                model_uuid=model_uuid,
                conversation_id=f'prep:{state.get("prep_id")}:{uuid.uuid4().hex}',
            )
            repaired_visible, parsed = parse_state(repair)
            if parsed is None:
                raise ProductWritingPrepError('访谈官没有返回可读取的访谈状态，请重试')
            if not visible.strip():
                visible = repaired_visible
        # 状态块是隐藏协议；模型偶尔会把“已附上状态块/已发送需求单”写进正文。
        # 这些是协议元叙述，不是用户问题，去掉以免误导。
        meta_tokens = ('【访谈状态】', '访谈状态块', '状态块', 'ready=true', '最终需求单已发送', '已发送给用户')
        visible = '\n'.join(
            line for line in visible.splitlines() if not any(token in line for token in meta_tokens)
        ).strip()
        brief = _normalize_brief(
            parsed.get('brief'), state.get('brief') if isinstance(state.get('brief'), dict) else None
        )
        ready = _as_bool(parsed.get('ready'))
        frontier = _str_list(parsed.get('frontier'), 12)
        profile = state.get('profile') if isinstance(state.get('profile'), dict) else {}
        raw_need = parsed.get('need_brief')
        if raw_need is None and isinstance(parsed.get('brief'), dict):
            raw_need = parsed['brief'].get('need_brief')
        task_hint = parsed.get('task_type')
        if not task_hint and isinstance(raw_need, dict):
            task_hint = raw_need.get('task')
        if not task_hint and isinstance(parsed.get('brief'), dict):
            task_hint = parsed['brief'].get('task_type')
        task_type = (
            _canonical_task_type(task_hint)
            or _canonical_task_type(state.get('task_type'))
            or _seed_task_type(profile)
        )
        need_brief = _normalize_need_brief(
            raw_need,
            state.get('need_brief') if isinstance(state.get('need_brief'), dict) else None,
            profile=profile,
            brief=brief,
            task_type=task_type,
        )
        # A1 在“按推荐”续答时可能只回空 domains；那表示未改变，不是清除。
        # 用户明确换领域时不会走 ACCEPT_RE，故不会把明确的清空又补回来。
        previous_need = state.get('need_brief') if isinstance(state.get('need_brief'), dict) else {}
        if accepted_previous and not need_brief.get('domains'):
            inherited = [dict(item) for item in (previous_need.get('domains') or []) if isinstance(item, dict)]
            if inherited:
                need_brief['domains'] = inherited[:3]
        # A1 的最终文种/读者/格式同步回旧需求单，旧方案/证据/确认卡继续可读。
        genre_name = str((need_brief.get('genre') or {}).get('name') or '').strip()
        if genre_name:
            brief['doc_type'] = genre_name
        if need_brief.get('audience'):
            brief['audience'] = str(need_brief['audience'])
        if need_brief.get('format'):
            brief['format'] = str(need_brief['format'])
        # W-11：A1 确认的硬约束同步回 brief（canonical constraints，去重），
        # 供 A2/A3 上下文、确认卡与后续写手/审校实际 prompt 共用同一组约束。
        brief = brief_with_hard_constraints(brief, need_brief)
        if str(profile.get('id') or state.get('profile_id') or '') == 'promo':
            visible = clean_public_product_names(visible)
            brief = clean_public_product_names(brief)
            frontier = clean_public_product_names(frontier)
            need_brief = clean_public_product_names(need_brief)
        state = dict(state)
        state['brief'] = brief
        state['frontier'] = frontier
        state['ready'] = ready
        state['task_type'] = task_type
        state['need_brief'] = need_brief
        raw_mode = str(parsed.get('mode') or '').strip().lower()
        state['mode'] = (
            'quick'
            if raw_mode == 'quick' and ready and not frontier and not accepted_previous
            and not force_close
            else 'standard'
        )
        if force_close:
            # 用户改口成对外介绍时，本轮就是确认轮：模型即使又列了问题，
            # 也不能让用户再答一轮；直接进入方案/证据，缺口交给方案卡提示。
            state['ready'] = True
            state['mode'] = 'standard'
            state['frontier'] = []
            visible = ''
        state['dialogue'] = self._append_dialogue(state.get('dialogue'), 'user', user_text)
        # 将模型给出的可见文字交给调用方写 transcript。
        return _clean_visible(visible), state

    async def _plan_and_evidence(
        self,
        conversation: dict[str, Any],
        state: dict[str, Any],
        materials: list[dict[str, Any]],
        *,
        include_plan: bool = True,
        include_evidence: bool = True,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        brief = state.get('brief') if isinstance(state.get('brief'), dict) else {}
        need_brief = state.get('need_brief') if isinstance(state.get('need_brief'), dict) else {}
        # W-11：方案/证据必须看到与确认卡、写手同一组硬约束（旧状态也在内存补齐）。
        brief = brief_with_hard_constraints(brief, need_brief)
        hard_constraints = [
            str(item) for item in (brief.get('constraints') or []) if str(item).strip()
        ]
        profile = state.get('profile') if isinstance(state.get('profile'), dict) else {}
        material_block = await self._material_block(conversation, materials)
        genre_block, _ = await self._skill_context(
            str(state.get('original_text') or ''), str(state.get('skill') or ''), include_grilling=False
        )
        try:
            from kb_core.library_overview import build_overview

            overview_block = build_overview()
        except Exception:  # noqa: BLE001 - 概览失败不阻断方案/证据
            logger.warning('读取知识库概览失败，方案/证据不带概览继续')
            overview_block = ''
        plan_prompt_extra = '\n\n'.join(part for part in (overview_block, genre_block) if part)
        model_uuid = str(state.get('model_uuid') or '')
        prep_id = str(state.get('prep_id') or '')
        evidence_plan: dict[str, Any] = {}
        evidence_conversation_id = f'prep:{prep_id}:evidence:{uuid.uuid4().hex}'
        evidence_override: dict[str, Any] | None = None
        if include_evidence:
            evidence_plan = await self._prep_role_tool_plan(state, 'evidence')
            plugin_denied = [
                row
                for row in evidence_plan.get('denied') or []
                if str(row.get('reason') or '')
                not in {'host_not_selected', 'host_role_blocked'}
            ]
            if evidence_plan.get('plugin') or plugin_denied:
                try:
                    execution = await self.webchat._execution_context()
                    from .writing_tool_audit import record_tool_plan

                    record_tool_plan(
                        self.ap,
                        execution,
                        {'evidence': evidence_plan},
                        run_id=prep_id,
                        conversation_id=str(conversation.get('uuid') or ''),
                    )
                except Exception as exc:  # noqa: BLE001 - 审计失败不阻断写前准备
                    logger.warning('写前 A3 工具授权审计失败：%s', exc)
            readiness = build_readiness(
                tool_snapshot={'roles': {'evidence': evidence_plan}},
            )
            if readiness['blocking']:
                raise ProductWritingPrepReadinessError(readiness['summary'], readiness)
        plan_context = {
            'brief': brief,
            'profile': profile,
            'user_materials': material_block,
        }
        if hard_constraints:
            plan_context['hard_constraints'] = hard_constraints
        if str(state.get('base_draft') or '').strip():
            base_draft_full = str(state.get('base_draft') or '')
            plan_context['base_draft'] = bounded_preview(
                base_draft_full, limit=16000, label='原稿'
            )
            if len(base_draft_full) > 16000:
                plan_context['base_draft_chars'] = len(base_draft_full)
                plan_context['base_draft_is_preview'] = True
        if isinstance(state.get('review_context'), dict) and state['review_context']:
            plan_context['review_context'] = state['review_context']
        plan_user = (
            '请基于以下输入完成方案：\n'
            + json.dumps(plan_context, ensure_ascii=False, indent=1)
        )
        evidence_brief = dict(brief) if isinstance(brief, dict) else {}
        evidence_brief['evidence_queries'] = _str_list(evidence_brief.get('evidence_queries'), 4)
        retrieval_scope = domain_retrieval_scope(state.get('route_plan'))
        evidence_context = {
            'brief': evidence_brief,
            'profile': profile,
            'user_materials': material_block,
            'search_budget': 4,
            'retrieval_scope': retrieval_scope,
        }
        if hard_constraints:
            evidence_context['hard_constraints'] = hard_constraints
        evidence_user = (
            '请基于以下输入整理证据；按 retrieval_scope 的 kb_scope/preferred_sources '
            '检索和给来源，内部知识库优先、外部来源只补证；最多 4 次检索、只做一轮工具调用，'
            '然后立即输出 JSON：\n'
            + json.dumps(evidence_context, ensure_ascii=False, indent=1)
        )
        plan_text = '{}'
        evidence_text = '{}'
        if include_evidence and evidence_plan.get('plugin'):
            evidence_override = {
                'allowed_tools': list(evidence_plan.get('allowed') or []),
                'audit_context': {
                    'run_id': prep_id,
                    'role': 'evidence',
                    'role_stage': 'A3',
                    'case_id': '',
                    'conversation_id': str(conversation.get('uuid') or ''),
                },
            }
            self._prep_call_overrides[evidence_conversation_id] = evidence_override
        try:
            if include_plan and include_evidence:
                plan_text, evidence_text = await asyncio.gather(
                    self._call_agent(
                        'plan',
                        text=plan_user,
                        prompt_extra=plan_prompt_extra,
                        model_uuid=model_uuid,
                        conversation_id=f'prep:{prep_id}:plan:{uuid.uuid4().hex}',
                    ),
                    self._call_agent(
                        'evidence',
                        text=evidence_user,
                        prompt_extra=overview_block,
                        model_uuid=model_uuid,
                        conversation_id=evidence_conversation_id,
                    ),
                )
            elif include_plan:
                plan_text = await self._call_agent(
                    'plan',
                    text=plan_user,
                    prompt_extra=plan_prompt_extra,
                    model_uuid=model_uuid,
                    conversation_id=f'prep:{prep_id}:plan:{uuid.uuid4().hex}',
                )
            elif include_evidence:
                evidence_text = await self._call_agent(
                    'evidence',
                    text=evidence_user,
                    prompt_extra=overview_block,
                    model_uuid=model_uuid,
                    conversation_id=evidence_conversation_id,
                )
        finally:
            if evidence_override is not None:
                self._prep_call_overrides.pop(evidence_conversation_id, None)
        plan = _parse_json_object(plan_text) if include_plan else {}
        evidence = _parse_json_object(evidence_text) if include_evidence else {}
        if not isinstance(plan, dict):
            logger.warning('方案官返回无法解析的 JSON，尾部：%s', plan_text[-600:])
            raise ProductWritingPrepError('方案官没有返回可解析的方案 JSON，请重试')
        if include_evidence and not isinstance(evidence, dict):
            logger.warning('证据官返回无法解析的 JSON，尾部：%s', evidence_text[-600:])
            raise ProductWritingPrepError('证据官没有返回可解析的证据 JSON，请重试')
        if include_plan:
            plan = _sanitize_promo_plan(plan, profile)
            plan.setdefault('sections', [])
        else:
            plan = {}
        evidence = dict(evidence or {})
        evidence.setdefault('items', [])
        evidence.setdefault('gaps', [])
        if include_evidence:
            evidence['retrieval_scope'] = retrieval_scope
        return plan, evidence

    # ------------------------------------------------------------------ confirm / finish
    async def confirm(self, conversation: dict[str, Any]) -> dict[str, Any]:
        conversation_uuid = str(conversation.get('uuid') or '')
        async with self._lock(conversation_uuid):
            execution = await self.webchat._execution_context()
            current = await self.webchat.conversations.get(execution.workspace_uuid, conversation_uuid)
            state = self._state_from_conversation(current)
            # S-513：租约过期的 writing 先恢复为可确认状态，再校验/确认。
            state = await self._reconcile_locked(conversation_uuid, current)
            if not state or state.get('status') != 'awaiting_confirm':
                raise ProductWritingPrepError('当前还没有待确认的写作方案')
            # W-11：旧会话确认前补齐 need_brief/brief 的硬约束（只做前进兼容，
            # 随本次确认落库；不批量改写历史，没有约束时不伪造）。
            state = _sync_state_constraints(state)
            if not isinstance(state.get('brief'), dict) or not isinstance(state.get('plan'), dict):
                raise ProductWritingPrepError('需求单或方案不完整，不能开始写作')
            profile_now = state.get('profile') if isinstance(state.get('profile'), dict) else {}
            if self._route_profile_mismatch(
                state.get('profile_id') or profile_now.get('id') or '',
                state.get('route_plan'),
            ):
                raise ProductWritingPrepError(
                    '当前写作档案与已选技能包不一致，请重新调整技能后确认'
                )
            state = dict(state)
            confirmed_at = _now()
            # T3-6：确认后若在调用模型前因缺技能包/缺工具停住，要能退回确认卡重试，
            # 不能把这次未开始的运行记成已写正文。这里记下确认前的状态用于回滚。
            # S-512：同时快照正文/交付物/任务上下文，成稿前普通失败回退时不能
            # 丢掉上一版真正正文，也不能留下本轮半成品 case/outputs。
            previous_task_context = state.get('task_context')
            state['_confirm_retry'] = {
                'body_written': bool(state.get('body_written')),
                'confirmed_at': str(state.get('confirmed_at') or ''),
                'finished_at': str(state.get('finished_at') or ''),
                'case_id': str(state.get('case_id') or ''),
                'last_body': str(state.get('last_body') or ''),
                'outputs': [
                    dict(row)
                    for row in (state.get('outputs') or [])
                    if isinstance(row, dict)
                ],
                'task_context': json.loads(json.dumps(previous_task_context, ensure_ascii=False))
                if isinstance(previous_task_context, dict)
                else None,
                'last_task': str(state.get('last_task') or ''),
            }
            route_task, route_task_row = task_from_route_plan(
                state.get('route_plan'), preferred=state.get('task_type')
            )
            task = route_task or canonical_task(state.get('task_type')) or 'write'
            state['task_type'] = task
            state['task_package'] = str(route_task_row.get('id') or state.get('task_package') or '')
            state['task_roles'] = list(
                route_task_row.get('roles')
                or state.get('task_roles')
                or TASK_ROLE_SUBSETS.get(task, TASK_ROLE_SUBSETS['write'])
            )
            need = dict(state.get('need_brief') or {})
            need_task = dict(need.get('task') or {})
            need_task.update({'id': task, 'name': TASK_LABELS.get(task, task)})
            need['task'] = need_task
            state['need_brief'] = need
            if task != 'write' and not str(state.get('base_draft') or '').strip():
                if str(state.get('switch_action') or '') == 'rewrite':
                    # S-538：写后按新包重写为审校/修订/润色必须提供新原稿，
                    # 不能把旧稿的首条写作请求句当成待审原文。
                    raise ProductWritingPrepError(
                        '按新包重写为审校/修订/润色需要先提供新的原稿；'
                        '请提供原稿，或改用“保留已写继续”并确认旧稿正文'
                    )
                # 直接贴稿做修改/审校/润色：把本轮原文作为原稿交给运行时；
                # 已有写后保留稿时继续使用 base_draft。贴稿消息先去指令段。
                state['base_draft'] = extract_pasted_draft(
                    str(state.get('original_text') or '')
                )
                state['base_draft_version'] = _as_int(state.get('version_no'), 1)
            if isinstance(state.get('route_plan'), dict):
                # 确认后这次运行只认这份快照；目录变化或后续自动路由都不能覆盖它。
                frozen = json.loads(json.dumps(state['route_plan'], ensure_ascii=False))
                frozen['frozen'] = True
                frozen['frozen_at'] = confirmed_at
                state['route_plan'] = frozen
            # S-513：确认即以本次 run_id + started_at + 租约落库，作为崩溃/重启后的对账依据。
            run_id = uuid.uuid4().hex
            lease_seconds = writing_lease_seconds()
            state['run_id'] = run_id
            state['started_at'] = confirmed_at
            state['lease_seconds'] = lease_seconds
            state['lease_until'] = _format_time(
                (_parse_time(confirmed_at) or datetime.now())
                + timedelta(seconds=lease_seconds)
            )
            state.pop('notice', None)
            state.pop('cancelled_at', None)
            state.pop('cancelled_run_id', None)
            state.pop('recovered_at', None)
            state.pop('recovered_run_id', None)
            state['status'] = 'writing'
            state['confirmed_at'] = confirmed_at
            await self._persist(conversation_uuid, state)
            return state

    @staticmethod
    def _reopen_confirm_state(
        state: dict[str, Any], retry: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """成稿前失败回到确认卡：恢复确认前快照，保留真实旧正文与版本历史。"""

        state = dict(state)
        if isinstance(retry, dict):
            state['confirmed_at'] = str(retry.get('confirmed_at') or '')
            state['finished_at'] = str(retry.get('finished_at') or '')
            if 'case_id' in retry:
                state['case_id'] = str(retry.get('case_id') or '')
            elif retry.get('case_id'):
                state['case_id'] = str(retry.get('case_id') or '')
            if 'last_body' in retry:
                state['last_body'] = str(retry.get('last_body') or '')
            if 'outputs' in retry:
                state['outputs'] = [
                    dict(row)
                    for row in (retry.get('outputs') or [])
                    if isinstance(row, dict)
                ]
            if 'task_context' in retry:
                if isinstance(retry.get('task_context'), dict):
                    state['task_context'] = dict(retry['task_context'])
                else:
                    state.pop('task_context', None)
            if 'last_task' in retry:
                state['last_task'] = str(retry.get('last_task') or '')
            restored_written = bool(retry.get('body_written'))
        else:
            restored_written = False
        # 旧会话没有 body_written 字段但 last_body/outputs 有真实内容时仍算已写；
        # 普通新会话（last_body/outputs 为空）恢复为 False。
        restored_written = restored_written or bool(
            str(state.get('last_body') or '').strip()
        ) or _outputs_have_content(state.get('outputs'))
        state['body_written'] = restored_written
        state['status'] = 'awaiting_confirm'
        state['ready'] = True
        # S-513：确认卡状态不保留写入租约；_confirm_retry 已消费。
        state.pop('_confirm_retry', None)
        state.pop('lease_until', None)
        state.pop('lease_seconds', None)
        state.pop('error', None)
        route_plan = state.get('route_plan')
        if isinstance(route_plan, dict):
            route_plan = dict(route_plan)
            route_plan['frozen'] = False
            route_plan.pop('frozen_at', None)
            state['route_plan'] = route_plan
        return state

    async def reopen_after_readiness(
        self, conversation_uuid: str, *, error: str = ''
    ) -> dict[str, Any] | None:
        """T3-6：缺技能包/缺工具导致运行未启动时，退回确认卡并保留原版本状态。"""

        async with self._lock(conversation_uuid):
            execution = await self.webchat._execution_context()
            current = await self.webchat.conversations.get(
                execution.workspace_uuid, conversation_uuid
            )
            state = self._state_from_conversation(current)
            if not state or not isinstance(state.get('_confirm_retry'), dict):
                return None
            state = dict(state)
            retry = state.pop('_confirm_retry')
            state = self._reopen_confirm_state(state, retry)
            if error:
                state['last_readiness_error'] = str(error)[:500]
            await self._persist(conversation_uuid, state)
            return state

    # ------------------------------------------------------------------ lease / recovery
    async def _sync_pipeline_after_reopen(
        self,
        conversation_uuid: str,
        run_id: str,
        view: dict[str, Any] | None,
        *,
        rotate_run: bool = True,
    ) -> None:
        """S-513：state 回到确认卡时同步 pipeline，并轮换 run_id 拒绝旧 run 事件。"""

        update = getattr(self.webchat, '_update_pipeline', None)
        if not callable(update):
            return

        def _apply(cur: Any) -> dict[str, Any]:
            pipeline = normalize_pipeline(cur)
            current_run = str(pipeline.get('run_id') or '')
            if run_id and current_run and current_run != run_id:
                # pipeline 已属于另一个 run，不能被本次恢复覆盖。
                return pipeline
            pipeline = apply_run_end(pipeline, 'cancelled', run_id=run_id or None)
            pipeline = apply_prep_result(pipeline, view)
            if rotate_run:
                pipeline['run_id'] = uuid.uuid4().hex
            return pipeline

        try:
            await update(conversation_uuid, _apply)
        except Exception:  # noqa: BLE001 - pipeline 展示态同步失败不阻断 state 恢复
            logger.warning('写作状态恢复后同步 pipeline 失败：%s', conversation_uuid, exc_info=True)

    def _apply_reconciled_state(
        self, state: dict[str, Any], run_id: str = ''
    ) -> dict[str, Any]:
        """S-513：超时/崩溃的 writing 回到确认卡，恢复确认前快照与旧正文。"""

        retry = state.get('_confirm_retry')
        next_state = self._reopen_confirm_state(
            state, retry if isinstance(retry, dict) else None
        )
        next_state['recovered_at'] = _now()
        next_state['recovered_run_id'] = str(run_id or state.get('run_id') or '')
        next_state['notice'] = WRITING_RECOVER_NOTICE
        return next_state

    async def _retry_pipeline_after_reopen(
        self,
        conversation_uuid: str,
        state: dict[str, Any],
        current: dict[str, Any] | None,
    ) -> None:
        """S-513：上次恢复/取消时 pipeline 同步失败的补对账（幂等、可重试）。

        只处理仍停留在该次 recovered/cancelled run 的 pipeline；一旦 pipeline
        已轮换或属于另一个新 run，绝不覆盖。
        """

        old_run_ids = {
            str(state.get('recovered_run_id') or ''),
            str(state.get('cancelled_run_id') or ''),
        } - {''}
        if not old_run_ids:
            return
        pipeline = self._pipeline_from_conversation(current)
        pipeline_run_id = str(pipeline.get('run_id') or '')
        if pipeline_run_id and pipeline_run_id in old_run_ids:
            await self._sync_pipeline_after_reopen(
                conversation_uuid, pipeline_run_id, self.view(state)
            )

    async def _reconcile_locked(
        self, conversation_uuid: str, current: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        state = self._state_from_conversation(current)
        if _writing_lease_expired(state):
            assert isinstance(state, dict)
            old_run_id = str(state.get('run_id') or '') or str(
                self._pipeline_from_conversation(current).get('run_id') or ''
            )
            next_state = self._apply_reconciled_state(state, old_run_id)
            await self._persist(conversation_uuid, next_state)
            await self._sync_pipeline_after_reopen(
                conversation_uuid, old_run_id, self.view(next_state)
            )
            return next_state
        if isinstance(state, dict) and str(state.get('status') or '') == 'awaiting_confirm':
            # 上次恢复/取消可能已把 state 落成确认卡但 pipeline 同步失败；
            # 下一次请求/读取继续补对账，直到 pipeline 回到确认态并轮换 run_id。
            await self._retry_pipeline_after_reopen(conversation_uuid, state, current)
        return state

    async def reconcile_expired(self, conversation_uuid: str) -> dict[str, Any] | None:
        """S-513：对账单个会话；只回收租约已过期的 writing，租约内运行不动。"""

        value = str(conversation_uuid or '').strip()
        if not value:
            return None
        async with self._lock(value):
            execution = await self.webchat._execution_context()
            current = await self.webchat.conversations.get(execution.workspace_uuid, value)
            if current is None:
                return None
            return await self._reconcile_locked(value, current)

    async def reconcile_expired_writes(self, *, limit: int = 200) -> int:
        """S-513 启动对账：清扫最近会话里租约过期的 writing，返回恢复数量。"""

        execution = await self.webchat._execution_context()
        lister = getattr(self.webchat.conversations, 'list', None)
        if not callable(lister):
            return 0
        try:
            rows = await lister(execution.workspace_uuid, limit=limit)
        except Exception:  # noqa: BLE001 - 启动清扫失败不阻断启动，后续请求仍会再对账
            logger.warning('启动对账读取写作会话失败', exc_info=True)
            return 0
        recovered = 0
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            state = self._state_from_conversation(row)
            if not _writing_lease_expired(state):
                continue
            conversation_uuid = str(row.get('uuid') or '')
            if not conversation_uuid:
                continue
            try:
                updated = await self.reconcile_expired(conversation_uuid)
            except Exception:  # noqa: BLE001 - 单个会话失败不影响其他会话
                logger.warning('启动对账恢复写作会话失败：%s', conversation_uuid, exc_info=True)
                continue
            if (
                isinstance(updated, dict)
                and updated.get('recovered_at')
                and str(updated.get('status') or '') == 'awaiting_confirm'
            ):
                recovered += 1
        if recovered:
            logger.warning('启动对账已恢复 %s 个超时写作会话', recovered)
        return recovered

    async def cancel(self, conversation: dict[str, Any]) -> dict[str, Any] | None:
        """S-513：显式取消/放弃本次写作，释放 writing 并回到可重试的确认卡。

        保留确认方案、确认前旧正文/交付物/版本；对已结束或其他状态幂等返回。
        """

        conversation_uuid = str((conversation or {}).get('uuid') or '')
        if not conversation_uuid:
            raise ProductWritingPrepError('缺少会话')
        async with self._lock(conversation_uuid):
            execution = await self.webchat._execution_context()
            current = await self.webchat.conversations.get(
                execution.workspace_uuid, conversation_uuid
            )
            state = self._state_from_conversation(current)
            if not state or state.get('status') != 'writing':
                return state
            run_id = str(state.get('run_id') or '') or str(
                self._pipeline_from_conversation(current).get('run_id') or ''
            )
            retry = state.get('_confirm_retry')
            next_state = self._reopen_confirm_state(
                state, retry if isinstance(retry, dict) else None
            )
            next_state['cancelled_at'] = _now()
            next_state['cancelled_run_id'] = run_id
            next_state['notice'] = WRITING_CANCELLED_NOTICE
            await self._persist(conversation_uuid, next_state)
            await self._sync_pipeline_after_reopen(
                conversation_uuid, run_id, self.view(next_state)
            )
            return next_state

    @staticmethod
    def _clean_skill_ids(skills: Any) -> list[str]:
        if not isinstance(skills, list):
            raise ProductWritingPrepError('skills 必须是技能 id 数组')
        requested: list[str] = []
        for value in skills:
            skill_id = str(value or '').strip()
            if skill_id and skill_id not in requested:
                requested.append(skill_id)
        if len(requested) > 8:
            raise ProductWritingPrepError('一次最多调整 8 个技能包')
        return requested

    async def _route_plan_for_selection(
        self,
        state: dict[str, Any],
        requested: list[str],
        *,
        allow_auto: bool,
        label: str = '调整技能',
    ) -> dict[str, Any]:
        route_service = getattr(self.webchat, 'route', None)
        if route_service is None or not callable(getattr(route_service, 'route', None)):
            raise ProductWritingPrepError('技能路由服务尚未初始化')
        try:
            plan = await route_service.route(
                state.get('need_brief') if isinstance(state.get('need_brief'), dict) else {},
                text=str(state.get('original_text') or ''),
                model_uuid=str(state.get('model_uuid') or ''),
                explicit=requested or None,
                allow_auto=allow_auto,
            )
        except Exception as exc:  # noqa: BLE001 - 调整/切换接口要把失败原因还给页面
            raise ProductWritingPrepError(f'{label}失败：{str(exc)[:200]}') from exc
        if not isinstance(plan, dict):
            raise ProductWritingPrepError(f'{label}失败：路由没有返回结果')
        if requested:
            problems: list[str] = []
            for row in plan.get('missing') or []:
                if isinstance(row, dict) and row.get('source') == 'user':
                    problems.append(str(row.get('reason') or '指定的技能包不可用'))
            for row in plan.get('unbound') or []:
                if isinstance(row, dict) and row.get('source') == 'user':
                    problems.append(str(row.get('reason') or '指定的技能包已停用'))
            if plan.get('needs_clarification'):
                for row in plan.get('conflicts') or []:
                    if isinstance(row, dict) and row.get('unresolved'):
                        problems.append(str(row.get('reason') or '技能选择存在冲突'))
            if problems:
                raise ProductWritingPrepError('；'.join(dict.fromkeys(problems))[:500])
        adjusted = json.loads(json.dumps(plan, ensure_ascii=False))
        adjusted['frozen'] = False
        if requested:
            adjusted['edited_by_user'] = True
            adjusted['edited_at'] = _now()
        return adjusted

    @staticmethod
    def _apply_route_plan(
        state: dict[str, Any], plan: dict[str, Any], requested: list[str]
    ) -> dict[str, Any]:
        next_state = dict(state)
        ProductWritingPrepService._store_route_plan(next_state, plan)
        next_state['requested_skills'] = list(requested)
        writing = next(
            (
                item
                for item in plan.get('skills') or []
                if isinstance(item, dict) and item.get('role') == 'writing'
            ),
            None,
        )
        next_state['skill'] = str((writing or {}).get('id') or '')
        return next_state

    async def adjust_route(self, conversation: dict[str, Any], skills: Any) -> dict[str, Any]:
        """确认前按用户列表重建生效集合；不调用模型，确认后拒绝改动。"""

        conversation_uuid = str(conversation.get('uuid') or '')
        async with self._lock(conversation_uuid):
            execution = await self.webchat._execution_context()
            current = await self.webchat.conversations.get(execution.workspace_uuid, conversation_uuid)
            state = self._state_from_conversation(current)
            if not state:
                raise ProductWritingPrepError('缺少写作准备状态')
            state = await self._reconcile_locked(conversation_uuid, current)
            if state.get('status') == 'writing' or (
                isinstance(state.get('route_plan'), dict) and state['route_plan'].get('frozen')
            ):
                raise ProductWritingPrepError('方案已确认，技能选择已冻结，不能再调整')
            if state.get('status') != 'awaiting_confirm':
                raise ProductWritingPrepError('确认卡尚未准备好，暂时不能调整技能')
            requested = self._clean_skill_ids(skills)
            plan = await self._route_plan_for_selection(state, requested, allow_auto=False)
            next_state = self._apply_route_plan(state, plan, requested)
            next_state = await self._rebuild_route_contract(
                current,
                next_state,
                state.get('route_plan'),
                plan,
                previous_task=state.get('task_type'),
            )
            await self._persist(conversation_uuid, next_state)
            return next_state

    async def request_switch(self, conversation: dict[str, Any], skills: Any) -> dict[str, Any]:
        """未写正文直接改；已写正文只登记待确认切换，绝不先改当前路线。"""

        conversation_uuid = str(conversation.get('uuid') or '')
        async with self._lock(conversation_uuid):
            execution = await self.webchat._execution_context()
            current = await self.webchat.conversations.get(execution.workspace_uuid, conversation_uuid)
            state = self._state_from_conversation(current)
            if not state:
                raise ProductWritingPrepError('缺少写作准备状态')
            state = await self._reconcile_locked(conversation_uuid, current)
            if state.get('status') == 'writing':
                raise ProductWritingPrepError('这篇稿正在写作中，等当前流程结束再发')
            requested = self._clean_skill_ids(skills)
            written = self.has_written_body(state)
            if not written:
                # “确认后冻结”约束的是确认前直接调整；写完后换包必须走
                # 本方法先登记 switch_pending，不能因为旧 route_plan 已冻结就拒绝。
                if isinstance(state.get('route_plan'), dict) and state['route_plan'].get('frozen'):
                    raise ProductWritingPrepError('方案已确认，技能选择已冻结，不能再调整')
                if state.get('status') != 'awaiting_confirm':
                    raise ProductWritingPrepError('确认卡尚未准备好，暂时不能调整技能')
                plan = await self._route_plan_for_selection(state, requested, allow_auto=not requested)
                next_state = self._apply_route_plan(state, plan, requested)
                next_state = await self._rebuild_route_contract(
                    current,
                    next_state,
                    state.get('route_plan'),
                    plan,
                    previous_task=state.get('task_type'),
                )
                await self._persist(conversation_uuid, next_state)
                return next_state

            # 写后换包：先把目标路线算出来并校验，但不改当前 route_plan/skills。
            plan = await self._route_plan_for_selection(
                state,
                requested,
                allow_auto=not requested,
                label='校验技能切换',
            )
            current_requested = self.requested_ids(state)
            if set(requested) == set(current_requested):
                # 选择没有变化；若之前有悬起的切换，撤销它。
                if state.get('switch_pending'):
                    next_state = dict(state)
                    next_state['switch_pending'] = None
                    await self._persist(conversation_uuid, next_state)
                    return next_state
                return state
            next_state = dict(state)
            next_state['switch_pending'] = {
                'id': uuid.uuid4().hex,
                'asked_at': _now(),
                'from_version': max(1, _as_int(state.get('version_no'), 1)),
                'requested_skills': list(requested),
                'route_plan': plan,
            }
            await self._persist(conversation_uuid, next_state)
            return next_state

    @staticmethod
    def _pipeline_from_conversation(conversation: dict[str, Any] | None) -> dict[str, Any]:
        meta = (conversation or {}).get('meta')
        if not isinstance(meta, dict):
            return {}
        pipeline = meta.get('writing_pipeline')
        return pipeline if isinstance(pipeline, dict) else {}

    def _case_draft_text(self, case_id: str) -> str:
        """旧版本正文取写作 case 的 draft，不拿“已交付”的简短对话摘要冒充正文。"""

        value = str(case_id or '').strip()
        if not value:
            return ''
        writing = getattr(self.webchat, 'writing', None)
        cases = getattr(writing, 'cases', None)
        if cases is None:
            return ''
        try:
            case = cases.get(value)
        except Exception:  # noqa: BLE001 - case 不存在时仍可用 state.last_body/对话兜底
            return ''
        if not isinstance(case, dict):
            return ''
        draft = case.get('draft') if isinstance(case.get('draft'), dict) else {}
        return str(draft.get('text') or '')

    def _case_task_context(self, case_id: str) -> dict[str, Any]:
        """读回本次任务的问题清单与终审结果，供“审校→确认→修订→复签”接续。"""

        value = str(case_id or '').strip()
        if not value:
            return {}
        writing = getattr(self.webchat, 'writing', None)
        cases = getattr(writing, 'cases', None)
        if cases is None:
            return {}
        try:
            case = cases.get(value)
        except Exception:  # noqa: BLE001 - 旧测试/缺 case 时保持空上下文
            return {}
        if not isinstance(case, dict):
            return {}
        task = canonical_task(case.get('task_type')) or 'write'
        reviews = case.get('reviews') if isinstance(case.get('reviews'), dict) else {}
        findings: list[dict[str, Any]] = []
        for stage in ('initial', 'detailed'):
            record = (reviews.get(stage) or {}).get('1') or {}
            for issue in record.get('issues') or []:
                if not isinstance(issue, dict):
                    continue
                findings.append(
                    {
                        'stage': stage,
                        'severity': str(issue.get('severity') or ''),
                        'loc': str(issue.get('loc') or ''),
                        'problem': str(issue.get('problem') or ''),
                        'fix': str(issue.get('fix') or ''),
                    }
                )
        final = ((case.get('finals') or {}).get('1') or {}) if isinstance(case.get('finals'), dict) else {}
        return {
            'task_type': task,
            'case_id': value,
            'original_draft': bounded_preview(
                str(case.get('original_draft') or ''), limit=16000, label='原稿'
            ),
            'draft': bounded_preview(
                str((case.get('draft') or {}).get('text') or ''),
                limit=16000,
                label='当前稿',
            ),
            'original_draft_chars': len(str(case.get('original_draft') or '')),
            'draft_chars': len(str((case.get('draft') or {}).get('text') or '')),
            'findings': findings[:40],
            'final': {
                'all_pass': bool(final.get('all_pass')),
                'items': [
                    {
                        'name': str(item.get('name') or ''),
                        'verdict': str(item.get('verdict') or ''),
                        'note': str(item.get('note') or ''),
                    }
                    for item in (final.get('items') or [])
                    if isinstance(item, dict)
                ][:20],
            },
        }

    async def _body_for_version(
        self, state: dict[str, Any], conversation: dict[str, Any]
    ) -> str:
        """旧版本正文只取明确正文：state.last_body 或有效 case draft。

        S-512：不能再用“最后一条 assistant 文本”兜底；确认卡/交付摘要都不是
        正文，否则成稿前失败后的新请求会把确认卡归档成旧版本正文。
        """

        body = str(state.get('last_body') or '')
        if body.strip():
            return body
        pipeline = self._pipeline_from_conversation(conversation)
        body = self._case_draft_text(str(state.get('case_id') or pipeline.get('case_id') or ''))
        if body.strip():
            return body
        return ''

    async def _archive_version(
        self,
        state: dict[str, Any],
        conversation: dict[str, Any],
        *,
        reason: str,
    ) -> dict[str, Any]:
        pipeline = self._pipeline_from_conversation(conversation)
        body = await self._body_for_version(state, conversation)
        return {
            'version': max(1, _as_int(state.get('version_no'), 1)),
            'created_at': str(state.get('created_at') or ''),
            'archived_at': _now(),
            'archived_reason': str(reason or ''),
            'status': str(state.get('status') or ''),
            'route_plan': json.loads(json.dumps(state.get('route_plan'), ensure_ascii=False))
            if isinstance(state.get('route_plan'), dict)
            else None,
            'route_version': str(state.get('route_version') or ''),
            'skills': list(state.get('skills') or []),
            'requested_skills': self.requested_ids(state),
            'skill': str(state.get('skill') or ''),
            'brief': json.loads(json.dumps(state.get('brief'), ensure_ascii=False))
            if isinstance(state.get('brief'), dict)
            else {},
            'plan': json.loads(json.dumps(state.get('plan'), ensure_ascii=False))
            if isinstance(state.get('plan'), dict)
            else {},
            'evidence': json.loads(json.dumps(state.get('evidence'), ensure_ascii=False))
            if isinstance(state.get('evidence'), dict)
            else {},
            'case_id': str(state.get('case_id') or pipeline.get('case_id') or ''),
            'outputs': [
                dict(row)
                for row in (
                    state.get('outputs')
                    if isinstance(state.get('outputs'), list)
                    else pipeline.get('outputs') or []
                )
                if isinstance(row, dict)
            ],
            'body': body,
        }

    async def decide_switch(self, conversation: dict[str, Any], action: str) -> dict[str, Any]:
        """处理写后换包确认：重写/保留/取消；旧版本先归档，再进入下一次确认。"""

        conversation_uuid = str(conversation.get('uuid') or '')
        clean_action = str(action or '').strip().lower()
        if clean_action not in ('rewrite', 'keep', 'cancel'):
            raise ProductWritingPrepError('切换动作只能是 rewrite / keep / cancel')
        async with self._lock(conversation_uuid):
            execution = await self.webchat._execution_context()
            current = await self.webchat.conversations.get(execution.workspace_uuid, conversation_uuid)
            state = self._state_from_conversation(current)
            if not state:
                raise ProductWritingPrepError('缺少写作准备状态')
            pending = state.get('switch_pending')
            if not isinstance(pending, dict):
                raise ProductWritingPrepError('没有待确认的技能切换')
            if clean_action == 'cancel':
                next_state = dict(state)
                next_state['switch_pending'] = None
                await self._persist(conversation_uuid, next_state)
                return next_state
            if not self.has_written_body(state):
                raise ProductWritingPrepError('当前没有已写正文，不需要切换确认')
            plan = pending.get('route_plan')
            if not isinstance(plan, dict):
                raise ProductWritingPrepError('待确认的切换缺少新技能路线')
            body = await self._body_for_version(state, current)
            if clean_action == 'keep' and not body.strip():
                raise ProductWritingPrepError('找不到上一版正文，不能保留继续；请选择“按新包重写”')
            old_version = max(1, _as_int(state.get('version_no'), 1))
            snapshot = await self._archive_version(state, current, reason=f'switch_{clean_action}')
            versions = [dict(item) for item in (state.get('versions') or []) if isinstance(item, dict)]
            versions.append(snapshot)
            requested = self._clean_skill_ids(pending.get('requested_skills') or [])
            old_task = canonical_task(state.get('task_type')) or 'write'
            new_task, _new_task_row = task_from_route_plan(plan, preferred=old_task)
            new_task = new_task or old_task
            if clean_action == 'rewrite' and new_task != 'write':
                raise ProductWritingPrepError(
                    '按新包重写为审校/修订/润色需要先提供新的原稿；'
                    '当前没有新原稿，不能把旧写作请求句当作原文；'
                    '请提供原稿，或选择“保留已写继续”使用旧稿正文'
                )
            next_state = dict(state)
            next_state['versions'] = versions
            next_state['version_no'] = old_version + 1
            next_state['prep_id'] = uuid.uuid4().hex
            next_state['status'] = 'awaiting_confirm'
            next_state['ready'] = True
            next_state['body_written'] = False
            next_state['switch_pending'] = None
            next_state['confirmed_at'] = ''
            next_state['finished_at'] = ''
            next_state['error'] = ''
            next_state['frontier'] = []
            next_state['last_body'] = ''
            next_state['case_id'] = ''
            next_state['outputs'] = []
            next_state['switched_at'] = _now()
            next_state['switch_action'] = clean_action
            next_state['base_draft'] = body if clean_action == 'keep' else ''
            next_state['base_draft_version'] = old_version if clean_action == 'keep' else 0
            next_state = self._apply_route_plan(next_state, plan, requested)
            if old_task == 'review' and new_task in ('revise', 'polish') and clean_action == 'keep':
                # 审校意见必须先经用户确认才进入修订；保留意见清单供 A4/A7 使用。
                next_state['review_context'] = dict(state.get('task_context') or {})
            elif old_task != 'review' or new_task not in ('revise', 'polish'):
                next_state.pop('review_context', None)
            next_state = await self._rebuild_route_contract(
                current,
                next_state,
                state.get('route_plan'),
                plan,
                previous_task=state.get('task_type'),
            )
            # S-537：换包后旧版本已归档，当前 pipeline 的 case_id/outputs 必须
            # 同步失效，并回到与新 prep 一致的待确认状态；旧交付物只留在
            # next_state.versions 快照里。
            view = self.view(next_state)

            def _write_switched(meta: dict[str, Any]) -> dict[str, Any]:
                meta[STATE_KEY] = next_state
                raw_pipeline = meta.get(PIPELINE_META_KEY)
                if isinstance(raw_pipeline, dict):
                    pipeline = begin_prep(normalize_pipeline(raw_pipeline), fresh=False)
                    pipeline = apply_prep_result(pipeline, view)
                    meta[PIPELINE_META_KEY] = pipeline
                return meta

            await self.webchat.conversations.update_meta(
                execution.workspace_uuid, conversation_uuid, _write_switched
            )
            return next_state

    async def finish(
        self,
        conversation_uuid: str,
        *,
        status: str,
        error: str = '',
        body: str = '',
        pipeline: dict[str, Any] | None = None,
        run_id: str = '',
    ) -> dict[str, Any] | None:
        """S-513：finish 幂等且可重试，只有当前 writing 的本次 run 才能推进状态。"""

        given_run_id = str(run_id or '')
        async with self._lock(conversation_uuid):
            execution = await self.webchat._execution_context()
            current = await self.webchat.conversations.get(
                execution.workspace_uuid, conversation_uuid
            )
            state = self._state_from_conversation(current)
            if not state:
                return None
            previous_status = str(state.get('status') or '')
            state_run_id = str(state.get('run_id') or '')
            # S-513：已结束、已取消、已超时恢复的状态对重复/迟到 finish 幂等保留；
            # 旧 run 不能覆盖新 run，也不能把已完成结果降级。
            if previous_status != 'writing':
                return state
            if state_run_id and given_run_id != state_run_id:
                # 状态已带本次 run_id：不带 run_id 或带旧 run_id 的 finish 都不算当前 run。
                return state
            state = dict(state)
            retry = state.pop('_confirm_retry', None)
            if not isinstance(retry, dict):
                retry = None
            status = str(status or '')
            state['status'] = status
            if error:
                state['error'] = str(error)[:500]
            state['finished_at'] = _now()
            text = str(body or '')
            pipe = pipeline if isinstance(pipeline, dict) else self._pipeline_from_conversation(current)
            run_case_id = str(pipe.get('case_id') or '')
            case_id = str(run_case_id or state.get('case_id') or '')
            # 只有本轮 pipeline 提供的 case_id 下的 draft 才是本轮新正文；
            # state.case_id 可能是上一版/旧会话保留的 case（readiness 回退、重复确认），
            # 不能把旧 case draft 当成本轮产出，否则成稿前失败会被误判为已产出。
            draft_text = self._case_draft_text(run_case_id)
            produced_text = draft_text if draft_text.strip() else text
            new_outputs = (
                [dict(row) for row in (pipe.get('outputs') or []) if isinstance(row, dict)]
                if isinstance(pipe.get('outputs'), list)
                else []
            )
            # 本轮是否真的产出了正文/交付物；用于“成稿前普通失败回退确认卡”。
            produced = bool(str(produced_text or '').strip()) or _outputs_have_content(new_outputs)
            if draft_text.strip():
                text = draft_text
            elif canonical_task(state.get('task_type')) != 'write':
                # 非 write 任务失败在打包前时，case_id 可能还没回写；不能用本轮
                # 交付摘要覆盖上一版正文，否则“审校后继续修订/润色”会拿摘要当原稿。
                previous = str(state.get('last_body') or '')
                if previous.strip():
                    text = previous
            if text.strip():
                state['last_body'] = text
            if case_id:
                state['case_id'] = case_id
            task_context = self._case_task_context(case_id)
            if task_context:
                state['task_context'] = task_context
                state['last_task'] = str(task_context.get('task_type') or '')
            # S-512：失败且本轮没有新交付物时不覆盖旧 deliveries；成功交付以本轮为准。
            if new_outputs or status == 'completed':
                state['outputs'] = new_outputs
            # 只有非空正文/有效交付物才算写成；不再用 confirmed_at+failed 判定。
            state['body_written'] = bool(
                str(state.get('last_body') or '').strip()
            ) or _outputs_have_content(state.get('outputs'))
            if status == 'failed' and not produced:
                # 成稿前普通失败：回到确认卡，恢复确认前正文/交付物/版本状态以便重试。
                state = self._reopen_confirm_state(state, retry)
            else:
                state.pop('_confirm_retry', None)
                state.pop('lease_until', None)
                state.pop('lease_seconds', None)
                state['run_id'] = state_run_id or given_run_id
            await self._persist(conversation_uuid, state)
            return state

    @staticmethod
    def evidence_materials(state: dict[str, Any]) -> list[dict[str, Any]]:
        evidence = state.get('evidence') if isinstance(state.get('evidence'), dict) else {}
        rows = evidence.get('items') if isinstance(evidence.get('items'), list) else []
        out: list[dict[str, Any]] = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            quote = str(item.get('quote') or '').strip()
            if not quote:
                continue
            title = str(item.get('claim') or item.get('source') or '证据').strip()[:120]
            source = str(item.get('source') or '').strip()
            locator = str(item.get('locator') or '').strip()
            text = quote
            if locator:
                text += f'（{locator}）'
            out.append(
                {
                    'title': title,
                    'source': source,
                    'text': text,
                    'evidence': True,
                }
            )
            if len(out) >= 12:
                break
        return out


__all__ = [
    'DEFAULT_MAX_ROUNDS',
    'DEFAULT_MIN_ROUNDS',
    'PREP_AGENT_NAMES',
    'PREP_ALLOWED_TOOLS',
    'PREP_LABELS',
    'PREP_PROMPT_FILES',
    'PREP_ROLE_ORDER',
    'ProductWritingPrepError',
    'ProductWritingPrepReadinessError',
    'ProductWritingPrepService',
    'STATE_KEY',
    'parse_state',
]
