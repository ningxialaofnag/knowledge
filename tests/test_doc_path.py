#!/usr/bin/env python3
"""tests/test_doc_path.py — 「用户只说文件名，也能读到文件」。

背景（真事，2026-12-05 的 tool_runs 记录）：
    模型在 IM 里拿到「测试公文.docx」这种说法，试了 `文档库/测试公文.docx`、
    `上传/测试公文.docx`、`uploads/...`、裸文件名，五次全被「路径不在可读范围内」拒掉，
    最后只能反问用户「文件在哪」。用户发完文件再被问一次路径，很蠢。

现在的行为：
    * 裸文件名 → 在「上传/附件/导出/入库」里找，找不到再浅层翻存量资料；
    * 「文档库/xx.docx」「导出/xx.pdf」这类别名 → 直接映射到真实目录；
    * 仍然只能读允许目录里的文件（`/etc/passwd`、`../` 一律拒）；
    * 同名多份取最近改过的（收件箱里带时间戳前缀的副本也能命中）。

跑法：
    ./venv/bin/python tests/test_doc_path.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import config                                       # noqa: E402
from tools import doc_read as d                     # noqa: E402
from tools.registry import ToolError, load_builtin_tools, registry  # noqa: E402

OK = 0
FAIL = 0


def check(name, cond, detail=''):
    global OK, FAIL
    if cond:
        OK += 1
        print(f'  ok   {name}')
    else:
        FAIL += 1
        print(f'  FAIL {name}' + (f'\n       {detail}' if detail else ''))


def make_docx(path, title):
    from docx import Document
    doc = Document()
    doc.add_heading(title, level=1)
    doc.add_paragraph('这是一份只用于路径解析测试的文档。')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    doc.save(path)


def main() -> int:
    tmp = tempfile.mkdtemp(prefix='docpath-')
    saved = {}
    keys = ('AGENT_IM_INBOX', 'AGENT_ATTACH_DIR', 'INBOX_DIR', 'WORKDOCS_DIR',
            'SOURCES_DIR', 'DATA_DIR', 'BASE', 'EXPORT_DIR')
    try:
        for k in keys:
            saved[k] = getattr(config, k, None)
        os.makedirs(os.path.join(tmp, 'im_inbox'), exist_ok=True)
        os.makedirs(os.path.join(tmp, 'attachments'), exist_ok=True)
        os.makedirs(os.path.join(tmp, 'inbox'), exist_ok=True)
        os.makedirs(os.path.join(tmp, 'sources/workdocs'), exist_ok=True)
        os.makedirs(os.path.join(tmp, 'exports'), exist_ok=True)
        config.AGENT_IM_INBOX = os.path.join(tmp, 'im_inbox')
        config.AGENT_ATTACH_DIR = os.path.join(tmp, 'attachments')
        config.INBOX_DIR = os.path.join(tmp, 'inbox')
        config.WORKDOCS_DIR = os.path.join(tmp, 'sources/workdocs')
        config.SOURCES_DIR = os.path.join(tmp, 'sources')
        config.DATA_DIR = tmp
        config.BASE = tmp
        # 2026-12-12 起交付目录是独立配置（默认指共享盘），不再由 BASE 推出来；
        # 这里跟着切到临时目录，才测得到「导出/xxx」这个别名。
        config.EXPORT_DIR = os.path.join(tmp, 'exports')

        inbox_doc = os.path.join(tmp, 'im_inbox', '1723000000-abcd12-测试公文.docx')
        make_docx(inbox_doc, '路径解析测试标题')
        work_doc = os.path.join(tmp, 'sources/workdocs', '工作方案.docx')
        make_docx(work_doc, '工作方案')
        export_pdf = os.path.join(tmp, 'exports', '报告.pdf')
        with open(export_pdf, 'wb') as f:
            f.write(b'%PDF-1.4\n%fake\n')

        print('[1] 完整路径照旧能读')
        check('完整路径', d.safe_path(inbox_doc) == os.path.realpath(inbox_doc))

        print('[2] 裸文件名（收件箱里带时间戳前缀）')
        got = d.safe_path('测试公文.docx')
        check('解析到收件箱那份', got == os.path.realpath(inbox_doc), got)
        check('确实在允许目录里', os.path.dirname(got) in (
            os.path.realpath(config.AGENT_IM_INBOX), os.path.realpath(config.AGENT_ATTACH_DIR)))
        got2 = d.safe_path('1723000000-abcd12-测试公文.docx')
        check('连前缀一起给也能找到', got2 == os.path.realpath(inbox_doc), got2)

        print('[3] 「别名/相对路径」写法')
        check('上传/xxx.docx', d.safe_path('上传/测试公文.docx') == os.path.realpath(inbox_doc))
        check('文档库/xxx.docx', d.safe_path('文档库/工作方案.docx') == os.path.realpath(work_doc))
        check('导出/xxx.pdf', d.safe_path('导出/报告.pdf') == os.path.realpath(export_pdf))
        check('./文档库/工作方案.docx', d.safe_path('./文档库/工作方案.docx') == os.path.realpath(work_doc))

        print('[4] 存量资料只在热目录找不到时才翻')
        lone = os.path.join(tmp, 'sources/2026-12', '年度总结.docx')
        make_docx(lone, '年度总结')
        check('深层资料也能按名字找到（浅层）',
              d.safe_path('年度总结.docx') == os.path.realpath(lone))

        print('[5] 找不到时说清有哪些目录')
        try:
            d.safe_path('根本没这个文件.docx')
            check('不存在的文件应报错', False)
        except ToolError as e:
            msg = str(e)
            check('报错含「可以读的目录」', '可以读的目录' in msg, msg[:120])
            check('报错列出上传目录', '上传' in msg, msg[:200])

        print('[6] 越界一律拒绝（安全边界不动）')
        for bad in ('/etc/passwd', '../../etc/passwd', 'tests/../config.py', 'doc_read.py'):
            try:
                d.safe_path(bad)
                check(f'{bad} 应被拒', False)
            except ToolError:
                check(f'{bad} 被拒', True)

        print('[7] 目录与不支持的类型')
        try:
            d.safe_path('上传')
            check('目录应被拒', False)
        except ToolError as e:
            check('目录被拒', '不是文件' in str(e) or '不在可读范围' in str(e), str(e)[:80])
        weird = os.path.join(tmp, 'im_inbox', 'a.exe')
        with open(weird, 'wb') as f:
            f.write(b'MZ')
        try:
            d.safe_path(weird)
            check('.exe 应被拒', False)
        except ToolError as e:
            check('.exe 被拒', '不支持' in str(e), str(e)[:80])

        print('[8] 真的把内容读出来（工具层，不是只解析路径）')
        load_builtin_tools()
        tr = registry.invoke('doc_read', {'path': '测试公文.docx'})
        check('doc_read 成功', tr.status == 'ok', f'{tr.status} {tr.error or ""}'[:160])
        check('读到标题', '路径解析测试标题' in (tr.content or ''), (tr.content or '')[:160])

        print('[9] 同名多份取最近改过的')
        newer = os.path.join(tmp, 'im_inbox', '9999999999-ffff-测试公文.docx')
        make_docx(newer, '更新的那份')
        os.utime(newer, None)
        got3 = d.safe_path('测试公文.docx')
        check('取最近修改的', got3 == os.path.realpath(newer), got3)

    finally:
        for k, v in saved.items():
            if v is not None:
                setattr(config, k, v)
        shutil.rmtree(tmp, ignore_errors=True)

    print(f'\n{OK} 通过 / {FAIL} 失败')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
