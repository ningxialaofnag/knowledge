"""T2-2 技能路由服务：候选、规则快路径、受限模型选择与失败回退。

只处理写作技能包（文体/领域/任务），不新增写作角色，也不改 A1–A8 主链路。
用户显式技能（T2-5）、1+0~1+1 组合与生效集合（T2-3）、route_plan 落库与确认卡
（T2-4）在后续任务调用本服务；本模块只返回可复查的路由结论。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)

ROUTE_ROLES = ('writing', 'domain', 'task')
ROLE_LABELS = {'writing': '文体', 'domain': '领域', 'task': '任务'}
ROUTE_VERSION = 'route-v1'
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
                    'domain': _split(raw.get('domain')),
                    'doctype': _text(raw.get('doctype')),
                    'aliases': _split(raw.get('aliases')),
                    'legacy_id': _text(raw.get('legacy_id')),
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
    async def route(
        self,
        need_brief: Any,
        *,
        text: str = '',
        model_uuid: str = '',
        catalog: Any = None,
    ) -> dict[str, Any]:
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
        if ask_roles and any(by_role.get(role) for role in ask_roles):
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
                    'revision': item.get('revision') or '',
                    'digest': item.get('digest') or '',
                    'enabled': bool(item.get('enabled', True)),
                    'reason': item.get('reason') or '',
                    'confidence': _clamp(item.get('confidence'), 0.75),
                    'source': item.get('source') or 'rule',
                }
            )
        missing = []
        missing_domains = bool(domains) and 'domain' not in selected
        for role in ('writing', 'task'):
            if role in selected:
                continue
            if not by_role.get(role):
                reason = f'没有可用的{ROLE_LABELS[role]}包，请到设置里安装或启用'
            elif model_failed:
                reason = f'模型路由失败（{fallback_reason}），规则也未选出{ROLE_LABELS[role]}包'
            else:
                reason = f'规则/模型未选出{ROLE_LABELS[role]}包'
            missing.append({'role': role, 'reason': reason})
        if missing_domains:
            missing.append(
                {
                    'role': 'domain',
                    'name': '、'.join(item['name'] or item['id'] for item in domains) or '领域',
                    'reason': '要求的领域没有匹配到候选，需补充或启用领域包',
                }
            )
        if model_failed:
            source = 'fallback'
            path = 'fallback'
        elif model_used:
            source = 'model'
            path = 'mixed' if locked else 'model'
        else:
            source = 'rule'
            path = 'fast_rule'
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
        snapshot_source = json.dumps(
            [
                {
                    'id': item['id'],
                    'role': item['role'],
                    'revision': item['revision'],
                    'digest': item['digest'],
                    'enabled': item['enabled'],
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
