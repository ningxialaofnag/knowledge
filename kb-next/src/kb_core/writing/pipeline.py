# 由 scripts/extract_kb_core.py 从 rag-stack/writing_v2/pipeline.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""writing_v2.pipeline — 六步强制流水线（串起来，不许跳步）。

为什么要写成状态机而不是一段提示词：
提示词管不住「跳步」。模型看到任务直接开写、写完自己说一句「已核对」，
用户拿到手才发现条款被简化、标准号是旧的。这里每一步都是代码里的一次调用，
失败就停下并如实报告卡在哪一步，绝不「跳过自检直接出稿」。

顺序固定：需求解析 → 多库路由 → 初稿 → 强制自检 → 修订 → 打包。
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid

from kb_core import config
from kb_core import rag_utils as ru
from kb_core.writing import agents as AG
from kb_core.writing import audit as A
from kb_core.writing import draft as D
from kb_core.writing import pack as P
from kb_core.writing import revise as RV
from kb_core.writing import router as R
from kb_core.writing import spec as S
from kb_core.writing import workflows as W

RUN_ROOT = os.path.join(config.KB_DATA_ROOT, 'writing_v2', 'runs')


def _t0():
    return time.time()


def _step(name, fn, *a, **kw):
    t = _t0()
    try:
        detail = fn(*a, **kw)
        return {'name': name, 'status': 'ok', 'ms': int((time.time() - t) * 1000),
                'detail': detail}
    except Exception as e:  # noqa: BLE001 记下卡点，交给上层如实报
        ru.log.warning('流水线第 %s 步失败: %s', name, e)
        return {'name': name, 'status': 'failed', 'ms': int((time.time() - t) * 1000),
                'detail': str(e)[:300], 'error': '%s: %s' % (type(e).__name__, e)}


