#!/usr/bin/env python3
"""P5 可访问性巡检：焦点、键盘路径、触控 44px、可读名称与弹层语义。

覆盖主站 9 个视图、智能写作 iframe、外部采集库 iframe、390 / 320 手机档
与 1440 桌面档；知识图谱 iframe 内部保持原样，不在本脚本范围。

用法:
    ./venv/bin/python tools/ui/a11y_check.py
前置: 服务在 127.0.0.1:8765 上跑着；改完先提交再 ./restart_app.sh。
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any

from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765')
PAGES = ['dash', 'agent', 'search', 'docs', 'wiki', 'conv', 'eval', 'settings', 'extlib']
FAILS: list[str] = []
TOTAL = 0

# 设计文档的弱文字是 #7F868D；焦点用更深的同色系 #8F6D33，对暖纸底 4.19:1。
FOCUS_RGB = (143, 109, 51)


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


def _lum(rgb: tuple[int, int, int]) -> float:
    vals = []
    for c in rgb:
        x = c / 255
        vals.append(x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4)
    return .2126 * vals[0] + .7152 * vals[1] + .0722 * vals[2]


def _contrast(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + .05) / (min(la, lb) + .05)


def _rgb(value: str) -> tuple[int, int, int] | None:
    m = re.match(r'rgba?\((\d+),\s*(\d+),\s*(\d+)', value or '')
    return tuple(int(x) for x in m.groups()) if m else None  # type: ignore[return-value]


TOUCH = r"""() => {
  const out = [];
  const sels = 'button,[role="button"],summary,input,select,textarea,a.btn,.mini,.sess,'
    + '.foot-link,.top-link,.nav-sub-item,.conv-day,.set-mnav-item,.conv-tab,.side .nav-item,.kb-upd';
  for (const e of document.querySelectorAll(sels)) {
    const r = e.getBoundingClientRect();
    const cs = getComputedStyle(e);
    if (r.width <= 0 || r.height <= 0) continue;
    if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) continue;
    if (e.matches('input[type=hidden],input[type=file],input[type=checkbox],input[type=radio]')) continue;
    if (r.width >= 43.5 && r.height >= 43.5) continue;
    out.push({
      tag: e.tagName.toLowerCase(), id: e.id || '',
      cls: String(e.className || '').slice(0, 50),
      w: Math.round(r.width), h: Math.round(r.height),
      label: (e.getAttribute('aria-label') || e.title || e.textContent || '')
        .trim().replace(/\s+/g, ' ').slice(0, 30),
    });
  }
  return out.slice(0, 20);
}"""


NAMES = r"""() => {
  const out = [];
  const vis = (e) => {
    const r = e.getBoundingClientRect();
    const cs = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && cs.display !== 'none'
      && cs.visibility !== 'hidden' && Number(cs.opacity) !== 0;
  };
  for (const e of document.querySelectorAll('button,a[href],[role="button"],input,select,textarea')) {
    if (!vis(e)) continue;
    if (e.matches('input[type=hidden],input[type=file]')) continue;
    const name = (e.getAttribute('aria-label') || e.getAttribute('aria-labelledby')
      || e.getAttribute('title') || e.textContent || e.getAttribute('placeholder') || '')
      .trim().replace(/\s+/g, ' ');
    if (!name) {
      out.push({
        tag: e.tagName.toLowerCase(), id: e.id || '',
        cls: String(e.className || '').slice(0, 50),
        html: e.outerHTML.slice(0, 100),
      });
    }
  }
  return out.slice(0, 20);
}"""


FOCUS = r"""() => {
  const e = document.activeElement;
  if (!e) return null;
  const cs = getComputedStyle(e);
  const r = e.getBoundingClientRect();
  return {
    tag: e.tagName.toLowerCase(), id: e.id || '',
    cls: String(e.className || '').slice(0, 60),
    name: (e.getAttribute('aria-label') || e.title || e.textContent || '')
      .trim().replace(/\s+/g, ' ').slice(0, 30),
    page: e.getAttribute('data-page') || '',
    outlineStyle: cs.outlineStyle, outlineColor: cs.outlineColor,
    outlineWidth: cs.outlineWidth, outlineOffset: cs.outlineOffset,
    w: Math.round(r.width), h: Math.round(r.height),
  };
}"""


def frame_of(page: Any, token: str):
    for _ in range(24):
        fr = page.frame(url=lambda u: token in u)
        if fr:
            return fr
        page.wait_for_timeout(250)
    return None


def check_touch(label: str, items: list[dict[str, Any]]) -> None:
    check(f'{label} 控件触控 ≥44px', not items, items[:3])


def check_names(label: str, items: list[dict[str, Any]]) -> None:
    check(f'{label} 控件有可读名称', not items, items[:3])


def check_focus(label: str, info: dict[str, Any] | None) -> None:
    check(f'{label} 有焦点', bool(info), info)
    if not info:
        return
    check(f'{label} 焦点描边可见',
          info['outlineStyle'] == 'solid' and float(info['outlineWidth'].rstrip('px') or 0) >= 2
          and _rgb(info['outlineColor']) == FOCUS_RGB,
          f"{info['outlineStyle']} {info['outlineWidth']} {info['outlineColor']}")
    rgb = _rgb(info['outlineColor'])
    check(f'{label} 焦点与暖纸底对比 ≥3:1',
          bool(rgb) and _contrast(rgb, (243, 240, 233)) >= 3.0,
          f'{rgb} {_contrast(rgb, (243, 240, 233)):.2f}' if rgb else info['outlineColor'])


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=_chromium(),
            args=['--no-sandbox', '--disable-dev-shm-usage'],
        )

        # ---------- 390 / 320 手机：所有主站页面 + iframe 内的 44px 与名称 ----------
        for w, h in [(390, 844), (320, 568)]:
            print(f'== {w}x{h} ==')
            ctx = browser.new_context(viewport={'width': w, 'height': h})
            pg = ctx.new_page()
            errs: list[str] = []
            pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
            pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
            for name in PAGES:
                errs.clear()
                pg.goto(f'{BASE}/?page={name}', wait_until='domcontentloaded', timeout=90000)
                pg.wait_for_timeout(2600)
                check(f'{w} {name} 主站无控制台报错', not errs, '；'.join(errs[:2]))
                check(f'{w} {name} 主站无横向溢出',
                      pg.evaluate('document.documentElement.scrollWidth - innerWidth') <= 1)
                check_touch(f'{w} {name} 主站', pg.evaluate(TOUCH))
                check_names(f'{w} {name} 主站', pg.evaluate(NAMES))
                if name in ('agent', 'extlib'):
                    token = '/agent' if name == 'agent' else '/extlib'
                    fr = frame_of(pg, token)
                    check(f'{w} {name} iframe 已加载', bool(fr))
                    if fr:
                        check(f'{w} {name} iframe 加载了无障碍层',
                              fr.evaluate("() => [...document.styleSheets].some("
                                          "s => (s.href || '').includes('a11y.css'))"))
                        check(f'{w} {name} iframe 无横向溢出',
                              fr.evaluate('document.documentElement.scrollWidth - innerWidth') <= 1)
                        check_touch(f'{w} {name} iframe', fr.evaluate(TOUCH))
                        check_names(f'{w} {name} iframe', fr.evaluate(NAMES))
            ctx.close()

        # ---------- 390：关闭的抽屉不进入 Tab；可键盘开合且焦点回到触发器 ----------
        print('== 390 键盘路径 ==')
        ctx = browser.new_context(viewport={'width': 390, 'height': 844})
        pg = ctx.new_page()
        pg.goto(f'{BASE}/?page=dash', wait_until='domcontentloaded', timeout=90000)
        pg.wait_for_timeout(2400)
        pg.keyboard.press('Tab')
        pg.wait_for_timeout(80)
        f0 = pg.evaluate(FOCUS)
        check('抽屉关闭时首个 Tab 不进隐藏侧栏',
              f0 and f0['id'] == 'navBurger' and not pg.evaluate(
                  "() => document.activeElement.closest('.side') !== null"), f0)
        check_focus('顶栏菜单按钮', f0)
        pg.keyboard.press('Enter')
        pg.wait_for_timeout(220)
        opened = pg.evaluate("() => ({open: document.querySelector('.side').classList.contains('open'),"
                             " active: document.activeElement.getAttribute('data-page') || '',"
                             " vis: getComputedStyle(document.querySelector('.side')).visibility})")
        check('菜单用键盘打开并把焦点放进第一个入口',
              opened['open'] and opened['active'] == 'agent' and opened['vis'] == 'visible', opened)
        check_touch('打开的主站抽屉', pg.evaluate(TOUCH))
        pg.keyboard.press('Escape')
        pg.wait_for_timeout(300)
        closed = pg.evaluate("() => ({open: document.querySelector('.side').classList.contains('open'),"
                            " active: document.activeElement.id,"
                            " vis: getComputedStyle(document.querySelector('.side')).visibility})")
        check('Esc 收起抽屉并把焦点还给菜单按钮',
              not closed['open'] and closed['active'] == 'navBurger' and closed['vis'] == 'hidden', closed)

        # 弹窗：语义、焦点、关闭路径、焦点归还
        modal = pg.evaluate("""() => {
          const n = document.querySelector('#navBurger');
          n.focus();
          openModal('P5 可访问性检查', '<p>弹窗检查</p>', []);
          return {prev: n.id};
        }""")
        pg.wait_for_timeout(180)
        m = pg.evaluate("""() => {
          const mask = document.querySelector('#modalMask');
          return {
            show: mask.classList.contains('show'),
            role: mask.getAttribute('role'), modal: mask.getAttribute('aria-modal'),
            labelledby: mask.getAttribute('aria-labelledby'),
            activeInModal: !!document.activeElement.closest('#modalMask'),
            closeName: document.querySelector('#modalMask .modal-hd button')?.getAttribute('aria-label') || '',
          };
        }""")
        check('主站弹窗有对话框语义',
              m['show'] and m['role'] == 'dialog' and m['modal'] == 'true'
              and m['labelledby'] == 'modalTitle' and m['closeName'] == '关闭弹窗', m)
        check('主站弹窗打开后焦点进入弹窗', m['activeInModal'], m)
        pg.keyboard.press('Escape')
        pg.wait_for_timeout(180)
        back = pg.evaluate("() => ({show: document.querySelector('#modalMask').classList.contains('show'),"
                           " id: document.activeElement.id || ''})")
        check('Esc 关闭弹窗并把焦点还给触发入口',
              not back['show'] and back['id'] == modal['prev'], back)

        # 快速跳转：Ctrl+K 打开、焦点在输入框、Esc 归还
        pg.evaluate("() => document.querySelector('#navBurger').focus()")
        pg.keyboard.press('Control+k')
        pg.wait_for_timeout(220)
        cm = pg.evaluate("""() => {
          const mask = document.querySelector('#cmdkMask');
          const i = document.activeElement;
          return {show: mask.classList.contains('show'), id: i.id, role: mask.getAttribute('role'),
                  modal: mask.getAttribute('aria-modal'), label: mask.getAttribute('aria-label')};
        }""")
        check('Ctrl+K 打开快速跳转，焦点在输入框',
              cm['show'] and cm['id'] == 'cmdkInput' and cm['role'] == 'dialog'
              and cm['modal'] == 'true' and cm['label'] == '快速跳转', cm)
        pg.keyboard.press('Escape')
        pg.wait_for_timeout(160)
        cmb = pg.evaluate("() => ({show: document.querySelector('#cmdkMask').classList.contains('show'),"
                          " id: document.activeElement.id || ''})")
        check('Esc 关闭快速跳转并归还焦点',
              not cmb['show'] and cmb['id'] == 'navBurger', cmb)
        ctx.close()

        # ---------- 1440：Tab 首焦点与快速跳转/弹层键盘路径 ----------
        print('== 1440 键盘路径 ==')
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        pg = ctx.new_page()
        pg.goto(f'{BASE}/?page=dash', wait_until='domcontentloaded', timeout=90000)
        pg.wait_for_timeout(2400)
        pg.keyboard.press('Tab')
        pg.wait_for_timeout(80)
        f1 = pg.evaluate(FOCUS)
        check('桌面首个 Tab 落在主入口菜单', f1 and f1['page'] == 'agent', f1)
        check_focus('主入口菜单', f1)
        ctx.close()

        # ---------- 390 智能写作侧栏与素材抽屉 ----------
        print('== 390 智能写作 ==')
        ctx = browser.new_context(viewport={'width': 390, 'height': 844})
        pg = ctx.new_page()
        pg.goto(f'{BASE}/?page=agent', wait_until='domcontentloaded', timeout=90000)
        pg.wait_for_timeout(3200)
        fr = frame_of(pg, '/agent?embed=1')
        check('390 智能写作 iframe 已加载', bool(fr))
        if fr:
            check('390 智能写作侧栏关闭时不可见',
                  fr.evaluate("() => getComputedStyle(document.querySelector('#side')).visibility") == 'hidden')
            fr.click('#menuBtn')
            pg.wait_for_timeout(240)
            opened = fr.evaluate("() => ({on: document.querySelector('#side').classList.contains('on'),"
                                 " active: document.activeElement.id,"
                                 " vis: getComputedStyle(document.querySelector('#side')).visibility})")
            check('智能写作侧栏打开后焦点进入新对话',
                  opened['on'] and opened['active'] == 'newBtn' and opened['vis'] == 'visible', opened)
            check_touch('智能写作打开的侧栏', fr.evaluate(TOUCH))
            pg.keyboard.press('Escape')
            pg.wait_for_timeout(260)
            closed = fr.evaluate("() => ({on: document.querySelector('#side').classList.contains('on'),"
                                 " active: document.activeElement.id,"
                                 " vis: getComputedStyle(document.querySelector('#side')).visibility})")
            check('智能写作 Esc 收起侧栏并归还焦点',
                  not closed['on'] and closed['active'] == 'menuBtn' and closed['vis'] == 'hidden', closed)

            fr.click('#matBtn')
            pg.wait_for_timeout(260)
            sheet = fr.evaluate("""() => {
              const p = document.querySelector('#matPanel');
              const a = document.activeElement;
              return {show: p.classList.contains('show'), role: p.getAttribute('role'),
                      modal: p.getAttribute('aria-modal'), label: p.getAttribute('aria-label'),
                      activeCls: a.className, inSheet: p.contains(a)};
            }""")
            check('智能写作素材抽屉有对话框语义并接纳焦点',
                  sheet['show'] and sheet['role'] == 'dialog' and sheet['modal'] == 'true'
                  and sheet['label'] == '素材' and sheet['inSheet'], sheet)
            pg.keyboard.press('Escape')
            pg.wait_for_timeout(260)
            sg = fr.evaluate("() => ({show: document.querySelector('#matPanel').classList.contains('show'),"
                             " active: document.activeElement.id})")
            check('Esc 关素材抽屉并把焦点还给素材按钮',
                  not sg['show'] and sg['active'] == 'matBtn', sg)
        ctx.close()

        browser.close()

    print(f'== A11Y: {"OK" if not FAILS else "FAIL: " + str(len(FAILS))} ==')
    return 0 if not FAILS else 1


if __name__ == '__main__':
    sys.exit(main())
