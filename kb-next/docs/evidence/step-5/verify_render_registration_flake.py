#!/usr/bin/env python3
"""复现 test_step5_fixes::test_doc_render_success_report_contains_pdf_and_host_registers_it
的偶发失败：doc_render 成功但 Host 未登记 PDF（query.variables 无 _host_tool_files）。

独立探针：不改源码；重复调用 HostToolLoader.invoke_tool('doc_render')，用与测试相同的
监控逻辑（只替换 render_and_inspect 的写文件行为由 fake render 完成），失败时打印
logger 记录、extract_output_files 的 started_at、PDF 的 mtime 与差值。
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
TMP = Path(tempfile.mkdtemp(prefix='step-5-render-flake-', dir=str(REPO.parent / 'kb-next-dev')))
for _rel in ('data', 'sources', 'outputs', 'data/agent', 'langbot-data'):
    (TMP / _rel).mkdir(parents=True, exist_ok=True)
for _k in list(os.environ):
    if _k.startswith(('KB_', 'RAG_')):
        os.environ.pop(_k, None)
os.environ.update({
    'KB_PROFILE': 'dev', 'KB_TEST_ROOT': str(TMP), 'KB_ROOT': str(TMP),
    'KB_DATA_DIR': str(TMP / 'data'), 'KB_SOURCES_DIR': str(TMP / 'sources'),
    'KB_OUTPUT_DIR': str(TMP / 'outputs'), 'KB_AGENT_HOME': str(TMP / 'data/agent'),
    'LANGBOT_DATA_ROOT': str(TMP / 'langbot-data'),
})
for _p in (str(REPO / 'src'), str(REPO / 'src/langbot/pkg/agent/native/localagent')):
    if _p not in sys.path:
        sys.path.insert(0, _p)


class Logger:
    def __init__(self) -> None:
        self.records: list[tuple[str, str]] = []

    def __getattr__(self, level):
        def emit(message, *args, **kwargs):
            self.records.append((level, str(message)))
        return emit


async def main() -> int:
    from kb_core import config as kb_config
    from kb_core.tools import doc_render as dr
    from langbot.pkg.provider.tools.loaders import host as host_mod
    from langbot.pkg.provider.tools.loaders.host import HOST_TOOL_FILES_KEY, HostToolLoader

    out_dir = Path(kb_config.KB_OUTPUT_ROOT)
    out_dir.mkdir(parents=True, exist_ok=True)

    extracts: list[dict] = []
    orig_extract = host_mod.extract_output_files

    def wrapped(tool_name, content, started_at, **kw):
        paths = orig_extract(tool_name, content, started_at, **kw)
        extracts.append({'tool': tool_name, 'started_at': started_at, 'paths': paths,
                         'content_tail': content[-120:]})
        return paths

    host_mod.extract_output_files = wrapped

    def fake_render(path, out_dir=''):
        out_dir = Path(out_dir or os.path.dirname(path))
        pdf = str(out_dir / (Path(path).stem + '.pdf'))
        with open(pdf, 'wb') as f:
            f.write(b'%PDF-1.4\n% host tool render test\n')
        return {'ok': True, 'skipped': False, 'pdf': pdf, 'backend': 'test-renderer',
                'facts': {'pages': 1, 'chars': 12, 'page_numbers': True}, 'problems': []}

    dr.render_and_inspect = fake_render

    failures: list[dict] = []
    runs = 0
    for i in range(400):
        runs += 1
        from docx import Document
        docx_path = out_dir / f'flake-doc-{uuid.uuid4().hex[:8]}.docx'
        doc = Document()
        doc.add_paragraph('这是需要修改的正文段落内容。')
        doc.save(str(docx_path))
        app = SimpleNamespace(logger=Logger())
        loader = HostToolLoader(app)
        await loader.initialize()
        query = SimpleNamespace(variables={'conversation_id': 'conv-render'},
                                conversation_id='conv-render')
        try:
            started_wall = time.time()
            result = await loader.invoke_tool('doc_render', {'path': str(docx_path)}, query)
            finished_wall = time.time()
        finally:
            await loader.shutdown()
        ex = extracts[-1] if extracts else {}
        pdf = ex.get('content_tail', '')  # not used
        ok = HOST_TOOL_FILES_KEY in query.variables
        if not ok:
            # 解析结果里的 PDF 路径
            import re
            m = re.search(r'PDF 文件：(\S+)', result)
            pdf_path = m.group(1) if m else ''
            st = os.stat(pdf_path) if pdf_path and os.path.exists(pdf_path) else None
            failures.append({
                'iteration': i,
                'result_head': result[:300],
                'is_error': result.startswith('ERROR:'),
                'extract_started_at': ex.get('started_at'),
                'extract_paths': ex.get('paths'),
                'content_tail': ex.get('content_tail'),
                'pdf_path': pdf_path,
                'pdf_exists': bool(pdf_path and os.path.exists(pdf_path)),
                'pdf_mtime': st.st_mtime if st else None,
                'pdf_mtime_ns': st.st_mtime_ns if st else None,
                'started_minus_mtime_ms': (ex.get('started_at', 0) - st.st_mtime) * 1000 if st else None,
                'logger_records': app.logger.records[-10:],
                'variables_keys': list(query.variables.keys()),
                'started_wall': started_wall, 'finished_wall': finished_wall,
            })
            print('FAILED iteration', i, json.dumps(failures[-1], ensure_ascii=False, indent=1))
            break

    host_mod.extract_output_files = orig_extract
    summary = {
        'runs': runs, 'failures': len(failures), 'tmp_root': str(TMP),
        'failures_detail': failures,
        'scan': {'started_at_minus_mtime_history': [
            {'started_at': e.get('started_at'), 'paths': e.get('paths'),
             'content_tail': e.get('content_tail')} for e in extracts[-3:]]},
    }
    evidence = Path(__file__).resolve().parent / 'verify_render_registration_flake.json'
    evidence.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
    print('runs=', runs, 'failures=', len(failures), '->', evidence)
    return 0


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
