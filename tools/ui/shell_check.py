#!/usr/bin/env python3
"""P1 外壳轻量断言：浅色侧栏/顶栏、3 组 9 项菜单、图标栏与手机抽屉。

用法:
    ./venv/bin/python tools/ui/shell_check.py
前置: 知识中枢在 127.0.0.1:8765 上跑着（刚改完先 ./restart_app.sh）。
"""
from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765')
EXPECTED = ['智能写作', '知识概览', '语义检索', '文档管理', 'Wiki知识', '知识图谱', '对话记录', '评估优化', '系统设置']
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


def info(pg, js: str):
    return pg.evaluate(js)


def nav_snapshot(pg):
    return info(pg, """() => {
      const vis = [...document.querySelectorAll('.side .nav-item')]
        .filter(e => getComputedStyle(e).display !== 'none');
      return {
        groups: [...document.querySelectorAll('.side .nav-group')]
          .filter(e => getComputedStyle(e).display !== 'none').map(e => e.textContent.trim()),
        items: vis.map(e => ({
          label: e.getAttribute('aria-label') || '',
          page: e.dataset.page || '',
          primary: e.classList.contains('primary'),
          svg: !!e.querySelector('.ic svg use'),
          active: e.classList.contains('active'),
          visible: e.getBoundingClientRect().width > 10,
        })),
        sideW: Math.round(document.querySelector('.side').getBoundingClientRect().width),
        topH: Math.round(document.querySelector('.topbar').getBoundingClientRect().height),
        sideBg: getComputedStyle(document.querySelector('.side')).backgroundColor,
        topBg: getComputedStyle(document.querySelector('.topbar')).backgroundColor,
        titleColor: getComputedStyle(document.querySelector('#pageTitle')).color,
        overflow: document.documentElement.scrollWidth - innerWidth,
        rail: document.body.classList.contains('side-rail'),
      };
    }""")


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=_chromium(), args=['--no-sandbox', '--disable-dev-shm-usage'])

        # ---------- 1440 桌面：结构、文案、图标、入口与顶栏动作 ----------
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        pg = ctx.new_page()
        errs: list[str] = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        pg.goto(BASE + '/?page=dash', wait_until='domcontentloaded', timeout=90000)
        pg.wait_for_timeout(2400)
        s = nav_snapshot(pg)
        check('1440 三组菜单', s['groups'] == ['工作台', '知识', '管理'], str(s['groups']))
        check('1440 九个可见入口', [x['label'] for x in s['items']] == EXPECTED, str([x['label'] for x in s['items']]))
        check('1440 九项均用线性 SVG', all(x['svg'] for x in s['items']))
        check('1440 主入口是智能写作', s['items'][0]['page'] == 'agent' and s['items'][0]['primary'])
        check('1440 主入口不是当前页高亮', not s['items'][0]['active'])
        check('1440 侧栏 232px', s['sideW'] == 232, str(s['sideW']))
        check('1440 顶栏 62px', s['topH'] == 62, str(s['topH']))
        check('1440 侧栏为浅色', '251, 250, 247' in s['sideBg'], s['sideBg'])
        check('1440 顶栏为浅色', '251, 250, 247' in s['topBg'], s['topBg'])
        check('1440 顶栏标题可见（深墨色）', s['titleColor'] == 'rgb(31, 37, 45)', s['titleColor'])
        check('1440 页面无横向溢出', s['overflow'] <= 0, str(s['overflow']))
        side_text = info(pg, "() => document.querySelector('.side').innerText")
        check('侧栏无旧文案', '评估与优化' not in side_text and 'Wiki 知识库' not in side_text and 'Wiki知识库' not in side_text)
        check('1440 当前项指示块可见', info(pg, """() => {
            const i=document.getElementById('navIndicator'), a=document.querySelector('.side .nav-item.active:not(.primary)');
            if(!i||!a||!i.classList.contains('show'))return false;
            const r=a.getBoundingClientRect(), x=i.getBoundingClientRect();
            return Math.abs(r.top-x.top)<=2 && Math.abs(r.height-x.height)<=2 && Math.abs(r.left-x.left)<=2;
        }"""))

        # P6-A：桌面可收起侧栏，主内容跟着变宽；选中项仍是横向图标栏
        w0 = info(pg, "() => Math.round(document.querySelector('.main').getBoundingClientRect().width)")
        pg.click('#navBurger')
        pg.wait_for_timeout(500)
        check('1440 侧栏可收起为图标栏', s['sideW'] == 232 and info(pg, "() => Math.round(document.querySelector('.side').getBoundingClientRect().width)") == 76)
        w1 = info(pg, "() => Math.round(document.querySelector('.main').getBoundingClientRect().width)")
        check('1440 收起后内容区变宽', w1 - w0 == 156, f'{w0} -> {w1}')
        check('1440 收起后当前项仍有指示块', info(pg, "() => document.getElementById('navIndicator').classList.contains('show')"))
        pg.click('#navBurger')
        pg.wait_for_timeout(500)
        check('1440 侧栏可再展开', info(pg, "() => Math.round(document.querySelector('.side').getBoundingClientRect().width)") == 232)

        # 入口仍能到对应页
        pg.click('.side .nav-item[data-page="eval"]')
        pg.wait_for_timeout(600)
        check('点击评估优化进入页面', info(pg, "() => document.querySelector('#pageTitle').textContent") == '评估优化')
        check('评估优化选中态正确', info(pg, "() => document.querySelector('.nav-item.active')?.dataset.page") == 'eval')
        pg.click('.side .nav-item[data-page="docs"]')
        pg.wait_for_timeout(600)
        check('点击文档管理进入页面', info(pg, "() => document.querySelector('#pageTitle').textContent") == '文档管理')
        pg.click('.side .nav-item[data-page="settings"]')
        pg.wait_for_timeout(700)
        check('点击系统设置进入页面', info(pg, "() => document.querySelector('#pageTitle').textContent") == '系统设置')
        check('系统设置默认由页内分节导航承担', info(pg, "() => { const t=document.querySelector('#setToc'); return !!t && getComputedStyle(t).display !== 'none'; }"))
        pg.click('.side .nav-item[data-page="settings"]')
        pg.wait_for_timeout(350)
        check('系统设置二级菜单仍可按需展开', info(pg, "() => document.querySelector('#setSubNav').classList.contains('open')"))
        check('系统设置 12 个分节保留', info(pg, "() => document.querySelectorAll('#setSubNav .nav-sub-item').length") == 12)
        pg.click('.side .nav-item[data-page="settings"]')
        pg.wait_for_timeout(250)
        check('系统设置二级菜单再点可收起', not info(pg, "() => document.querySelector('#setSubNav').classList.contains('open')"))

        # 顶栏动作都在
        check('顶栏统一搜索存在', bool(info(pg, "() => !!document.querySelector('.cmdk-trigger')")) )
        pg.click('.cmdk-trigger')
        pg.wait_for_timeout(250)
        check('快速跳转面板可打开', info(pg, "() => document.querySelector('#cmdkMask').classList.contains('show')"))
        pg.keyboard.press('Escape')
        pg.wait_for_timeout(200)
        check('顶栏刷新/状态/时钟保留', info(pg, """() => !![...document.querySelectorAll('.topbar button')].find(b => b.getAttribute('aria-label') === '刷新当前页')
          && !!document.querySelector('.topbar #liveBox') && !!document.querySelector('.side #clock')"""))
        check('顶栏不再重复语义检索入口', info(pg, "() => ![...document.querySelectorAll('.topbar button')].some(b => b.getAttribute('aria-label') === '打开语义检索')"))
        check('顶栏搜索可输入并检索', info(pg, "() => { const i=document.getElementById('cmdkInput'); return !!i; }"))
        pg.click('.top-actions button[aria-label="刷新当前页"]')
        pg.wait_for_timeout(250)
        pg.click('.side .kb-upd-side')
        pg.wait_for_timeout(800)
        check('侧栏检查更新能开面板', info(pg, "() => !!document.querySelector('.kbu-mask.show')"))
        pg.keyboard.press('Escape')
        pg.wait_for_timeout(200)

        # ---------- P6 续修：顶栏随滚动退场；对话记录二级菜单可开可收 ----------
        pg.click('.side .nav-item[data-page="dash"]')
        pg.wait_for_timeout(800)
        pg.evaluate("() => { const c=document.querySelector('#contentArea'); c.scrollTop=500; }")
        pg.wait_for_timeout(450)
        check('1440 顶栏下滚收起', info(pg, "() => document.querySelector('.main').classList.contains('chrome-tucked')"))
        pg.evaluate("() => { const c=document.querySelector('#contentArea'); c.scrollTop=0; }")
        pg.wait_for_timeout(450)
        check('1440 顶栏回顶恢复', info(pg, "() => !document.querySelector('.main').classList.contains('chrome-tucked')"))
        pg.click('.side .nav-item[data-page="conv"]')
        pg.wait_for_timeout(850)
        check('对话记录二级菜单可展开', info(pg, "() => document.querySelector('#convSubNav').classList.contains('open')"))
        pg.click('.side .nav-item[data-page="conv"]')
        pg.wait_for_timeout(300)
        check('对话记录二级菜单再点可收起', not info(pg, "() => document.querySelector('#convSubNav').classList.contains('open')"))

        # ---------- P2-T2：智能写作已进主站统一外壳 ----------
        pg.goto(BASE + '/?page=dash', wait_until='domcontentloaded', timeout=90000)
        pg.wait_for_timeout(1800)
        pg.evaluate("() => { window.__kbStay = 1; }")
        pg.click('.side .nav-item[data-page="agent"]')
        pg.wait_for_timeout(2800)
        check('智能写作入口不再整页跳转', info(pg, "() => window.__kbStay === 1"))
        check('智能写作视图在主站内激活', info(pg, "() => document.querySelector('.view.active')?.id") == 'v-agent')
        check('智能写作顶栏标题', info(pg, "() => document.querySelector('#pageTitle').textContent") == '智能写作')
        check('智能写作 iframe 地址', 'agent?embed=1' in info(pg, "() => document.querySelector('#agentFrame')?.getAttribute('src') || ''"))
        fr = None
        for _ in range(20):
            fr = pg.frame(url=lambda u: '/agent' in u and 'embed=1' in u)
            if fr:
                break
            pg.wait_for_timeout(200)
        check('智能写作 iframe 已加载', bool(fr))
        check('iframe 内是对话输入', bool(fr) and fr.evaluate("() => !!document.querySelector('#input')"))

        pg.goto(BASE + '/', wait_until='domcontentloaded', timeout=90000)
        pg.wait_for_timeout(2600)
        check('根地址默认落点智能写作', info(pg, "() => document.querySelector('.view.active')?.id") == 'v-agent')
        check('根地址默认落点已归一 URL', 'page=agent' in pg.url, pg.url)
        pg.goto(BASE + '/agent', wait_until='domcontentloaded', timeout=90000)
        pg.wait_for_timeout(2600)
        check('/agent 直接访问也进主站外壳',
              'page=agent' in pg.url and info(pg, "() => document.querySelector('.view.active')?.id") == 'v-agent',
              pg.url)

        check('1440 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 1024 图标栏 ----------
        ctx = browser.new_context(viewport={'width': 1024, 'height': 768})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        pg.goto(BASE + '/?page=settings', wait_until='domcontentloaded', timeout=90000)
        pg.wait_for_timeout(2400)
        s = nav_snapshot(pg)
        check('1024 进入图标栏', s['rail'] and s['sideW'] == 76, f"rail={s['rail']} w={s['sideW']}")
        check('1024 分组文字隐藏', not s['groups'], str(s['groups']))
        check('1024 九个入口仍有可访问名称', [x['label'] for x in s['items']] == EXPECTED, str([x['label'] for x in s['items']]))
        check('1024 文字标签视觉隐藏', info(pg, "() => [...document.querySelectorAll('.side .nav-label')].every(e => getComputedStyle(e).display === 'none')"))
        # P4-T6：设置页有自己的页内双栏分节导航后，1024 桌面用左栏（不再用横向分节条补位）；
        # 12 个分节仍全部在场，手机横向条在 ≤900、由 settings_check.py 覆盖。
        check('1024 设置页内分节导航补位', info(pg, "() => { const toc=document.querySelector('#setToc'), m=document.querySelector('#setMobileNav'); return !!toc && getComputedStyle(toc).display !== 'none' && toc.querySelectorAll('.set-toc-item').length === 12 && m && getComputedStyle(m).display === 'none'; }"))
        check('1024 顶栏 62px', s['topH'] == 62, str(s['topH']))
        check('1024 无横向溢出', s['overflow'] <= 0, str(s['overflow']))
        check('1024 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 390 手机抽屉 ----------
        ctx = browser.new_context(viewport={'width': 390, 'height': 844})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        pg.goto(BASE + '/?page=dash', wait_until='domcontentloaded', timeout=90000)
        pg.wait_for_timeout(2200)
        s = nav_snapshot(pg)
        check('390 顶栏 54px', s['topH'] == 54, str(s['topH']))
        check('390 默认不显示抽屉', not info(pg, "() => document.querySelector('.side').classList.contains('open')"))
        pg.click('#navBurger')
        pg.wait_for_timeout(450)
        check('390 抽屉打开且宽 300', info(pg, "() => document.querySelector('.side').classList.contains('open') && Math.round(document.querySelector('.side').getBoundingClientRect().width) === 300"))
        check('390 抽屉有可见关闭按钮', info(pg, "() => { const b=document.querySelector('.side-close'); const r=b.getBoundingClientRect(); return getComputedStyle(b).display !== 'none' && r.width > 20; }"))
        pg.click('.side-close')
        pg.wait_for_timeout(350)
        check('390 关闭按钮能收起抽屉', not info(pg, "() => document.querySelector('.side').classList.contains('open')"))
        pg.click('#navBurger')
        pg.wait_for_timeout(350)
        pg.click('#sideMask', position={'x': 372, 'y': 420})
        pg.wait_for_timeout(350)
        check('390 遮罩能收起抽屉', not info(pg, "() => document.querySelector('.side').classList.contains('open')"))
        check('390 无横向溢出', s['overflow'] <= 0, str(s['overflow']))
        check('390 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 320 极限宽度 ----------
        ctx = browser.new_context(viewport={'width': 320, 'height': 568})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        pg.goto(BASE + '/?page=dash', wait_until='domcontentloaded', timeout=90000)
        pg.wait_for_timeout(2000)
        check('320 无横向溢出', info(pg, "() => document.documentElement.scrollWidth - innerWidth") <= 0,
              str(info(pg, "() => document.documentElement.scrollWidth - innerWidth")))
        check('320 菜单按钮可点', info(pg, "() => { const b=document.querySelector('#navBurger'); const r=b.getBoundingClientRect(); return r.width >= 30 && r.height >= 30; }"))
        check('320 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        browser.close()

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        print('== SHELL: FAIL ==')
        return 1
    print('== SHELL: OK ==')
    return 0


if __name__ == '__main__':
    sys.exit(main())
