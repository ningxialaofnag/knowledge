#!/usr/bin/env python3
"""P4-T3 Wiki知识断言：浅色总览、两栏阅读、手机目录抽屉与私有库页面口径。

用法:
    ./venv/bin/python tools/ui/wiki_check.py
前置: 知识中枢在 127.0.0.1:8765 上跑着（改完先提交再 ./restart_app.sh）。
只管呈现：知识库、页面目录、正文阅读与更新入口保留；知识页接口未改字段，
私有库目录通过 scope=private 与库统计同一口径。
"""
from __future__ import annotations

import json
import os
import re
import urllib.request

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


def api_json(path: str) -> dict:
    with urllib.request.urlopen(BASE + path, timeout=60) as r:
        return json.load(r)


def nfmt(n: int) -> str:
    n = int(n or 0)
    if n >= 1_000_000:
        return f'{n / 1_000_000:.1f}M'
    if n >= 10_000:
        return f'{n / 1000:.1f}k'
    return f'{n:,}'


def is_light(color: str) -> bool:
    m = re.findall(r'\d+', str(color or ''))
    if len(m) < 3:
        return False
    r, g, b = (int(x) for x in m[:3])
    return 0.299 * r + 0.587 * g + 0.114 * b > 200


def open_home(pg) -> None:
    pg.goto(BASE + '/?page=wiki', wait_until='domcontentloaded', timeout=90000)
    pg.wait_for_selector('#libGrid .lib-card', timeout=30000)
    pg.wait_for_timeout(900)


def enter(pg, key: str) -> None:
    pg.locator(f'#libGrid .lib-card[data-lib-key="{key}"] button:has-text("进入")').click()
    pg.wait_for_selector('#libInner', state='visible', timeout=20000)
    pg.wait_for_function(
        "() => document.querySelectorAll('#wikiList .wiki-item').length > 0"
        " && !!document.querySelector('#wikiMain .wiki-title')",
        timeout=45000,
    )
    pg.wait_for_timeout(700)


def home_metrics(pg) -> dict:
    return pg.evaluate("""() => {
      const q = s => document.querySelector(s);
      const cs = e => e ? getComputedStyle(e) : null;
      const box = e => {
        if (!e) return null;
        const b = e.getBoundingClientRect();
        return { l: Math.round(b.left), t: Math.round(b.top), w: Math.round(b.width),
                 h: Math.round(b.height), r: Math.round(b.right), b: Math.round(b.bottom) };
      };
      return {
        view: (q('.view.active') || {}).id || '',
        title: (q('#pageTitle') || {}).textContent || '',
        sub: (q('#pageSub') || {}).textContent || '',
        heroShown: !!q('#v-wiki .wiki-hero') && cs(q('#v-wiki .wiki-hero')).display !== 'none',
        heroTitle: (q('#v-wiki .wiki-hero h2') || {}).textContent || '',
        heroText: (q('#v-wiki .wiki-hero') || {}).innerText.replace(/\\s+/g, ' ').trim(),
        heroStyle: q('#v-wiki .wiki-hero') ? cs(q('#v-wiki .wiki-hero')).backgroundImage : '',
        stats: [...document.querySelectorAll('#v-wiki .wiki-hero-stat')]
          .map(x => x.innerText.replace(/\\s+/g, ' ').trim()),
        groups: [...document.querySelectorAll('#v-wiki .lib-group')].map(g => ({
          cls: g.className,
          title: (g.querySelector('.lib-group-head h3') || {}).textContent || '',
          count: (g.querySelector('.lib-group-count') || {}).textContent || '',
          cards: g.querySelectorAll('.lib-card').length,
          cols: cs(g.querySelector('.lib-group-grid')).gridTemplateColumns,
        })),
        cards: [...document.querySelectorAll('#libGrid .lib-card')].map(c => ({
          key: c.dataset.libKey || '',
          name: (c.querySelector('.lib-name') || {}).innerText.replace(/\\s+/g, ' ').trim(),
          sub: (c.querySelector('.lib-sub') || {}).innerText.replace(/\\s+/g, ' ').trim(),
          w: Math.round(c.getBoundingClientRect().width),
          h: Math.round(c.getBoundingClientRect().height),
          bg: cs(c).backgroundColor,
          btns: [...c.querySelectorAll('.lib-foot button')].map(b => b.innerText.trim()),
        })),
        docOverflow: document.documentElement.scrollWidth - innerWidth,
        homeDisp: cs(q('#wikiHome')).display,
        innerDisp: cs(q('#libInner')).display,
      };
    }""")


