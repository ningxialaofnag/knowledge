#!/usr/bin/env python3
"""旧壳嵌入文档页的底部贴底检查（S-471）。

用户反馈的入口是旧壳（8770）→ /agent-settings?embed=1&page=docs（8765）：
外层 .content 被 premium.css 的 52px 底部内边距撑开，内层嵌入页再留 18px，
文章列表卡片离视口底边差了约 70px。本检查同时验证：
  1. 8765 直接嵌入页：卡片底部距视口 6~12px；
  2. 8770 旧壳：.content 底部内边距为 0，iframe 底边贴住内容区底边。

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


INNER_JS = """() => {
  const q = s => document.querySelector(s);
  const card = q('#filesWrap .fs-main');
  if (!card) return {ok: false};
  const c = q('#contentArea');
  return {
    ok: true,
    vh: innerHeight,
    gap: Math.round(innerHeight - card.getBoundingClientRect().bottom),
    padBottom: c ? getComputedStyle(c).paddingBottom : null,
    overflowX: document.documentElement.scrollWidth - innerWidth,
    rows: document.querySelectorAll('#fsBody tr').length,
  };
}"""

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
    viewGap: Math.round(innerHeight - fb.bottom),
    overflowX: document.documentElement.scrollWidth - innerWidth,
  };
}"""


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=_chromium(), args=['--no-sandbox'])
        for w, h in ((1722, 1006), (1440, 900), (1366, 768), (1024, 768)):
            ctx = browser.new_context(viewport={'width': w, 'height': h})
            pg = ctx.new_page()
            pg.goto(BASE + '/agent-settings?embed=1&page=docs', wait_until='domcontentloaded', timeout=90000)
            try:
                pg.wait_for_function(
                    "() => document.body.classList.contains('docs-files')"
                    " && document.querySelectorAll('#fsBody tr').length > 0"
                    " && !document.querySelector('#fsBody .loading')",
                    timeout=20000,
                )
            except Exception:
                pass
            m = pg.evaluate(INNER_JS)
            check(f'{w} 嵌入文档页卡片贴底 6~12px', m['ok'] and 6 <= m['gap'] <= 12, m)
            check(f'{w} 嵌入文档页无横向溢出', m['ok'] and m['overflowX'] <= 0, m)
            ctx.close()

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
        browser.close()

    print('FAIL: %d' % len(FAILS))
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
