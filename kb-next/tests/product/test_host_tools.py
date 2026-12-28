from __future__ import annotations

import asyncio
import os
import sys
import threading
import time
import types
import uuid
from types import SimpleNamespace

import pytest

from kb_core import config as kb_config
from kb_core.tools.registry import ToolResult, registry
from langbot.pkg.api.context import ExecutionContext
from langbot.pkg.provider.tools.errors import ToolNotFoundError
from langbot.pkg.provider.tools.loaders.host import (
    HOST_TOOL_FILES_KEY,
    HOST_TOOL_PROGRESS_KEY,
    OUTPUT_FILE_TOOLS,
    HostToolLoader,
    extract_output_files,
)
from langbot.pkg.provider.tools.toolmgr import (
    TOOL_SOURCE_REFS_QUERY_KEY,
    ToolManager,
)

EXPECTED_TOOLS = {
    'diagram_make',
    'doc_add_image',
    'doc_check',
    'doc_from_template',
    'doc_long_write',
    'doc_read',
    'doc_render',
    'doc_revise',
    'doc_rules',
    'doc_template_list',
    'doc_template_outline',
    'doc_write',
    'kb_conv_search',
    'kb_ingest',
    'kb_list_folders',
    'kb_search',
    'kb_stats',
    'pdf_write',
    'ppt_write',
    'profile_get',
    'profile_set',
    'skill_list',
    'skill_load',
    'skill_read_file',
    'skill_install_url',
    'skill_search_candidates',
    'std_check',
    'web_search',
    'xlsx_write',
}


class _Logger:
    def __init__(self) -> None:
        self.records: list[tuple[str, str]] = []

    def _record(self, level: str, message: str) -> None:
        self.records.append((level, str(message)))

    def info(self, message: str) -> None:
        self._record('info', message)

    def warning(self, message: str) -> None:
        self._record('warning', message)

    def error(self, message: str) -> None:
        self._record('error', message)

    def debug(self, message: str) -> None:
        self._record('debug', message)


def _app(**extra) -> SimpleNamespace:
    return SimpleNamespace(logger=_Logger(), **extra)


def _context() -> ExecutionContext:
    return ExecutionContext(
        instance_uuid='instance-1',
        workspace_uuid='workspace-1',
        placement_generation=1,
    )


def _query(variables: dict | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        variables={} if variables is None else variables,
        _execution_context=_context(),
        bot_uuid=None,
        pipeline_uuid=None,
        query_uuid='query-1',
        pipeline_config={},
    )


class _FakeFileService:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[dict] = []
        self.fail = fail

    def put_path(self, path, *, conversation_id=None, role='output', mime_type=None, persist=False):
        self.calls.append(
            {
                'path': str(path),
                'conversation_id': conversation_id,
                'role': role,
                'mime_type': mime_type,
                'persist': persist,
            }
        )
        if self.fail:
            raise RuntimeError('登记服务不可用')
        file_id = f'art_{uuid.uuid4().hex[:8]}'
        return {
            'id': file_id,
            'artifact_id': file_id,
            'name': os.path.basename(str(path)),
            'path': str(path),
            'size': os.path.getsize(path),
            'sha256': '0' * 64,
            'mime_type': 'application/octet-stream',
            'role': role,
            'conversation_id': conversation_id,
            'created_at': '2026-12-19T00:00:00.000Z',
        }


def _write_output_file(name: str, *, mtime: float | None = None) -> str:
    root = kb_config.KB_OUTPUT_ROOT
    os.makedirs(root, exist_ok=True)
    path = os.path.join(root, name)
    with open(path, 'w', encoding='utf-8') as f:
        f.write('x')
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    # 产物登记服务保存规范化后的绝对路径；macOS 的 /var 是 /private/var 的
    # 符号链接，测试也按同一路径口径比较，不能把平台别名算成回归。
    return os.path.realpath(path)


async def _loader(app: SimpleNamespace) -> HostToolLoader:
    loader = HostToolLoader(app)
    await loader.initialize()
    return loader