def run_task(task_text: str, *, hints: dict | None = None,
             out_dir: str | None = None, use_llm: bool = True,
             k_internal: int = 8, k_std: int = 5, k_lit: int = 3) -> dict:
    """跑完整六步。返回运行报告（含每步耗时、产物路径、核查结论）。"""
    run_id = time.strftime('%Y%m%d_%H%M%S') + '_' + uuid.uuid4().hex[:6]
    steps, state = [], {}

    # 1 需求解析
    st = _step('1/7 需求解析', S.parse, task_text, hints)
    steps.append(st)
    if st['status'] != 'ok':
        return _fail(run_id, task_text, steps, '需求解析失败')
    state['spec'] = st['detail']

    # 2 多库路由检索
    # 审查/校对类任务：把「被审查的文稿」本身作为一份内部素材放进去，
    # 否则模型只能凭题面猜，审出来的意见没有对照物。
    target = (hints or {}).get('target_text') or ''
    st = _step('2/7 多库路由检索', R.route, state['spec'],
               k_internal=k_internal, k_std=k_std, k_lit=k_lit,
               target_text=target, target_title=(hints or {}).get('target_title') or '被审查文稿')
    steps.append(st)
    if st['status'] != 'ok':
        return _fail(run_id, task_text, steps, '检索失败')
    state['route'] = st['detail']
    # 用户在「资料提供区」贴/传的材料：排在最前面，且不因检索空手而归
    # —— 用户给材料的本意就是「拿这些写」，不该因为库里没检索到就拒稿。
    prov = [x for x in ((hints or {}).get('provided') or []) if str(x.get('text') or '').strip()]
    if prov:
        injected = []
        for i, x in enumerate(prov, 1):
            txt = str(x.get('text') or '').strip()
            injected.append({
                'lib': '用户提供资料',
                'title': str(x.get('source_name') or x.get('name') or f'用户资料{i}')[:80],
                'source': str(x.get('source') or '（用户本次提供）'),
                'anchor': '#provided-%d' % i, 'text': txt[:20000],
                'score': 100, 'std_no': '', 'impl_date': '',
                'excerpt': txt[:220],
            })
        state['route']['materials'] = injected + list(state['route'].get('materials') or [])
        used = [x for x in (state['route'].get('libs_used') or []) if x != '用户提供资料']
        state['route']['libs_used'] = ['用户提供资料'] + used
        state['prov_count'] = len(injected)
    if not state['route'].get('materials'):
        # 一条素材都没有还往下写，就是纯编。如实停在这里。
        steps.append({'name': '3/7 起草', 'status': 'blocked', 'ms': 0,
                      'detail': '无任何素材召回，拒绝无依据成稿'})
        return _fail(run_id, task_text, steps,
                     '内部库与外部库都没有召回可支撑的素材，按规矩不出稿；'
                     '请补充主题词、上传内部资料，或打开行业标准库/学术文献库后重试')

    # ================= 三阶段硬门禁 =================
    # 用户口径：起草 → 审核修改润色 → 终审校核审计，至少这三步，
    # 而且「不同文种有不同工作流」。预设决定章节骨架/篇幅/必含要素/审稿重点/终审项。
    # 页面上配置的流程优先（可改阶段开关/阈值/触发条件）；没配就退回内置预设
    from kb_core import workflow_config as WCF
    flow = WCF.flow_for_write(state['spec'], task_text)
    preset = W.preset_from_flow(flow, state['spec'])
    if not preset.get('sections'):
        preset['sections'] = W.pick(state['spec'], task_text)['sections']
    # 起草必须按「配置的章节骨架」写，而不是按 spec 里那份旧的：
    # 否则门禁拿 5 节去卡只写了 3 节的稿子，永远过不了（2026-12-06 实测）。
    if preset['sections']:
        state['spec'] = dict(state['spec'])
        state['spec']['sections'] = list(preset['sections'])
    state['preset'] = preset
    stages_on = preset.get('stages_enabled') or {}
    do_review = stages_on.get('review', True)
    do_final = stages_on.get('final', True)
    max_rounds = max(1, int(preset.get('max_rounds') or 2))

    # ---- 3 起草（起草智能体） ----
    _sup = state['route'].get('support_text') or ''
    st = _step('3/7 起草（起草智能体）', D.draft, state['spec'],
               state['route']['materials'], _sup, use_llm=use_llm)
    steps.append(st)
    if st['status'] != 'ok':
        return _fail(run_id, task_text, steps, '起草失败')
    state['draft'] = st['detail']
    # 模型自写的标记变体先收口（少了 】、多塞了原因），否则后面重复标记判断和
    # 交付稿括号都会出错（2026-12-08 实测）。
    state['draft']['text'] = D.normalize_marks(state['draft']['text'])
    dgate = W.draft_gate(state['draft']['text'], preset,
                         len(state['draft'].get('unsupported') or []))
    if not dgate['pass'] and use_llm:
        # 门禁不过 → 把原因原样喂回去定向补写一次（不是「再让模型瞎写一遍」）
        spec2 = dict(state['spec'])
        spec2['constraints'] = list(spec2.get('constraints') or []) + dgate['reasons'][:4]
        st = _step('3a/7 起草补写（门禁触发）', D.draft, spec2,
                   state['route']['materials'], _sup, max_tokens=9000, use_llm=use_llm)
        steps.append(st)
        if st['status'] == 'ok':
            g2 = W.draft_gate(st['detail']['text'], preset,
                              len(st['detail'].get('unsupported') or []))
            if g2['pass'] or len(str(st['detail'].get('text') or '')) > len(
                    str(state['draft'].get('text') or '')):
                state['draft'] = st['detail']
                dgate = g2
    state['draft_gate'] = dgate
    # 模型不可用时的「素材摘录稿」不硬拦：这时候交给用户的是带标记的摘录，
    # 硬拦等于什么都不给；但门禁结果照样记下来，报告里看得见。
    if not dgate['pass'] and use_llm:
        # 门禁不过不再「整单失败」：2026-12-08 实测，模型这一版漏写「目标」二字，
        # 稿子本体是完整的，却因为必含要素没命中把整次运行判死，用户只拿到一条红字。
        # 只有当正文几乎为空（<200 字，等于没写出来）才真拦；其余照常走完，
        # 把没过的项写进待人工确认清单 —— 出稿 + 如实报缺，比不给东西强。
        _n = len(re.sub(r'\s', '', state['draft'].get('text') or ''))
        if _n < 200:
            steps.append({'name': '3b/7 起草门禁未通过（正文近乎为空）', 'status': 'blocked', 'ms': 0,
                          'detail': '正文 %d 字；%s' % (_n, '；'.join(dgate['reasons'])[:240])})
            return _fail(run_id, task_text, steps,
                         '起草没写出正文（%d 字），按规矩不出稿：请把要求补清楚或补足素材后重试'
                         % _n)
        state['draft'] = dict(state['draft'])
        state['draft']['gate_failed'] = list(dgate['reasons'])
        steps.append({'name': '3b/7 起草门禁未过（照常出稿）', 'status': 'warn', 'ms': 0,
                      'detail': '%s；正文 %d 字，已把缺项写进待人工确认清单'
                                % ('；'.join(dgate['reasons'])[:200], _n)})

    # ---- 4 强制自检（审稿依据：合规差异核查表，不可省略） ----
    st = _step('4/7 强制自检（核查表）', A.audit, state['draft']['text'],
               state['route']['materials'], state['spec'],
               state['route'].get('conflicts') or [], use_llm=use_llm)
    steps.append(st)
    if st['status'] != 'ok':
        return _fail(run_id, task_text, steps, '自检复核失败（不允许跳过）')
    state['audit'] = st['detail']
    # 审查/校对类：真正要挑毛病的是「送审稿」，不是我们自己写的审查意见。
    if (target or '').strip():
        st_t = _step('4a/7 送审稿合规比对', A.audit, target,
                     state['route']['materials'], {'sections': []},
                     state['route'].get('conflicts') or [], use_llm=use_llm)
        steps.append(st_t)
        if st_t['status'] == 'ok':
            trows = []
            for r in st_t['detail'].get('rows') or []:
                r = dict(r)
                r['原文片段'] = '（送审稿）' + str(r.get('原文片段') or '')[:110]
                trows.append(r)
            state['audit'] = {
                'rows': trows + list(state['audit'].get('rows') or []),
                'score': min(int(state['audit'].get('score') or 100),
                             int(st_t['detail'].get('score') or 100)),
                'checked': (state['audit'].get('checked') or 0)
                           + (st_t['detail'].get('checked') or 0),
                'by_lib': {}, 'passed': False,
            }
            for r in state['audit']['rows']:
                state['audit']['by_lib'][r['来源库']] = \
                    state['audit']['by_lib'].get(r['来源库'], 0) + 1

    # ---- 5 审核修改润色（审稿智能体） ----
    rounds, review_hist = 0, []
    rev = {}
    if not do_review:
        # 用户把「审核修改润色」关掉了：只做确定性修订，不调审稿模型，并在报告里说明
        fixed = RV.revise(state['draft']['text'], state['audit'] or {'rows': []})
        rev = {'text': D.normalize_marks(fixed.get('text') or state['draft']['text']),
               'issues': [], 'changes': list(fixed.get('changes') or []),
               'llm_used': False, 'round': 0}
        steps.append({'name': '5/7 审核修改润色（已在配置中关闭）', 'status': 'warn',
                      'ms': 0, 'detail': '按你的流程配置跳过审稿模型，只做核查表确定性修订'})
        state['revise'] = {'text': rev['text'], 'changes': rev['changes'],
                           'applied': len(rev['changes']), 'skipped': []}
    while do_review:
        rounds += 1
        nm = ('5/7 审核修改润色（审稿智能体）' if rounds == 1
              else '6b/7 打回重改（第 %d 轮）' % rounds)
        st = _step(nm, AG.review_agent, state['draft']['text'], state['spec'], preset,
                   state['audit'], state['route']['materials'],
                   round_no=rounds, use_llm=use_llm)
        steps.append(st)
        if st['status'] != 'ok':
            return _fail(run_id, task_text, steps, '审稿失败')
        rev = st['detail']
        review_hist.append({'round': rounds, 'issues': len(rev['issues']),
                            'changes': len(rev['changes']), 'llm_used': rev['llm_used']})
        rgate = W.review_gate(rev['issues'], rev['changes'], rev['text'])
        state['review_gate'] = rgate
        state['revise'] = {
            'text': rev['text'],
            'changes': rev['changes'],
            'applied': len(rev['changes']),
            'skipped': [i for i in rev['issues'] if i.get('status') == 'skipped'],
        }

        # 审稿/改稿会顺手写进素材里没有的数字（实测：改后正文出现「7658 份工作文档」，
        # 素材只有 7700/7782）。起草那一步已经按同一把尺子打过标，改后稿没人再量，
        # 这种数字就一路滑到终审。这里对改后正文补跑一次确定性打标，宁可多标不可漏标。
        try:
            marked, extra = D.mark_unsupported(state['revise']['text'],
                                               state['route']['materials'], _sup)
            if extra:
                state['revise']['text'] = marked
                state['revise']['marked_after_revise'] = len(extra)
                steps.append({'name': '改后稿补标（无依据句）', 'status': 'ok', 'ms': 0,
                              'detail': '改稿新写进 %d 处无素材依据的表述，已加标记交人工'
                                        % len(extra)})
        except Exception as e:              # noqa: BLE001
            ru.log.warning('改后稿补标失败: %s', e)

        # 终审前用「改后正文」重算核查表：拿第一轮的旧核查表判第二轮，
        # 改好的问题会一直在表里，永远判不过（实测踩过）。
        if rounds > 1:
            st_a = _step('6a/7 复核核查表（改后稿）', A.audit, state['revise']['text'],
                         state['route']['materials'], state['spec'],
                         state['route'].get('conflicts') or [], use_llm=use_llm)
            steps.append(st_a)
            if st_a['status'] == 'ok':
                state['audit'] = st_a['detail']

        if not do_final:
            steps.append({'name': '6/7 终审校核审计（已在配置中关闭）', 'status': 'warn',
                          'ms': 0, 'detail': '按你的流程配置不跑终审模型（不建议关：这是防乱写的最后一道闸）'})
            break

        # ---- 6 终审校核审计（终审智能体） ----
        st = _step(('6/7 终审校核审计（终审智能体）' if rounds == 1
                    else '6c/7 终审复核（第 %d 轮）' % rounds),
                   AG.final_agent, state['revise']['text'], state['spec'], preset,
                   state['audit'], state['route']['materials'],
                   use_llm=use_llm, round_no=rounds)
        steps.append(st)
        if st['status'] != 'ok':
            return _fail(run_id, task_text, steps, '终审失败')
        fin = st['detail']
        fgate = W.final_gate(fin['items'])
        state['final'] = fin
        state['final_gate'] = fgate
        if (not do_final) or fgate['pass'] or rounds >= max_rounds or not use_llm:
            break
        # 终审不通过 → 打回审稿再改一轮（最多 2 轮），绝不假装通过
        nd = dict(state['draft'])
        nd['text'] = state['revise']['text']
        state['draft'] = nd
        steps.append({'name': '6d/7 终审打回（第 %d 轮未通过）' % rounds, 'status': 'warn',
                      'ms': 0, 'detail': '；'.join(fgate['reasons'])[:240]})

    # ---- 6e 定向改稿：终审还剩未闭环项时，按终审原话定点修一次 ----
    # 没有这一步，终审发现的问题（例如「上文四项、下文三项」）永远改不掉：
    # 打回只喂核查表，终审自己的判词进不了核查表，于是轮次跑完照样「未通过」。
    _fg = state.get('final_gate') or {}
    if use_llm and _fg.get('reasons') and not _fg.get('pass'):
        st_t = _step('6e/7 定向改稿（按终审未闭环项）', AG.targeted_fix,
                     state['revise']['text'], _fg.get('reasons') or [],
                     state['spec'], use_llm=use_llm)
        if st_t['status'] == 'ok' and st_t['detail'].get('llm_used'):
            fixed_txt = D.normalize_marks(st_t['detail']['text'])
            # 改完必须重新过同一道终审，不能自己宣布通过
            st_a2 = _step('6f/7 定向改稿后复核核查表', A.audit, fixed_txt,
                          state['route']['materials'], state['spec'],
                          state['route'].get('conflicts') or [], use_llm=use_llm)
            if st_a2['status'] == 'ok':
                state['audit'] = st_a2['detail']
            st_f2 = _step('6g/7 终审复核（定向改稿后）', AG.final_agent, fixed_txt,
                          state['spec'], preset, state['audit'],
                          state['route']['materials'], use_llm=use_llm, round_no=rounds)
            if st_f2['status'] == 'ok':
                state['revise'] = dict(state['revise'])
                state['revise']['text'] = fixed_txt
                state['revise']['targeted'] = st_t['detail'].get('changes') or []
                state['final'] = st_f2['detail']
                # 定向改稿后的这次复核不能算成新的一轮：round 一路传到前端就是
                # 「审稿 N 轮 / 打回 N 轮」，写死 99 时手机上显示成「审稿 99 轮、打回 98 轮」。
                state['final']['targeted'] = True
                state['final_gate'] = W.final_gate(st_f2['detail']['items'])
                steps.append({'name': '6h/7 终审结论（定向改稿后）',
                              'status': 'ok' if state['final_gate']['pass'] else 'warn',
                              'ms': 0,
                              'detail': ('已闭环' if state['final_gate']['pass']
                                         else '仍有未闭环项：' + '；'.join(
                                             state['final_gate']['reasons'])[:200])})
        else:
            steps.append({'name': '6e/7 定向改稿（模型未给出可用正文）', 'status': 'warn',
                          'ms': 0, 'detail': '保留上一轮正文，终审结论照实报'})

    # 6 打包
    st = _step('7/7 输出打包', P.pack, run_id, state['spec'], state['route'],
               state['draft'], state['audit'], state['revise'], out_dir)
    steps.append(st)
    if st['status'] != 'ok':
        return _fail(run_id, task_text, steps, '打包失败')
    state['record'] = st['detail']

    report = _report(run_id, task_text, steps, state)

    # 成稿进「素材与成稿」库：与本次用到的材料互相挂关联，之后能检索、能追溯。
    # 入库口径（用户 2026-12-08 定）：**只收定稿正文**，所以这里只传 final_text；
    # 审稿意见、合规差异核查表、疑点清单、素材索引留在 exports/ 当交付物，
    # 不进库（work_library.add_output 会拒绝这类过程产物）。
    try:
        from kb_core import work_library as WL
        prov = [x for x in ((hints or {}).get('provided') or [])
                if str(x.get('text') or '').strip()]
        wid = str((hints or {}).get('work_id') or '')
        if not wid and (hints or {}).get('sid'):
            vid = (hints or {}).get('sid')
            from kb_core import materials as AM
            wid = AM.work_id_of(vid)
        final_text = (state.get('revise') or {}).get('text') or (state.get('draft') or {}).get('text') or ''
        title = '%s_定稿' % ((state.get('spec') or {}).get('genre') or '文稿')
        r = WL.add_output(title, final_text, work_id=wid, task=task_text, run_id=run_id,
                          material_names=[str(x.get('source_name') or x.get('name') or '')
                                          for x in prov])
        report['library'] = {'lib': WL.LIB, 'output_id': r.get('id'),
                            'kpage': r.get('kpage'), 'chunks': r.get('chunks'),
                            'materials': r.get('materials'), 'work_id': r.get('work_id')}
    except Exception as e:                       # noqa: BLE001
        ru.log.warning('成稿进素材库失败: %s', e)
        report['library'] = {'lib': '素材与成稿', 'error': str(e)[:160]}

    _save(report)
    return report


