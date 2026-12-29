#!/usr/bin/env python3
"""tests/test_legacy_formats.py — .xls / .ppt / .htm 入库与编译候选回归（2026-12-29，S-732）。

钉住：
  1. 上传白名单认的 .xls / .ppt / .htm，bulk_ingest、night_worker、fast_compile、
     doc_pipeline 的候选/解析扩展名清单也必须认（之前漏 3 种，飞牛实测 106 个
     支持类型文件永远不入库：.xls 98 + .ppt 8）；
  2. .htm 与 .html 同样去 script/style 与标签；
  3. 旧 .ppt（OLE2 PowerPoint Document 流）能从 TextCharsAtom(UTF-16LE) /
     TextBytesAtom(GBK) 抽出正文，并过滤母版占位文字。

跑法：./venv/bin/python tests/test_legacy_formats.py
"""
import os
import struct
import sys
import tempfile
import types

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import bulk_ingest  # noqa: E402
import doc_pipeline  # noqa: E402
import fast_compile  # noqa: E402
import night_worker  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def record(rtype, payload):
    return b'\x00\x00' + struct.pack('<H', rtype) + struct.pack('<I', len(payload)) + payload


class _FakeOle:
    def __init__(self, data):
        self._data = data

    def openstream(self, name):
        if name != 'PowerPoint Document':
            raise KeyError(name)
        return self

    def read(self):
        return self._data

    def close(self):
        return None


def main():
    import insights
    import upload_handler
    import knowledge_types
    import docindex
    import fileops
    lists = [
        (bulk_ingest.EXTS, 'bulk_ingest.EXTS'),
        (doc_pipeline.EXTS, 'doc_pipeline.EXTS'),
        (fast_compile.EXTS, 'fast_compile.EXTS'),
        (upload_handler.ALLOWED_EXTS, 'upload_handler.ALLOWED_EXTS'),
        (insights.CANDIDATE_EXTS, 'insights.CANDIDATE_EXTS'),
        (knowledge_types.KNOWLEDGE_EXTS, 'knowledge_types.KNOWLEDGE_EXTS'),
        (docindex.EXTS, 'docindex.EXTS'),
        (fileops.ALLOWED_EXTS, 'fileops.ALLOWED_EXTS'),
    ]
    try:
        sys.path.insert(0, os.path.join(BASE, 'kb-next', 'src'))
        from kb_core import stats as kb_stats
        from kb_core.knowledge import dirsync as kb_dirsync
        from kb_core.knowledge import fileops as kb_fileops
        lists += [
            (kb_stats.CANDIDATE_EXTS, 'kb_core.stats.CANDIDATE_EXTS'),
            (kb_dirsync.DOC_EXTS, 'kb_core.dirsync.DOC_EXTS'),
            (kb_fileops.ALLOWED_EXTS, 'kb_core.fileops.ALLOWED_EXTS'),
        ]
    except Exception as exc:  # noqa: BLE001
        check('kb-next 扩展名清单可导入', False, repr(exc))
    for exts, label in lists:
        for e in ('.xls', '.ppt', '.htm', '.docx', '.pdf', '.wps', '.md', '.html'):
            check(f'{label} 含 {e}', e in exts, str(exts))
    for text_exts, label in ((insights.TEXT_EXTS, 'insights.TEXT_EXTS'),
                             (kb_stats.TEXT_EXTS if 'kb_stats' in dir() else (), 'kb_core.stats.TEXT_EXTS')):
        check(f'{label} 含 .htm', '.htm' in text_exts, str(text_exts))

    # night_worker.collect_docs 的 exts 是函数内局部变量：用真实临时目录 + 假 config 验证
    tmp = tempfile.mkdtemp(prefix='kb_legacy_')
    for fn in ('a.xls', 'b.ppt', 'c.htm', 'd.jpg'):
        with open(os.path.join(tmp, fn), 'w', encoding='utf-8') as f:
            f.write('x' * 20)
    saved_root = night_worker.config.WORKDOCS_DIR
    saved_unl = night_worker._unlisted
    try:
        night_worker.config.WORKDOCS_DIR = tmp
        night_worker._unlisted = lambda: {}
        names = sorted(os.path.basename(p) for p in night_worker.collect_docs(0))
        check('night_worker.collect_docs 收 xls/ppt/htm', names == ['a.xls', 'b.ppt', 'c.htm'], str(names))
    finally:
        night_worker.config.WORKDOCS_DIR = saved_root
        night_worker._unlisted = saved_unl

    # .htm 去标签
    htm = os.path.join(tmp, 'page.htm')
    with open(htm, 'w', encoding='utf-8') as f:
        f.write('<html><head><style>p{color:red}</style></head><body><p>智能启停 汇报</p></body></html>')
    text, _pages = bulk_ingest.extract_text(htm, '.htm', 10000, 10)
    check('bulk_ingest 抽 htm 正文', '智能启停 汇报' in text and '<p>' not in text and 'color:red' not in text, repr(text))
    check('doc_pipeline._html_text 抽 htm 正文', '智能启停 汇报' in doc_pipeline._html_text(htm))
    saved_disable = os.environ.get('RAG_DISABLE_OCR')
    os.environ['RAG_DISABLE_OCR'] = '1'
    try:
        check('fast_compile.read_text 抽 htm 正文', '智能启停 汇报' in fast_compile.read_text(htm))
    finally:
        if saved_disable is None:
            os.environ.pop('RAG_DISABLE_OCR', None)
        else:
            os.environ['RAG_DISABLE_OCR'] = saved_disable

    # 旧 .ppt 文本记录
    stream = (record(4000, '单击此处编辑母版标题样式'.encode('utf-16le'))
              + record(4000, '智能启停汇报'.encode('utf-16le'))
              + record(4008, '风电智动启停模型'.encode('gbk')))
    fake = types.ModuleType('olefile')
    fake.OleFileIO = lambda path: _FakeOle(stream)
    saved_ole = sys.modules.get('olefile')
    sys.modules['olefile'] = fake
    try:
        ppt = os.path.join(tmp, 'old.ppt')
        with open(ppt, 'wb') as f:
            f.write(b'dummy')
        t = bulk_ingest.extract_legacy_ppt(ppt, 10000)
        check('bulk_ingest 抽旧 ppt 正文', '智能启停汇报' in t and '风电智动启停模型' in t, repr(t))
        check('旧 ppt 过滤母版占位文字', '单击此处编辑母版标题样式' not in t, repr(t))
        t2 = doc_pipeline._ppt_text(ppt)
        check('doc_pipeline 抽旧 ppt 正文', '智能启停汇报' in t2 and '风电智动启停模型' in t2, repr(t2))
    finally:
        if saved_ole is None:
            sys.modules.pop('olefile', None)
        else:
            sys.modules['olefile'] = saved_ole

    if FAILS:
        print(f'\nFAILED: {FAILS}')
        return 1
    print('\nALL OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
