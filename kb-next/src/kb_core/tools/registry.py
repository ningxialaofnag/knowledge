# 由 scripts/extract_kb_core.py 从 rag-stack/tools/registry.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/registry.py — 工具注册表。

每个工具声明四件事：叫什么、什么时候用、参数长什么样、谁去执行。
注册表负责：把声明翻译成模型能懂的 JSON Schema、执行前校验参数、记录轨迹。

用法：
    from kb_core.tools.registry import registry, tool

    @tool(name='kb_search',
          description='在知识库中检索资料。用户问历史信息、找依据、找素材时先用它。',
          parameters={
              'type': 'object',
              'properties': {
                  'query': {'type': 'string', 'description': '检索关键词'},
                  'top_k': {'type': 'integer', 'description': '返回条数', 'default': 5},
              },
              'required': ['query'],
          })
    def kb_search(query, top_k=5):
        ...

    registry.schemas()                    # -> OpenAI tools 数组
    registry.invoke('kb_search', {...})   # -> ToolResult
"""
from __future__ import annotations

import contextvars
import inspect
import json
import time
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable

# 权限等级：read 只读；write 会改文件/入库；danger 需要人工确认
PERM_READ = 'read'
PERM_WRITE = 'write'
PERM_DANGER = 'danger'


class ToolError(Exception):
    """工具自身的可预期错误，会被翻译成 status=error 回灌给模型。"""


# 长任务（长文档、PPT）执行中想告诉用户「现在到哪一步了」。
# 用 ContextVar 而不是全局变量：每个工具在自己的执行上下文里上报，
# 并发的多个会话不会串台。
_progress_var: contextvars.ContextVar = contextvars.ContextVar(
    'tool_progress_sink', default=None)


def set_progress_sink(sink) -> None:
    """由执行器在工具线程里设置上报出口。"""
    _progress_var.set(sink)


def progress(message: str) -> None:
    """工具内部调用：上报一条进度。没有消费者时静默丢弃。"""
    sink = _progress_var.get(None)
    if sink is None or not message:
        return
    try:
        sink(str(message))
    except Exception:
        pass


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict
    fn: Callable
    permission: str = PERM_READ
    timeout: int = 120
    # 是否允许在 IM 等无人值守场景执行（danger 默认不允许）
    allow_unattended: bool = True

    def openai_schema(self) -> dict:
        return {
            'type': 'function',
            'function': {
                'name': self.name,
                'description': self.description,
                'parameters': self.parameters,
            },
        }


@dataclass
class ToolResult:
    name: str
    status: str                     # ok | error | needs_approval | timeout
    content: str = ''
    error: str = ''
    elapsed_ms: int = 0
    data: Any = field(default=None)

    def to_message(self, call_id: str) -> dict:
        """转成喂回模型的 tool 消息。"""
        body = self.content if self.status == 'ok' else f'ERROR: {self.error or self.status}'
        return {'role': 'tool', 'tool_call_id': call_id, 'content': body}

    def summary(self, limit: int = 200) -> str:
        s = self.content if self.status == 'ok' else (self.error or self.status)
        s = (s or '').replace('\n', ' ')
        return s[:limit]


# --- 参数校验（JSON Schema 的实用子集） -----------------------------------

_TYPE_MAP = {
    'string': str,
    'integer': int,
    'number': (int, float),
    'boolean': bool,
    'array': list,
    'object': dict,
}


def _coerce(value, schema: dict):
    """把模型给的参数尽量收敛到声明类型；无法收敛就抛错。"""
    t = schema.get('type')
    if t is None:
        return value

    if t == 'integer':
        if isinstance(value, bool):
            raise ToolError(f'期望整数，收到布尔值 {value!r}')
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str) and value.strip().lstrip('-').isdigit():
            return int(value.strip())
        raise ToolError(f'期望整数，收到 {value!r}')

    if t == 'number':
        if isinstance(value, bool):
            raise ToolError(f'期望数字，收到布尔值 {value!r}')
        if isinstance(value, (int, float)):
            return value
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                pass
        raise ToolError(f'期望数字，收到 {value!r}')

    if t == 'boolean':
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.lower() in ('true', 'false'):
            return value.lower() == 'true'
        raise ToolError(f'期望布尔值，收到 {value!r}')

    if t == 'array':
        if not isinstance(value, list):
            raise ToolError(f'期望数组，收到 {type(value).__name__}')
        items = schema.get('items') or {}
        return [_coerce(v, items) for v in value]

    if t == 'object':
        if not isinstance(value, dict):
            raise ToolError(f'期望对象，收到 {type(value).__name__}')
        return value

    if t == 'string':
        if isinstance(value, str):
            return value
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return str(value)
        raise ToolError(f'期望字符串，收到 {value!r}')

    expected = _TYPE_MAP.get(t)
    if expected and not isinstance(value, expected):
        raise ToolError(f'期望 {t}，收到 {type(value).__name__}')
    return value


def validate_args(schema: dict, args: dict) -> dict:
    """按 schema 校验并归一化参数，返回可直接 **kwargs 的 dict。"""
    if not isinstance(args, dict):
        raise ToolError('工具参数必须是对象')

    props = schema.get('properties') or {}
    required = schema.get('required') or []
    out = {}

    for key in required:
        if key not in args or args[key] is None:
            raise ToolError(f'缺少必填参数 {key}')

    for key, value in args.items():
        if value is None:
            continue
        sub = props.get(key)
        if sub is None:
            # 未声明的参数不静默丢弃，明确报错，避免模型乱传被当成成功
            allowed = ', '.join(props.keys()) or '（无）'
            raise ToolError(f'未知参数 {key}；可用参数：{allowed}')
        out[key] = _coerce(value, sub)

    for key, sub in props.items():
        if key not in out and 'default' in sub:
            out[key] = sub['default']

    for key, sub in props.items():
        if key not in out and sub.get('type') == 'array' and 'default' not in sub:
            # 数组型可选参数默认给空列表，省得工具里到处判 None
            if key not in required:
                out[key] = []

    return out


# --- 注册表 ---------------------------------------------------------------

class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> ToolSpec:
        if not spec.name or not spec.name.isidentifier():
            raise ValueError(f'工具名必须是合法标识符：{spec.name!r}')
        if spec.name in self._tools:
            raise ValueError(f'工具名重复：{spec.name}')
        if spec.permission not in (PERM_READ, PERM_WRITE, PERM_DANGER):
            raise ValueError(f'未知权限等级：{spec.permission}')
        self._tools[spec.name] = spec
        return spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def all(self) -> list[ToolSpec]:
        return [self._tools[n] for n in self.names()]

    def schemas(self, allow: set[str] | None = None,
                unattended: bool = False) -> list[dict]:
        """导出给模型的 tools 数组。

        allow 给定时只导出其中的工具；unattended=True 时剔除不允许无人值守的。
        """
        out = []
        for spec in self.all():
            if allow is not None and spec.name not in allow:
                continue
            if unattended and not spec.allow_unattended:
                continue
            out.append(spec.openai_schema())
        return out

    def invoke(self, name: str, args: dict, *, confirm: bool = False,
               unattended: bool = False) -> ToolResult:
        spec = self._tools.get(name)
        if spec is None:
            return ToolResult(name=name, status='error',
                              error=f'没有名为 {name} 的工具')

        if spec.permission == PERM_DANGER and not confirm:
            return ToolResult(name=name, status='needs_approval',
                              error=f'工具 {name} 属于危险操作，需要人工确认')
        if unattended and not spec.allow_unattended:
            return ToolResult(name=name, status='error',
                              error=f'工具 {name} 不允许在无人值守场景执行')

        started = time.time()
        try:
            kwargs = validate_args(spec.parameters, args or {})
            raw = spec.fn(**kwargs)
            elapsed = int((time.time() - started) * 1000)
            return _normalize_result(name, raw, elapsed)
        except ToolError as e:
            return ToolResult(name=name, status='error', error=str(e),
                              elapsed_ms=int((time.time() - started) * 1000))
        except Exception as e:  # 工具内部炸了，不拖垮整个 run
            detail = traceback.format_exc(limit=3)
            return ToolResult(
                name=name, status='error',
                error=f'{type(e).__name__}: {e}\n{detail}',
                elapsed_ms=int((time.time() - started) * 1000),
            )


def _normalize_result(name: str, raw, elapsed_ms: int) -> ToolResult:
    """工具返回值可以是 str / dict / ToolResult / (bool, str)。"""
    if isinstance(raw, ToolResult):
        raw.elapsed_ms = raw.elapsed_ms or elapsed_ms
        return raw
    if isinstance(raw, dict):
        ok = raw.get('ok', True)
        if ok:
            content = raw.get('content') or raw.get('text') or json.dumps(
                raw, ensure_ascii=False)
            return ToolResult(name=name, status='ok', content=content,
                              elapsed_ms=elapsed_ms, data=raw)
        return ToolResult(name=name, status='error',
                          error=str(raw.get('error') or raw.get('message') or '工具返回失败'),
                          elapsed_ms=elapsed_ms, data=raw)
    if isinstance(raw, tuple) and len(raw) == 2 and isinstance(raw[0], bool):
        ok, msg = raw
        return (ToolResult(name=name, status='ok', content=str(msg), elapsed_ms=elapsed_ms)
                if ok else
                ToolResult(name=name, status='error', error=str(msg), elapsed_ms=elapsed_ms))
    if raw is None:
        return ToolResult(name=name, status='ok', content='', elapsed_ms=elapsed_ms)
    return ToolResult(name=name, status='ok', content=str(raw), elapsed_ms=elapsed_ms)


registry = ToolRegistry()


def tool(name: str, description: str, parameters: dict | None = None,
         permission: str = PERM_READ, timeout: int = 120,
         allow_unattended: bool = True):
    """装饰器：把一个函数注册成工具。

    不传 parameters 时按函数签名自动生成一份最简 schema。
    """
    def deco(fn: Callable) -> Callable:
        params = parameters if parameters is not None else schema_from_signature(fn)
        spec = ToolSpec(name=name, description=description, parameters=params,
                        fn=fn, permission=permission, timeout=timeout,
                        allow_unattended=allow_unattended)
        registry.register(spec)
        return fn
    return deco


def _fmt_doc(doc: str | None) -> str:
    if not doc:
        return ''
    head = doc.strip().split('\n\n')[0]
    return head.replace('\n', ' ')[:200]


def schema_from_signature(fn: Callable) -> dict:
    """从函数签名生成最简 JSON Schema（只推断类型，不含语义描述）。"""
    sig = inspect.signature(fn)
    props, required = {}, []
    for pname, p in sig.parameters.items():
        if pname in ('self', 'ctx'):
            continue
        ann = p.annotation
        t = 'string'
        if ann in (int, 'int'):
            t = 'integer'
        elif ann in (float, 'float'):
            t = 'number'
        elif ann in (bool, 'bool'):
            t = 'boolean'
        elif ann in (list, 'list'):
            t = 'array'
        elif ann in (dict, 'dict'):
            t = 'object'
        sub = {'type': t, 'description': _fmt_doc(pname) or pname}
        if p.default is not inspect.Parameter.empty:
            sub['default'] = p.default
        else:
            required.append(pname)
        props[pname] = sub
    schema = {'type': 'object', 'properties': props}
    if required:
        schema['required'] = required
    return schema


def load_builtin_tools() -> list[str]:
    """导入内置工具模块，触发装饰器注册。返回注册到的名字列表。"""
    before = set(registry.names())
    from kb_core.tools import (  # noqa: F401  这些模块靠 import 副作用注册
        doc_check,
        doc_image,
        doc_read,
        doc_render,
        doc_revise,
        doc_rules,
        doc_skill,
        doc_template,
        doc_write,
        kb_conv_search,
        kb_ingest,
        kb_search,
        long_doc,
        pdf_write,
        ppt_write,
        profile,
        std_check,
        xlsx_write,
    )
    return sorted(set(registry.names()) - before)
