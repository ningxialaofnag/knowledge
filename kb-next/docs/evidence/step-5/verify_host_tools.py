#!/usr/bin/env python3
"""第 5 步独立验收脚本：26 个 Host 工具、错误口径、进度、文件登记与 ToolManager 路由。

由验收专员独立编写，不修改任何被测源码；所有写入都落在临时测试根
``/vol2/@appdata/trim.knowledgehub/kb-next-dev/step-5-verify-*``。

用法：
    .venv/bin/python docs/evidence/step-5/verify_host_tools.py
输出：
    docs/evidence/step-5/verify_host_tools.json（完整结果）
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
import types
import uuid
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
DEV = REPO.parent / 'kb-next-dev'
OUT_JSON = Path(__file__).resolve().parent / 'verify_host_tools.json'

# 附录 A 的 26 个工具（验收基准，独立抄录，不引用实现里的常量）。
APPENDIX_A = [
    'kb_search', 'kb_ingest', 'kb_stats', 'kb_list_folders',
    'doc_read', 'doc_write', 'doc_long_write', 'doc_revise', 'doc_render',
    'doc_from_template', 'doc_template_list', 'doc_template_outline', 'doc_add_image',
    'doc_check', 'doc_rules', 'pdf_write', 'ppt_write', 'xlsx_write', 'diagram_make',
    'skill_list', 'skill_load', 'skill_read_file',
    'std_check', 'web_search', 'profile_get', 'profile_set',
]
FILE_TOOLS = {
    'doc_write', 'doc_revise', 'doc_long_write', 'doc_from_template', 'doc_render',
    'doc_add_image', 'diagram_make', 'pdf_write', 'ppt_write', 'xlsx_write',
}
EXTERNAL_TOOLS = {'web_search', 'std_check'}
UNMIGRATED_READ_TOOLS = {'skill_list', 'skill_load', 'skill_read_file', 'doc_rules',
                         'doc_template_list', 'doc_template_outline', 'doc_from_template'}

TEST_ROOT = Path(tempfile.mkdtemp(prefix='step-5-verify-', dir=str(DEV)))
for rel in ('data', 'sources/workdocs', 'outputs', 'data/agent', 'inputs', 'langbot-data'):
    (TEST_ROOT / rel).mkdir(parents=True, exist_ok=True)

# 隔离环境：清掉继承的 KB_/RAG_ 变量，全部指到临时测试根（kb_core 在 import 时固定路径）。
for _key in list(os.environ):
    if _key.startswith(('KB_', 'RAG_')):
        os.environ.pop(_key, None)
os.environ.update({
    'KB_PROFILE': 'dev',
    'KB_ROOT': str(TEST_ROOT),
    'KB_DATA_DIR': str(TEST_ROOT / 'data'),
    'KB_SOURCES_DIR': str(TEST_ROOT / 'sources'),
    'KB_OUTPUT_DIR': str(TEST_ROOT / 'outputs'),
    'KB_AGENT_HOME': str(TEST_ROOT / 'data' / 'agent'),
    'LANGBOT_DATA_ROOT': str(TEST_ROOT / 'langbot-data'),
})
for _p in (str(REPO / 'src'), str(REPO / 'src/langbot/pkg/agent/native/localagent')):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# --------------------------------------------------------------------------- 基础设施

connect_attempts: list[dict] = []
_orig_connect = socket.socket.connect
_orig_connect_ex = socket.socket.connect_ex


def _record_connect(kind, address, result=None, error=None):
    host = port = None
    if isinstance(address, tuple) and len(address) >= 2:
        host, port = str(address[0]), address[1]
    entry = {'kind': kind, 'host': host, 'port': port}
    if error:
        entry['error'] = f'{type(error).__name__}: {error}'
    connect_attempts.append(entry)
    if host in ('127.0.0.1', 'localhost', '::1', '0.0.0.0') and port in (8765, 8766):
        raise AssertionError(f'本机自调用被拦截：{kind} {address}')


def _guard_connect(self, address, *args, **kwargs):
    try:
        _record_connect('connect', address)
        result = _orig_connect(self, address, *args, **kwargs)
        return result
    except AssertionError:
        raise
    except Exception as e:  # noqa: BLE001
        _record_connect('connect', address, error=e)
        raise


def _guard_connect_ex(self, address, *args, **kwargs):
    try:
        _record_connect('connect_ex', address)
        return _orig_connect_ex(self, address, *args, **kwargs)
    except AssertionError:
        raise
    except Exception as e:  # noqa: BLE001
        _record_connect('connect_ex', address, error=e)
        raise


socket.socket.connect = _guard_connect
socket.socket.connect_ex = _guard_connect_ex


class Logger:
    def __init__(self):
        self.records: list[tuple[str, str]] = []

    def __getattr__(self, level):
        def emit(message, *args, **kwargs):
            self.records.append((level, str(message)))

        return emit


def dump_files(root: Path) -> dict[str, tuple[int, float]]:
    """测试根下所有文件 → (size, mtime)，排除登记索引自身。"""
    out = {}
    for base, _dirs, names in os.walk(root):
        for name in names:
            path = Path(base) / name
            if 'product_files' in path.parts:
                continue
            try:
                st = path.stat()
            except OSError:
                continue
            out[str(path)] = (st.st_size, st.st_mtime)
    return out


def new_files(before: dict, after: dict) -> list[str]:
    return sorted(p for p in after if p not in before)


def parse_result(result) -> tuple[str, bool]:
    if isinstance(result, str):
        text = result
    else:
        try:
            text = json.dumps(result, ensure_ascii=False, sort_keys=True)
        except Exception:  # noqa: BLE001
            text = repr(result)
    return text, text.startswith('ERROR:')


def main_sync():
    results: dict = {
        'started_at': time.strftime('%Y-%m-%d %H:%M:%S %z'),
        'test_root': str(TEST_ROOT),
        'python': sys.version,
        'checks': {},
        'calls': [],
        'findings': [],
    }
    return results


async def run() -> dict:
    from kb_core import config as kb_config
    from kb_core.tools import registry as registry_module
    from kb_core.tools.registry import ToolResult, load_builtin_tools, registry
    from langbot.pkg.api.context import ExecutionContext
    from langbot.pkg.provider.tools.errors import ToolNotFoundError
    from langbot.pkg.provider.tools.loaders.host import (
        HOST_TOOL_FILES_KEY,
        HOST_TOOL_PROGRESS_KEY,
        OUTPUT_FILE_TOOLS,
        HostToolLoader,
    )
    from langbot.pkg.provider.tools.toolmgr import TOOL_SOURCE_REFS_QUERY_KEY, ToolManager
    from langbot_plugin.api.entities.builtin.resource.tool import LLMTool

    out = main_sync()
    out['config'] = {
        'KB_ROOT': kb_config.KB_ROOT,
        'KB_DATA_ROOT': kb_config.KB_DATA_ROOT,
        'KB_SOURCES_ROOT': kb_config.KB_SOURCES_ROOT,
        'KB_OUTPUT_ROOT': kb_config.KB_OUTPUT_ROOT,
        'KB_OUTPUT_ROOT_SOURCE': kb_config.KB_OUTPUT_ROOT_SOURCE,
        'KB_AGENT_HOME': kb_config.KB_AGENT_HOME,
        'KB_BUILTIN_SKILLS_DIR': kb_config.KB_BUILTIN_SKILLS_DIR,
        'KB_DOC_TEMPLATES_DIR': kb_config.KB_DOC_TEMPLATES_DIR,
        'KB_WRITING_RULES_DIR': kb_config.KB_WRITING_RULES_DIR,
    }
    assert str(TEST_ROOT) in kb_config.KB_OUTPUT_ROOT, kb_config.KB_OUTPUT_ROOT

    product_progress: list[str] = []
    product_progress_threads: list[int] = []
    logger = Logger()
    app = SimpleNamespace(
        logger=logger,
        product_tool_progress=lambda m: (product_progress.append(str(m)), product_progress_threads.append(threading.get_ident())),
    )

    # ---------------------------------------------------------------- 1) schema
    before_registry = set(registry.names())
    load_builtin_tools()
    reg_names = registry.names()
    host_loader = HostToolLoader(app)
    await host_loader.initialize()
    loader_tools = await host_loader.get_tools()
    loader_by_name = {t.name: t for t in loader_tools}

    schema_mismatches = []
    for name in APPENDIX_A:
        spec = registry.get(name)
        tool = loader_by_name.get(name)
        if spec is None:
            schema_mismatches.append({'name': name, 'problem': 'registry 缺少该工具'})
            continue
        if tool is None:
            schema_mismatches.append({'name': name, 'problem': 'HostToolLoader 未列出该工具'})
            continue
        if tool.name != spec.name:
            schema_mismatches.append({'name': name, 'problem': 'name 不一致'})
        if tool.description != spec.description:
            schema_mismatches.append({'name': name, 'problem': 'description 不一致'})
        if tool.parameters != spec.parameters:
            schema_mismatches.append({'name': name, 'problem': 'parameters 不一致'})
        if tool.parameters is spec.parameters:
            schema_mismatches.append({'name': name, 'problem': 'parameters 不是副本（共享引用）'})
        # 必填/默认值逐项显式核对
        props = spec.parameters.get('properties') or {}
        required = sorted(spec.parameters.get('required') or [])
        defaults = {k: v.get('default') for k, v in props.items() if 'default' in v}
        tprops = (tool.parameters or {}).get('properties') or {}
        if sorted((tool.parameters or {}).get('required') or []) != required:
            schema_mismatches.append({'name': name, 'problem': 'required 不一致'})
        tdefaults = {k: v.get('default') for k, v in tprops.items() if 'default' in v}
        if tdefaults != defaults:
            schema_mismatches.append({'name': name, 'problem': 'default 不一致'})

    out['checks']['schema'] = {
        'appendix_count': len(APPENDIX_A),
        'registry_count': len(reg_names),
        'registry_names': reg_names,
        'loader_count': len(loader_tools),
        'loader_names': sorted(loader_by_name),
        'missing_from_registry': sorted(set(APPENDIX_A) - set(reg_names)),
        'extra_in_registry': sorted(set(reg_names) - set(APPENDIX_A)),
        'missing_from_loader': sorted(set(APPENDIX_A) - set(loader_by_name)),
        'extra_in_loader': sorted(set(loader_by_name) - set(APPENDIX_A)),
        'mismatches': schema_mismatches,
        'preloaded_before_load_builtin': sorted(before_registry),
        'per_tool': {
            name: {
                'description_len': len(registry.get(name).description),
                'required': sorted(registry.get(name).parameters.get('required') or []),
                'defaults': {
                    k: v.get('default')
                    for k, v in (registry.get(name).parameters.get('properties') or {}).items()
                    if 'default' in v
                },
                'permission': registry.get(name).permission,
                'timeout': registry.get(name).timeout,
                'schema_sha256': hashlib.sha256(
                    json.dumps(registry.get(name).parameters, ensure_ascii=False, sort_keys=True).encode()
                ).hexdigest(),
            }
            for name in APPENDIX_A
        },
        'parameters_from_registry': {
            name: copy.deepcopy(registry.get(name).parameters) for name in APPENDIX_A
        },
        'output_file_tools_expected': sorted(FILE_TOOLS),
        'output_file_tools_in_code': sorted(OUTPUT_FILE_TOOLS),
        'output_file_tools_match': set(FILE_TOOLS) == set(OUTPUT_FILE_TOOLS),
    }

    # ---------------------------------------------------------------- 2) 逐项调用
    data_calls: list[dict] = []
    saved: dict[str, str] = {}

    def new_query(conv='conv-step5'):
        box = {'progress': [], 'threads': []}

        def cb(message):
            box['progress'].append(str(message))
            box['threads'].append(threading.get_ident())

        query = SimpleNamespace(
            variables={'conversation_id': conv, HOST_TOOL_PROGRESS_KEY: cb},
            conversation_id=conv,
            _execution_context=ExecutionContext(
                instance_uuid='instance-step5',
                workspace_uuid='workspace-step5',
                placement_generation=1,
            ),
            bot_uuid=None,
            pipeline_uuid=None,
            query_uuid='query-step5',
            pipeline_config={},
        )
        return query, box

    async def call(tool_name: str, args: dict, *, expected="auto", conv='conv-step5', note=''):
        query, box = new_query(conv)
        before = dump_files(TEST_ROOT)
        product_start = len(product_progress)
        product_threads_start = len(product_progress_threads)
        socket_start = len(connect_attempts)
        t0 = time.monotonic()
        raw = await host_loader.invoke_tool(tool_name, args, query)
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        text, is_error = parse_result(raw)
        after = dump_files(TEST_ROOT)
        created = new_files(before, after)
        files = list(query.variables.get(HOST_TOOL_FILES_KEY) or []) if isinstance(query.variables, dict) else []
        entry = {
            'tool': tool_name,
            'args': args,
            'note': note,
            'status': 'error' if is_error else 'ok',
            'text_head': text[:400],
            'text_len': len(text),
            'elapsed_ms': elapsed_ms,
            'progress': box['progress'],
            'product_progress': product_progress[product_start:],
            'progress_threads': box['threads'],
            'product_progress_threads': product_progress_threads[product_threads_start:],
            'registered_files': [
                {'path': f.get('path'), 'artifact_id': f.get('artifact_id'), 'name': f.get('name'),
                 'size': f.get('size'), 'sha256': f.get('sha256')}
                for f in files
            ],
            'created_files_under_test_root': [
                {'path': p, 'size': after[p][0]} for p in created
            ],
            'connect_attempts': connect_attempts[socket_start:],
        }
        data_calls.append(entry)
        print(f'[{entry["status"]:5}] {tool_name:22} {text[:80]!r}')
        return raw, text, entry

    # 非文件类：知识 / 配置
    await call('profile_get', {}, note='初始档案（测试根）')
    await call('profile_set', {'org_full': '第5步验收测试单位', 'author': '验收测试', 'style': '简洁'}, note='写测试档案')
    await call('profile_get', {}, note='写入后读取档案')
    await call('kb_list_folders', {}, note='空知识根')
    await call('kb_stats', {}, note='空知识根')
    await call('kb_search', {'query': '网络安全等级保护', 'top_k': 3}, note='空知识根（真实数据根见 verify_kb_data_root.json）')
    await call('kb_ingest', {'title': '第5步验收测试条目', 'content': '这是 Host 工具验收写入测试根的内容。'}, note='写入测试收件箱')

    # 未迁移资源：Skill / 模板 / 规范
    await call('skill_list', {}, note='第9步迁入前为空')
    await call('skill_load', {'skill_id': 'zhidu'}, note='第9步迁入前不存在')
    await call('skill_read_file', {'skill_id': 'zhidu', 'path': 'chapters/ch01.md'}, note='第9步迁入前不存在')
    await call('doc_rules', {'topic': '公文格式'}, note='第9步迁入前为空')
    await call('doc_template_list', {}, note='第9步迁入前为空')
    await call('doc_template_outline', {'name': 'fangan'}, note='第9步迁入前不存在')
    await call('doc_from_template', {'template': 'fangan', 'title': '测试方案', 'contents': {'第一章 总则': ['正文']}}, note='第9步迁入前无法生成')

    # 文档生成
    raw, text, write_entry = await call(
        'doc_write',
        {
            'title': '第5步独立验收测试文档',
            'sections': [
                {'heading': '第一章 概述', 'paragraphs': ['这是第5步 Host 工具独立验收生成的测试正文。', '第二段用于检验读取、质检与改稿。']},
                {'heading': '第二章 工作安排', 'paragraphs': ['按计划推进验收工作。'], 'bullets': ['核对工具清单', '核对错误口径']},
            ],
            'filename': 'step5-verify-doc',
        },
        note='生成测试 docx',
    )
    docx_path = write_entry['registered_files'][0]['path'] if write_entry['registered_files'] else None
    if not docx_path:
        m = re.search(r'(/[^\s]+\.docx)', text)
        docx_path = m.group(1) if m else None
    saved['docx'] = docx_path or ''

    if docx_path:
        await call('doc_read', {'path': docx_path, 'max_chars': 2000}, note='读 docx')
        await call('doc_check', {'path': docx_path, 'fix': False}, note='质检 docx')
        await call('doc_revise', {'path': docx_path, 'instruction': '把正文改得更正式'}, note='无模型端口时的改稿')
        await call('doc_render', {'path': docx_path, 'out_dir': str(TEST_ROOT / 'outputs')}, note='渲染 docx（渲染器可用则成功）')

    raw, text, pdf_entry = await call(
        'pdf_write',
        {'title': '第5步验收 PDF', 'sections': [{'heading': '第一章 概述', 'paragraphs': ['PDF 验收正文。']}], 'filename': 'step5-verify-pdf'},
        note='生成 PDF',
    )
    pdf_path = pdf_entry['registered_files'][0]['path'] if pdf_entry['registered_files'] else None
    if pdf_path:
        await call('doc_read', {'path': pdf_path, 'max_chars': 1000}, note='读 pdf')

    raw, text, ppt_entry = await call(
        'ppt_write',
        {'title': '第5步验收 PPT', 'slides': [{'title': '第一页', 'bullets': ['要点一', '要点二']}], 'filename': 'step5-verify-ppt'},
        note='生成 PPT',
    )
    ppt_path = ppt_entry['registered_files'][0]['path'] if ppt_entry['registered_files'] else None
    if ppt_path:
        await call('doc_read', {'path': ppt_path, 'max_chars': 1000}, note='读 pptx')

    raw, text, xlsx_entry = await call(
        'xlsx_write',
        {'filename': 'step5-verify-xlsx', 'sheets': [{'name': '验收表', 'columns': ['项目', '结果'], 'rows': [['工具', '26'], ['登记', '待核']]}]},
        note='生成 xlsx',
    )
    xlsx_path = xlsx_entry['registered_files'][0]['path'] if xlsx_entry['registered_files'] else None
    if xlsx_path:
        await call('doc_read', {'path': xlsx_path, 'max_chars': 1000}, note='读 xlsx')

    raw, text, diagram_entry = await call(
        'diagram_make',
        {'kind': 'arch', 'spec': [{'name': '应用层', 'items': ['Host 工具', '文件登记']}], 'title': '验收架构图', 'filename': 'step5-verify-diagram'},
        note='生成 PNG',
    )
    png_path = diagram_entry['registered_files'][0]['path'] if diagram_entry['registered_files'] else None
    if png_path and docx_path:
        await call('doc_add_image', {'docx_path': docx_path, 'image_path': png_path, 'caption': '验收架构图', 'after': '第一章 概述'}, note='向 docx 插图')

    await call('doc_long_write', {'topic': '第5步验收长文档需求确认', 'need_only': True}, note='只出需求确认单（不写正文）')

    # 外部网络工具
    await call('std_check', {'code': 'GB/T 22239-2019'}, note='外部：标准核验')
    await call('web_search', {'query': '网络安全等级保护 标准', 'top_k': 3}, note='外部：必应检索')

    # 进度回调：真实工具 doc_read 读大于 1KB 的图片，先发 OCR 进度
    from PIL import Image, ImageDraw

    image_path = TEST_ROOT / 'outputs' / 'ocr-progress-sample.png'
    img = Image.new('RGB', (900, 600), 'white')
    draw = ImageDraw.Draw(img)
    for i in range(12):
        draw.text((30, 30 + i * 40), f'step5 progress sample line {i} 2026-12-19', fill='black')
    img.save(image_path, format='PNG')
    assert image_path.stat().st_size > 1024, image_path.stat().st_size
    saved['image'] = str(image_path)
    raw, text, img_entry = await call('doc_read', {'path': str(image_path)}, note='图片：先发 OCR 进度再尝试 OCR')

    # 进度回调异常隔离（真实进度工具 + 抛错的 query 回调）
    query = new_query()[0]
    box = {'progress': [], 'threads': []}
    query.variables[HOST_TOOL_PROGRESS_KEY] = lambda m: (_ for _ in ()).throw(RuntimeError('验收用回调异常'))
    product_start = len(product_progress)
    raw = await host_loader.invoke_tool('doc_read', {'path': str(image_path)}, query)
    callback_text, callback_error = parse_result(raw)
    out['checks']['progress_callback_exception_isolation'] = {
        'query_callback_raises': True,
        'product_progress_received': product_progress[product_start:],
        'result_is_error_from_tool_not_callback': callback_error and '验收用回调异常' not in callback_text,
        'result_head': callback_text[:200],
    }

    # 异步进度回调
    async_progress: list[str] = []

    async def async_cb(message):
        await asyncio.sleep(0)
        async_progress.append(str(message))

    old_product_cb = app.product_tool_progress
    app.product_tool_progress = async_cb
    try:
        await host_loader.invoke_tool('doc_read', {'path': str(image_path)}, new_query()[0])
        for _ in range(50):
            if async_progress:
                break
            await asyncio.sleep(0.02)
    finally:
        app.product_tool_progress = old_product_cb
    out['checks']['progress_async_callback'] = {
        'received': async_progress,
        'ok': any('OCR' in m for m in async_progress),
    }

    out['calls'] = data_calls
    long_entry = next((c for c in data_calls if c['tool'] == 'doc_long_write'), None)
    out['checks']['progress_real_tool'] = {
        'doc_long_write': {
            'query_progress': long_entry['progress'] if long_entry else [],
            'product_progress': long_entry['product_progress'] if long_entry else [],
            'threads_not_loop': all(t != threading.get_ident() for t in (long_entry['progress_threads'] if long_entry else [])),
            'seen_in_both_channels': bool(long_entry) and bool(long_entry['progress'])
            and long_entry['progress'] == long_entry['product_progress'],
        },
        'doc_read_image': {
            'query_progress': img_entry['progress'],
            'product_progress': img_entry['product_progress'],
            'seen_in_both_channels': bool(img_entry['progress']) and img_entry['progress'] == img_entry['product_progress'],
            'result_status': img_entry['status'],
            'result_head': img_entry['text_head'][:200],
        },
    }

    # ---------------------------------------------------------------- 3) 文件登记
    from langbot.pkg.product.files import ProductFileService

    service = getattr(app, 'product_files', None)
    file_check: dict = {'service_created_lazily': isinstance(service, ProductFileService)}
    if not isinstance(service, ProductFileService):
        file_check['error'] = 'HostToolLoader 未懒创建 ProductFileService'
        records = []
    else:
        file_check['root'] = str(service.root)
        file_check['index_path'] = str(service.index_path)
        file_check['index_within_test_root'] = str(TEST_ROOT) in str(service.root)
        file_check['status'] = service.status()
        records = service.list()
        index_payload = json.loads(Path(service.index_path).read_text(encoding='utf-8'))
        file_check['index_version'] = index_payload.get('version')
        file_check['index_records'] = len(index_payload.get('files') or [])
    file_check['records'] = records

    by_artifact = {rec.get('artifact_id'): rec for rec in records}
    checks = []
    for rec in records:
        path = Path(rec.get('path') or '')
        exists = path.is_file()
        size = path.stat().st_size if exists else None
        sha = None
        if exists:
            h = hashlib.sha256()
            with path.open('rb') as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b''):
                    h.update(chunk)
            sha = h.hexdigest()
        current = not rec.get('superseded_by')
        successor = by_artifact.get(rec.get('superseded_by')) if not current else None
        current_ok = (
            exists
            and str(rec.get('artifact_id', '')).startswith('art_')
            and rec.get('size') == size
            and rec.get('sha256') == sha
            and str(path).startswith(str(TEST_ROOT) + os.sep)
        )
        # 第二轮（M-1 收口后）：历史记录不再代表磁盘当前字节，改为校验版本链。
        chain_ok = (
            not current
            and successor is not None
            and successor.get('path') == rec.get('path')
            and successor.get('role') == rec.get('role')
            and successor.get('conversation_id') == rec.get('conversation_id')
            and successor.get('artifact_id') != rec.get('artifact_id')
        )
        checks.append({
            'artifact_id': rec.get('artifact_id'),
            'path': rec.get('path'),
            'size': rec.get('size'),
            'size_on_disk': size,
            'sha256_matches': rec.get('sha256') == sha,
            'size_matches_disk': rec.get('size') == size,
            'under_test_root': str(path).startswith(str(TEST_ROOT) + os.sep),
            'current': current,
            'superseded_by': rec.get('superseded_by'),
            'successor_exists': bool(successor),
            'ok': bool(current_ok) if current else bool(chain_ok),
        })
    current_checks = [c for c in checks if c['current']]
    history_checks = [c for c in checks if not c['current']]
    file_check['record_checks'] = checks
    file_check['current_records_ok'] = bool(current_checks) and all(c['ok'] for c in current_checks)
    file_check['superseded_records_linked'] = all(c['ok'] for c in history_checks)
    file_check['all_records_ok'] = bool(checks) and all(c['ok'] for c in checks)

    # 每个文件类工具调用：产物是否已登记、是否出现未登记的产物
    per_tool = []
    for entry in data_calls:
        if entry['tool'] not in FILE_TOOLS:
            continue
        registered_paths = {f['path'] for f in entry['registered_files']}
        all_created = [c['path'] for c in entry['created_files_under_test_root']]
        created = [p for p in all_created if p.startswith(str(kb_config.KB_OUTPUT_ROOT) + os.sep)]
        unregistered = [p for p in created if p not in registered_paths]
        per_tool.append({
            'tool': entry['tool'],
            'status': entry['status'],
            'registered': sorted(registered_paths),
            'created_under_test_root': all_created,
            'created_in_output_root': created,
            'created_but_unregistered': unregistered,
            'text_head': entry['text_head'][:160],
        })
    file_check['per_file_tool'] = per_tool
    out['checks']['file_registration'] = file_check

    # ---------------------------------------------------------------- 4) 错误口径
    error_probes = {}

    async def probe(name, fn):
        try:
            raw = await fn()
            text, is_error = parse_result(raw)
            error_probes[name] = {'result': text[:300], 'is_error': is_error}
        except Exception as e:  # noqa: BLE001
            error_probes[name] = {'raised': f'{type(e).__name__}: {e}', 'is_error': False}

    await probe('unknown_tool', lambda: host_loader.invoke_tool('not_a_tool', {}, new_query()[0]))
    await probe('missing_required', lambda: host_loader.invoke_tool('doc_write', {'title': '只有标题'}, new_query()[0]))
    await probe('unknown_arg', lambda: host_loader.invoke_tool('profile_get', {'unexpected': 1}, new_query()[0]))
    await probe('type_error', lambda: host_loader.invoke_tool('doc_template_outline', {'name': ['不是字符串']}, new_query()[0]))
    await probe('tool_error', lambda: host_loader.invoke_tool('profile_set', {}, new_query()[0]))
    await probe('nonexistent_file', lambda: host_loader.invoke_tool('doc_read', {'path': str(TEST_ROOT / 'inputs' / 'no-such-file.docx')}, new_query()[0]))

    saved_invoke = registry.invoke

    def raise_boom(name, parameters, **kwargs):
        raise RuntimeError('验收用未捕获异常')

    registry.invoke = raise_boom
    await probe('uncaught_exception', lambda: host_loader.invoke_tool('profile_get', {}, new_query()[0]))
    registry.invoke = lambda name, parameters, **kwargs: ToolResult(name=name, status='needs_approval', error='')
    await probe('needs_approval_no_error_text', lambda: host_loader.invoke_tool('profile_get', {}, new_query()[0]))
    registry.invoke = lambda name, parameters, **kwargs: ToolResult(name=name, status='error', error='权限不足')
    await probe('toolresult_error', lambda: host_loader.invoke_tool('profile_get', {}, new_query()[0]))
    registry.invoke = lambda name, parameters, **kwargs: ToolResult(name=name, status='ok', content='ok-content')
    await probe('toolresult_ok', lambda: host_loader.invoke_tool('profile_get', {}, new_query()[0]))
    registry.invoke = saved_invoke
    out['checks']['error_wording'] = error_probes

    # ---------------------------------------------------------------- 5) ToolManager 路由
    class StubLoader:
        def __init__(self, name, tools=(), catalog=()):
            self.name = name
            self._tools = list(tools)
            self._catalog = list(catalog)
            self.invoked = []
            self.shutdown_called = False

        async def get_tools(self, *args, **kwargs):
            return list(self._tools)

        async def get_tool_catalog(self, *args, **kwargs):
            return list(self._catalog)

        async def get_tool(self, *args, **kwargs):
            return next((t for t in self._tools if any(a == t.name for a in args if isinstance(a, str))), None)

        async def has_tool(self, *args, **kwargs):
            return await self.get_tool(*args, **kwargs) is not None

        async def invoke_tool(self, *args, **kwargs):
            names = [a for a in args if isinstance(a, str)]
            self.invoked.append(names)
            return f'STUB:{self.name}:{names[0] if names else "?"}'

        async def shutdown(self):
            self.shutdown_called = True

    def llm_tool(name):
        return LLMTool(name=name, human_desc=name, description=name, parameters={}, func=lambda parameters: {})

    tm_app = SimpleNamespace(logger=Logger(), product_tool_progress=app.product_tool_progress)
    manager = ToolManager(tm_app)
    manager.host_tool_loader = host_loader
    stubs = {
        'native': StubLoader('native', [llm_tool('native_verify_echo')]),
        'plugin': StubLoader(
            'plugin',
            [llm_tool('plugin_verify_echo')],
            [{'name': 'plugin_verify_echo', 'description': 'p', 'human_desc': 'p', 'parameters': {},
              'source': 'plugin', 'source_name': 'Plugin Verify', 'source_id': 'p-verify'}],
        ),
        'mcp': StubLoader(
            'mcp',
            [],
            [{'name': 'mcp_verify_echo', 'description': 'm', 'human_desc': 'm', 'parameters': {},
              'source': 'mcp', 'source_name': 'MCP Verify', 'source_id': 'm-verify'}],
        ),
        'skill': StubLoader('skill', [llm_tool('skill_verify_echo')]),
        'platform': StubLoader(
            'platform',
            [llm_tool('platform_verify_echo')],
            [{'name': 'platform_verify_echo', 'description': 'pl', 'human_desc': 'pl', 'parameters': {},
              'source': 'platform', 'source_name': 'Platform Verify'}],
        ),
    }
    manager.native_tool_loader = stubs['native']
    manager.plugin_tool_loader = stubs['plugin']
    manager.mcp_tool_loader = stubs['mcp']
    manager.skill_tool_loader = stubs['skill']
    manager.platform_tool_loader = stubs['platform']

    context = ExecutionContext(
        instance_uuid='instance-step5', workspace_uuid='workspace-step5', placement_generation=1
    )
    tm_check: dict = {}
    try:
        all_tools = await manager.get_all_tools(context, include_skill_authoring=True)
        all_names = [t.name for t in all_tools]
        tm_check['get_all_tools'] = {
            'count': len(all_names),
            'host_missing': sorted(set(APPENDIX_A) - set(all_names)),
            'other_sources_present': sorted(set(['native_verify_echo', 'plugin_verify_echo', 'skill_verify_echo', 'platform_verify_echo']) & set(all_names)),
            'host_schema_ok': all(
                next((t for t in all_tools if t.name == n), None) is not None
                and next(t for t in all_tools if t.name == n).parameters == registry.get(n).parameters
                for n in APPENDIX_A
            ),
        }

        catalog = await manager.get_tool_catalog(context, include_skill_authoring=True)
        by_name = {item['name']: item for item in catalog}
        host_catalog = {n: by_name.get(n) for n in APPENDIX_A}
        tm_check['get_tool_catalog'] = {
            'total': len(catalog),
            'host_present': sorted(n for n in APPENDIX_A if by_name.get(n)),
            'host_missing': sorted(n for n in APPENDIX_A if not by_name.get(n)),
            'host_source_ok': all(by_name.get(n, {}).get('source') == 'host' for n in APPENDIX_A),
            'host_source_name_ok': all(by_name.get(n, {}).get('source_name') == '知识中枢' for n in APPENDIX_A),
            'host_parameters_ok': all(by_name.get(n, {}).get('parameters') == registry.get(n).parameters for n in APPENDIX_A),
            'other_sources': {k: (by_name[k]['source'], by_name[k].get('source_name')) for k in ('plugin_verify_echo', 'mcp_verify_echo', 'platform_verify_echo') if k in by_name},
            'host_sample': {n: {'source': by_name[n]['source'], 'source_name': by_name[n]['source_name'], 'human_desc': by_name[n].get('human_desc')} for n in ('kb_search', 'doc_write')},
        }

        tool = await manager.get_tool_by_name(context, 'kb_search')
        tm_check['get_tool_by_name'] = {
            'host_found': tool is not None and tool.name == 'kb_search',
            'host_needs_other_loader': await manager.get_tool_by_name(context, 'native_verify_echo') is not None,
            'unknown_none': await manager.get_tool_by_name(context, 'definitely_not_a_tool') is None,
        }
        by_source = await manager.get_tool_by_source(context, 'kb_search', {'source': 'host', 'source_id': None})
        tm_check['get_tool_by_source'] = {
            'host_found': by_source is not None and by_source.name == 'kb_search',
            'host_unknown_none': await manager.get_tool_by_source(context, 'not_a_tool', {'source': 'host', 'source_id': None}) is None,
            'plugin_found': (await manager.get_tool_by_source(context, 'plugin_verify_echo', {'source': 'plugin', 'source_id': 'p-verify'})) is not None,
            'platform_found': (await manager.get_tool_by_source(context, 'platform_verify_echo', {'source': 'platform', 'source_id': None})) is not None,
            'native_found': (await manager.get_tool_by_source(context, 'native_verify_echo', {'source': 'builtin', 'source_id': None})) is not None,
        }
        desc, params = await manager.get_tool_schema(context, 'kb_search')
        detail = await manager.get_tool_detail(context, 'kb_search')
        tm_check['schema_and_detail'] = {
            'description_matches': desc == registry.get('kb_search').description,
            'parameters_match': params == registry.get('kb_search').parameters,
            'detail_name': detail.get('name') if detail else None,
            'detail_parameters_match': bool(detail) and detail.get('parameters') == registry.get('kb_search').parameters,
        }

        # bind_query_tool_sources + execute_func_call（source_ref 分支）
        route_query, _box = new_query(conv='conv-route')
        ToolManager.bind_query_tool_sources(route_query, catalog)
        refs = route_query.variables.get(TOOL_SOURCE_REFS_QUERY_KEY, {})
        tm_check['source_refs'] = {
            'count': len(refs),
            'host_refs_ok': all(refs.get(n) == {'source': 'host', 'source_id': None} for n in APPENDIX_A),
            'plugin_ref': refs.get('plugin_verify_echo'),
            'platform_ref': refs.get('platform_verify_echo'),
        }
        profile_raw = await manager.execute_func_call('profile_get', {}, route_query)
        profile_text, profile_error = parse_result(profile_raw)
        bad_args = await manager.execute_func_call('profile_get', {'unexpected': 1}, route_query)
        bad_text, bad_error = parse_result(bad_args)

        # 经 ToolManager 生成一份文件，核对登记与 query 变量
        before_index = len((app.product_files.list() if app.product_files else []))
        tm_written = await manager.execute_func_call(
            'doc_write',
            {
                'title': '经 ToolManager host 路由生成',
                'sections': [{'heading': '第一章 总则', 'paragraphs': ['ToolManager 路由验收正文。']}],
                'filename': 'step5-verify-via-tm',
            },
            route_query,
        )
        tm_text, tm_error = parse_result(tm_written)
        after_index = len((app.product_files.list() if app.product_files else []))
        tm_files = route_query.variables.get(HOST_TOOL_FILES_KEY) or []
        tm_check['execute_func_call_source_ref'] = {
            'profile_ok': (not profile_error) and 'profile' in profile_text,
            'profile_head': profile_text[:160],
            'bad_args_is_error': bad_error,
            'bad_args_head': bad_text[:160],
            'doc_write_ok': not tm_error and tm_text.startswith('已生成 Word 文档：'),
            'doc_write_head': tm_text[:160],
            'product_files_grew': after_index - before_index,
            'files_variable_count': len(tm_files),
            'file_artifact_in_service': bool(tm_files) and app.product_files.get(tm_files[-1]['artifact_id']) is not None,
        }

        # source_ref 指向 host 但不存在的工具
        missing_query, _ = new_query(conv='conv-route')
        missing_query.variables[TOOL_SOURCE_REFS_QUERY_KEY] = {'not_a_tool': {'source': 'host', 'source_id': None}}
        try:
            await manager.execute_func_call('not_a_tool', {}, missing_query)
            tm_check['missing_host_tool_raises'] = False
        except ToolNotFoundError:
            tm_check['missing_host_tool_raises'] = True

        # source_ref 指向其他来源：仍由对应 loader 执行
        plugin_query, _ = new_query(conv='conv-route')
        plugin_query.variables[TOOL_SOURCE_REFS_QUERY_KEY] = {
            'plugin_verify_echo': {'source': 'plugin', 'source_id': 'p-verify'}
        }
        plugin_raw = await manager.execute_func_call('plugin_verify_echo', {}, plugin_query)
        plugin_text, _ = parse_result(plugin_raw)
        tm_check['execute_func_call_other_source'] = {
            'plugin_result': plugin_text,
            'plugin_routed_to_stub': plugin_text == 'STUB:plugin:plugin_verify_echo',
        }

        # fallback 分支（无 source_ref）：host 工具命中 host；其他工具仍落原 loader
        fallback_query, _ = new_query(conv='conv-fallback')
        fb_raw = await manager.execute_func_call('profile_get', {}, fallback_query)
        fb_text, fb_error = parse_result(fb_raw)
        fb_native_raw = await manager.execute_func_call('native_verify_echo', {}, fallback_query)
        fb_native_text, _ = parse_result(fb_native_raw)
        tm_check['execute_func_call_fallback'] = {
            'host_profile_ok': (not fb_error) and 'profile' in fb_text,
            'host_profile_head': fb_text[:160],
            'native_still_routes': fb_native_text == 'STUB:native:native_verify_echo',
        }
        # fallback 分支经 host 调用文件工具并登记
        fb_doc_raw = await manager.execute_func_call(
            'pdf_write',
            {'title': 'fallback 路由 PDF', 'sections': [{'heading': '第一章', 'paragraphs': ['正文']}], 'filename': 'step5-verify-fallback'},
            fallback_query,
        )
        fb_doc_text, fb_doc_error = parse_result(fb_doc_raw)
        tm_check['execute_func_call_fallback']['pdf_write_ok'] = (not fb_doc_error) and fb_doc_text.startswith('已生成 PDF')
        tm_check['execute_func_call_fallback']['pdf_registered'] = bool(fallback_query.variables.get(HOST_TOOL_FILES_KEY))

        # 关闭
        await manager.shutdown()
        tm_check['shutdown'] = {
            'host_executor_none': host_loader._executor is None,
            'other_loaders_shutdown': all(s.shutdown_called for s in stubs.values()),
        }
    finally:
        if manager.host_tool_loader is host_loader and host_loader._executor is not None:
            await host_loader.shutdown()

    out['checks']['tool_manager_routing'] = tm_check

    # ---------------------------------------------------------------- 5b) initialize 接线（替身隔离）
    # 真实 initialize 会导入 mcp.py，本环境未安装 mcp 客户端包（第 11 步清退 MCP）。
    # 用同名替身模块验证 host 在 initialize 中被构造和初始化；真实失败原因单独记录。
    init_probe = {}
    try:
        from langbot.pkg.provider.tools import loaders as loaders_pkg
        from langbot.pkg.utils import importutil

        class FakeLoader:
            instances = []

            def __init__(self, ap):
                self.ap = ap
                self.initialized = False
                self.shutdown_called = False
                FakeLoader.instances.append(self)

            async def initialize(self):
                self.initialized = True

            async def shutdown(self):
                self.shutdown_called = True

        saved_modules = {}
        saved_attrs = {}
        for mod_name, attr in (
            ('native', 'NativeToolLoader'),
            ('plugin', 'PluginToolLoader'),
            ('mcp', 'MCPLoader'),
            ('skill_authoring', 'SkillToolLoader'),
            ('platform', 'PlatformToolLoader'),
        ):
            full = f'langbot.pkg.provider.tools.loaders.{mod_name}'
            saved_modules[full] = sys.modules.get(full)
            fake_mod = types.ModuleType(full)
            setattr(fake_mod, attr, FakeLoader)
            sys.modules[full] = fake_mod
            saved_attrs[mod_name] = getattr(loaders_pkg, mod_name, None)
            setattr(loaders_pkg, mod_name, fake_mod)
        saved_import = importutil.import_modules_in_pkg
        importutil.import_modules_in_pkg = lambda *a, **k: None
        try:
            probe_app = SimpleNamespace(logger=Logger())
            probe_manager = ToolManager(probe_app)
            await probe_manager.initialize()
            init_probe['host_loader_type'] = type(probe_manager.host_tool_loader).__name__
            init_probe['host_initialized'] = getattr(probe_manager.host_tool_loader, '_executor', None) is not None
            init_probe['fake_loaders_initialized'] = all(i.initialized for i in FakeLoader.instances)
            init_probe['fake_loader_count'] = len(FakeLoader.instances)
            tools = await probe_manager.host_tool_loader.get_tools()
            init_probe['host_tools_after_initialize'] = len(tools)
            await probe_manager.shutdown()
            init_probe['host_shutdown'] = probe_manager.host_tool_loader._executor is None
            init_probe['fake_loaders_shutdown'] = all(i.shutdown_called for i in FakeLoader.instances)
        finally:
            importutil.import_modules_in_pkg = saved_import
            for mod_name, attr in (('native', 'NativeToolLoader'), ('plugin', 'PluginToolLoader'),
                                   ('mcp', 'MCPLoader'), ('skill_authoring', 'SkillToolLoader'),
                                   ('platform', 'PlatformToolLoader')):
                full = f'langbot.pkg.provider.tools.loaders.{mod_name}'
                if saved_modules[full] is None:
                    sys.modules.pop(full, None)
                else:
                    sys.modules[full] = saved_modules[full]
                if saved_attrs[mod_name] is None:
                    try:
                        delattr(loaders_pkg, mod_name)
                    except AttributeError:
                        pass
                else:
                    setattr(loaders_pkg, mod_name, saved_attrs[mod_name])
    except Exception as e:  # noqa: BLE001
        init_probe['error'] = f'{type(e).__name__}: {e}'
    out['checks']['tool_manager_initialize_wiring_stubbed'] = init_probe

    # 真实 initialize 的失败原因（仅记录，不改变代码）
    probe_app = SimpleNamespace(logger=Logger())
    real_manager = ToolManager(probe_app)
    try:
        await real_manager.initialize()
        out['checks']['tool_manager_initialize_real'] = {'ok': True}
        await real_manager.shutdown()
    except Exception as e:  # noqa: BLE001
        out['checks']['tool_manager_initialize_real'] = {
            'ok': False,
            'error': f'{type(e).__name__}: {e}',
        }

    # ---------------------------------------------------------------- 6) 自调用与源码扫描
    hosts = sorted({(a.get('host'), a.get('port')) for a in connect_attempts})
    out['checks']['self_call'] = {
        'connect_attempts_total': len(connect_attempts),
        'local_8765_8766_attempts': [
            a for a in connect_attempts if a.get('host') in ('127.0.0.1', 'localhost', '::1', '0.0.0.0') and a.get('port') in (8765, 8766)
        ],
        'hosts_contacted': [{'host': h, 'port': p} for h, p in hosts],
        'unique_targets': sorted({f'{a.get("host")}:{a.get("port")}' for a in connect_attempts}),
    }

    # 源码扫描
    def scan(path: Path) -> dict:
        text = path.read_text(encoding='utf-8')
        return {
            'path': str(path.relative_to(REPO)),
            '8765_or_8766': [ln for ln in text.splitlines() if re.search(r'8765|8766', ln)],
            'mcp_url_or_import': [ln for ln in text.splitlines() if re.search(r'/mcp|import\s+mcp|from\s+mcp', ln)],
            'http_client_imports': [ln for ln in text.splitlines() if re.search(r'^\s*import (httpx|requests|aiohttp)|^\s*from (httpx|requests|aiohttp)', ln)],
        }

    out['checks']['source_scan'] = {
        'host_loader': scan(REPO / 'src/langbot/pkg/provider/tools/loaders/host.py'),
        'product_files': scan(REPO / 'src/langbot/pkg/product/files.py'),
        'toolmgr_added_lines': [
            ln for ln in (REPO / 'src/langbot/pkg/provider/tools/toolmgr.py').read_text(encoding='utf-8').splitlines()
            if ('host' in ln.lower() and 'host_context' not in ln and '_host_tool' not in ln)
        ][:40],
    }

    # ---------------------------------------------------------------- 汇总发现
    findings = []
    s = out['checks']['schema']
    if s['missing_from_registry'] or s['missing_from_loader'] or s['extra_in_loader'] or s['mismatches']:
        findings.append({'severity': 'high', 'id': 'schema', 'problem': f'26 工具 schema 核对不通过：{s}'})
    for entry in data_calls:
        if entry['status'] == 'error' and entry['tool'] not in EXTERNAL_TOOLS:
            # 失败本身可以是如实 ERROR（例如缺少渲染器/无内置模板）；记录是否带着 ERROR 前缀
            pass
    # 离线工具返回 ERROR 的（正常，错误口径如实）；非 ERROR 但内容像失败（检索失败/改稿无模型）需要标注
    suspicious = []
    for entry in data_calls:
        head = entry['text_head']
        if entry['status'] == 'ok' and re.search(r'检索失败|没有找到|没有「|技能库为空|模板库为空|写作规范库为空|不需要改动|或模型没给出有效修改|联网不通|无法访问搜索服务', head):
            suspicious.append({'tool': entry['tool'], 'head': head[:160]})
    out['checks']['suspicious_ok_results'] = suspicious
    out['findings'] = findings
    out['finished_at'] = time.strftime('%Y-%m-%d %H:%M:%S %z')
    return out


def main():
    try:
        result = asyncio.run(run())
    finally:
        socket.socket.connect = _orig_connect
        socket.socket.connect_ex = _orig_connect_ex
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print('\n== summary ==')
    print(json.dumps({
        'test_root': result['test_root'],
        'schema_mismatches': len(result['checks']['schema']['mismatches']),
        'calls': [(c['tool'], c['status'], len(c['registered_files'])) for c in result['calls']],
        'file_records': len(result['checks']['file_registration']['records']),
        'file_all_ok': result['checks']['file_registration'].get('all_records_ok'),
        'error_wording': result['checks']['error_wording'],
        'progress_real': result['checks']['progress_real_tool'],
        'async_progress': result['checks']['progress_async_callback'],
        'tm': result['checks']['tool_manager_routing'],
        'init_stub': result['checks']['tool_manager_initialize_wiring_stubbed'],
        'init_real': result['checks']['tool_manager_initialize_real'],
        'self_call': result['checks']['self_call'],
        'source_scan': result['checks']['source_scan'],
        'suspicious': result['checks']['suspicious_ok_results'],
    }, ensure_ascii=False, indent=1, default=str))
    print('JSON ->', OUT_JSON)


if __name__ == '__main__':
    main()
