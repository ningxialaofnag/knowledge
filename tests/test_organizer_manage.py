#!/usr/bin/env python3
"""A-20 整理库管理回归：浏览统计、手动重分类、重名不覆盖、待确认重试、撤销与边界。"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import organizer  # noqa: E402
import organizer_web  # noqa: E402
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


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    return path


def layout(base, name):
    root = os.path.join(base, name)
    storage_root.validate_new_root(root)
    storage_root.ensure_layout(root)
    return root


def manifest_rows(root):
    p = os.path.join(root, '系统数据', '整理', 'manifest.jsonl')
    return [json.loads(x) for x in open(p, encoding='utf-8') if x.strip()]


def raises(fn, needle=''):
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        return needle in str(e)
    return False


def main():
    tmp = os.path.realpath(tempfile.mkdtemp(prefix='kb-organizer-manage-'))
    old_root = getattr(organizer.config, 'KNOWLEDGE_ROOT', '') if organizer.config else ''
    try:
        root = layout(tmp, '知识根')
        docs = os.path.join(root, '原件库', '我的文档')
        p_other = put(os.path.join(docs, '随手记.md'), '今天天气不错，出去走走。')
        p_plan = put(os.path.join(docs, '数据建设项目可研报告-2022.md'),
                     '# 可研报告\n\n本项目为数据同步项目。')
        p_scan = put(os.path.join(docs, '扫描件-会议记录.pdf'), 'not a real pdf')
        # 两份同名不同内容的 PDF：A 有可用文本，B 暂读不出正文 → 待确认。
        p_contract_a = put(os.path.join(docs, 'A', '合同-2022.pdf'), 'contract-A')
        p_contract_b = put(os.path.join(docs, 'B', '合同-2022.pdf'), 'contract-B')

        r_other = organizer.organize_file(p_other, root=root)
        r_plan = organizer.organize_file(p_plan, root=root)
        r_scan = organizer.organize_file(p_scan, root=root, text='')
        r_ca = organizer.organize_file(p_contract_a, root=root, text='合同 项目 合同')
        r_cb = organizer.organize_file(p_contract_b, root=root, text='')
        check('初始待确认项', r_other['state'] == 'pending' and r_scan['state'] == 'pending'
              and r_cb['state'] == 'pending', (r_other, r_scan, r_cb))
        check('同名 A 自动归类到项目资料', r_ca['content_type'] == '项目资料'
              and r_ca['organized_path'].endswith('合同-2022.pdf'), r_ca)

        s0 = organizer.organization_summary(root=root)
        check('统计包含 5 条且 3 条待确认',
              s0['total'] == 5 and s0['pending'] == 3 and s0['done'] == 2, s0)
        listed = organizer.list_organizations(root=root, state='pending', limit=50)
        check('可按状态筛选待确认', listed['total'] == 3
              and all(x['state'] == 'pending' for x in listed['items']), listed)
        searched = organizer.list_organizations(root=root, q='随手记')
        check('可按文件名检索', searched['total'] == 1
              and searched['items'][0]['doc_id'] == r_other['doc_id'], searched)

        before = len(manifest_rows(root))
        old_other = os.path.join(root, r_other['organized_path'])
        # 手动重分类：待确认 → 会议纪要
        m1 = organizer.reclassify_document(r_other['doc_id'], '会议纪要', root=root)
        new_other = os.path.join(root, m1['record']['organized_path'])
        check('手动归类成功并移出待确认',
              m1['changed'] and m1['record']['state'] == 'done'
              and m1['record']['content_type'] == '会议纪要'
              and m1['record']['organized_path'].startswith('整理库/会议纪要/'), m1)
        check('整理副本移动后存在、旧位置不存在、原件仍在',
              os.path.isfile(new_other) and not os.path.exists(old_other)
              and os.path.isfile(p_other) and m1['record']['manual'] is True)
        check('手动调整追加台账且带撤销栈',
              len(manifest_rows(root)) == before + 1 and m1['record']['undo_depth'] == 1)
        same = organizer.reclassify_document(r_other['doc_id'], '会议纪要', root=root)
        check('重复归到同一类不重复移动或记台账',
              same['changed'] is False and len(manifest_rows(root)) == before + 1, same)
        check('非法大类被拒绝',
              raises(lambda: organizer.reclassify_document(r_other['doc_id'], '乱写的分类', root=root),
                     '固定大类'))

        # 撤销：恢复待确认路径与状态；再撤销应拒绝
        u1 = organizer.undo_document(r_other['doc_id'], root=root)
        check('撤销恢复待确认状态与原路径',
              u1['record']['state'] == 'pending' and u1['record']['content_type'] == ''
              and os.path.isfile(old_other) and not os.path.exists(new_other)
              and u1['record']['undo_depth'] == 0, u1)
        check('没有可撤销时拒绝',
              raises(lambda: organizer.undo_document(r_other['doc_id'], root=root), '没有可撤销'))

        # 连续两次归类后可逐级撤销
        organizer.reclassify_document(r_other['doc_id'], '项目资料', root=root)
        two = organizer.reclassify_document(r_other['doc_id'], '技术资料', root=root)
        check('第二次手动归类保留两级撤销',
              two['record']['content_type'] == '技术资料' and two['record']['undo_depth'] == 2, two)
        back1 = organizer.undo_document(r_other['doc_id'], root=root)
        check('撤销一步回到上一分类',
              back1['record']['content_type'] == '项目资料'
              and back1['record']['state'] == 'done' and back1['record']['undo_depth'] == 1, back1)
        back0 = organizer.undo_document(r_other['doc_id'], root=root)
        check('再撤销一步回到待确认', back0['record']['state'] == 'pending'
              and os.path.isfile(old_other), back0)
        check('待确认时检索不到已归类的旧大类',
              organizer.list_organizations(root=root, category='项目资料',
                                           q='随手记')['total'] == 0)

        # 同名目标已存在：加 (2)，不覆盖原文件
        a_path = os.path.join(root, r_ca['organized_path'])
        a_hash = organizer._sha256(a_path)
        m_cb = organizer.reclassify_document(r_cb['doc_id'], '项目资料', root=root)
        b_path = os.path.join(root, m_cb['record']['organized_path'])
        check('重名手动归类自动加 (2) 且不覆盖原文件',
              m_cb['record']['filename'].endswith(' (2).pdf')
              and m_cb['record']['organized_path'].startswith('整理库/项目资料/2022/')
              and organizer._sha256(a_path) == a_hash
              and organizer._sha256(b_path) == organizer._sha256(p_contract_b), m_cb)
        u_cb = organizer.undo_document(r_cb['doc_id'], root=root)
        check('撤销重名归类回到待确认且 (2) 文件消失',
              u_cb['record']['state'] == 'pending' and not os.path.exists(b_path)
              and os.path.isfile(p_contract_b), u_cb)

        # 待确认重试：正文现在能解析 → 归类成功，并可撤销
        real_read = organizer._read_sample
        organizer._read_sample = lambda path, limit=6000: '会议记录 会议纪要 会议内容'
        try:
            rt = organizer.retry_pending(r_scan['doc_id'], root=root)
            rt_path = os.path.join(root, rt['record']['organized_path'])
            check('重试待确认成功后移出待确认',
                  rt['changed'] and rt['record']['state'] == 'done'
                  and rt['record']['content_type'] == '会议纪要' and os.path.isfile(rt_path)
                  and rt['record']['organized_path'].startswith('整理库/会议纪要/'), rt)
            check('重试成功可撤销', rt['record']['undo_depth'] == 1, rt)
            ur = organizer.undo_document(r_scan['doc_id'], root=root)
            check('撤销重试回到待确认原路径',
                  ur['record']['state'] == 'pending' and os.path.isfile(
                      os.path.join(root, r_scan['organized_path'])), ur)
        finally:
            organizer._read_sample = real_read
        still = organizer.retry_pending(r_other['doc_id'], root=root)
        check('重试仍不确定时保持待确认且不硬塞大类',
              still['changed'] is False and still['still_pending'] is True
              and still['record']['state'] == 'pending'
              and os.path.isfile(old_other), still)

        # 对话整理副本只读，不能在这套接口里改分类/重试/撤销
        put(os.path.join(root, '对话记录', '2026-12-26.json'), json.dumps([
            {'session': 'workbuddy:abc', 'role': 'user', 'text': '怎么整理？',
             'ts': 1798000000000, 'time': '10:00:00'}], ensure_ascii=False))
        organizer.organize_conversations(root=root)
        conv = [r for r in organizer._index(root).values() if r.get('session')][0]
        check('对话副本拒绝手动分类',
              raises(lambda: organizer.reclassify_document(conv['doc_id'], '方案报告', root=root), '对话'))
        check('对话副本拒绝重试',
              raises(lambda: organizer.retry_pending(conv['doc_id'], root=root), '对话'))
        check('对话副本拒绝撤销',
              raises(lambda: organizer.undo_document(conv['doc_id'], root=root), '对话'))
        check('越界整理路径被拒绝',
              raises(lambda: organizer._organized_abs(root, '../原件库/我的文档/随手记.md'), '不在整理库内'))

        # 批量重试：一条变已归类、一条仍待确认；互不影响
        root2 = layout(tmp, '批量根')
        docs2 = os.path.join(root2, '原件库', '我的文档')
        b1 = organizer.organize_file(
            put(os.path.join(docs2, '扫描件-会议记录.pdf'), 'scan-b1'), root=root2, text='')
        b2 = organizer.organize_file(
            put(os.path.join(docs2, '随手笔记.md'), '今天天气不错。'), root=root2)
        organizer._read_sample = lambda path, limit=6000: '会议记录 会议纪要 会议内容'
        try:
            batch = organizer.retry_all_pending(root=root2)
            s2 = organizer.organization_summary(root=root2)
            check('批量重试分别计数', batch['tried'] == 2 and batch['done'] == 1
                  and batch['pending'] == 1 and batch['errors'] == 0, batch)
            check('批量重试后剩余数量准确',
                  s2['pending'] == 1 and s2['done'] == 1, s2)
            rec1 = organizer._index(root2)[b1['doc_id']]
            rec2 = organizer._index(root2)[b2['doc_id']]
            check('批量重试把可确定的移出待确认、仍不确定的保留',
                  rec1['state'] == 'done' and rec2['state'] == 'pending', (rec1, rec2))
        finally:
            organizer._read_sample = real_read

        # HTTP 接口：list / 手动分类 / 撤销 / 参数错误
        from flask import Flask
        api = Flask(__name__)
        organizer_web.register(api)
        organizer.config.KNOWLEDGE_ROOT = root
        try:
            c = api.test_client()
            j = c.get('/api/organized/summary').get_json()
            check('接口汇总可用', j.get('ok') is True and j.get('total', 0) >= 6, j)
            j = c.get('/api/organized/list?state=pending').get_json()
            check('接口列表可筛选', j.get('ok') is True
                  and all(x['state'] == 'pending' for x in j.get('items', [])), j)
            r = c.post('/api/organized/reclassify',
                       json={'doc_id': r_other['doc_id'], 'category': '其他'})
            j = r.get_json()
            check('接口手动分类', r.status_code == 200 and j.get('ok') is True
                  and j.get('record', {}).get('content_type') == '其他', j)
            r = c.post('/api/organized/undo', json={'doc_id': r_other['doc_id']})
            j = r.get_json()
            check('接口撤销', r.status_code == 200 and j.get('ok') is True
                  and j.get('record', {}).get('state') == 'pending', j)
            r = c.post('/api/organized/reclassify',
                       json={'doc_id': r_other['doc_id'], 'category': '非法类'})
            check('接口非法参数返回 400', r.status_code == 400
                  and r.get_json().get('ok') is False)
            r = c.post('/api/organized/retry', json={'all': True})
            j = r.get_json()
            check('接口批量重试返回计数', r.status_code == 200 and j.get('ok') is True
                  and 'tried' in j and 'remaining' in j, j)
        finally:
            organizer.config.KNOWLEDGE_ROOT = old_root
    finally:
        if organizer.config:
            organizer.config.KNOWLEDGE_ROOT = old_root
        shutil.rmtree(tmp, ignore_errors=True)

    print('\n%d passed, %d failed' % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