def _fail(run_id, task_text, steps, reason):
    report = {'run_id': run_id, 'ok': False, 'task': task_text, 'reason': reason,
              'steps': steps, 'outputs': {}, 'created': time.strftime('%Y-%m-%d %H:%M:%S')}
    _save(report)
    return report


def _report(run_id, task_text, steps, state):
    spec = state['spec']
    route = state['route']
    draft = state['draft']
    aud = state['audit']
    rev = state['revise']
    rec = state['record']
    return {
        'run_id': run_id, 'ok': True, 'task': task_text,
        'created': time.strftime('%Y-%m-%d %H:%M:%S'),
        'spec': spec,
        'steps': [{'name': s['name'], 'status': s['status'], 'ms': s['ms'],
                   'detail': (s.get('detail') if isinstance(s.get('detail'), str) else '')}
                  for s in steps],
        'provided_count': int(state.get('prov_count') or 0),
        'materials': {
            'total': len(route['materials']),
            'by_lib': {lib: sum(1 for m in route['materials'] if m['lib'] == lib)
                       for lib in dict.fromkeys(m['lib'] for m in route['materials'])},
            'libs_used': route['libs_used'],
            'libs_disabled': route['libs_disabled'],
            'conflicts': len(route.get('conflicts') or []),
        },
        'draft': {
            'chars': len(draft.get('text') or ''),
            'unsupported': len(draft.get('unsupported') or []),
            'missing_sections': draft.get('missing_sections') or [],
            'llm_used': draft.get('llm_used', False),
        },
        'audit': {'score': aud['score'], 'rows': len(aud.get('rows') or []),
                  'by_lib': aud.get('by_lib') or {},
                  'rows_preview': (aud.get('rows') or [])[:8]},
        'revise': {'applied': rev.get('applied'), 'skipped': len(rev.get('skipped') or []),
                   'changes_preview': (rev.get('changes') or [])[:8]},
        'workflow': {
            'id': (state.get('preset') or {}).get('id'),
            'name': (state.get('preset') or {}).get('name'),
            'doc': (state.get('preset') or {}).get('doc'),
            'stages': ['起草', '审核修改润色', '终审校核审计'],
            'draft_gate': {'pass': (state.get('draft_gate') or {}).get('pass'),
                           'checks': (state.get('draft_gate') or {}).get('checks') or [],
                           'warns': (state.get('draft_gate') or {}).get('warns') or []},
            'review_gate': {'pass': (state.get('review_gate') or {}).get('pass'),
                            'checks': (state.get('review_gate') or {}).get('checks') or []},
            'final': {'verdict': (state.get('final') or {}).get('verdict'),
                      'items': (state.get('final') or {}).get('items') or [],
                      'rounds': (state.get('final') or {}).get('round') or 1,
                      'llm_used': (state.get('final') or {}).get('llm_used')},
            'review_rounds': (state.get('final') or {}).get('round') or 1,
            'issues': len((state.get('revise') or {}).get('changes') or []),
        },
        'outputs': rec.get('outputs') or {},
        'run_json': rec.get('run_json') or '',
        'pending': _pending_list(state),
        'evidence': _evidence(state),
        # 定稿正文原样带回：用户 2026-12-08 要求「在对话框里把原文打出来」——
        # 只给一个服务器路径/下载按钮，手机微信里根本打不开，等于没交稿。
        # 前端直接铺在回答上方（可收可复制），文件仍照旧打包下载。
        'final_text': (rev.get('text') or draft.get('text') or ''),
    }


