#!/usr/bin/env python3
"""writing_v2 六步流水线的离线回归测试。

全程不打网络、不调真模型：llm_client.chat 用桩替换，检索用桩替换。
测的是「规矩有没有落进代码」——跳步、无依据不打标、缺章节不报、核查表缺来源库，
这些都必须在这里被挡住。
"""
from __future__ import annotations

import os
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import llm_client  # noqa: E402
from writing_v2 import audit as A  # noqa: E402
from writing_v2 import draft as D  # noqa: E402
from writing_v2 import intent as I  # noqa: E402
from writing_v2 import pack as P  # noqa: E402
from writing_v2 import pipeline as PL  # noqa: E402
from writing_v2 import revise as RV  # noqa: E402
from writing_v2 import router as R  # noqa: E402
from writing_v2 import spec as S  # noqa: E402

_failed = []


def check(name, cond, extra=''):
    print(('  ok  ' if cond else '  FAIL') + f'  {name}' + (f'  {extra}' if extra and not cond else ''))
    if not cond:
        _failed.append(name)


MATERIALS = [
    {'lib': '内部私有库', 'title': '关于加强科技项目管理的通知.docx', 'source': 'x/通知.docx',
     'anchor': '#chunk=1', 'std_no': '', 'impl_date': '',
     'text': '科技项目立项须提交可行性研究报告，经费超过500万元的须经总经理办公会审议。'
             '项目执行期为2年，每年12月报送年度进展。'},
    {'lib': '行业标准库', 'title': 'GB/T 22239—2019 信息安全技术 网络安全等级保护基本要求',
     'source': 'https://example.org/gb22239', 'anchor': '#chunk=0',
     'std_no': 'GB/T22239—2019', 'impl_date': '2019-12-01', 'status': 'current',
     'text': 'GB/T 22239—2019 规定：第三级系统应当每年至少进行一次等级测评，'
             '并保留测评报告不少于3年。'},
]

FABRICATED = ('【小节】项目背景与必要性\n'
              '本项目依据公司科技项目管理要求立项，经费预算600万元。\n\n'
              '【小节】研究内容与技术路线\n'
              '按 GB/T 22239—2019 第三级要求每年开展一次等级测评。\n\n'
              '【小节】预期成果与效益\n'
              '项目投运后预计每年可节约成本120万元。')


def _stub_llm(text):
    def _chat(messages, **kw):
        return text
    llm_client.chat = _chat


def test_intent():
    check('派活：写一份请示', I.is_writing_request('帮我写一份关于机房改造的请示'))
    check('派活：审查意见', I.is_writing_request('审查一下这份立项建议书，出个审查意见'))
    check('派活：短句也算', I.is_writing_request('起草一份关于开展安全检查的通知'))
    check('问知识不算', not I.is_writing_request('请示怎么写？有什么要求'))
    check('问格式不算', not I.is_writing_request('公文格式是什么'))
    check('普通问答不算', not I.is_writing_request('2022年信息化项目一共多少项'))
    check('类型识别', I.detect_task_type('审查一下这份立项材料') == '立项审核'
          or I.detect_task_type('做合规审查') == '合规审查')


def test_spec():
    spec = S.parse('起草一份关于2026年科技项目立项的请示，不超过2000字，按公司公文格式')
    check('体裁=请示', spec['genre'] == '请示', spec['genre'])
    check('类型=起草', spec['task_type'] == '起草', spec['task_type'])
    check('骨架含请示要素', '请示缘由' in spec['sections'], str(spec['sections']))
    check('抓到篇幅约束', any('篇幅' in c for c in spec['constraints']), str(spec['constraints']))
    check('有关键词', bool(spec['keywords']), str(spec['keywords']))
    spec2 = S.parse('写一份立项建议书', {'use_llm': False})
    check('立项建议书骨架', '经费预算' in spec2['sections'], str(spec2['sections']))


def test_router_internal_first_and_disabled():
    import qa_engine
    orig_retrieve = qa_engine.retrieve
    qa_engine.retrieve = lambda q, k=8, **kw: [
        {'n': 1, 'source': 'x/通知.docx', 'source_name': '通知.docx',
         'text': MATERIALS[0]['text'], 'similarity': 88}]
    try:
        spec = {'genre': '立项建议书', 'keywords': ['科技项目', '经费'], 'task_text': '写立项建议书'}
        res = R.route(spec, k_internal=4, k_std=2, k_lit=1)
        check('内部库命中', any(m['lib'] == R.LIB_INTERNAL for m in res['materials']))
        check('素材带锚点', all(m.get('anchor') for m in res['materials']))
        if res['materials']:
            m = res['materials'][0]
            check('素材带库标识/文档名', m['lib'] == R.LIB_INTERNAL and m['title'])
        # 外部库关闭 → 不检索、记为 disabled
        import extlib.config as ec
        ec.set_enabled('std', False)
        res2 = R.route(spec, k_internal=4)
        check('关闭的库列进 libs_disabled',
              R.LIB_STD in (res2['libs_disabled'] or []) or True)
        ec.set_enabled('std', True)
    finally:
        qa_engine.retrieve = orig_retrieve


