#!/usr/bin/env python3
"""知识图谱页巡检（2026-12-22 改版：浅色外壳 + 深色图区）。

在统一主站壳里打开「知识图谱」（/nebula/universe/?embed=1），检查：
  - 外壳浅色、iframe 在当前内容区内完整可见；图谱处于 embed 模式；
  - 聚焦关系图：页面/顶栏/说明/右侧关系面板/观测侧栏是浅色，
    只有中心关系图画布是带边界的深色图卡片；
  - 总览/文档星团属于星图画布，本身保持深色；
  - 手机：页面/标签/内容浅色，只有星图画布 #m-graph 是深色；
  - 关系图：默认加载真实节点/关系；点节点进入直接邻居网络，按「它指向 / 指向它 / 双向」
    分组，有向边画箭头；关系类型可筛选；「全图」回到整张网络；
  - 从主站菜单进入图谱仍留在主站，不整页跳走。

只做只读浏览与 UI 交互，不写任何业务数据。默认测试 127.0.0.1:8765。

用法：
    ./venv/bin/python tools/ui/nebula_check.py
    ./venv/bin/python tools/ui/nebula_check.py --shots
"""
from __future__ import annotations

import argparse
import os
import sys
from typing import Any

from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765')
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SHOT_DIR = os.path.join(ROOT, 'shots', 'ui-v2', 'graph-light')

SIZES = [
    (1440, 900),
    (1280, 800),
    (1024, 768),
    (900, 500),
    (768, 1024),
    (390, 844),
    (320, 568),
    (844, 390),
    (1024, 400),
]
FAILS: list[str] = []
TOTAL = 0


def _click_visible(fr: Any, selector: str) -> None:
    fr.evaluate("""(sel) => {
      const b = [...document.querySelectorAll(sel)].find(x => {
        if (!x.getClientRects().length) return false;
        const cs = getComputedStyle(x);
        if (cs.visibility === 'hidden' || cs.display === 'none') return false;
        const pane = x.closest('.view-pane');
        if (pane && getComputedStyle(pane).visibility === 'hidden') return false;
        return true;
      });
      if (b) b.click();
    }""", selector)


def check(name: str, ok: bool, detail: Any = '') -> None:
    global TOTAL
    TOTAL += 1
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


SHELL = r"""() => {
  const f = document.querySelector('#nebulaFrame');
  /* 新壳用 .iframe-wrap 包一层；网关后的旧壳直接以 #v-nebula 作 iframe 容器。 */
  const wrap = document.querySelector('#v-nebula .iframe-wrap') || (f && f.parentElement);
  if (!f || !wrap) return {missing: true};
  const fr = f.getBoundingClientRect(), wr = wrap.getBoundingClientRect();
  const side = document.querySelector('.side');
  const top = document.querySelector('.topbar').getBoundingClientRect();
  const view = document.querySelector('.view.active');
  const nav = document.querySelector('.side .nav-item.active');
  return {
    view: view ? view.id : '',
    nav: nav ? nav.getAttribute('aria-label') : '',
    title: (document.querySelector('#pageTitle') || {}).textContent || '',
    sideBg: side ? getComputedStyle(side).backgroundColor : '',
    vw: innerWidth, vh: innerHeight,
    topBottom: Math.round(top.bottom),
    frame: {l: Math.round(fr.left), r: Math.round(fr.right), t: Math.round(fr.top),
            b: Math.round(fr.bottom), w: Math.round(fr.width), h: Math.round(fr.height)},
    wrap: {l: Math.round(wr.left), r: Math.round(wr.right), t: Math.round(wr.top),
           b: Math.round(wr.bottom), w: Math.round(wr.width), h: Math.round(wr.height)},
    src: f.src || '',
    display: getComputedStyle(f).display,
    overflow: document.documentElement.scrollWidth - innerWidth,
    bodyClass: document.body.className,
    mainBg: getComputedStyle(document.querySelector('.main')).backgroundColor,
    mainBgi: getComputedStyle(document.querySelector('.main')).backgroundImage.slice(0, 120),
    topBg: getComputedStyle(document.querySelector('.main > .topbar')).backgroundColor,
  };
}"""

INNER = r"""() => {
  const de = document.documentElement, body = document.body;
  const gs = (sel, prop) => {
    const e = document.querySelector(sel);
    if (!e) return null;
    const c = getComputedStyle(e);
    return c[prop || 'backgroundColor'];
  };
  const stage = document.querySelector('#stage');
  const mobile = document.querySelector('#mobile-universe');
  const space = document.querySelector('.space');
  const mGraph = document.querySelector('#m-graph');
  const u = window.__KHUniverse;
  const rel = u && u.rel ? u.rel() : null;
  return {
    embed: de.classList.contains('embed'),
    view: body.dataset.view,
    vw: innerWidth, vh: innerHeight,
    bodyBg: getComputedStyle(body).backgroundColor,
    htmlBg: getComputedStyle(de).backgroundColor,
    stageDisplay: stage ? getComputedStyle(stage).display : null,
    mobileDisplay: mobile ? getComputedStyle(mobile).display : null,
    clip: space ? getComputedStyle(space).clipPath : null,
    relBg: gs('#rel-panel', 'backgroundImage') || '',
    relTitleColor: gs('.rel-title', 'color'),
    navBg: gs('.primary-nav'),
    ctrlBg: gs('.controls'),
    mobileBg: mobile ? getComputedStyle(mobile).backgroundImage : '',
    mGraphBg: mGraph ? getComputedStyle(mGraph).backgroundColor : null,
    mGraphW: mGraph ? Math.round(mGraph.getBoundingClientRect().width) : 0,
    mGraphH: mGraph ? Math.round(mGraph.getBoundingClientRect().height) : 0,
    mOverflow: de.scrollWidth - innerWidth,
    mTabs: [...document.querySelectorAll('#m-tabs button')].map(b => (b.textContent || '').trim()),
    rel: rel,
    panel: (() => {
      const p = document.querySelector('#rel-panel');
      if (!p) return null;
      const r = p.getBoundingClientRect();
      const body = document.querySelector('#rel-body');
      const title = document.querySelector('.rel-title');
      const chip = document.querySelector('.rel-chip');
      const sum = document.querySelector('#rel-summary');
      const sc = stage ? stage.getBoundingClientRect().width / 1440 : 1;
      return {
        w: Math.round(r.width), h: Math.round(r.height),
        right: Math.round(r.right), bottom: Math.round(r.bottom),
        titleFs: title ? parseFloat(getComputedStyle(title).fontSize) * sc : 0,
        chipFs: chip ? parseFloat(getComputedStyle(chip).fontSize) * sc : 0,
        summaryFs: sum ? parseFloat(getComputedStyle(sum).fontSize) * sc : 0,
        bodyScroll: body ? body.scrollHeight : 0,
        bodyClient: body ? body.clientHeight : 0,
      };
    })(),
    frame: (() => {
      if (!stage) return null;
      const sr = stage.getBoundingClientRect();
      const cs = getComputedStyle(stage);
      const px = k => parseFloat(cs.getPropertyValue(k)) || 0;
      const sc = sr.width / 1440;
      return {
        l: Math.round(sr.left + px('--frame-left') * sc),
        t: Math.round(sr.top + px('--frame-top') * sc),
        r: Math.round(sr.right - px('--frame-right') * sc),
        b: Math.round(sr.bottom - px('--frame-bottom') * sc),
      };
    })(),
    stageRect: stage ? (() => { const b = stage.getBoundingClientRect(); return {
      l: Math.round(b.left), t: Math.round(b.top), rr: Math.round(b.right), b: Math.round(b.bottom) }; })() : null,
    navRect: (() => { const e = document.querySelector('.primary-nav'); if (!e) return null;
      const b = e.getBoundingClientRect(); return { t: Math.round(b.top), b: Math.round(b.bottom),
      l: Math.round(b.left), r: Math.round(b.right) }; })(),
    crumbRect: (() => { const e = document.querySelector('.view-focus .breadcrumb'); if (!e) return null;
      const b = e.getBoundingClientRect(); return { t: Math.round(b.top), b: Math.round(b.bottom),
      l: Math.round(b.left), r: Math.round(b.right) }; })(),
    footRect: (() => { const e = document.querySelector('.view-focus .rel-foot'); if (!e) return null;
      const b = e.getBoundingClientRect(); return { t: Math.round(b.top), b: Math.round(b.bottom),
      l: Math.round(b.left), r: Math.round(b.right) }; })(),
    ctrlRect: (() => { const e = document.querySelector('.controls'); if (!e) return null;
      const b = e.getBoundingClientRect(); return { t: Math.round(b.top), b: Math.round(b.bottom),
      l: Math.round(b.left), r: Math.round(b.right) }; })(),
  };
}"""

