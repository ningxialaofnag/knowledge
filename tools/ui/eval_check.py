#!/usr/bin/env python3
"""P4-T5 评估优化断言：摘要在上、明细可展开、颜色与字级同一套语言。

用法:
    ./venv/bin/python tools/ui/eval_check.py
前置: 知识中枢在 127.0.0.1:8765 上跑着。

只管呈现：质量分、七维指标、风险、知识库事实、检索抽样与问题用例的数据/口径/动作未改。
"""
from __future__ import annotations

import json
import os
import urllib.request

from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765')
FAILS: list[str] = []

# 和 templates/main.html 的 evalTone() 保持同一套分档
TONE_RGB = {
    'good': 'rgb(62, 125, 97)',    # #3E7D61
    'warn': 'rgb(181, 149, 95)',   # #B5955F
    'alert': 'rgb(166, 106, 24)',  # #A66A18
    'bad': 'rgb(178, 58, 58)',     # #B23A3A
}


def check(name: str, ok: bool, detail: str = '') -> None:
    print(('  ok   ' if ok else '  FAIL ') + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def _chromium() -> str:
    cands = [
        os.environ.get('KB_CHROMIUM'),
        '/usr/bin/chromium',
        '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    ]
    return next((c for c in cands if c and os.path.exists(c)), '/usr/bin/chromium')


def fetch_eval() -> dict:
    with urllib.request.urlopen(BASE + '/api/eval', timeout=90) as r:
        return json.load(r)


def js_nfmt(n) -> str:
    """和 main.html 的 nfmt() 一致，只用于比较摘要里的覆盖数字。"""
    n = int(n or 0)
    if n >= 1000000:
        return f'{n / 1000000:.1f}M'
    if n >= 10000:
        return f'{n / 1000:.1f}k'
    return f'{n:,}'


def js_num(v) -> str:
    v = float(v or 0)
    return str(int(v)) if v == int(v) else f'{v:g}'


def tone(v) -> str:
    v = float(v or 0)
    return 'good' if v >= 85 else 'warn' if v >= 65 else 'alert' if v >= 45 else 'bad'


def metric_label(m: dict) -> str:
    key = (m.get('key') or '').strip()
    name = (m.get('name') or '').strip()
    if key and name.lower().startswith(key.lower()):
        name = name[len(key):].strip()
    return name or key or '指标'


def wait_eval(pg, expected: int) -> None:
    pg.goto(BASE + '/?page=eval', wait_until='domcontentloaded', timeout=90000)
    pg.wait_for_function(
        """n => document.querySelector('#v-eval') &&
                 document.querySelector('#v-eval').classList.contains('active') &&
                 document.querySelectorAll('#metricRows .metric-row').length === n &&
                 document.querySelectorAll('#evalSpectrum .eval-point').length === n &&
                 document.querySelector('#scoreVal').textContent.trim() !== '-'""",
        arg=expected, timeout=45000,
    )
    pg.wait_for_timeout(250)


SNAP = """() => {
  const q = s => document.querySelector(s);
  const qa = s => [...document.querySelectorAll(s)];
  const cs = e => e ? getComputedStyle(e) : null;
  const box = e => {
    if (!e) return null;
    const r = e.getBoundingClientRect();
    return {l: Math.round(r.left), t: Math.round(r.top), w: Math.round(r.width),
            h: Math.round(r.height), r: Math.round(r.right), b: Math.round(r.bottom)};
  };
  const toneOf = e => ['good', 'warn', 'alert', 'bad'].find(t => e.classList.contains('tone-' + t)) || '';
  const text = (e, sel) => {
    const x = e && e.querySelector(sel);
    return x ? x.textContent.trim() : '';
  };
  const visible = e => !!(e && (e.checkVisibility ? e.checkVisibility() : e.getClientRects().length));
  const summary = q('#evalSummary');
  const metrics = qa('#metricRows .metric-row').map(row => ({
    key: row.dataset.key || '',
    label: text(row, '.metric-title b'),
    value: text(row, '.metric-val'),
    tone: toneOf(row),
    formula: text(row, '.metric-formula'),
    fillColor: cs(row.querySelector('.metric-fill')).backgroundColor,
    valueColor: cs(row.querySelector('.metric-val')).color,
  }));
  const points = qa('#evalSpectrum .eval-point').map(p => ({
    key: p.dataset.key || '',
    value: text(p, 'b'),
    name: text(p, '.eval-point-name'),
    tone: toneOf(p),
    valColor: cs(p.querySelector('b')).color,
    barColor: cs(p.querySelector('.eval-point-track i')).backgroundColor,
  }));
  const details = qa('#v-eval details').map(d => ({
    id: d.id, open: d.open, title: text(d, '.eval-sec-title'),
    hint: text(d, '.eval-sec-hint'),
    summaryH: box(d.querySelector('summary')).h,
    top: box(d.querySelector('summary')).t,
    bottom: box(d.querySelector('summary')).b,
    summarySW: d.querySelector('summary').scrollWidth,
    summaryCW: d.querySelector('summary').clientWidth,
  }));
  return {
    view: (q('.view.active') || {}).id || '',
    title: (q('#pageTitle') || {}).textContent || '',
    graph: document.body.classList.contains('graph-page'),
    pageHead: (q('#v-eval .page-head h1') || {}).textContent || '',
    summaryAfterHead: (() => { const ph=q('#v-eval .page-head'); return !!(ph && ph.nextElementSibling && ph.nextElementSibling.id === 'evalSummary'); })(),
    firstChild: q('#v-eval').firstElementChild && q('#v-eval').firstElementChild.id,
    summaryCount: qa('#v-eval .eval-summary').length,
    summaryBox: box(summary),
    summaryH: box(summary).h,
    summaryBg: cs(summary).backgroundImage,
    grade: (q('#scoreGrade') || {}).textContent || '',
    score: (q('#scoreVal') || {}).textContent || '',
    scoreTone: toneOf(q('#evalScore')),
    scoreFont: parseFloat(cs(q('#scoreVal')).fontSize),
    kpiFont: parseFloat(cs(q('#evalCover')).fontSize),
    pointFont: parseFloat(cs(q('#evalSpectrum .eval-point b')).fontSize),
    arcStroke: cs(q('#scoreArc')).stroke,
    cover: (q('#evalCover') || {}).textContent || '',
    riskSummary: (q('#evalRiskSummary') || {}).textContent || '',
    problemSummary: (q('#evalProblemSummary') || {}).textContent || '',
    missingSummary: (q('#evalMissingSummary') || {}).textContent || '',
    riskTone: toneOf(q('#evalRiskSummary')),
    problemTone: toneOf(q('#evalProblemSummary')),
    missingTone: toneOf(q('#evalMissingSummary')),
    kpiLabels: qa('#v-eval .eval-kpi span').map(e => e.textContent.trim()),
    legend: qa('#v-eval .eval-legend i').map(e => ({txt: e.textContent.trim(), tone: toneOf(e)})),
    points,
    metrics,
    details,
    evalTime: (q('#evalTime') || {}).textContent || '',
    metricHint: (q('#evalMetricHint') || {}).textContent || '',
    riskCount: (q('#riskCount') || {}).textContent || '',
    problemCount: (q('#problemCount') || {}).textContent || '',
    missingCount: (q('#missingCount') || {}).textContent || '',
    riskItems: qa('#riskList .risk-item').length,
    riskListH: q('#riskList') ? q('#riskList').offsetHeight : 0,
    factChips: qa('#factChips .fact-chip').length,
    benchRows: qa('#benchRows .eval-bench-row').length,
    problemRows: qa('#problemDocs .eval-doc-row').length,
    problemEmpty: qa('#problemDocs .empty').length,
    missingRows: qa('#missingKpages .eval-doc-row').length,
    missingEmpty: qa('#missingKpages .empty').length,
    metricRowsH: q('#metricRows') ? q('#metricRows').offsetHeight : 0,
    factsH: q('#factChips') ? q('#factChips').offsetHeight : 0,
    problemsH: q('#problemDocs') ? q('#problemDocs').offsetHeight : 0,
    metricVisible: visible(q('#metricRows')),
    factsVisible: visible(q('#factChips')),
    problemsVisible: visible(q('#problemDocs')),
    riskVisible: visible(q('#riskList')),
    metricCount: qa('#metricRows .metric-row').length,
    benchCount: qa('#benchRows .eval-bench-row').length,
    factCount: qa('#factChips .fact-chip').length,
    tabular: cs(summary).fontVariantNumeric,
    secTabular: cs(q('#evalMetrics')).fontVariantNumeric,
    btnBox: box(q('#evalSummary .btn')),
    btnText: (q('#evalSummary .btn') || {}).textContent || '',
    btnOnclick: (q('#evalSummary .btn') || {}).getAttribute('onclick') || '',
    docSW: document.documentElement.scrollWidth,
    iw: innerWidth,
    contentSW: q('#contentArea').scrollWidth,
    contentCW: q('#contentArea').clientWidth,
    wide: qa('#v-eval *').filter(e => {
      const r = e.getBoundingClientRect();
      return r.width > 0 && (r.right > innerWidth + 1 || r.left < -1);
    }).slice(0, 10).map(e => (e.id || e.className || e.tagName).toString().slice(0, 60)),
    wideSections: qa('#v-eval details > summary').filter(e => e.scrollWidth > e.clientWidth + 1)
      .map(e => e.parentElement.id),
    ids: ['scoreVal', 'scoreGrade', 'scoreArc', 'evalTime', 'metricRows', 'riskList', 'riskCount',
          'factChips', 'benchRows', 'problemDocs', 'problemCount', 'missingKpages', 'missingCount']
         .map(id => [id, !!q('#' + id)]),
  };
}"""


def main() -> int:
    api = fetch_eval()
    score = float(api.get('total_score') or 0)
    metrics = api.get('metrics') or []
    risks = api.get('risks') or []
    facts = api.get('facts') or {}
    bench = (api.get('bench') or {}).get('rows') or []
    prob = api.get('problem_docs') or []
    miss = api.get('missing_kpages') or []

    expect_risk_tone = 'bad' if any(r.get('level') == 'high' for r in risks) else ('warn' if risks else 'good')
    expect_cover = (js_nfmt(facts.get('kpage_covered')) + ' / ' + js_nfmt(facts.get('docs'))
                    if facts.get('docs') is not None else '—')
    expected = {
        'score': js_num(score),
        'scoreTone': tone(score),
        'cover': expect_cover,
        'risk': f'{len(risks)} 项',
        'problem': f'{len(prob)} 项',
        'missing': f'{len(miss)} 项',
        'riskTone': expect_risk_tone,
        'problemTone': 'bad' if prob else 'good',
        'missingTone': 'alert' if miss else 'good',
        'bench': len(bench),
        'riskItems': len(risks),
        'cards': len(metrics),
    }

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=_chromium())
        for w, h in [(1440, 900), (1024, 768), (768, 1024), (390, 844), (320, 568)]:
            print(f'--- {w}x{h} ---')
            ctx = browser.new_context(viewport={'width': w, 'height': h})
            pg = ctx.new_page()
            errs: list[str] = []
            pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
            pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
            wait_eval(pg, len(metrics))
            m = pg.evaluate(SNAP)

            check(f'{w} 评估页为当前页', m['view'] == 'v-eval' and m['title'] == '评估优化',
                  f"{m['view']} {m['title']}")
            check(f'{w} 非图谱页，浅色内容', not m['graph'], 'body.graph-page')
            check(f'{w} 编辑式标题后紧跟评估摘要', '有据可依' in m['pageHead'] and m['summaryAfterHead'] and m['summaryCount'] == 1,
                  f"{m['pageHead']} / after={m['summaryAfterHead']} cards={m['summaryCount']}")
            check(f'{w} 摘要浅色暖纸底', 'rgb(255, 254, 251)' in m['summaryBg'],
                  m['summaryBg'][:90])
            check(f'{w} 摘要在上、明细在下',
                  m['summaryBox']['b'] <= m['details'][0]['top'],
                  f"{m['summaryBox']} vs metrics {m['details'][0]['title']}")
            check(f'{w} 综合分与分档同源',
                  m['score'] == expected['score'] and m['scoreTone'] == expected['scoreTone']
                  and m['arcStroke'] == TONE_RGB[expected['scoreTone']],
                  f"{m['score']} {m['scoreTone']} {m['arcStroke']}")
            check(f'{w} 等级与更新时刻保留',
                  (api.get('grade') or '') in m['grade'] and '加权七维' in m['grade']
                  and m['evalTime'] not in ('', '-'),
                  f"{m['grade']} / {m['evalTime']}")
            check(f'{w} 摘要统计与接口一致',
                  m['cover'] == expected['cover'] and m['riskSummary'] == expected['risk']
                  and m['problemSummary'] == expected['problem'] and m['missingSummary'] == expected['missing'],
                  f"{m['cover']} / {m['riskSummary']} / {m['problemSummary']} / {m['missingSummary']}")
            check(f'{w} 摘要数字颜色分档',
                  m['riskTone'] == expected['riskTone'] and m['problemTone'] == expected['problemTone']
                  and m['missingTone'] == expected['missingTone'],
                  f"{m['riskTone']} {m['problemTone']} {m['missingTone']}")
            check(f'{w} 四个摘要口径字段齐全',
                  m['kpiLabels'] == ['知识页覆盖', '风险项', '异常文档', '缺知识页'],
                  str(m['kpiLabels']))
            check(f'{w} 七维色阶全部渲染',
                  len(m['points']) == expected['cards'] and len(m['metrics']) == expected['cards']
                  and {x['tone'] for x in m['points']} <= {'good', 'warn', 'alert', 'bad'}
                  and all(x['tone'] == tone(x['value'].rstrip('%')) for x in m['points']),
                  f"{len(m['points'])} / {len(m['metrics'])} / {[x['tone'] for x in m['points']]}")
            check(f'{w} 七维值与接口一致且顺序不变',
                  [x['value'] for x in m['points']] == [js_num(x.get('value')) + '%' for x in metrics]
                  and [x['key'] for x in m['points']] == [str(x.get('key') or '') for x in metrics],
                  f"{[x['value'] for x in m['points']]} / {[js_num(x.get('value')) for x in metrics]}")
            check(f'{w} 图表与数字同色',
                  all(x['valColor'] == TONE_RGB[x['tone']] and x['barColor'] == TONE_RGB[x['tone']]
                      for x in m['points']),
                  str([(x['key'], x['tone'], x['valColor'], x['barColor']) for x in m['points'][:2]]))
            check(f'{w} 色阶图例四项齐全',
                  [x['tone'] for x in m['legend']] == ['good', 'warn', 'alert', 'bad']
                  and len(m['legend']) == 4,
                  str(m['legend']))
            check(f'{w} 摘要数字等宽，字级有层次',
                  'tabular-nums' in m['tabular'] and 'tabular-nums' in m['secTabular']
                  and m['scoreFont'] > m['kpiFont'] > m['pointFont'],
                  f"{m['tabular']} / {m['scoreFont']} {m['kpiFont']} {m['pointFont']}")
            check(f'{w} 明细默认折叠/风险默认展开',
                  [(d['id'], d['open']) for d in m['details']]
                  == [('evalMetrics', False), ('evalRisks', True), ('evalFacts', False), ('evalProblems', False)],
                  str([(d['id'], d['open']) for d in m['details']]))
            check(f'{w} 折叠后只显示摘要与风险',
                  m['riskItems'] == expected['riskItems'] and m['riskListH'] > 0
                  and m['riskVisible'] and not m['metricVisible']
                  and not m['factsVisible'] and not m['problemsVisible'],
                  f"risks={m['riskItems']} {m['riskListH']} / "
                  f"{m['metricVisible']} {m['factsVisible']} {m['problemsVisible']}")
            check(f'{w} 明细标题与计数', m['metricHint'] == f"{expected['cards']} 项"
                  and m['riskCount'] == expected['risk'] and m['problemCount'] == expected['problem']
                  and m['missingCount'] == expected['missing'],
                  f"{m['metricHint']} / {m['riskCount']} / {m['problemCount']} / {m['missingCount']}")
            check(f'{w} 原字段 ID 全部保留', all(ok for _, ok in m['ids']), str(m['ids']))
            check(f'{w} 重新计算入口保留', m['btnText'] == '重新计算'
                  and 'loadEval(true)' in m['btnOnclick'], m['btnOnclick'])

            if w == 1440:
                with pg.expect_response(
                    lambda r: '/api/eval?refresh=1' in r.url, timeout=90000
                ) as recalc:
                    pg.click('#evalSummary .btn')
                check(f'{w} 重新计算真实触发刷新',
                      recalc.value.status == 200,
                      str(recalc.value.status))
                pg.wait_for_timeout(400)

            # 真点一次：七维明细能展开也能收起（原生 details，键盘同样可用）
            pg.click('#evalMetrics > summary')
            pg.wait_for_timeout(180)
            opened = pg.evaluate("() => document.querySelector('#evalMetrics').open")
            opened_rows = pg.evaluate("() => ({rows:document.querySelectorAll('#metricRows .metric-row').length, h:document.querySelector('#metricRows').offsetHeight})")
            pg.click('#evalMetrics > summary')
            pg.wait_for_timeout(150)
            closed = pg.evaluate("() => document.querySelector('#evalMetrics').open")
            check(f'{w} 七维明细点击展开/收起', opened and not closed
                  and opened_rows['rows'] == expected['cards'] and opened_rows['h'] > 0,
                  f"{opened} {opened_rows} -> {closed}")

            # 展开全部明细，检查内容、数据和横向溢出
            pg.evaluate("""() => {
              document.querySelectorAll('#v-eval details').forEach(d => { d.open = true; });
            }""")
            pg.wait_for_timeout(400)
            e = pg.evaluate(SNAP)
            check(f'{w} 展开后事实/抽样/问题全在',
                  e['factChips'] == 13 and e['benchRows'] == expected['bench']
                  and e['problemRows'] == len(prob) and e['problemEmpty'] == (0 if prob else 1)
                  and e['missingRows'] == len(miss) and e['missingEmpty'] == (0 if miss else 1)
                  and e['metricCount'] == expected['cards'],
                  f"facts={e['factChips']} bench={e['benchRows']} prob={e['problemRows']}/{e['problemEmpty']} "
                  f"miss={e['missingRows']}/{e['missingEmpty']} metrics={e['metricCount']}")
            check(f'{w} 明细内数字仍为等宽同色',
                  all(x['valueColor'] == TONE_RGB[x['tone']] and x['fillColor'] == TONE_RGB[x['tone']]
                      for x in e['metrics']),
                  str([(x['key'], x['valueColor'], x['fillColor']) for x in e['metrics'][:2]]))
            check(f'{w} 展开后无横向溢出',
                  e['docSW'] <= e['iw'] and e['contentSW'] <= e['contentCW'] + 1
                  and not e['wide'] and not e['wideSections'],
                  f"{e['docSW']}/{e['iw']} {e['contentSW']}/{e['contentCW']} {e['wide']} {e['wideSections']}")
            check(f'{w} 明细标题可读不挤压',
                  all(d['summarySW'] <= d['summaryCW'] + 1 for d in e['details']),
                  str([(d['id'], d['summarySW'], d['summaryCW']) for d in e['details']]))
            if w <= 560:
                check(f'{w} 触控高度达标',
                      all(d['summaryH'] >= 44 for d in e['details']) and e['btnBox']['h'] >= 44,
                      f"{[d['summaryH'] for d in e['details']]} btn={e['btnBox']['h']}")
            check(f'{w} 控制台无报错', not errs, str(errs[:3]))
            ctx.close()

        browser.close()

    print('== EVAL: %s ==' % ('OK' if not FAILS else f'FAIL {len(FAILS)}'))
    return 0 if not FAILS else 1


if __name__ == '__main__':
    raise SystemExit(main())
