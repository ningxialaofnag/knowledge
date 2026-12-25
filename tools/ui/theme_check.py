#!/usr/bin/env python3
"""P1.5 浅色内容层断言：主站所有非图谱页面保持浅色，图谱仅星图/关系图画布保留深色，菜单状态一致。

用法:
    ./venv/bin/python tools/ui/theme_check.py
前置: 服务在 127.0.0.1:8765 上跑着；改完先提交再 ./restart_app.sh。
"""
from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765')
PAGES = ['dash', 'agent', 'docs', 'wiki', 'eval', 'search', 'settings']
SIZES = [(1440, 900), (1024, 768), (390, 844)]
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


def _writing_frame(pg):
    """智能写作 iframe：当前壳 src 是 /agent?embed=1（网关内部改写到产品 /writing，帧 URL 不变）。"""
    for f in pg.frames:
        u = f.url
        if f is not pg.main_frame and 'embed=1' in u and ('/writing' in u or '/agent?' in u):
            return f
    return None


def _docs_frame(pg):
    """文档管理 iframe：当前壳 src 是 /agent-settings?embed=1&page=docs（网关内部改写到产品文档页）。"""
    for f in pg.frames:
        u = f.url
        if f is not pg.main_frame and 'embed=1' in u and 'page=docs' in u \
                and ('/agent-settings' in u or '/settings' in u):
            return f
    return None


# 只看可见、面积够大的“表面”；深色主按钮是设计里的唯一例外。
SURFACES = r"""() => {
  const out = [];
  for (const e of document.querySelectorAll('.content *')) {
    if (e.closest('.side') || e.closest('.topbar') || e.closest('iframe')) continue;
    if (!e.getClientRects().length) continue;
    const cs = getComputedStyle(e);
    if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) continue;
    const r = e.getBoundingClientRect();
    if (r.width * r.height < 2500) continue;
    const m = cs.backgroundColor.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/);
    if (!m) continue;
    const a = m[4] === undefined ? 1 : +m[4];
    const lum = (+m[1] * .2126 + +m[2] * .7152 + +m[3] * .0722) / 255;
    if (a > .5 && lum < .35 && !e.classList.contains('primary') && !e.classList.contains('dark-focus') && !e.classList.contains('nav-indicator')) {
      out.push((e.tagName + '.' + (e.className || '').toString().slice(0, 60)));
    }
  }
  return [...new Set(out)].slice(0, 8);
}"""

STANDALONE = r"""() => {
  const out = [];
  for (const e of document.querySelectorAll('body *')) {
    if (!e.getClientRects().length) continue;
    const cs = getComputedStyle(e);
    if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) continue;
    const r = e.getBoundingClientRect();
    if (r.width * r.height < 2500) continue;
    const m = cs.backgroundColor.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/);
    let dark = false;
    if (m) {
      const a = m[4] === undefined ? 1 : +m[4];
      const lum = (+m[1] * .2126 + +m[2] * .7152 + +m[3] * .0722) / 255;
      if (a > .5 && lum < .35) dark = true;
    }
    const bi = cs.backgroundImage;
    if (bi && /rgba?\(/.test(bi)) {
      for (const s of (bi.match(/rgba?\([^)]+\)/g) || [])) {
        const q = s.match(/(\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?/);
        if (q && (+q[1] + +q[2] + +q[3]) / 3 < 70 && (q[4] === undefined || +q[4] > .5)) dark = true;
      }
    }
    if (dark && !e.classList.contains('primary') && !e.classList.contains('dark-focus') && !e.classList.contains('nav-indicator') && e.id !== 'sendBtn') {
      out.push(e.tagName + '.' + (e.className || '').toString().slice(0, 60) + '#' + e.id);
    }
  }
  return [...new Set(out)].slice(0, 8);
}"""