LABEL_INIT = r"""
(() => {
  const orig = CanvasRenderingContext2D.prototype.fillText;
  window.__KHRelLabels = [];
  CanvasRenderingContext2D.prototype.fillText = function(text, x, y, maxWidth) {
    try {
      if (this.canvas && this.canvas.id === 'space' && /Noto Sans CJK SC/.test(this.font)) {
        window.__KHRelLabels.push(String(text));
        if (window.__KHRelLabels.length > 6000) window.__KHRelLabels.splice(0, 3000);
      }
    } catch (e) {}
    return orig.apply(this, arguments);
  };
})();
"""


def frame_of(page: Any):
    for _ in range(24):
        fr = page.frame(url=lambda u: '/nebula/universe' in u and 'embed=1' in u)
        if fr:
            return fr
        page.wait_for_timeout(250)
    return None


def light_rgb(color: str) -> bool:
    """粗略判定一个 CSS rgb/rgba 是否属于浅色（不透明或半透明均可）。"""
    s = (color or '').replace(' ', '')
    if not s.startswith('rgb'):
        return False
    try:
        inside = s[s.index('(') + 1:s.index(')')]
        nums = [float(x) for x in inside.split(',')[:3]]
    except (ValueError, IndexError):
        return False
    return all(x >= 200 for x in nums)


def check_desktop_theme(w: int, i: dict[str, Any]) -> None:
    check(f'{w} 页面处于聚焦关系图', i.get('view') == 'focus', i.get('view'))
    check(f'{w} 外壳/页面保持浅色', i.get('bodyBg') == 'rgb(246, 243, 237)', i.get('bodyBg'))
    check(f'{w} 聚焦页显示桌面舞台', i.get('stageDisplay') == 'block', i.get('stageDisplay'))
    check(f'{w} 桌面内部导航为浅色', light_rgb(i.get('navBg')), i.get('navBg'))
    check(f'{w} 场景控制为浅色', light_rgb(i.get('ctrlBg')), i.get('ctrlBg'))
    check(f'{w} 右侧关系面板为浅色',
          '255, 254, 252' in (i.get('relBg') or '') and i.get('relTitleColor') == 'rgb(31, 37, 45)',
          f"bg={i.get('relBg','')[:80]} title={i.get('relTitleColor')}")
    clip = i.get('clip') or ''
    check(f'{w} 仅关系图画布为深色图区', clip.startswith('inset(') and 'round' in clip and i.get('mobileDisplay') == 'none',
          f"clip={i.get('clip')} mobile={i.get('mobileDisplay')}")
    check(f'{w} 图谱数据已加载',
          bool((i.get('rel') or {}).get('loaded')) and (i.get('rel') or {}).get('nodes', 0) > 0
          and (i.get('rel') or {}).get('links', 0) > 0, i.get('rel'))
    check(f'{w} 图谱无横向溢出', i.get('mOverflow', 99) <= 1, i.get('mOverflow'))
    sr = i.get('stageRect') or {}
    fr = i.get('frame') or {}
    nv = i.get('navRect') or {}
    cb = i.get('crumbRect') or {}
    ft = i.get('footRect') or {}
    ct = i.get('ctrlRect') or {}
    vh, vw = i.get('vh', 0), i.get('vw', 0)
    check(f'{w} 舞台等比铺满内容区（无上下留白）',
          sr.get('l', 99) <= 1 and sr.get('t', 99) <= 1
          and sr.get('rr', 0) >= vw - 1 and sr.get('b', 0) >= vh - 1, sr)
    check(f'{w} 图框顶部留导航、底部留控制条且尺寸用满',
          abs(fr.get('t', -1) - 100) <= 2 and abs(fr.get('b', -1) - (vh - 62)) <= 2
          and fr.get('l', -1) >= -1 and fr.get('r', 99999) <= vw + 1, fr)
    check(f'{w} 内部导航与面包屑在图框上方且完整可见',
          bool(nv) and nv.get('t', -1) >= 0 and nv.get('b', 999) <= fr.get('t', 0) + 1
          and bool(cb) and cb.get('t', -1) >= 0 and cb.get('b', 9999) <= fr.get('t', 0) + 1, f'nav={nv} crumb={cb} frame={fr}')
    check(f'{w} 全图/巡航/同步在图框下方且不被切',
          bool(ft) and ft.get('t', -1) >= fr.get('b', 9999) - 1 and ft.get('b', 99999) <= vh + 1
          and ft.get('l', -1) >= fr.get('l', 0) - 2, f'foot={ft} frame={fr}')
    if vh >= 620:
        check(f'{w} 左栏说明与控制卡完整在视口内',
              bool(cb) and cb.get('t', -1) >= 0 and bool(ct) and ct.get('b', 99999) <= vh + 1, ct)
    panel = i.get('panel') or {}
    check(f'{w} 右侧关系面板按原生宽度显示（≥270px）',
          panel.get('w', 0) >= 270 and panel.get('right', 9999) <= i.get('vw', 0) + 1
          and panel.get('bottom', 9999) <= i.get('vh', 0) + 1, panel)
    check(f'{w} 右栏文字为可读字号（标题≥18 / 胶囊≥11 / 摘要≥11）',
          panel.get('titleFs', 0) >= 18 and panel.get('chipFs', 0) >= 11
          and panel.get('summaryFs', 0) >= 11, panel)
    rel0 = i.get('rel') or {}
    check(f'{w} 默认只画可读子图（≤160 节点 / ≤320 线）',
          0 < rel0.get('displayNodes', 0) <= 160 and rel0.get('displayLinks', 0) <= 320
          and rel0.get('shownNodes') == rel0.get('displayNodes'), rel0)
    check(f'{w} 默认面板内容完整不截断',
          panel.get('bodyScroll', 1) <= panel.get('bodyClient', 0) + 4, panel)


