#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S-622：多 WorkBuddy / 多 DSH 会话的来源身份、改名备注与整理副本。"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import config  # noqa: E402
import conv_labels  # noqa: E402
import conv_origins  # noqa: E402
import conv_sources  # noqa: E402
import dsh_conv_sync as dsh  # noqa: E402
import organizer  # noqa: E402
import remote_sources as rs  # noqa: E402
import wb_conv_export as wbx  # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ok   %s' % name)
    else:
        FAIL += 1
        print('  FAIL %s  %s' % (name, detail))


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    return path


def wb_message(role, text, ts):
    return json.dumps({'type': 'message', 'role': role, 'content': text,
                       'timestamp': ts}, ensure_ascii=False)


def make_wb_home(home, sid, rows):
    path = os.path.join(home, 'projects', 'p1', sid + '.jsonl')
    put(path, '\n'.join(rows) + '\n')
    os.makedirs(home, exist_ok=True)
    con = sqlite3.connect(os.path.join(home, 'workbuddy.db'))
    try:
        con.execute('create table if not exists sessions (id text primary key, title text, cwd text, model text, created_at text)')
        con.execute('insert or replace into sessions (id,title,cwd,model,created_at) values (?,?,?,?,?)',
                    (sid, '同名会话', '/tmp', 'm', '2026-12-26'))
        con.commit()
    finally:
        con.close()
    return path


def dsh_events(ts):
    return [
        {'type': 'user/message', 'seq': 1, 'time': ts,
         'data': {'content': [{'type': 'text', 'text': '同名问题'}],
                  'source': {'kind': 'user'}}},
        {'type': 'assistant/message', 'seq': 2, 'time': ts + 1000,
         'data': {'message': {'content': [{'type': 'text', 'text': '同名回答'}]}}},
    ]