@pytest.mark.asyncio
async def test_host_loader_lists_all_host_tools_with_schema():
    loader = await _loader(_app())
    try:
        tools = await loader.get_tools()
        assert sorted(tool.name for tool in tools) == sorted(EXPECTED_TOOLS)
        product_tools = {'skill_install_url', 'skill_search_candidates'}
        assert set(registry.names()) >= (EXPECTED_TOOLS - product_tools)
        for tool in tools:
            spec = registry.get(tool.name)
            if spec is None:
                assert tool.name in product_tools
                if tool.name == 'skill_install_url':
                    assert 'url' in tool.parameters['properties']
                else:
                    assert 'query' in tool.parameters['properties']
                continue
            assert tool.name == spec.name
            assert tool.description == spec.description
            assert tool.parameters == spec.parameters
            # 返回的是副本，模型侧改动不会污染注册表
            assert tool.parameters is not spec.parameters
            assert await loader.has_tool(tool.name)
        assert not await loader.has_tool('not_a_tool')
        assert await loader.get_tool('kb_search') is not None
        assert await loader.get_tool('not_a_tool') is None
    finally:
        await loader.shutdown()


@pytest.mark.asyncio
async def test_host_loader_error_wording_matches_registry():
    loader = await _loader(_app())
    query = _query()
    try:
        unknown = await loader.invoke_tool('not_a_tool', {}, query)
        assert unknown == 'ERROR: 没有名为 not_a_tool 的工具'

        missing_required = await loader.invoke_tool('doc_write', {'title': '只有标题'}, query)
        assert missing_required.startswith('ERROR: 缺少必填参数 sections')

        unknown_arg = await loader.invoke_tool('profile_get', {'unexpected': 1}, query)
        assert unknown_arg.startswith('ERROR: 未知参数 unexpected')

        type_error = await loader.invoke_tool('doc_template_outline', {'name': ['不是字符串']}, query)
        assert type_error.startswith('ERROR: 期望字符串')

        tool_error = await loader.invoke_tool('profile_set', {}, query)
        assert tool_error.startswith('ERROR: 没有要记的内容')

        empty_outline = await loader.invoke_tool('doc_template_outline', {'name': '不存在的模板'}, query)
        assert empty_outline.startswith('ERROR: 没有找到模板')
    finally:
        await loader.shutdown()


@pytest.mark.asyncio
async def test_host_loader_invokes_representative_tools_for_real():
    app = _app()
    files = _FakeFileService()
    app.product_files = files
    loader = await _loader(app)
    query = _query({'conversation_id': 'conv-real'})
    try:
        # 只读取/空资产的 Skill 与模板工具如实返回，不伪装成功内容
        skill_list = await loader.invoke_tool('skill_list', {}, query)
        assert not skill_list.startswith('ERROR')
        template_list = await loader.invoke_tool('doc_template_list', {}, query)
        assert not template_list.startswith('ERROR')

        profile = await loader.invoke_tool('profile_get', {}, query)
        assert not profile.startswith('ERROR')
        assert 'profile' in profile

        filename = f'host-tool-real-{uuid.uuid4().hex[:8]}'
        written = await loader.invoke_tool(
            'doc_write',
            {
                'title': 'Host 工具真实调用验证',
                'sections': [{'heading': '第一章 概述', 'paragraphs': ['这是测试正文。']}],
                'filename': filename,
            },
            query,
        )
        assert written.startswith('已生成 Word 文档：')
        assert not written.startswith('ERROR')
        generated = [call['path'] for call in files.calls if call['path'].endswith('.docx')]
        assert len(generated) == 1
        assert os.path.basename(generated[0]).startswith(filename)
        assert os.path.isfile(generated[0])
        assert os.path.realpath(generated[0]).startswith(os.path.realpath(kb_config.KB_OUTPUT_ROOT) + os.sep)
        assert files.calls[0]['conversation_id'] == 'conv-real'
        assert files.calls[0]['role'] == 'output'
    finally:
        await loader.shutdown()


