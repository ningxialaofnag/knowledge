from __future__ import annotations

import os
import uuid
from types import SimpleNamespace

import pytest

from kb_core import config as kb_config
from kb_core import model_port
from kb_core.tools import doc_render as doc_render_module
from kb_core.tools import std_check as std_check_module
from langbot.pkg.api.context import ExecutionContext
from langbot.pkg.product.files import ProductFileService
from langbot.pkg.provider.tools.loaders.host import (
    HOST_TOOL_FILES_KEY,
    HostToolLoader,
)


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


async def _loader(app: SimpleNamespace) -> HostToolLoader:
    loader = HostToolLoader(app)
    await loader.initialize()
    return loader


def _make_docx(name: str | None = None) -> str:
    from docx import Document

    root = kb_config.KB_OUTPUT_ROOT
    os.makedirs(root, exist_ok=True)
    path = os.path.join(root, name or f'step5-fix-{uuid.uuid4().hex[:8]}.docx')
    doc = Document()
    doc.add_paragraph('这是需要修改的正文段落内容。')
    doc.save(path)
    return path


def _write_pdf(name: str) -> str:
    root = kb_config.KB_OUTPUT_ROOT
    os.makedirs(root, exist_ok=True)
    path = os.path.join(root, name)
    with open(path, 'wb') as f:
        f.write(b'%PDF-1.4\n% host tool render test\n')
    return path


@pytest.mark.asyncio
async def test_doc_revise_without_model_port_returns_error_and_no_change_stays_ok(monkeypatch):
    monkeypatch.setattr(model_port, '_PORT', None)
    loader = await _loader(_app())
    query = _query()
    try:
        result = await loader.invoke_tool(
            'doc_revise',
            {'path': _make_docx(), 'instruction': '改得更正式'},
            query,
        )
        assert result.startswith('ERROR: 模型调用失败，改稿没有完成：')
        assert 'ModelPortNotConfigured' in result

        # 模型正常响应、但没有给出改动时仍按成功返回，不能误报失败。
        monkeypatch.setattr(model_port, '_PORT', model_port.ScriptedPort('{"changes": []}'))
        unchanged = await loader.invoke_tool(
            'doc_revise',
            {'path': _make_docx(), 'instruction': '改得更正式'},
            query,
        )
        assert not unchanged.startswith('ERROR:')
        assert '原稿不需要改动' in unchanged
    finally:
        await loader.shutdown()


@pytest.mark.asyncio
async def test_doc_long_write_need_only_without_model_port_returns_error(monkeypatch):
    monkeypatch.setattr(model_port, '_PORT', None)
    loader = await _loader(_app())
    query = _query()
    try:
        result = await loader.invoke_tool(
            'doc_long_write',
            {'topic': '编制一份机房巡检机器人采购招标文件', 'need_only': True},
            query,
        )
        assert result.startswith('ERROR: 模型端口尚未配置')
        assert '无法解析需求并生成确认单' in result
    finally:
        await loader.shutdown()


@pytest.mark.asyncio
async def test_doc_render_failure_returns_error_and_skipped_is_preserved(monkeypatch, tmp_path):
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path))
    monkeypatch.setattr(
        doc_render_module,
        'render_and_inspect',
        lambda path, out_dir='': {
            'ok': False,
            'skipped': False,
            'facts': {},
            'problems': [{'level': 'low', 'text': '排版预检没跑起来（no renderer），本次只按结构判版式'}],
        },
    )
    loader = await _loader(_app())
    query = _query()
    try:
        failed = await loader.invoke_tool('doc_render', {'path': _make_docx()}, query)
        assert failed.startswith('ERROR: 排版预检没跑起来')
        assert failed.count('排版预检没跑起来') == 1
        assert HOST_TOOL_FILES_KEY not in query.variables

        monkeypatch.setattr(
            doc_render_module,
            'render_and_inspect',
            lambda path, out_dir='': {'ok': True, 'skipped': True, 'facts': {}, 'problems': []},
        )
        skipped = await loader.invoke_tool('doc_render', {'path': _make_docx()}, query)
        assert skipped == '这份格式不需要渲染预检。'
        assert HOST_TOOL_FILES_KEY not in query.variables
    finally:
        await loader.shutdown()


@pytest.mark.asyncio
async def test_doc_render_success_report_contains_pdf_and_host_registers_it(monkeypatch, tmp_path):
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path))
    pdf_path = _write_pdf(f'step5-render-{uuid.uuid4().hex[:8]}.pdf')

    def _fake_render(path, out_dir=''):
        with open(pdf_path, 'wb') as f:
            f.write(b'%PDF-1.4\n% host tool render test\n')
        return {
            'ok': True,
            'skipped': False,
            'pdf': pdf_path,
            'backend': 'test-renderer',
            'facts': {'pages': 1, 'chars': 12, 'page_numbers': True},
            'problems': [],
        }

    monkeypatch.setattr(doc_render_module, 'render_and_inspect', _fake_render)
    app = _app()
    loader = await _loader(app)
    query = _query({'conversation_id': 'conv-render'})
    try:
        result = await loader.invoke_tool('doc_render', {'path': _make_docx()}, query)
        assert not result.startswith('ERROR:')
        assert f'PDF 文件：{pdf_path}' in result

        records = query.variables[HOST_TOOL_FILES_KEY]
        assert len(records) == 1
        assert records[0]['path'] == os.path.realpath(pdf_path)
        service = app.product_files
        assert isinstance(service, ProductFileService)
        assert service.get(records[0]['id']) is not None
    finally:
        await loader.shutdown()


@pytest.mark.asyncio
async def test_web_search_and_std_check_network_failure_returns_error(monkeypatch, tmp_path):
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path))

    def _boom(*args, **kwargs):
        raise ConnectionError('模拟断网')

    monkeypatch.setattr(std_check_module, '_fetch', _boom)

    offline = std_check_module.verify(codes=['GB/T 22239-2019'])
    assert offline['offline'] is True
    assert offline['network_failed'] == 1
    assert '联网不通' in std_check_module.note(offline)

    loader = await _loader(_app())
    query = _query()
    try:
        searched = await loader.invoke_tool('web_search', {'query': 'GB/T 22239-2019'}, query)
        assert searched.startswith('ERROR: 联网检索失败')

        checked = await loader.invoke_tool('std_check', {'code': 'GB/T 22239-2019'}, query)
        assert checked.startswith('ERROR: 联网核验失败')
        assert '联网不通' in checked
    finally:
        await loader.shutdown()


def test_std_check_platform_coverage_is_not_misreported_as_offline(monkeypatch):
    not_covered = std_check_module.verify(codes=['JGJ 59-2011'])
    assert not_covered['offline'] is False
    assert not_covered['network_failed'] == 0
    assert not_covered['unverified'] is True
    assert not_covered['items'][0]['state'] == '未核'
    note = std_check_module.note(not_covered)
    assert '平台不收录' in note
    assert '联网不通' not in note

    monkeypatch.setattr(
        std_check_module,
        '_lookup_gb',
        lambda base, timeout: {'rows': [], 'source': '国家标准全文公开系统'},
    )
    missing = std_check_module.verify(codes=['GB/T 99999-2020'])
    assert missing['offline'] is False
    assert missing['network_failed'] == 0
    assert missing['items'][0]['state'] == '查无'
    assert '联网不通' not in std_check_module.note(missing)