def _evidence(state: dict) -> dict:
    """出稿后给用户「看依据」用的一包东西：引了哪些素材、核了哪些句。

    用户 2026-12-08 要求：稿子出来以后要能往下拉，看到它到底引用了哪些
    对话记录/材料/标准，以及核查表逐条对的是哪句、出自哪。
    这里只做汇总与标注（哪条素材的标准号/摘录确实进了定稿），不改正文；
    截断长度是为了手机端一屏能读，完整原文在交付物与知识页里。
    """
    route = state.get('route') or {}
    mats = route.get('materials') or []
    final = ((state.get('revise') or {}).get('text')
             or (state.get('draft') or {}).get('text') or '')
    flat = re.sub(r'\s+', '', final or '')

    def _used(m: dict) -> bool:
        for tok in str(m.get('std_no') or '').split(','):
            t = re.sub(r'\s+', '', tok)
            if t and t in flat:
                return True
        ex = re.sub(r'\s+', '', str(m.get('excerpt') or m.get('text') or ''))
        return len(ex) >= 16 and ex[:24] in flat

    rows = []
    for i, m in enumerate(mats[:40], 1):
        text = str(m.get('text') or '')
        rows.append({
            'n': i,
            'lib': str(m.get('lib') or '')[:20],
            'title': str(m.get('title') or '')[:80],
            'source': str(m.get('source') or '')[:120],
            'anchor': str(m.get('anchor') or '')[:40],
            'std': str(m.get('std_no') or '')[:60],
            'chars': len(text),
            'excerpt': re.sub(r'\s+', ' ', str(m.get('excerpt') or text))[:220],
            'used': _used(m),
        })

    checks = []
    for i, r in enumerate((state.get('audit') or {}).get('rows') or [], 1):
        checks.append({
            'n': i,
            'frag': str(r.get('原文片段') or '')[:120],
            'rule': str(r.get('规范原文') or '')[:160],
            'problem': str(r.get('不符合点') or '')[:120],
            'fix': str(r.get('修改建议') or '')[:120],
            'lib': str(r.get('来源库') or '')[:20],
            'no_basis': bool(r.get('无依据')),
        })

    by_lib = {}
    for r in rows:
        by_lib[r['lib']] = by_lib.get(r['lib'], 0) + 1
    return {
        'materials': rows,
        'total': len(mats),
        'shown': len(rows),
        'used': sum(1 for r in rows if r['used']),
        'by_lib': by_lib,
        'checks': checks[:40],
        'checks_total': len(checks),
        'conflicts': (route.get('conflicts') or [])[:10],
        'provided': int(state.get('prov_count') or 0),
    }