@pytest.mark.asyncio
async def test_host_tool_progress_reaches_query_and_product_callbacks(monkeypatch):
    app = _app()
    product_messages: list[str] = []
    app.product_tool_progress = lambda message: product_messages.append(message)
    loader = await _loader(app)
    loop_thread = threading.get_ident()
    callback_threads: list[int] = []
    query_messages: list[str] = []

    def query_callback(message: str) -> None:
        callback_threads.append(threading.get_ident())
        query_messages.append(message)
        if message == '第 2 步':
            raise RuntimeError('查询进度回调失败')

    def fake_invoke(name, parameters, **kwargs):
        from kb_core.tools.registry import progress

        progress('第 1 步')
        progress('第 2 步')
        return ToolResult(name=name, status='ok', content='done')

    monkeypatch.setattr(registry, 'invoke', fake_invoke)
    query = _query({HOST_TOOL_PROGRESS_KEY: query_callback})
    try:
        result = await loader.invoke_tool('profile_get', {}, query)
    finally:
        await loader.shutdown()
    assert result == 'done'
    assert query_messages == ['第 1 步', '第 2 步']
    assert product_messages == ['第 1 步', '第 2 步']
    assert callback_threads and all(tid != loop_thread for tid in callback_threads)


@pytest.mark.asyncio
async def test_host_tool_file_registration_filters_and_appends_mapping(monkeypatch):
    assert {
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
    } <= OUTPUT_FILE_TOOLS
    app = _app()
    files = _FakeFileService()
    app.product_files = files
    loader = await _loader(app)
    try:
        # 新文件（mtime 在调用开始之后）
        new_path = _write_output_file(f'new-{uuid.uuid4().hex[:8]}.pdf', mtime=time.time() + 5)
        old_path = _write_output_file(f'old-{uuid.uuid4().hex[:8]}.pdf', mtime=time.time() - 100)
        outside = os.path.join(os.environ['KB_ROOT'], f'outside-{uuid.uuid4().hex[:8]}.pdf')
        with open(outside, 'w', encoding='utf-8') as f:
            f.write('x')
        os.utime(outside, (time.time() + 5, time.time() + 5))

        def fake_invoke(name, parameters, **kwargs):
            return ToolResult(
                name='pdf_write',
                status='ok',
                content=f'已生成 PDF：{new_path}。\n旧稿：{old_path}\n外部：{outside}',
            )

        monkeypatch.setattr(registry, 'invoke', fake_invoke)
        query = _query({'conversation_id': 'conv-files'})
        result = await loader.invoke_tool('pdf_write', {'title': 'x'}, query)
        assert result.startswith('已生成 PDF：')
        assert [call['path'] for call in files.calls] == [new_path]
        assert files.calls[0]['role'] == 'output'
        assert files.calls[0]['conversation_id'] == 'conv-files'
        records = query.variables[HOST_TOOL_FILES_KEY]
        assert len(records) == 1
        assert records[0]['path'] == new_path
        assert records[0]['artifact_id'] == records[0]['file']['artifact_id']
        assert records[0]['name'] == os.path.basename(new_path)

        # 非文件类工具即使返回内容里带路径也不登记
        files.calls.clear()
        monkeypatch.setattr(
            registry,
            'invoke',
            lambda name, parameters, **kwargs: ToolResult(
                name=name, status='ok', content=f'参考文件：{new_path}'
            ),
        )
        other_query = _query()
        await loader.invoke_tool('profile_get', {}, other_query)
        assert files.calls == []
        assert HOST_TOOL_FILES_KEY not in other_query.variables
    finally:
        await loader.shutdown()


@pytest.mark.asyncio
async def test_host_tool_registration_failure_does_not_change_result():
    app = _app()
    files = _FakeFileService(fail=True)
    app.product_files = files
    loader = await _loader(app)
    query = _query({'conversation_id': 'conv-fail'})
    try:
        result = await loader.invoke_tool(
            'doc_write',
            {
                'title': '登记失败不影响结果',
                'sections': [{'heading': '第一章', 'paragraphs': ['正文']}],
                'filename': f'fail-{uuid.uuid4().hex[:8]}',
            },
            query,
        )
    finally:
        await loader.shutdown()
    assert result.startswith('已生成 Word 文档：')
    assert files.calls, 'doc_write 应该在交付目录生成文件并尝试登记'
    assert HOST_TOOL_FILES_KEY not in query.variables
    assert any('failed to register' in message for _, message in app.logger.records)


