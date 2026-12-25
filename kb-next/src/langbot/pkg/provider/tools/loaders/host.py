"""知识中枢 Host 工具源（第 5 步）。

把 ``kb_core.tools.registry`` 里注册的 26 个内置工具（附录 A）暴露为 LangBot
Host 工具源 ``host``，由 ``ToolManager`` 直接同进程调用：

- 不经过 MCP、插件运行时、8765/8766 或任何网络自调用；
- 名称、描述与参数 schema 原样取自 ``registry``，不做二次改写；
- 工具在**有界线程池**里同步执行（默认 4 个线程，``KB_TOOL_WORKERS`` 可调），
  事件循环不被长任务阻塞；
- 工具线程里用 ``registry.set_progress_sink`` 接收进度，转发给
  ``query.variables['_host_tool_progress']`` 与 ``ap.product_tool_progress``；
- 成功返回 ``ToolResult.content``；失败统一返回 ``ERROR: {error or status}``；
- 文件类工具成功后，把返回内容中真实存在、位于 ``KB_OUTPUT_DIR``、且
  mtime 不早于本次调用开始的文件登记到 ``ProductFileService``，并把
  ``{'path', 'name', 'artifact_id', 'id', 'file'}`` 追加到
  ``query.variables['_host_tool_files']``。登记失败只记日志，不改变工具结果。
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import copy
import inspect
import os
import re
import time
import typing

import langbot_plugin.api.entities.builtin.resource.tool as resource_tool
from langbot_plugin.api.entities.events import pipeline_query

from kb_core import config as kb_config
from kb_core import skills as kb_skills
from kb_core.tools import registry as registry_module

from .. import loader

# 返回内容中可能带出产物的文件类工具（附录 A 中的写工具）。
# 是否真的登记仍由「真实存在 + 在 KB_OUTPUT_DIR 内 + mtime 不早于调用开始」判定。
OUTPUT_FILE_TOOLS = frozenset(
    {
        'doc_write',
        'doc_revise',
        'doc_long_write',
        'doc_from_template',
        'doc_render',
        'doc_add_image',
        'diagram_make',
        'pdf_write',
        'ppt_write',
        'xlsx_write',
    }
)

HOST_TOOL_PROGRESS_KEY = '_host_tool_progress'
HOST_TOOL_FILES_KEY = '_host_tool_files'
SKILL_CATALOG_KEY = '_product_skill_catalog'

DEFAULT_WORKERS = 4
WORKERS_ENV = 'KB_TOOL_WORKERS'

# 输出根前缀锚点的硬分隔符：引号、尖括号、竖线、反引号、制表符和换行；
# 空格不截断，文件名本身允许带空格（由输出根前缀锚点处理）。
_ANCHOR_DELIMS = '"\'<>|`\n\r\t'
# 兜底扫描：以 / 开头的绝对路径片段（遇到空白即截断）。
_PATH_TOKEN_RE = re.compile(r'/[^\s"\'<>|`\n\r\t]+')
# 句子标点/引号/括号可能粘在路径末尾；先试原样，再逐字剥掉这些尾部字符。
_TRAILING_CHARS = '`\'".,;:!?)]}，。；：！？、）】》」』'


def _iter_strings(value: typing.Any) -> typing.Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _iter_strings(item)
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            yield from _iter_strings(item)


def _output_root() -> str:
    return os.path.realpath(kb_config.KB_OUTPUT_ROOT)


_MTIME_TOLERANCE_SECONDS = 0.05


def _as_output_file(candidate: str, root: str, started_at: float) -> str | None:
    """校验候选路径：绝对路径、真实存在、位于输出根内、mtime 不早于调用开始。

    文件系统 mtime 可能只有粗粒度时钟，紧贴调用开始写入的产物其 mtime
    会比 ``started_at`` 早几毫秒；留出 50ms 容差，避免偶发漏登记。
    """
    if not candidate or not os.path.isabs(candidate):
        return None
    try:
        real = os.path.realpath(candidate)
        if real == root or not real.startswith(root + os.sep):
            return None
        if not os.path.isfile(real):
            return None
        if os.stat(real).st_mtime < started_at - _MTIME_TOLERANCE_SECONDS:
            return None
    except OSError:
        return None
    return real


def extract_output_files(
    tool_name: str,
    content: str,
    started_at: float,
    *,
    data: typing.Any = None,
    root: str | None = None,
) -> list[str]:
    """从文件类工具的成功返回中提取应登记的产物路径（去重、保持出现顺序）。"""
    if tool_name not in OUTPUT_FILE_TOOLS:
        return []
    root = os.path.realpath(root) if root else _output_root()
    texts: list[str] = []
    if isinstance(content, str):
        texts.append(content)
    if data is not None:
        texts.extend(_iter_strings(data))

    prefixes = sorted(
        {
            os.path.normpath(prefix)
            for prefix in (kb_config.KB_OUTPUT_ROOT, root)
            if isinstance(prefix, str) and os.path.isabs(prefix)
        }
    )
    found: list[str] = []
    seen: set[str] = set()
    for text in texts:
        # 输出根前缀锚点：文件名可以带空格/中文标点，取到下一个硬分隔符为止。
        spans: list[tuple[int, str]] = []
        for prefix in prefixes:
            start = 0
            while True:
                index = text.find(prefix + os.sep, start)
                if index < 0:
                    break
                end = len(text)
                for delim in _ANCHOR_DELIMS:
                    pos = text.find(delim, index)
                    if 0 <= pos < end:
                        end = pos
                spans.append((index, text[index:end]))
                start = index + len(prefix)
        # 兜底：内容里以 / 开头的绝对路径片段。
        for match in _PATH_TOKEN_RE.finditer(text):
            spans.append((match.start(), match.group(0)))
        for _, raw in sorted(spans, key=lambda item: item[0]):
            trimmed = raw.rstrip(' \t')
            while True:
                real = _as_output_file(trimmed, root, started_at)
                if real is not None:
                    if real not in seen:
                        seen.add(real)
                        found.append(real)
                    break
                if not trimmed or trimmed[-1] not in _TRAILING_CHARS:
                    break
                trimmed = trimmed[:-1].rstrip(' \t')
    return found


class HostToolLoader(loader.ToolLoader):
    """把 ``kb_core`` 内置工具与产品技能安装工具暴露为 Host 工具源。"""

    name = 'host'

    def __init__(self, ap):
        super().__init__(ap)
        self._loaded = False
        self._executor: concurrent.futures.ThreadPoolExecutor | None = None
        self._workers = self._resolve_workers()

    @staticmethod
    def _resolve_workers() -> int:
        raw = os.environ.get(WORKERS_ENV, '').strip()
        if raw:
            try:
                value = int(raw)
            except ValueError:
                value = 0
            if value > 0:
                return value
        return DEFAULT_WORKERS

    def _log(self, level: str, message: str) -> None:
        logger = getattr(self.ap, 'logger', None)
        emit = getattr(logger, level, None)
        if callable(emit):
            try:
                emit(message)
            except Exception:
                pass

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        registry_module.load_builtin_tools()
        self._loaded = True

    def _ensure_executor(self) -> concurrent.futures.ThreadPoolExecutor:
        if self._executor is None:
            self._executor = concurrent.futures.ThreadPoolExecutor(
                max_workers=self._workers,
                thread_name_prefix='kb-host-tool',
            )
        return self._executor

    @staticmethod
    def _llm_tool(spec: registry_module.ToolSpec) -> resource_tool.LLMTool:
        return resource_tool.LLMTool(
            name=spec.name,
            human_desc=spec.description,
            description=spec.description,
            parameters=copy.deepcopy(spec.parameters),
            func=lambda parameters: {},
        )

    @staticmethod
    def _product_llm_tools() -> list[resource_tool.LLMTool]:
        try:
            from ....product import skill_tools
        except Exception:  # noqa: BLE001 - 产品模块未就绪时不阻断基础 Host 工具
            return []
        return [
            resource_tool.LLMTool(
                name=item['name'],
                human_desc=item['description'],
                description=item['description'],
                parameters=copy.deepcopy(item['parameters']),
                func=lambda parameters: {},
            )
            for item in skill_tools.definitions()
        ]

    async def initialize(self):
        self._ensure_loaded()
        self._ensure_executor()

    async def get_tools(self, bound_plugins: list[str] | None = None) -> list[resource_tool.LLMTool]:
        del bound_plugins
        self._ensure_loaded()
        return [
            *[self._llm_tool(spec) for spec in registry_module.registry.all()],
            *self._product_llm_tools(),
        ]

    async def get_tool(self, name: str) -> resource_tool.LLMTool | None:
        self._ensure_loaded()
        spec = registry_module.registry.get(name) if isinstance(name, str) else None
        if spec is not None:
            return self._llm_tool(spec)
        return next(
            (tool for tool in self._product_llm_tools() if tool.name == name),
            None,
        )

    async def has_tool(self, name: str) -> bool:
        self._ensure_loaded()
        if not isinstance(name, str):
            return False
        if registry_module.registry.get(name) is not None:
            return True
        try:
            from ....product import skill_tools
        except Exception:  # noqa: BLE001
            return False
        return skill_tools.has_tool(name)

    def _schedule_awaitable(self, awaitable: typing.Any, loop: asyncio.AbstractEventLoop | None) -> None:
        if loop is not None and loop.is_running():
            async def runner() -> None:
                try:
                    await awaitable
                except Exception as e:  # noqa: BLE001 回调失败不得影响工具
                    self._log('warning', f'Host tool progress callback failed: {e}')

            try:
                asyncio.run_coroutine_threadsafe(runner(), loop)
                return
            except Exception as e:  # noqa: BLE001
                self._log('warning', f'Host tool progress callback could not be scheduled: {e}')
        close = getattr(awaitable, 'close', None)
        if callable(close):
            close()

    def _progress_sink(self, query: pipeline_query.Query, loop: asyncio.AbstractEventLoop | None):
        """构造转发给 query.variables 与 ap.product_tool_progress 的进度回调。"""
        callbacks: list[typing.Callable[[str], typing.Any]] = []
        variables = getattr(query, 'variables', None)
        if isinstance(variables, dict):
            query_callback = variables.get(HOST_TOOL_PROGRESS_KEY)
            if callable(query_callback):
                callbacks.append(query_callback)
        product_callback = getattr(self.ap, 'product_tool_progress', None)
        if callable(product_callback):
            callbacks.append(product_callback)

        def sink(message: str) -> None:
            text = str(message)
            for callback in callbacks:
                try:
                    result = callback(text)
                    if inspect.isawaitable(result):
                        self._schedule_awaitable(result, loop)
                except Exception as e:  # noqa: BLE001 回调异常不影响工具
                    self._log('warning', f'Host tool progress callback failed: {e}')

        return sink

    def _file_service(self) -> typing.Any:
        service = getattr(self.ap, 'product_files', None)
        if service is not None:
            return service
        from langbot.pkg.product.files import ProductFileService

        service = ProductFileService.from_env()
        try:
            setattr(self.ap, 'product_files', service)
        except Exception as e:  # noqa: BLE001
            self._log('warning', f'Host tool could not cache product_files on app: {e}')
        return service

    @staticmethod
    def _conversation_id(query: pipeline_query.Query) -> str | None:
        variables = getattr(query, 'variables', None)
        if isinstance(variables, dict):
            value = variables.get('conversation_id')
            if isinstance(value, str) and value.strip():
                return value
        value = getattr(query, 'conversation_id', None)
        if isinstance(value, str) and value.strip():
            return value
        return None

    def _register_output_files(
        self,
        tool_name: str,
        result: registry_module.ToolResult,
        query: pipeline_query.Query,
        started_at: float,
    ) -> None:
        try:
            paths = extract_output_files(
                tool_name,
                result.content,
                started_at,
                data=result.data,
            )
        except Exception as e:  # noqa: BLE001 提取失败不得改变工具结果
            self._log('warning', f'Host tool {tool_name} output extraction failed: {e}')
            return
        if not paths:
            return
        try:
            service = self._file_service()
        except Exception as e:  # noqa: BLE001
            self._log('warning', f'Host tool {tool_name} product file service unavailable: {e}')
            return

        conversation_id = self._conversation_id(query)
        variables = getattr(query, 'variables', None)
        records = variables.get(HOST_TOOL_FILES_KEY) if isinstance(variables, dict) else None
        if not isinstance(records, list):
            records = []
        registered = False
        for path in paths:
            try:
                ref = service.put_path(
                    path, conversation_id=conversation_id, role='output', persist=True
                )
            except Exception as e:  # noqa: BLE001 登记失败只记日志，不改变工具结果
                self._log('warning', f'Host tool {tool_name} failed to register {path}: {e}')
                continue
            entry = dict(ref) if isinstance(ref, dict) else {}
            entry.update(
                {
                    'path': path,
                    'name': ref.get('name') if isinstance(ref, dict) else None,
                    'artifact_id': ref.get('artifact_id') if isinstance(ref, dict) else None,
                    'id': ref.get('id') if isinstance(ref, dict) else None,
                    'file': ref,
                }
            )
            records.append(entry)
            registered = True

        if registered:
            if not isinstance(getattr(query, 'variables', None), dict):
                query.variables = {}
            query.variables[HOST_TOOL_FILES_KEY] = records

    def _run_tool(
        self,
        name: str,
        parameters: dict,
        query: pipeline_query.Query,
        loop: asyncio.AbstractEventLoop | None,
        started_at: float,
    ) -> registry_module.ToolResult:
        """在线程池线程里同步执行：设置进度出口 → registry.invoke → 文件登记。"""
        registry_module.set_progress_sink(self._progress_sink(query, loop))
        variables = getattr(query, 'variables', None)
        catalog = variables.get(SKILL_CATALOG_KEY) if isinstance(variables, dict) else None
        if not isinstance(catalog, dict):
            product_skills = getattr(self.ap, 'product_skills', None)
            cached = getattr(product_skills, 'cached_catalog', None)
            if callable(cached):
                value = cached()
                if isinstance(value, dict):
                    catalog = value
        try:
            with kb_skills.using_catalog(catalog if isinstance(catalog, dict) else None):
                result = registry_module.registry.invoke(name, parameters)
            if result.status == 'ok':
                self._register_output_files(name, result, query, started_at)
            return result
        finally:
            registry_module.set_progress_sink(None)

    async def invoke_tool(self, name: str, parameters: dict, query: pipeline_query.Query) -> typing.Any:
        self._ensure_loaded()
        try:
            from ....product import skill_tools
        except Exception:  # noqa: BLE001
            skill_tools = None
        if skill_tools is not None and skill_tools.has_tool(name):
            return await skill_tools.invoke(self.ap, name, parameters)
        executor = self._ensure_executor()
        loop = asyncio.get_running_loop()
        started_at = time.time()
        try:
            result = await loop.run_in_executor(
                executor,
                self._run_tool,
                name,
                parameters,
                query,
                loop,
                started_at,
            )
        except Exception as e:  # noqa: BLE001 兜底：registry 未捕获的异常也按失败口径返回
            self._log('warning', f'Host tool {name} failed unexpectedly: {e}')
            return f'ERROR: {type(e).__name__}: {e}'
        if result.status == 'ok':
            return result.content
        return f'ERROR: {result.error or result.status}'

    async def shutdown(self):
        executor = self._executor
        self._executor = None
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=False)