def _pending_list(state):
    """给对话窗口直接展示的「待人工确认」摘要。"""
    out = []
    for u in (state['draft'].get('unsupported') or [])[:6]:
        # 句子末尾自带【无检索依据…】标记，先摘掉再截断：直接切 [:60] 会把标记切成
        # 半截，再接上「（原因）」，对话里就出现「…需人工确认（断言…））」这种坏括号
        # （2026-12-08 实测）。这里正文只显示原句，原因单独放括号里。
        s_text = (u.get('sentence') or '').replace(D.MARK, '')
        for _m in re.findall(r'【无检索依据[^】]*】', s_text):
            s_text = s_text.replace(_m, '')
        s_text = s_text.strip().rstrip('。；，')
        out.append('无检索依据：%s。→ %s' % (s_text[:58], u.get('reason', '')))
    for s in (state['revise'].get('skipped') or [])[:4]:
        if isinstance(s, dict) and s.get('problem'):
            out.append('未能自动改：%s（%s）' % (str(s.get('loc') or '全文')[:40],
                                            str(s.get('problem') or '')[:60]))
        elif isinstance(s, dict):
            out.append('未能自动改：核查表第 %s 条 %s'
                       % (s.get('row') or '?', s.get('reason') or s.get('frag') or ''))
    fg = state.get('final_gate') or {}
    for r in (fg.get('reasons') or [])[:5]:
        out.append('终审未通过：%s' % str(r)[:100])
    if state['draft'].get('missing_sections'):
        out.append('漏写章节已补占位：%s' % '、'.join(state['draft']['missing_sections']))
    return out


def _save(report):
    try:
        os.makedirs(RUN_ROOT, exist_ok=True)
        p = os.path.join(RUN_ROOT, '%s.report.json' % report['run_id'])
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    except Exception as e:  # noqa: BLE001
        ru.log.warning('运行报告落盘失败: %s', e)


def resume(run_id: str) -> dict:
    """读回一次运行（前端/复盘用）。"""
    p = os.path.join(RUN_ROOT, '%s.report.json' % run_id)
    if not os.path.exists(p):
        return {}
    with open(p, encoding='utf-8') as f:
        return json.load(f)
