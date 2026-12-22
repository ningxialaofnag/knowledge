#!/usr/bin/env python3
"""手机图谱触控检查：单指平移、双指捏合缩放、默认巡航、触摸接管与关系联动。

只读打开嵌入式关系图（`?embed=1&still=1` 跳过自动巡航），通过 CDP 真触摸输入验证：
  - 单指在空白画布拖动会移动镜头，不误选节点；
  - 双指捏合会放大并能还原，不误选节点；
  - 正常打开（不带 still=1）时默认自动巡航，单指触摸会接管并停止巡航；
  - 点手机标签进入节点直接关系，方向分组可见，返回全图恢复标签；
  - 页面无 JS 控制台错误。

用法：
    ./venv/bin/python tools/ui/graph_touch_check.py
"""
from __future__ import annotations

import argparse
import os
import sys
from typing import Any

from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765')
FAILS: list[str] = []


def check(name: str, ok: bool, detail: Any = '') -> None:
    print(('  ok   ' if ok else '  FAIL ') + name + ('' if ok else '  ' + str(detail)))
    if not ok:
        FAILS.append(name)


def _chromium() -> str:
    cands = [
        os.environ.get('KB_CHROMIUM'),
        '/usr/bin/chromium',
        '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    ]
    return next((c for c in cands if c and os.path.exists(c)), '/usr/bin/chromium')


def _find_empty(p: Any, rect: dict[str, float]) -> tuple[float, float] | None:
    """在画布内找一个当前真的落在 #m-space 上的点，避开文字按钮。"""
    for fy in (0.78, 0.68, 0.9, 0.58, 0.48):
        for fx in (0.35, 0.25, 0.5, 0.15, 0.65):
            x = rect['x'] + rect['width'] * fx
            y = rect['y'] + rect['height'] * fy
            hit = p.evaluate("([x, y]) => (document.elementFromPoint(x, y) || {}).id || ''", [x, y])
            if hit == 'm-space':
                return x, y
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default=BASE)
    args = ap.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=_chromium(),
            headless=True,
            args=['--no-sandbox', '--disable-dev-shm-usage'],
        )
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, has_touch=True, is_mobile=True)
        page = ctx.new_page()
        errs: list[str] = []
        page.on('console', lambda m: errs.append(m.text[:180]) if m.type == 'error' else None)
        page.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:180]))
        page.goto(f'{args.base}/nebula/universe/?embed=1&still=1', wait_until='domcontentloaded', timeout=90000)
        page.wait_for_function(
            "() => window.__KHUniverse && window.__KHUniverse.rel && window.__KHUniverse.rel().loaded",
            timeout=30000,
        )
        page.wait_for_timeout(700)
        check('触控测试页已加载且未自动巡航', not page.evaluate("() => window.__KHUniverse.rel().cruise"))
        p = page
        fit = lambda: p.evaluate("""() => { const b = [...document.querySelectorAll('[data-rel-zoom="fit"]')].find(x => x.offsetParent); if (b) b.click(); }""")
        fit()
        p.wait_for_timeout(250)
        cdp = ctx.new_cdp_session(page)
        cdp.send('Emulation.setTouchEmulationEnabled', {'enabled': True, 'maxTouchPoints': 5})

        rect = page.locator('#m-space').bounding_box()
        pt = _find_empty(page, rect)
        check('找到空白画布落点', pt is not None, rect)
        if not pt:
            browser.close()
            print('== TOUCH: FAIL ==')
            return 1
        x, y = pt

        # 单指平移
        c0 = page.evaluate("() => window.__KHUniverse.rel().cam")
        cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': x, 'y': y, 'id': 1}]})
        for i in range(1, 5):
            cdp.send('Input.dispatchTouchEvent', {
                'type': 'touchMove', 'touchPoints': [{'x': x + i * 15, 'y': y - i * 4, 'id': 1}],
            })
            page.wait_for_timeout(55)
        cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
        page.wait_for_timeout(300)
        c1 = page.evaluate("() => window.__KHUniverse.rel().cam")
        check('单指拖动会平移镜头', bool(c1) and bool(c0) and (abs(c1['cx'] - c0['cx']) + abs(c1['cy'] - c0['cy'])) > .5,
              f'{c0} -> {c1}')
        check('单指拖动不误选节点', page.evaluate("() => window.__KHUniverse.rel().selected") is None)

        # 双指捏合：围绕一个空白中心找两个空白点，避免落在标签上。
        fit()
        page.wait_for_timeout(250)
        rect = page.locator('#m-space').bounding_box()
        center = None
        for fy in (0.78, 0.68, 0.9, 0.58, 0.88):
            for fx in (0.35, 0.25, 0.5, 0.15, 0.65):
                cx = rect['x'] + rect['width'] * fx
                cy = rect['y'] + rect['height'] * fy
                left = page.evaluate("([x, y]) => (document.elementFromPoint(x, y) || {}).id || ''", [cx - 30, cy])
                right = page.evaluate("([x, y]) => (document.elementFromPoint(x, y) || {}).id || ''", [cx + 30, cy])
                if left == 'm-space' and right == 'm-space':
                    center = (cx, cy)
                    break
            if center:
                break
        check('找到双指捏合空白中心', center is not None, rect)
        if not center:
            browser.close()
            print('== TOUCH: FAIL ==')
            return 1
        cx, cy = center
        z0 = page.evaluate("() => window.__KHUniverse.rel().zoom")
        cdp.send('Input.dispatchTouchEvent', {
            'type': 'touchStart',
            'touchPoints': [{'x': cx - 30, 'y': cy, 'id': 2}, {'x': cx + 30, 'y': cy, 'id': 3}],
        })
        for i in range(1, 6):
            cdp.send('Input.dispatchTouchEvent', {
                'type': 'touchMove',
                'touchPoints': [{'x': cx - 30 - i * 8, 'y': cy, 'id': 2}, {'x': cx + 30 + i * 8, 'y': cy, 'id': 3}],
            })
            page.wait_for_timeout(55)
        cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
        page.wait_for_timeout(300)
        z1 = page.evaluate("() => window.__KHUniverse.rel().zoom")
        check('双指捏合会放大镜头', z1 > z0 + .2, f'{z0} -> {z1}')
        check('双指捏合不误选节点', page.evaluate("() => window.__KHUniverse.rel().selected") is None)

        # 正常打开（不带 still=1）：验证默认自动巡航，以及单指触摸会接管。
        p2 = ctx.new_page()
        p2.on('console', lambda m: errs.append(m.text[:180]) if m.type == 'error' else None)
        p2.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:180]))
        p2.goto(f'{args.base}/nebula/universe/?embed=1', wait_until='domcontentloaded', timeout=90000)
        p2.wait_for_function(
            "() => window.__KHUniverse && window.__KHUniverse.rel && window.__KHUniverse.rel().loaded",
            timeout=30000,
        )
        p2.wait_for_timeout(900)
        started = bool(p2.evaluate("() => window.__KHUniverse.rel().cruise"))
        check('手机图谱默认自动巡航', started)
        rect2 = p2.locator('#m-space').bounding_box()
        pt2 = _find_empty(p2, rect2)
        if started and pt2:
            cdp2 = ctx.new_cdp_session(p2)
            cdp2.send('Emulation.setTouchEmulationEnabled', {'enabled': True, 'maxTouchPoints': 5})
            x2, y2 = pt2
            cdp2.send('Input.dispatchTouchEvent', {
                'type': 'touchStart', 'touchPoints': [{'x': x2, 'y': y2, 'id': 1}],
            })
            for i in range(1, 5):
                cdp2.send('Input.dispatchTouchEvent', {
                    'type': 'touchMove',
                    'touchPoints': [{'x': x2 + i * 15, 'y': y2 - i * 4, 'id': 1}],
                })
                p2.wait_for_timeout(55)
            cdp2.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
            p2.wait_for_timeout(350)
            check('单指触摸接管并停止巡航',
                  not p2.evaluate("() => window.__KHUniverse.rel().cruise"))
        else:
            check('单指触摸接管并停止巡航', False,
                  f"started={started} point={pt2} rect={rect2}")

        # 总览 / 文档同样是手机端可缩放、可巡航的图，不只是关系图。
        p2.evaluate("""() => {
          const b = document.querySelector('.m-tabs [data-mview="overview"]');
          if (b) b.click();
        }""")
        p2.wait_for_timeout(900)
        st = p2.evaluate("""() => {
          const u = window.__KHUniverse, s = u.star();
          const tools = document.querySelector('.m-graph-tools');
          return {view: u.view(), star: s,
            tools: !!(tools && tools.getClientRects().length && getComputedStyle(tools).display !== 'none'),
            buttons: tools ? tools.querySelectorAll('button').length : 0};
        }""")
        check('手机总览默认自动巡航', st.get('view') == 'overview'
              and bool((st.get('star') or {}).get('cruise')), st)
        check('手机总览显示缩放/巡航控件', st.get('tools') and st.get('buttons', 0) >= 4, st)
        rect3 = p2.locator('#m-space').bounding_box()
        pt3 = _find_empty(p2, rect3)
        if st.get('view') == 'overview' and pt3:
            cdp3 = ctx.new_cdp_session(p2)
            cdp3.send('Emulation.setTouchEmulationEnabled', {'enabled': True, 'maxTouchPoints': 5})
            x3, y3 = pt3
            c0 = p2.evaluate("() => window.__KHUniverse.star().cam.mobile")
            cdp3.send('Input.dispatchTouchEvent', {
                'type': 'touchStart', 'touchPoints': [{'x': x3, 'y': y3, 'id': 1}],
            })
            for i in range(1, 5):
                cdp3.send('Input.dispatchTouchEvent', {
                    'type': 'touchMove',
                    'touchPoints': [{'x': x3 + i * 15, 'y': y3 - i * 4, 'id': 1}],
                })
                p2.wait_for_timeout(55)
            cdp3.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
            p2.wait_for_timeout(350)
            c1 = p2.evaluate("() => window.__KHUniverse.star().cam.mobile")
            check('手机总览单指拖动平移镜头',
                  bool(c0) and bool(c1) and (abs(c1['cx'] - c0['cx']) + abs(c1['cy'] - c0['cy'])) > .5,
                  f'{c0} -> {c1}')
            check('手机总览触摸接管并停止巡航',
                  not p2.evaluate("() => window.__KHUniverse.star().cruise"))
        else:
            check('手机总览单指拖动平移镜头', False, f"point={pt3} rect={rect3}")
            check('手机总览触摸接管并停止巡航', False, f"point={pt3}")
        z0 = p2.evaluate("() => window.__KHUniverse.star().zoom")
        p2.evaluate("""() => {
          const b = document.querySelector('.m-graph-tools [data-rel-zoom="in"]');
          if (b) b.click();
        }""")
        p2.wait_for_timeout(300)
        z1 = p2.evaluate("() => window.__KHUniverse.star().zoom")
        check('手机总览放大按钮生效', bool(z1) and z1 > z0 + .05, f'{z0} -> {z1}')
        p2.evaluate("""() => {
          const b = document.querySelector('.m-tabs [data-mview="library"]');
          if (b) b.click();
        }""")
        p2.wait_for_timeout(900)
        st = p2.evaluate("() => ({view: window.__KHUniverse.view(), star: window.__KHUniverse.star()})")
        check('手机文档默认自动巡航', st.get('view') == 'library'
              and bool((st.get('star') or {}).get('cruise')), st)
        check('手机文档有缩放/巡航控件',
              p2.evaluate("() => document.querySelector('.m-graph-tools').getClientRects().length > 0"))

        # 手机关系联动：点节点标签进入方向分组，再回到全图。
        p3 = ctx.new_page()
        p3.on('console', lambda m: errs.append(m.text[:180]) if m.type == 'error' else None)
        p3.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:180]))
        p3.goto(f'{args.base}/nebula/universe/?embed=1&still=1', wait_until='domcontentloaded', timeout=90000)
        p3.wait_for_function(
            "() => window.__KHUniverse && window.__KHUniverse.rel && window.__KHUniverse.rel().loaded",
            timeout=30000,
        )
        p3.wait_for_timeout(800)
        clicked = p3.evaluate("""() => {
          const b = [...document.querySelectorAll('.m-gtag-rel')]
            .find(x => x.offsetParent !== null && x.getAttribute('data-rel-node'));
          if (!b) return null;
          const id = b.getAttribute('data-rel-node');
          b.click();
          return id;
        }""")
        p3.wait_for_timeout(800)
        selected = p3.evaluate("() => window.__KHUniverse.rel().selected")
        check('手机点节点标签进入直接关系',
              bool(clicked) and selected == clicked, f'clicked={clicked} selected={selected}')
        card = p3.evaluate("() => (document.querySelector('.m-rel-card') || {}).innerText || ''")
        check('手机关系按方向分组显示',
              all(x in card for x in ('它指向', '指向它', '双向')), card[:160])
        back = p3.evaluate("""() => {
          const b = [...document.querySelectorAll('[data-rel-reset]')].find(x => x.offsetParent !== null);
          if (!b) return false;
          b.click();
          return true;
        }""")
        p3.wait_for_timeout(800)
        selected2 = p3.evaluate("() => window.__KHUniverse.rel().selected")
        labels2 = p3.evaluate(
            "() => [...document.querySelectorAll('.m-gtag-rel')].filter(e => e.offsetParent !== null).length")
        check('手机返回全图恢复标签',
              bool(back) and selected2 is None and labels2 > 0,
              f'back={back} selected={selected2} labels={labels2}')
        check('手机触控无控制台错误', not errs, '；'.join(errs[:3]))
        browser.close()
    print('== TOUCH: OK ==' if not FAILS else f'== TOUCH: FAIL: {len(FAILS)} ==')
    return 0 if not FAILS else 1


if __name__ == '__main__':
    sys.exit(main())
