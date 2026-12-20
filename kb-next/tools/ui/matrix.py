#!/usr/bin/env python3
"""第 16 步多场景适配巡检：页面 × 视口，截图 + 越界清单。

运行环境需要 playwright（当前机器可用 rag-stack/venv/bin/python）。
默认巡检临时开发服务 http://127.0.0.1:18765/，不会读写生产数据。

用法:
  rag-stack/venv/bin/python tools/ui/matrix.py
  rag-stack/venv/bin/python tools/ui/matrix.py --url http://127.0.0.1:18765/ --widths 320,390,768,1024,1440
输出:
  docs/shots/ui-matrix/<width>_<page>.png
  docs/shots/ui-matrix/matrix.json
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except Exception as exc:  # noqa: BLE001
    print('缺少 playwright：请用带 playwright 的 Python 运行（如 rag-stack/venv/bin/python）')
    raise SystemExit(2) from exc

BASE = Path(__file__).resolve().parents[2]
OUT = BASE / 'docs' / 'shots' / 'ui-matrix'
DEFAULT_URL = 'http://127.0.0.1:18765/'
PAGES = [
    ('dash', '/?page=dash'),
    ('agent', '/?page=agent'),
    ('search', '/?page=search'),
    ('docs', '/?page=docs'),
    ('wiki', '/?page=wiki'),
    ('nebula', '/?page=nebula'),
    ('eval', '/?page=eval'),
    ('settings-general', '/?page=settings#general'),
    ('settings-gen', '/?page=settings#gen'),
    ('settings-graph', '/?page=settings#graph'),
    ('settings-task', '/?page=settings#task'),
    ('settings-about', '/?page=settings#about'),
    ('settings-dirsync', '/?page=settings#dirsync'),
    ('settings-agent_model', '/?page=settings#agent_model'),
    ('settings-agent_chat', '/?page=settings#agent_chat'),
    ('settings-agent_channels', '/?page=settings#agent_channels'),
    ('settings-agent_flow', '/?page=settings#agent_flow'),
    ('settings-agent_ext', '/?page=settings#agent_ext'),
    ('settings-agent_policy', '/?page=settings#agent_policy'),
    ('unavailable', '/?page=extlib'),
]

PROBE = """() => {
  const W = window.innerWidth, out = [];
  const root = document.querySelector('.view.active');
  if (!root) return {ok: false, off: [], docOverflow: 0, text: 'no active view'};
  for (const el of root.querySelectorAll('*')) {
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity) === 0) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    if (el.closest('.side:not(.open), .side-mask:not(.show)')) continue;
    let bad = r.right > W + 1.5 || r.left < -1.5;
    if (!bad && el.scrollWidth > el.clientWidth + 2 && s.overflowX === 'hidden'
        && s.textOverflow !== 'ellipsis' && el.children.length === 0) bad = true;
    if (!bad) continue;
    let p = el.parentElement, scrollOK = false;
    while (p) {
      const ps = getComputedStyle(p);
      if ((ps.overflowX === 'auto' || ps.overflowX === 'scroll')
          && p.scrollWidth > p.clientWidth + 2) { scrollOK = true; break; }
      p = p.parentElement;
    }
    if (scrollOK) continue;
    out.push({tag: el.tagName.toLowerCase(), cls: String(el.className || '').slice(0, 44),
              right: Math.round(r.right), left: Math.round(r.left), w: Math.round(r.width),
              txt: (el.textContent || '').trim().slice(0, 26)});
  }
  return {ok: true, off: out.slice(0, 20), docOverflow: document.documentElement.scrollWidth - W};
}"""


def _chromium(playwright):
    candidates = [
        os.environ.get('KB_CHROMIUM'),
        '/usr/bin/chromium',
        '/usr/bin/chromium-browser',
        '/usr/bin/google-chrome',
    ]
    executable = next((path for path in candidates if path and os.path.exists(path)), None)
    if not executable:
        raise RuntimeError('找不到 chromium（可用 KB_CHROMIUM 指定路径）')
    return playwright.chromium.launch(headless=True, executable_path=executable, args=['--no-sandbox'])


def run(widths: list[int], pages: list[tuple[str, str]], url: str, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    with sync_playwright() as playwright:
        browser = _chromium(playwright)
        try:
            for width in widths:
                height = 900 if width >= 1024 else (1024 if width >= 768 else 844)
                context = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=1)
                for name, path in pages:
                    page = context.new_page()
                    errors = []
                    page.on(
                        'console',
                        lambda message, errors=errors: errors.append(message.text)
                        if message.type == 'error'
                        else None,
                    )
                    page.on('pageerror', lambda exc, errors=errors: errors.append(str(exc)))
                    target = url.rstrip('/') + path
                    try:
                        page.goto(target, wait_until='networkidle', timeout=45000)
                        page.wait_for_timeout(350)
                        page.screenshot(path=str(out_dir / f'{width}_{name}.png'), full_page=False)
                        geometry = page.evaluate(PROBE)
                        rows.append({'width': width, 'height': height, 'page': name, 'path': path,
                                     'geometry': geometry, 'console_errors': errors})
                        print(f'{width}x{height} {name}: off={len(geometry.get("off") or [])} errors={len(errors)}')
                    except Exception as exc:  # noqa: BLE001
                        rows.append({'width': width, 'height': height, 'page': name, 'path': path,
                                     'error': f'{type(exc).__name__}: {exc}', 'console_errors': errors})
                        print(f'{width}x{height} {name}: ERROR {exc}')
                    finally:
                        page.close()
                context.close()
        finally:
            browser.close()
    failures = [
        row
        for row in rows
        if row.get('error') or (row.get('geometry') or {}).get('off') or row.get('console_errors')
    ]
    result = {'pass': not failures, 'failures': failures, 'rows': rows}
    (out_dir / 'matrix.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', default=os.environ.get('KB_UI_URL', DEFAULT_URL))
    parser.add_argument('--widths', default='320,390,768,1024,1440')
    parser.add_argument('--pages', default='')
    parser.add_argument('--out', default=str(OUT))
    args = parser.parse_args()
    widths = [int(x) for x in args.widths.split(',') if x.strip()]
    selected = PAGES
    if args.pages:
        wanted = {item.strip() for item in args.pages.split(',') if item.strip()}
        selected = [(name, path) for name, path in PAGES if name in wanted]
    result = run(widths, selected, args.url, Path(args.out))
    print('matrix.json written:', Path(args.out) / 'matrix.json')
    print('FAIL:', len(result['failures']))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
