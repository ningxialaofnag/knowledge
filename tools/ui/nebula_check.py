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
    check(f'{w} 仅关系图画布为深色图区', '344px' in (i.get('clip') or '') and i.get('mobileDisplay') == 'none',
          f"clip={i.get('clip')} mobile={i.get('mobileDisplay')}")
    check(f'{w} 图谱数据已加载',
          bool((i.get('rel') or {}).get('loaded')) and (i.get('rel') or {}).get('nodes', 0) > 0
          and (i.get('rel') or {}).get('links', 0) > 0, i.get('rel'))
    check(f'{w} 图谱无横向溢出', i.get('mOverflow', 99) <= 1, i.get('mOverflow'))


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
          not st.get('selected') and not st.get('edgeFocus') and st.get('shownNodes') == st.get('nodes'), st)

    # 缩放控件与自动巡航：按钮真实可点，镜头变化，用户接管后巡航停止。
    _click_visible(fr, '[data-rel-zoom="fit"]')
    page.wait_for_timeout(250)
    z0 = fr.evaluate("() => window.__KHUniverse.rel().zoom")
    fr.click('.view-focus .rel-tools [data-rel-zoom="in"]')
    page.wait_for_timeout(250)
    st = fr.evaluate("() => window.__KHUniverse.rel()")
    check('1440 放大按钮改变镜头', st.get('zoom', 0) > z0 + .04, st.get('zoom'))
    val = fr.evaluate("() => { const e = [...document.querySelectorAll('.view-focus .rel-tools [data-rel-zoom-val]')][0]; return e ? e.textContent : ''; }")
    check('1440 缩放百分比跟随镜头', val == str(round(st.get('zoom', 0) * 100)) + '%', val)
    fr.click('.view-focus .rel-tools [data-rel-zoom="fit"]')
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
    fr.click('.view-focus .rel-tools [data-rel-zoom="in"]')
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--shots', action='store_true', help='保存截图到 shots/ui-v2/graph-light/')
    args = ap.parse_args()
    if args.shots:
        os.makedirs(SHOT_DIR, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=_chromium(),
            args=['--no-sandbox', '--disable-dev-shm-usage'],
        )
        for w, h in SIZES:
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
                if w in (1440, 390) and r0 and r0.get('loaded') and r0.get('nodes', 0) > 0:
                    check(f'{w} 默认自动巡航', bool(r0.get('cruise')), r0.get('cruise'))
                if r0 and r0.get('loaded') and r0.get('nodes', 0) > 0:
                    _click_visible(fr, '[data-rel-cruise]')
                    pg.wait_for_timeout(250)
                    _click_visible(fr, '[data-rel-zoom="fit"]')
                    pg.wait_for_timeout(250)
                i = fr.evaluate(INNER)
                check(f'{w} 图谱处于嵌入模式', bool(i.get('embed')), i.get('vw'))
                if i.get('vw', 0) > 900:
                    check_desktop_theme(w, i)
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
        check_desktop_lod(browser)
        check_reduced_motion_os(browser)
        browser.close()

    print(f'== NEBULA: {"OK" if not FAILS else "FAIL: " + str(len(FAILS))} ==')
    return 0 if not FAILS else 1


if __name__ == '__main__':
    sys.exit(main())