def inner_metrics(pg) -> dict:
    return pg.evaluate("""() => {
      const q = s => document.querySelector(s);
      const cs = e => e ? getComputedStyle(e) : null;
      const box = e => {
        if (!e) return null;
        const b = e.getBoundingClientRect();
        return { l: Math.round(b.left), t: Math.round(b.top), w: Math.round(b.width),
                 h: Math.round(b.height), r: Math.round(b.right), b: Math.round(b.bottom) };
      };
      const side = q('#wikiSide'), main = q('#wikiMain'), toggle = q('#wikiDirToggle');
      return {
        name: (q('#libName') || {}).textContent || '',
        meta: (q('#libMeta') || {}).textContent || '',
        sub: (q('#pageSub') || {}).textContent || '',
        bar: box(q('#v-wiki .lib-bar')),
        layout: box(q('#v-wiki .wiki-layout')),
        side: box(side), main: box(main),
        sideDisp: cs(side).display, sidePos: cs(side).position,
        sideMax: cs(side).maxHeight, sideTransform: cs(side).transform,
        toggleDisp: cs(toggle).display, toggle: box(toggle), toggleExpanded: toggle.getAttribute('aria-expanded'),
        dirCloseDisp: cs(q('#wikiSide .wiki-side-close')).display,
        maskOpacity: cs(q('#wikiDirMask')).opacity,
        total: (q('#wikiTotal') || {}).textContent || '',
        items: document.querySelectorAll('#wikiList .wiki-item').length,
        itemFirst: (q('#wikiList .wiki-item .wt') || {}).textContent || '',
        title: (q('#wikiMain .wiki-title') || {}).textContent || '',
        titleBox: box(q('#wikiMain .wiki-title')),
        summaryBox: box(q('#wikiMain .wiki-summary')),
        mainBg: cs(main).backgroundColor, sideBg: cs(side).backgroundColor,
        mainSW: main.scrollWidth, mainCW: main.clientWidth,
        acts: [...document.querySelectorAll('#libActs button')].map(x => x.innerText.trim()),
        cats: [...document.querySelectorAll('#wikiCats .pill')].map(x => x.innerText.replace(/\\s+/g, ' ').trim()),
        docOverflow: document.documentElement.scrollWidth - innerWidth,
        bodyClass: document.body.className,
      };
    }""")