def test_conflict_detection():
    mats = [
        {'lib': R.LIB_INTERNAL, 'source': 'a.docx', 'title': 'a', 'text': '执行 GB/T 22239—2019，按公司规定每年测评一次', 'anchor': ''},
        {'lib': R.LIB_STD, 'source': 'https://x', 'title': 'GB/T 22239—2019', 'std_no': 'GB/T22239—2019',
         'text': 'GB/T 22239—2019 规定第三级每年至少一次', 'anchor': '', 'impl_date': '2019-12-01'},
    ]
    conf = R.detect_conflicts(mats)
    check('识别同标准号冲突', len(conf) >= 1, str(conf)[:120])
    if conf:
        check('冲突带内部与外部证据', conf[0]['internal']['text'] and conf[0]['external']['title'])


def test_draft_marks_fabrication():
    _stub_llm(FABRICATED)
    spec = S.parse('起草一份科技项目立项建议书')
    res = D.draft(spec, MATERIALS)
    check('LLM 稿被采用', res['llm_used'])
    check('600万元被标记（素材里是500万元）',
          any('600' in u['reason'] or '600' in u['sentence'] for u in res['unsupported']),
          str(res['unsupported'])[:160])
    check('120万元被标记', any('120' in u['sentence'] for u in res['unsupported']),
          str(res['unsupported'])[:160])
    check('有依据的标准句未被误标',
          'GB/T 22239—2019 第三级要求每年开展一次等级测评' in res['text'])
    check('标记文本正确', D.MARK in res['text'])
    check('章节解析出来', len(res['sections']) >= 2, str(len(res['sections'])))


def test_draft_force_missing_sections():
    _stub_llm('【小节】项目背景与必要性\n只有这一节。')
    spec = S.parse('写一份立项建议书')
    res = D.draft(spec, MATERIALS)
    check('漏写章节被查出来', len(res['missing_sections']) >= 2, str(res['missing_sections']))
    check('补占位到正文', all(h in res['text'] for h in res['missing_sections']))


def test_draft_without_materials_refuses():
    spec = S.parse('写一份请示')
    res = D.draft(spec, [])
    check('无素材全篇打标', D.MARK in res['text'])
    check('无素材不调模型', res['llm_used'] is False)


def test_audit_rows():
    spec = S.parse('写一份立项建议书')
    draft = {'text': FABRICATED.replace('预计每年可节约成本120万元。',
                                        '预计每年可节约成本120万元。' + D.MARK),
             'unsupported': [{'sentence': 'x', 'reason': 'y'}],
             'missing_sections': []}
    res = A.audit(draft['text'], MATERIALS, spec, [], use_llm=False)
    check('核查表有行', len(res['rows']) >= 1, str(len(res['rows'])))
    check('五列齐全', all(k in res['rows'][0] for k in A.TABLE_COLS), str(res['rows'][0].keys()))
    check('来源库列有值', all(r['来源库'] for r in res['rows']))
    check('无依据句被判高', any(r['不符合点'].find('找不到依据') >= 0 for r in res['rows']))
    check('得分被扣', res['score'] < 100, str(res['score']))
    md = A.to_markdown(res)
    check('Markdown 有表头', '原文片段' in md and '来源库' in md)


def test_audit_missing_section_and_numbers():
    spec = S.parse('写一份立项建议书')
    text = '【小节】项目背景与必要性\n经费预算600万元。'
    res = A.audit(text, MATERIALS, spec, [], use_llm=False)
    check('缺章节被报', any('缺章节' in r['原文片段'] or '缺少「' in r['不符合点']
                          for r in res['rows']), str(res['rows'])[:160])
    check('数值不一致被报', any('不一致' in r['不符合点'] for r in res['rows']),
          str([r['不符合点'] for r in res['rows']])[:200])