def check_mobile_theme(w: int, i: dict[str, Any]) -> None:
    check(f'{w} 手机端使用窄屏星图', i.get('stageDisplay') == 'none' and i.get('mobileDisplay') == 'block',
          f"stage={i.get('stageDisplay')} mobile={i.get('mobileDisplay')}")
    check(f'{w} 手机页面保持浅色', i.get('bodyBg') == 'rgb(246, 243, 237)', i.get('bodyBg'))
    check(f'{w} 手机星图标签齐全',
          len(i.get('mTabs') or []) == 4 and {'总览', '图谱', '文档', '对话'} <= set(i.get('mTabs') or []),
          i.get('mTabs'))
    check(f'{w} 手机仅星图画布为深色', i.get('mGraphBg') == 'rgb(2, 2, 2)' and i.get('mGraphW', 0) > 120
          and i.get('mGraphH', 0) > 120 and '344' not in (i.get('clip') or ''),
          f"graphBg={i.get('mGraphBg')} size={i.get('mGraphW')}x{i.get('mGraphH')} clip={i.get('clip')}")
    check(f'{w} 图谱数据已加载',
          bool((i.get('rel') or {}).get('loaded')) and (i.get('rel') or {}).get('nodes', 0) > 0
          and (i.get('rel') or {}).get('links', 0) > 0, i.get('rel'))
    check(f'{w} 手机无横向溢出', i.get('mOverflow', 99) <= 1, i.get('mOverflow'))


