#!/usr/bin/env python3
"""知识神经图（/neural）专项巡检。

audit.py 跑的是 SPA 内部的十个页面（通过 go(page) 切换），独立页 /neural 不在它的
覆盖范围内。这个脚本补上：十个宽度逐档开页、查横向溢出、查越界元素、查控制台报错，
并留一张截图。末行打印 `== NEURAL FAIL: N ==`，N 必须为 0。

用法:
  venv/bin/python tools/ui/neural_check.py
  venv/bin/python tools/ui/neural_check.py --shots     # 额外存图到 docs/shots/neural/
"""
import os
import sys
import time
import argparse

BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, BASE)

URL = 'http://127.0.0.1:8765/neural'
SHOT_DIR = os.path.join(BASE, 'docs/shots/neural')

PROFILES = [
    (320, 568, 'min-320'),
    (360, 640, 'android-360'),
    (375, 667, 'iphone8-375'),
    (390, 844, 'iphone13-390'),
    (414, 896, 'plus-414'),
    (768, 1024, 'pad-768'),
    (1024, 768, 'padland-1024'),
    (1280, 800, 'laptop-1280'),
    (1440, 900, 'desk-1440'),
    (1920, 1080, 'xl-1920'),
]

CHECK_JS = """() => {
  const de = document.documentElement;
  const ovf = de.scrollWidth > de.clientWidth + 1;
  const list = [];
  document.querySelectorAll('body *').forEach(el => {
    const b = el.getBoundingClientRect();
    if (b.width <= 0) return;
    if (b.right <= de.clientWidth + 2 && b.left >= -2) return;
    const cs = getComputedStyle(el);
    if (cs.position === 'fixed') return;      // 尘埃画布、提示层本来就满屏
    if (el.closest('svg')) return;            // 图内标签走 viewBox 缩放，另行判定
    if (el.classList.contains('col')) return; // 栏本身允许滚动
    list.push(el.tagName + '.' + String(el.className || '').slice(0, 24)
      + ' L' + Math.round(b.left) + ' R' + Math.round(b.right));
  });
  // SVG 标签是否被 viewBox 裁掉：取所有 text 的包围盒，和 viewBox 比
  const svg = document.getElementById('map');
  const cut = [];
  if (svg) {
    const vb = (svg.getAttribute('viewBox') || '0 0 0 0').split(/\\s+/).map(Number);
    svg.querySelectorAll('text').forEach(t => {
      const bb = t.getBBox();
      if (bb.x < vb[0] - 1 || bb.y < vb[1] - 1 ||
          bb.x + bb.width > vb[0] + vb[2] + 1 || bb.y + bb.height > vb[1] + vb[3] + 1) {
        cut.push(t.textContent + ' [' + Math.round(bb.x) + ',' + Math.round(bb.y) + ']');
      }
    });
  }
  const nodes = document.querySelectorAll('#tops .nd-top').length;
  return {ovf, sw: de.scrollWidth, cw: de.clientWidth, list: list.slice(0, 6),
          cut: cut.slice(0, 6), nodes};
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--shots', action='store_true', help='保存截图')
    ap.add_argument('--only', default='', help='只跑包含该关键字的档位')
    args = ap.parse_args()

    from playwright.sync_api import sync_playwright

    if args.shots:
        os.makedirs(SHOT_DIR, exist_ok=True)

    fails = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path='/usr/bin/chromium',
            args=['--no-sandbox', '--disable-dev-shm-usage'])
        for w, h, name in PROFILES:
            if args.only and args.only not in name:
                continue
            pg = browser.new_page(viewport={'width': w, 'height': h},
                                  device_scale_factor=2 if w < 620 else 1)
            errs = []
            pg.on('pageerror', lambda e: errs.append(str(e)))
            pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
            try:
                pg.goto(URL, wait_until='networkidle', timeout=20000)
                time.sleep(1.4)
                r = pg.evaluate(CHECK_JS)
                bad = []
                if r['ovf']:
                    bad.append('横向溢出 sw=%s cw=%s' % (r['sw'], r['cw']))
                if r['list']:
                    bad.append('越界元素 %s' % r['list'])
                if r['cut']:
                    bad.append('SVG 标签出界 %s' % r['cut'])
                if errs:
                    bad.append('控制台错误 %s' % errs[:3])
                if r['nodes'] < 6:
                    bad.append('主题节点只有 %s 个（数据可能没到）' % r['nodes'])
                if args.shots:
                    pg.screenshot(path=os.path.join(SHOT_DIR, '%s.png' % name),
                                  full_page=(w < 900))
                if bad:
                    fails += 1
                    print('  %-14s FAIL  %s' % (name, ' | '.join(bad)))
                else:
                    print('  %-14s ok    %d 个主题叶节点' % (name, r['nodes']))
            except Exception as e:
                fails += 1
                print('  %-14s FAIL  %s' % (name, e))
            finally:
                pg.close()
        browser.close()

    print('\n== NEURAL FAIL: %d ==' % fails)
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
