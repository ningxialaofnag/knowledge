#!/usr/bin/env python3
"""P4-T1 知识概览断言：浅色数据总览、大字数字、健康/进度与三档版式。

用法:
    ./venv/bin/python tools/ui/dash_check.py
前置: 知识中枢在 127.0.0.1:8765 上跑着。
只管呈现：指标、体检、流水线、最近文档/对话的数据与接口未改。
"""
from __future__ import annotations

import os

from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765')
FAILS: list[str] = []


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


def wait_dash(pg) -> None:
    pg.goto(BASE + '/?page=dash', wait_until='domcontentloaded', timeout=90000)
    pg.wait_for_timeout(2800)
    try:
        pg.wait_for_function(
            "() => document.querySelectorAll('#pipeline .pipe-row').length === 5"
            " && document.querySelectorAll('#convTrend .conv-bar').length === 14"
            " && document.querySelector('#v-dash').classList.contains('active')"
            " && document.querySelector('#kDoc') &&"
            " document.querySelector('#kDoc').textContent.trim() !== '—'",
            timeout=20000,
        )
    except Exception:
        pass


def metrics(pg) -> dict:
    return pg.evaluate("""() => {
      const q = s => document.querySelector(s);
      const qa = s => [...document.querySelectorAll(s)];
      const cs = e => e ? getComputedStyle(e) : null;
      const box = e => {
        if (!e) return null;
        const b = e.getBoundingClientRect();
        return { l: Math.round(b.left), t: Math.round(b.top), w: Math.round(b.width),
                 h: Math.round(b.height), r: Math.round(b.right), b: Math.round(b.bottom) };
      };
      const cols = e => cs(e).gridTemplateColumns.split(' ').filter(Boolean).length;
      const card = id => q('#v-dash ' + id);
      const pipeFills = qa('#pipeline .pipe-fill');
      const kpiCards = qa('#v-dash .dash-kpi .kpi-card');
      return {
        innerW: innerWidth,
        docOverflow: document.documentElement.scrollWidth - innerWidth,
        view: (q('.view.active') || {}).id || '',
        title: (q('#pageTitle') || {}).textContent || '',
        body: document.body.className,
        missing: ['#ingestCard', '#doctorCard', '#kDoc', '#kNode', '#kEdge', '#kConv',
                  '#assetDonut', '#assetLegend', '#topicBars', '#convTrend', '#pipeline',
                  '#recentDocs', '#recentConv']
                 .filter(sel => !q('#v-dash ' + sel)).map(sel => sel),
        pageHead: (q('#v-dash .page-head h1') || {}).textContent || '',
        cardCount: qa('#v-dash .card').length,
        statusCols: cols(q('#v-dash .dash-status')),
        stageCols: cols(q('#v-dash .dash-stage')),
        headBox: box(q('#v-dash .page-head')),
        ingestBox: box(card('#ingestCard')),
        doctorBox: box(card('#doctorCard')),
        ingestPct: parseFloat(cs(q('#ingestPct')).fontSize),
        ingestPctText: q('#ingestPct').textContent.trim(),
        ingestBadge: q('#ingestBadge').textContent.trim(),
        compileShown: cs(card('#ingestCompile')).display !== 'none'
          && !!q('#ingestCompile').textContent.trim(),
        doctorItems: card('#doctorItems').children.length,
        doctorItemsDisplay: cs(card('#doctorItems')).display,
        doctorItemsCols: cs(card('#doctorItems')).display === 'grid'
          ? cols(card('#doctorItems')) : 1,
        doctorVerdict: card('#doctorVerdict').textContent.trim(),
        kpiCols: cols(q('#v-dash .dash-kpi')),
        kpiCount: kpiCards.length,
        kpiNumSizes: kpiCards.map(e => parseFloat(cs(e.querySelector('.kpi-num')).fontSize)),
        kpiValues: kpiCards.map(e => e.querySelector('.kpi-num').textContent.trim()),
        kpiHeights: kpiCards.map(e => Math.round(e.getBoundingClientRect().height)),
        kpiWidths: kpiCards.map(e => Math.round(e.getBoundingClientRect().width)),
        assetTotal: (q('#assetTotal') || {}).textContent || '',
        assetLegs: card('#assetLegend').children.length,
        assetDonut: card('#assetDonut').style.background || '',
        topicRows: qa('#v-dash #topicBars .topic-row').length,
        pipeStats: q('#pipeline .pipe-stats') ? q('#pipeline .pipe-stats').children.length : 0,
        pipeRows: qa('#pipeline .pipe-row').length,
        pipeFills: pipeFills.map(e => ({
          bg: cs(e).backgroundColor, w: Math.round(e.getBoundingClientRect().width),
          inline: e.getAttribute('style') || '',
        })),
        recentDocs: card('#recentDocs').children.length,
        recentConv: card('#recentConv').children.length,
        convBars: qa('#convTrend .conv-bar').length,
        convSub: (q('#convTrendSub') || {}).textContent || '',
        docStatusTitle: (q('#v-dash .pipe-stats-hd') || {}).textContent || '',
        bottomCols: cols(q('#v-dash .dash-bottom')),
        pipeCardBox: box(card('#pipeline').closest('.card')),
        docsCardBox: box(card('#recentDocs').closest('.card')),
        convCardBox: box(card('#recentConv').closest('.card')),
        light: {
          doctor: cs(card('#doctorCard')).backgroundColor,
          kpi: cs(kpiCards[0]).backgroundColor,
          composer: cs(q('#v-dash .dash-compose .card')).backgroundColor,
          bottom: cs(card('#recentDocs').closest('.card')).backgroundColor,
        },
        oldNames: ['Wiki 知识库', '评估与优化'].filter(t => (q('#v-dash') || {}).innerText.includes(t)),
      };
    }""")
