"""产品意图路由：把一条用户消息分到 chat / writing / command。

判定主体直接复用 ``kb_core.writing.intent``（旧 writing_v2 的同一份规则），
这里不重新实现「写/聊」判断，只做三件事：

1. 命令（以 ``/`` 开头）显式识别，避免 ``/写一份通知`` 被误判成写作任务；
2. 读可选 ``product/routing.json`` 的少量覆盖规则，便于配置但不改代码；
3. 输出稳定的产品路由结论，写/聊模糊时始终落到 chat。

``classify`` 不调用模型、不访问网络，纯函数，便于逐条钉死与回归。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable, Mapping

from kb_core.writing import intent as _intent

ROUTING_FILENAME = 'routing.json'
DEFAULT_ROUTING_PATH = Path(__file__).with_name(ROUTING_FILENAME)
DEFAULT_KIND = 'chat'
VALID_KINDS = {'chat', 'writing', 'command'}
MAX_TEXT_LENGTH = 100_000
_COMMAND_RE = re.compile(r'^\s*(?:/|／|!|！)(?=\S)')


class RoutingConfigError(ValueError):
    """routing.json 格式或取值不合法。"""


def _normalize_kind(value: Any, field: str) -> str:
    kind = str(value or '').strip().casefold()
    if kind not in VALID_KINDS:
        raise RoutingConfigError(f'{field} 必须是 chat/writing/command 之一，实际 {value!r}')
    return kind


def _validate_rule(index: int, rule: Any) -> dict[str, Any]:
    if not isinstance(rule, dict):
        raise RoutingConfigError(f'rules[{index}] 必须是对象')
    kind = _normalize_kind(rule.get('kind'), f'rules[{index}].kind')
    reason = str(rule.get('reason') or '').strip()
    match = rule.get('match')
    if not isinstance(match, dict):
        raise RoutingConfigError(f'rules[{index}].match 必须是对象')
    allowed = {'contains', 'prefix', 'suffix', 'regex'}
    unknown = sorted(set(match) - allowed)
    if unknown:
        raise RoutingConfigError(f'rules[{index}].match 含未知字段：{unknown}')
    cleaned: dict[str, Any] = {}
    for name in ('contains', 'prefix', 'suffix'):
        if name not in match:
            continue
        values = match[name]
        if isinstance(values, str):
            values = [values]
        if not isinstance(values, list) or not values or any(not isinstance(item, str) or not item for item in values):
            raise RoutingConfigError(f'rules[{index}].match.{name} 必须是非空字符串列表')
        cleaned[name] = list(values)
    if 'regex' in match:
        patterns = match['regex']
        if isinstance(patterns, str):
            patterns = [patterns]
        if (
            not isinstance(patterns, list)
            or not patterns
            or any(not isinstance(item, str) or not item for item in patterns)
        ):
            raise RoutingConfigError(f'rules[{index}].match.regex 必须是非空字符串列表')
        for pattern in patterns:
            try:
                re.compile(pattern)
            except re.error as exc:
                raise RoutingConfigError(f'rules[{index}].match.regex 非法：{pattern}（{exc}）') from exc
        cleaned['regex'] = list(patterns)
    if not cleaned:
        raise RoutingConfigError(f'rules[{index}].match 至少要给 contains/prefix/suffix/regex 之一')
    return {'kind': kind, 'reason': reason, 'match': cleaned}


class ProductRouter:
    """确定性的产品意图路由器（无外部依赖）。"""

    def __init__(self, config_path: str | Path | None = None) -> None:
        self.config_path = Path(config_path) if config_path else DEFAULT_ROUTING_PATH
        self.config = self.load_config(self.config_path)

    @staticmethod
    def load_config(path: Path) -> dict[str, Any]:
        try:
            raw = json.loads(path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            raw = {}
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RoutingConfigError(f'路由配置无法读取：{path}（{exc}）') from exc
        if not isinstance(raw, dict):
            raise RoutingConfigError(f'路由配置必须是对象：{path}')
        version = raw.get('version', 1)
        if version != 1:
            raise RoutingConfigError(f'路由配置版本不支持：{version!r}')
        config: dict[str, Any] = {
            'version': 1,
            'default': _normalize_kind(raw.get('default', DEFAULT_KIND), 'default'),
            'ambiguous': _normalize_kind(raw.get('ambiguous', 'chat'), 'ambiguous'),
            'writing_hint': str(raw.get('writing_hint') or '可以按写作流程生成稿子'),
            'rules': [],
        }
        if config['ambiguous'] != 'chat':
            raise RoutingConfigError('ambiguous 必须是 chat：写/聊模糊时不允许自动进入成稿')
        if config['default'] not in {'chat', 'writing'}:
            raise RoutingConfigError('default 只能是 chat 或 writing')
        rules = raw.get('rules', [])
        if not isinstance(rules, list):
            raise RoutingConfigError('rules 必须是列表')
        config['rules'] = [_validate_rule(index, rule) for index, rule in enumerate(rules)]
        return config

    def _rule_matches(self, text: str, match: Mapping[str, Any]) -> bool:
        folded = text.casefold()
        for needle in match.get('contains', []):
            if needle.casefold() in folded:
                return True
        for prefix in match.get('prefix', []):
            if text.startswith(prefix):
                return True
        for suffix in match.get('suffix', []):
            if text.endswith(suffix):
                return True
        for pattern in match.get('regex', []):
            if re.search(pattern, text, flags=re.IGNORECASE):
                return True
        return False

    @staticmethod
    def _command(text: str) -> bool:
        return bool(_COMMAND_RE.match(text or ''))

    def classify(self, text: str, attachments: Iterable[Any] | None = None) -> dict[str, Any]:
        """返回一条稳定的产品路由结论。

        ``attachments`` 仅作为事实记录，不单凭附件把普通提问误送进成稿流程；
        改稿类请求由文本里的动词/文种（旧规则）决定。
        """

        original = text if isinstance(text, str) else ''
        stripped = original.strip()
        attachment_list = list(attachments or [])
        if len(stripped) > MAX_TEXT_LENGTH:
            raise ValueError(f'消息过长（最多 {MAX_TEXT_LENGTH} 字）')
        base = {
            'text': stripped,
            'attachments': len(attachment_list),
            'is_task': False,
            'task_type': '',
            'genre': '',
            'reason': '',
            'hint': '',
        }
        if not stripped:
            return {**base, 'kind': 'chat', 'reason': '空消息', 'hint': ''}
        if self._command(original):
            return {**base, 'kind': 'command', 'reason': '命令由 LangBot 命令处理器先行处理'}
        for rule in self.config['rules']:
            if self._rule_matches(stripped, rule['match']):
                kind = rule['kind']
                return {
                    **base,
                    'kind': kind,
                    'is_task': kind == 'writing',
                    'task_type': _intent.detect_task_type(stripped) if kind == 'writing' else '',
                    'genre': _intent.detect_genre(stripped) if kind == 'writing' else '',
                    'reason': rule['reason'] or f'路由规则命中：{kind}',
                }
        verdict = _intent.classify(stripped)
        kind = 'writing' if verdict.get('is_task') else 'chat'
        return {
            **base,
            'kind': kind,
            'is_task': bool(verdict.get('is_task')),
            'task_type': verdict.get('task_type') or '',
            'genre': verdict.get('genre') or '',
            'reason': verdict.get('reason') or '',
            'hint': self.config['writing_hint'] if kind == 'chat' else '',
        }


__all__ = [
    'DEFAULT_ROUTING_PATH',
    'ProductRouter',
    'ROUTING_FILENAME',
    'RoutingConfigError',
]
