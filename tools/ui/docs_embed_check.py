#!/usr/bin/env python3
"""旧壳嵌入文档页的底部贴底检查（S-471 / S-472）。

用户反馈的入口是旧壳（8770）→ /agent-settings?embed=1&page=docs（8765）：
外层 .content 被 premium.css 的 52px 底部内边距撑开，内层嵌入页再留 18px，
文章列表卡片离视口底边差了约 70px。S-472 把同一套贴底布局推广到
目录管理、WPS文档和上传文章，避免切分区时有的贴底、有的留一大块空白。

本检查同时验证：
  1. 8770 旧壳：.content 底部内边距为 0，iframe 底边贴住内容区底边；
  2. 按旧壳实际 iframe 尺寸打开 8765 嵌入页，四个分区都吃满视口：
     文章/目录/WPS 卡片底部距视口 6~12px；上传页吃满并能内部滚动，
     滚到底时最后一张卡片同样贴底。

用法:
    ./venv/bin/python tools/ui/docs_embed_check.py
前置: kb-next（8765）与 kb-app-legacy（8770）都在运行。
"""
from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765').rstrip('/')
LEGACY = os.environ.get('KB_LEGACY_BASE', 'http://127.0.0.1:8770').rstrip('/')
FAILS: list[str] = []


def check(name: str, ok: bool, detail='') -> None:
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


OUTER_JS = """() => {
  const q = s => document.querySelector(s);
  const c = q('#contentArea'), f = q('#docsFrame');
  if (!c || !f) return {ok: false};
  const cb = c.getBoundingClientRect(), fb = f.getBoundingClientRect();
  return {
    ok: true,
    vh: innerHeight,
    padBottom: getComputedStyle(c).paddingBottom,
    contentBottom: Math.round(cb.bottom),
    frameBottom: Math.round(fb.bottom),
    frameW: Math.round(fb.width),
    frameH: Math.round(fb.height),
    viewGap: Math.round(innerHeight - fb.bottom),
    overflowX: document.documentElement.scrollWidth - innerWidth,
  };
}"""

TABS = (
    ('files', '文章管理', '#docsTabFiles'),
    ('dirs', '目录管理', '#docsTabDirs'),
    ('wps', 'WPS文档', '#docsTabWps'),
    ('upload', '上传文章', '#docsTabUpload'),
)

TAB_JS = """() => {
  const q = s => document.querySelector(s);
  const pane = q('.docs-pane.active');
  const cards = pane ? [...pane.querySelectorAll('.card')].filter(e => e.getClientRects().length) : [];
  const last = cards.length ? cards[cards.length - 1] : null;
  const c = q('#contentArea');
  const up = q('#docsPaneUpload .up-page');
  const tree = q('#dirWrap .fs-tree');
  const sc = pane ? pane.querySelector('.table-scroll') : null;
  return {
    pane: pane ? pane.id : '',
    vh: innerHeight,
    gap: last ? Math.round(innerHeight - last.getBoundingClientRect().bottom) : null,
    treeGap: tree ? Math.round(innerHeight - tree.getBoundingClientRect().bottom) : null,
    upGap: up ? Math.round(innerHeight - up.getBoundingClientRect().bottom) : null,
    upScroll: up ? up.scrollHeight : null,
    upClient: up ? up.clientHeight : null,
    contentPadBottom: c ? getComputedStyle(c).paddingBottom : null,
    docScroll: document.documentElement.scrollHeight - innerHeight,
    tableScroll: sc ? sc.scrollHeight : null,
    tableClient: sc ? sc.clientHeight : null,
    overflowX: document.documentElement.scrollWidth - innerWidth,
  };
}"""


def open_tab(pg, sel: str, hidden_ok: bool = False) -> bool:
    tab = pg.locator(sel)
    if tab.get_attribute('hidden') is not None:
        if hidden_ok:
            return False
        raise RuntimeError(f'分区入口不可见: {sel}')
    tab.click()
    pg.wait_for_timeout(900)
    return True


def wait_rows(pg, body: str) -> None:
    try:
        pg.wait_for_function(
            f"() => document.querySelectorAll('{body} tr').length > 0"
            f" && !document.querySelector('{body} .loading')",
            timeout=15000,
        )
    except Exception:
        pass


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=_chromium(), args=['--no-sandbox'])
        for w, h in ((1722, 1006), (1440, 900), (1366, 768), (1024, 768)):
            ctx = browser.new_context(viewport={'width': w, 'height': h})
            pg = ctx.new_page()
            pg.goto(LEGACY + '/?page=docs', wait_until='domcontentloaded', timeout=90000)
            pg.wait_for_timeout(900)
            o = pg.evaluate(OUTER_JS)
            check(f'{w} 旧壳文档页内容区底部无 52px 留白',
                  o['ok'] and o['padBottom'] in ('0px', '0'), o)
            check(f'{w} 旧壳 iframe 贴住内容区底边',
                  o['ok'] and abs(o['frameBottom'] - o['contentBottom']) <= 1, o)
            check(f'{w} 旧壳文档页无横向溢出', o['ok'] and o['overflowX'] <= 0, o)
            ctx.close()

            # 用旧壳里 iframe 的真实尺寸打开嵌入页，切到四个分区逐一比对。
            if not o['ok']:
                continue
            ctx = browser.new_context(viewport={'width': o['frameW'], 'height': o['frameH']})
            pg = ctx.new_page()
            pg.goto(BASE + '/agent-settings?embed=1&page=docs', wait_until='domcontentloaded', timeout=90000)
            pg.wait_for_timeout(2600)
            for key, label, sel in TABS:
                if not open_tab(pg, sel, hidden_ok=(key == 'wps')):
                    print(f'  skip {w} {label}（后台未启用 WPS 同步）')
                    continue
                if key == 'files':
                    wait_rows(pg, '#fsBody')
                elif key == 'dirs':
                    wait_rows(pg, '#dirBody')
                elif key == 'wps':
                    wait_rows(pg, '#wpsDocBody')
                m = pg.evaluate(TAB_JS)
                tag = f'{w}/{o["frameW"]}×{o["frameH"]} {label}'
                check(f'{tag} 嵌入页无横向溢出', m['overflowX'] <= 0, m)
                check(f'{tag} 嵌入页无整页滚动', m['docScroll'] <= 0, m)
                if key == 'upload':
                    check(f'{tag} 上传页吃满视口底部', m['upGap'] is not None and 6 <= m['upGap'] <= 12, m)
                    if m['upScroll'] > m['upClient'] + 2:
                        pg.evaluate("() => { const e = document.querySelector('#docsPaneUpload .up-page'); e.scrollTop = e.scrollHeight; }")
                        pg.wait_for_timeout(200)
                        m2 = pg.evaluate(TAB_JS)
                        check(f'{tag} 滚到底后最后一张卡片贴底', 6 <= m2['gap'] <= 12, m2)
                    else:
                        check(f'{tag} 最后一张卡片贴底', 6 <= m['gap'] <= 12, m)
                else:
                    check(f'{tag} 卡片底部贴底 6~12px', 6 <= m['gap'] <= 12, m)
                    if key == 'dirs':
                        check(f'{tag} 左侧目录树同样贴底', 6 <= m['treeGap'] <= 12, m)
            ctx.close()
        browser.close()

    print('FAIL: %d' % len(FAILS))
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