def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=_chromium(),
                                    args=['--no-sandbox', '--disable-dev-shm-usage'])

        # ---------- 1440 桌面 ----------
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        pg = ctx.new_page()
        errs: list[str] = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        wait_dash(pg)
        m = metrics(pg)
        check('1440 落在知识概览', m['view'] == 'v-dash' and m['title'] == '知识概览',
              f"{m['view']} / {m['title']}")
        check('1440 编辑式页面标题存在', '一眼看清' in m['pageHead'], m['pageHead'])
        check('1440 核心模块齐全', not m['missing'] and m['cardCount'] == 11,
              f"{m['missing']} cards={m['cardCount']}")
        check('1440 标题与体检并排、右上不留空', m['stageCols'] == 2
              and abs(m['headBox']['t'] - m['doctorBox']['t']) <= 1
              and m['headBox']['r'] <= m['doctorBox']['l'] + 1
              and abs(m['headBox']['b'] - m['doctorBox']['b']) <= 4,
              f"{m['stageCols']} {m['headBox']} {m['doctorBox']}")
        check('1440 入库卡通栏压扁', m['ingestBox']['t'] >= m['headBox']['b'] - 1
              and m['ingestBox']['l'] <= m['headBox']['l'] + 1
              and m['ingestBox']['r'] >= m['doctorBox']['r'] - 1
              and m['ingestBox']['h'] <= 200,
              f"{m['ingestBox']} {m['headBox']} {m['doctorBox']}")
        check('1440 入库数字大字', m['ingestPct'] >= 44 and '%' in m['ingestPctText'],
              f"{m['ingestPct']} / {m['ingestPctText']}")
        check('1440 知识编译行可见', m['compileShown'], str(m['compileShown']))
        check('1440 体检结论与条目保留', m['doctorItems'] > 0 and m['doctorVerdict'] != '',
              f"{m['doctorItems']} / {m['doctorVerdict']}")
        check('1440 四格 KPI 一排', m['kpiCols'] == 4 and m['kpiCount'] == 4,
              f"{m['kpiCols']} / {m['kpiCount']}")
        check('1440 KPI 数字大字且非空', all(x >= 40 for x in m['kpiNumSizes'])
              and all(x and x != '—' for x in m['kpiValues']), str(m['kpiNumSizes']))
        check('1440 资产构成环形图/主题有数据', m['assetLegs'] >= 5 and 'conic-gradient' in m['assetDonut']
              and m['topicRows'] >= 5, f"{m['assetLegs']} / {m['assetDonut'][:40]} / {m['topicRows']}")
        check('1440 文档状态四类真实计数', '文档状态' in m['docStatusTitle'] and m['pipeStats'] == 4,
              f"{m['docStatusTitle']} / {m['pipeStats']}")
        check('1440 对话趋势 14 天柱图', m['convBars'] == 14 and '最近 14 天' in m['convSub'],
              f"{m['convBars']} / {m['convSub']}")
        check('1440 流水线四状态五步', m['pipeStats'] == 4 and m['pipeRows'] == 5,
              f"{m['pipeStats']} / {m['pipeRows']}")
        check('1440 五条进度条都有颜色', len(m['pipeFills']) == 5 and all(
            f['bg'] not in ('rgba(0, 0, 0, 0)', 'transparent') and f['w'] > 1
            for f in m['pipeFills']), str(m['pipeFills']))
        check('1440 流水线颜色有层次', len({f['bg'] for f in m['pipeFills']}) >= 3,
              str({f['bg'] for f in m['pipeFills']}))
        check('1440 底部左流水线右两张列表', m['bottomCols'] == 2
              and m['pipeCardBox']['l'] <= m['docsCardBox']['l']
              and abs(m['pipeCardBox']['t'] - m['docsCardBox']['t']) <= 1
              and abs(m['pipeCardBox']['b'] - m['convCardBox']['b']) <= 2,
              f"{m['bottomCols']} {m['pipeCardBox']} {m['docsCardBox']} {m['convCardBox']}")
        check('1440 最近文档/对话保留', m['recentDocs'] > 0 and m['recentConv'] > 0,
              f"{m['recentDocs']} / {m['recentConv']}")
        check('1440 卡片保持浅色', all(v and (v.startswith('rgb(') or v.startswith('rgba('))
              for v in m['light'].values()), str(m['light']))
        check('1440 无旧页面名', not m['oldNames'], str(m['oldNames']))
        check('1440 无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('1440 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 1280 窄笔记本：顶部开始并排，KPI 仍四列 ----------
        ctx = browser.new_context(viewport={'width': 1280, 'height': 900})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        wait_dash(pg)
        m = metrics(pg)
        check('1280 标题与体检并排、入库通栏', m['stageCols'] == 2
              and abs(m['headBox']['t'] - m['doctorBox']['t']) <= 1
              and m['headBox']['r'] <= m['doctorBox']['l'] + 1
              and m['ingestBox']['t'] >= m['headBox']['b'] - 1
              and m['ingestBox']['r'] >= m['doctorBox']['r'] - 1
              and m['ingestBox']['h'] <= 200,
              f"{m['stageCols']} {m['headBox']} {m['ingestBox']} {m['doctorBox']}")
        check('1280 四格 KPI 四列', m['kpiCols'] == 4 and m['kpiCount'] == 4,
              f"{m['kpiCols']} / {m['kpiCount']}")
        check('1280 底部左流水线右列表', m['bottomCols'] == 2
              and m['pipeCardBox']['r'] <= m['docsCardBox']['l'] + 1,
              f"{m['bottomCols']} {m['pipeCardBox']} {m['docsCardBox']}")
        check('1280 无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('1280 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 1024 平板 ----------
        ctx = browser.new_context(viewport={'width': 1024, 'height': 768})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        wait_dash(pg)
        m = metrics(pg)
        check('1024 标题与体检并排、入库通栏', m['stageCols'] == 2
              and abs(m['headBox']['t'] - m['doctorBox']['t']) <= 1
              and m['headBox']['r'] <= m['doctorBox']['l'] + 1
              and m['ingestBox']['t'] >= m['headBox']['b'] - 1
              and m['ingestBox']['r'] >= m['doctorBox']['r'] - 1,
              f"{m['stageCols']} {m['headBox']} {m['ingestBox']} {m['doctorBox']}")
        check('1024 体检条目两列', m['doctorItemsDisplay'] == 'grid' and m['doctorItemsCols'] == 2,
              f"{m['doctorItemsDisplay']} / {m['doctorItemsCols']}")
        check('1024 四格 KPI 两行', m['kpiCols'] == 2 and m['kpiCount'] == 4,
              f"{m['kpiCols']} / {m['kpiCount']}")
        check('1024 四格 KPI 等宽', len({w for w in m['kpiWidths']}) <= 2, str(m['kpiWidths']))
        check('1024 底部流水线/时间轴叠放', m['bottomCols'] == 1
              and m['pipeCardBox']['b'] <= m['docsCardBox']['t'] + 1,
              f"{m['bottomCols']} {m['pipeCardBox']} {m['docsCardBox']}")
        check('1024 无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('1024 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 768 平板竖屏 ----------
        ctx = browser.new_context(viewport={'width': 768, 'height': 900})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        wait_dash(pg)
        m = metrics(pg)
        check('768 标题与体检并排、入库通栏', m['stageCols'] == 2
              and abs(m['headBox']['t'] - m['doctorBox']['t']) <= 1
              and m['headBox']['r'] <= m['doctorBox']['l'] + 1
              and m['ingestBox']['t'] >= m['headBox']['b'] - 1
              and m['ingestBox']['r'] >= m['doctorBox']['r'] - 1,
              f"{m['stageCols']} {m['headBox']} {m['ingestBox']} {m['doctorBox']}")
        check('768 四格 KPI 两列', m['kpiCols'] == 2 and m['kpiCount'] == 4,
              f"{m['kpiCols']} / {m['kpiCount']}")
        check('768 底部改单列', m['bottomCols'] == 1
              and m['pipeCardBox']['b'] <= m['docsCardBox']['t'] + 1,
              f"{m['bottomCols']} {m['pipeCardBox']} {m['docsCardBox']}")
        check('768 无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('768 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 390 手机 ----------
        ctx = browser.new_context(viewport={'width': 390, 'height': 844})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        wait_dash(pg)
        m = metrics(pg)
        check('390 首屏按标题→入库→体检叠放', m['stageCols'] == 1
              and m['headBox']['b'] <= m['ingestBox']['t'] + 1
              and m['ingestBox']['b'] <= m['doctorBox']['t'] + 1,
              f"{m['stageCols']} {m['headBox']} {m['ingestBox']} {m['doctorBox']}")
        check('390 全部模块齐全', not m['missing'] and m['cardCount'] == 11,
              f"{m['missing']} cards={m['cardCount']}")
        check('390 对话趋势保留 14 天', m['convBars'] == 14,
              f"{m['convBars']} / {m['convSub']}")
        check('390 KPI 两列而不是一列', m['kpiCols'] == 2 and m['kpiCount'] == 4,
              f"{m['kpiCols']} / {m['kpiCount']}")
        check('390 KPI 数字仍为大字', all(x >= 30 for x in m['kpiNumSizes']),
              str(m['kpiNumSizes']))
        check('390 入库百分比可读', m['ingestPct'] >= 34, str(m['ingestPct']))
        check('390 资产构成 6 类全保留', m['assetLegs'] >= 5, str(m['assetLegs']))
        check('390 流水线四状态五步', m['pipeStats'] == 4 and m['pipeRows'] == 5,
              f"{m['pipeStats']} / {m['pipeRows']}")
        check('390 最近文档/对话保留', m['recentDocs'] > 0 and m['recentConv'] > 0,
              f"{m['recentDocs']} / {m['recentConv']}")
        check('390 底部单列顺序正确', m['bottomCols'] == 1
              and m['pipeCardBox']['b'] <= m['docsCardBox']['t'] + 1,
              f"{m['bottomCols']} {m['pipeCardBox']} {m['docsCardBox']}")
        check('390 无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('390 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 320 极限宽度 ----------
        ctx = browser.new_context(viewport={'width': 320, 'height': 720})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        wait_dash(pg)
        m = metrics(pg)
        check('320 四格 KPI 改单列', m['kpiCols'] == 1 and m['kpiCount'] == 4,
              f"{m['kpiCols']} / {m['kpiCount']}")
        check('320 顶栏/内容不横溢', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('320 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        browser.close()

    print('== DASH: %s ==' % ('OK' if not FAILS else f'FAIL {len(FAILS)}'))
    return 0 if not FAILS else 1


if __name__ == '__main__':
    raise SystemExit(main())
