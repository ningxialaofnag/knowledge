#!/usr/bin/env python3
"""tests/test_fileops.py — 文档管理的「文件操作」层（目录树 / 加 / 改名 / 移动）。

用户口径（2026-12-06）：文档管理主要解决知识库文档的**添加和删除**，
添加要能拖拽、能整文件夹传、能单个文件传；操作对象是文件，不是文件内容。

这一组钉住五件事：
  1. norm(): 绝对路径、``..``、反斜杠一律归一或被拒
  2. mkdir / rename / move / save_uploads 在临时库里真的落地，且不覆盖同名文件
  3. list_dir 返回目录（递归文件数）在前、文件在后，状态字段齐全
  4. 移动不能把目录塞进自己或自己的子目录
  5. 目录级改名的 retag 会同步知识页里的 source（不重新解析）

所有写操作都在临时目录里做，绝不碰真实 sources/workdocs。

跑法：./venv/bin/python tests/test_fileops.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import config          # noqa: E402
import fileops as fo   # noqa: E402
import docindex as di  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    tmp = tempfile.mkdtemp(prefix='fileops-')
    old_root, old_kp, old_data = fo.ROOT, config.KPAGE_DIR, config.DATA_DIR
    old_di_root = di.ROOT
    old_status = fo.status_map
    old_di_status = di.status_map
    fo.ROOT = tmp
    # 列目录现在读 docindex 的快照：测试也把它指到临时目录，并清掉快照
    di.ROOT = tmp
    di._snap.update({'ts': 0.0, 'dirs': {}, 'files': {}, 'total': 0, 'size': 0})
    kp = os.path.join(tmp, 'kpages')
    os.makedirs(kp)
    config.KPAGE_DIR = kp
    config.DATA_DIR = tmp
    fo.status_map = lambda: {}
    di.status_map = lambda force=False: {}
    try:
        # 1. 路径归一
        check('norm 去 ./', fo.norm('./a/b.docx') == 'a/b.docx')
        check('norm 反斜杠', fo.norm('a\\b.docx') == 'a/b.docx')
        for bad in ('../etc/passwd', 'a/../../b', '/etc/passwd'):
            try:
                fo.norm(bad)
                check(f'拒绝 {bad}', False, '没报错')
            except ValueError:
                check(f'拒绝 {bad}', True)

        # 2. 目录 + 上传 + 改名 + 移动
        fo.mkdir('项目A')
        check('mkdir 落地', os.path.isdir(os.path.join(tmp, '项目A')))
        try:
            fo.mkdir('项目A')
            check('重复 mkdir 被拒', False)
        except ValueError:
            check('重复 mkdir 被拒', True)

        r = fo.save_uploads([('项目A/说明.md', b'# hello'), ('项目A/子目录/x.txt', b'x')])
        check('上传保存 2 个', len(r['saved']) == 2, str(r))
        check('保留子目录层级', os.path.isfile(os.path.join(tmp, '项目A', '子目录', 'x.txt')))
        r = fo.save_uploads([('项目A/说明.md', b'# changed')])
        check('同名不同内容被拒', len(r['rejected']) == 1, str(r['rejected']))
        r = fo.save_uploads([('项目A/说明.md', b'# hello')])
        check('同名同内容跳过', r['saved'] and r['saved'][0].get('skipped'), str(r))
        r = fo.save_uploads([('项目A/bad.exe', b'x')])
        check('非法扩展名被拒', len(r['rejected']) == 1, str(r['rejected']))
        r = fo.save_uploads([('../../escape.md', b'x')])
        check('上传路径穿越被拒', len(r['rejected']) == 1, str(r['rejected']))

        r = fo.rename('项目A/说明.md', '介绍.md')
        check('重命名返回新路径', r['new'] == '项目A/介绍.md', str(r))
        check('旧名没了', not os.path.exists(os.path.join(tmp, '项目A', '说明.md')))
        try:
            fo.rename('项目A/介绍.md', '../x.md')
            check('改名拒绝穿越', False)
        except ValueError:
            check('改名拒绝穿越', True)

        fo.mkdir('归档')
        r = fo.move(['项目A/介绍.md'], '归档')
        check('移动成功', len(r['moved']) == 1, str(r))
        check('文件在目标目录', os.path.isfile(os.path.join(tmp, '归档', '介绍.md')))
        try:
            fo.move(['项目A'], '项目A/子目录')
            check('不能移进自己子目录', len(fo.move(['项目A'], '项目A/子目录')['failed']) == 1, '没报错')
        except ValueError:
            check('不能移进自己子目录', True)

        # 3. 列目录
        d = fo.list_dir('项目A')
        check('目录列表里有子目录', [x['name'] for x in d['dirs']] == ['子目录'], str(d['dirs']))
        check('文件带状态字段', all(k in f for f in d['files'] for k in ('path', 'status', 'size_text')),
              str(d['files'][:1]))
        di._snap.update({'ts': 0.0})
        di.ensure_snapshot(block=True)
        root = fo.list_dir('')
        check('根目录含 3 个文件夹', len(root['dirs']) == 3, str([x['name'] for x in root['dirs']]))
        # 项目A 下还有 子目录/x.txt，根目录递归合计 2 个文件
        check('递归文件数正确', root['dir_files'] == 2, str(root.get('dir_files')))
        check('面包屑第一级是文档库', root['trail'][0]['name'] == '文档库', str(root['trail']))
        check('子目录面包屑', [t['name'] for t in d['trail']] == ['文档库', '项目A'], str(d['trail']))

        # 3b. 整棵目录树：一次给全量，左侧才能「永远保留、只换高亮」
        #     用户 2026-12-06 的抱怨：点一层目录，左边菜单就被换成这一层，上层全没了。
        tree = di.tree()
        paths = {r[0] for r in tree['dirs']}
        check('目录树含根 + 两层子目录', {'', '项目A', '项目A/子目录', '归档'} <= paths,
              str(sorted(paths)))
        row = next((r for r in tree['dirs'] if r[0] == '项目A'), None)
        check('目录树带递归文件数', row and row[2] == 1, str(row))
        check('目录树总数一致', tree['total_files'] == 2, str(tree['total_files']))

        # 4. 目录改名：知识页 source 跟着改
        kpage = {'id': 'k1', 'title': 'x', 'source': '项目A/介绍.md', 'source_name': '介绍.md'}
        with open(os.path.join(kp, 'k1.json'), 'w', encoding='utf-8') as f:
            json.dump(kpage, f, ensure_ascii=False)
        fo.rename('项目A', '项目B')
        n = fo._retag_kpages('项目A/介绍.md', '项目B/介绍.md')
        check('知识页 source 已同步', n == 1, str(n))
        with open(os.path.join(kp, 'k1.json'), encoding='utf-8') as f:
            got = json.load(f)
        check('知识页新路径正确', got['source'] == '项目B/介绍.md' and got['source_name'] == '介绍.md',
              str(got.get('source')))

        # 5. 状态映射合并
        smap_fake = {'项目B/子目录/x.txt': {'status': 'completed', 'progress': 100,
                                                  'size': 1, 'size_text': '1 B',
                                                  'kpage': {'id': 'k1', 'title': 'x'},
                                                  'updated': '2026-12-06 10:00', 'ingested': True}}
        di.status_map = lambda force=False: smap_fake
        fo.status_map = lambda: smap_fake
        d = fo.list_dir('项目B/子目录')
        f0 = next((x for x in d['files'] if x['name'] == 'x.txt'), None)
        check('状态从索引合并过来', f0 and f0['status'] == 'completed', str(f0))
        check('知识页关联带出来', f0 and f0.get('kpage', {}).get('id') == 'k1', str(f0))
    finally:
        fo.status_map = old_status
        di.status_map = old_di_status
        fo.ROOT = old_root
        di.ROOT = old_di_root
        di._snap.update({'ts': 0.0, 'dirs': {}, 'files': {}, 'total': 0, 'size': 0})
        config.KPAGE_DIR = old_kp
        config.DATA_DIR = old_data
        shutil.rmtree(tmp, ignore_errors=True)

    # 6. 接口层：路径穿越直接 400，不碰磁盘
    import app as app_mod
    c = app_mod.app.test_client()
    check('list 拒绝穿越', c.get('/api/fs/list?path=../etc').status_code == 400)
    check('mkdir 拒绝穿越',
          c.post('/api/fs/mkdir', json={'path': '../etc/x'}).status_code == 400)
    check('rename 拒绝穿越',
          c.post('/api/fs/rename', json={'path': '../x', 'name': 'y'}).status_code == 400)
    r = c.get('/api/fs/tree')
    check('tree 接口 200', r.status_code == 200, r.status_code)
    body = r.get_json() or {}
    check('tree 接口返回目录行', body.get('ok') and isinstance(body.get('dirs'), list)
          and len(body['dirs']) > 0, str(body)[:120])

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        return 1
    print('all passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