@pytest.mark.asyncio
async def test_host_tool_lazily_creates_and_caches_product_file_service(tmp_path, monkeypatch):
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path))
    app = _app()
    loader = await _loader(app)
    query = _query({'conversation_id': 'conv-lazy'})
    try:
        result = await loader.invoke_tool(
            'doc_write',
            {
                'title': '懒创建文件登记服务',
                'sections': [{'heading': '第一章', 'paragraphs': ['正文']}],
                'filename': f'lazy-{uuid.uuid4().hex[:8]}',
            },
            query,
        )
    finally:
        await loader.shutdown()
    assert result.startswith('已生成 Word 文档：')
    from langbot.pkg.product.files import ProductFileService

    service = app.product_files
    assert isinstance(service, ProductFileService)
    assert str(service.root.resolve()).startswith(str(tmp_path.resolve()))
    records = query.variables[HOST_TOOL_FILES_KEY]
    assert len(records) == 1
    assert service.get(records[0]['id']) is not None


def test_extract_output_files_handles_trailing_punctuation_and_filename_parens():
    name = f'关于（试行）{uuid.uuid4().hex[:6]}.docx'
    path = _write_output_file(name, mtime=time.time() + 5)
    found = extract_output_files('doc_render', f'产物：{path}。', time.time())
    assert found == [os.path.realpath(path)]

    spaced_name = f'2026 年 工作计划 {uuid.uuid4().hex[:6]}.docx'
    spaced_path = _write_output_file(spaced_name, mtime=time.time() + 5)
    found = extract_output_files('doc_write', f'已生成 Word 文档：{spaced_path}\n标题：测试', time.time())
    assert found == [os.path.realpath(spaced_path)]


def test_extract_output_files_tolerates_coarse_mtime_clock():
    started_at = time.time()
    # 某些文件系统 mtime 粒度较粗，紧贴调用开始写入的产物可能早于 started_at 数毫秒
    path = _write_output_file(f'coarse-{uuid.uuid4().hex[:6]}.docx', mtime=started_at - 0.01)
    found = extract_output_files('doc_render', f'产物：{path}。', started_at)
    assert found == [os.path.realpath(path)]

    # 明显早于调用开始的文件仍视为旧文件，不登记
    old = _write_output_file(f'old-coarse-{uuid.uuid4().hex[:6]}.docx', mtime=started_at - 1)
    found = extract_output_files('doc_render', f'产物：{old}。', started_at)
    assert found == []


@pytest.mark.asyncio
async def test_host_tool_worker_pool_is_bounded_and_shutdown(monkeypatch):
    monkeypatch.setenv('KB_TOOL_WORKERS', '2')
    app = _app()
    loader = HostToolLoader(app)
    await loader.initialize()
    executor = loader._executor
    assert executor is not None and executor._max_workers == 2

    active = 0
    peak = 0
    lock = threading.Lock()

    def fake_invoke(name, parameters, **kwargs):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.08)
        with lock:
            active -= 1
        return ToolResult(name=name, status='ok', content='ok')

    monkeypatch.setattr(registry, 'invoke', fake_invoke)
    query = _query()
    results = await asyncio.gather(*(loader.invoke_tool('profile_get', {}, query) for _ in range(4)))
    assert results == ['ok'] * 4
    assert peak == 2

    await loader.shutdown()
    assert loader._executor is None
    assert executor._shutdown is True

    monkeypatch.delenv('KB_TOOL_WORKERS')
    default_loader = HostToolLoader(_app())
    await default_loader.initialize()
    try:
        assert default_loader._executor._max_workers == 4
    finally:
        await default_loader.shutdown()


class _AnyStubLoader:
    """最小 loader 替身：按名称匹配已给工具，其他入口返回空。"""

    def __init__(self, tools=(), catalog=()) -> None:
        self._tools = list(tools)
        self._catalog = list(catalog)
        self.shutdown_called = False

    @staticmethod
    def _match(items, args, kwargs):
        for candidate in list(args) + list(kwargs.values()):
            if not isinstance(candidate, str):
                continue
            for item in items:
                name = item.name if hasattr(item, 'name') else item.get('name')
                if name == candidate:
                    return item
        return None

    async def get_tools(self, *args, **kwargs):
        return list(self._tools)

    async def get_tool_catalog(self, *args, **kwargs):
        return list(self._catalog)

    async def get_tool(self, *args, **kwargs):
        return self._match(self._tools, args, kwargs)

    async def has_tool(self, *args, **kwargs):
        return self._match(self._tools, args, kwargs) is not None

    async def invoke_tool(self, *args, **kwargs):
        return 'STUB'

    async def shutdown(self):
        self.shutdown_called = True