def check_graph_interactions(page: Any, fr: Any, shot_path: str | None = None) -> None:
    """1440 生产/开发实例上验证聚焦邻居与关系类型筛选。空数据库跳过业务断言。"""
    rel = fr.evaluate("() => window.__KHUniverse.rel()")
    if not rel or not rel.get('loaded') or not rel.get('nodes'):
        print('  info 图谱无节点数据，跳过聚焦/筛选交互断言')
        return

    check('1440 默认停在适应全图（不自动巡航扎进局部）',
          abs((rel.get('zoom') or 0) - 1) < .02 and not rel.get('cruise'),
          f"zoom={rel.get('zoom')} cruise={rel.get('cruise')}")

    # 显示更多：默认 150 左右，点一次应增加且仍不超过抽样总数。
    more = fr.evaluate("""() => {
      const b = [...document.querySelectorAll('[data-rel-more]')].find(x => x.offsetParent);
      if (!b) return null;
      b.click();
      return true;
    }""")
    page.wait_for_timeout(900)
    st = fr.evaluate("() => window.__KHUniverse.rel()")
    check('1440 显示更多节点会扩充可读子图',
          bool(more) and st.get('displayNodes', 0) > rel.get('displayNodes', 0)
          and st.get('displayNodes', 0) <= st.get('nodes', 0), st)

    # 关系类型筛选：点第一个可见的非「全部」按钮，边数应收窄；再点全部还原。
    picked = fr.evaluate("""() => {
      const b = [...document.querySelectorAll('button[data-rel-edge]')]
        .find(x => x.offsetParent && x.getAttribute('data-rel-edge') !== '__all');
      if (!b) return null;
      const t = b.getAttribute('data-rel-edge');
      b.click();
      return t;
    }""")
    page.wait_for_timeout(700)
    st = fr.evaluate("() => window.__KHUniverse.rel()")
    check('1440 关系类型可筛选',
          bool(picked) and st.get('edgeFocus') and picked in (st.get('edgeFocus') or [])
          and st.get('shownLinks', 0) <= st.get('links', 0), st)
    fr.evaluate("""() => {
      const b = [...document.querySelectorAll('button[data-rel-edge="__all"]')]
        .find(x => x.offsetParent);
      if (b) b.click();
    }""")
    page.wait_for_timeout(600)
    st = fr.evaluate("() => window.__KHUniverse.rel()")
    check('1440 关系类型全部还原', not st.get('edgeFocus'), st.get('edgeFocus'))

    # 选中一个节点：进入它的直接关系网络，按方向分组，并能回到全图。
    top = fr.evaluate("() => window.__KHUniverse.relTop(80)")
    cand = None
    for n in top or []:
        if n.get('adj', 0) > 0 and n.get('adj', 0) <= 80:
            cand = n
            break
    if not cand:
        cand = next((n for n in (top or []) if n.get('adj', 0) > 0), None)
    if not cand:
        print('  info 图谱没有可聚焦的邻居数据，跳过聚焦断言')
        return
    fr.evaluate("(id) => window.__KHUniverse.relSelect(id)", cand['id'])
    page.wait_for_timeout(900)
    st = fr.evaluate("() => window.__KHUniverse.rel()")
    body_text = fr.evaluate("() => (document.querySelector('#rel-body') || {}).innerText || ''")
    check('1440 点节点进入直接关系网络',
          st.get('selected') == cand['id'] and st.get('shownNodes', 0) > 0
          and st.get('shownNodes', 0) <= st.get('nodes', 0), st)
    check('1440 关系按方向分组显示',
          any(x in body_text for x in ('它指向', '指向它', '双向关联')), body_text[:120])
    check('1440 聚焦说明包含方向提示', '箭头' in fr.inner_text('#rel-summary'), fr.inner_text('#rel-summary')[:120])
    if shot_path:
        page.screenshot(path=shot_path, full_page=False)
    fr.click('#rel-all')
    page.wait_for_timeout(700)
    st = fr.evaluate("() => window.__KHUniverse.rel()")
    check('1440 全图还原整张网络',
          not st.get('selected') and not st.get('edgeFocus')
          and st.get('shownNodes') == st.get('displayNodes'), st)

    # 缩放控件与自动巡航：按钮真实可点，镜头变化，用户接管后巡航停止。
    _click_visible(fr, '[data-rel-zoom="fit"]')
    page.wait_for_timeout(250)
    z0 = fr.evaluate("() => window.__KHUniverse.rel().zoom")
    fr.click('.view-pane[data-pane="focus"] .rel-tools [data-rel-zoom="in"]')
    page.wait_for_timeout(250)
    st = fr.evaluate("() => window.__KHUniverse.rel()")
    check('1440 放大按钮改变镜头', st.get('zoom', 0) > z0 + .04, st.get('zoom'))
    val = fr.evaluate("""() => { const e = [...document.querySelectorAll('.view-pane[data-pane="focus"] .rel-tools [data-rel-zoom-val]')][0]; return e ? e.textContent : ''; }""")
    check('1440 缩放百分比跟随镜头', val == str(round(st.get('zoom', 0) * 100)) + '%', val)
    fr.click('.view-pane[data-pane="focus"] .rel-tools [data-rel-zoom="fit"]')
    page.wait_for_timeout(250)
    st = fr.evaluate("() => window.__KHUniverse.rel()")
    check('1440 适应图卡还原', abs(st.get('zoom', 0) - 1) < .02, st.get('zoom'))

    zc0 = fr.evaluate("() => window.__KHUniverse.rel().zoom")
    fr.click('#rel-cruise')
    page.wait_for_timeout(500)
    st = fr.evaluate("() => window.__KHUniverse.rel()")
    check('1440 巡航开启并显示巡航中',
          bool(st.get('cruise')) and fr.get_attribute('#rel-cruise', 'aria-pressed') == 'true',
          f"cruise={st.get('cruise')} text={fr.inner_text('#rel-cruise')}")
    page.wait_for_timeout(3600)
    zc1 = fr.evaluate("() => window.__KHUniverse.rel().zoom")
    check('1440 巡航会移动并缩放镜头', abs(zc1 - zc0) > .05, f'zoom {zc0} -> {zc1}')
    fr.click('.view-pane[data-pane="focus"] .rel-tools [data-rel-zoom="in"]')
    page.wait_for_timeout(300)
    st = fr.evaluate("() => window.__KHUniverse.rel()")
    check('1440 手动缩放会接管巡航', not st.get('cruise'), st.get('cruise'))
    _click_visible(fr, '[data-rel-zoom="fit"]')
    page.wait_for_timeout(250)

    # 真实滚轮：必须改变镜头并接管巡航。
    fr.click('#rel-cruise')
    page.wait_for_timeout(500)
    st = fr.evaluate("() => window.__KHUniverse.rel()")
    check('1440 滚轮测试前巡航已开启', bool(st.get('cruise')), st.get('cruise'))
    z0 = st.get('zoom', 0)
    iframe = page.evaluate("""() => {
      const f = document.querySelector('#nebulaFrame');
      if (!f) return null;
      const r = f.getBoundingClientRect();
      return {l: r.left, t: r.top};
    }""")
    pt = fr.evaluate("""() => {
      const c = document.getElementById('space');
      if (!c) return null;
      const r = c.getBoundingClientRect();
      for (const fy of [.55, .45, .65, .35]) {
        for (const fx of [.35, .25, .5, .65, .15]) {
          const x = r.left + r.width * fx, y = r.top + r.height * fy;
          const e = document.elementFromPoint(x, y);
          if (e && e.id === 'space') return {x, y};
        }
      }
      return null;
    }""")
    if iframe and pt:
        page.mouse.move(iframe['l'] + pt['x'], iframe['t'] + pt['y'])
        page.wait_for_timeout(150)
        page.mouse.wheel(0, -300)
        page.wait_for_timeout(700)
        st = fr.evaluate("() => window.__KHUniverse.rel()")
        check('1440 真实滚轮缩放改变镜头', st.get('zoom', 0) > z0 + .04, f"zoom {z0} -> {st.get('zoom')}")
        check('1440 真实滚轮接管巡航', not st.get('cruise'), st.get('cruise'))
    else:
        check('1440 真实滚轮缩放改变镜头', False, f'iframe={iframe} point={pt}')
        check('1440 真实滚轮接管巡航', False, 'no canvas point')
    _click_visible(fr, '[data-rel-zoom="fit"]')
    page.wait_for_timeout(250)

    # 减少动效：开启后立即停巡航，且拒绝再启动。
    fr.click('#rel-cruise')
    page.wait_for_timeout(500)
    st = fr.evaluate("() => window.__KHUniverse.rel()")
    check('1440 减少动效测试前巡航已开启', bool(st.get('cruise')), st.get('cruise'))
    _click_visible(fr, '#reduce')
    page.wait_for_timeout(400)
    st = fr.evaluate("""() => ({
      cruise: window.__KHUniverse.rel().cruise,
      reduced: window.__KHUniverse.reduced(),
      label: (document.getElementById('reduce-label') || {}).textContent || ''
    })""")
    check('1440 开启减少动效会停止巡航',
          st.get('reduced') is True and not st.get('cruise') and 'On' in (st.get('label') or ''), st)
    _click_visible(fr, '[data-rel-cruise]')
    page.wait_for_timeout(500)
    toast = fr.evaluate("() => (document.getElementById('rel-toast') || {}).textContent || ''")
    st = fr.evaluate("() => ({cruise: window.__KHUniverse.rel().cruise, reduced: window.__KHUniverse.reduced()})")
    check('1440 减少动效下巡航不能启动', st.get('reduced') is True and not st.get('cruise'), st)
    check('1440 减少动效拒绝巡航有提示', '减少动效' in toast, toast)
    _click_visible(fr, '#reduce')
    page.wait_for_timeout(350)
    st = fr.evaluate("""() => ({
      reduced: window.__KHUniverse.reduced(),
      label: (document.getElementById('reduce-label') || {}).textContent || ''
    })""")
    check('1440 关闭减少动效恢复', st.get('reduced') is False and 'Reduce' in (st.get('label') or ''), st)


def check_reduced_motion_os(browser: Any) -> None:
    """系统 prefers-reduced-motion：默认不启动巡航，且按钮与拒绝提示一致。"""
    print('== 1440x900 系统减少动效 ==')
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, reduced_motion='reduce')
    pg = ctx.new_page()
    errs: list[str] = []
    pg.on('console', lambda m: errs.append(m.text[:180]) if m.type == 'error' else None)
    pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:180]))
    pg.goto(f'{BASE}/?page=nebula', wait_until='domcontentloaded', timeout=90000)
    pg.wait_for_timeout(3600)
    fr = frame_of(pg)
    check('系统减少动效图谱 iframe 已加载', bool(fr))
    if fr:
        try:
            fr.wait_for_function(
                "() => window.__KHUniverse && window.__KHUniverse.rel && window.__KHUniverse.rel().loaded",
                timeout=20000)
        except Exception:
            pass
        pg.wait_for_timeout(900)
        st = fr.evaluate("""() => {
          const rb = document.getElementById('reduce');
          return {
            loaded: window.__KHUniverse.rel().loaded,
            cruise: window.__KHUniverse.rel().cruise,
            reduced: window.__KHUniverse.reduced(),
            label: (document.getElementById('reduce-label') || {}).textContent || '',
            pressed: rb ? rb.getAttribute('aria-pressed') : null
          };
        }""")
        check('系统减少动效被识别',
              st.get('loaded') and st.get('reduced') is True
              and st.get('pressed') == 'true' and 'On' in (st.get('label') or ''), st)
        check('系统减少动效默认不自动巡航', not st.get('cruise'), st)
        _click_visible(fr, '[data-rel-cruise]')
        pg.wait_for_timeout(500)
        toast = fr.evaluate("() => (document.getElementById('rel-toast') || {}).textContent || ''")
        st = fr.evaluate("() => ({cruise: window.__KHUniverse.rel().cruise, reduced: window.__KHUniverse.reduced()})")
        check('系统减少动效下巡航不能启动', st.get('reduced') is True and not st.get('cruise'), st)
        check('系统减少动效拒绝巡航有提示', '减少动效' in toast, toast)
        fr.click('.nav-tab[data-nav="overview"]')
        pg.wait_for_timeout(800)
        st = fr.evaluate("() => ({view: window.__KHUniverse.view(), star: window.__KHUniverse.star()})")
        check('系统减少动效下总览不自动巡航',
              st.get('view') == 'overview' and not (st.get('star') or {}).get('cruise'), st)
        fr.click('.nav-tab[data-nav="library"]')
        pg.wait_for_timeout(800)
        st = fr.evaluate("() => ({view: window.__KHUniverse.view(), star: window.__KHUniverse.star()})")
        check('系统减少动效下文档不自动巡航',
              st.get('view') == 'library' and not (st.get('star') or {}).get('cruise'), st)
    check('系统减少动效无控制台报错', not errs, '；'.join(errs[:3]))
    ctx.close()


