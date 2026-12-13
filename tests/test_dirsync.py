#!/usr/bin/env python3
"""tests/test_dirsync.py — NAS 目录同步（dirsync）纯离线测试。

不扫真实 NAS、不碰正式收件箱：把 state / manifest / inbox / 允许根目录
全部换成临时目录，只测逻辑本身。

覆盖：
1. 添加前的校验：不存在 / 不在允许根目录 / 是知识库自己的目录 / 重复 / 相互包含
2. 增量扫描：新增 → 改内容 → 没变，清单落盘、只复制变化的那几个
3. 收件箱落点保留子目录层级（<名字>/<相对路径>）
4. 源里删文件：只记账 removed，不从知识库删
5. 单轮上限：limited / remaining，下一轮接着搬
6. 目录浏览：根目录列表、越界拒绝、子目录带文档计数
7. 状态：last_scan / last_result / due；删除源清掉清单
8. 只同步文档类型（图片/压缩包不搬）

跑法：./venv/bin/python tests/test_dirsync.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import config          # noqa: E402
import dirsync         # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ok   %s' % name)
    else:
        FAIL += 1
        print('  FAIL %s  %s' % (name, detail))


def main():
    tmp = tempfile.mkdtemp(prefix='kb_dirsync_test_')
    data = os.path.join(tmp, 'data')
    inbox = os.path.join(tmp, 'inbox')
    nas = os.path.join(tmp, 'nas')
    os.makedirs(os.path.join(data, 'dirsync', 'manifests'))
    os.makedirs(inbox)
    os.makedirs(os.path.join(nas, '制度'))

    # 全部改到临时目录，隔离正式库
    dirsync.STATE = os.path.join(data, 'dirsync', 'state.json')
    dirsync.MAN_DIR = os.path.join(data, 'dirsync', 'manifests')
    dirsync.ROOTS = [os.path.realpath(tmp)]
    dirsync._inbox_root = lambda: inbox

    def write(rel, text):
        p = os.path.join(nas, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text)
        return p

    try:
        print('[1] 添加校验')
        for bad, why in ((os.path.join(tmp, 'nope'), '目录不存在'),
                         ('/etc', '只能挂'),
                         (ROOT, '只能挂')):
            try:
                dirsync.add_source(bad)
                check('拒绝 %s' % why, False, '没报错')
            except ValueError as e:
                check('拒绝 %s' % why, why in str(e), str(e))
        # 知识库目录：允许根目录暂时放开到项目根，才能走到「这是知识库自己」这一条
        old_roots = dirsync.ROOTS
        dirsync.ROOTS = [os.path.realpath(ROOT)]
        try:
            dirsync.add_source(os.path.join(ROOT, 'inbox'))
        except ValueError as e:
            check('拒绝知识库自己的目录', '知识库自己的目录' in str(e), str(e))
        finally:
            dirsync.ROOTS = old_roots

        src = dirsync.add_source(nas, label='制度文件夹', recheck_min=60)
        check('添加成功', src['id'].startswith('ds') and src['label'] == '制度文件夹', str(src))
        check('名字净化', dirsync._label('a/b:c', nas) and '/' not in dirsync._label('a/b:c', nas))
        try:
            dirsync.add_source(nas)
            check('重复目录被拒', False)
        except ValueError as e:
            check('重复目录被拒', '已经加过' in str(e), str(e))
        try:
            dirsync.add_source(os.path.join(nas, '制度'))
            check('相互包含被拒', False)
        except ValueError as e:
            check('相互包含被拒', '重叠' in str(e), str(e))

        print('[2] 增量扫描')
        write('a.md', '# 甲\n正文一')
        write('制度/b.txt', '乙')
        write('pic.png', 'PNG')
        r1 = dirsync.scan_source(src, limit=10)
        check('首次扫描：新增 2', r1['new'] == 2 and r1['updated'] == 0, json.dumps(r1, ensure_ascii=False))
        check('只搬文档类型', r1['scanned'] == 2 and r1['copied'] == 2, str(r1))
        check('收件箱保留层级',
              os.path.isfile(os.path.join(inbox, '制度文件夹', 'a.md')) and
              os.path.isfile(os.path.join(inbox, '制度文件夹', '制度', 'b.txt')))
        check('图片不搬', not os.path.exists(os.path.join(inbox, '制度文件夹', 'pic.png')))

        write('a.md', '# 甲\n正文一改')
        r2 = dirsync.scan_source(src, limit=10)
        check('改内容：更新 1、其余不变', r2['updated'] == 1 and r2['new'] == 0 and r2['unchanged'] == 1,
              json.dumps(r2, ensure_ascii=False))
        r3 = dirsync.scan_source(src, limit=10)
        check('没变：一个都不搬', r3['copied'] == 0 and r3['unchanged'] == 2,
              json.dumps(r3, ensure_ascii=False))

        print('[3] 改名 / 删除')
        os.rename(os.path.join(nas, '制度/b.txt'), os.path.join(nas, '制度/c.txt'))
        r4 = dirsync.scan_source(src, limit=10)
        check('改名算新增一条', r4['new'] == 1 and r4['removed'] == 1, json.dumps(r4, ensure_ascii=False))
        check('旧名留在清单 removed', '制度/b.txt' in (dirsync.load_manifest(src['id']).get('removed') or {}))
        check('知识库文件没被删', os.path.isfile(os.path.join(inbox, '制度文件夹', '制度', 'b.txt')))

        print('[4] 单轮上限')
        for i in range(5):
            write('批量%d.md' % i, '# 批 %d' % i)
        r5 = dirsync.scan_source(src, limit=2)
        check('limited=True 且剩 3', r5['limited'] and r5['remaining'] == 3 and r5['copied'] == 2,
              json.dumps(r5, ensure_ascii=False))
        r6 = dirsync.scan_source(src, limit=10)
        check('下一轮接着搬完', r6['copied'] == 3, json.dumps(r6, ensure_ascii=False))

        print('[5] 目录浏览')
        b0 = dirsync.browse('')
        check('空路径返回根目录', b0['roots'] == dirsync.ROOTS and b0['dirs'] == [], str(b0))
        b1 = dirsync.browse(nas)
        names = [x['name'] for x in b1['dirs']]
        check('列子目录', '制度' in names, str(names))
        check('子目录带文档数', [x for x in b1['dirs'] if x['name'] == '制度'][0]['files'] == 1, str(b1['dirs']))
        try:
            dirsync.browse('/etc')
            check('越界浏览被拒', False)
        except ValueError as e:
            check('越界浏览被拒', '只能浏览' in str(e), str(e))
        check('根目录可给上一级', b1['parent'] == os.path.realpath(tmp), b1['parent'])

        print('[6] 状态与删除')
        dirsync.scan_many(ids=[src['id']], limit=10)   # 走一遍正式入口，last_scan 才会写进状态
        st = dirsync.status()
        one = [s for s in st['sources'] if s['id'] == src['id']][0]
        check('状态带上次结果', one['last_scan'] and one['last_result'] and one['due'] is False,
              json.dumps(one, ensure_ascii=False)[:200])
        check('改了频率立刻 due', dirsync.update_source(src['id'], recheck_min=1)['recheck_min'] == 1)
        dirsync.remove_source(src['id'])
        check('删除后清单没了', not os.path.exists(os.path.join(dirsync.MAN_DIR, src['id'] + '.json')))
        check('删除后状态为空', dirsync.status()['sources'] == [])
        try:
            dirsync.remove_source('dsnope')
            check('删不存在的源报错', False)
        except ValueError as e:
            check('删不存在的源报错', '没有这个目录' in str(e), str(e))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print('\n== 通过 %d 项 / 失败 %d 项 ==' % (PASS, FAIL))
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
