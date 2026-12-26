#!/usr/bin/env python3
"""S-623 跨设备来源：挂载目录只读拉取、staging、离线保留上次副本、配置校验。"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import remote_sources as rs  # noqa: E402
import storage_root  # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ok   %s' % name)
    else:
        FAIL += 1
        print('  FAIL %s  %s' % (name, detail))


def put(path, text='x'):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    return path


def main():
    tmp = os.path.realpath(tempfile.mkdtemp(prefix='kb-remote-test-'))
    try:
        root = os.path.join(tmp, 'root')
        storage_root.validate_new_root(root)
        storage_root.ensure_layout(root)
        wbdir = os.path.join(tmp, 'nas', '.workbuddy')
        put(os.path.join(wbdir, 'projects', 'p1', 'session-a.jsonl'), '{"type":"message"}\n')
        put(os.path.join(wbdir, 'projects', 'p1', 'notes.txt'), 'not a jsonl')
        put(os.path.join(wbdir, 'settings.ini'), 'not copied')
        dshdir = os.path.join(tmp, 'nas', '.dsh')
        put(os.path.join(dshdir, 'sessions', 'bucket', 'session-1', 'session.v4.jsonl.zstd'), 'zstd')
        put(os.path.join(dshdir, 'sessions', 'bucket', 'session-1', 'other.bin'), 'other')

        c1 = rs.upsert_source(root, {'name': 'NAS WorkBuddy', 'kind': 'workbuddy',
                                     'transport': 'folder', 'path': wbdir})
        c2 = rs.upsert_source(root, {'name': 'NAS DSH', 'kind': 'dsh',
                                     'transport': 'folder', 'path': dshdir})
        check('保存两个来源', len(c2['sources']) == 2, c2)
        r = rs.sync_all(root)
        check('拉取两个来源成功', r['ok'] and all(x['ok'] for x in r['results']), r)
        wh = rs.staged_homes('workbuddy', root)
        dh = rs.staged_homes('dsh', root)
        wb_home_kept = wh[0]
        check('WorkBuddy staging', len(wh) == 1 and os.path.isfile(os.path.join(wh[0], 'projects', 'p1', 'session-a.jsonl')))
        check('WorkBuddy 只拉 jsonl', not os.path.exists(os.path.join(wh[0], 'settings.ini')) and
              not os.path.exists(os.path.join(wh[0], 'projects', 'p1', 'notes.txt')))
        check('DSH staging', len(dh) == 1 and os.path.isfile(os.path.join(
            dh[0], 'sessions', 'bucket', 'session-1', 'session.v4.jsonl.zstd')))
        check('DSH 只留 v4 zstd', not os.path.exists(os.path.join(
            dh[0], 'sessions', 'bucket', 'session-1', 'other.bin')))
        check('staging 在知识根内', wh[0].startswith(root) and dh[0].startswith(root))

        # 远端离线：配置保留、老副本保留、状态写失败
        shutil.rmtree(wbdir)
        r2 = rs.sync_all(root)
        wb_res = [x for x in r2['results'] if x['kind'] == 'workbuddy'][0]
        dsh_res = [x for x in r2['results'] if x['kind'] == 'dsh'][0]
        check('离线来源记失败但不影响其他来源', wb_res['ok'] is False and dsh_res['ok'] is True, r2)
        check('离线时保留上次成功副本', wb_res.get('staged_exists') and rs.staged_homes('workbuddy', root))
        check('离线后配置没有被吞掉', len(rs.load_config(root)['sources']) == 2, rs.load_config(root))
        st = rs.public_status(root)
        wbrow = [x for x in st['sources'] if x['kind'] == 'workbuddy'][0]
        check('状态显示上次错误与副本', '挂载目录不存在' in (wbrow['last'].get('error') or '') and wbrow['staged_exists'], wbrow)

        # SSH 配置校验（不联网）
        s = rs.upsert_source(root, {'name': 'NAS WorkBuddy SSH', 'kind': 'workbuddy',
                                    'transport': 'ssh', 'host': 'nas.local', 'user': 'kevin',
                                    'remote_path': '/vol1/@appdata/workbuddy/.workbuddy', 'port': 22})
        check('SSH 配置可保存', any(x['transport'] == 'ssh' for x in s['sources']), s)
        for bad in ({'name': 'x', 'kind': 'workbuddy', 'transport': 'ssh', 'host': 'bad host', 'remote_path': '/x'},
                    {'name': 'x', 'kind': 'dsh', 'transport': 'folder', 'path': 'relative/path'}):
            try:
                rs._clean_source(bad)
                check('拒绝非法配置', False, bad)
            except ValueError:
                check('拒绝非法配置', True)
        rs.upsert_source(root, delete_id=st['sources'][0]['id'])
        check('删除来源但不删 staging', len(rs.load_config(root)['sources']) == 2 and
              os.path.isdir(wb_home_kept), rs.load_config(root))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print('\n%d passed, %d failed' % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
