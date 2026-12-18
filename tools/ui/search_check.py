#!/usr/bin/env python3
"""P4-T2 语义检索断言：搜索焦点、来源筛选、证据卡与多端折叠。

用法:
    ./venv/bin/python tools/ui/search_check.py
前置: 知识中枢在 127.0.0.1:8765 上跑着（改完先提交再 ./restart_app.sh）。
只管呈现：检索接口、返回字段、结果排序与业务口径未改。
"""
from __future__ import annotations

import os
import re

from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765')
QUERY = '全量数据贯通的技术要求'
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


def wait_search(pg) -> None:
    pg.wait_for_function(
        "() => document.querySelector('#v-search')?.classList.contains('active')",
        timeout=20000,
    )
    pg.wait_for_timeout(1600)


def run_query(pg, q: str = QUERY) -> None:
    pg.fill('#q', q)
    pg.press('#q', 'Enter')
    pg.wait_for_function(
        "() => document.querySelectorAll('#sres .result-card').length > 0"
        " || document.querySelector('#sres .search-empty')",
        timeout=40000,
    )
    pg.wait_for_timeout(250)


def is_light(color: str) -> bool:
    m = re.findall(r'\d+', str(color or ''))
    if len(m) < 3:
        return False
    r, g, b = (int(x) for x in m[:3])
    return 0.299 * r + 0.587 * g + 0.114 * b > 200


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
      const num = v => parseFloat(v) || 0;
      const light = s => {
        const m = String(s || '').match(/\\d+/g);
        return !!m && (0.299 * m[0] + 0.587 * m[1] + 0.114 * m[2]) > 200;
      };
      const cards = qa('#sres .result-card');
      const first = cards[0] || null;
      const scopes = qa('#searchFilters .search-scope');
      return {
        view: (q('.view.active') || {}).id || '',
        title: (q('#pageTitle') || {}).textContent || '',
        activeId: document.activeElement ? (document.activeElement.id || '') : '',
        docOverflow: document.documentElement.scrollWidth - innerWidth,
        toggleDisp: cs(q('#searchFilterToggle')).display,
        toggleExpanded: q('#searchFilterToggle') ? q('#searchFilterToggle').getAttribute('aria-expanded') : '',
        toggleBox: box(q('#searchFilterToggle')),
        sideDisp: cs(q('#searchFilters')).display,
        sideBox: box(q('#searchFilters')),
        resultsBox: box(q('#sres')),
        bodyCols: cs(q('.search-body')).gridTemplateColumns.split(' ').filter(Boolean).length,
        searchBox: box(q('.search-bar')),
        qBox: box(q('#q')),
        goBox: box(q('.search-go')),
        qFontSize: num(cs(q('#q')).fontSize),
        cardCount: cards.length,
        cardScopes: cards.map(c => c.dataset.scope || ''),
        cardBg: first ? cs(first).backgroundColor : '',
        sideBg: cs(q('#searchFilters')).backgroundColor,
        quietBg: cs(q('.search-hero')).backgroundColor,
        types: cards.map(c => (c.querySelector('.result-type') || {}).textContent?.trim() || ''),
        names: cards.map(c => (c.querySelector('.result-name') || {}).textContent?.trim() || ''),
        paths: cards.map(c => (c.querySelector('.result-path') || {}).textContent?.trim() || ''),
        evLabels: cards.map(c => (c.querySelector('.result-ev-label') || {}).textContent?.trim() || ''),
        matches: cards.map(c => (c.querySelector('.result-match') || {}).innerText?.replace(/\\s+/g, ' ').trim() || ''),
        matchNums: cards.map(c => (c.querySelector('.rm-num') || c.querySelector('.rm-hit') || {}).textContent?.trim() || ''),
        actions: first ? [...first.querySelectorAll('.result-acts button')].map(b => b.textContent.trim()) : [],
        marks: qa('#sres mark.result-mark').length,
        summary: q('.search-summary') ? q('.search-summary').innerText.replace(/\\s+/g, ' ').trim() : '',
        introShown: !!q('#sres .search-intro'),
        emptyShown: !!q('#sres .search-empty'),
        emptyText: q('#sres .search-empty') ? q('#sres .search-empty').innerText.replace(/\\s+/g, ' ').trim() : '',
        duplicateTitle: !!q('#v-search .search-hero h3'),
        scopeButtons: scopes.map(b => ({
          k: b.dataset.scope || '',
          n: (b.querySelector('.n') || {}).textContent?.trim() || '',
          active: b.classList.contains('active'),
          pressed: b.getAttribute('aria-pressed'),
          h: Math.round(b.getBoundingClientRect().height),
        })),
        scopeActive: scopes.filter(b => b.classList.contains('active')).map(b => b.dataset.scope || ''),
        countNum: q('#searchFilters [data-scope="all"] .n')
          ? q('#searchFilters [data-scope="all"] .n').textContent.trim() : '',
      };
    }""")


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=_chromium(),
                                    args=['--no-sandbox', '--disable-dev-shm-usage'])

        # ---------- 1440 桌面：菜单进入后首焦点、侧栏、证据卡、筛选 ----------
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        pg = ctx.new_page()
        errs: list[str] = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        pg.goto(BASE + '/?page=dash', wait_until='domcontentloaded', timeout=90000)
        pg.wait_for_timeout(1800)
        pg.locator('button.nav-item[data-page="search"]').click()
        pgs = pg
        wait_search(pgs)
        m = metrics(pgs)
        check('1440 从菜单进入检索页', m['view'] == 'v-search' and m['title'] == '语义检索',
              f"{m['view']} / {m['title']}")
        check('1440 进入后搜索框第一焦点', m['activeId'] == 'q', m['activeId'])
        check('1440 初始为空态指引', m['introShown'] and m['cardCount'] == 0,
              f"{m['introShown']} / {m['cardCount']}")
        check('1440 页面内不重复页面标题', not m['duplicateTitle'], str(m['duplicateTitle']))
        check('1440 桌面筛选为左侧栏', m['bodyCols'] == 2 and m['sideDisp'] != 'none'
              and m['toggleDisp'] == 'none'
              and m['sideBox']['l'] < m['sideBox']['r'] and m['sideBox']['r'] <= m['qBox']['r'],
              f"{m['bodyCols']} {m['sideDisp']} {m['toggleDisp']} {m['sideBox']}")
        check('1440 搜索框足够显眼', m['qFontSize'] >= 14 and m['qBox']['h'] >= 50,
              f"{m['qFontSize']} / {m['qBox']['h']}")
        run_query(pgs)
        m = metrics(pgs)
        check('1440 检索出结果', m['cardCount'] >= 10, str(m['cardCount']))
        check('1440 初始空态已让位', not m['introShown'] and not m['emptyShown'], 'still empty')
        check('1440 结果卡有来源/类型/路径', all(m['types']) and all(m['names']) and any(m['paths']),
              f"{m['types'][:2]} {m['names'][:2]} {m['paths'][:2]}")
        check('1440 结果卡有匹配度且可读', all(m['matches']) and all(m['matchNums'])
              and ('%' in m['matches'][0] or '原文命中' in m['matches'][0]),
              f"{m['matches'][:2]}")
        check('1440 结果卡突出证据摘录', all(x == '证据摘录' for x in m['evLabels'])
              and m['marks'] > 0, f"{m['evLabels'][:2]} marks={m['marks']}")
        check('1440 结果卡操作保留', all(x in m['actions'] for x in ('打开原文', '发给智能写作')),
              str(m['actions']))
        check('1440 来源筛选计数完整', all(x['n'].isdigit() for x in m['scopeButtons'])
              and sum(int(x['n']) for x in m['scopeButtons'] if x['k'] != 'all')
              == int(m['countNum']) and int(m['countNum']) == m['cardCount'],
              f"{m['scopeButtons']} all={m['countNum']} cards={m['cardCount']}")
        check('1440 卡片和筛选栏保持浅色', is_light(m['cardBg']) and is_light(m['sideBg']),
              f"{m['cardBg']} / {m['sideBg']}")
        check('1440 摘要显示条数与耗时', ('20' in m['summary'] or '条结果' in m['summary'])
              and '混合检索' in m['summary'], m['summary'][:80])
        conv_n = next((int(x['n']) for x in m['scopeButtons'] if x['k'] == 'conv'), 0)
        if conv_n > 0:
            pgs.locator('#searchFilters [data-scope="conv"]').click()
            pgs.wait_for_timeout(300)
            fm = metrics(pgs)
            check('1440 点对话筛选只剩对话', fm['cardCount'] == conv_n
                  and all(s == 'conv' for s in fm['cardScopes'])
                  and fm['scopeActive'] == ['conv'],
                  f"{fm['cardCount']} {set(fm['cardScopes'])} {fm['scopeActive']}")
            check('1440 筛选后摘要带范围', '对话' in fm['summary'], fm['summary'][:80])
            pgs.locator('#searchFilters [data-scope="all"]').click()
            pgs.wait_for_timeout(250)
        else:
            check('1440 对话筛选计数可用', False, '当前查询没有对话结果，无法验证筛选')
        work_n = next((int(x['n']) for x in m['scopeButtons'] if x['k'] == 'work'), 0)
        if work_n == 0:
            pgs.locator('#searchFilters [data-scope="work"]').click()
            pgs.wait_for_timeout(250)
            fm = metrics(pgs)
            check('1440 无来源结果给出空态', fm['emptyShown'] and '素材与成稿' in fm['emptyText']
                  and fm['cardCount'] == 0, f"{fm['emptyShown']} {fm['emptyText'][:80]}")
            pgs.locator('#sres .search-empty .btn').click()
            pgs.wait_for_timeout(250)
        run_query(pgs, '数据同步与调度系统')
        ex = metrics(pgs)
        check('1440 原文命中用命中态显示', '原文命中' in ex['matches'][0]
              and ex['matchNums'][0] == '原文命中', f"{ex['matches'][:2]}")
        check('1440 无横向溢出', metrics(pgs)['docOverflow'] <= 0, str(metrics(pgs)['docOverflow']))
        check('1440 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 1024 平板：筛选折叠、展开、选后收起 ----------
        ctx = browser.new_context(viewport={'width': 1024, 'height': 768})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        pg.goto(BASE + '/?page=search', wait_until='domcontentloaded', timeout=90000)
        wait_search(pg)
        run_query(pg)
        m = metrics(pg)
        check('1024 侧栏收起为筛选按钮', m['bodyCols'] == 1 and m['sideDisp'] == 'none'
              and m['toggleDisp'] != 'none', f"{m['bodyCols']} {m['sideDisp']} {m['toggleDisp']}")
        pg.locator('#searchFilterToggle').click()
        pg.wait_for_timeout(300)
        om = metrics(pg)
        check('1024 筛选展开在结果上方', om['sideDisp'] != 'none'
              and om['toggleExpanded'] == 'true' and om['sideBox']['b'] <= om['resultsBox']['t'] + 2,
              f"{om['sideDisp']} {om['toggleExpanded']} {om['sideBox']} {om['resultsBox']}")
        check('1024 展开后无横向溢出', om['docOverflow'] <= 0, str(om['docOverflow']))
        conv_n = next((int(x['n']) for x in om['scopeButtons'] if x['k'] == 'conv'), 0)
        if conv_n > 0:
            pg.locator('#searchFilters [data-scope="conv"]').click()
            pg.wait_for_timeout(300)
            cm = metrics(pg)
            check('1024 选来源后筛选收起', cm['sideDisp'] == 'none'
                  and cm['toggleExpanded'] == 'false', f"{cm['sideDisp']} {cm['toggleExpanded']}")
            check('1024 筛选结果正确', cm['cardCount'] == conv_n
                  and all(s == 'conv' for s in cm['cardScopes']), str(cm['cardScopes'][:3]))
        check('1024 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 390 手机：筛选折叠、触控尺寸、证据卡单列 ----------
        ctx = browser.new_context(viewport={'width': 390, 'height': 844})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        pg.goto(BASE + '/?page=search', wait_until='domcontentloaded', timeout=90000)
        wait_search(pg)
        run_query(pg)
        m = metrics(pg)
        check('390 侧栏默认收起', m['sideDisp'] == 'none' and m['toggleDisp'] != 'none',
              f"{m['sideDisp']} {m['toggleDisp']}")
        check('390 搜索框与检索按钮同一行', abs(m['qBox']['t'] - m['goBox']['t']) <= 2
              and m['goBox']['l'] > m['qBox']['r'] - 2 and m['qBox']['r'] <= m['goBox']['l'] + 2,
              f"{m['qBox']} {m['goBox']}")
        check('390 检索按钮触控高度', m['goBox']['h'] >= 44, str(m['goBox']['h']))
        pg.locator('#searchFilterToggle').click()
        pg.wait_for_timeout(300)
        om = metrics(pg)
        check('390 筛选可展开且触控高度', om['sideDisp'] != 'none'
              and all(x['h'] >= 44 for x in om['scopeButtons']), str(om['scopeButtons']))
        check('390 展开后无横向溢出', om['docOverflow'] <= 0, str(om['docOverflow']))
        conv_n = next((int(x['n']) for x in om['scopeButtons'] if x['k'] == 'conv'), 0)
        if conv_n > 0:
            pg.locator('#searchFilters [data-scope="conv"]').click()
            pg.wait_for_timeout(300)
            cm = metrics(pg)
            check('390 选对话后收起且结果正确', cm['sideDisp'] == 'none'
                  and cm['cardCount'] == conv_n and all(s == 'conv' for s in cm['cardScopes']),
                  f"{cm['sideDisp']} {cm['cardCount']} {cm['cardScopes'][:3]}")
            check('390 证据卡不横向溢出', cm['docOverflow'] <= 0, str(cm['docOverflow']))
        check('390 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 320 极限宽度 ----------
        ctx = browser.new_context(viewport={'width': 320, 'height': 720})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        pg.goto(BASE + '/?page=search', wait_until='domcontentloaded', timeout=90000)
        wait_search(pg)
        run_query(pg)
        m = metrics(pg)
        check('320 检索页不横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('320 证据卡/按钮仍可用', m['cardCount'] > 0
              and '打开原文' in m['actions'] and m['goBox']['h'] >= 44,
              f"{m['cardCount']} {m['actions']} {m['goBox']['h']}")
        pg.locator('#searchFilterToggle').click()
        pg.wait_for_timeout(250)
        om = metrics(pg)
        check('320 筛选展开不溢出', om['docOverflow'] <= 0
              and all(x['h'] >= 42 for x in om['scopeButtons']), str(om['docOverflow']))
        check('320 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        browser.close()

    print('== SEARCH: %s ==' % ('OK' if not FAILS else f'FAIL {len(FAILS)}'))
    return 0 if not FAILS else 1


if __name__ == '__main__':
    raise SystemExit(main())