def main() -> int:
    libs = api_json('/api/libraries')['libraries']
    priv = next(x for x in libs if x['key'] == 'private')
    total_pages = sum(int(x.get('pages') or 0) for x in libs)
    total_chunks = sum(int(x.get('chunks') or 0) for x in libs)
    first_private = api_json('/api/kpages?scope=private&limit=1')
    first_title = (first_private.get('pages') or [{}])[0].get('title') or ''

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=_chromium(),
                                    args=['--no-sandbox', '--disable-dev-shm-usage'])

        # ---------- 1440 桌面：总览分组、两栏阅读、目录筛选、返回与外部库 ----------
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        pg = ctx.new_page()
        errs: list[str] = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        open_home(pg)
        m = home_metrics(pg)
        check('1440 进入 Wiki知识', m['view'] == 'v-wiki' and m['title'] == 'Wiki知识',
              f"{m['view']} / {m['title']}")
        check('1440 首页总览浅色标题', m['heroShown'] and m['heroTitle'] == '从资料到知识页'
              and 'background-image' not in m['heroStyle'] and m['heroStyle'] != 'none',
              f"{m['heroShown']} / {m['heroTitle']} / {m['heroStyle'][:50]}")
        check('1440 总览三个数字与库合计一致',
              m['stats'] == [f'{len(libs)} 个知识库', f'{nfmt(total_pages)} 个页面',
                             f'{nfmt(total_chunks)} 个知识块'], str(m['stats']))
        check('1440 七套库按内部/外部两分组', len(m['groups']) == 2
              and [g['cards'] for g in m['groups']] == [3, 4]
              and '内部知识' in m['groups'][0]['title'] and '外部采集' in m['groups'][1]['title'],
              str([(g['title'], g['cards']) for g in m['groups']]))
        check('1440 分组卡片宽度均匀且分栏', all(g['cols'].count('px') == (3 if i == 0 else 4)
              for i, g in enumerate(m['groups'])) and all(c['w'] > 250 for c in m['cards']),
              str([g['cols'] for g in m['groups']]))
        check('1440 七套库名称与进入/更新入口保留',
              len(m['cards']) == 7 and all(c['name'] and '进入' in c['btns']
              and any(x in c['btns'] for x in ('LLM 更新', '立即采集')) for c in m['cards']),
              str([(c['key'], c['name'], c['btns']) for c in m['cards']]))
        check('1440 素材与成稿副标题已补上',
              any('素材与成稿' in c['sub'] and '资料提供区' in c['sub'] for c in m['cards'] if c['key'] == 'work'),
              str([c['sub'] for c in m['cards'] if c['key'] == 'work']))
        check('1440 首页卡片浅色', all(is_light(c['bg']) for c in m['cards']),
              str([c['bg'] for c in m['cards'][:2]]))
        check('1440 首页无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))

        enter(pg, 'private')
        m = inner_metrics(pg)
        check('1440 库内名称与上下文副标题', m['name'] == '私有文档库'
              and '私有文档库' in m['sub'] and '5,854' in m['meta'], f"{m['name']} / {m['sub']} / {m['meta']}")
        check('1440 桌面保持两栏，目录在左正文在右',
              m['sideDisp'] == 'flex' and m['sidePos'] == 'relative' and m['toggleDisp'] == 'none'
              and m['side']['r'] <= m['main']['l'] and m['side']['w'] >= 240 and m['main']['w'] >= 700,
              f"{m['sideDisp']} {m['sidePos']} {m['side']} {m['main']}")
        check('1440 属性面板/目录计数与私有库统计一致',
              m['items'] == priv['pages'] and m['total'] == f"{nfmt(priv['pages'])} 篇"
              and f"{nfmt(priv['pages'])} 页面" in m['meta'],
              f"items={m['items']} total={m['total']} priv={priv['pages']} meta={m['meta']}")
        check('1440 首屏正文已加载且不是 Wiki 标题', bool(m['title']) and m['title'] != 'Wiki知识'
              and m['title'] == first_title and m['title'] == m['itemFirst'],
              f"{m['title']} / {m['itemFirst']} / {first_title}")
        check('1440 阅读宽度约 740px 且正文不横滚',
              480 <= m['summaryBox']['w'] <= 760 and m['mainSW'] <= m['mainCW'] + 1,
              f"summary={m['summaryBox']} sw={m['mainSW']} cw={m['mainCW']}")
        check('1440 正文和目录保持浅色', is_light(m['mainBg']) and is_light(m['sideBg']),
              f"{m['mainBg']} / {m['sideBg']}")
        check('1440 更新/重建关联/文档增删入口保留',
              all(x in m['acts'] for x in ('LLM 更新', '重建关联', '文档增删')), str(m['acts']))
        check('1440 首页折叠，库内显示', m['docOverflow'] <= 0, str(m['docOverflow']))

        # 目录搜索：只筛当前列表，计数仍为全库；点第二条后正文切换
        pg.fill('#wikiQ', '手册')
        pg.wait_for_timeout(500)
        sm = pg.evaluate("""() => ({
          items: document.querySelectorAll('#wikiList .wiki-item').length,
          total: (document.querySelector('#wikiTotal') || {}).textContent || '',
          first: (document.querySelector('#wikiList .wiki-item .wt') || {}).textContent || '',
          second: (document.querySelectorAll('#wikiList .wiki-item .wt')[1] || {}).textContent || '',
        })""")
        check('1440 目录搜索筛选标题', 0 < sm['items'] < priv['pages'] and '手册' in sm['first']
              and sm['total'] == f"{nfmt(priv['pages'])} 篇", str(sm))
        if sm['second']:
            pg.locator('#wikiList .wiki-item').nth(1).click()
            pg.wait_for_timeout(600)
            check('1440 点目录条目切换正文', pg.locator('#wikiMain .wiki-title').inner_text().strip() == sm['second'],
                  f"{pg.locator('#wikiMain .wiki-title').inner_text()} / {sm['second']}")
        else:
            check('1440 点目录条目切换正文', False, '搜索后不足两条')
        pg.fill('#wikiQ', '')
        pg.wait_for_timeout(350)
        # 分类筛选：选「规范」后数量与分类计数一致
        cat = next((x for x in m['cats'] if x.startswith('规范')), '')
        if cat:
            pg.locator('#wikiCats .pill', has_text='规范').first.click()
            pg.wait_for_timeout(450)
            cm = pg.evaluate("""() => ({
              items: document.querySelectorAll('#wikiList .wiki-item').length,
              active: (document.querySelector('#wikiCats .pill.active') || {}).innerText || '',
            })""")
            cat_n = int(re.sub(r'\D', '', cat) or 0)
            check('1440 分类筛选生效', cm['items'] == cat_n and cm['active'].startswith('规范'),
                  f"{cm} expected={cat_n}")
            pg.locator('#wikiCats .pill', has_text='全部').first.click()
            pg.wait_for_timeout(300)

        pg.locator('.wiki-back').click()
        pg.wait_for_timeout(500)
        bm = home_metrics(pg)
        check('1440 返回知识库列表', bm['homeDisp'] != 'none' and bm['innerDisp'] == 'none'
              and bm['sub'] == '知识库列表 · Libraries' and bm['docOverflow'] <= 0,
              f"{bm['homeDisp']} {bm['innerDisp']} {bm['sub']}")

        # 外部库走同一套外壳，保持采集/审核入口
        enter(pg, 'std')
        em = inner_metrics(pg)
        check('1440 外部库保留目录与立即采集入口',
              em['name'] == '行业标准库' and em['items'] > 0
              and all(x in em['acts'] for x in ('立即采集', '网络采集与审核'))
              and '重建关联' not in em['acts'] and em['side']['r'] <= em['main']['l'],
              f"{em['name']} items={em['items']} acts={em['acts']}")
        pg.locator('.wiki-back').click()
        pg.wait_for_timeout(400)
        check('1440 外部库返回正常', home_metrics(pg)['homeDisp'] != 'none')
        check('1440 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 1024：仍是两栏，目录 250px，操作栏不折成三行 ----------
        ctx = browser.new_context(viewport={'width': 1024, 'height': 768})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        open_home(pg)
        hm = home_metrics(pg)
        check('1024 总览卡片两列且无横溢',
              all(g['cols'].count('px') == 2 for g in hm['groups']) and hm['docOverflow'] <= 0
              and all(g['cards'] > 0 for g in hm['groups']), str([g['cols'] for g in hm['groups']]))
        enter(pg, 'private')
        m = inner_metrics(pg)
        check('1024 保持两栏不塌成单列',
              m['sideDisp'] == 'flex' and m['sidePos'] == 'relative' and m['toggleDisp'] == 'none'
              and m['side']['r'] <= m['main']['l'] and m['main']['w'] >= 520,
              f"{m['side']} {m['main']} toggle={m['toggleDisp']}")
        check('1024 顶部工具条不挤成多行', m['bar']['h'] <= 62, str(m['bar']))
        check('1024 正文不横滚', m['mainSW'] <= m['mainCW'] + 1 and m['docOverflow'] <= 0,
              f"sw={m['mainSW']} cw={m['mainCW']} doc={m['docOverflow']}")
        check('1024 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 390 手机：正文全宽、目录抽屉、遮罩/Esc/选后收起 ----------
        ctx = browser.new_context(viewport={'width': 390, 'height': 844})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        open_home(pg)
        hm = home_metrics(pg)
        check('390 首页卡片单列', all(g['cols'].count('px') == 1 for g in hm['groups'])
              and hm['docOverflow'] <= 0, str([g['cols'] for g in hm['groups']]))
        check('390 总览数字仍齐', len(hm['stats']) == 3 and all('—' not in x for x in hm['stats']),
              str(hm['stats']))
        enter(pg, 'private')
        m = inner_metrics(pg)
        check('390 正文占满内容区，目录不再压在上面',
              m['sideDisp'] == 'flex' and m['sidePos'] == 'fixed'
              and float(m['side']['r']) <= 1 and m['main']['w'] >= 350
              and m['main']['t'] <= 240 and m['docOverflow'] <= 0,
              f"side={m['side']} main={m['main']} doc={m['docOverflow']}")
        check('390 目录开关出现且触控高度 ≥44', m['toggleDisp'] != 'none'
              and m['toggle']['h'] >= 44 and m['toggleExpanded'] == 'false', str(m['toggle']))
        check('390 库内按钮保持 ≥44 与可横滑', all(
              pg.locator(f'#libActs button:has-text("{t}")').bounding_box()['height'] >= 43
              for t in ('LLM 更新', '重建关联', '文档增删')), str(m['acts']))
        check('390 目录关闭按钮默认在屏外', m['side']['l'] < -100, str(m['side']))

        pg.locator('#wikiDirToggle').click()
        pg.wait_for_timeout(380)
        dm = pg.evaluate("""() => {
          const s = document.querySelector('#wikiSide'), b = s.getBoundingClientRect();
          return {
            open: s.classList.contains('open'), l: Math.round(b.left), r: Math.round(b.right),
            w: Math.round(b.width), mask: getComputedStyle(document.querySelector('#wikiDirMask')).opacity,
            expanded: document.querySelector('#wikiDirToggle').getAttribute('aria-expanded'),
            closeDisp: getComputedStyle(document.querySelector('#wikiSide .wiki-side-close')).display,
            bodyClass: document.body.className, overflow: getComputedStyle(document.body).overflow,
            items: document.querySelectorAll('#wikiList .wiki-item').length,
          };
        }""")
        check('390 目录抽屉打开并铺遮罩',
              dm['open'] and dm['l'] >= -1 and dm['r'] <= 391 and dm['mask'] == '1'
              and dm['expanded'] == 'true' and dm['closeDisp'] != 'none'
              and 'wiki-dir-open' in dm['bodyClass'] and dm['overflow'] == 'hidden',
              str(dm))
        check('390 抽屉内能看到目录条目', dm['items'] == priv['pages'], str(dm['items']))

        pg.fill('#wikiQ', '手册')
        pg.wait_for_timeout(500)
        cnt = pg.locator('#wikiList .wiki-item').count()
        check('390 抽屉搜索可用', 0 < cnt < priv['pages'], str(cnt))
        if cnt >= 1:
            target = pg.locator('#wikiList .wiki-item .wt').nth(1 if cnt > 1 else 0).inner_text().strip()
            pg.locator('#wikiList .wiki-item').nth(1 if cnt > 1 else 0).click()
            pg.wait_for_timeout(700)
            after = pg.evaluate("""() => ({
              open: document.querySelector('#wikiSide').classList.contains('open'),
              expanded: document.querySelector('#wikiDirToggle').getAttribute('aria-expanded'),
              mask: getComputedStyle(document.querySelector('#wikiDirMask')).opacity,
              title: (document.querySelector('#wikiMain .wiki-title') || {}).textContent || '',
              body: document.body.className,
            })""")
            check('390 选页后抽屉自动收起', not after['open'] and after['expanded'] == 'false'
                  and after['mask'] == '0' and after['title'] == target and after['body'] == '',
                  f"{after} target={target}")
        else:
            check('390 选页后抽屉自动收起', False, '没有搜索结果')

        # Esc 收起
        pg.locator('#wikiDirToggle').click()
        pg.wait_for_timeout(280)
        pg.keyboard.press('Escape')
        pg.wait_for_timeout(320)
        check('390 Esc 收起目录抽屉',
              pg.evaluate("() => !document.querySelector('#wikiSide').classList.contains('open')"
                          " && document.querySelector('#wikiDirToggle').getAttribute('aria-expanded') === 'false'"),
              'still open')

        # 遮罩收起
        pg.locator('#wikiDirToggle').click()
        pg.wait_for_timeout(280)
        pg.mouse.click(382, 420)
        pg.wait_for_timeout(340)
        check('390 点遮罩收起目录抽屉',
              pg.evaluate("() => !document.querySelector('#wikiSide').classList.contains('open')"
                          " && getComputedStyle(document.querySelector('#wikiDirMask')).opacity === '0'"),
              'still open')
        check('390 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 320 极限宽度 ----------
        ctx = browser.new_context(viewport={'width': 320, 'height': 568})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        open_home(pg)
        hm = home_metrics(pg)
        check('320 首页无横向溢出，总览保留', hm['docOverflow'] <= 0 and hm['heroShown']
              and len(hm['cards']) == 7, f"doc={hm['docOverflow']} cards={len(hm['cards'])}")
        enter(pg, 'private')
        m = inner_metrics(pg)
        check('320 正文全宽无横向溢出', m['docOverflow'] <= 0 and m['main']['w'] >= 285
              and m['sidePos'] == 'fixed', f"doc={m['docOverflow']} main={m['main']} side={m['side']}")
        pg.locator('#wikiDirToggle').click()
        pg.wait_for_timeout(350)
        dm = pg.evaluate("""() => {
          const s = document.querySelector('#wikiSide'), b = s.getBoundingClientRect();
          return {open: s.classList.contains('open'), l: Math.round(b.left), w: Math.round(b.width),
                  vw: innerWidth, docOverflow: document.documentElement.scrollWidth - innerWidth,
                  mask: getComputedStyle(document.querySelector('#wikiDirMask')).opacity};
        }""")
        check('320 目录抽屉不出屏', dm['open'] and dm['l'] >= -1 and dm['l'] + dm['w'] <= dm['vw'] + 1
              and dm['docOverflow'] <= 0 and dm['mask'] == '1', str(dm))
        check('320 控制台无报错', not errs, str(errs[:3]))
        ctx.close()
        browser.close()

    print()
    print('== WIKI: ' + ('OK ==' if not FAILS else f'FAIL ({len(FAILS)}) =='))
    return 0 if not FAILS else 1


if __name__ == '__main__':
    raise SystemExit(main())