DARK_IN = r"""(sel) => {
  const root = document.querySelector(sel);
  if (!root) return {missing: true, dark: []};
  const out = [];
  for (const e of root.querySelectorAll('*')) {
    if (!e.getClientRects().length) continue;
    // 当前页的菜单选中态是 1.5.2 后的深夜蓝渐变（带暖白字），是设计保留色，
    // 不能当成“浅色壳里的深色残留”（B-08）。
    if (e.matches('.side .nav-item.active') || e.closest('.side .nav-item.active')) continue;
    const cs = getComputedStyle(e);
    if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) continue;
    const r = e.getBoundingClientRect();
    if (r.width * r.height < 2500) continue;
    let dark = false;
    const m = cs.backgroundColor.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/);
    if (m) {
      const a = m[4] === undefined ? 1 : +m[4];
      const lum = (+m[1] * .2126 + +m[2] * .7152 + +m[3] * .0722) / 255;
      if (a > .5 && lum < .35) dark = true;
    }
    const bi = cs.backgroundImage;
    if (bi && /rgba?\(/.test(bi)) {
      for (const s of (bi.match(/rgba?\([^)]+\)/g) || [])) {
        const q = s.match(/(\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?/);
        if (q && (+q[1] + +q[2] + +q[3]) / 3 < 70
            && (q[4] === undefined || +q[4] > .5)) dark = true;
      }
    }
    if (dark && !e.classList.contains('primary') && !e.classList.contains('dark-focus') && !e.classList.contains('nav-indicator') && e.id !== 'sendBtn') {
      out.push(e.tagName + '.' + (e.className || '').toString().slice(0, 60) + '#' + e.id);
    }
  }
  return {missing: false, dark: [...new Set(out)].slice(0, 8)};
}"""

GRAPH_INNER = r"""() => {
  const de = document.documentElement;
  const space = document.querySelector('.space');
  const mg = document.querySelector('#m-graph');
  const u = window.__KHUniverse;
  return {
    embed: de.classList.contains('embed'),
    vw: innerWidth,
    bodyBg: getComputedStyle(document.body).backgroundColor,
    clip: space ? getComputedStyle(space).clipPath : null,
    mGraphBg: mg ? getComputedStyle(mg).backgroundColor : null,
    rel: u && u.rel ? u.rel() : null,
  };
}"""

