#!/usr/bin/env python3
"""上传类型与目录名回归测试（S-48）

2026-12-11 用户报「文档管理的文件上传、文件夹上传都不能用」。
根因三条：上传侧按 11 种文档类型白名单拒收（zip/jpg/mp4/xls/ppt 全拒）、
单文件上限 100MB、目录名净化把中文标点换成 _ 导致文件落到改名后的新目录。

跑法：  ./venv/bin/python tests/test_upload_types.py
末行必须是 `== UPLOAD: OK ==`。
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import rag_utils as ru          # noqa: E402
import upload_handler as uh     # noqa: E402

ok = fail = 0


def chk(cond, msg):
    global ok, fail
    if cond:
        ok += 1
        print('  PASS', msg)
    else:
        fail += 1
        print('  FAIL', msg)


def main():
    # 1. 文件名净化：任何类型都放行，危险名仍拦
    for name in ('资料.zip', '照片.jpg', '视频.mp4', '老表.xls', '老PPT.ppt', '音频.m4a'):
        chk(ru.safe_filename(name) == name, f'{name} 放行')
    chk(ru.safe_filename('../../etc/passwd') == 'passwd', '路径穿越被剥掉')
    for bad in ('.hidden', '', '..'):
        try:
            ru.safe_filename(bad)
            chk(False, f'应拒绝 {bad!r}')
        except ValueError:
            chk(True, f'拒绝 {bad!r}')
    # 传白名单时老行为不变（解析侧仍在用）
    try:
        ru.safe_filename('a.zip', ('.docx',))
        chk(False, '传白名单应仍拒绝 .zip')
    except ValueError:
        chk(True, '传白名单仍拒绝 .zip')

    # 2. 目录段净化：中文与标点原样保留（这是「文件跑到别的文件夹」的根因）
    for c in ('000其他（含电话表、公司目录）',
              '20210623关于印发《国家能源集团数字化转型行动计划》的通知',
              '20200914管控体系修编&制度编',
              '20210731 关于完善2021年度部门关键绩效指标和权责指引手册的通知'):
        chk(uh._safe_folder(c) == c, f'目录名保持原名：{c[:24]}…')
    chk('/' not in uh._safe_folder('x\ny'), '控制字符被替换')
    chk(uh._safe_folder('') == '', '空目录返回空')

    # 3. save_upload / process_inbox：非文档归档但不解析
    tmp = tempfile.mkdtemp()
    orig = (uh._inbox, uh._docdir)
    try:
        uh._inbox = lambda: os.path.join(tmp, 'inbox')
        uh._docdir = lambda: os.path.join(tmp, 'docs')
        os.makedirs(uh._inbox())
        os.makedirs(uh._docdir())
        for name in ('资料.zip', '照片.jpg', '报告.docx'):
            p = uh.save_upload(name, b'hello')
            chk(os.path.isfile(p), f'保存 {name}')
        p = uh.save_upload('表.docx', b'x', folder='000其他（含电话表、公司目录）/子目录')
        chk('000其他（含电话表、公司目录）' in p, '落到原目录名（不改名）')

        # 本测试只验证收件箱归档/目录名，不跑真实入库：doc_pipeline.ingest_file
        # 会写生产 sources/YYYY-MM 和 LanceDB（2026-12-23 审计 B-03 复现）。
        import doc_pipeline
        from unittest import mock
        stub = mock.Mock(return_value={'ok': True, 'chunks': 0, 'file': ''})
        with mock.patch.object(doc_pipeline, 'ingest_file', stub):
            r = uh.process_inbox()
        chk(stub.called, '收件箱文档进入入库入口（测试桩，不写生产）')
        chk(any(x.get('skipped') == 'not-document' for x in r['details']),
            'zip/jpg 标记 skipped=not-document')
        chk(os.path.isfile(os.path.join(tmp, 'docs', '资料.zip')), 'zip 归入文档库')
        chk(os.path.isdir(os.path.join(tmp, 'docs', '000其他（含电话表、公司目录）', '子目录')),
            '中文目录 + 子目录归位')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        uh._inbox, uh._docdir = orig

    print(f'\n{ok} 通过 / {fail} 失败')
    print('== UPLOAD: OK ==' if fail == 0 else '== UPLOAD: FAIL ==')
    return 1 if fail else 0


if __name__ == '__main__':
    sys.exit(main())