def _llm_tool(name: str):
    from langbot_plugin.api.entities.builtin.resource.tool import LLMTool

    return LLMTool(
        name=name,
        human_desc=name,
        description=name,
        parameters={},
        func=lambda parameters: {},
    )


async def _manager(app: SimpleNamespace) -> tuple[ToolManager, HostToolLoader, dict[str, _AnyStubLoader]]:
    manager = ToolManager(app)
    host = await _loader(app)
    manager.host_tool_loader = host
    stubs = {
        'native': _AnyStubLoader([_llm_tool('native_echo')]),
        'plugin': _AnyStubLoader(
            [_llm_tool('plugin_echo')],
            [
                {
                    'name': 'plugin_echo',
                    'description': 'p',
                    'human_desc': 'p',
                    'parameters': {},
                    'source': 'plugin',
                    'source_name': 'Plugin X',
                    'source_id': 'p',
                }
            ],
        ),
        'skill': _AnyStubLoader([_llm_tool('skill_echo')]),
        'mcp': _AnyStubLoader([]),
        'platform': _AnyStubLoader(
            [_llm_tool('platform_echo')],
            [
                {
                    'name': 'platform_echo',
                    'description': 'pl',
                    'human_desc': 'pl',
                    'parameters': {},
                    'source': 'platform',
                    'source_name': 'LangBot platform events',
                }
            ],
        ),
    }
    manager.native_tool_loader = stubs['native']
    manager.plugin_tool_loader = stubs['plugin']
    manager.skill_tool_loader = stubs['skill']
    manager.platform_tool_loader = stubs['platform']
    manager.mcp_tool_loader = stubs['mcp']
    return manager, host, stubs


@pytest.mark.asyncio
async def test_tool_manager_exposes_and_routes_host_source(monkeypatch):
    # 该测试只验证 ToolManager 的 host 源接入；活动通知模块会连带导入本步
    # 尚未安装的 LangBot 持久化依赖（sqlalchemy），用一个返回「未开启」的
    # 替身隔开，不改变 ToolManager 的调用路径。
    activity_module = types.ModuleType('langbot.pkg.pipeline.activity')
    activity_module.activity_enabled = lambda *args, **kwargs: False

    async def _notify_activity(*args, **kwargs):
        return None

    activity_module.notify_activity = _notify_activity
    monkeypatch.setitem(sys.modules, 'langbot.pkg.pipeline.activity', activity_module)

    app = _app()
    files = _FakeFileService()
    app.product_files = files
    manager, host, stubs = await _manager(app)
    context = _context()
    try:
        all_tools = await manager.get_all_tools(context, include_skill_authoring=True)
        names = {tool.name for tool in all_tools}
        assert EXPECTED_TOOLS <= names
        # 既有来源的工具和行为保持不变
        assert {'native_echo', 'plugin_echo', 'skill_echo', 'platform_echo'} <= names

        catalog = await manager.get_tool_catalog(context, include_skill_authoring=True)
        by_name = {item['name']: item for item in catalog}
        assert EXPECTED_TOOLS <= set(by_name)
        for name in EXPECTED_TOOLS:
            assert by_name[name]['source'] == 'host'
            assert by_name[name]['source_name'] == '知识中枢'
            spec = registry.get(name)
            if spec is not None:
                assert by_name[name]['parameters'] == spec.parameters
            else:
                if name == 'skill_install_url':
                    assert 'url' in by_name[name]['parameters']['properties']
                else:
                    assert 'query' in by_name[name]['parameters']['properties']
        assert by_name['plugin_echo']['source'] == 'plugin'
        assert by_name['platform_echo']['source'] == 'platform'

        tool = await manager.get_tool_by_name(context, 'kb_search')
        assert tool is not None and tool.name == 'kb_search'
        assert await manager.get_tool_by_name(context, 'native_echo') is not None
        assert await manager.get_tool_by_name(context, 'not_a_tool') is None

        hosted = await manager.get_tool_by_source(context, 'kb_search', {'source': 'host', 'source_id': None})
        assert hosted is not None and hosted.name == 'kb_search'
        native = await manager.get_tool_by_source(context, 'native_echo', {'source': 'builtin', 'source_id': None})
        assert native is not None
        assert await manager.get_tool_by_source(context, 'not_a_tool', {'source': 'host', 'source_id': None}) is None

        description, parameters = await manager.get_tool_schema(context, 'kb_search')
        assert description == registry.get('kb_search').description
        assert parameters == registry.get('kb_search').parameters
        detail = await manager.get_tool_detail(context, 'kb_search')
        assert detail['name'] == 'kb_search'

        # source_ref 分支：按授权来源直接落到 host 工具
        source_query = _query({'conversation_id': 'conv-route'})
        ToolManager.bind_query_tool_sources(source_query, catalog)
        assert source_query.variables[TOOL_SOURCE_REFS_QUERY_KEY]['profile_get'] == {
            'source': 'host',
            'source_id': None,
        }
        profile = await manager.execute_func_call('profile_get', {}, source_query)
        assert not profile.startswith('ERROR')
        assert 'profile' in profile
        bad_args = await manager.execute_func_call('profile_get', {'unexpected': 1}, source_query)
        assert bad_args.startswith('ERROR: 未知参数')

        written = await manager.execute_func_call(
            'doc_write',
            {
                'title': '经 ToolManager 路由生成',
                'sections': [{'heading': '第一章', 'paragraphs': ['正文']}],
                'filename': f'route-{uuid.uuid4().hex[:8]}',
            },
            source_query,
        )
        assert written.startswith('已生成 Word 文档：')
        assert source_query.variables[HOST_TOOL_FILES_KEY]
        assert any(call['conversation_id'] == 'conv-route' for call in files.calls)

        # source_ref 指向 host 但不存在的工具：抛 ToolNotFoundError
        missing_query = _query({TOOL_SOURCE_REFS_QUERY_KEY: {'not_a_tool': {'source': 'host', 'source_id': None}}})
        with pytest.raises(ToolNotFoundError):
            await manager.execute_func_call('not_a_tool', {}, missing_query)

        # fallback 分支：没有 source_ref 时按 native → host → plugin … 顺序命中
        fallback_query = _query()
        fallback = await manager.execute_func_call('profile_get', {}, fallback_query)
        assert not fallback.startswith('ERROR')
        assert 'profile' in fallback
    finally:
        await manager.shutdown()

    assert host._executor is None
    assert all(stub.shutdown_called for stub in stubs.values())


