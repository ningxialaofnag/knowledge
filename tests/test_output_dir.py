#!/usr/bin/env python3
"""tests/test_output_dir.py — 「生成的文件只能落在一个用户找得到的地方」。

用户 2026-12-12 定的规矩（原话）：
    「它输出的文件必须放到哪个位置……要放在一个公开的位置……
      vol2/1000/输出文件/知识中枢输出文件……每次输出都放在那个里边，
      绝对不容许放到别的地方……同时它还要输出文字在对话框里边，让用户能够阅读。」

以前所有交付物落在 `rag-stack/exports/`（@appdata 应用目录里），用户在飞牛的
「文件管理」里根本看不到；手机远程时只收到「文件已生成」，既找不到也下载不了。

这里守住四件事：
  1. 交付目录就是 /vol2/1000/输出文件/知识中枢输出文件，且确实可写；
  2. 写文件只在这个目录里（越界路径、`../` 穿越一律判否）；
  3. 用户从资料库里拿一份现成文档让智能体插图时，改的是交付目录里的副本，原件不动；
  4. 系统提示和交付契约里都写着这个目录，并要求对话里给出能读的正文。

跑法：
    ./venv/bin/python tests/test_output_dir.py        # 需要 8765 在跑（HTTP 那几项会自动跳过）
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import config                                        # noqa: E402
from tools.registry import load_builtin_tools        # noqa: E402

OK = 0
FAIL = 0


def check(name, cond, detail=''):
    global OK, FAIL
    if cond:
        OK += 1
        print(f'  ok   {name}')
    else:
        FAIL += 1
        print(f'  FAIL {name}  {detail}')


def eq(name, got, want):
    check(name, got == want, f'期望 {want!r} 实际 {got!r}')


def main() -> int:
    global OK, FAIL
    load_builtin_tools()
    share = config.EXPORT_DIR

    print('\n== 1. 目录本身 ==')
    eq('交付目录 = 用户指定的共享目录', share, '/vol2/1000/输出文件/知识中枢输出文件')
    check('不在应用目录里（否则飞牛文件管理看不到）',
          not os.path.realpath(share).startswith(os.path.realpath(config.BASE)),
          os.path.realpath(share))
    check('目录存在且可写', os.path.isdir(share) and os.access(share, os.W_OK), share)
    eq('ensure_output_dir 返回同一个目录', config.ensure_output_dir(), share)

    print('\n== 2. 只认这个目录（realpath 归一，防 ../ 穿越）==')
    check('目录本身算', config.in_output_dir(share))
    check('目录里的文件算', config.in_output_dir(os.path.join(share, 'a.docx')))
    check('旧的 exports 软链算（老会话里的路径还能下载）',
          config.in_output_dir(os.path.join(config.BASE, 'exports', 'a.docx')))
    check('/etc/passwd 不算', not config.in_output_dir('/etc/passwd'))
    check('../../ 穿出去不算', not config.in_output_dir(os.path.join(share, '..', '..', 'x')))
    check('应用目录里的文件不算', not config.in_output_dir(os.path.join(config.BASE, 'app.py')))

    print('\n== 3. 工具真的写在这里 ==')
    from tools.doc_write import doc_write
    out = doc_write('落盘自检', [
        {'heading': '一、位置', 'paragraphs': ['只验证落盘位置。']},
    ], cover=False)
    path = [ln.split('：', 1)[1] for ln in out.splitlines()
            if ln.startswith('已生成 Word 文档')][0].strip()
    try:
        check('doc_write 落在交付目录', config.in_output_dir(path), path)
        check('文件真实存在且非空', os.path.isfile(path) and os.path.getsize(path) > 5000, path)
        check('返回给模型的路径就是绝对路径', os.path.isabs(path), path)
    finally:
        if os.path.exists(path):
            os.remove(path)

    print('\n== 4. 改别人的稿子：改副本，原件不动 ==')
    tmp = tempfile.mkdtemp(prefix='kb_outdir_')
    saved = {k: getattr(config, k, None) for k in ('WORKDOCS_DIR', 'SOURCES_DIR')}
    try:
        from tools.doc_write import doc_write as dw
        from tools.doc_image import doc_add_image, make_diagram
        # 把「资料库」指到临时目录，模拟「用户资料库里的一份现成 docx」
        config.WORKDOCS_DIR = tmp
        from tools.doc_read import safe_path
        src = os.path.join(tmp, '外来稿.docx')
        # 先借 doc_write 造一份，再挪进资料库
        probe = dw('外来稿', [{'heading': '一、原样', 'paragraphs': ['原件内容。']}],
                   cover=False)
        src = [ln.split('：', 1)[1] for ln in probe.splitlines()
               if ln.startswith('已生成 Word 文档')][0].strip()
        moved = os.path.join(tmp, '外来稿.docx')
        shutil.copy2(src, moved)
        os.remove(src)
        before = os.path.getmtime(moved)
        img = make_diagram('flow', ['提交', '审核'], title='流程')
        msg = doc_add_image(safe_path(moved), image_path=img, caption='流程')
        copy_path = [ln.split('：', 1)[1] for ln in msg.splitlines()
                     if ln.startswith('文档：')][0].strip()
        check('插图结果落在交付目录', config.in_output_dir(copy_path), copy_path)
        check('原件没被改（mtime 不变）', abs(os.path.getmtime(moved) - before) < 2,
              f'{before} -> {os.path.getmtime(moved)}')
        check('原件里没有图（改的是副本）',
              len(__import__('docx').Document(moved).inline_shapes) == 0)
        check('副本里有图', len(__import__('docx').Document(copy_path).inline_shapes) == 1)
        os.remove(copy_path)
    finally:
        for k, v in saved.items():
            if v is not None:
                setattr(config, k, v)
        shutil.rmtree(tmp, ignore_errors=True)

    print('\n== 5. 提示词里写死了这条规矩 ==')
    from agent import runtime, delivery
    sp = runtime._system_prompt(None)
    check('系统提示带交付目录', share in sp)
    check('系统提示要求对话里给可读正文', '必须写出**能读的内容**' in sp)
    check('系统提示禁止只回「文件已生成」', '只回一句「文件已生成」算没交付' in sp)
    cn = delivery.contract_note({'kind': 'docx', 'reason': '要成文的材料'})
    check('交付契约带交付目录', share in cn)
    check('交付契约要求可读正文', '必须写出能读的内容' in cn)
    check('交付契约不再禁止贴正文', '不要**贴正文全文' not in cn, cn[:200])

    print('\n== 6. 手机端能下载（HTTP）==')
    base = 'http://127.0.0.1:8765'
    probe = os.path.join(share, '.downcheck.docx')
    with open(probe, 'wb') as f:
        f.write(b'PK\x03\x04' + b'0' * 100)
    try:
        def get(url):
            try:
                r = urllib.request.urlopen(url, timeout=10)
                return r.status, r.read()[:8]
            except urllib.error.HTTPError as e:
                return e.code, b''
            except Exception as e:              # 服务没起：跳过而不是判失败
                return None, str(e)[:40]
        st, _ = get(base + '/api/chat/file?path=' + urllib.parse.quote(probe))
        if st is None:
            print('  --   服务没在 8765 上跑，跳过下载检查')
        else:
            eq('交付目录里的文件能下载', st, 200)
            eq('越界路径被拒', get(base + '/api/chat/file?path='
                                 + urllib.parse.quote('/etc/passwd'))[0], 403)
    finally:
        if os.path.exists(probe):
            os.remove(probe)

    print(f'\n{OK} 通过 / {FAIL} 失败')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