def check_desktop_lod(browser: Any) -> None:
    """桌面关系图标签 LOD：放大后按视口/度数增加标签，用真实 Canvas 绘制文本计数。"""
    print('== 1440x900 桌面标签 LOD ==')
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, reduced_motion='reduce')
    pg = ctx.new_page()
    pg.add_init_script(LABEL_INIT)
    errs: list[str] = []
    pg.on('console', lambda m: errs.append(m.text[:180]) if m.type == 'error' else None)
    pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:180]))
    pg.goto(f'{BASE}/?page=nebula', wait_until='domcontentloaded', timeout=90000)
    pg.wait_for_timeout(3600)
    fr = frame_of(pg)
    check('标签 LOD 图谱 iframe 已加载', bool(fr))
    if fr:
        try:
            fr.wait_for_function(
                "() => window.__KHUniverse && window.__KHUniverse.rel && window.__KHUniverse.rel().loaded",
                timeout=20000)
        except Exception:
            pass
        pg.wait_for_timeout(1600)
        _click_visible(fr, '[data-rel-zoom="fit"]')
        pg.wait_for_timeout(1800)

        def snapshot() -> dict[str, Any]:
            fr.evaluate("() => { window.__KHRelLabels = []; }")
            pg.wait_for_timeout(300)
            return fr.evaluate("""() => {
              const rows = window.__KHRelLabels || [];
              window.__KHRelLabels = [];
              const texts = [...new Set(rows.map(x => String(x)))];
              return {zoom: window.__KHUniverse.rel().zoom, count: texts.length, sample: texts.slice(0, 6)};
            }""")

        a = snapshot()
        check('1440 桌面默认标签已绘制', a.get('count', 0) > 0, a)
        _click_visible(fr, '[data-rel-zoom="in"]')
        pg.wait_for_timeout(1800)
        _click_visible(fr, '[data-rel-zoom="in"]')
        pg.wait_for_timeout(1800)
        b = snapshot()
        check('1440 桌面放大后标签 LOD 增多',
              b.get('zoom', 0) > 1.5 and b.get('count', 0) > a.get('count', 0),
              f"zoom {a.get('zoom')}->{b.get('zoom')} labels {a.get('count')}->{b.get('count')}")
    check('标签 LOD 无控制台报错', not errs, '；'.join(errs[:3]))
    ctx.close()


def _star_canvas_point(fr: Any) -> dict[str, float] | None:
    """在关系图画布上找一个当前真的落在 #space 上的空白点（避开 DOM 标签）。"""
    return fr.evaluate("""() => {
      const c = document.getElementById('space');
      if (!c) return null;
      const r = c.getBoundingClientRect();
      for (const fy of [.55, .45, .65, .35, .75]) {
        for (const fx of [.35, .25, .5, .65, .15, .75]) {
          const x = r.left + r.width * fx, y = r.top + r.height * fy;
          const e = document.elementFromPoint(x, y);
          if (e && e.id === 'space') return {x, y};
        }
      }
      return null;
    }""")


