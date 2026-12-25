# 由 scripts/extract_kb_core.py 从 rag-stack/writing_v2/agents.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""writing_v2.agents — 三个角色的智能体（起草 / 审稿 / 终审）。

为什么要拆成三个「智能体」而不是一次调用：一次调用里让模型「写完自己审」，
它永远会说自己写得好（早期实测：自检那一步模型回「已核对，无问题」，
而条款其实被砍了一半）。拆开之后：
  * 审稿智能体先出**问题清单**（对照素材与文种规范），再按清单改，改动留痕；
  * 终审智能体只做判定（逐项 pass/fail/warn），不改文本，避免「边审边改、越改越乱」。

本模块的模型调用全部关思考链（推理型模型会把 token 烧在 reasoning 上，
正文被拦腰截断——2026-12-06 实测过的坑）。模型不可用时退到确定性路径：
审稿退成 `revise.revise`（按核查表逐条替换），终审退成纯规则判定。
"""
from __future__ import annotations

import json
import re

from kb_core import model_port
from kb_core.writing import draft as D
from kb_core.writing import revise as RV
from kb_core.writing import router as R

NO_THINK = {'thinking': {'type': 'disabled'}}
MARK = D.MARK

REVIEW_SYS = (
    '你是国企文稿的审稿人，只做两件事：挑问题、按清单改。\n'
    '硬规矩：\n'
    '1. 只依据给定的【素材】和【文种规范】挑问题，不许凭印象加要求。\n'
    '2. 每条问题必须指明位置（原文片段，20 字内）与具体改法，不许写「建议优化」这种空话。\n'
    '3. 改稿只能改有问题的地方，保留原意、数据和章节结构。\n'
    '   不许新增素材里没有的具体信息（会议地点、主持人、人名、数字、文号都不许编）；\n'
    '   确实该写而素材里没有的，写进 issues 让用户补，**不要往正文里塞【待确认】占位符**\n'
    '   （塞满占位符的稿子既不能交付，也会让终审判要素不可用）。\n'
    '4. 只输出 JSON，不要解释、不要 Markdown 代码块。\n'
    'JSON 结构：{"issues":[{"loc":"原文片段","problem":"问题","severity":"blocker|high|medium|low",'
    '"fix":"具体改法"}],"revised":"修改后的完整正文","changes":[{"before":"改前","after":"改后",'
    '"why":"理由"}]}'
)

FINAL_SYS = (
    '你是终审员，只判定不改稿。逐项检查文稿是否达到交付标准，宁可判「不合规」也不要放过。\n'
    '判定口径（重要）：\n'
    '  * 正文里标了「【待确认…】」的内容，是**已按规矩标出、交给人工确认**的项，算 warn，不算 fail；\n'
    '  * 只有「该写的要素没写」「写了但与素材矛盾」「标准号失效」「数据对不上」才算 fail；\n'
    '  * 一处待确认就判全文不合规，等于永远交不出稿——把范围限制在该项本身。\n'
    '只输出 JSON：{"items":[{"name":"检查项","verdict":"pass|fail|warn","note":"依据（原文片段）"}],'
    '"verdict":"pass|needs_revision"}'
)


def _json_of(text: str):
    s = str(text or '').strip()
    s = re.sub(r'^```(?:json)?|```$', '', s, flags=re.M).strip()
    try:
        return json.loads(s)
    except Exception:  # noqa: BLE001
        m = re.search(r'\{.*\}', s, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:  # noqa: BLE001
                return None
    return None


def _ask(system: str, prompt: str, max_tokens: int) -> str:
    return model_port.chat(
        [{'role': 'system', 'content': system}, {'role': 'user', 'content': prompt}],
        temperature=0.1, max_tokens=max_tokens, retries=1, extra=NO_THINK) or ''


def _mat_block(materials: list[dict], each: int = 700, limit: int = 8) -> str:
    """给审稿/终审看的素材摘录：每个来源文件先占一条，再按顺序补满。

    为什么不能直接取前 limit 条：对话类素材按日期排，12-07 一个文件就占十几块，
    取前 8 条全是它 —— 终审于是判定「素材里没有 12-08」，把一篇完全有依据的稿子
    打回重改（2026-12-08 实测：第 1 轮终审正是这个假阳性）。按来源分层能让
    审稿看见「这两天各有哪些依据」。
    """
    mats = materials or []
    # 素材本来就少（对话任务常是十几条）时，别只给审稿看 8 条：写稿时用了 21 条依据，
    # 审稿只看到 8 条就会判「这些断言素材里没有」，把有依据的稿子打回（2026-12-08 实测）。
    if len(mats) <= 24:
        limit, each = len(mats), each
    head, seen, rest = [], set(), []
    for m in mats:
        key = m.get('source') or m.get('title') or ''
        if key not in seen and len(head) < limit:
            seen.add(key)
            head.append(m)
        else:
            rest.append(m)
    out = (head + rest)[:limit]
    lines = []
    for i, m in enumerate(out, 1):
        lines.append('[%d]《%s》%s' % (i, m.get('title') or '', (m.get('text') or '')[:each]))
    return '\n'.join(lines)


def _seed_issues(audit: dict) -> list[dict]:
    """核查表里已经查明的问题，直接作为审稿的问题清单（有原文对照）。"""
    out = []
    for r in (audit or {}).get('rows') or []:
        sev = {'高': 'high', '中': 'medium', '低': 'low'}.get(str(r.get('严重程度') or ''), 'medium')
        out.append({
            'loc': str(r.get('原文片段') or '')[:40],
            'problem': str(r.get('不符合点') or '')[:120],
            'severity': sev,
            'fix': str(r.get('修改建议') or '')[:160],
            'from': '核查表', 'status': 'open',
        })
    return out


def review_agent(text: str, spec: dict, preset: dict, audit: dict,
                 materials: list[dict], *, round_no: int = 1,
                 use_llm: bool = True) -> dict:
    """审稿智能体：出问题清单 + 按清单改。返回 {'text','issues','changes','llm_used'}。"""
    text = str(text or '')
    issues = _seed_issues(audit)
    llm_used = False
    revised, changes = text, []

    if use_llm:
        prompt = (
            '【文种】%s｜【受众】%s\n【本次要办成的事】%s\n'
            '【审稿重点】\n- %s\n\n【素材（唯一事实来源）】\n%s\n\n'
            '【待审稿】\n%s\n\n'
            '【必须保留的章节标题与顺序】%s\n'
            '第 %d 轮审稿：先列问题（最多 12 条），再给修改后的完整正文；'
            '章节标题与顺序一个字都不许动，只改正文。'
            '注意：素材里没有的具体信息（地点/主持人/人名/文号）不要编、也不要塞【待确认】占位符，'
            '写进 issues 让用户补。'
            % (spec.get('genre'), spec.get('audience'), spec.get('scenario'),
               '\n- '.join(preset.get('review_focus') or ['条款是否被简化、要素是否缺失']),
               '、'.join(preset.get('sections') or ['（沿用原文结构）']),
               _mat_block(materials), text[:9000], round_no)
        )
        try:
            out = _ask(REVIEW_SYS, prompt, 6000)
            data = _json_of(out)
            if isinstance(data, dict):
                rev = str(data.get('revised') or '').strip()
                if len(rev) >= max(120, int(len(text) * 0.4)):
                    revised = rev
                    llm_used = True
                for it in (data.get('issues') or [])[:12]:
                    if not isinstance(it, dict):
                        continue
                    issues.append({
                        'loc': str(it.get('loc') or '')[:40],
                        'problem': str(it.get('problem') or '')[:120],
                        'severity': str(it.get('severity') or 'medium')[:10],
                        'fix': str(it.get('fix') or '')[:160],
                        'from': '审稿', 'status': 'open',
                    })
                for ch in (data.get('changes') or [])[:20]:
                    if isinstance(ch, dict) and ch.get('after'):
                        changes.append({'before': str(ch.get('before') or '')[:120],
                                        'after': str(ch.get('after') or '')[:160],
                                        'why': str(ch.get('why') or '')[:80]})
        except Exception:  # noqa: BLE001 模型不可用 → 确定性修订
            llm_used = False

    # 审稿把章节改丢了 = 不合格的改稿：直接回退到草稿（确定性修订照做），
    # 并把这件事记成 high 问题进待确认清单——不能让「越审越少」混过去。
    if llm_used and preset.get('sections'):
        from kb_core.writing import workflows as W
        got, miss = W._section_hits(revised, preset['sections'])
        if miss:
            revised = text
            llm_used = False
            # 这一版改稿被整段丢弃了，它挑的问题也随之作废（不能拿作废稿的意见去卡下一轮，
            # 否则每轮都留一堆 open 的 high，终审永远打回）
            issues = [x for x in issues if x.get('from') != '审稿']
            issues.append({'loc': '全文', 'problem': '审稿改稿丢失章节（%s），已回退到草稿'
                           % '、'.join(miss), 'severity': 'medium',
                           'fix': '下一轮重新审稿时保留全部章节', 'from': '门禁',
                           'status': 'skipped', 'note': '已回退，不影响交付'})

    # 核查表的问题必须落到文本上（模型没改到的，用确定性替换补上）
    fixed = RV.revise(revised, audit or {'rows': []})
    out_text = fixed.get('text') or revised
    det_changes = list(fixed.get('changes') or [])
    skipped = list(fixed.get('skipped') or [])
    for ch in det_changes:
        changes.append({'before': str(ch.get('before') or '')[:120],
                        'after': str(ch.get('after') or '')[:160],
                        'why': str(ch.get('why') or '按核查表修订')[:80]})
    # 处置结论：改上的记 fixed，改不了的记 skipped（进待人工确认）
    det_before = {str(c.get('before') or '')[:30] for c in det_changes}
    det_skip = {str(s.get('row')) for s in skipped if s.get('row') is not None}
    for i, it in enumerate(issues, 1):
        if it['from'] != '核查表':
            it['status'] = 'fixed' if llm_used else it.get('status', 'open')
            continue
        it['status'] = 'fixed' if (it['loc'][:30] in det_before or i not in det_skip) else 'skipped'
        if it['status'] == 'skipped':
            it['note'] = '需人工确认：' + (it.get('fix') or '')[:60]
    return {'text': out_text, 'issues': issues, 'changes': changes,
            'llm_used': llm_used, 'round': round_no}


def _det_items(text: str, preset: dict, audit: dict) -> list[dict]:
    """确定性终审项（不依赖模型，任何情况都跑）。"""
    from kb_core.writing import workflows as W
    items = []
    rows = (audit or {}).get('rows') or []
    ungrounded = (audit or {}).get('ungrounded')
    if ungrounded is None:
        ungrounded = sum(1 for row in rows if row.get('无依据'))
    try:
        ungrounded = max(0, int(ungrounded or 0))
    except (TypeError, ValueError):
        ungrounded = 0
    gate = W.draft_gate(text, preset, ungrounded)
    for c in gate['checks']:
        # 与起草门禁同一口径：只有 blocking 项判 fail，其余（篇幅略短、无依据比例）判 warn
        items.append({'id': 'det-' + c['id'], 'name': c['name'],
                      'verdict': 'pass' if c['ok'] else ('fail' if c.get('blocking') else 'warn'),
                      'note': c.get('note') or ''})
    hi = [r for r in rows if str(r.get('严重程度') or '') == '高']
    # 「素材里找不到依据、已按规矩打标」不是硬伤——那正是规矩要求的行为；
    # 真正算硬伤的是「条款被简化 / 标准过期 / 要素缺失 / 数据不一致」这类。
    def _is_marked(r):
        return '找不到依据' in str(r.get('不符合点') or '') or \
               '推演内容' in str(r.get('不符合点') or '')
    real = [r for r in hi if not _is_marked(r)]
    marked = [r for r in hi if _is_marked(r)]
    items.append({'id': 'det-high', 'name': '未闭环的高风险项（%d）' % len(real),
                  'verdict': 'pass' if not real else 'fail',
                  'note': '；'.join(str(r.get('不符合点') or '')[:40] for r in real[:3])})
    items.append({'id': 'det-marked', 'name': '无依据句已打标（%d 处，交人工）' % len(marked),
                  'verdict': 'warn' if marked else 'pass',
                  'note': '；'.join(str(r.get('原文片段') or '')[:36] for r in marked[:3])})
    stds = {s for r in rows for s in R.std_nos(str(r.get('不符合点') or ''))
            if '过期' in str(r.get('不符合点') or '') or '作废' in str(r.get('不符合点') or '')}
    items.append({'id': 'det-std', 'name': '标准号时效',
                  'verdict': 'pass' if not stds else 'fail',
                  'note': ('涉及失效标准：' + '、'.join(sorted(stds)[:3])) if stds else ''})
    pending = str(text or '').count('【待确认')
    items.append({'id': 'det-pending', 'name': '待确认标记（%d 处）' % pending,
                  'verdict': 'pass' if 0 <= pending <= 4 else 'warn',
                  'note': '' if pending <= 4 else '需人工确认的句子偏多'})
    return items


TARGETED_SYS = (
    '你是终审后的定稿编辑。给你一份文稿和终审未闭环的条数，只做一件事：'
    '把这些条数指出的问题改掉，其余内容一字不动（不许重写、不许增删章节、不许换标题）。\n'
    '硬约束：\n'
    '1. 数字、交付项数量、条款编号必须全文一致（例如上文写四项，下文就不能写三项）；\n'
    '2. 不许新增素材里没有的事实、数字、标准号；确实需要补充的，写进 issues 交给人工；\n'
    '3. 只输出 JSON：{"revised":"修改后的完整正文","changes":[{"before":"改前","after":"改后",'
    '"why":"对应哪条未闭环项"}]}\n'
    '4. 输出正文保持原来的分节写法（每节第一行「【小节】章节名」），不要 Markdown。'
)


def targeted_fix(text: str, reasons: list[str], spec: dict, *,
                 use_llm: bool = True) -> dict:
    """按「终审未闭环项」做一次定点改稿。

    为什么需要它：终审判 fail 后会打回审稿，但审稿只吃核查表（audit rows），
    终审自己发现的问题（例如「上面写四项、下面写三项」）从来进不了核查表，
    于是轮次跑完还是那几条 —— 用户在结果里看到「终审未通过」，稿子却没人改。
    这里把终审的原话交给模型定点修一次，改完仍走终审，不通过照样如实报。
    """
    out = {'text': text, 'changes': [], 'llm_used': False}
    if not use_llm or not text or not reasons:
        return out
    prompt = ('【文种】%s\n\n【终审未闭环项】\n%s\n\n【待改文稿】\n%s\n\n只输出 JSON。'
              % (spec.get('genre') or '文稿',
                 '\n'.join('- ' + str(r)[:200] for r in reasons[:8]), text[:12000]))
    try:
        data = _json_of(_ask(TARGETED_SYS, prompt, 4000))
    except Exception:  # noqa: BLE001
        return out
    if not isinstance(data, dict):
        return out
    revised = str(data.get('revised') or '').strip()
    # 改坏的保护：新正文不能短一半、不能丢分节标记（模型偶尔只回一段）
    if len(revised) < len(text) * 0.5 or revised.count('【小节】') < max(1, text.count('【小节】') // 2):
        return out
    changes = [c for c in (data.get('changes') or []) if isinstance(c, dict)][:20]
    return {'text': revised, 'changes': changes, 'llm_used': True}


def final_agent(text: str, spec: dict, preset: dict, audit: dict,
                materials: list[dict], *, use_llm: bool = True,
                round_no: int = 1) -> dict:
    """终审智能体：逐项判定，不改文本。返回 {'items','verdict','llm_used'}。"""
    items = _det_items(text, preset, audit)
    # 规则已经判不合规时不再花一次模型调用：反正要打回，先省钱省时间
    hard_fail = any(x['verdict'] == 'fail' for x in items)
    llm_used = False
    if use_llm and not hard_fail:
        checks = preset.get('final_checks') or ['文种要素齐全', '数据与口径一致',
                                                '标准号时效与写法', '引用与依据可核对']
        prompt = ('【文种】%s｜【受众】%s\n【检查项】\n- %s\n\n'
                  '【素材（事实来源）】\n%s\n\n【待终审文稿】\n%s\n\n'
                  '对每个检查项给出 pass / fail / warn 与依据（引用原文片段）。'
                  % (spec.get('genre'), spec.get('audience'), '\n- '.join(checks),
                     _mat_block(materials), text[:9000]))
        try:
            data = _json_of(_ask(FINAL_SYS, prompt, 1600))
            if isinstance(data, dict):
                for it in (data.get('items') or [])[:8]:
                    if not isinstance(it, dict):
                        continue
                    v = str(it.get('verdict') or '').lower()
                    if v not in ('pass', 'fail', 'warn'):
                        continue
                    items.append({'id': 'llm-' + str(len(items)), 'name': str(it.get('name') or '检查项')[:30],
                                  'verdict': v, 'note': str(it.get('note') or '')[:120]})
                llm_used = True
        except Exception:  # noqa: BLE001
            llm_used = False
    verdict = 'pass' if all(x['verdict'] != 'fail' for x in items) and items else 'needs_revision'
    return {'items': items, 'verdict': verdict, 'llm_used': llm_used, 'round': round_no}
