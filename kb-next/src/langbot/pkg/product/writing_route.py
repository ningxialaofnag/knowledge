"""T2-2/T2-3 技能路由服务：候选、规则/模型选择、组合与生效集合。

只处理写作技能包（文体/领域/任务），不新增写作角色，也不改 A1–A8 主链路。
本模块按 1 文体 + 0~1 领域 + 1 任务组合，接收内部 ``explicit``（T2-5 再接
请求字段与界面），区分未启用 ``unbound`` 与未安装 ``missing``。route_plan
落库与确认卡（T2-4）在后续任务调用本服务。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from typing import Any, Awaitable, Callable
from urllib.parse import quote

from .writing_readiness import SETTINGS_EXT_URL

logger = logging.getLogger(__name__)

ROUTE_ROLES = ('writing', 'domain', 'task')
ROLE_LABELS = {'writing': '文体', 'domain': '领域', 'task': '任务'}
ROUTE_VERSION = 'route-v2'
# 第一版组合上限：1 文体 + 0~1 领域 + 1 任务。冲突时按此顺序保留最核心的角色。
_ROLE_PRIORITY = {'writing': 0, 'task': 1, 'domain': 2}
ROUTE_TIMEOUT_SECONDS = 20.0
FAST_PATH_MIN_SCORE = 6.0
FAST_PATH_MIN_MARGIN = 3.0
MAX_MODEL_CANDIDATES = 40
MAX_MODEL_ATTEMPTS = 2
_TASK_LABELS = {'write': '写作', 'revise': '修改', 'review': '审校', 'polish': '润色'}
_MODEL_ROLE_ALIASES = {
    'writing': 'writing',
    'genre': 'writing',
    '文体': 'writing',
    'domain': 'domain',
    '领域': 'domain',
    'task': 'task',
    '任务': 'task',
}
_ROUTE_SYSTEM_PROMPT = (
    '你是知识中枢的写作技能路由器。只从给定候选中选择，绝不编造 id、角色或技能名。'
    '只输出一个严格 JSON 对象，不要 Markdown、不要解释。'
    '格式：{"skills":[{"id":"候选id","role":"writing|domain|task","reason":"简短理由",'
    '"confidence":0.0}],"missing":[]}。'
    'writing 最多 1 个，domain 可为 0~1 个，task 最多 1 个；没有合适候选就不选，'
    '并在 missing 里写缺失说明。优先 enabled=true；只有 disabled 明显更贴切时才选它。'
)


class ProductWritingRouteError(RuntimeError):
    """路由服务不可用或调用失败。"""

    def __init__(self, message: str, code: str = 'route_error') -> None:
        super().__init__(message)
        self.code = code


def _text(value: Any) -> str:
    return str(value or '').strip()


def _fold(value: Any) -> str:
    return _text(value).casefold()


def _split(value: Any) -> list[str]:
    if isinstance(value, (list, tuple, set)):
        items = [str(item) for item in value]
    else:
        items = re.split(r'[,，、;；]', str(value or ''))
    out: list[str] = []
    for item in items:
        text = item.strip().rstrip('。.；;，,、')
        if text and text not in out:
            out.append(text)
    return out


def _bool(value: Any, default: bool = True) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = _text(value).casefold()
    if text in ('1', 'true', 'yes', 'y', 'on'):
        return True
    if text in ('0', 'false', 'no', 'n', 'off'):
        return False
    return default


def _num(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number:  # NaN
        return default
    return number


def _clamp(value: Any, default: float = 0.0) -> float:
    return round(max(0.0, min(1.0, _num(value, default))), 3)


def _parse_json_object(text: Any) -> dict[str, Any] | None:
    raw = str(text or '').strip()
    if raw.startswith('```'):
        raw = re.sub(r'^```(?:json)?\s*', '', raw, flags=re.I)
        raw = re.sub(r'\s*```$', '', raw)
    start, end = raw.find('{'), raw.rfind('}')
    if start < 0 or end < start:
        return None
    try:
        parsed = json.loads(raw[start : end + 1])
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _message_text(message: Any) -> str:
    if isinstance(message, tuple):
        message = message[0]
    value = getattr(message, 'content', message)
    if hasattr(value, 'model_dump'):
        value = value.model_dump(mode='json')
    if isinstance(value, dict):
        value = value.get('content', value)
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get('type') == 'text':
                parts.append(str(item.get('text') or ''))
            elif getattr(item, 'type', None) == 'text':
                parts.append(str(getattr(item, 'text', '') or ''))
        return ''.join(parts)
    return str(value or '')


class ProductWritingRouteService:
    """读目录 → 规则/触发词 →（必要时）受限模型选择 → 回退。"""

    def __init__(
        self,
        ap: Any = None,
        *,
        skills: Any = None,
        naming: Any = None,
        call_model: Callable[..., Awaitable[Any]] | None = None,
        request_context: Callable[[], Awaitable[Any]] | None = None,
        timeout: float = ROUTE_TIMEOUT_SECONDS,
    ) -> None:
        self.ap = ap
        self.skills = skills
        self.naming = naming
        self._call_model_fn = call_model
        self._request_context_fn = request_context
        self.timeout = max(0.01, float(timeout))

    # ------------------------------------------------------------------ catalog
    async def _load_catalog(self, catalog: Any = None) -> dict[str, dict[str, Any]]:
        if catalog is not None:
            if isinstance(catalog, dict):
                return {str(key): dict(value) for key, value in catalog.items() if isinstance(value, dict)}
            return {}
        if self.naming is not None:
            try:
                # 读 kbx_skill_meta/install/alias，把用户确认的展示名、别名、启停
                # 覆盖到当前目录；不影响内部 id、revision 与正文。
                await self.naming.load()
            except Exception as exc:  # noqa: BLE001 - 覆盖读取失败不阻断目录路由
                logger.warning('路由读取 kbx 覆盖失败，继续用目录快照：%s', exc)
        if self.skills is None:
            self.skills = getattr(self.ap, 'product_skills', None) if self.ap is not None else None
        if self.skills is None:
            raise ProductWritingRouteError('技能目录服务尚未初始化', 'skill_service_unavailable')
        data = await self.skills.catalog(force=True)
        if not isinstance(data, dict):
            return {}
        return {str(key): dict(value) for key, value in data.items() if isinstance(value, dict)}

    @staticmethod
    def _build_candidates(catalog: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for key, raw in catalog.items():
            if not isinstance(raw, dict):
                continue
            kind = _text(raw.get('kind')).casefold()
            role = kind if kind in ROUTE_ROLES else ''
            if not role:
                continue
            primary = _bool(raw.get('primary'), True)
            # kind=task 里还混着访谈/质检助手（primary=false），它们不是任务包。
            if role == 'task' and not primary:
                continue
            skill_id = _text(raw.get('id') or key)
            if not skill_id:
                continue
            rows.append(
                {
                    'id': skill_id,
                    'role': role,
                    'name': _text(raw.get('name') or raw.get('display_name') or skill_id),
                    'description': _text(raw.get('description') or raw.get('summary'))[:500],
                    'triggers': _split(raw.get('triggers')),
                    'task': _split(raw.get('task')),
                    'roles': _split(raw.get('roles')),
                    'deliverable': _text(raw.get('deliverable')),
                    'domain': _split(raw.get('domain')),
                    'doctype': _text(raw.get('doctype')),
                    'aliases': _split(raw.get('aliases')),
                    'legacy_id': _text(raw.get('legacy_id')),
                    'package_source': _text(raw.get('source')),
                    'requires_tools': _split(raw.get('requires_tools')),
                    'kb_scope': _text(raw.get('kb_scope')),
                    'preferred_sources': _text(raw.get('preferred_sources')),
                    'review_profile': _text(raw.get('review_profile')),
                    'excludes': _split(raw.get('excludes')),
                    'compatible_with': _split(raw.get('compatible_with')),
                    'enabled': _bool(raw.get('enabled'), True),
                    'primary': primary,
                    'revision': _text(raw.get('revision')),
                    'digest': _text(raw.get('digest')),
                    'score': 0.0,
                    'reason': '',
                }
            )
        order = {role: index for index, role in enumerate(ROUTE_ROLES)}
        rows.sort(key=lambda item: (order.get(item['role'], 9), item['id']))
        return rows

    # ------------------------------------------------------------------ rules
    @staticmethod
    def _need_parts(need_brief: Any) -> tuple[str, str, list[dict[str, str]], str, str]:
        brief = need_brief if isinstance(need_brief, dict) else {}
        genre = brief.get('genre') if isinstance(brief.get('genre'), dict) else {}
        task = brief.get('task') if isinstance(brief.get('task'), dict) else {}
        domains: list[dict[str, str]] = []
        raw_domains = brief.get('domains')
        if isinstance(raw_domains, list):
            for item in raw_domains:
                if isinstance(item, dict):
                    domains.append(
                        {'id': _text(item.get('id')), 'name': _text(item.get('name') or item.get('label'))}
                    )
                elif _text(item):
                    domains.append({'id': '', 'name': _text(item)})
        task_id = _text(task.get('id') or brief.get('task_type'))
        if not task_id and isinstance(brief.get('task'), str):
            task_id = _text(brief.get('task'))
        return (
            _text(genre.get('id')),
            _text(genre.get('name')),
            domains,
            task_id,
            _text(task.get('name') or _TASK_LABELS.get(task_id)),
        )

    @staticmethod
    def _trigger_bonus(candidate: dict[str, Any], query: str, cap: float = 2.0) -> tuple[float, list[str]]:
        if not query:
            return 0.0, []
        hits: list[str] = []
        for trigger in candidate.get('triggers') or []:
            folded = _fold(trigger)
            if len(folded) >= 2 and folded in query and trigger not in hits:
                hits.append(str(trigger))
        score = min(cap, float(len(hits)))
        return score, hits

    def _score_candidates(
        self,
        candidates: list[dict[str, Any]],
        need_brief: Any,
        text: str,
    ) -> None:
        genre_id, genre_name, domains, task_id, task_name = self._need_parts(need_brief)
        query = _fold(text)
        genre_id_f = genre_id.casefold()
        genre_name_f = genre_name.casefold()
        task_id_f = task_id.casefold()
        domain_ids = {item['id'].casefold() for item in domains if item['id']}
        domain_names = {item['name'].casefold() for item in domains if item['name']}
        for candidate in candidates:
            role = candidate['role']
            score = 0.0
            reasons: list[str] = []
            ids = {candidate['id'].casefold()}
            if candidate.get('legacy_id'):
                ids.add(candidate['legacy_id'].casefold())
            ids.update(_fold(alias) for alias in candidate.get('aliases') or [])
            names = {_fold(candidate['name'])}
            if candidate.get('doctype'):
                names.add(_fold(candidate['doctype']))
            names.update(_fold(trigger) for trigger in candidate.get('triggers') or [])
            if role == 'writing':
                if genre_id_f and genre_id_f in ids:
                    score += 8.0
                    reasons.append(f'文体 id 命中：{genre_id}')
                if genre_name_f and genre_name_f in names:
                    score += 6.0
                    reasons.append(f'文体名命中：{genre_name}')
                elif genre_name_f:
                    for value in sorted(names):
                        if len(value) >= 2 and (value in genre_name_f or genre_name_f in value):
                            score += 3.0
                            reasons.append(f'文体名部分命中：{value}')
                            break
            elif role == 'domain':
                for domain_id in sorted(domain_ids):
                    if domain_id in ids:
                        score += 8.0
                        reasons.append(f'领域 id 命中：{domain_id}')
                        break
                for domain_name in sorted(domain_names):
                    if domain_name in names:
                        score += 5.0
                        reasons.append(f'领域命中：{domain_name}')
                        break
                    for value in sorted(names):
                        if len(value) >= 2 and len(domain_name) >= 2 and (
                            value in domain_name or domain_name in value
                        ):
                            score += 2.0
                            reasons.append(f'领域部分命中：{domain_name}')
                            break
            else:
                task_values = {_fold(value) for value in candidate.get('task') or []}
                if task_id_f and task_id_f in task_values:
                    score += 8.0
                    reasons.append(f'任务匹配：{task_id}')
                elif task_id_f and (
                    task_id_f in ids
                    or task_id_f in none_or_name(candidate)
                    or (task_name and _fold(task_name) in none_or_name(candidate))
                ):
                    score += 4.0
                    reasons.append(f'任务名匹配：{task_id}')
            bonus, hits = self._trigger_bonus(candidate, query)
            # 领域包是可选项；A1 没给领域时，不因正文里偶尔出现“安全/环保”
            # 就自动加一个领域包。有明确领域需求时再看触发词。
            if bonus and (role != 'domain' or domains):
                score += bonus
                reasons.append('触发词命中：' + '、'.join(hits))
            candidate['score'] = round(score, 3)
            candidate['reason'] = '；'.join(reasons)

    @staticmethod
    def _fast_pick(group: list[dict[str, Any]]) -> dict[str, Any] | None:
        scored = sorted(
            [item for item in group if item['score'] > 0],
            key=lambda item: (-float(item['score']), item['id']),
        )
        if not scored:
            return None
        top = scored[0]
        if len(scored) == 1:
            return top if top['score'] >= FAST_PATH_MIN_SCORE else None
        second = scored[1]
        if top['score'] >= FAST_PATH_MIN_SCORE and top['score'] - second['score'] >= FAST_PATH_MIN_MARGIN:
            return top
        return None

    @staticmethod
    def _fallback_pick(group: list[dict[str, Any]]) -> dict[str, Any] | None:
        scored = sorted(
            [item for item in group if item['score'] > 0],
            key=lambda item: (-float(item['score']), item['id']),
        )
        return scored[0] if scored else None

    @staticmethod
    def _rule_confidence(item: dict[str, Any], fallback: bool = False) -> float:
        score = float(item.get('score') or 0.0)
        if fallback:
            return _clamp(0.35 + score / 40.0, 0.35)
        return _clamp(0.5 + score / 20.0, 0.5)

    # ------------------------------------------------------------------ compose
    @staticmethod
    def _package_key(item: dict[str, Any]) -> tuple[str, ...]:
        """同源包的身份。只用真实 id/来源/版本，不用展示名或别名。"""

        return (
            _text(item.get('id')),
            _text(item.get('role')),
            _text(item.get('package_source')),
            _text(item.get('revision')),
            _text(item.get('digest')),
        )

    @staticmethod
    def _item_ref(item: dict[str, Any]) -> dict[str, str]:
        return {'id': _text(item.get('id')), 'role': _text(item.get('role')), 'name': _text(item.get('name'))}

    @staticmethod
    def _enable_action(skill_id: str) -> dict[str, Any]:
        return {
            'label': '启用该技能',
            'method': 'POST',
            'url': (
                '/api/product/settings/extensions/skills/'
                f'{quote(str(skill_id), safe="")}/toggle'
            ),
            'body': {'enabled': True},
        }

    @classmethod
    def _unbound_row(cls, item: dict[str, Any], *, source: str, reason: str) -> dict[str, Any]:
        return {
            'id': _text(item.get('id')),
            'role': _text(item.get('role')),
            'name': _text(item.get('name')),
            'revision': _text(item.get('revision')),
            'digest': _text(item.get('digest')),
            'enabled': False,
            'source': source,
            'reason': reason,
            'enable': cls._enable_action(_text(item.get('id'))),
        }

    @staticmethod
    def _explicit_inputs(value: Any) -> list[dict[str, Any]]:
        """接受 T2-5 将传入的 skills 列表，也容忍字符串/单个对象。"""

        if value is None:
            return []
        if isinstance(value, str):
            return [{'id': item} for item in _split(value)]
        if isinstance(value, dict):
            return [dict(value)]
        if isinstance(value, (list, tuple, set)):
            out: list[dict[str, Any]] = []
            for item in value:
                if isinstance(item, dict):
                    out.append(dict(item))
                elif _text(item):
                    out.append({'id': _text(item)})
            return out
        return []

    @staticmethod
    def _explicit_index(
        candidates: list[dict[str, Any]],
    ) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
        by_id: dict[str, list[dict[str, Any]]] = {}
        by_name: dict[str, list[dict[str, Any]]] = {}
        for item in candidates:
            for value in (item.get('id'), item.get('legacy_id')):
                folded = _fold(value)
                if folded:
                    by_id.setdefault(folded, []).append(item)
            for value in [item.get('name'), *(item.get('aliases') or [])]:
                folded = _fold(value)
                if folded:
                    by_name.setdefault(folded, []).append(item)
        return by_id, by_name

    @classmethod
    def _dedupe_items(cls, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: set[tuple[str, ...]] = set()
        out: list[dict[str, Any]] = []
        for item in items:
            key = cls._package_key(item)
            if key in seen:
                continue
            seen.add(key)
            out.append(item)
        return out

    @classmethod
    def _pair_incompatibility(cls, left: dict[str, Any], right: dict[str, Any]) -> tuple[str, str]:
        left_ids = {_fold(left.get('id')), _fold(left.get('legacy_id'))}
        right_ids = {_fold(right.get('id')), _fold(right.get('legacy_id'))}
        left_excludes = {_fold(value) for value in left.get('excludes') or []}
        right_excludes = {_fold(value) for value in right.get('excludes') or []}
        left_ids.discard('')
        right_ids.discard('')
        if right_ids & left_excludes or left_ids & right_excludes:
            return 'excludes', '两个技能包在元数据里声明为互斥'
        left_compat = {_fold(value) for value in left.get('compatible_with') or []}
        right_compat = {_fold(value) for value in right.get('compatible_with') or []}
        # 两个包都声明时，只要一方明确列出另一方即可组合：领域包通常只列
        # 可搭配的文体包，任务包会同时列文体/领域，不能要求两端都重复写。
        if (left_compat or right_compat) and not (
            (right_ids & left_compat) or (left_ids & right_compat)
        ):
            return 'compatible_with', '一个技能包的可组合列表不包含另一个'
        return '', ''

    def _compose(
        self,
        *,
        candidates: list[dict[str, Any]],
        auto_selected: dict[str, dict[str, Any]],
        explicit: Any,
    ) -> dict[str, Any]:
        """把用户指定、自动路由和绑定目录合成第一版生效集合。

        生效集合 = 绑定目录 ∩（路由 ∪ 用户指定）。用户指定优先；同一包按
        id/来源/版本去重；别名只用于查找，不用于把两个不同的包合成一个。
        未启用项不放进入选结果，单独进入 ``unbound`` 并带启用入口。
        """

        by_id, by_name = self._explicit_index(candidates)
        user_roles: set[str] = set()
        explicit_by_role: dict[str, list[dict[str, Any]]] = {}
        missing: list[dict[str, Any]] = []
        unbound: list[dict[str, Any]] = []
        conflicts: list[dict[str, Any]] = []
        seen_unbound: set[tuple[str, ...]] = set()
        seen_missing: set[tuple[str, str]] = set()

        def add_unbound(item: dict[str, Any], *, source: str, reason: str) -> None:
            key = self._package_key(item)
            if key in seen_unbound:
                return
            seen_unbound.add(key)
            unbound.append(self._unbound_row(item, source=source, reason=reason))

        def add_missing(row: dict[str, Any]) -> None:
            key = (str(row.get('id') or ''), str(row.get('role') or ''))
            if key in seen_missing:
                return
            seen_missing.add(key)
            if row.get('kind') == 'not_installed' and row.get('source') == 'user':
                row['install'] = {
                    'label': '去安装技能',
                    'url': SETTINGS_EXT_URL,
                    'target': '_parent',
                }
            missing.append(row)

        for raw in self._explicit_inputs(explicit):
            key = _text(raw.get('id') or raw.get('skill_id') or raw.get('name'))
            if not key:
                continue
            claimed = _MODEL_ROLE_ALIASES.get(_fold(raw.get('role') or raw.get('kind')), '')
            claimed = claimed if claimed in ROUTE_ROLES else ''
            display = _text(raw.get('name') or key)
            direct = by_id.get(_fold(key)) or []
            matches = direct or (by_name.get(_fold(key)) or [])
            if not matches:
                if claimed:
                    user_roles.add(claimed)
                add_missing(
                    {
                        'role': claimed,
                        'id': key,
                        'name': display,
                        'source': 'user',
                        'kind': 'not_installed',
                        'reason': (
                            f'用户指定的技能包「{display}」不在当次可用于路由的绑定目录中'
                            '（可能未安装、被排除或不是文体/领域/任务包），未静默替换；请核对后再选'
                        ),
                    }
                )
                continue
            unique = self._dedupe_items(matches)
            if len(unique) > 1:
                common_roles = {str(item.get('role') or '') for item in unique}
                common_role = next(iter(common_roles)) if len(common_roles) == 1 else ''
                if claimed:
                    user_roles.add(claimed)
                elif common_role in ROUTE_ROLES:
                    user_roles.add(common_role)
                conflicts.append(
                    {
                        'kind': 'ambiguous_explicit',
                        'role': claimed or common_role,
                        'roles': sorted(role for role in common_roles if role in ROUTE_ROLES),
                        'ids': [_text(item.get('id')) for item in unique],
                        'names': [_text(item.get('name')) for item in unique],
                        'reason': f'「{display}」同时匹配多个技能包，未替你猜测；请直接指定其中一个。',
                        'question': '你指定的是哪个技能包？',
                        'options': [self._item_ref(item) for item in unique],
                        'source': 'user',
                        'unresolved': True,
                        'kept': '',
                        'dropped': '',
                    }
                )
                continue
            item = unique[0]
            actual_role = _text(item.get('role'))
            if claimed and claimed != actual_role:
                user_roles.add(claimed)
                conflicts.append(
                    {
                        'kind': 'role_mismatch',
                        'role': claimed,
                        'roles': [claimed],
                        'ids': [_text(item.get('id'))],
                        'names': [_text(item.get('name'))],
                        'reason': (
                            f'「{_text(item.get("name"))}」是{ROLE_LABELS.get(actual_role, actual_role)}包，'
                            f'不是{ROLE_LABELS.get(claimed, claimed)}包；未按错误角色注入。'
                        ),
                        'question': '这个技能包应按哪个角色使用？',
                        'options': [self._item_ref(item)],
                        'source': 'user',
                        'unresolved': True,
                        'kept': '',
                        'dropped': '',
                    }
                )
                continue
            user_roles.add(actual_role)
            explicit_by_role.setdefault(actual_role, []).append(item)
            if not item.get('enabled', True):
                add_unbound(
                    item,
                    source='user',
                    reason=f'用户指定的「{_text(item.get("name"))}」已停用，启用后才会生效；未静默换用其它包。',
                )

        explicit_selected: dict[str, dict[str, Any]] = {}
        for role, items in explicit_by_role.items():
            unique = self._dedupe_items(items)
            if len(unique) > 1:
                label = ROLE_LABELS.get(role, role)
                conflicts.append(
                    {
                        'kind': 'role_limit',
                        'role': role,
                        'roles': [role],
                        'ids': [_text(item.get('id')) for item in unique],
                        'names': [_text(item.get('name')) for item in unique],
                        'reason': (
                            f'第一版组合最多只能选 1 个{label}包，不能同时使用'
                            f'{"、".join("「" + _text(item.get("name")) + "」" for item in unique)}。'
                        ),
                        'question': f'这次写作选哪个{label}包？',
                        'options': [self._item_ref(item) for item in unique],
                        'source': 'user',
                        'unresolved': True,
                        'kept': '',
                        'dropped': '',
                    }
                )
                continue
            item = unique[0]
            if not item.get('enabled', True):
                continue
            explicit_selected[role] = {
                **item,
                'source': 'user',
                'confidence': 1.0,
                'reason': '用户指定',
            }

        selected: dict[str, dict[str, Any]] = {}
        for role in ROUTE_ROLES:
            if role in user_roles:
                if role in explicit_selected:
                    selected[role] = explicit_selected[role]
                continue
            auto = auto_selected.get(role)
            if auto is None:
                continue
            if not auto.get('enabled', True):
                add_unbound(
                    auto,
                    source=_text(auto.get('source')) or 'route',
                    reason=(
                        f'{_text(auto.get("reason")) + "：" if auto.get("reason") else ""}'
                        f'选中的「{_text(auto.get("name"))}」已停用，启用后才会生效；未静默换用其它包。'
                    ),
                )
                continue
            selected[role] = auto

        # 互斥/可组合元数据：不硬拼。用户指定对自动项有优先权；双方都来自用户
        # 则交给用户澄清；双方都来自自动则按角色优先级确定保留一个并说明。
        while True:
            rows = [selected[role] for role in ROUTE_ROLES if role in selected]
            found = None
            for index, left in enumerate(rows):
                for right in rows[index + 1 :]:
                    kind, reason = self._pair_incompatibility(left, right)
                    if kind:
                        found = (left, right, kind, reason)
                        break
                if found:
                    break
            if not found:
                break
            left, right, kind, reason = found
            left_user = _text(left.get('source')) == 'user'
            right_user = _text(right.get('source')) == 'user'
            if left_user and right_user:
                selected.pop(left['role'], None)
                selected.pop(right['role'], None)
                kept = None
                dropped = None
                unresolved = True
                source = 'user'
            elif left_user or right_user:
                kept = left if left_user else right
                dropped = right if left_user else left
                selected.pop(dropped['role'], None)
                unresolved = False
                source = 'user+auto'
            elif _ROLE_PRIORITY.get(left['role'], 9) <= _ROLE_PRIORITY.get(right['role'], 9):
                kept, dropped = left, right
                selected.pop(dropped['role'], None)
                unresolved = False
                source = 'auto'
            else:
                kept, dropped = right, left
                selected.pop(dropped['role'], None)
                unresolved = False
                source = 'auto'
            kept_name = _text(kept.get('name')) if kept else ''
            dropped_name = _text(dropped.get('name')) if dropped else ''
            if unresolved:
                conclusion = '双方都是你指定的，未自动二选一。'
            else:
                conclusion = f'保留「{kept_name}」，未注入「{dropped_name}」。'
            conflicts.append(
                {
                    'kind': kind,
                    'role': '',
                    'roles': [str(left.get('role') or ''), str(right.get('role') or '')],
                    'ids': [_text(left.get('id')), _text(right.get('id'))],
                    'names': [_text(left.get('name')), _text(right.get('name'))],
                    'reason': (
                        f'「{_text(left.get("name"))}」和「{_text(right.get("name"))}」{reason}，'
                        f'不能硬组合。{conclusion}'
                    ),
                    'question': '这两个技能包不能同时使用，要保留哪一个？',
                    'options': [self._item_ref(left), self._item_ref(right)],
                    'source': source,
                    'unresolved': unresolved,
                    'kept': _text(kept.get('id')) if kept else '',
                    'dropped': _text(dropped.get('id')) if dropped else '',
                    'dropped_role': _text(dropped.get('role')) if dropped else '',
                }
            )

        return {
            'selected': selected,
            'unbound': unbound,
            'missing': missing,
            'conflicts': conflicts,
        }

    @staticmethod
    def _fallback_record(selected: dict[str, dict[str, Any]], composed: dict[str, Any]) -> dict[str, Any]:
        """没有可用文体包时的通用写作兜底说明（不伪造虚拟技能包）。"""

        unbound = any(row.get('role') == 'writing' for row in composed.get('unbound') or [])
        conflicts = composed.get('conflicts') or []
        unresolved = any(
            'writing' in (row.get('roles') or []) and row.get('unresolved') for row in conflicts
        )
        dropped = any(row.get('dropped_role') == 'writing' for row in conflicts if not row.get('unresolved'))
        user_missing = any(
            row.get('role') == 'writing' and row.get('source') == 'user'
            for row in composed.get('missing') or []
        )
        used = 'writing' not in selected and not (unbound or unresolved or dropped or user_missing)
        return {
            'used': used,
            'role': 'writing',
            'kind': 'default_profile',
            'profile_id': 'default',
            'name': '现有默认写作档案',
            'reason': (
                '没有匹配到可用的文体包，写作暂按现有默认写作档案继续；建议安装或启用合适的文体包。'
                if used
                else ''
            ),
        }

    # ------------------------------------------------------------------ model
    async def _request_context(self):
        if self._request_context_fn is not None:
            return await self._request_context_fn()
        webchat = getattr(self.ap, 'product_web_chat', None) if self.ap is not None else None
        if webchat is not None and hasattr(webchat, '_request_context'):
            return await webchat._request_context()
        raise ProductWritingRouteError('缺少模型请求上下文', 'model_unavailable')

    async def _default_model_call(self, messages: list[dict[str, Any]], model_uuid: str) -> tuple[str, dict[str, str]]:
        if self.ap is None:
            raise ProductWritingRouteError('模型服务不可用', 'model_unavailable')
        try:
            from ..api.application import capabilities
        except Exception as exc:  # noqa: BLE001
            raise ProductWritingRouteError(f'模型调用能力不可用：{exc}', 'model_unavailable') from exc
        context = await self._request_context()
        service = getattr(self.ap, 'llm_model_service', None)
        requested = _text(model_uuid)
        if not requested and service is not None:
            requested = _text(await service.get_default_model(context))
        if not requested:
            raise ProductWritingRouteError('工作区默认模型尚未配置', 'model_unavailable')
        model = await capabilities.llm_model(self.ap, context, requested)
        entity = getattr(model, 'model_entity', None)
        info = {
            'uuid': _text(getattr(entity, 'uuid', '') or requested),
            'name': _text(getattr(entity, 'name', '')),
        }
        message = await capabilities.invoke_llm(
            self.ap,
            context,
            model,
            [dict(item) for item in messages],
            extra_args={'temperature': 0.0, 'max_tokens': 1200},
            remove_think=True,
        )
        return _message_text(message), info

    async def _invoke_model(
        self, messages: list[dict[str, Any]], model_uuid: str
    ) -> tuple[str, dict[str, str]]:
        if self._call_model_fn is not None:
            result = await self._call_model_fn(messages=messages, model_uuid=model_uuid)
            if isinstance(result, tuple) and len(result) == 2:
                return str(result[0] or ''), {
                    'uuid': _text(result[1].get('uuid')) if isinstance(result[1], dict) else _text(model_uuid),
                    'name': _text(result[1].get('name')) if isinstance(result[1], dict) else '',
                }
            return str(result or ''), {'uuid': _text(model_uuid), 'name': ''}
        return await self._default_model_call(messages, model_uuid)

    @staticmethod
    def _model_payload(
        need_brief: Any,
        text: str,
        candidates: list[dict[str, Any]],
        ask_roles: list[str],
        locked: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        by_role: dict[str, list[dict[str, Any]]] = {role: [] for role in ROUTE_ROLES}
        for item in sorted(candidates, key=lambda row: (-float(row['score']), row['id'])):
            by_role.setdefault(item['role'], []).append(item)
        candidate_rows = []
        for role in ROUTE_ROLES:
            for item in by_role.get(role, [])[:MAX_MODEL_CANDIDATES]:
                candidate_rows.append(
                    {
                        'id': item['id'],
                        'role': role,
                        'name': item['name'],
                        'description': item['description'][:200],
                        'triggers': item['triggers'][:12],
                        'task': item['task'],
                        'domain': item['domain'],
                        'enabled': item['enabled'],
                        'rule_score': item['score'],
                        'rule_reason': item['reason'],
                    }
                )
        return {
            'request': str(text or '')[:2500],
            'need_brief': need_brief if isinstance(need_brief, dict) else {},
            'ask_roles': ask_roles,
            'locked': {
                role: {'id': item['id'], 'name': item['name']} for role, item in locked.items()
            },
            'candidates': candidate_rows,
            'output_schema': {
                'skills': [
                    {
                        'id': '候选 id',
                        'role': 'writing|domain|task',
                        'reason': '简短理由',
                        'confidence': 0.0,
                    }
                ],
                'missing': [],
            },
        }

    @staticmethod
    def _validate_model_output(
        parsed: dict[str, Any] | None,
        candidates: dict[str, dict[str, Any]],
        ask_roles: list[str],
        required_roles: list[str],
    ) -> tuple[dict[str, dict[str, Any]] | None, str, str]:
        if not isinstance(parsed, dict):
            return None, 'bad_json', '模型没有返回 JSON 对象'
        rows = parsed.get('skills')
        if not isinstance(rows, list):
            return None, 'bad_json', '模型输出缺少 skills 数组'
        selected: dict[str, dict[str, Any]] = {}
        for row in rows:
            if not isinstance(row, dict):
                return None, 'bad_json', 'skills 中有非对象项'
            skill_id = _text(row.get('id'))
            if not skill_id:
                return None, 'bad_json', 'skills 中有空 id'
            candidate = candidates.get(skill_id)
            if candidate is None:
                return None, 'unknown_id', f'模型给出了候选外的 id：{skill_id}'
            claimed = _MODEL_ROLE_ALIASES.get(_fold(row.get('role') or row.get('kind')), '')
            if claimed and claimed != candidate['role']:
                return None, 'unknown_id', f'模型把 {skill_id} 标成了 {claimed}，实际是 {candidate["role"]}'
            role = candidate['role']
            if role not in ask_roles:
                continue
            current = selected.get(role)
            confidence = _clamp(row.get('confidence'), 0.75)
            if current is None or confidence > float(current.get('confidence') or 0.0):
                selected[role] = {
                    **candidate,
                    'source': 'model',
                    'confidence': confidence,
                    'reason': _text(row.get('reason'))[:300] or '模型从候选中选中',
                }
        for role in required_roles:
            if role not in selected:
                return None, 'bad_json', f'模型没有为 {role} 选出候选'
        return selected, 'ok', ''

    async def _model_select(
        self,
        *,
        need_brief: Any,
        text: str,
        candidates: list[dict[str, Any]],
        ask_roles: list[str],
        required_roles: list[str],
        locked: dict[str, dict[str, Any]],
        model_uuid: str,
    ) -> dict[str, Any]:
        by_id = {item['id']: item for item in candidates}
        payload = self._model_payload(need_brief, text, candidates, ask_roles, locked)
        base_messages = [
            {'role': 'system', 'content': _ROUTE_SYSTEM_PROMPT},
            {'role': 'user', 'content': json.dumps(payload, ensure_ascii=False)},
        ]
        messages = list(base_messages)
        started = time.monotonic()
        failures: list[dict[str, Any]] = []
        status = 'error'
        reason = ''
        model_info: dict[str, str] = {'uuid': _text(model_uuid), 'name': ''}
        for attempt in range(1, MAX_MODEL_ATTEMPTS + 1):
            try:
                text_out, info = await asyncio.wait_for(
                    self._invoke_model(messages, model_uuid), timeout=self.timeout
                )
            except (asyncio.TimeoutError, TimeoutError):
                status, reason = 'timeout', f'模型调用超过 {self.timeout:.1f}s'
            except ProductWritingRouteError as exc:
                status, reason = exc.code or 'error', str(exc)[:300]
            except Exception as exc:  # noqa: BLE001 - 模型失败走回退，不阻断写作
                status, reason = 'error', f'{type(exc).__name__}: {str(exc)[:240]}'
            else:
                if info:
                    model_info = {**model_info, **info}
                parsed = _parse_json_object(text_out)
                selected, status, reason = self._validate_model_output(
                    parsed, by_id, ask_roles, required_roles
                )
                if selected is not None:
                    return {
                        'ok': True,
                        'selected': selected,
                        'attempts': attempt,
                        'status': 'ok',
                        'reason': '',
                        'failures': failures,
                        'elapsed_ms': int((time.monotonic() - started) * 1000),
                        'model': model_info,
                    }
            failures.append({'attempt': attempt, 'status': status, 'reason': reason})
            if attempt < MAX_MODEL_ATTEMPTS:
                messages = list(base_messages)
                messages.append(
                    {
                        'role': 'user',
                        'content': (
                            f'上一次输出无效（{status}：{reason}）。请重新只输出严格 JSON；'
                            f'只能使用候选列表里的 id，不要解释，不要 Markdown。'
                        ),
                    }
                )
        return {
            'ok': False,
            'selected': {},
            'attempts': MAX_MODEL_ATTEMPTS,
            'status': status,
            'reason': reason,
            'failures': failures,
            'elapsed_ms': int((time.monotonic() - started) * 1000),
            'model': model_info,
        }

    # ------------------------------------------------------------------ public
    async def options(self, catalog: Any = None) -> list[dict[str, Any]]:
        """确认前调整/输入条手选可用的候选（只读、不调用模型），含已停用项。"""

        catalog_data = await self._load_catalog(catalog)
        rows = self._build_candidates(catalog_data)
        return [
            {
                'id': item['id'],
                'role': item['role'],
                'name': item['name'],
                'enabled': bool(item.get('enabled', True)),
                'aliases': list(item.get('aliases') or []),
                'legacy_id': str(item.get('legacy_id') or ''),
                'summary': str(item.get('description') or ''),
                'triggers': list(item.get('triggers') or []),
                'revision': item.get('revision') or '',
                'digest': item.get('digest') or '',
            }
            for item in rows
        ]

    async def validate_explicit(self, skills: Any) -> list[str]:
        """校验请求里的 ``skills``；不跑自动路由、不调模型，返回可展示的问题。

        只检查用户明确指定的包：不存在、已停用、同角色多个或双方互斥。
        自动路由缺包由正常确认卡说明，不在这里当成用户选择错误。
        """

        rows = self._explicit_inputs(skills)
        if not rows:
            return []
        plan = await self.route({}, text='', explicit=rows, allow_auto=False)
        problems: list[str] = []
        for row in plan.get('missing') or []:
            if isinstance(row, dict) and row.get('source') == 'user':
                problems.append(str(row.get('reason') or '指定的技能包不可用'))
        for row in plan.get('unbound') or []:
            if isinstance(row, dict) and row.get('source') == 'user':
                problems.append(str(row.get('reason') or '指定的技能包已停用'))
        for row in plan.get('conflicts') or []:
            if isinstance(row, dict) and row.get('unresolved') and row.get('source') == 'user':
                problems.append(str(row.get('reason') or '技能选择存在冲突'))
        return list(dict.fromkeys(problems))

    async def route(
        self,
        need_brief: Any,
        *,
        text: str = '',
        model_uuid: str = '',
        catalog: Any = None,
        explicit: Any = None,
        allow_auto: bool = True,
    ) -> dict[str, Any]:
        """路由并组合；``explicit`` 为用户指定的技能包 id/legacy/展示名/别名。

        ``allow_auto=False`` 用于确认前手工调整：只按用户列表重建生效集合，
        不跑规则、不调用模型；旧调用方默认仍是自动路由。
        """

        started = time.monotonic()
        catalog_data = await self._load_catalog(catalog)
        candidates = self._build_candidates(catalog_data)
        self._score_candidates(candidates, need_brief, text)
        by_role: dict[str, list[dict[str, Any]]] = {role: [] for role in ROUTE_ROLES}
        for item in candidates:
            by_role.setdefault(item['role'], []).append(item)
        _genre_id, _genre_name, domains, _task_id, _task_name = self._need_parts(need_brief)
        locked: dict[str, dict[str, Any]] = {}
        ask_roles: list[str] = []
        for role in ROUTE_ROLES:
            if not allow_auto:
                break
            group = by_role.get(role) or []
            if not group:
                continue
            picked = self._fast_pick(group)
            if picked is not None:
                locked[role] = picked
                continue
            if role == 'domain' and not domains:
                # 领域是可选项；A1 未要求且规则也没有命中时，不为了路由额外问模型。
                if not any(item['score'] > 0 for item in group):
                    continue
            ask_roles.append(role)
        required_roles = [
            role
            for role in ask_roles
            if role in ('writing', 'task') or (role == 'domain' and bool(domains))
        ]
        model_result: dict[str, Any] | None = None
        selected: dict[str, dict[str, Any]] = {}
        for role, item in locked.items():
            selected[role] = {
                **item,
                'source': 'rule',
                'confidence': self._rule_confidence(item),
            }
        model_used = False
        model_failed = False
        fallback_reason = ''
        if allow_auto and ask_roles and any(by_role.get(role) for role in ask_roles):
            model_result = await self._model_select(
                need_brief=need_brief,
                text=text,
                candidates=candidates,
                ask_roles=ask_roles,
                required_roles=required_roles,
                locked=locked,
                model_uuid=model_uuid,
            )
            model_used = True
            if model_result['ok']:
                for role, item in (model_result.get('selected') or {}).items():
                    if role in ask_roles:
                        selected[role] = item
            else:
                model_failed = True
                fallback_reason = str(model_result.get('reason') or '模型路由失败')
                for role in ask_roles:
                    picked = self._fallback_pick(by_role.get(role) or [])
                    if picked is not None:
                        selected[role] = {
                            **picked,
                            'source': 'fallback',
                            'confidence': self._rule_confidence(picked, fallback=True),
                        }
        composed = self._compose(
            candidates=candidates,
            auto_selected=selected,
            explicit=explicit,
        )
        selected = composed['selected']
        unbound = composed['unbound']
        conflicts = composed['conflicts']
        explicit_missing = composed['missing']
        skills = []
        for role in ROUTE_ROLES:
            item = selected.get(role)
            if item is None:
                continue
            skills.append(
                {
                    'id': item['id'],
                    'role': role,
                    'name': item['name'],
                    'task': list(item.get('task') or []),
                    'roles': list(item.get('roles') or []),
                    'deliverable': str(item.get('deliverable') or ''),
                    'requires_tools': list(item.get('requires_tools') or []),
                    'kb_scope': str(item.get('kb_scope') or ''),
                    'preferred_sources': str(item.get('preferred_sources') or ''),
                    'review_profile': str(item.get('review_profile') or ''),
                    'revision': item.get('revision') or '',
                    'digest': item.get('digest') or '',
                    'enabled': bool(item.get('enabled', True)),
                    'reason': item.get('reason') or '',
                    'confidence': _clamp(item.get('confidence'), 0.75),
                    'source': item.get('source') or 'rule',
                }
            )
        tools_needed = sorted(
            {
                tool
                for role in ROUTE_ROLES
                for tool in ((selected.get(role) or {}).get('requires_tools') or [])
                if str(tool or '').strip()
            }
        )
        unbound_roles = {str(row.get('role') or '') for row in unbound}
        unresolved_roles = {
            str(role)
            for row in conflicts
            if row.get('unresolved')
            for role in (row.get('roles') or [])
        }
        explicit_missing_roles = {
            str(row.get('role') or '') for row in explicit_missing if row.get('role')
        }
        dropped_roles = {
            str(row.get('dropped_role') or '')
            for row in conflicts
            if not row.get('unresolved') and row.get('dropped_role')
        }
        missing = list(explicit_missing)
        for role in ('writing', 'task'):
            if role in selected:
                continue
            if role in unbound_roles or role in unresolved_roles or role in explicit_missing_roles:
                continue
            if not by_role.get(role):
                reason = f'没有可用的{ROLE_LABELS[role]}包，请到设置里安装或启用'
                kind = 'no_candidate'
            elif not allow_auto:
                reason = f'确认前调整后未选择{ROLE_LABELS[role]}包；确认后会按当前选择运行'
                kind = 'manual_removed'
            elif role in dropped_roles:
                reason = (
                    f'自动选中的{ROLE_LABELS[role]}包与已选包互斥，未硬组合；'
                    f'请重新选择{ROLE_LABELS[role]}包'
                )
                kind = 'conflict_dropped'
            elif model_failed:
                reason = f'模型路由失败（{fallback_reason}），规则也未选出{ROLE_LABELS[role]}包'
                kind = 'model_failed'
            else:
                reason = f'规则/模型未选出{ROLE_LABELS[role]}包'
                kind = 'not_selected'
            missing.append({'role': role, 'reason': reason, 'kind': kind})
        if (
            bool(domains)
            and 'domain' not in selected
            and 'domain' not in unbound_roles
            and 'domain' not in unresolved_roles
            and 'domain' not in explicit_missing_roles
        ):
            if not allow_auto:
                domain_reason = '确认前调整后未选择领域包；确认后会按当前选择运行'
                domain_kind = 'manual_removed'
            elif 'domain' in dropped_roles:
                domain_reason = '自动选中的领域包与已选包互斥，未硬组合；请重新选择领域包'
                domain_kind = 'conflict_dropped'
            else:
                domain_reason = '要求的领域没有匹配到候选，需补充或启用领域包'
                domain_kind = 'no_candidate'
            missing.append(
                {
                    'role': 'domain',
                    'name': '、'.join(item['name'] or item['id'] for item in domains) or '领域',
                    'reason': domain_reason,
                    'kind': domain_kind,
                }
            )
        if not allow_auto:
            source = 'user' if skills else 'manual'
            path = 'manual'
        elif model_failed:
            source = 'fallback'
            path = 'fallback'
        elif model_used:
            source = 'model'
            path = 'mixed' if locked else 'model'
        else:
            source = 'rule'
            path = 'fast_rule'
        if any(item.get('source') == 'user' for item in skills):
            # 用户指定由组合层冻结；自动路由的 source 仍保留在 model/fallback 记录里。
            source = 'user'
        needs_clarification = any(row.get('unresolved') for row in conflicts)
        fallback = self._fallback_record(
            selected,
            {
                'unbound': unbound,
                'conflicts': conflicts,
                'missing': explicit_missing,
            },
        )
        model_record = {
            'uuid': '',
            'name': '',
            'elapsed_ms': 0,
            'attempts': 0,
            'status': 'not_called',
            'reason': '规则快路径命中' if not model_used else '',
            'failures': [],
        }
        if model_result is not None:
            model_record.update(
                {
                    'uuid': (model_result.get('model') or {}).get('uuid') or _text(model_uuid),
                    'name': (model_result.get('model') or {}).get('name') or '',
                    'elapsed_ms': int(model_result.get('elapsed_ms') or 0),
                    'attempts': int(model_result.get('attempts') or 0),
                    'status': str(model_result.get('status') or 'error'),
                    'reason': str(model_result.get('reason') or ''),
                    'failures': list(model_result.get('failures') or []),
                }
            )
        if not allow_auto:
            model_record['reason'] = '确认前手动调整，未调用模型'
        snapshot_source = json.dumps(
            [
                {
                    'id': item['id'],
                    'role': item['role'],
                    'revision': item['revision'],
                    'digest': item['digest'],
                    'enabled': item['enabled'],
                    'package_source': item['package_source'],
                    'legacy_id': item['legacy_id'],
                    'aliases': item['aliases'],
                    'excludes': item['excludes'],
                    'compatible_with': item['compatible_with'],
                }
                for item in candidates
            ],
            ensure_ascii=False,
            sort_keys=True,
        )
        snapshot = 'snap-' + hashlib.sha256(snapshot_source.encode('utf-8')).hexdigest()[:16]
        confidence_values = [float(item['confidence']) for item in skills]
        route_ms = int((time.monotonic() - started) * 1000)
        return {
            'route_version': ROUTE_VERSION,
            'skills': skills,
            'missing': missing,
            'unbound': unbound,
            'conflicts': conflicts,
            'needs_clarification': needs_clarification,
            'fallback': fallback,
            'tools_needed': tools_needed,
            'source': source,
            'path': path,
            'confidence': min(confidence_values) if confidence_values else 0.0,
            'catalog_snapshot': snapshot,
            'catalog_size': len(candidates),
            'model': model_record,
            'fallback_reason': fallback_reason if model_failed else '',
            'route_ms': route_ms,
        }


# 兼容更短的模块级称呼；实现只有一个，避免测试/调用方各建一套。
WritingRouteService = ProductWritingRouteService


def none_or_name(candidate: dict[str, Any]) -> set[str]:
    """任务包匹配用：id、legacy_id、名称、别名、task 值统一成小写集合。"""
    values = {
        _fold(candidate.get('id')),
        _fold(candidate.get('legacy_id')),
        _fold(candidate.get('name')),
    }
    values.update(_fold(item) for item in candidate.get('aliases') or [])
    values.update(_fold(item) for item in candidate.get('task') or [])
    values.discard('')
    return values


__all__ = [
    'FAST_PATH_MIN_MARGIN',
    'FAST_PATH_MIN_SCORE',
    'MAX_MODEL_ATTEMPTS',
    'ProductWritingRouteError',
    'ProductWritingRouteService',
    'ROLE_LABELS',
    'WritingRouteService',
    'ROUTE_ROLES',
    'ROUTE_VERSION',
]