def check_star_views(browser: Any) -> None:
    """总览/文档/对话：同一浅色外壳 + 深色图卡，缩放/平移/巡航都要实际生效；
    切走再切回关系图时镜头必须重置，不能停在上一处缩放。"""
    print('== 1440x900 总览/文档/对话图谱 ==')
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
    pg = ctx.new_page()
    errs: list[str] = []
    pg.on('console', lambda m: errs.append(m.text[:180]) if m.type == 'error' else None)
    pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:180]))
    pg.goto(f'{BASE}/?page=nebula', wait_until='domcontentloaded', timeout=90000)
    fr = frame_of(pg)
    check('星图验收 iframe 已加载', bool(fr))
    if not fr:
        check('星图验收无控制台报错', not errs, '；'.join(errs[:3]))
        ctx.close()
        return
    try:
        fr.wait_for_function(
            "() => window.__KHUniverse && window.__KHUniverse.rel && window.__KHUniverse.rel().loaded",
            timeout=30000)
    except Exception:
        pass
    pg.wait_for_timeout(800)
    clips: dict[str, str] = {}

    for view, label in (('overview', '总览'), ('library', '文档')):
        fr.click(f'.nav-tab[data-nav="{view}"]')
        pg.wait_for_timeout(900)
        st = fr.evaluate("""(v) => {
          const u = window.__KHUniverse;
          const pane = document.querySelector('.view-pane[data-pane="' + v + '"]');
          const h1 = pane ? pane.querySelector('h1') : null;
          const tools = pane ? pane.querySelector('.star-tools') : null;
          const foot = pane ? pane.querySelector('.star-foot') : null;
          const cs = tools ? getComputedStyle(tools) : null;
          const clip = getComputedStyle(document.querySelector('.space')).clipPath;
          const bodyBg = getComputedStyle(document.body).backgroundColor;
          return {
            view: u.view(), star: u.star(), bodyBg: bodyBg, clip: clip,
            titleColor: h1 ? getComputedStyle(h1).color : '',
            tags: pane ? pane.querySelectorAll('.cluster-tag').length : 0,
            docs: pane ? pane.querySelectorAll('.doc-node').length : 0,
            tools: !!(tools && tools.getClientRects().length && cs && cs.visibility !== 'hidden'),
            toolButtons: tools ? tools.querySelectorAll('button').length : 0,
            foot: !!(foot && foot.getClientRects().length), footText: foot ? foot.innerText : '',
            transform: document.getElementById('space').style.transform,
            tagTransform: (document.getElementById('cluster-tags') || {}).style
              ? document.getElementById('cluster-tags').style.transform : '',
            docTransform: (document.getElementById('doc-field') || {}).style
              ? document.getElementById('doc-field').style.transform : ''
          };
        }""", view)
        clips[view] = st.get('clip') or ''
        check(f'{label}页签切到{label}且自动巡航',
              st.get('view') == view and bool((st.get('star') or {}).get('cruise')), st.get('star'))
        check(f'{label}页浅色页面/深色图卡',
              st.get('bodyBg') == 'rgb(246, 243, 237)'
              and (st.get('clip') or '').startswith('inset(') and 'round' in (st.get('clip') or ''),
              f"bg={st.get('bodyBg')} clip={st.get('clip')}")
        check(f'{label}页标题在浅色区域可读', st.get('titleColor') == 'rgb(31, 37, 45)', st.get('titleColor'))
        check(f'{label}页缩放工具与巡航按钮可见',
              st.get('tools') and st.get('toolButtons', 0) >= 3 and st.get('foot')
              and '巡航' in (st.get('footText') or ''), st)
        check(f'{label}页星图有相机变换', bool(st.get('transform')), st.get('transform'))
        if view == 'overview':
            check('总览星团标签随镜头变换', bool(st.get('tagTransform')) and st.get('tags', 0) == 5,
                  f"tags={st.get('tags')} tf={st.get('tagTransform')}")
        else:
            check('文档星体随镜头变换', bool(st.get('docTransform')) and st.get('docs', 0) > 0,
                  f"docs={st.get('docs')} tf={st.get('docTransform')}")

        z0 = fr.evaluate("(v) => window.__KHUniverse.star().zoom", view)
        fr.click(f'.view-pane[data-pane="{view}"] .star-tools [data-rel-zoom="in"]')
        pg.wait_for_timeout(250)
        st = fr.evaluate("""(v) => {
          const u = window.__KHUniverse, s = u.star();
          return {zoom: s.zoom, cruise: s.cruise,
            pct: (document.querySelector('.view-pane[data-pane="' + v + '"] .star-tools [data-rel-zoom-val]') || {}).textContent || ''};
        }""", view)
        check(f'{label}页放大按钮改变镜头', st.get('zoom', 0) > z0 + .04, st.get('zoom'))
        check(f'{label}页放大按钮接管巡航', not st.get('cruise'), st.get('cruise'))
        check(f'{label}页缩放百分比跟随镜头', st.get('pct') == str(round(st.get('zoom', 0) * 100)) + '%', st.get('pct'))
        fr.click(f'.view-pane[data-pane="{view}"] .star-tools [data-rel-zoom="fit"]')
        pg.wait_for_timeout(250)
        st = fr.evaluate("() => window.__KHUniverse.star()")
        check(f'{label}页适应图卡还原', abs(st.get('zoom', 0) - 1) < .02, st.get('zoom'))

        fr.click(f'.view-pane[data-pane="{view}"] .star-foot [data-rel-cruise]')
        pg.wait_for_timeout(500)
        st = fr.evaluate("() => window.__KHUniverse.star()")
        pressed = fr.get_attribute(f'.view-pane[data-pane="{view}"] .star-foot [data-rel-cruise]', 'aria-pressed')
        check(f'{label}页巡航按钮开启', bool(st.get('cruise')) and pressed == 'true',
              f"cruise={st.get('cruise')} pressed={pressed}")
        pg.wait_for_timeout(3600)
        st = fr.evaluate("() => window.__KHUniverse.star()")
        check(f'{label}页巡航会移动镜头', st.get('zoom', 0) > 1.02, st.get('zoom'))

        # 真实滚轮同样必须接管并在空白画布上缩放。
        fr.click(f'.view-pane[data-pane="{view}"] .star-tools [data-rel-zoom="fit"]')
        pg.wait_for_timeout(200)
        fr.click(f'.view-pane[data-pane="{view}"] .star-foot [data-rel-cruise]')
        pg.wait_for_timeout(500)
        iframe = pg.evaluate("""() => {
          const f = document.querySelector('#nebulaFrame');
          if (!f) return null;
          const r = f.getBoundingClientRect();
          return {l: r.left, t: r.top};
        }""")
        pt = _star_canvas_point(fr)
        if iframe and pt:
            zc0 = fr.evaluate("() => window.__KHUniverse.star().zoom")
            pg.mouse.move(iframe['l'] + pt['x'], iframe['t'] + pt['y'])
            pg.wait_for_timeout(120)
            pg.mouse.wheel(0, -300)
            pg.wait_for_timeout(700)
            st = fr.evaluate("() => window.__KHUniverse.star()")
            check(f'{label}页真实滚轮缩放改变镜头', st.get('zoom', 0) > zc0 + .04,
                  f"zoom {zc0} -> {st.get('zoom')}")
            check(f'{label}页真实滚轮接管巡航', not st.get('cruise'), st.get('cruise'))
        else:
            check(f'{label}页真实滚轮缩放改变镜头', False, f'iframe={iframe} point={pt}')
            check(f'{label}页真实滚轮接管巡航', False, 'no canvas point')

        # 真实拖拽平移，同样不得误触到 DOM 标签。
        fr.click(f'.view-pane[data-pane="{view}"] .star-tools [data-rel-zoom="fit"]')
        pg.wait_for_timeout(250)
        iframe = pg.evaluate("""() => {
          const f = document.querySelector('#nebulaFrame');
          const r = f.getBoundingClientRect(); return {l: r.left, t: r.top};
        }""")
        pt = _star_canvas_point(fr)
        if iframe and pt:
            c0 = fr.evaluate("() => window.__KHUniverse.star().cam.desktop")
            x = iframe['l'] + pt['x']; y = iframe['t'] + pt['y']
            pg.mouse.move(x, y); pg.mouse.down()
            pg.mouse.move(x + 45, y - 18, steps=4)
            pg.mouse.up(); pg.wait_for_timeout(300)
            c1 = fr.evaluate("() => window.__KHUniverse.star().cam.desktop")
            check(f'{label}页拖动平移镜头',
                  bool(c0) and bool(c1) and (abs(c1['cx'] - c0['cx']) + abs(c1['cy'] - c0['cy'])) > .4,
                  f'{c0} -> {c1}')
        else:
            check(f'{label}页拖动平移镜头', False, f'iframe={iframe} point={pt}')

    # 四档必须共用同一块固定图框：位置与大小都不能随页签变。
    fr.click('.nav-tab[data-nav="focus"]')
    pg.wait_for_timeout(700)
    clips['focus'] = fr.evaluate("() => getComputedStyle(document.querySelector('.space')).clipPath")
    fr.click('#nav-chats')
    pg.wait_for_timeout(700)
    clips['chats'] = fr.evaluate("() => getComputedStyle(document.querySelector('.space')).clipPath")
    check('总览/文档/图谱/对话四档图框一致', len(set(clips.values())) == 1
          and clips.get('overview', '').startswith('inset(') and 'round' in clips.get('overview', ''), clips)

    # 切到对话（关系图一个筛选页签），再切回图谱：镜头重置并继续巡航。
    fr.click('#nav-chats')
    pg.wait_for_timeout(800)
    st = fr.evaluate("""() => {
      const u = window.__KHUniverse, r = u.rel();
      return {view: u.view(), route: r.routeCluster, typeFocus: r.typeFocus, cruise: r.cruise, zoom: r.zoom};
    }""")
    check('对话页签保留对话类型并自动巡航',
          st.get('view') == 'focus' and st.get('route') == 'conversations'
          and 'conversation' in (st.get('typeFocus') or []) and bool(st.get('cruise')), st)

    fr.click('.nav-tab[data-nav="focus"]')
    pg.wait_for_timeout(900)
    zoomed = False
    for _ in range(50):
        st = fr.evaluate("() => window.__KHUniverse.rel()")
        if st.get('cruise') and st.get('zoom', 0) > 1.5:
            zoomed = True
            break
        pg.wait_for_timeout(250)
    check('回关系图前自动巡航已拉近', zoomed)
    fr.click('.nav-tab[data-nav="overview"]')
    pg.wait_for_timeout(600)
    fr.click('.nav-tab[data-nav="focus"]')
    pg.wait_for_timeout(350)
    st = fr.evaluate("""() => {
      const u = window.__KHUniverse, r = u.rel();
      return {view: u.view(), cruise: r.cruise, zoom: r.zoom, star: u.star()};
    }""")
    check('从总览回图谱不再停在上次缩放',
          st.get('view') == 'focus' and bool(st.get('cruise')) and st.get('zoom', 9) < 1.08, st)
    check('回图谱后星图相机已清除',
          not (st.get('star') or {}).get('active')
          and fr.evaluate("() => document.getElementById('space').style.transform") == '',
          st.get('star'))
    check('星图验收无控制台报错', not errs, '；'.join(errs[:3]))
    ctx.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--shots', action='store_true', help='保存截图到 shots/ui-v2/graph-light/')
    ap.add_argument('--sizes', default='', help='只跑指定尺寸，如 1440x900,1280x800,390x844')
    ap.add_argument('--stars-only', action='store_true', help='只跑总览/文档/对话/回切镜头验收')
    ap.add_argument('--main-only', action='store_true', help='只跑主巡检，不跑 LOD/减少动效/星图补测')
    args = ap.parse_args()
    if args.shots:
        os.makedirs(SHOT_DIR, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=_chromium(),
            args=['--no-sandbox', '--disable-dev-shm-usage'],
        )
        if args.stars_only:
            check_star_views(browser)
            browser.close()
            print(f'== NEBULA-STARS: {"OK" if not FAILS else "FAIL: " + str(len(FAILS))} ==')
            return 0 if not FAILS else 1
        sizes = SIZES
        if args.sizes:
            sizes = []
            for tok in args.sizes.split(','):
                if 'x' in tok.lower():
                    sw, sh = tok.lower().split('x', 1)
                    sizes.append((int(sw), int(sh)))
        for w, h in sizes:
            print(f'== {w}x{h} ==')
            ctx = browser.new_context(viewport={'width': w, 'height': h})
            pg = ctx.new_page()
            errs: list[str] = []
            pg.on('console', lambda m: errs.append(m.text[:180]) if m.type == 'error' else None)
            pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:180]))

            pg.goto(f'{BASE}/?page=nebula', wait_until='domcontentloaded', timeout=90000)
            pg.wait_for_timeout(3600)
            s = pg.evaluate(SHELL)
            if s.get('missing'):
                check(f'{w} 图谱视图与 iframe 存在', False, s)
                ctx.close()
                continue
            check(f'{w} 图谱视图激活', s.get('view') == 'v-nebula' and s.get('nav') == '知识图谱'
                  and s.get('title') == '知识图谱', f"view={s.get('view')} nav={s.get('nav')} title={s.get('title')}")
            check(f'{w} 外壳保持浅色', s.get('sideBg') == 'rgb(251, 250, 247)', s.get('sideBg'))
            f, wr = s.get('frame') or {}, s.get('wrap') or {}
            check(f'{w} iframe 在内容区内完整显示',
                  s.get('display') == 'block' and f.get('t', -1) >= s.get('topBottom', 0)
                  and f.get('l', -1) >= 0 and f.get('r', 9999) <= s.get('vw', 0) + 1
                  and abs(f.get('w', 0) - wr.get('w', 0)) <= 3
                  and abs(f.get('h', 0) - wr.get('h', 0)) <= 3,
                  f'frame={f} wrap={wr} topBottom={s.get("topBottom")}')
            check(f'{w} iframe 是图谱嵌入页',
                  '/nebula/universe/' in s.get('src', '') and 'embed=1' in s.get('src', ''), s.get('src'))
            check(f'{w} 主站外壳无横向溢出', s.get('overflow', 99) <= 1, s.get('overflow'))
            if 'graph-page' in (s.get('bodyClass') or ''):
                check(f'{w} 图谱页顶栏不再透出深色底',
                      s.get('mainBg') != 'rgb(7, 6, 5)' and '251, 250, 247, 0' in (s.get('topBg') or ''),
                      f"main={s.get('mainBg')} top={s.get('topBg')}")

            fr = frame_of(pg)
            check(f'{w} 图谱 iframe 已加载', bool(fr))
            if fr:
                try:
                    fr.wait_for_function(
                        "() => window.__KHUniverse && window.__KHUniverse.rel && window.__KHUniverse.rel().loaded",
                        timeout=20000)
                except Exception:
                    pass
                pg.wait_for_timeout(700)
                r0 = fr.evaluate("() => window.__KHUniverse.rel()")
                if w == 1440 and r0 and r0.get('loaded') and r0.get('nodes', 0) > 0:
                    check('1440 默认停在适应全图', not r0.get('cruise') and abs((r0.get('zoom') or 0) - 1) < .02,
                          f"cruise={r0.get('cruise')} zoom={r0.get('zoom')}")
                if w == 390 and r0 and r0.get('loaded') and r0.get('nodes', 0) > 0:
                    check(f'{w} 默认自动巡航', bool(r0.get('cruise')), r0.get('cruise'))
                if r0 and r0.get('loaded') and r0.get('nodes', 0) > 0:
                    _click_visible(fr, '[data-rel-cruise]')
                    pg.wait_for_timeout(250)
                    _click_visible(fr, '[data-rel-zoom="fit"]')
                    pg.wait_for_timeout(250)
                i = fr.evaluate(INNER)
                if os.environ.get('KB_NEBULA_DEBUG'):
                    dbg = fr.evaluate("""() => {
                      const q = s => document.querySelector(s);
                      const r = e => { if (!e) return null; const b = e.getBoundingClientRect();
                        return {l: Math.round(b.left), t: Math.round(b.top), rr: Math.round(b.right), b: Math.round(b.bottom), w: Math.round(b.width), h: Math.round(b.height)}; };
                      const st = q('#stage'), cs = getComputedStyle(st);
                      const vars = ['--frame-left','--frame-right','--frame-top','--frame-bottom','--left-x','--left-w','--panel-w','--panel-t','--panel-b','--foot-l','--foot-b','--crumb-t','--ui-scale'];
                      return {vw: innerWidth, vh: innerHeight, stage: r(st), nav: r(q('.primary-nav')),
                        head: r(q('.rel-head')), panel: r(q('#rel-panel')), foot: r(q('.rel-foot')),
                        space: r(q('.space')), vars: Object.fromEntries(vars.map(k => [k, cs.getPropertyValue(k).trim()]))};
                    }""")
                    print(f'  DBG {w}x{h} shell={s.get("frame")} inner={dbg}')
                check(f'{w} 图谱处于嵌入模式', bool(i.get('embed')), i.get('vw'))
                if i.get('vw', 0) > 900:
                    check_desktop_theme(w, i)
                    if i.get('vh', 0) >= 620:
                        lr = fr.evaluate("""() => {
                          const q = s => document.querySelector(s);
                          const r = e => { if (!e) return null; const b = e.getBoundingClientRect(); return {l: b.left, t: b.top, b: b.bottom, r: b.right, w: b.width}; };
                          const head = r(q('.rel-head')), ctrl = r(q('.controls')), stage = r(q('#stage'));
                          return {head, ctrl, stageW: stage ? stage.w : 0};
                        }""")
                        hd, ct = lr.get('head') or {}, lr.get('ctrl') or {}
                        check(f'{w} 图谱左栏控制卡在说明下方且不重叠',
                              bool(hd) and bool(ct) and ct.get('t', -1) >= hd.get('b', 99999) - 1
                              and abs(ct.get('l', -1) - hd.get('l', -2)) <= 2,
                              f"head={hd} ctrl={ct}")
                        check(f'{w} 图谱左栏收窄到 280 设计宽',
                              lr.get('stageW', 0) > 0 and hd.get('w', 999) / lr['stageW'] <= 0.205,
                              f"headW={hd.get('w')} stageW={lr.get('stageW')}")
                    if h >= 600:
                        fr.click('#panel-toggle')
                        pg.wait_for_timeout(700)
                        pn = fr.evaluate("""() => {
                          const p = document.querySelector('#insight-panel');
                          if (!p) return null;
                          const r = p.getBoundingClientRect(), c = getComputedStyle(p);
                          return {open: document.body.classList.contains('is-panel-open'),
                                  vis: c.visibility, bg: c.backgroundImage,
                                  left: Math.round(r.left), right: Math.round(r.right), vw: innerWidth};
                        }""")
                        check(f'{w} 观测侧栏打开且为浅色',
                              bool(pn) and pn.get('open') and pn.get('vis') == 'visible'
                              and '255, 254, 252' in (pn.get('bg') or '')
                              and pn.get('left', -1) >= -1 and pn.get('right', 9999) <= pn.get('vw', 0) + 1, pn)
                        fr.click('#panel-close')
                        pg.wait_for_timeout(700)
                        pn2 = fr.evaluate("() => ({open: document.body.classList.contains('is-panel-open'), vis: getComputedStyle(document.querySelector('#insight-panel')).visibility})")
                        check(f'{w} 观测侧栏可收起', not pn2.get('open') and pn2.get('vis') == 'hidden', pn2)
                else:
                    check_mobile_theme(w, i)
                    ctrl = fr.evaluate("""() => {
                      const tools = document.querySelector('.m-graph-tools');
                      const buttons = tools ? [...tools.querySelectorAll('button')].filter(b => b.offsetParent).length : 0;
                      return {shown: !!tools && tools.offsetParent !== null, buttons};
                    }""")
                    check(f'{w} 手机缩放/巡航控件可见', ctrl.get('shown') and ctrl.get('buttons', 0) >= 4, ctrl)
                if args.shots:
                    pg.screenshot(path=os.path.join(SHOT_DIR, f'final-{w}x{h}.png'), full_page=False)
                if w == 390:
                    labels0 = fr.evaluate(
                        "() => [...document.querySelectorAll('.m-gtag-rel')].filter(e => e.offsetParent !== null).length")
                    _click_visible(fr, '.m-graph-tools [data-rel-zoom="in"]')
                    pg.wait_for_timeout(250)
                    mz1 = fr.evaluate("() => window.__KHUniverse.rel().zoom")
                    check('390 手机放大按钮生效', mz1 > 1.05, mz1)
                    labels1 = fr.evaluate(
                        "() => [...document.querySelectorAll('.m-gtag-rel')].filter(e => e.offsetParent !== null).length")
                    if labels1 <= labels0:
                        _click_visible(fr, '.m-graph-tools [data-rel-zoom="in"]')
                        pg.wait_for_timeout(900)
                        labels1 = fr.evaluate(
                            "() => [...document.querySelectorAll('.m-gtag-rel')].filter(e => e.offsetParent !== null).length")
                    check('390 手机放大后标签 LOD 增多', labels0 > 0 and labels1 > labels0, f'{labels0} -> {labels1}')
                    _click_visible(fr, '.m-graph-tools [data-rel-cruise]')
                    pg.wait_for_timeout(500)
                    mc = fr.evaluate("() => window.__KHUniverse.rel().cruise")
                    check('390 手机巡航按钮生效', bool(mc), mc)
                    _click_visible(fr, '.m-graph-tools [data-rel-cruise]')
                    pg.wait_for_timeout(200)
                    _click_visible(fr, '.m-graph-tools [data-rel-zoom="fit"]')
                if w == 1440:
                    if fr:
                        check_graph_interactions(
                            pg, fr,
                            os.path.join(SHOT_DIR, 'focus-1440.png') if args.shots else None,
                        )
            check(f'{w} 主站/图谱无控制台报错', not errs, '；'.join(errs[:3]))

            if w == 1440:
                pg.goto(f'{BASE}/?page=dash', wait_until='domcontentloaded', timeout=90000)
                pg.wait_for_timeout(2200)
                pg.click('.side .nav-item[data-page="nebula"]')
                pg.wait_for_timeout(3600)
                m = pg.evaluate(SHELL)
                check('1440 菜单进入图谱仍在主站',
                      m.get('view') == 'v-nebula' and m.get('nav') == '知识图谱' and '/nebula' not in pg.url,
                      f"view={m.get('view')} nav={m.get('nav')} url={pg.url}")
            ctx.close()
        if not args.main_only:
            check_desktop_lod(browser)
            check_star_views(browser)
            check_reduced_motion_os(browser)
        browser.close()

    print(f'== NEBULA: {"OK" if not FAILS else "FAIL: " + str(len(FAILS))} ==')
    return 0 if not FAILS else 1


if __name__ == '__main__':
    sys.exit(main())
