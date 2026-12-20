#!/usr/bin/env python3
"""第 5 步第二轮独立复验探针：H-1 / H-2 / M-1 / M-2 收口（不含主回归脚本）。

由验收专员独立编写，不修改任何被测源码；所有写入落在临时测试根
``/vol2/@appdata/trim.knowledgehub/kb-next-dev/step-5-round2-*``。

复核点：
- H-1：无模型端口时 doc_revise / doc_long_write(need_only) 经 HostToolLoader 返回 ERROR；
       模型正常但无改动（changes=[]）仍 ok；模型正常给出有效规格仍 ok。
- H-2：doc_render 渲染失败（真实 render_and_inspect 路径）返回 ERROR 且不登记产物；
       skipped 保持旧文案；成功报告含「PDF 文件：<路径>」且 Host 能登记到 ProductFileService。
- M-1：同路径就地覆盖后旧记录 superseded_by 指向新记录、链不覆盖历史、幂等/回退、
       get/list/status.active；Host 路径 doc_write→doc_add_image；线程/多实例/跨进程并发语义。
- M-2：模拟断网时 web_search / std_check / doc_check(verify_standards) 的 ERROR 与 verified；
       JGJ 平台不收录、GB/T 查无不误报断网；部分网络失败的混合口径（观察项）。

用法：
    .venv/bin/python docs/evidence/step-5/verify_round2_fixes.py
输出：
    docs/evidence/step-5/verify_round2_fixes.json（完整结果）
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import uuid
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
DEV = REPO.parent / 'kb-next-dev'
OUT_JSON = Path(__file__).resolve().parent / 'verify_round2_fixes.json'
TMP = Path(tempfile.mkdtemp(prefix='step-5-round2-', dir=str(DEV)))
for _rel in ('data', 'sources/workdocs', 'outputs', 'data/agent', 'inputs', 'langbot-data'):
    (TMP / _rel).mkdir(parents=True, exist_ok=True)

# 隔离环境：kb_core 在 import 时固定路径，必须先设环境再 import。
for _key in list(os.environ):
    if _key.startswith(('KB_', 'RAG_')):
        os.environ.pop(_key, None)
os.environ.update({
    'KB_PROFILE': 'dev',
    'KB_ROOT': str(TMP),
    'KB_DATA_DIR': str(TMP / 'data'),
    'KB_SOURCES_DIR': str(TMP / 'sources'),
    'KB_OUTPUT_DIR': str(TMP / 'outputs'),
    'KB_AGENT_HOME': str(TMP / 'data' / 'agent'),
    'LANGBOT_DATA_ROOT': str(TMP / 'langbot-data'),
})
for _p in (str(REPO / 'src'), str(REPO / 'src/langbot/pkg/agent/native/localagent')):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# --------------------------------------------------------------------------- socket 记录
connect_attempts: list[dict] = []
_orig_connect = socket.socket.connect
_orig_connect_ex = socket.socket.connect_ex


def _record_connect(kind, address, result=None, error=None):
    try:
        host, port = address[0], address[1]
    except Exception:  # noqa: BLE001
        host, port = str(address), None
    connect_attempts.append({'op': kind, 'host': str(host), 'port': port,
                             'result': result, 'error': error})


def _connect(self, address):
    try:
        out = _orig_connect(self, address)
    except Exception as e:  # noqa: BLE001
        _record_connect('connect', address, error=f'{type(e).__name__}: {e}')
        raise
    _record_connect('connect', address, result='ok')
    return out


def _connect_ex(self, address):
    try:
        out = _orig_connect_ex(self, address)
    except Exception as e:  # noqa: BLE001
        _record_connect('connect_ex', address, error=f'{type(e).__name__}: {e}')
        raise
    _record_connect('connect_ex', address, result=out)
    return out


socket.socket.connect = _connect
socket.socket.connect_ex = _connect_ex

# --------------------------------------------------------------------------- 基础设施


class Logger:
    def __init__(self) -> None:
        self.records: list[tuple[str, str]] = []

    def _rec(self, level: str, message) -> None:
        self.records.append((level, str(message)))

    def info(self, message) -> None:
        self._rec('info', message)

    def warning(self, message) -> None:
        self._rec('warning', message)

    def error(self, message) -> None:
        self._rec('error', message)

    def debug(self, message) -> None:
        self._rec('debug', message)


def make_query(conv: str = 'conv-round2') -> SimpleNamespace:
    return SimpleNamespace(variables={'conversation_id': conv}, conversation_id=conv)


async def call(loader, name: str, args: dict, *, conv: str = 'conv-round2',
               query: SimpleNamespace | None = None) -> dict:
    q = query if query is not None else make_query(conv)
    raw = await loader.invoke_tool(name, args, q)
    text = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False, sort_keys=True, default=str)
    return {
        'query': q,
        'full_text': text,
        'record': {
            'tool': name,
            'args': args,
            'is_error': text.startswith('ERROR:'),
            'text_head': text[:1000],
            'text_len': len(text),
        },
    }


def make_docx(name: str, text: str = '这是需要修改的正文段落内容。') -> str:
    from docx import Document
    path = TMP / 'outputs' / name
    doc = Document()
    doc.add_paragraph(text)
    doc.save(str(path))
    return str(path)


def sha256_file(path: str | Path) -> tuple[int, str]:
    p = Path(path)
    h = hashlib.sha256()
    with p.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(chunk)
    return p.stat().st_size, h.hexdigest()


def probe(expect: str, fn):
    entry = {'expect': expect}
    try:
        entry.update(fn() or {})
    except Exception as e:  # noqa: BLE001
        entry['probe_exception'] = f'{type(e).__name__}: {e}'
        entry['traceback_tail'] = traceback.format_exc()[-1500:]
    return entry


def git_info() -> dict:
    def run(*args):
        r = subprocess.run(['git', *args], cwd=str(REPO), capture_output=True, text=True)
        return r.stdout.strip()
    return {
        'head': run('rev-parse', '--short', 'HEAD'),
        'head_subject': run('log', '-1', '--format=%s'),
        'recent': run('log', '--oneline', '-6').splitlines(),
        'status_porcelain': run('status', '--porcelain').splitlines(),
    }


# --------------------------------------------------------------------------- H-1


async def probe_h1(loader) -> dict:
    from kb_core import model_port

    out: dict = {'scenarios': []}
    orig_port = model_port._PORT
    try:
        # 1) 无模型端口：doc_revise 经 HostToolLoader 必须 ERROR
        model_port._PORT = None
        r = await call(loader, 'doc_revise',
                       {'path': make_docx('h1-revise-noport.docx'), 'instruction': '改得更正式'},
                       conv='conv-h1')
        text = r['full_text']
        out['scenarios'].append({
            'id': 'h1_revise_no_model_port',
            'expect': 'ERROR: 模型调用失败',
            'is_error': r['record']['is_error'],
            'has_model_call_failed': text.startswith('ERROR: 模型调用失败，改稿没有完成：'),
            'mentions_model_port_not_configured': 'ModelPortNotConfigured' in text,
            'text_head': text[:400],
            'passed': r['record']['is_error']
            and text.startswith('ERROR: 模型调用失败，改稿没有完成：')
            and 'ModelPortNotConfigured' in text,
        })

        # 2) 无模型端口：doc_long_write(need_only) 必须 ERROR
        r = await call(loader, 'doc_long_write',
                       {'topic': '编制一份机房巡检机器人采购招标文件', 'need_only': True},
                       conv='conv-h1')
        text = r['full_text']
        out['scenarios'].append({
            'id': 'h1_long_write_need_only_no_model_port',
            'expect': 'ERROR: 模型端口尚未配置',
            'is_error': r['record']['is_error'],
            'passed': text.startswith('ERROR: 模型端口尚未配置')
            and '无法解析需求并生成确认单' in text,
            'text_head': text[:400],
            'query_variables_after': list(r['query'].variables.keys()),
        })

        # 3) 模型正常、但没有改动：doc_revise 仍应 ok
        model_port._PORT = model_port.ScriptedPort('{"changes": []}')
        r = await call(loader, 'doc_revise',
                       {'path': make_docx('h1-revise-unchanged.docx'), 'instruction': '改得更正式'},
                       conv='conv-h1')
        text = r['full_text']
        out['scenarios'].append({
            'id': 'h1_revise_model_ok_no_changes',
            'expect': 'ok（非 ERROR）且提示原稿不需要改动',
            'is_error': r['record']['is_error'],
            'contains_unchanged_wording': '原稿不需要改动' in text,
            'passed': (not r['record']['is_error']) and '原稿不需要改动' in text,
            'text_head': text[:400],
        })

        # 4) 模型正常、返回有效需求规格：doc_long_write(need_only) 仍应 ok
        spec = {
            'doctype': '招标文件', 'subject': '机房巡检机器人采购', 'audience': '潜在投标人',
            'purpose': '采购', 'issuer': '', 'title': '机房巡检机器人采购招标文件',
            'constraints': [{'text': '预算180万元', 'kind': 'amount'}],
            'assumptions': [{'text': '公开招标', 'why': '常规采购方式'}],
            'clarify': [],
        }
        model_port._PORT = model_port.ScriptedPort(json.dumps(spec, ensure_ascii=False))
        r = await call(loader, 'doc_long_write',
                       {'topic': '编制一份机房巡检机器人采购招标文件', 'need_only': True},
                       conv='conv-h1')
        text = r['full_text']
        out['scenarios'].append({
            'id': 'h1_long_write_need_only_model_ok_spec',
            'expect': 'ok（非 ERROR）且确认单含需求规格',
            'is_error': r['record']['is_error'],
            'contains_subject': '机房巡检机器人采购' in text,
            'contains_confirm_note': '确认无误就再次调用' in text,
            'passed': (not r['record']['is_error']) and '机房巡检机器人采购' in text,
            'text_head': text[:500],
        })

        # 5) 观察项：模型有响应但返回不可解析内容（非端口未配置）
        model_port._PORT = model_port.ScriptedPort('这不是 JSON')
        r = await call(loader, 'doc_long_write',
                       {'topic': '一份文件', 'need_only': True},
                       conv='conv-h1')
        text = r['full_text']
        out['scenarios'].append({
            'id': 'h1_long_write_need_only_model_unparsable_observation',
            'expect': '观察项：模型可达但未返回有效 JSON 时的口径',
            'is_error': r['record']['is_error'],
            'text_head': text[:400],
            'observation': '待判读',
        })
        model_port._PORT = model_port.ScriptedPort('这不是 JSON')
        r = await call(loader, 'doc_revise',
                       {'path': make_docx('h1-revise-unparsable.docx'), 'instruction': '改得更正式'},
                       conv='conv-h1')
        out['scenarios'].append({
            'id': 'h1_revise_model_unparsable_observation',
            'expect': '观察项：模型可达但未返回有效修改时的口径',
            'is_error': r['record']['is_error'],
            'text_head': r['full_text'][:400],
            'observation': '待判读',
        })
    finally:
        model_port._PORT = orig_port
    return out


# --------------------------------------------------------------------------- H-2


async def probe_h2(loader, app) -> dict:
    from kb_core.tools import doc_render as dr
    from langbot.pkg.provider.tools.loaders.host import HOST_TOOL_FILES_KEY
    from langbot.pkg.product.files import ProductFileService

    out: dict = {'scenarios': []}
    out['renderer_available'] = bool(dr._renderer() or dr._soffice())
    out['renderer'] = dr._renderer()
    out['soffice'] = dr._soffice()

    # 0) 真实环境：本机无渲染器时 doc_render 现在应 ERROR（旧口径是 ok）
    r = await call(loader, 'doc_render',
                   {'path': make_docx('h2-real-render.docx'), 'out_dir': str(TMP / 'outputs')},
                   conv='conv-h2')
    text = r['full_text']
    out['scenarios'].append({
        'id': 'h2_real_env_no_renderer',
        'expect': '无渲染器时 ERROR（若渲染器可用则 ok）',
        'is_error': r['record']['is_error'],
        'text_head': text[:500],
        'passed': (r['record']['is_error'] and '排版预检没跑起来' in text)
        if not out['renderer_available'] else (not r['record']['is_error']),
        'registered': HOST_TOOL_FILES_KEY in r['query'].variables,
    })

    orig_render_pdf = dr.render_pdf
    try:
        # 1) 失败路径：真实 render_and_inspect / format_report，仅把 render_pdf 置为失败
        dr.render_pdf = lambda path, out_dir='', timeout=180: {
            'ok': False, 'pdf': '', 'error': '既没有 dsh 渲染器也没有 LibreOffice，无法渲染'}
        q = make_query('conv-h2')
        rr = await call(loader, 'doc_render',
                        {'path': make_docx('h2-fail.docx'), 'out_dir': str(TMP / 'outputs')}, query=q)
        text = rr['full_text']
        out['scenarios'].append({
            'id': 'h2_render_failure_real_path',
            'expect': 'ERROR: 排版预检没跑起来…，且不登记产物',
            'is_error': rr['record']['is_error'],
            'no_registration': HOST_TOOL_FILES_KEY not in q.variables,
            'text_head': text[:400],
            'passed': rr['record']['is_error'] and 'ERROR: 排版预检没跑起来' in text
            and HOST_TOOL_FILES_KEY not in q.variables,
        })

        # 2) skipped：非可渲染格式保持旧文案、不登记
        txt = TMP / 'outputs' / f'h2-skip-{uuid.uuid4().hex[:8]}.txt'
        txt.write_text('skip me', encoding='utf-8')
        q = make_query('conv-h2')
        rr = await call(loader, 'doc_render', {'path': str(txt)}, query=q)
        out['scenarios'].append({
            'id': 'h2_render_skipped_format',
            'expect': '非渲染格式：旧文案、非 ERROR、不登记',
            'is_error': rr['record']['is_error'],
            'text_head': rr['full_text'][:200],
            'no_registration': HOST_TOOL_FILES_KEY not in q.variables,
            'passed': (not rr['record']['is_error'])
            and rr['full_text'] == '这份格式不需要渲染预检。'
            and HOST_TOOL_FILES_KEY not in q.variables,
        })

        # 3) 成功路径：只替换 render_pdf 产出真实可读 PDF（fitz 生成），
        #    其余走真实 render_and_inspect / inspect_pdf / format_report / Host 登记。
        import fitz

        def fake_render(path, out_dir='', timeout=180):
            out_dir = out_dir or os.path.dirname(path)
            base = os.path.splitext(os.path.basename(path))[0]
            pdf = os.path.join(out_dir, base + '.pdf')
            d = fitz.open()
            page = d.new_page()
            page.insert_text((72, 72), 'Step 5 round-2 render probe. ' * 6)
            d.save(pdf)
            d.close()
            return {'ok': True, 'pdf': pdf, 'backend': 'probe-fitz', 'pages': 1,
                    'fonts_missing': [], 'error': ''}

        dr.render_pdf = fake_render
        q = make_query('conv-h2')
        docx3 = make_docx('h2-render-ok.docx')
        expected_pdf = os.path.realpath(os.path.join(str(TMP / 'outputs'), 'h2-render-ok.pdf'))
        rr = await call(loader, 'doc_render', {'path': docx3, 'out_dir': str(TMP / 'outputs')}, query=q)
        text = rr['full_text']
        entry = {'id': 'h2_render_success_real_path',
                 'expect': 'ok、报告含 PDF 文件路径、Host 登记到 ProductFileService',
                 'is_error': rr['record']['is_error'],
                 'text_head': text[:600],
                 'expected_pdf': expected_pdf,
                 'pdf_exists': os.path.isfile(expected_pdf),
                 'report_has_pdf_line': f'PDF 文件：{expected_pdf}' in text,
                 'report_has_render_line': '渲染成 PDF：' in text,
                 'query_files': []}
        files = q.variables.get(HOST_TOOL_FILES_KEY)
        svc = getattr(app, 'product_files', None)
        entry['service_is_product_file_service'] = isinstance(svc, ProductFileService)
        entry['query_files_count'] = len(files) if isinstance(files, list) else None
        if isinstance(files, list):
            for f in files:
                rec = svc.get(f.get('id')) if isinstance(svc, ProductFileService) and f.get('id') else None
                item = {'query_entry_id': f.get('id'), 'query_entry_path': f.get('path'),
                        'record_found': rec is not None}
                if rec is not None and os.path.isfile(rec.get('path', '')):
                    size, sha = sha256_file(rec['path'])
                    item.update({
                        'record_id': rec.get('id'),
                        'record_path': rec.get('path'),
                        'record_size': rec.get('size'),
                        'record_sha256': rec.get('sha256'),
                        'disk_size': size,
                        'disk_sha256': sha,
                        'size_matches_disk': rec.get('size') == size,
                        'sha_matches_disk': rec.get('sha256') == sha,
                        'path_matches_pdf': rec.get('path') == expected_pdf,
                        'conversation_id': rec.get('conversation_id'),
                        'role': rec.get('role'),
                        'current': not rec.get('superseded_by'),
                    })
                entry['query_files'].append(item)
        entry['registered_record_ok'] = any(
            item.get('record_found') and item.get('size_matches_disk') and item.get('sha_matches_disk')
            and item.get('path_matches_pdf') and item.get('current')
            for item in entry['query_files'])
        entry['passed'] = (not rr['record']['is_error']) and entry['report_has_pdf_line'] \
            and entry['report_has_render_line'] and entry['registered_record_ok'] \
            and entry['query_files_count'] == 1
        out['scenarios'].append(entry)
    finally:
        dr.render_pdf = orig_render_pdf
    return out


# --------------------------------------------------------------------------- M-1


def probe_m1_service(app) -> dict:
    from langbot.pkg.product.files import ProductFileService

    out: dict = {'scenarios': []}
    root = TMP / 'm1-service-data'
    svc = ProductFileService(root=root)
    path = TMP / 'outputs' / f'm1-chain-{uuid.uuid4().hex[:8]}.docx'

    def put(data: bytes, conv: str = 'conv-m1', role: str = 'output') -> dict:
        path.write_bytes(data)
        return dict(svc.put_path(str(path), conversation_id=conv, role=role))

    a = put(b'A' * 10)
    b = put(b'B' * 20)
    a1 = svc.get(a['id'])
    b1 = svc.get(b['id'])
    rows_ab = svc.list(conversation_id='conv-m1', role='output')
    st_ab = svc.status()
    out['scenarios'].append({
        'id': 'm1_overwrite_supersedes_previous',
        'expect': '旧记录 superseded_by=新记录；新记录 active；list/get 可查；status count=2 active=1',
        'a_id': a['id'], 'b_id': b['id'],
        'a_superseded_by': a1.get('superseded_by'),
        'a_superseded_at': a1.get('superseded_at'),
        'b_superseded_by': b1.get('superseded_by'),
        'a_links_to_b': a1.get('superseded_by') == b['id'],
        'b_is_current': 'superseded_by' not in b1,
        'list_len': len(rows_ab),
        'list_ids': [r['id'] for r in rows_ab],
        'status_count': st_ab.get('count'),
        'status_active': st_ab.get('active'),
        'get_a_found': a1 is not None,
        'get_b_found': b1 is not None,
        'get_unknown_none': svc.get('art_' + '0' * 32) is None,
        'a_superseded_at_eq_b_created_at': a1.get('superseded_at') == b.get('created_at'),
        'passed': a1.get('superseded_by') == b['id'] and 'superseded_by' not in b1
        and len(rows_ab) == 2 and st_ab.get('count') == 2 and st_ab.get('active') == 1,
    })

    # 幂等：内容未变不新增、不错误 supersede
    c = put(b'B' * 20)
    st_idem = svc.status()
    out['scenarios'].append({
        'id': 'm1_same_content_idempotent',
        'expect': '同内容再次 put_path 返回当前 active 记录，不新增',
        'returned_id': c['id'], 'returns_b': c['id'] == b['id'],
        'count': st_idem.get('count'), 'active': st_idem.get('active'),
        'passed': c['id'] == b['id'] and st_idem.get('count') == 2 and st_idem.get('active') == 1,
    })

    # 第三次覆盖：A→B→C，A 的 superseded_by 不被改写
    d = put(b'C' * 30)
    b2 = svc.get(b['id'])
    a2 = svc.get(a['id'])
    d2 = svc.get(d['id'])
    st3 = svc.status()
    out['scenarios'].append({
        'id': 'm1_three_versions_chain',
        'expect': 'A→B→C：b.superseded_by=d，a.superseded_by 仍为 b（不被改写）',
        'd_id': d['id'],
        'b_superseded_by': b2.get('superseded_by'), 'b_links_to_d': b2.get('superseded_by') == d['id'],
        'a_superseded_by': a2.get('superseded_by'), 'a_still_links_to_b': a2.get('superseded_by') == b['id'],
        'a_superseded_at_stable': a2.get('superseded_at') == a1.get('superseded_at'),
        'd_is_current': 'superseded_by' not in d2,
        'status_count': st3.get('count'), 'status_active': st3.get('active'),
        'list_len': len(svc.list(conversation_id='conv-m1')),
        'passed': b2.get('superseded_by') == d['id'] and a2.get('superseded_by') == b['id']
        and 'superseded_by' not in d2 and st3.get('count') == 3 and st3.get('active') == 1,
    })

    # 回退到旧内容：新记录续链，不复活旧记录
    e = put(b'A' * 10)
    d3 = svc.get(d['id'])
    a3 = svc.get(a['id'])
    active_rows = [r for r in svc.list(conversation_id='conv-m1') if not r.get('superseded_by')]
    st4 = svc.status()
    out['scenarios'].append({
        'id': 'm1_rollback_creates_new_record',
        'expect': '内容回退到 A：生成新记录 E，D→E，A 仍→B；active 仍只有 1 条且指向磁盘最新内容',
        'e_id': e['id'], 'e_new': e['id'] != a['id'],
        'd_superseded_by': d3.get('superseded_by'), 'd_links_to_e': d3.get('superseded_by') == e['id'],
        'a_superseded_by': a3.get('superseded_by'), 'a_still_links_to_b': a3.get('superseded_by') == b['id'],
        'active_ids': [r['id'] for r in active_rows],
        'e_is_current': 'superseded_by' not in svc.get(e['id']),
        'status_count': st4.get('count'), 'status_active': st4.get('active'),
        'passed': e['id'] != a['id'] and d3.get('superseded_by') == e['id']
        and a3.get('superseded_by') == b['id'] and [r['id'] for r in active_rows] == [e['id']]
        and st4.get('count') == 4 and st4.get('active') == 1,
    })

    # 其它槽位（会话不同）不互相 supersede
    other = put(b'A' * 10, conv='conv-other')
    st5 = svc.status()
    out['scenarios'].append({
        'id': 'm1_other_conversation_is_separate_slot',
        'expect': '不同 conversation 的同路径记录互不 supersede',
        'other_id': other['id'],
        'e_still_current': 'superseded_by' not in svc.get(e['id']),
        'count': st5.get('count'), 'active': st5.get('active'),
        'passed': other['id'] != e['id'] and 'superseded_by' not in svc.get(e['id'])
        and st5.get('count') == 5 and st5.get('active') == 2,
    })

    # 重新打开（持久化）后 superseded 标记仍在
    svc2 = ProductFileService(root=root)
    out['scenarios'].append({
        'id': 'm1_reopen_persists_chain',
        'expect': '重新打开索引后 superseded_by/status 保持',
        'a_superseded_by': (svc2.get(a['id']) or {}).get('superseded_by'),
        'status': svc2.status(),
        'passed': (svc2.get(a['id']) or {}).get('superseded_by') == b['id']
        and svc2.status().get('count') == 5 and svc2.status().get('active') == 2,
    })

    # list 过滤/分页仍可用（含 superseded）
    out['scenarios'].append({
        'id': 'm1_list_filter_pagination',
        'expect': 'list 含 superseded，limit/offset 与过滤生效',
        'conv_m1_len': len(svc.list(conversation_id='conv-m1')),
        'conv_m1_page': [r['id'] for r in svc.list(conversation_id='conv-m1', limit=2, offset=1)],
        'other_len': len(svc.list(conversation_id='conv-other')),
        'all_len': len(svc.list()),
        'passed': len(svc.list(conversation_id='conv-m1')) == 4
        and len(svc.list(conversation_id='conv-m1', limit=2, offset=1)) == 2
        and len(svc.list(conversation_id='conv-other')) == 1 and len(svc.list()) == 5,
    })
    return out


async def probe_m1_host(loader, app) -> dict:
    from langbot.pkg.provider.tools.loaders.host import HOST_TOOL_FILES_KEY
    from langbot.pkg.product.files import ProductFileService
    from PIL import Image

    out: dict = {'scenarios': []}
    conv = 'conv-m1-host'
    q = make_query(conv)
    w = await call(loader, 'doc_write', {
        'title': '第5步 M-1 版本链验证',
        'sections': [{'heading': '第一章 概述', 'paragraphs': ['M-1 版本链验收正文。']}],
        'filename': f'step5-m1-chain-{uuid.uuid4().hex[:6]}',
    }, query=q)
    write_files = q.variables.get(HOST_TOOL_FILES_KEY) or []
    out['doc_write'] = {'is_error': w['record']['is_error'], 'text_head': w['full_text'][:300],
                        'registered': len(write_files)}
    if w['record']['is_error'] or not write_files:
        out['scenarios'].append({'id': 'm1_host_doc_write_then_add_image',
                                 'passed': False, 'reason': 'doc_write 未成功或未登记'})
        return out
    docx_path = write_files[0]['path']
    img_path = TMP / 'outputs' / f'm1-host-img-{uuid.uuid4().hex[:6]}.png'
    Image.new('RGB', (320, 180), 'white').save(img_path, format='PNG')
    a = await call(loader, 'doc_add_image', {
        'docx_path': docx_path, 'image_path': str(img_path),
        'caption': 'M-1 版本链插图', 'after': '第一章 概述',
    }, query=q)
    files = q.variables.get(HOST_TOOL_FILES_KEY) or []
    svc = getattr(app, 'product_files', None)
    out['doc_add_image'] = {'is_error': a['record']['is_error'], 'text_head': a['full_text'][:300],
                            'query_files': [(f.get('id'), f.get('path')) for f in files]}
    docx_records = [f for f in files if f.get('path') == os.path.realpath(docx_path) or f.get('path') == docx_path]
    entry = {'id': 'm1_host_doc_write_then_add_image',
             'expect': 'doc_write 登录旧记录；doc_add_image 就地覆盖后旧记录 superseded_by=新记录',
             'docx_path': docx_path,
             'query_files_total': len(files),
             'docx_query_entries': len(docx_records),
             'is_error': a['record']['is_error'],
             'service_ok': isinstance(svc, ProductFileService)}
    if isinstance(svc, ProductFileService) and len(docx_records) >= 2:
        first = svc.get(docx_records[0]['id'])
        second = svc.get(docx_records[-1]['id'])
        size, sha = sha256_file(docx_path)
        entry.update({
            'first_id': first.get('id'), 'second_id': second.get('id'),
            'first_superseded_by': first.get('superseded_by'),
            'first_links_to_second': first.get('superseded_by') == second.get('id'),
            'second_is_current': 'superseded_by' not in second,
            'second_size_matches_disk': second.get('size') == size,
            'second_sha_matches_disk': second.get('sha256') == sha,
            'first_record_size': first.get('size'),
            'disk_size': size,
            'status': svc.status(),
            'passed': first.get('superseded_by') == second.get('id')
            and 'superseded_by' not in second
            and second.get('size') == size and second.get('sha256') == sha,
        })
    else:
        entry['passed'] = False
    out['scenarios'].append(entry)
    return out


def probe_m1_concurrency() -> dict:
    from langbot.pkg.product.files import ProductFileService

    out: dict = {'scenarios': []}

    # A) 两个独立实例（各自打开 lock 文件）并发登记不同文件：不丢记录
    root = TMP / 'm1-conc-data'
    svc_a = ProductFileService(root=root)
    svc_b = ProductFileService(root=root)
    before = len(svc_a.list(conversation_id='conv-conc'))
    files_a = [TMP / 'outputs' / f'm1-conc-a-{i}-{uuid.uuid4().hex[:6]}.txt' for i in range(10)]
    files_b = [TMP / 'outputs' / f'm1-conc-b-{i}-{uuid.uuid4().hex[:6]}.txt' for i in range(10)]
    barrier = threading.Barrier(2)
    errors: list[str] = []

    def worker(svc, files):
        try:
            barrier.wait(timeout=10)
            for p in files:
                p.write_text(p.name, encoding='utf-8')
                svc.put_path(str(p), conversation_id='conv-conc')
        except Exception as e:  # noqa: BLE001
            errors.append(f'{type(e).__name__}: {e}')

    threads = [threading.Thread(target=worker, args=(svc_a, files_a)),
               threading.Thread(target=worker, args=(svc_b, files_b))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    rows = svc_a.list(conversation_id='conv-conc')
    after = len(rows)
    paths = {r['path'] for r in rows}
    expected_paths = {str(p.resolve()) for p in files_a + files_b}
    out['scenarios'].append({
        'id': 'm1_concurrency_two_instances_distinct_files',
        'expect': '两个 ProductFileService 实例并发各登记 10 个文件：20 条全在，无丢失',
        'before': before, 'after': after, 'expected_new': 20,
        'errors': errors,
        'all_paths_present': expected_paths <= paths,
        'active': svc_a.status().get('active'),
        'passed': after - before == 20 and not errors and expected_paths <= paths,
    })

    # B) 同一槽位 6 线程 × 3 次覆盖（测试侧串行化“写文件+put_path”以确定内容顺序）
    shared = TMP / 'outputs' / f'm1-shared-{uuid.uuid4().hex[:6]}.txt'
    write_lock = threading.Lock()
    ids: list[str] = []
    ids_lock = threading.Lock()
    b_errors: list[str] = []

    def same_slot_worker(i: int):
        try:
            for k in range(3):
                data = (f'worker-{i}-round-{k};').encode() * (i + 1)
                with write_lock:
                    shared.write_bytes(data)
                    rec = svc_a.put_path(str(shared), conversation_id='conv-shared')
                with ids_lock:
                    ids.append(rec['id'])
        except Exception as e:  # noqa: BLE001
            b_errors.append(f'{type(e).__name__}: {e}')

    ths = [threading.Thread(target=same_slot_worker, args=(i,)) for i in range(6)]
    for t in ths:
        t.start()
    for t in ths:
        t.join(timeout=30)
    rows = svc_a.list(conversation_id='conv-shared')
    by_id = {r['id']: r for r in rows}
    actives = [r for r in rows if not r.get('superseded_by')]
    roots = set(by_id) - {r['superseded_by'] for r in rows if r.get('superseded_by')}
    chain: list[str] = []
    cur = next(iter(roots)) if len(roots) == 1 else None
    while cur and cur in by_id and cur not in chain:
        chain.append(cur)
        cur = by_id[cur].get('superseded_by')
    disk_size, disk_sha = sha256_file(shared)
    active = actives[0] if len(actives) == 1 else None
    out['scenarios'].append({
        'id': 'm1_concurrency_same_slot_threads',
        'expect': '6 线程×3 次覆盖同槽位：18 条记录、1 条 active、单根链覆盖全部记录且末端 active 与磁盘一致',
        'records': len(rows), 'unique_ids': len(by_id), 'returned_ids': len(ids),
        'active_count': len(actives), 'roots': len(roots), 'chain_len': len(chain),
        'chain_covers_all': set(chain) == set(by_id),
        'chain_ends_at_active': bool(active) and chain and chain[-1] == active['id'],
        'active_matches_disk': bool(active) and active.get('size') == disk_size
        and active.get('sha256') == disk_sha,
        'errors': b_errors,
        'passed': len(rows) == 18 and len(by_id) == 18 and len(actives) == 1
        and len(roots) == 1 and set(chain) == set(by_id)
        and bool(active) and active.get('size') == disk_size and active.get('sha256') == disk_sha
        and not b_errors,
    })

    # C) 同一槽位无测试侧锁的真实竞争：只要求结构不变量（单 active、单根线性链）
    shared2 = TMP / 'outputs' / f'm1-race-{uuid.uuid4().hex[:6]}.txt'
    c_errors: list[str] = []

    def race_worker(i: int):
        try:
            for k in range(4):
                data = f'race-{i}-{k}-' + 'x' * (i * 7 + k)
                shared2.write_bytes(data.encode('utf-8'))
                svc_a.put_path(str(shared2), conversation_id='conv-race')
        except Exception as e:  # noqa: BLE001
            c_errors.append(f'{type(e).__name__}: {e}')

    ths = [threading.Thread(target=race_worker, args=(i,)) for i in range(6)]
    for t in ths:
        t.start()
    for t in ths:
        t.join(timeout=30)
    rows = svc_a.list(conversation_id='conv-race')
    by_id = {r['id']: r for r in rows}
    actives = [r for r in rows if not r.get('superseded_by')]
    roots = set(by_id) - {r['superseded_by'] for r in rows if r.get('superseded_by')}
    chain = []
    cur = next(iter(roots)) if len(roots) == 1 else None
    while cur and cur in by_id and cur not in chain:
        chain.append(cur)
        cur = by_id[cur].get('superseded_by')
    disk_size, disk_sha = sha256_file(shared2)
    active = actives[0] if len(actives) == 1 else None
    out['scenarios'].append({
        'id': 'm1_concurrency_same_slot_race_invariants',
        'expect': '6 线程×4 次无外部锁竞争：结构不变量（1 active、1 根、链覆盖全部、无重复 ID）',
        'records': len(rows), 'unique_ids': len(by_id), 'active_count': len(actives),
        'roots': len(roots), 'chain_len': len(chain), 'chain_covers_all': set(chain) == set(by_id),
        'active_matches_disk_at_end': bool(active) and active.get('size') == disk_size
        and active.get('sha256') == disk_sha,
        'active_record_size_if_different': None if (not active or active.get('size') == disk_size) else active.get('size'),
        'disk_size': disk_size,
        'errors': c_errors,
        'passed': len(by_id) == len(rows) and len(actives) == 1 and len(roots) == 1
        and set(chain) == set(by_id) and not c_errors,
        'note': '无外部锁时 active 记录 sha 可能落后于最后一次磁盘写入（Hash 在拿锁前计算）；'
                '随后一次 put_path 会再次 supersede 修正，不算数据丢失。',
    })

    # D) 跨进程：2 个子进程并发登记（14 个各自文件 + 共享同一文件 4 次覆盖）
    proc_dir = TMP / 'outputs' / 'm1-proc'
    proc_dir.mkdir(parents=True, exist_ok=True)
    shared3 = TMP / 'outputs' / f'm1-proc-shared-{uuid.uuid4().hex[:6]}.txt'
    child_code = r'''
import os
from pathlib import Path
from langbot.pkg.product.files import ProductFileService
svc = ProductFileService(root=Path(os.environ['PROBE_PROC_ROOT']))
proc = os.environ['PROBE_PROC_ID']
out = Path(os.environ['PROBE_PROC_DIR'])
shared = Path(os.environ['PROBE_PROC_SHARED'])
for i in range(7):
    p = out / f'proc-{proc}-{i}.txt'
    p.write_text(f'{proc}-{i}', encoding='utf-8')
    svc.put_path(str(p), conversation_id='conv-proc')
for k in range(4):
    shared.write_text(f'{proc}-{k}', encoding='utf-8')
    svc.put_path(str(shared), conversation_id='conv-proc')
print('child-done', proc)
'''
    env = dict(os.environ)
    env['PYTHONPATH'] = str(REPO / 'src') + os.pathsep + env.get('PYTHONPATH', '')
    env['LANGBOT_DATA_ROOT'] = str(TMP / 'langbot-data')
    env['PROBE_PROC_ROOT'] = str(root)
    env['PROBE_PROC_DIR'] = str(proc_dir)
    env['PROBE_PROC_SHARED'] = str(shared3)
    procs = []
    for pid in ('p1', 'p2'):
        e = dict(env)
        e['PROBE_PROC_ID'] = pid
        procs.append(subprocess.Popen([sys.executable, '-c', child_code], cwd=str(REPO), env=e,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
    proc_results = []
    for pr in procs:
        stdout, stderr = pr.communicate(timeout=120)
        proc_results.append({'returncode': pr.returncode, 'stdout': stdout.strip()[-200:],
                             'stderr': stderr.strip()[-800:]})
    rows = svc_a.list(conversation_id='conv-proc')
    by_path: dict[str, list[dict]] = {}
    for r in rows:
        by_path.setdefault(r['path'], []).append(r)
    distinct = {p: rs for p, rs in by_path.items() if p != str(shared3.resolve())}
    shared_rows = by_path.get(str(shared3.resolve()), [])
    shared_actives = [r for r in shared_rows if not r.get('superseded_by')]
    shared_roots = set(r['id'] for r in shared_rows) - {
        r['superseded_by'] for r in shared_rows if r.get('superseded_by')}
    shared_by_id = {r['id']: r for r in shared_rows}
    chain = []
    cur = next(iter(shared_roots)) if len(shared_roots) == 1 else None
    while cur and cur in shared_by_id and cur not in chain:
        chain.append(cur)
        cur = shared_by_id[cur].get('superseded_by')
    distinct_ok = len(distinct) == 14 and all(
        len(rs) == 1 and not rs[0].get('superseded_by') for rs in distinct.values())
    out['scenarios'].append({
        'id': 'm1_concurrency_cross_process',
        'expect': '2 进程并发：14 个各自文件全部登记且 active；共享文件只有 1 active、单根线性链',
        'child_results': proc_results,
        'distinct_paths': len(distinct), 'distinct_ok': distinct_ok,
        'shared_records': len(shared_rows), 'shared_active_count': len(shared_actives),
        'shared_roots': len(shared_roots), 'chain_len': len(chain),
        'chain_covers_all': set(chain) == set(shared_by_id),
        'total_records': len(rows),
        'passed': all(p['returncode'] == 0 for p in proc_results) and distinct_ok
        and len(shared_actives) == 1 and len(shared_roots) == 1
        and set(chain) == set(shared_by_id),
    })
    return out


# --------------------------------------------------------------------------- M-2


async def probe_m2(loader) -> dict:
    from kb_core.tools import std_check as sm
    from kb_core.tools import doc_check as dc

    out: dict = {'scenarios': []}
    orig_fetch = sm._fetch
    orig_lookup_gb = sm._lookup_gb

    def _fetch_boom(*args, **kwargs):
        raise ConnectionError('验收模拟断网')

    # 1) 模拟断网：web_search / std_check / doc_check(verify_standards)
    sm._fetch = _fetch_boom
    try:
        v = sm.verify(codes=['GB/T 22239-2019'])
        out['verify_offline'] = {
            'offline': v.get('offline'), 'network_failed': v.get('network_failed'),
            'unverified': v.get('unverified'), 'source': [it.get('source') for it in v.get('items', [])],
            'state': [it.get('state') for it in v.get('items', [])],
            'note': sm.note(v),
        }
        w = await call(loader, 'web_search', {'query': '网络安全等级保护', 'top_k': 3}, conv='conv-m2')
        s = await call(loader, 'std_check', {'code': 'GB/T 22239-2019'}, conv='conv-m2')
        out['scenarios'].append({
            'id': 'm2_network_failure_web_search_std_check',
            'expect': '断网时 web_search / std_check 均 ERROR:，std_check 提示联网不通',
            'web_search_is_error': w['record']['is_error'],
            'web_search_text_head': w['full_text'][:300],
            'std_check_is_error': s['record']['is_error'],
            'std_check_text_head': s['full_text'][:300],
            'std_check_mentions_offline': '联网不通' in s['full_text'],
            'passed': w['record']['is_error'] and w['full_text'].startswith('ERROR: 联网检索失败')
            and s['record']['is_error'] and s['full_text'].startswith('ERROR: 联网核验失败')
            and '联网不通' in s['full_text'],
        })
        issues: list = []
        refs = dc.check_standard_refs(
            [{'i': 0, 'text': '应符合 GB/T 22239-2019 的规定。'}], issues, online=True)
        out['scenarios'].append({
            'id': 'm2_network_failure_doc_check_verify_standards',
            'expect': '断网时 doc_check 引用标准核验 verified=False、note 含联网不通、不新增标准问题',
            'verified': refs.get('verified'), 'note': refs.get('note'),
            'total': refs.get('total'), 'offline': refs.get('offline'),
            'network_failed': refs.get('network_failed'), 'issues': len(issues),
            'passed': refs.get('verified') is False and '联网不通' in (refs.get('note') or '')
            and len(issues) == 0,
        })
    finally:
        sm._fetch = orig_fetch

    # 2) JGJ（平台不收录）：不误报断网、不 ERROR、all_current=False
    v = sm.verify(codes=['JGJ 59-2011'])
    j = await call(loader, 'std_check', {'code': 'JGJ 59-2011'}, conv='conv-m2')
    j_payload = None
    if not j['record']['is_error']:
        try:
            j_payload = json.loads(j['full_text'])
        except ValueError:
            j_payload = None
    issues = []
    jrefs = dc.check_standard_refs([{'i': 0, 'text': '应符合 JGJ 59-2011 的规定。'}], issues, online=True)
    out['scenarios'].append({
        'id': 'm2_jgj_not_covered_not_offline',
        'expect': 'JGJ 平台不收录：offline=False、network_failed=0、unverified=True、note 含平台不收录、'
                  'all_current=False、不返回 ERROR',
        'verify': {'offline': v.get('offline'), 'network_failed': v.get('network_failed'),
                   'unverified': v.get('unverified'), 'items': [
                       {'state': it.get('state'), 'source': it.get('source'), 'note': it.get('note')}
                       for it in v.get('items', [])], 'note': sm.note(v)},
        'all_current': (j_payload or {}).get('all_current'),
        'host_is_error': j['record']['is_error'],
        'host_text_head': j['full_text'][:400],
        'doc_check_verified': jrefs.get('verified'), 'doc_check_note': jrefs.get('note'),
        'passed': v.get('offline') is False and v.get('network_failed') == 0
        and v.get('unverified') is True
        and '平台不收录' in sm.note(v) and '联网不通' not in sm.note(v)
        and (j_payload or {}).get('all_current') is False and not j['record']['is_error']
        and jrefs.get('verified') is False,
    })

    # 3) GB/T 查无（平台有响应、查不到该号）：不误报断网、不 ERROR、all_current=False
    sm._lookup_gb = lambda base, timeout: {'rows': [], 'source': '国家标准全文公开系统'}
    try:
        v = sm.verify(codes=['GB/T 99999-2020'])
        m = await call(loader, 'std_check', {'code': 'GB/T 99999-2020'}, conv='conv-m2')
        m_payload = None
        if not m['record']['is_error']:
            try:
                m_payload = json.loads(m['full_text'])
            except ValueError:
                m_payload = None
        issues = []
        mrefs = dc.check_standard_refs([{'i': 0, 'text': '应符合 GB/T 99999-2020 的规定。'}], issues, online=True)
        out['scenarios'].append({
            'id': 'm2_gb_not_found_not_offline',
            'expect': 'GB/T 查无：offline=False、network_failed=0、state=查无、note 不含联网不通、'
                      'all_current=False、不返回 ERROR；doc_check 核验完成(verified=True)并记 std_not_found',
            'verify': {'offline': v.get('offline'), 'network_failed': v.get('network_failed'),
                       'unverified': v.get('unverified'), 'items': [
                           {'state': it.get('state'), 'source': it.get('source'), 'note': it.get('note')}
                           for it in v.get('items', [])], 'note': sm.note(v)},
            'all_current': (m_payload or {}).get('all_current'),
            'host_is_error': m['record']['is_error'],
            'host_text_head': m['full_text'][:400],
            'doc_check_verified': mrefs.get('verified'), 'doc_check_note': mrefs.get('note'),
            'doc_check_issue_codes': [getattr(i, 'code', None) or (i.get('code') if isinstance(i, dict) else None) for i in issues],
            'passed': v.get('offline') is False and v.get('network_failed') == 0
            and v.get('items', [{}])[0].get('state') == '查无'
            and '联网不通' not in sm.note(v) and '查无' in sm.note(v)
            and (m_payload or {}).get('all_current') is False and not m['record']['is_error']
            and mrefs.get('verified') is True and 'std_not_found' in [
                getattr(i, 'code', None) or (i.get('code') if isinstance(i, dict) else None) for i in issues],
        })
    finally:
        sm._lookup_gb = orig_lookup_gb

    # 4) 现行（平台有记录）：不误报、verified=True、all_current=True
    sm._lookup_gb = lambda base, timeout: {
        'rows': [{'code': 'GB/T 22239-2019', 'base': 'GB/T22239', 'year': '2019',
                  'state': '现行', 'title': '信息安全技术 网络安全等级保护基本要求',
                  'act': '', 'url': ''}],
        'source': '国家标准全文公开系统'}
    try:
        v = sm.verify(codes=['GB/T 22239-2019'])
        ok_call = await call(loader, 'std_check', {'code': 'GB/T 22239-2019'}, conv='conv-m2')
        ok_payload = None
        if not ok_call['record']['is_error']:
            try:
                ok_payload = json.loads(ok_call['full_text'])
            except ValueError:
                ok_payload = None
        issues = []
        okrefs = dc.check_standard_refs([{'i': 0, 'text': '应符合 GB/T 22239-2019 的规定。'}], issues, online=True)
        out['scenarios'].append({
            'id': 'm2_current_state_verified',
            'expect': '现行：offline=False、all_current=True、不 ERROR；doc_check verified=True',
            'all_current': (ok_payload or {}).get('all_current'),
            'host_is_error': ok_call['record']['is_error'],
            'host_text_head': ok_call['full_text'][:400],
            'doc_check_verified': okrefs.get('verified'), 'doc_check_note': okrefs.get('note'),
            'issues': len(issues),
            'passed': (ok_payload or {}).get('all_current') is True
            and not ok_call['record']['is_error'] and okrefs.get('verified') is True
            and len(issues) == 0,
        })
    finally:
        sm._lookup_gb = orig_lookup_gb

    # 5) 部分网络失败（一个成功、一个断网）：工具当前整体 ERROR（严格口径），记录观察
    calls = {'n': 0}

    def mixed_lookup(base, timeout):
        calls['n'] += 1
        if calls['n'] == 1:
            return {'rows': [{'code': 'GB/T 22239-2019', 'base': 'GB/T22239', 'year': '2019',
                              'state': '现行', 'title': '信息安全技术 网络安全等级保护基本要求',
                              'act': '', 'url': ''}],
                    'source': '国家标准全文公开系统'}
        raise ConnectionError('验收模拟部分断网')

    sm._lookup_gb = mixed_lookup
    try:
        v = sm.verify(text='应符合 GB/T 22239-2019 和 GB/T 1.1-2020 的规定', limit=8)
        calls['n'] = 0  # 工具调用单独重放同一混合场景（一次现行、一次断网）
        mixed_call = await call(loader, 'std_check',
                                {'text': '应符合 GB/T 22239-2019 和 GB/T 1.1-2020 的规定'}, conv='conv-m2')
        out['scenarios'].append({
            'id': 'm2_partial_network_failure_observation',
            'expect': '观察项：部分标准联网失败时的口径',
            'verify': {'offline': v.get('offline'), 'network_failed': v.get('network_failed'),
                       'unverified': v.get('unverified'), 'total': v.get('total'),
                       'states': [it.get('state') for it in v.get('items', [])],
                       'note': sm.note(v)},
            'host_is_error': mixed_call['record']['is_error'],
            'host_text_head': mixed_call['full_text'][:400],
            'observation': '部分断网时整体返回 ERROR（即使另有标准核到现行）；文案注明了未核实数量。',
        })
    finally:
        sm._lookup_gb = orig_lookup_gb

    # 6) 真实网络：GB/T 22239-2019（联网可用则应现行/被代替；失败则应如实 ERROR）
    v = sm.verify(codes=['GB/T 22239-2019'])
    real = await call(loader, 'std_check', {'code': 'GB/T 22239-2019'}, conv='conv-m2')
    out['scenarios'].append({
        'id': 'm2_real_network_gb22239',
        'expect': '真实网络：可联网则 state 为现行/被代替/废止等真实状态；不可联网则如实 ERROR',
        'verify': {'offline': v.get('offline'), 'network_failed': v.get('network_failed'),
                   'unverified': v.get('unverified'), 'items': [
                       {'state': it.get('state'), 'source': it.get('source'), 'note': it.get('note')}
                       for it in v.get('items', [])], 'note': sm.note(v)},
        'host_is_error': real['record']['is_error'],
        'host_text_head': real['full_text'][:400],
        'passed': (not real['record']['is_error'] and v.get('items', [{}])[0].get('state') in ('现行', '被代替', '废止'))
        or (real['record']['is_error'] and v.get('network_failed', 0) > 0),
    })
    return out


# --------------------------------------------------------------------------- run


async def run() -> dict:
    from langbot.pkg.provider.tools.loaders.host import HostToolLoader

    out: dict = {
        'started_at': time.strftime('%Y-%m-%d %H:%M:%S %z'),
        'test_root': str(TMP),
        'git': git_info(),
        'python': sys.version.split()[0],
    }
    app = SimpleNamespace(logger=Logger())
    loader = HostToolLoader(app)
    await loader.initialize()
    try:
        out['sections'] = {
            'H-1': await probe_h1(loader),
            'H-2': await probe_h2(loader, app),
            'M-1': {
                'service': probe_m1_service(app),
                'host': await probe_m1_host(loader, app),
                'concurrency': probe_m1_concurrency(),
            },
            'M-2': await probe_m2(loader),
        }
    finally:
        await loader.shutdown()
    out['connect_attempts'] = list(connect_attempts)
    out['self_call'] = {
        'connect_count': len(connect_attempts),
        'targets': sorted({f"{c['host']}:{c['port']}" for c in connect_attempts}),
        'local_8765_8766_attempts': [c for c in connect_attempts if c.get('port') in (8765, 8766)],
    }
    out['finished_at'] = time.strftime('%Y-%m-%d %H:%M:%S %z')
    # 汇总各场景 passed
    flat = []
    for sec, val in out['sections'].items():
        if isinstance(val, dict) and 'scenarios' in val:
            flat.extend((sec, s) for s in val['scenarios'])
        elif isinstance(val, dict):
            for sub, sv in val.items():
                if isinstance(sv, dict) and 'scenarios' in sv:
                    flat.extend((f'{sec}.{sub}', s) for s in sv['scenarios'])
    out['summary'] = {
        'total': len(flat),
        'passed': sum(1 for _, s in flat if s.get('passed') is True),
        'failed': [{'section': sec, 'id': s.get('id'), 'expect': s.get('expect')}
                   for sec, s in flat if s.get('passed') is False],
        'observations': [{'section': sec, 'id': s.get('id'), 'text_head': (s.get('text_head') or '')[:200]}
                         for sec, s in flat if 'observation' in s],
    }
    return out


def main() -> int:
    try:
        result = asyncio.run(run())
    finally:
        socket.socket.connect = _orig_connect
        socket.socket.connect_ex = _orig_connect_ex
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print(json.dumps({'test_root': result['test_root'], 'summary': result['summary'],
                      'self_call': result['self_call']}, ensure_ascii=False, indent=1, default=str))
    print('JSON ->', OUT_JSON)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
