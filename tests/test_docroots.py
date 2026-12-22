#!/usr/bin/env python3
"""tests/test_docroots.py — 「原文件目录可以指定多个」这一层的钉子。

用户 2026-12-13 原话：
    「这个目录是源文件，不影响知识库的库文件，那我们就可以指定多个目录。」

这一层必须保证四件事，任何一条破了，库里的 source 就会和磁盘对不上：
  1. 只有主目录时，rel 与改造前逐字一致（NAS 旧库、已有的 20 万段索引不用迁移）；
  2. 多个目录时，附加来源的 rel 带「标签/」前缀，且 abs_of 能原路返回；
  3. 标签与主目录里的文件夹重名时自动加 -2，绝不让两条来源撞成一个 rel；
  4. 父目录和子目录同时被选中时只留父目录，同一份文件不会被提取两遍。

跑法：./venv/bin/python tests/test_docroots.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config          # noqa: E402
import docroots        # noqa: E402


def rp(p):
    return os.path.realpath(p)


def mk(base, rel, text='x'):
    p = os.path.join(base, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        f.write(text * 10)
    return p


def use(primary, lines=None, tmp=None):
    """把配置指到临时目录；lines=None 表示没有清单文件（单目录模式）。"""
    config.WORKDOCS_DIR = primary
    lf = os.path.join(tmp, '知识库位置.txt')
    if lines is None:
        if os.path.exists(lf):
            os.remove(lf)
        os.environ.pop('RAG_WORKDOCS_LIST', None)
    else:
        with open(lf, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')
        os.environ['RAG_WORKDOCS_LIST'] = lf
    docroots.reset()


def main():
    bad = 0

    def check(name, cond, detail=''):
        nonlocal bad
        if cond:
            print(f'  ✓ {name}')
        else:
            bad += 1
            print(f'  ✗ {name} {detail}')

    tmp = tempfile.mkdtemp(prefix='docroots-')
    try:
        # ---------------- 1. 单目录：和改造前一致 ----------------
        print('【单目录】')
        p1 = os.path.join(tmp, '主')
        mk(p1, '合同/甲.pdf')
        mk(p1, '制度/乙.docx')
        use(p1, None, tmp)
        rs = docroots.roots()
        check('只有主目录', len(rs) == 1 and rs[0]['primary'])
        check('rel 是主目录相对路径', docroots.rel_of(os.path.join(p1, '合同/甲.pdf')) == '合同/甲.pdf',
              docroots.rel_of(os.path.join(p1, '合同/甲.pdf')))
        check('abs_of 原路返回', docroots.abs_of('合同/甲.pdf') == rp(os.path.join(p1, '合同/甲.pdf')))
        got = sorted(rel for _p, rel in docroots.walk())
        check('walk 两个文件', got == ['制度/乙.docx', '合同/甲.pdf'], got)
        check('主目录不是附加来源', docroots.is_extra('合同/甲.pdf') is False)

        # ---------------- 2. 多目录：前缀 + 可逆 ----------------
        print('【多目录】')
        p2 = os.path.join(tmp, '资料二')
        p3 = os.path.join(tmp, '资料三')
        mk(p2, '甲.pdf')
        mk(p3, '乙.pdf')
        use(p1, [p1, p2, p3], tmp)
        check('三个目录', [r['label'] for r in docroots.roots()] == ['', '资料二', '资料三'],
              [r['label'] for r in docroots.roots()])
        check('附加来源带标签前缀',
              docroots.rel_of(os.path.join(p2, '甲.pdf')) == '资料二/甲.pdf',
              docroots.rel_of(os.path.join(p2, '甲.pdf')))
        check('前缀能还原',
              docroots.abs_of('资料二/甲.pdf') == rp(os.path.join(p2, '甲.pdf')),
              docroots.abs_of('资料二/甲.pdf'))
        rels = sorted(rel for _p, rel in docroots.walk())
        check('walk 覆盖三个目录',
              rels == ['制度/乙.docx', '合同/甲.pdf', '资料三/乙.pdf', '资料二/甲.pdf'], rels)
        check('判定为只读来源', docroots.is_extra('资料二/甲.pdf') is True)
        check('主目录文件不算只读', docroots.is_extra('合同/甲.pdf') is False)

        # 同名文件分处两个目录：两条 rel 必须不同（否则后一份会被当成"已入库"跳过）
        mk(p2, '同名.pdf')
        mk(p3, '同名.pdf')
        check('同名文件不撞 rel',
              docroots.rel_of(os.path.join(p2, '同名.pdf')) != docroots.rel_of(os.path.join(p3, '同名.pdf')))

        # ---------------- 3. 标签冲突 ----------------
        print('【标签冲突】')
        mk(p1, '资料二/旧.pdf')                      # 主目录里已经有叫「资料二」的文件夹
        p4 = os.path.join(tmp, 'x', '资料二')
        mk(p4, '新.pdf')
        use(p1, [p1, p4], tmp)
        labels = [r['label'] for r in docroots.roots()]
        check('重名标签自动加序号', labels == ['', '资料二-2'], labels)
        check('冲突标签仍可还原',
              docroots.abs_of('资料二-2/新.pdf') == rp(os.path.join(p4, '新.pdf')),
              docroots.abs_of('资料二-2/新.pdf'))
        check('主目录里的同名文件夹不受影响',
              docroots.abs_of('资料二/旧.pdf') == rp(os.path.join(p1, '资料二/旧.pdf')))

        # ---------------- 4. 父子重叠 ----------------
        print('【父子重叠】')
        mk(p2, '深/层.pdf')
        use(p1, [p1, p2, os.path.join(p2, '深')], tmp)
        check('子目录被父目录吸收', len(docroots.roots()) == 2,
              [r['path'] for r in docroots.roots()])
        use(p1, [tmp, p1], tmp)                        # 主目录被写在第二行也一样
        check('主目录永远排第一', docroots.roots()[0]['path'] == os.path.realpath(p1))
        check('包含主目录的父目录被跳过', len(docroots.roots()) == 1,
              [r['path'] for r in docroots.roots()])

        # ---------------- 5. 不存在的目录 / 文件被挪走 ----------------
        print('【异常】')
        use(p1, [p1, os.path.join(tmp, '从来没有过的目录')], tmp)
        check('不存在的目录照常列出（不抛异常）', len(docroots.roots()) == 2)
        check('walk 跳过不存在的目录', [r for _p, r in docroots.walk() if r.startswith('从来没有')] == [])
        check('找不到的文件返回主目录路径（由调用方判 isfile）',
              docroots.abs_of('合同/已经删了.pdf') == rp(os.path.join(p1, '合同/已经删了.pdf')))
        check('不在任何目录里的绝对路径返回 None', docroots.rel_of('/etc/hosts') is None)

        # ---------------- 6. safe_abs：有副作用入口的安全解析 ----------------
        print('【安全解析】')
        use(p1, [p1, p2], tmp)
        extra = next(r for r in docroots.roots() if r['path'] == rp(p2))
        check('safe_abs 主目录原路返回',
              docroots.safe_abs('合同/甲.pdf') == rp(os.path.join(p1, '合同/甲.pdf')))
        check('safe_abs 附加来源原路返回',
              docroots.safe_abs(extra['label'] + '/甲.pdf') == rp(os.path.join(p2, '甲.pdf')))
        check('safe_abs 不存在的合法路径仍返回主目录候选',
              docroots.safe_abs('合同/已经删了.pdf') == rp(os.path.join(p1, '合同/已经删了.pdf')))
        for badrel in ('', '.', '..', 'a/../b', 'a/./b', 'a//b',
                       '/etc/passwd', '..\\etc\\passwd', 'C:/x'):
            try:
                got = docroots.safe_abs(badrel)
                check(f'safe_abs 拒绝 {badrel!r}', False, got)
            except docroots.InvalidPath:
                check(f'safe_abs 拒绝 {badrel!r}', True)
        outside = os.path.join(tmp, 'outside-safe.txt')
        with open(outside, 'w', encoding='utf-8') as f:
            f.write('outside')
        link = os.path.join(p1, '逃逸链接')
        try:
            os.symlink(outside, link)
        except OSError:
            pass
        else:
            try:
                got = docroots.safe_abs('逃逸链接')
                check('safe_abs 拒绝符号链接越界', False, got)
            except docroots.InvalidPath:
                check('safe_abs 拒绝符号链接越界', True)
    finally:
        os.environ.pop('RAG_WORKDOCS_LIST', None)
        docroots.reset()
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if bad:
        print('%d 项失败' % bad)
        return 1
    print('全部通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