STATE = r"""() => ({
  view: (document.querySelector('.view.active') || {}).id || '',
  graph: document.body.classList.contains('graph-page'),
  bodyBg: getComputedStyle(document.body).backgroundColor,
  sideBg: getComputedStyle(document.querySelector('.side')).backgroundColor,
  sideW: Math.round(document.querySelector('.side').getBoundingClientRect().width),
  bg: (document.querySelector('#contentArea') || {}).id ? getComputedStyle(document.querySelector('#contentArea')).backgroundColor : '',
  frame: !!document.querySelector('#nebulaFrame') && getComputedStyle(document.querySelector('#nebulaFrame')).display !== 'none',
  overflow: document.documentElement.scrollWidth - innerWidth,
})"""


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=_chromium(), args=['--no-sandbox', '--disable-dev-shm-usage'])

        for w, h in SIZES:
            print(f'== {w}x{h} ==')
            ctx = browser.new_context(viewport={'width': w, 'height': h})
            pg = ctx.new_page()
            errs: list[str] = []
            pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
            pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))

            for name in PAGES:
                errs.clear()
                pg.goto(f'{BASE}/?page={name}', wait_until='domcontentloaded', timeout=90000)
                pg.wait_for_timeout(2800)
                s = pg.evaluate(STATE)
                dark = pg.evaluate(SURFACES)
                check(f'{w} {name} 是浅色视图', s['view'] == 'v-' + name and not s['graph'], s['view'])
                check(f'{w} {name} 无深色大块', not dark, str(dark))
                check(f'{w} {name} 无控制台报错', not errs, '；'.join(errs[:3]))
                check(f'{w} {name} 无横向溢出', s['overflow'] <= 1, str(s['overflow']))
                if name == 'agent':
                    # P2-T2：智能写作内容在 /agent?embed=1 的 iframe 里，浅色巡检必须进入 iframe 量，
                    # 否则只看主站外壳会把深色内容漏过去。
                    fr = None
                    for _ in range(20):
                        fr = _writing_frame(pg)
                        if fr:
                            break
                        pg.wait_for_timeout(200)
                    check(f'{w} 智能写作 iframe 已加载', bool(fr))
                    if fr:
                        check(f'{w} 智能写作内容可交互',
                              fr.evaluate("() => !!document.querySelector('#input')"))
                        dark2 = fr.evaluate(STANDALONE)
                        check(f'{w} 智能写作内容无深色大块', not dark2, str(dark2))
                        check(f'{w} 智能写作内容无横向溢出',
                              fr.evaluate('document.documentElement.scrollWidth - innerWidth') <= 1)
                        check(f'{w} 智能写作内容处于嵌入模式',
                              fr.evaluate("() => document.documentElement.classList.contains('embed')"))
                    errs.clear()

            # 独立页：1.3 壳只剩智能写作内容页（/extlib、/env 已不在当前壳）
            for path, label in [('/writing?embed=1', '智能写作内容')]:
                errs.clear()
                pg.goto(BASE + path, wait_until='domcontentloaded', timeout=90000)
                pg.wait_for_timeout(2800)
                dark = pg.evaluate(STANDALONE)
                check(f'{w} {label} 无深色大块', not dark, str(dark))
                check(f'{w} {label} 无控制台报错', not errs, '；'.join(errs[:3]))
                check(f'{w} {label} 无横向溢出', pg.evaluate('document.documentElement.scrollWidth - innerWidth') <= 1)

            # 图谱：浅色外壳 + 浅色页面信息层，只有星图/关系图画布区域是深色
            errs.clear()
            pg.goto(f'{BASE}/?page=nebula', wait_until='domcontentloaded', timeout=90000)
            pg.wait_for_timeout(2800)
            s = pg.evaluate(STATE)
            check(f'{w} 图谱外壳仍是浅色', s['sideBg'] == 'rgb(251, 250, 247)', s['sideBg'])
            fr = None
            for _ in range(24):
                fr = pg.frame(url=lambda u: '/nebula/universe' in u and 'embed=1' in u)
                if fr:
                    break
                pg.wait_for_timeout(250)
            check(f'{w} 图谱嵌入页已加载', bool(fr))
            if fr:
                try:
                    fr.wait_for_function(
                        "() => window.__KHUniverse && window.__KHUniverse.rel && window.__KHUniverse.rel().loaded",
                        timeout=20000)
                except Exception:
                    pass
                gi = fr.evaluate(GRAPH_INNER)
                check(f'{w} 图谱页面非图部分为浅色', gi.get('bodyBg') == 'rgb(246, 243, 237)', gi)
                check(f'{w} 图谱处于嵌入模式', bool(gi.get('embed')), gi)
                if gi.get('vw', 0) > 900:
                    check(f'{w} 图谱仅关系图画布保留深色图区', '344px' in (gi.get('clip') or ''), gi)
                else:
                    check(f'{w} 手机星图画布保持深色', gi.get('mGraphBg') == 'rgb(2, 2, 2)', gi)
            check(f'{w} 图谱无控制台报错', not errs, '；'.join(errs[:3]))

            # 菜单：所有非主入口的 hover 必须同一种轻量蓝灰洗底，选中项悬停后保持深夜蓝渐变选中态
            if w >= 1181:
                errs.clear()
                pg.goto(f'{BASE}/?page=dash', wait_until='domcontentloaded', timeout=90000)
                pg.wait_for_timeout(2000)
                # 当前壳 9 个入口：除主入口「智能写作」和当前页「知识概览」外其余 7 个都查 hover。
                labels = ['语义检索', '文档管理', 'Wiki知识', '知识图谱', '对话记录',
                          '评估优化', '系统设置']
                hover_bgs = set()
                for label in labels:
                    el = pg.query_selector(f'.side .nav-item[aria-label="{label}"]')
                    if not el:
                        hover_bgs.add('MISSING')
                        continue
                    el.hover()
                    # 等背景过渡走完再比对；120ms 时还在过渡中，会读到 0.047/0.050 的中间值。
                    pg.wait_for_timeout(320)
                    hover_bgs.add(el.evaluate("e => getComputedStyle(e).backgroundColor"))
                check('菜单 hover 统一', len(hover_bgs) == 1 and None not in hover_bgs,
                      str(sorted(hover_bgs)))
                active = pg.query_selector('.side .nav-item[aria-label="知识概览"]')
                active.hover()
                pg.wait_for_timeout(320)
                sel = pg.evaluate("""() => {
                  const a=document.querySelector('.side .nav-item.active:not(.primary)');
                  const i=document.querySelector('#navIndicator');
                  if(!a||!i)return null;
                  const cs=getComputedStyle(a), ics=getComputedStyle(i);
                  const r=a.getBoundingClientRect(), ir=i.getBoundingClientRect();
                  // 1.5.2 起（S-462）选中态由独立深色滑块 #navIndicator 承担，当前项自身透明。
                  return {label:a.getAttribute('aria-label'), bg:cs.backgroundColor,
                          img:cs.backgroundImage, color:cs.color,
                          ind:{cls:i.className, opacity:ics.opacity, img:ics.backgroundImage,
                               dx:Math.abs(r.x-ir.x), dy:Math.abs(r.y-ir.y),
                               dw:Math.abs(r.width-ir.width), dh:Math.abs(r.height-ir.height)}};
                }""")
                check('选中项悬停仍保持选中', bool(sel)
                      and sel['label'] == '知识概览'
                      and sel['bg'] in ('rgba(0, 0, 0, 0)', 'transparent')
                      and sel['img'] == 'none'
                      and sel['color'] == 'rgb(255, 253, 247)'
                      and 'show' in sel['ind']['cls'].split()
                      and sel['ind']['opacity'] == '1'
                      and 'linear-gradient' in sel['ind']['img']
                      and max(sel['ind']['dx'], sel['ind']['dy'],
                              sel['ind']['dw'], sel['ind']['dh']) <= 2, str(sel))

            # 过渡期深色残留：把日常藏在页面里的弹层 / 抽屉打开再量（只跑最常用的两档）。
            if w == 1440:
                errs.clear()
                pg.goto(f'{BASE}/?page=dash', wait_until='domcontentloaded', timeout=90000)
                pg.wait_for_timeout(2200)
                pg.goto(f'{BASE}/?page=docs', wait_until='domcontentloaded', timeout=90000)
                pg.wait_for_timeout(2000)
                pg.evaluate("() => openModal('检查弹层', '<p>浅色弹层检查</p>', [])")
                pg.wait_for_timeout(180)
                r = pg.evaluate(DARK_IN, '#modalMask')
                check('1440 主站弹窗无深色残留', not r['missing'] and not r['dark'], str(r))
                pg.keyboard.press('Escape')
                pg.wait_for_timeout(180)
                check('1440 弹层无控制台报错', not errs, '；'.join(errs[:3]))

            if w == 390:
                errs.clear()
                pg.goto(f'{BASE}/?page=dash', wait_until='domcontentloaded', timeout=90000)
                pg.wait_for_timeout(2200)
                pg.click('#navBurger')
                pg.wait_for_timeout(400)
                r = pg.evaluate(DARK_IN, '.side.open')
                check('390 侧栏抽屉无深色残留', not r['missing'] and not r['dark'], str(r))
                pg.keyboard.press('Escape')
                pg.wait_for_timeout(220)
                pg.goto(f'{BASE}/?page=docs', wait_until='domcontentloaded', timeout=90000)
                pg.wait_for_timeout(2200)
                # 文档管理在 /agent-settings?embed=1&page=docs 的嵌入 iframe 里；文章/目录/WPS/上传
                # 是帧内 #docsTab* 分区，目录树在「目录管理」(#docsPaneDirs) 里。
                fr = None
                for _ in range(25):
                    fr = _docs_frame(pg)
                    if fr:
                        break
                    pg.wait_for_timeout(200)
                check('390 文档管理嵌入页已加载', bool(fr))
                if fr:
                    fr.click('#docsTabDirs')
                    pg.wait_for_timeout(500)
                    check('390 文档管理切到目录管理',
                          bool(fr.evaluate("() => !!document.querySelector('#docsPaneDirs.active')")))
                    if fr.query_selector('#fsTreeToggle'):
                        fr.click('#fsTreeToggle')
                        try:
                            fr.wait_for_selector('.fs-wrap.tree-open', timeout=3000)
                        except Exception:
                            pass
                        pg.wait_for_timeout(250)
                        r = fr.evaluate(DARK_IN, '.fs-wrap.tree-open')
                        check('390 目录树抽屉无深色残留', not r['missing'] and not r['dark'], str(r))
                        pg.keyboard.press('Escape')
                        pg.wait_for_timeout(200)
                    else:
                        check('390 目录树抽屉无深色残留', False, '找不到 #fsTreeToggle')
                pg.goto(f'{BASE}/?page=agent', wait_until='domcontentloaded', timeout=90000)
                pg.wait_for_timeout(3200)
                fr = None
                for _ in range(20):
                    fr = _writing_frame(pg)
                    if fr:
                        break
                    pg.wait_for_timeout(200)
                check('390 智能写作面板检查前 iframe 已加载', bool(fr))
                if fr:
                    fr.click('#matBtn')
                    pg.wait_for_timeout(300)
                    r = fr.evaluate(DARK_IN, '#matPanel')
                    check('390 智能写作素材抽屉无深色残留', not r['missing'] and not r['dark'], str(r))
                    pg.keyboard.press('Escape')
                    pg.wait_for_timeout(200)
                check('390 弹层无控制台报错', not errs, '；'.join(errs[:3]))

            ctx.close()
        browser.close()

    print(f'== THEME: {"OK" if not FAILS else "FAIL: " + str(len(FAILS))} ==')
    return 0 if not FAILS else 1


if __name__ == '__main__':
    sys.exit(main())