@pytest.mark.asyncio
async def test_tool_manager_initialize_constructs_host_loader(monkeypatch):
    from langbot.pkg.provider.tools import loaders
    from langbot.pkg.utils import importutil

    class _FakeLoader:
        def __init__(self, ap):
            self.ap = ap
            self.initialized = False
            self.shutdown_called = False

        async def initialize(self):
            self.initialized = True

        async def shutdown(self):
            self.shutdown_called = True

    # 其他 loader 模块在本步 venv 里会连带导入尚未安装的 LangBot 依赖
    # （regex/sqlalchemy）；用同名替身模块验证 initialize 的接线顺序。
    for module_name, attr in (
        ('native', 'NativeToolLoader'),
        ('plugin', 'PluginToolLoader'),
        ('skill_authoring', 'SkillToolLoader'),
        ('platform', 'PlatformToolLoader'),
        ('mcp', 'MCPLoader'),
    ):
        fake_module = types.ModuleType(f'langbot.pkg.provider.tools.loaders.{module_name}')
        setattr(fake_module, attr, _FakeLoader)
        monkeypatch.setitem(
            sys.modules,
            f'langbot.pkg.provider.tools.loaders.{module_name}',
            fake_module,
        )
        monkeypatch.setattr(loaders, module_name, fake_module, raising=False)
    monkeypatch.setattr(importutil, 'import_modules_in_pkg', lambda *args, **kwargs: None)

    app = _app()
    manager = ToolManager(app)
    await manager.initialize()
    try:
        assert isinstance(manager.host_tool_loader, HostToolLoader)
        assert manager.native_tool_loader.initialized
        assert manager.plugin_tool_loader.initialized
        assert manager.skill_tool_loader.initialized
        assert manager.platform_tool_loader.initialized
        tools = await manager.host_tool_loader.get_tools()
        assert sorted(tool.name for tool in tools) == sorted(EXPECTED_TOOLS)
    finally:
        await manager.shutdown()
    assert manager.native_tool_loader.shutdown_called
    assert manager.host_tool_loader._executor is None
