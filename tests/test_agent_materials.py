#!/usr/bin/env python3
"""tests/test_agent_materials.py — 知识问答「资料提供区」+ 工作流程。

用户口径（2026-12-06）：「证据工作区上面应该是资料提供区，用户可以把材料提给
智能体，让它综合帮着写」+「你这智能体工作流程是怎么设计的，给我说一下」。

这一组钉住六件事：
  1. 会话隔离：不同 sid 的资料互不可见；sid 里的 `../` 被清掉，不会写到别处
  2. 增删改查：文字/文件都能加，重复上传同名同内容不堆两份，删了就真删
  3. 检索：按问题打分，命中文件名的权重更高；没命中词时退化为最新上传
  4. 编号：用户提供的资料编号排在最前（[1] 是最可信的），知识库接在后面
  5. 问答装配：prompt 里「你提供的资料」与「知识库检索证据」分块，且带 6 步 trace
  6. 接口：/api/agent/materials* 与 /api/agent/workflow 的字段契约

跑法：./venv/bin/python tests/test_agent_materials.py
（接口部分需要 8765 在跑；没跑就跳过，不判 FAIL）
"""
from __future__ import annotations

import os
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.chdir(BASE)

os.environ['WORKLIB_DISABLE'] = '1'   # 测试不写「素材与成稿」库（含向量）
import agent_materials as am   # noqa: E402
import qa_engine               # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    tmp = tempfile.mkdtemp(prefix='agent_mat_')
    am.BASE_DIR = tmp
    sid = 'sess_a'
    other = 'sess_b'

    print('\n[1] 会话隔离与 sid 归一')
    check('sid 里的越界字符被清掉', am.norm_sid('../../etc/passwd') == 'etcpasswd',
          am.norm_sid('../../etc/passwd'))
    check('空 sid 也能得到可用值', bool(am.norm_sid('')) and '/' not in am.norm_sid(''))
    a = am.add_text(sid, '会议记录', '一期储能 2027 年 6 月底并网，投资 1.2 亿元。')
    check('A 会话看到 1 份', am.summary(sid)['count'] == 1)
    check('B 会话看不到 A 的资料', am.summary(other)['count'] == 0)

    print('\n[2] 增删与去重')
    dup = am.add_text(sid, '会议记录', '一期储能 2027 年 6 月底并网，投资 1.2 亿元。')
    check('同名同内容不重复入库', dup['id'] == a['id'] and am.summary(sid)['count'] == 1)
    b = am.add_text(sid, '上级通知', '关于报送 2026 年度项目进展的通知，请各单位于 12 月 20 日前报送。')
    check('第二份加进来', am.summary(sid)['count'] == 2)
    check('总量字数统计正确', am.summary(sid)['total_chars'] >= 60)
    check('切块数 > 0', am.summary(sid)['chunks'] >= 2)
    check('删除生效', am.remove(sid, b['id']) and am.summary(sid)['count'] == 1)
    check('删不存在的不报错', am.remove(sid, 'nope') is False)
    check('关闭后不再参与检索',
          am.set_enabled(sid, a['id'], False) and am.summary(sid)['enabled'] == 0)
    check('被关闭的资料检索不到', am.search(sid, '储能并网') == [])
    am.set_enabled(sid, a['id'], True)

    print('\n[3] 文件类型与解析')
    ok_ext = False
    try:
        am.add_file(sid, 'x.exe', b'MZ')
    except ValueError as e:
        ok_ext = '不支持' in str(e)
    check('不支持的扩展名被拒', ok_ext)
    ok_empty = False
    try:
        am.add_file(sid, 'x.txt', b'')
    except ValueError as e:
        ok_empty = '空' in str(e)
    check('空文件被拒', ok_empty)
    it = am.add_file(sid, '测试材料.txt',
                     '会议决定：安全评估由第三方机构承担；二期投资 8000 万元。'.encode())
    check('txt 文件解析出正文', it['chars'] > 10 and it['kind'] == 'text')
    check('文件留下来可回溯', os.path.exists(os.path.join(
        tmp, am.norm_sid(sid), 'files', it['id'] + '_测试材料.txt')))

    print('\n[4] 检索打分与编号')
    r = am.search(sid, '安全评估谁承担', k=2)
    check('关键词能命中对应片段', bool(r) and '安全评估' in r[0]['text'])
    check('带 source_kind=provided 标记', r[0]['source_kind'] == 'provided')
    ev = am.as_evidence(sid, '储能并网时间', k=3)
    check('as_evidence 从 1 开始编号', [x['n'] for x in ev] == list(range(1, len(ev) + 1)))
    check('source 带「用户资料/」前缀', ev[0]['source'].startswith('用户资料/'))

    print('\n[5] 问答装配：编号靠前 + 两块证据 + 六步 trace')
    calls = {}

    def fake_retrieve(q, k=8, filters=None, per_source=2):
        return [{'n': 1, 'text': '知识库原文：数据贯通率不低于 95%。',
                 'source': 'docx/技术要求.docx', 'source_name': '技术要求.docx',
                 'similarity': 70, 'distance': 0.3, 'kpage': None}]

    def fake_chat(msgs, **kw):
        calls['prompt'] = msgs[-1]['content']
        calls['system'] = msgs[0]['content']
        return '一期 2027 年 6 月底并网 [1]，技术要求数据贯通率不低于 95% [2]。'

    qa_engine.retrieve = fake_retrieve
    qa_engine.rerank = lambda q, ev, keep=8: ev[:keep]
    qa_engine.llm_client.chat = fake_chat
    qa_engine._followups = lambda q, ev, limit=3: []
    d = qa_engine.answer('储能项目什么时候并网', k=6,
                         provided=am.as_evidence(sid, '储能项目并网时间', k=2))
    check('问答成功', d.get('ok') and not d.get('insufficient'))
    check('用户资料条数回报正确', d.get('provided_count') == 2, d.get('provided_count'))
    check('编号先给用户资料（[1] 是用户资料）',
          d['evidence'][0]['source_kind'] == 'provided')
    check('prompt 里分了两块', '你提供的资料' in calls['prompt']
          and '知识库检索证据' in calls['prompt'])
    check('system 里加了用户资料优先规则', '优先级最高' in calls['system'])
    tr = d.get('trace') or []
    check('trace 六步齐全', len(tr) == 6 and all(x.get('name') for x in tr),
          [x.get('name') for x in tr])
    check('trace 每步有耗时字段', all(isinstance(x.get('ms'), int) for x in tr))
    check('trace 记录引用核对结果', '引用' in tr[-1]['detail'])
    check('cited 落在证据范围内', all(1 <= n <= len(d['evidence']) for n in d['cited']))

    def boom(msgs, **kw):
        raise RuntimeError('模型挂了')
    qa_engine.llm_client.chat = boom
    d2 = qa_engine.answer('储能项目什么时候并网', k=6,
                          provided=am.as_evidence(sid, '储能项目并网时间', k=2))
    check('模型失败降级但仍有 trace', d2.get('mode') == 'extractive'
          and len(d2.get('trace') or []) == 6)

    def no_kb(q, k=8, filters=None, per_source=2):
        return []
    qa_engine.retrieve = no_kb
    d3 = qa_engine.answer('库里查不到的东西', k=6, provided=[])
    check('零证据时如实拒答', d3.get('insufficient') is True)
    check('拒答也有 trace（说明卡在哪一步）', len(d3.get('trace') or []) == 6)
    check('拒答提示去资料提供区', '资料提供区' in (d3.get('message') or ''))

    print('\n[6] 自动命名与资料档案')
    t1 = am.add_text(sid, '', '关于XX储能电站并网协调会的会议纪要\n'
                              '会议议定：2027 年 6 月 30 日前并网，投资 1.2 亿元。')
    check('不填名字就取正文首行', t1['name'].startswith('关于XX储能电站并网协调会'), t1['name'])
    check('名字长度收敛在 29 字内', len(t1['name']) <= 29, len(t1['name']))
    md = am.add_text(sid, '', '## 一、总体要求\n各单位按季度报送进展。')
    check('自动名去掉 markdown 标记', not md['name'].startswith('#'), md['name'])
    check('summary 带回档案数', isinstance(am.summary(sid).get('archive_count'), int))
    aid = 'a' + t1['id'][1:]
    check('材料自动进档案', any(x['id'] == aid for x in am.archive_list(50)))
    am.clear(sid)
    check('清空当前对话后档案还在', any(x['id'] == aid for x in am.archive_list(50)))
    back = am.archive_restore(sid, aid)
    check('档案能挂回当前对话', am.summary(sid)['count'] == 1 and back['chars'] > 0,
          am.summary(sid)['count'])
    am.archive_remove(aid)
    check('档案能删除', not any(x['id'] == aid for x in am.archive_list(50)))
    check('测试会话不写真实档案目录',
          os.path.dirname(os.path.abspath(am.arch_dir())) == tmp, am.arch_dir())

    print('\n[7] 接口契约（需要 8765 在跑）')
    import json
    import urllib.request

    def call(path, method='GET', body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request('http://127.0.0.1:8765' + path, data=data,
                                     headers={'Content-Type': 'application/json'},
                                     method=method)
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode())

    try:
        s = call('/api/agent/materials?sid=apitest_only')
        check('列资料接口 ok', s.get('ok') is True)
        check('接口返回 items/count/total_chars',
              all(k in s for k in ('items', 'count', 'total_chars')))
        t = call('/api/agent/materials/text', 'POST',
                 {'sid': 'apitest_only', 'name': '接口测试', 'text': '测试正文：投资 500 万元。'})
        check('加文字接口 ok', t.get('ok') is True and t.get('count') == 1)
        iid = (t.get('item') or {}).get('id')
        call('/api/agent/materials/remove', 'POST', {'sid': 'apitest_only', 'id': iid})
        z = call('/api/agent/materials?sid=apitest_only')
        check('删除后计数归零', z.get('count') == 0, z.get('count'))
        w = call('/api/agent/workflow')
        check('流程接口 ok', w.get('ok') is True)
        check('两条链都在', bool(w.get('ask', {}).get('steps')) and
              bool(w.get('write', {}).get('steps')))
        check('问答链 6 步', len(w['ask']['steps']) == 6)
        check('成稿链 7 步（起草/自检/审稿/终审）', len(w['write']['steps']) == 7,
              len(w['write']['steps']))
        check('每步都有 what/rule/code',
              all(all(k in st for k in ('what', 'rule', 'code'))
                  for st in w['ask']['steps'] + w['write']['steps']))
    except Exception as e:                       # noqa: BLE001
        print('  skip 接口测试（8765 没在跑？%s）' % type(e).__name__)

    print('\n%s' % ('全部通过' if not FAILS else '失败 %d 项: %s' % (len(FAILS), FAILS)))
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