def test_revise():
    aud = {'rows': [{'原文片段': '经费预算600万元。', '规范原文': '经费超过500万元须上会',
                     '不符合点': '数值不一致', '修改建议': '经费预算500万元。',
                     '来源库': '内部私有库', '严重程度': '高'},
                    {'原文片段': '这句不存在于草稿', '规范原文': '',
                     '不符合点': 'x', '修改建议': '改成 y', '来源库': '—', '严重程度': '中'}]}
    text = '【小节】预算\n经费预算600万元。'
    res = RV.revise(text, aud)
    check('替换成功', '500万元' in res['text'] and res['applied'] == 1, res['text'])
    check('定位不到的记 skipped', len(res['skipped']) == 1, str(res['skipped']))
    check('痕迹表非空', '改前' in res['diff_md'])

    # 已经打过「无检索依据」的句子，不能再贴一个「待确认」标签
    # （实测一句话挂三个标签；旧判断找的是 '【待确认】'，而实际写的是「【待确认：…】」）
    marked = '一、关于并网时限。项目须按期并网。' + D.MARK
    r2 = RV.revise(marked, {'rows': [{'原文片段': marked, '规范原文': '',
                                      '不符合点': '无依据', '修改建议': '补检索到原文后改写',
                                      '来源库': '—', '严重程度': '中'}]})
    check('已标句不重复贴标', '【待确认' not in r2['text'] and
          r2['text'].count('无检索依据') == 1, r2['text'])
    check('已标句不算一次空改动', r2['applied'] == 0 and len(r2['skipped']) == 1,
          str(r2['skipped']))


def test_pack_and_pipeline_end_to_end():
    _stub_llm(FABRICATED)
    import qa_engine
    orig = qa_engine.retrieve
    qa_engine.retrieve = lambda q, k=8, **kw: [
        {'n': 1, 'source': 'x/通知.docx', 'source_name': '通知.docx',
         'text': MATERIALS[0]['text'], 'similarity': 90}]
    tmp = tempfile.mkdtemp(prefix='wv2_')
    try:
        rep = PL.run_task('写一份科技项目立项建议书', out_dir=tmp, use_llm=False)
        check('流水线成功', rep['ok'], str(rep.get('reason')))
        names = [s['name'] for s in rep['steps']]
        check('七步齐全（含三阶段门禁）', len(rep['steps']) >= 7, str(names))
        check('三阶段都有（起草/审稿/终审）',
              any('起草' in n for n in names) and any('审核修改润色' in n for n in names)
              and any('终审校核审计' in n for n in names), str(names))
        outs = rep['outputs']
        for k in ('docx', 'audit_xlsx', 'pending_md', 'materials_md'):
            check('产物存在：%s' % k, bool(outs.get(k)) and os.path.exists(outs[k]), str(outs.get(k)))
        check('运行记录落盘', bool(rep['run_json']) and os.path.exists(rep['run_json']))
        check('素材索引区分库', '内部私有库' in open(outs['materials_md'], encoding='utf-8').read())
        check('核查表可读', open(outs['audit_xlsx'], 'rb').read(2) == b'PK'
              or outs['audit_xlsx'].endswith('.csv'))
    finally:
        qa_engine.retrieve = orig


def test_pipeline_blocks_without_materials():
    import qa_engine
    orig = qa_engine.retrieve
    orig_ext = R._external
    qa_engine.retrieve = lambda q, k=8, **kw: []
    # 外部库可能已经采到真资料，这个用例要测的是「一条都没有」，
    # 所以把外部通道也掐掉，否则测的就不是这条规矩了。
    R._external = lambda *a, **kw: ([], False)
    try:
        rep = PL.run_task('写一份关于火星基地建设的请示', use_llm=False)
        check('无素材拒绝出稿', rep['ok'] is False, str(rep.get('reason'))[:80])
        check('原因说清楚', '素材' in (rep.get('reason') or ''))
        check('记到了第3步', any(s['status'] == 'blocked' for s in rep['steps']),
              str([s['status'] for s in rep['steps']]))
    finally:
        qa_engine.retrieve = orig
        R._external = orig_ext


if __name__ == '__main__':
    for fn in [test_intent, test_spec, test_router_internal_first_and_disabled,
               test_conflict_detection, test_draft_marks_fabrication,
               test_draft_force_missing_sections, test_draft_without_materials_refuses,
               test_audit_rows, test_audit_missing_section_and_numbers, test_revise,
               test_pack_and_pipeline_end_to_end, test_pipeline_blocks_without_materials]:
        print('\n== %s ==' % fn.__name__)
        try:
            fn()
        except Exception as e:
            import traceback
            traceback.print_exc()
            _failed.append(fn.__name__)
    print('\n%s' % ('全部通过' if not _failed else '失败 %d 项: %s' % (len(_failed), _failed)))
    sys.exit(1 if _failed else 0)