def main():
    tmp = os.path.realpath(tempfile.mkdtemp(prefix='kb-conv-labels-'))
    old = {
        'conv': config.CONV_DIR,
        'root': getattr(config, 'KNOWLEDGE_ROOT', ''),
        'dsh_home': dsh.DSH_HOME,
        'dsh_sessions': dsh.SESSIONS_DIR,
        'dsh_conv': dsh.CONV_DIR,
        'read_events': dsh.read_session_events,
        'wb_state': wbx.STATE,
    }
    try:
        root = os.path.join(tmp, 'root')
        os.makedirs(os.path.join(root, '对话记录'), exist_ok=True)
        config.KNOWLEDGE_ROOT = root
        config.CONV_DIR = os.path.join(root, '对话记录')
        wbx.STATE = os.path.join(tmp, 'wb_conv_state.json')
        conv_sources._cache.update({'sig': None, 'data': None})

        print('\n== 来源身份与改名备注的持久化 ==')
        home_a = os.path.join(tmp, 'mac', '.workbuddy')
        home_b = os.path.join(tmp, 'mac', '.workbuddy-ai')
        oa = conv_origins.workbuddy_origin(home_a)
        ob = conv_origins.workbuddy_origin(home_b)
        check('两个本机 WorkBuddy 来源 id 不同', oa['id'] != ob['id'], (oa, ob))
        check('来源身份稳定', oa == conv_origins.workbuddy_origin(home_a))
        check('来源显示名能区分版本',
              '老版' in oa['label'] and 'AI 新版' in ob['label'], (oa, ob))
        key = conv_labels.make_key(oa['id'], 'xiaomi:aaaaaaaa')
        rec = conv_labels.save_entry(oa['id'], 'xiaomi:aaaaaaaa', '老方的预算讨论', '这台 Mac 上的初稿')
        check('保存自定义名与备注', rec['display_name'] == '老方的预算讨论' and rec['note'] == '这台 Mac 上的初稿', rec)
        check('配置在知识根内', os.path.isfile(os.path.join(
            root, '系统数据', 'config', 'conversation_labels.json')))
        check('再读一致', conv_labels.get(oa['id'], 'xiaomi:aaaaaaaa')['display_name'] == '老方的预算讨论')
        check('其它来源不受影响', conv_labels.get(ob['id'], 'xiaomi:aaaaaaaa')['display_name'] == '')
        try:
            conv_labels.save_entry(oa['id'], 'xiaomi:aaaaaaaa', 'x' * 121)
            check('拒绝过长的显示名', False)
        except ValueError:
            check('拒绝过长的显示名', True)
        cleared = conv_labels.save_entry(oa['id'], 'xiaomi:aaaaaaaa', '', '')
        check('清空后删除记录', key not in conv_labels.load(root)['items'] and not cleared['display_name'])

        print('\n== 两个 WorkBuddy 同名会话不互相覆盖 ==')
        sid = '12345678-1234-4234-8234-123456789abc'
        ts = 1798000000000
        make_wb_home(home_a, sid, [wb_message('user', '同一句问题', ts),
                                   wb_message('assistant', '同一句回答', ts + 1000)])
        make_wb_home(home_b, sid, [wb_message('user', '同一句问题', ts),
                                   wb_message('assistant', '同一句回答', ts + 1000)])
        r1 = wbx.run(dry_run=False, verbose=False, homes=[home_a, home_b])
        check('两个来源各 2 条都保留', r1['added'] == 4, r1)
        day = datetime.fromtimestamp(ts / 1000).strftime('%Y-%m-%d')
        rows1 = json.load(open(os.path.join(config.CONV_DIR, day + '.json'), encoding='utf-8'))
        check('每条消息带来源 id', {m.get('origin_id') for m in rows1} == {oa['id'], ob['id']}, rows1)
        alias = conv_labels.save_entry(oa['id'], 'xiaomi:' + sid[:8], '老版里的预算讨论', '来自 Mac 老版')
        r2 = wbx.run(dry_run=False, verbose=False, homes=[home_a, home_b])
        check('重复同步不新增、不丢改名', r2['added'] == 0 and conv_labels.get(
            oa['id'], 'xiaomi:' + sid[:8])['display_name'] == '老版里的预算讨论', r2)
        with open(os.path.join(home_a, 'projects', 'p1', sid + '.jsonl'), 'a', encoding='utf-8') as f:
            f.write(wb_message('user', '老版新说的一句', ts + 5000) + '\n')
        r3 = wbx.run(dry_run=False, verbose=False, homes=[home_a, home_b])
        check('新增消息仍沿用原来源身份', r3['added'] == 1, r3)
        rows2 = json.load(open(os.path.join(config.CONV_DIR, day + '.json'), encoding='utf-8'))
        check('改名后重同步仍保留', conv_labels.get(oa['id'], 'xiaomi:' + sid[:8])['display_name'] == '老版里的预算讨论')
        check('新增消息也带来源', any(m.get('text') == '老版新说的一句' and m.get('origin_id') == oa['id'] for m in rows2))

        # 旧 md 路径导入的消息没有来源字段：按能唯一对应的 session 补身份，不新增消息。
        sid_u = '87654321-1234-4234-8234-123456789abc'
        ts_u = ts + 20000
        make_wb_home(home_a, sid_u, [wb_message('user', '唯一会话里的问题', ts_u),
                                     wb_message('assistant', '唯一会话里的回答', ts_u + 1000)])
        legacy = {'session': 'xiaomi:' + sid_u[:8], 'seq': 777, 'role': 'user',
                  'time': '10:10:00', 'ts': ts_u - 5000, 'text': '旧导出的同一会话'}
        rows_legacy = json.load(open(os.path.join(config.CONV_DIR, day + '.json'), encoding='utf-8'))
        rows_legacy.append(legacy)
        with open(os.path.join(config.CONV_DIR, day + '.json'), 'w', encoding='utf-8') as f:
            json.dump(rows_legacy, f, ensure_ascii=False)
        r4 = wbx.run(dry_run=False, verbose=False, homes=[home_a, home_b])
        rows3 = json.load(open(os.path.join(config.CONV_DIR, day + '.json'), encoding='utf-8'))
        lg = [m for m in rows3 if m.get('seq') == 777]
        check('旧导出消息能唯一归属时补来源身份',
              r4.get('legacy_origins') == 1 and lg and lg[0].get('origin_id') == oa['id'],
              (r4, lg))
        check('补来源不新增重复消息', r4.get('added') == 2, r4)
        r5 = wbx.run(dry_run=False, verbose=False, homes=[home_a, home_b])
        check('来源映射未变时不重复扫描补写', r5.get('legacy_origins') == 0 and r5.get('added') == 0, r5)

        print('\n== 对话详情：按来源列出会话并可改名 ==')
        d = conv_sources.detail(day)
        ss = d.get('sessions') or []
        check('同一天列出三个来源会话（两来源同名 + 一个唯一会话）', len(ss) == 3, ss)
        one_a = [s for s in ss if s['origin_id'] == oa['id'] and s['session'] == 'xiaomi:' + sid[:8]]
        one_b = [s for s in ss if s['origin_id'] == ob['id']]
        check('两个同名会话互不混淆且计数正确',
              len(one_a) == 1 and len(one_b) == 1 and one_a[0]['count'] == 3 and one_b[0]['count'] == 2, ss)
        check('只有改名的来源显示自定义名与备注',
              one_a[0]['display_name'] == '老版里的预算讨论' and one_a[0]['note'] == '来自 Mac 老版'
              and one_b[0]['display_name'] == '' and one_b[0]['note'] == '', ss)
        check('消息带来源显示名', all(m.get('origin_label') for m in d['messages']))
        check('详情不影响 summary 缓存口径', conv_sources.summarize()['total'] == len(rows3))

        print('\n== 整理副本跟随改名，原件不动 ==')
        orig_json = os.path.join(config.CONV_DIR, day + '.json')
        before_json = open(orig_json, 'rb').read()
        before_src = open(os.path.join(home_a, 'projects', 'p1', sid + '.jsonl'), 'rb').read()
        org1 = organizer.organize_conversations(root=root)
        check('整理出三个来源会话副本', org1.get('sessions') == 3, org1)
        folder = os.path.join(root, '整理库', '对话记录', 'WorkBuddy',
                              str(datetime.fromtimestamp(ts / 1000).year))
        names = sorted(x for x in os.listdir(folder) if x.endswith('.md'))
        check('三份副本文件存在', len(names) == 3, names)
        custom_name = [x for x in names if '老版里的预算讨论' in x]
        check('自定义显示名进入整理副本文件名', len(custom_name) == 1, names)
        if custom_name:
            body = open(os.path.join(folder, custom_name[0]), encoding='utf-8').read()
            check('整理副本含来源与备注', 'WorkBuddy 老版（这台 Mac）' in body and '来自 Mac 老版' in body, body[:400])
        org2 = organizer.organize_conversations(root=root)
        check('重复整理幂等', org2.get('sessions') == 0 and org2.get('skipped') == 3, org2)
        conv_labels.save_entry(oa['id'], 'xiaomi:' + sid[:8], '老版预算（新名）', '第二次备注')
        org3 = organizer.organize_conversations(root=root)
        names3 = sorted(x for x in os.listdir(folder) if x.endswith('.md'))
        check('改名只更新对应会话副本', org3.get('sessions') == 1 and len(names3) == 3, (org3, names3))
        check('旧自定义名文件被新名替换', not any('老版里的预算讨论' in x for x in names3) and
              any('老版预算（新名）' in x for x in names3), names3)
        check('原件 JSON 与 WorkBuddy 原件未改',
              open(orig_json, 'rb').read() == before_json and
              open(os.path.join(home_a, 'projects', 'p1', sid + '.jsonl'), 'rb').read() == before_src)
        conv_labels.save_entry(oa['id'], 'xiaomi:' + sid[:8], '', '')
        org4 = organizer.organize_conversations(root=root)
        names4 = sorted(x for x in os.listdir(folder) if x.endswith('.md'))
        check('清空自定义名恢复默认整理文件名', org4.get('sessions') == 1 and
              not any('老版预算（新名）' in x for x in names4) and len(names4) == 3, (org4, names4))

        # 补来源后与已有本机消息完全相同的旧副本：去重，不留下两条。
        # 同时模拟从 2.0.27 升级：来源映射签名相同，但回填规则版本较旧，
        # 必须按新规则重跑一次，不能因签名相同跳过。
        wb_prev = json.load(open(wbx.STATE, encoding='utf-8'))
        wb_prev.pop('origins_backfill_version', None)
        with open(wbx.STATE, 'w', encoding='utf-8') as f:
            json.dump(wb_prev, f, ensure_ascii=False)
        rows_dup = json.load(open(os.path.join(config.CONV_DIR, day + '.json'), encoding='utf-8'))
        orig_u = [m for m in rows_dup if m.get('session') == 'xiaomi:' + sid_u[:8]
                  and m.get('origin_id') == oa['id'] and m.get('role') == 'user'][0]
        dup = dict(orig_u)   # 模拟 2.0.27 的结果：两条都已经带同一 origin
        rows_dup.append(dup)
        with open(os.path.join(config.CONV_DIR, day + '.json'), 'w', encoding='utf-8') as f:
            json.dump(rows_dup, f, ensure_ascii=False)
        up2, rem2, _sig2 = wbx._backfill_legacy([home_a, home_b])
        rows_after = json.load(open(os.path.join(config.CONV_DIR, day + '.json'), encoding='utf-8'))
        keys_after = [(m.get('session'), m.get('seq'), str(m.get('origin_id') or '')) for m in rows_after]
        check('补来源合并同一句旧副本而不留重复',
              up2 == 0 and rem2 == 1 and len(keys_after) == len(set(keys_after)), (up2, rem2, len(keys_after)))
        check('去重只去掉旧副本，唯一消息仍在',
              len(rows_after) == len(rows3) and any(m.get('seq') == 777 for m in rows_after), len(rows_after))

        # 旧“历史归档”整理副本在来源合并后清理掉，不能留两份 Markdown。
        root_stale = os.path.join(tmp, 'stale-root')
        conv_stale = os.path.join(root_stale, '对话记录')
        os.makedirs(conv_stale)
        config.KNOWLEDGE_ROOT = root_stale
        config.CONV_DIR = conv_stale
        sp = os.path.join(conv_stale, day + '.json')
        row_old = {'session': 'xiaomi:deadbeef', 'seq': 1, 'role': 'user', 'time': '10:00:00',
                   'ts': ts, 'text': '旧的同一会话'}
        row_new = {'session': 'xiaomi:deadbeef', 'seq': 2, 'role': 'assistant', 'time': '10:01:00',
                   'ts': ts + 60000, 'text': '本机新记录', 'origin_id': 'wb-local:test',
                   'origin_label': '测试本机'}
        with open(sp, 'w', encoding='utf-8') as f:
            json.dump([row_old, row_new], f, ensure_ascii=False)
        so1 = organizer.organize_conversations(root=root_stale)
        s_folder = os.path.join(root_stale, '整理库', '对话记录', 'WorkBuddy',
                                str(datetime.fromtimestamp(ts / 1000).year))
        s_names1 = [x for x in os.listdir(s_folder) if x.endswith('.md')]
        row_old['origin_id'] = 'wb-local:test'
        row_old['origin_label'] = '测试本机'
        with open(sp, 'w', encoding='utf-8') as f:
            json.dump([row_old, row_new], f, ensure_ascii=False)
        so2 = organizer.organize_conversations(root=root_stale)
        s_names2 = [x for x in os.listdir(s_folder) if x.endswith('.md')]
        check('同一会话合并后只留一份整理副本',
              so1.get('groups') == 2 and len(s_names1) == 2 and so2.get('groups') == 1
              and len(s_names2) == 1 and so2.get('stale_removed') == 1, (so1, so2, s_names1, s_names2))
        config.KNOWLEDGE_ROOT = root
        config.CONV_DIR = os.path.join(root, '对话记录')

        print('\n== DSH：本机 + 跨设备同名会话分开 ==')
        conv2 = os.path.join(tmp, 'dsh-conv')
        os.makedirs(conv2)
        old_conv = config.CONV_DIR
        old_dsh_conv = dsh.CONV_DIR
        config.CONV_DIR = conv2
        dsh.CONV_DIR = conv2
        local_dsh = os.path.join(tmp, 'mac', '.dsh')
        remote_dir = os.path.join(tmp, 'nas', '.dsh')
        sess_sid = 'session-abcdef123456'
        lpath = put(os.path.join(local_dsh, 'sessions', 'bucket', sess_sid, 'session.v4.jsonl.zstd'), 'dummy')
        rpath = put(os.path.join(remote_dir, 'sessions', 'bucket', sess_sid, 'session.v4.jsonl.zstd'), 'dummy')
        src = rs.upsert_source(root, {'name': 'NAS 的 DSH', 'kind': 'dsh',
                                      'transport': 'folder', 'path': remote_dir})
        rid = next(s['id'] for s in src['sources'] if s['kind'] == 'dsh')
        sr = rs.sync_all(root, ids=[rid])
        check('远程 DSH staging 拉取成功', sr.get('ok') and sr['results'][0]['files'] == 1, sr)
        remote_stage = os.path.join(rs.source_stage(root, rs.load_config(root)['sources'][-1]), 'home')
        remote_file = os.path.join(remote_stage, 'sessions', 'bucket', sess_sid, 'session.v4.jsonl.zstd')
        dsh.DSH_HOME = local_dsh
        dsh.SESSIONS_DIR = os.path.join(local_dsh, 'sessions')
        ts2 = 1798100000000
        events = {os.path.realpath(lpath): dsh_events(ts2),
                  os.path.realpath(remote_file): dsh_events(ts2)}
        dsh.read_session_events = lambda p: events.get(os.path.realpath(p), [])
        dsh.iter_session_events = lambda p: events.get(os.path.realpath(p), [])
        dsh.STATE = os.path.join(tmp, 'dsh_state.json')
        state = {'sessions': {}, 'chunks': {}, 'bus_seen': 0}
        touched, newn = dsh.sync_sessions(state, verbose=False)
        check('本机与 NAS 的同名 DSH 会话都保留', newn == 4, (newn, touched, state))
        day2 = datetime.fromtimestamp(ts2 / 1000).strftime('%Y-%m-%d')
        arr = json.load(open(os.path.join(conv2, day2 + '.json'), encoding='utf-8'))
        ids = {m.get('origin_id') for m in arr}
        check('DSH 消息区分本机与 NAS 来源', len(arr) == 4 and len(ids) == 2, (len(arr), ids))
        check('NAS 来源显示用户起的名字', conv_labels.annotate_detail(list(arr), root=root) and
              any(m['origin_id'] == 'rs:' + rid and m['origin_label'] == 'NAS 的 DSH' for m in arr), arr[:1])
        check('DSH 状态按来源分开记录', any(k.startswith('rs:' + rid + ':') for k in state['sessions']), state['sessions'])
        _, newn2 = dsh.sync_sessions(state, verbose=False)
        check('DSH 重复同步不重复', newn2 == 0, newn2)
        # 历史归档：唯一能对应到来源的补身份；本机/远端同名无法判断的不猜。
        put(os.path.join(local_dsh, 'sessions', 'bucket', 'session-unique000001',
                         'session.v4.jsonl.zstd'), 'dummy')
        arr.append({'session': 'dsh:unique000001', 'seq': 99, 'role': 'user',
                    'time': '10:00:00', 'ts': ts2, 'text': '历史本机会话'})
        arr.append({'session': 'dsh:abcdef123456', 'seq': 100, 'role': 'user',
                    'time': '10:00:00', 'ts': ts2, 'text': '同名历史会话'})
        ru = __import__('rag_utils')
        ru.write_json(os.path.join(conv2, day2 + '.json'), arr)
        nb = dsh.backfill_origins(state, verbose=False)
        arr2 = json.load(open(os.path.join(conv2, day2 + '.json'), encoding='utf-8'))
        hist = [m for m in arr2 if m.get('seq') == 99]
        amb = [m for m in arr2 if m.get('seq') == 100]
        check('历史 DSH 消息能唯一归属时补来源',
              nb == 1 and hist and hist[0].get('origin_id') == conv_origins.dsh_origin(local_dsh)['id'], (nb, hist))
        check('无法判断归属的历史同名会话不猜来源', amb and not amb[0].get('origin_id'), amb)
        check('来源回填只执行一次', dsh.backfill_origins(state, verbose=False) == 0)
        # 2.0.89 曾把 bucket 之类目录名当来源软件写入 app_label；回填要清掉
        arr2 = json.load(open(os.path.join(conv2, day2 + '.json'), encoding='utf-8'))
        for m in arr2:
            if str(m.get('session') or '').startswith('dsh:'):
                m['app_label'] = 'bucket'
        ru.write_json(os.path.join(conv2, day2 + '.json'), arr2)
        ncl = dsh.backfill_app_labels(state, verbose=False)
        arr3 = json.load(open(os.path.join(conv2, day2 + '.json'), encoding='utf-8'))
        check('回填来源软件时清掉旧版写错的假软件名',
              ncl >= 1 and arr3 and all(not m.get('app_label') for m in arr3
                                        if str(m.get('session') or '').startswith('dsh:')),
              (ncl, arr3[:1]))
        config.CONV_DIR = old_conv
        dsh.CONV_DIR = old_dsh_conv

        print('\n== 改名接口 ==')
        import conv_sync as cs
        from flask import Flask
        app = Flask(__name__)
        cs.register(app)
        client = app.test_client()
        resp = client.post('/api/conv/session_meta', json={
            'origin_id': oa['id'], 'session': 'xiaomi:' + sid[:8],
            'display_name': '接口保存的名字', 'note': '接口备注'})
        body = resp.get_json()
        check('POST 保存成功', resp.status_code == 200 and body.get('ok') and
              body['item']['display_name'] == '接口保存的名字', (resp.status_code, body))
        check('接口同时更新整理副本', (body.get('organize') or {}).get('ok') is not False, body.get('organize'))
        g = client.get('/api/conv/session_meta', query_string={
            'origin_id': oa['id'], 'session': 'xiaomi:' + sid[:8]}).get_json()
        check('GET 读回改名和备注', g['item']['display_name'] == '接口保存的名字' and g['item']['note'] == '接口备注', g)
        bad = client.post('/api/conv/session_meta', json={
            'origin_id': oa['id'], 'session': 'xiaomi:' + sid[:8], 'display_name': 'x' * 200})
        check('过长显示名返回 400', bad.status_code == 400 and not bad.get_json().get('ok'), (bad.status_code, bad.get_json()))

        print('\n== 远程来源改名后旧消息显示新来源名 ==')
        changed = rs.upsert_source(root, {'id': rid, 'name': '张工电脑 DSH',
                                          'kind': 'dsh', 'transport': 'folder', 'path': remote_dir})
        check('远程来源改名成功', any(s['name'] == '张工电脑 DSH' for s in changed['sources']))
        ann = conv_labels.annotate_detail([{'session': 'dsh:abcdef123456', 'origin_id': 'rs:' + rid,
                                            'origin_label': 'NAS 的 DSH', 'role': 'user', 'text': 'x'}], root=root)
        check('旧消息用远程来源当前名字显示', ann and ann[0]['origin_label'] == '张工电脑 DSH', ann)
    finally:
        config.CONV_DIR = old['conv']
        config.KNOWLEDGE_ROOT = old['root']
        dsh.DSH_HOME = old['dsh_home']
        dsh.SESSIONS_DIR = old['dsh_sessions']
        dsh.CONV_DIR = old['dsh_conv']
        dsh.read_session_events = old['read_events']
        wbx.STATE = old['wb_state']
        conv_sources._cache.update({'sig': None, 'data': None})
        shutil.rmtree(tmp, ignore_errors=True)

    print('\n%d passed, %d failed' % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
