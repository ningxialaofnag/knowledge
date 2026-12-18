#!/usr/bin/env python3
"""P4-T7 知识图谱外壳巡检。

主站的「知识图谱」现在是统一外壳里的 iframe（/nebula/universe/?embed=1）。
这个脚本只查外壳：
  - 顶栏下方到视口底部正好被 iframe 占满，宽屏 / 图标栏 / 手机 / 横屏都一致；
  - 外壳仍是浅色（侧栏、顶栏），图谱内部仍是深色，且处于 embed 模式；
  - 图谱内部的桌面关系面板与手机星图都在 iframe 内完整可见，不被裁切；
  - 从主站菜单点击「知识图谱」只切站内视图，不整页跳走。

图谱内部业务逻辑不在本脚本重做；它只校验 P4-T7 要求的 iframe 高度、暗色与多端。

用法:
    ./venv/bin/python tools/ui/nebula_check.py
    ./venv/bin/python tools/ui/nebula_check.py --shots
前置: 服务在 127.0.0.1:8765 上跑着；改完先提交再 ./restart_app.sh。
"""
from __future__ import annotations

import argparse
import os
import sys
from typing import Any

from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765')
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SHOT_DIR = os.path.join(ROOT, 'shots', 'ui-v2', 'p4-t7')

# 覆盖主站的全部分支：宽屏、图标栏、手机、极窄、竖屏平板、横屏手机、矮桌面。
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
  const c = document.querySelector('#contentArea');
  const s = document.querySelector('.side');
  const top = document.querySelector('.topbar');
  if (!f || !c || !s || !top) return {missing: true};
  const fr = f.getBoundingClientRect();
  const tr = top.getBoundingClientRect();
  const active = document.querySelector('.view.active');
  const nav = document.querySelector('.side .nav-item.active');
  return {
    view: active ? active.id : '',
    nav: nav ? nav.getAttribute('aria-label') : '',
    title: (document.querySelector('#pageTitle') || {}).textContent || '',
    sub: (document.querySelector('#pageSub') || {}).textContent || '',
    graphPage: document.body.classList.contains('graph-page'),
    vw: innerWidth, vh: innerHeight,
    topTop: Math.round(tr.top), topH: Math.round(tr.height),
    frameTop: Math.round(fr.top), frameBottom: Math.round(fr.bottom),
    frameW: Math.round(fr.width), frameH: Math.round(fr.height),
    contentW: Math.round(c.clientWidth),
    contentDisplay: getComputedStyle(c).display,
    contentPad: getComputedStyle(c).padding,
    contentBg: getComputedStyle(c).backgroundColor,
    sideBg: getComputedStyle(s).backgroundColor,
    sideOpen: s.classList.contains('open'),
    menuBtn: getComputedStyle(document.querySelector('#navBurger')).display,
    src: f.getAttribute('src') || '',
    nb: f.getAttribute('data-nb') || '',
    display: getComputedStyle(f).display,
    overflow: document.documentElement.scrollWidth - innerWidth,
    docH: document.documentElement.scrollHeight,
  };
}"""


INNER = r"""() => {
  const de = document.documentElement;
  const body = document.body;
  const pick = (sel) => {
    const e = document.querySelector(sel);
    if (!e) return null;
    const r = e.getBoundingClientRect();
    const cs = getComputedStyle(e);
    return {
      left: Math.round(r.left), right: Math.round(r.right),
      top: Math.round(r.top), bottom: Math.round(r.bottom),
      w: Math.round(r.width), h: Math.round(r.height),
      display: cs.display, visibility: cs.visibility, opacity: cs.opacity,
      bg: cs.backgroundColor,
    };
  };
  const stage = pick('#stage');
  const mobile = pick('#mobile-universe');
  return {
    url: location.href,
    embed: de.classList.contains('embed'),
    vw: innerWidth, vh: innerHeight,
    bodyBg: getComputedStyle(body).backgroundColor,
    htmlBg: getComputedStyle(de).backgroundColor,
    stage, mobile,
    rel: pick('#rel-panel'),
    relHead: pick('.rel-head'),
    primaryNav: pick('.primary-nav'),
    controls: pick('.controls'),
    mobileGraph: pick('#m-graph'),
    mobileTabs: [...document.querySelectorAll('#m-tabs button')].map(b => (b.textContent || '').trim()),
    mOverflow: de.scrollWidth - innerWidth,
  };
}"""


PANEL = r"""() => {
  const e = document.querySelector('#insight-panel');
  if (!e) return {missing: true};
  const r = e.getBoundingClientRect();
  const cs = getComputedStyle(e);
  return {
    open: document.body.classList.contains('is-panel-open'),
    left: Math.round(r.left), right: Math.round(r.right),
    top: Math.round(r.top), bottom: Math.round(r.bottom),
    w: Math.round(r.width), h: Math.round(r.height),
    visibility: cs.visibility, opacity: cs.opacity,
    vw: innerWidth,
  };
}"""


def frame_of(page: Any):
    for _ in range(24):
        fr = page.frame(url=lambda u: '/nebula/universe' in u and 'embed=1' in u)
        if fr:
            return fr
        page.wait_for_timeout(250)
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--shots', action='store_true', help='保存截图到 shots/ui-v2/p4-t7/')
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
            check(f'{w} 「知识图谱」视图激活', s.get('view') == 'v-nebula', s.get('view'))
            check(f'{w} 侧栏高亮「知识图谱」', s.get('nav') == '知识图谱', s.get('nav'))
            check(f'{w} 顶栏标题「知识图谱」', s.get('title') == '知识图谱', s.get('title'))
            check(f'{w} 外壳保持浅色',
                  s.get('sideBg') == 'rgb(251, 250, 247)' and s.get('graphPage'), s.get('sideBg'))
            check(f'{w} 内容区保持深色',
                  s.get('contentBg') == 'rgb(5, 4, 3)' and s.get('contentPad') == '0px',
                  f'{s.get("contentBg")} {s.get("contentPad")}')
            check(f'{w} iframe 显示', s.get('display') == 'block', s.get('display'))
            check(f'{w} iframe 接在顶栏下方',
                  abs(s.get('frameTop', -999) - (s.get('topTop', 0) + s.get('topH', 0))) <= 1,
                  f'top={s.get("topTop")}+{s.get("topH")} frame={s.get("frameTop")}')
            check(f'{w} iframe 底边贴视口底部',
                  abs(s.get('frameBottom', -999) - s.get('vh', 0)) <= 1,
                  f'frameBottom={s.get("frameBottom")} vh={s.get("vh")}')
            check(f'{w} iframe 占满内容区宽度',
                  abs(s.get('frameW', -999) - s.get('contentW', 0)) <= 1,
                  f'frameW={s.get("frameW")} contentW={s.get("contentW")}')
            check(f'{w} iframe 是星图嵌入页',
                  'nebula/universe/' in s.get('src', '') and 'embed=1' in s.get('src', '')
                  and s.get('nb') == 'graph', s.get('src'))
            check(f'{w} 外壳无横向溢出', s.get('overflow', 99) <= 1, s.get('overflow'))
            check(f'{w} 主站无控制台报错', not errs, '；'.join(errs[:3]))

            fr = frame_of(pg)
            check(f'{w} 图谱 iframe 已加载', bool(fr))
            if fr:
                i = fr.evaluate(INNER)
                check(f'{w} 图谱处于嵌入模式', bool(i.get('embed')), i.get('url'))
                check(f'{w} 图谱内部保持深色背景',
                      i.get('bodyBg') == 'rgb(0, 0, 0)' and i.get('htmlBg') == 'rgb(0, 0, 0)',
                      f'{i.get("bodyBg")} {i.get("htmlBg")}')
                if w > 900:
                    st, rel, head, nav = i.get('stage'), i.get('rel'), i.get('relHead'), i.get('primaryNav')
                    check(f'{w} 桌面星图舞台可见', bool(st) and st['display'] != 'none', st)
                    check(f'{w} 桌面关系面板完整落在 iframe 内',
                          bool(rel) and rel['display'] != 'none' and rel['left'] >= -1
                          and rel['right'] <= i['vw'] + 1 and rel['w'] >= 80, rel)
                    check(f'{w} 桌面说明与视图切换可见',
                          bool(head) and head['display'] != 'none' and head['right'] <= i['vw'] + 1
                          and bool(nav) and nav['display'] != 'none'
                          and nav['left'] >= -1 and nav['right'] <= i['vw'] + 1,
                          f'head={head} nav={nav}')
                    if h >= 600:
                        fr.click('#panel-toggle')
                        pg.wait_for_timeout(700)
                        pn = fr.evaluate(PANEL)
                        check(f'{w} 观测侧栏可打开并完整落在 iframe 内',
                              pn.get('open') and pn.get('visibility') == 'visible'
                              and pn.get('left', -1) >= -1 and pn.get('right', 9999) <= i['vw'] + 1,
                              pn)
                        fr.click('#panel-close')
                        pg.wait_for_timeout(700)
                        pn2 = fr.evaluate(PANEL)
                        check(f'{w} 观测侧栏可收起',
                              not pn2.get('open') and pn2.get('visibility') == 'hidden', pn2)
                else:
                    check(f'{w} 手机星图与视图切换可见',
                          ((i.get('mobile') or {}).get('display') != 'none'
                           and (i.get('stage') or {}).get('display') == 'none'
                           and (i.get('mobileGraph') or {}).get('w', 0) > 0
                           and len(i.get('mobileTabs') or []) == 4
                           and {'总览', '图谱', '文档', '对话'} <= set(i.get('mobileTabs') or [])),
                          {'mobile': i.get('mobile'), 'stage': i.get('stage'),
                           'graph': i.get('mobileGraph'), 'tabs': i.get('mobileTabs')})
                    check(f'{w} 手机星图无横向溢出', i.get('mOverflow', 99) <= 1, i.get('mOverflow'))

                if args.shots:
                    pg.screenshot(path=os.path.join(SHOT_DIR, f'final-{w}x{h}.png'),
                                  full_page=False)

            # 桌面：从主站菜单切换进来，只换视图，不整页跳到 /nebula
            if w == 1440:
                pg.goto(f'{BASE}/?page=dash', wait_until='domcontentloaded', timeout=90000)
                pg.wait_for_timeout(2200)
                pg.click('.side .nav-item[data-page="nebula"]')
                pg.wait_for_timeout(3600)
                m = pg.evaluate(SHELL)
                check(f'{w} 桌面点击菜单进入图谱仍在主站',
                      m.get('view') == 'v-nebula' and m.get('nav') == '知识图谱'
                      and '/nebula' not in pg.url,
                      f'view={m.get("view")} nav={m.get("nav")} url={pg.url}')
                check(f'{w} 菜单进入后 iframe 仍贴底',
                      abs(m.get('frameBottom', -999) - m.get('vh', 0)) <= 1,
                      f'frameBottom={m.get("frameBottom")} vh={m.get("vh")}')

            # 手机：菜单仍留在主站，不整页跳走
            if w <= 900:
                pg.goto(f'{BASE}/?page=dash', wait_until='domcontentloaded', timeout=90000)
                pg.wait_for_timeout(2200)
                pg.click('#navBurger')
                pg.wait_for_timeout(400)
                pg.click('.side .nav-item[data-page="nebula"]')
                pg.wait_for_timeout(3600)
                m = pg.evaluate(SHELL)
                check(f'{w} 手机点击菜单进入图谱仍在主站',
                      m.get('view') == 'v-nebula' and m.get('nav') == '知识图谱'
                      and not m.get('sideOpen') and '/nebula' not in pg.url,
                      f'view={m.get("view")} nav={m.get("nav")} sideOpen={m.get("sideOpen")} url={pg.url}')
                check(f'{w} 菜单进入后 iframe 仍贴底',
                      abs(m.get('frameBottom', -999) - m.get('vh', 0)) <= 1,
                      f'frameBottom={m.get("frameBottom")} vh={m.get("vh")}')

            ctx.close()

        browser.close()

    print(f'== NEBULA: {"OK" if not FAILS else "FAIL: " + str(len(FAILS))} ==')
    return 0 if not FAILS else 1


if __name__ == '__main__':
    sys.exit(main())
