#!/usr/bin/env python3
"""终审「打回轮数」不能是哨兵值（回归测试）。

背景（2026-12-08 12:30）：定向改稿后的那次复核，代码里写的是 `round_no=99`（当初拿 99 当
「不是正常轮次」的标记），这个值一路进到报告 `workflow.review_rounds`，前端再算
「打回 N-1 轮」——用户手机上就看到「审稿 99 轮｜打回 98 轮」，而实际只跑了 2 轮、30 秒。
现在把 99 换成真实轮次，另加 `targeted=True` 作标记。

这个用例把六个步骤全换成桩，专测「轮次字段是不是真实轮次」。

跑法：./venv/bin/python tests/test_rounds.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from writing_v2 import pipeline as PL  # noqa: E402
from writing_v2 import workflows as W  # noqa: E402

_failed = []


def check(name, cond, extra=''):
    print(('  ok  ' if cond else '  FAIL') + f'  {name}' + (f'  {extra}' if extra and not cond else ''))
    if not cond:
        _failed.append(name)


TEXT = '【小节】现状与问题\n' + '本项目按现行制度执行，依据内部规范开展。' * 12 + '\n\n' \
       '【小节】总体思路\n' + '按内部规范推进，逐项落实。' * 12
SPEC = {'task_text': '写一份科技项目立项建议书', 'task_type': '起草', 'genre': '立项建议书',
        'scenario': '', 'audience': '未说明', 'constraints': [], 'keywords': ['立项'],
        'sections': ['现状与问题', '总体思路'], 'source': 'rule', 'time_window': {}}
MATS = [{'lib': '内部私有库', 'title': '通知.docx', 'source': 'x/通知.docx', 'anchor': '#1',
         'text': '科技项目立项须提交可行性研究报告。', 'std_no': '', 'impl_date': ''}]
AUDIT = {'rows': [], 'score': 100, 'by_lib': {}, 'rows_preview': []}


def run(fin_seq, targeted_ok=True):
    """跑一次流水线：终审结论按 fin_seq 依次给出（fail → pass 等）。"""
    calls = {'final': 0}

    def fake_parse(text, hints=None):
        return dict(SPEC)

    def fake_route(spec, **kw):
        return {'materials': list(MATS), 'libs_used': ['内部私有库'],
                'libs_disabled': [], 'conflicts': 0}

    def fake_draft(spec, materials, support='', **kw):
        return {'text': TEXT, 'sections': [{'heading': '现状与问题', 'body': TEXT}],
                'chars': len(TEXT), 'unsupported': 0, 'llm_used': True, 'gates': {}}

    def fake_audit(text, materials, spec, conflicts=None, **kw):
        return dict(AUDIT)

    def fake_review(text, spec, preset, audit, materials, *, round_no=1, **kw):
        return {'text': text, 'issues': [], 'changes': [],
                'llm_used': True, 'round': round_no}

    def fake_final(text, spec, preset, audit, materials, *, round_no=1, **kw):
        verdict_pass = fin_seq[min(calls['final'], len(fin_seq) - 1)]
        calls['final'] += 1
        items = [{'id': 'x', 'name': '数字与口径一致',
                  'verdict': 'pass' if verdict_pass else 'fail',
                  'note': '' if verdict_pass else '共 28 项但清单只列 22 项'}]
        return {'items': items, 'verdict': 'pass' if verdict_pass else 'needs_revision',
                'llm_used': True, 'round': round_no}

    def fake_targeted(text, reasons, spec, **kw):
        return {'text': text, 'changes': [], 'llm_used': bool(targeted_ok)}

    def fake_pack(run_id, spec, route_res, draft_res, audit_result, revise_res, out_dir=None):
        return {'docx': '', 'audit_xlsx': '', 'pending_md': '', 'materials_md': '',
                'dir': out_dir or ''}

    saved = (PL.S.parse, PL.R.route, PL.D.draft, PL.A.audit, PL.AG.review_agent,
             PL.AG.final_agent, PL.AG.targeted_fix, PL.P.pack)
    PL.S.parse, PL.R.route, PL.D.draft, PL.A.audit = fake_parse, fake_route, fake_draft, fake_audit
    PL.AG.review_agent, PL.AG.final_agent, PL.AG.targeted_fix = fake_review, fake_final, fake_targeted
    PL.P.pack = fake_pack
    try:
        tmp = tempfile.mkdtemp(prefix='rounds-')
        return PL.run_task('写一份科技项目立项建议书', out_dir=tmp, use_llm=True)
    finally:
        (PL.S.parse, PL.R.route, PL.D.draft, PL.A.audit, PL.AG.review_agent,
         PL.AG.final_agent, PL.AG.targeted_fix, PL.P.pack) = saved


# ---- 场景1：第 1 轮终审不通过 → 打回改一轮 → 第 2 轮通过 ----
rep = run([False, True])
wf = rep.get('workflow') or {}
steps = [s['name'] for s in rep.get('steps') or []]
check('场景1 出稿成功', rep.get('ok'), str(rep.get('reason')))
check('场景1 打回轮数 = 2（不是 99）', wf.get('review_rounds') == 2, str(wf.get('review_rounds')))
check('场景1 报告里不出现 99 轮', wf.get('review_rounds') != 99)
check('场景1 真跑了打回重改', any('打回重改' in n for n in steps), str(steps))

# ---- 场景2：两轮都不过 → 定向改稿 → 复核通过 ----
rep2 = run([False, False, True])
wf2 = rep2.get('workflow') or {}
steps2 = [s['name'] for s in rep2.get('steps') or []]
check('场景2 定向改稿跑了', any('定向改稿' in n for n in steps2), str(steps2))
check('场景2 轮次仍是 2（定向改稿不算新一轮）', wf2.get('review_rounds') == 2,
      str(wf2.get('review_rounds')))
check('场景2 定向改稿后结论有记录', (rep2.get('final') or {}).get('targeted') in (True, None),
      str((rep2.get('final') or {}).get('targeted')))
check('场景2 报告里不出现 99 轮', wf2.get('review_rounds') != 99, str(wf2.get('review_rounds')))

print()
if _failed:
    print('FAIL: %d 项  %s' % (len(_failed), '、'.join(_failed)))
    sys.exit(1)
print('OK: 全部通过')
