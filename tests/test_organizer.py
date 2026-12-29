#!/usr/bin/env python3
"""S-617 整理副本回归：固定大类/年份、原件不动、同内容去重、重名、待确认、对话整理。"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import organizer  # noqa: E402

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


def main():
    tmp = os.path.realpath(tempfile.mkdtemp(prefix='kb-organizer-test-'))
    try:
        root = os.path.join(tmp, '知识根')
        _ = organizer._root(root)
        # 用根布局接口建目录
        import storage_root
        storage_root.validate_new_root(root)
        storage_root.ensure_layout(root)
        docs = os.path.join(root, '原件库', '我的文档')
        p_plan = put(os.path.join(docs, '附件1-数据同步与调度建设项目可研报告-2022.md'),
                     '# 可研报告\n\n本项目为数据同步项目。')
        p_std = put(os.path.join(docs, '新型储能项目管理规范-2026.md'),
                    '# 新型储能项目管理规范\n\n本规范规定了储能项目管理要求。')
        p_meet = put(os.path.join(docs, '会议纪要-2026-11.md'),
                     '# 会议纪要\n\n会议讨论了年度计划。')
        p_chat = put(os.path.join(docs, '2026-12-26 项目讨论.md'),
                     '# 对话\n\n用户：这个项目怎么办？\n助手：按计划推进。')
        p_other = put(os.path.join(docs, '随手记.md'), '今天天气不错，出去走走。')
        p_scan = put(os.path.join(docs, '扫描件-会议记录.pdf'), 'not a real pdf')
        p_dup = put(os.path.join(docs, '附件1-数据同步与调度建设项目可研报告-2022-副本.md'),
                    '# 可研报告\n\n本项目为数据同步项目。')
        p_same_name = put(os.path.join(root, '原件库', '2026-12',
                                        '新型储能项目管理规范-2026.md'),
                          '# 另一个同名但不同内容\n\n不是同一个文件。')

        r1 = organizer.organize_file(p_plan, root=root)
        check('方案报告分类', r1['content_type'] == '方案报告', r1)
        check('年份取标题', r1['year'] == '2022', r1)
        check('整理副本落在 方案报告/2022', r1['organized_path'].startswith('整理库/方案报告/2022/'), r1)
        check('整理副本内容一致', open(os.path.join(root, r1['organized_path']), encoding='utf-8').read()
              == open(p_plan, encoding='utf-8').read())
        check('原件未被移动', os.path.isfile(p_plan))

        r2 = organizer.organize_file(p_std, root=root)
        check('标准规范分类', r2['content_type'] == '标准规范', r2)
        check('标准规范年份', r2['year'] == '2026', r2)

        r3 = organizer.organize_file(p_meet, root=root)
        check('会议纪要分类', r3['content_type'] == '会议纪要', r3)

        r4 = organizer.organize_file(p_chat, root=root, source_hint='对话')
        check('对话来源 → 对话记录', r4['content_type'] == '对话记录', r4)

        r5 = organizer.organize_file(p_other, root=root)
        check('拿不准 → 待确认', r5['state'] == 'pending' and '待确认' in r5['organized_path'], r5)

        r6 = organizer.organize_file(p_scan, root=root, text='')
        check('读不出正文且仅弱标题 → 待确认', r6['state'] == 'pending' and r6['reason'] == '正文未能解析', r6)

        # 同 SHA-256 复用已有整理副本
        r7 = organizer.organize_file(p_dup, root=root)
        check('同内容复用整理副本', r7.get('skipped') is True and r7['organized_path'] == r1['organized_path'], r7)
        check('同内容不写第二份', not os.path.exists(os.path.join(root, '整理库', '方案报告', '2022',
              '附件1-数据同步与调度建设项目可研报告-2022-副本.md')))

        # 同名不同内容 → (2)
        r8 = organizer.organize_file(p_same_name, root=root)
        check('同名不同内容不覆盖', r8['organized_path'] != r2['organized_path'] and
              (r8['organized_path'].endswith('(2).md') or ' (2)' in r8['organized_path']), r8)
        check('原名内容未被覆盖', open(os.path.join(root, r2['organized_path']), encoding='utf-8').read() ==
              open(p_std, encoding='utf-8').read())
        check('原件库中同名新文件仍在', os.path.isfile(p_same_name))

        # 台账
        manifest = os.path.join(root, '系统数据', '整理', 'manifest.jsonl')
        lines = [json.loads(x) for x in open(manifest, encoding='utf-8') if x.strip()]
        check('台账 JSONL 写到根内', len(lines) == 7, len(lines))
        check('台账可回指原件', any(x['source_path'].endswith('可研报告-2022.md') for x in lines))

        # 对话 JSON → Markdown
        conv_dir = os.path.join(root, '对话记录')
        conv_path = put(os.path.join(conv_dir, '2026-12-26.json'), json.dumps([
            {'session': 'workbuddy:abc123', 'role': 'user', 'text': '怎么整理知识库？',
             'ts': 1798000000000, 'time': '10:00:00'},
            {'session': 'workbuddy:abc123', 'role': 'assistant', 'text': '按固定大类整理。',
             'ts': 1798000060000, 'time': '10:01:00'},
            {'session': 'doubao:999', 'role': 'user', 'text': '另一个会话',
             'ts': 1798000100000, 'time': '10:02:00'},
        ], ensure_ascii=False))
        c1 = organizer.organize_conversations(root=root)
        check('对话会话整理两份', c1['sessions'] == 2, c1)
        conv_root = os.path.join(root, '整理库', '对话记录')
        conv_md = os.path.join(conv_root, 'WorkBuddy', '2026')
        check('对话按来源软件分文件夹（WorkBuddy / 豆包）',
              os.path.isdir(conv_md) and os.path.isdir(os.path.join(conv_root, '豆包', '2026')),
              sorted(os.listdir(conv_root)))
        names = [os.path.join(dp, x) for dp, _dn, fs in os.walk(conv_root)
                 for x in fs if x.endswith('.md')]
        names = [x for x in names if ('怎么整理知识库' in x or '另一个会话' in x)]
        check('对话 Markdown 落盘', len(names) == 2, names)
        one = [x for x in names if '怎么整理知识库' in x]
        check('对话文件名带标题', len(one) == 1, names)
        if one:
            body = open(one[0], encoding='utf-8').read()
            check('对话 Markdown 有双方内容', '按固定大类整理' in body and '怎么整理知识库' in body)
        c2 = organizer.organize_conversations(root=root)
        check('重复整理对话幂等', c2['sessions'] == 0 and c2['skipped'] == 2, c2)

        # 会话增长 → 同一路径更新，不新增重复文件
        with open(conv_path, 'w', encoding='utf-8') as f:
            json.dump([
                {'session': 'workbuddy:abc123', 'role': 'user', 'text': '怎么整理知识库？',
                 'ts': 1798000000000, 'time': '10:00:00'},
                {'session': 'workbuddy:abc123', 'role': 'assistant', 'text': '按固定大类整理。',
                 'ts': 1798000060000, 'time': '10:01:00'},
                {'session': 'workbuddy:abc123', 'role': 'user', 'text': '新增一句。',
                 'ts': 1798000200000, 'time': '10:03:20'},
                {'session': 'doubao:999', 'role': 'user', 'text': '另一个会话',
                 'ts': 1798000100000, 'time': '10:02:00'},
            ], f, ensure_ascii=False)
        c3 = organizer.organize_conversations(root=root)
        names2 = [os.path.join(dp, x) for dp, _dn, fs in os.walk(conv_root)
                  for x in fs if x.endswith('.md')]
        names2 = [x for x in names2 if ('怎么整理知识库' in x or '另一个会话' in x)]
        check('会话增长只更新原文件', c3['sessions'] == 1 and len(names2) == 2, (c3, names2))
        if one:
            check('增长后的新消息进入整理副本', '新增一句' in open(one[0], encoding='utf-8').read())

        # DSH 会话：认出来源软件进 <软件>/<年>/，认不出归 DSH/，来源行不重复软件名
        put(os.path.join(conv_dir, '2026-12-27.json'), json.dumps([
            {'session': 'dsh:aaaa11112222', 'role': 'user', 'text': '看谱项目对话',
             'ts': 1798100000000, 'time': '09:00:00', 'origin_id': 'dsh-local:x',
             'origin_label': '本机 Mac · DSH · 看谱软件', 'app_label': '看谱软件'},
            {'session': 'dsh:bbbb33334444', 'role': 'user', 'text': '临时目录对话',
             'ts': 1798100100000, 'time': '09:01:40', 'origin_id': 'dsh-local:x',
             'origin_label': '本机 Mac · DSH'},
        ], ensure_ascii=False))
        c4 = organizer.organize_conversations(root=root)
        gp = os.path.join(conv_root, '看谱软件', '2026')
        ds = os.path.join(conv_root, 'DSH', '2026')
        gfiles = os.listdir(gp) if os.path.isdir(gp) else []
        dfiles = os.listdir(ds) if os.path.isdir(ds) else []
        check('DSH 会话按来源软件进文件夹', c4.get('sessions') == 2 and
              any('看谱项目对话' in x for x in gfiles) and any('临时目录对话' in x for x in dfiles),
              (c4, gfiles, dfiles))
        if any('看谱项目对话' in x for x in gfiles):
            body = open(os.path.join(gp, [x for x in gfiles if '看谱项目对话' in x][0]),
                        encoding='utf-8').read()
            check('来源行不重复软件名', '> 来源：本机 Mac · DSH · 看谱软件；' in body
                  and '看谱软件 · 看谱软件' not in body, body[:160])

        # 旧年份目录里内容没变、只是分类目录变了的副本：重新整理要迁入软件目录
        wb_src = os.path.join(conv_md, [x for x in os.listdir(conv_md)
                                         if '怎么整理知识库' in x][0])
        old_year_dir = os.path.join(conv_root, '2026')
        os.makedirs(old_year_dir, exist_ok=True)
        wb_old = os.path.join(old_year_dir, os.path.basename(wb_src))
        os.replace(wb_src, wb_old)
        mrows = [json.loads(x) for x in open(manifest, encoding='utf-8') if x.strip()]
        old_rel = os.path.relpath(wb_old, root)
        for r in mrows:
            if r.get('organized_path') == os.path.relpath(wb_src, root):
                r['organized_path'] = old_rel
        with open(manifest, 'w', encoding='utf-8') as f:
            for r in mrows:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
        c5 = organizer.organize_conversations(root=root)
        check('旧年份目录副本重新整理时迁入软件目录',
              c5.get('sessions', 0) >= 1 and os.path.isfile(wb_src) and not os.path.exists(wb_old),
              (c5, os.path.exists(wb_src), os.path.exists(wb_old)))

        # 2.0.92：同一会话在旧版留下的多份台账副本（(2) 等）统一后只留规范文件名一份，
        # 清空的软件目录一并删掉
        mrows = [json.loads(x) for x in open(manifest, encoding='utf-8') if x.strip()]
        dsh_rows = [r for r in mrows if r.get('session') == 'dsh:aaaa11112222'
                    and r.get('organized_path', '').startswith('整理库/对话记录/看谱软件/')]
        if dsh_rows and os.path.isdir(gp):
            canon = os.path.join(gp, [x for x in os.listdir(gp) if '看谱项目对话' in x and '(2)' not in x][0])
            dup_rel = os.path.relpath(os.path.join(gp, os.path.basename(canon)[:-3] + ' (2).md'), root)
            os.makedirs(os.path.dirname(os.path.join(root, dup_rel)), exist_ok=True)
            open(os.path.join(root, dup_rel), 'w', encoding='utf-8').write(
                open(canon, encoding='utf-8').read())
            fake_row = dict(dsh_rows[0], doc_id='sha256:dupdupdup', organized_path=dup_rel)
            with open(manifest, 'a', encoding='utf-8') as f:
                f.write(json.dumps(fake_row, ensure_ascii=False) + '\n')
            empty_fake = os.path.join(conv_root, 'test', '2026')
            os.makedirs(empty_fake, exist_ok=True)
            c6 = organizer.organize_conversations(root=root)
            left = [x for x in os.listdir(gp) if '看谱项目对话' in x]
            check('同一会话重复台账副本只留规范文件名一份',
                  len(left) == 1 and '(2)' not in left[0] and not os.path.exists(os.path.join(root, dup_rel)),
                  (c6, left))
            check('整理后空软件目录被清掉', not os.path.exists(os.path.join(conv_root, 'test')), c6)
            # 台账行仍指向早已不存在的旧软件目录：复用现有规范副本，不新增 (2)，旧 (N) 被清
            mrows2 = [json.loads(x) for x in open(manifest, encoding='utf-8') if x.strip()]
            for r in mrows2:
                if r.get('session') == 'dsh:aaaa11112222':
                    r['organized_path'] = '整理库/对话记录/dsh/2026/' + os.path.basename(canon)
            with open(manifest, 'w', encoding='utf-8') as f:
                for r in mrows2:
                    f.write(json.dumps(r, ensure_ascii=False) + '\n')
            os.makedirs(os.path.join(gp), exist_ok=True)
            dup2 = os.path.join(gp, os.path.basename(canon)[:-3] + ' (2).md')
            open(dup2, 'w', encoding='utf-8').write(open(canon, encoding='utf-8').read())
            c7 = organizer.organize_conversations(root=root)
            left2 = [x for x in os.listdir(gp) if '看谱项目对话' in x]
            check('旧台账指向不存在的目录时复用规范副本不新增 (2)',
                  len(left2) == 1 and '(2)' not in left2[0] and left2[0] == os.path.basename(canon),
                  (c7, left2))

        # 批量整理 + 外部采集
        ext = put(os.path.join(root, '外部采集', 'files', 'std', 'nea', '新型储能项目管理规范__abc.html'),
                  '<html><body>新型储能项目管理规范 2026</body></html>')
        t1 = organizer.organize_tree(root=root, include_external=True)
        check('批量整理可运行', t1['ok'] and t1['errors'] == 0, t1)
        check('外部采集按库映射到标准规范',
              any(r['source_path'].endswith('新型储能项目管理规范__abc.html')
                  and r['content_type'] == '标准规范'
                  for r in [json.loads(x) for x in open(manifest, encoding='utf-8') if x.strip()]))
        t2 = organizer.organize_tree(root=root, include_external=True)
        check('批量重跑不重复整理', t2['done'] == 0 and t2['pending'] == 0 and t2['conversations']['sessions'] == 0, t2)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print('\n%d passed, %d failed' % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
