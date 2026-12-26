#!/usr/bin/env python3
"""第 16 步用户壳多场景可用性巡检（Quart 产品壳）。

覆盖：知识概览、智能写作、语义检索、文档管理、知识图谱、系统设置五个知识节；
每一档视口检查页面加载、布局越界、控制台错误、智能写作内嵌输入区与设置字段。
运行环境需要 playwright（当前机器可用 rag-stack/venv/bin/python）。

用法:
  rag-stack/venv/bin/python tools/ui/audit.py
  rag-stack/venv/bin/python tools/ui/audit.py --url http://127.0.0.1:18765/ --profiles 390x844,1440x900
  rag-stack/venv/bin/python tools/ui/audit.py --quick
输出:
  docs/shots/ui-audit/<w>x<h>_<page>.png
  docs/shots/ui-audit/audit.json
末行: == FAIL: N ==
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
OUT = BASE / 'docs' / 'shots' / 'ui-audit'
DEFAULT_URL = 'http://127.0.0.1:18765/'
DEFAULT_PROFILES = '320x844,390x844,768x1024,1024x768,1440x900'
QUICK_PROFILES = '390x844,1024x768,1440x900'
PAGES = [
    ('dash', '/?page=dash', '#v-dash', '知识概览'),
    ('agent', '/?page=agent', '#v-agent', '智能写作'),
    ('search', '/?page=search', '#v-search', '语义检索'),
    ('docs', '/?page=docs', '#v-docs', '文档管理'),
    ('wiki', '/?page=wiki', '#v-wiki', '知识页'),
    ('nebula', '/?page=nebula', '#v-nebula', '知识图谱'),
    ('eval', '/?page=eval', '#v-eval', '评估优化'),
    ('settings-general', '/?page=settings#general', '#v-settings', '系统设置'),
    ('settings-gen', '/?page=settings#gen', '#v-settings', '系统设置'),
    ('settings-graph', '/?page=settings#graph', '#v-settings', '系统设置'),
    ('settings-task', '/?page=settings#task', '#v-settings', '系统设置'),
    ('settings-about', '/?page=settings#about', '#v-settings', '系统设置'),
    ('settings-dirsync', '/?page=settings#dirsync', '#v-settings', '系统设置'),
    ('settings-agent_model', '/?page=settings#agent_model', '#v-settings', '系统设置'),
    ('settings-agent_chat', '/?page=settings#agent_chat', '#v-settings', '系统设置'),
    ('settings-agent_channels', '/?page=settings#agent_channels', '#v-settings', '系统设置'),
    ('settings-agent_flow', '/?page=settings#agent_flow', '#v-settings', '系统设置'),
    ('settings-agent_ext', '/?page=settings#agent_ext', '#v-settings', '系统设置'),
    ('settings-agent_policy', '/?page=settings#agent_policy', '#v-settings', '系统设置'),
    ('unavailable', '/?page=extlib', '#v-unavailable', '入口暂缓'),
]

OVERFLOW = """() => {
  const W = innerWidth, out = [];
  const root = document.querySelector('.view.active');
  if (!root) return {off: ['no active view'], doc: 0};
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
    out.push(tag(el) + ':' + (el.textContent || '').trim().slice(0, 18));
  }
  function tag(el) { return el.tagName.toLowerCase() + '.' + String(el.className || '').split(' ')[0]; }
  return {off: out.slice(0, 12), doc: document.documentElement.scrollWidth - W};
}"""

WRITING = """() => {
  const f = document.querySelector('#agentFrame');
  if (!f) return {ok: false, reason: 'iframe missing'};
  const r = f.getBoundingClientRect();
  return {ok: r.width > 200 && r.height > 200, w: Math.round(r.width), h: Math.round(r.height)};
}"""


# 只做布局/可见性审计，不需要真渲染动画。冻结动画能把无头渲染的 CPU 从多核降到单核以内。
FREEZE_CSS = """
*, *::before, *::after {
  animation-duration: 0s !important;
  animation-delay: 0s !important;
  animation-iteration-count: 1 !important;
  transition-duration: 0s !important;
  transition-delay: 0s !important;
  scroll-behavior: auto !important;
}
"""

# 页面里的星云/粒子效果靠 requestAnimationFrame 自己跑循环，光冻 CSS 管不住。
# 审计只需要静态布局，把 rAF 降到约 2 帧/秒即可，布局初始化照常能跑完。
THROTTLE_RAF_JS = """
(() => {
  const SLOW_MS = 500;
  let last = 0;
  window.requestAnimationFrame = (cb) => window.setTimeout(() => {
    last = performance.now();
    cb(last);
  }, SLOW_MS);
  window.cancelAnimationFrame = (id) => window.clearTimeout(id);
})();
"""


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
    args = ['--no-sandbox', '--force-device-scale-factor=1', '--hide-scrollbars']
    # 默认关掉 GPU 合成（审计只截图，不需要硬件渲染）。
    # 确需真渲染时用 KB_AUDIT_GPU=1 打开，但会占多个 CPU 核，跑完记得关。
    if os.environ.get('KB_AUDIT_GPU', '0') != '1':
        args += [
            '--disable-gpu',
            '--disable-gpu-compositing',
            '--disable-accelerated-2d-canvas',
            '--disable-features=CanvasOopRasterization',
        ]
    return playwright.chromium.launch(headless=True, executable_path=executable, args=args)


def _profile(text: str) -> tuple[int, int]:
    width, height = text.lower().split('x', 1)
    return int(width), int(height)


def run(url: str, profiles: list[tuple[int, int]], out_dir: Path, only: set[str] | None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    failures: list[dict] = []
    pages_checked = 0
    with sync_playwright() as playwright:
        browser = _chromium(playwright)
        try:
            for width, height in profiles:
                context = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=1)
                for name, path, view_selector, expected_title in PAGES:
                    if only and name not in only:
                        continue
                    page = context.new_page()
                    try:
                        page.add_init_script(THROTTLE_RAF_JS)
                    except Exception:
                        pass
                    errors: list[str] = []
                    page.on(
                        'console',
                        lambda message, errors=errors: errors.append(message.text)
                        if message.type == 'error'
                        else None,
                    )
                    page.on('pageerror', lambda exc, errors=errors: errors.append(str(exc)))
                    checks: dict = {}
                    try:
                        page.emulate_media(reduced_motion='reduce')
                        page.goto(url.rstrip('/') + path, wait_until='networkidle', timeout=45000)
                        try:
                            page.add_style_tag(content=FREEZE_CSS)
                        except Exception:
                            pass
                        page.wait_for_timeout(300)
                        checks['title'] = page.locator('#pageTitle').inner_text(timeout=3000) == expected_title
                        checks['view_visible'] = page.locator(view_selector).is_visible()
                        geometry = page.evaluate(OVERFLOW)
                        checks['no_overflow'] = not geometry.get('off') and geometry.get('doc', 0) <= 1
                        if name == 'agent':
                            checks['agent_iframe_visible'] = page.evaluate(WRITING).get('ok', False)
                            frame = page.frame_locator('#agentFrame')
                            checks['writing_input'] = frame.locator('#input').is_visible(timeout=5000)
                            checks['writing_send'] = frame.locator('#sendBtn').is_visible(timeout=5000)
                            checks['writing_model_select'] = frame.locator('#modelSelect').is_visible(timeout=5000)
                            frame_el = next(
                                (item for item in page.frames if '/writing' in item.url), None
                            )
                            checks['writing_model_in_bar_before_send'] = bool(frame_el and frame_el.evaluate(
                                """() => {
                                  const bar = document.querySelector('.bar');
                                  const m = document.querySelector('#modelBar');
                                  const s = document.querySelector('#sendBtn');
                                  if (!bar || !m || !s || !bar.contains(m) || !bar.contains(s)) return false;
                                  return !!(m.compareDocumentPosition(s) & Node.DOCUMENT_POSITION_FOLLOWING);
                                }"""
                            ))
                            checks['writing_skill_button'] = frame.locator('#skillBtn').is_visible(timeout=5000)
                            checks['writing_skill_in_bar'] = bool(frame_el and frame_el.evaluate(
                                """() => {
                                  const bar = document.querySelector('.bar');
                                  const mat = document.querySelector('#matBtn');
                                  const sk = document.querySelector('#skillBtn');
                                  if (!bar || !mat || !sk || !bar.contains(mat) || !bar.contains(sk)) return false;
                                  return !!(mat.compareDocumentPosition(sk) & Node.DOCUMENT_POSITION_FOLLOWING);
                                }"""
                            ))
                            frame.locator('#skillBtn').click()
                            page.wait_for_timeout(180)
                            checks['writing_skill_panel'] = frame.locator('#skillPanel').evaluate(
                                "el => el.classList.contains('show')"
                            )
                            # 2.0 技能面板：自动模式下只显示“自动/手动”两行，
                            # 真正的技能行在切换到“手动多选”后渲染（data-pick）。
                            frame.locator('#skList .sk-row[data-mode="manual"]').click(timeout=5000)
                            page.wait_for_timeout(250)
                            checks['writing_skill_options'] = frame.locator('#skList .sk-row[data-pick]').count() >= 2
                            frame.locator('#skillPanel .sk-x').click()
                            checks['writing_no_import'] = frame.locator('text=导入技能？').count() == 0
                            writing_frame = next(
                                (item for item in page.frames if '/writing' in item.url), None
                            )
                            if writing_frame is not None:
                                writing_frame.evaluate("""() => {
                                    window.handleEvent({
                                        type:'role_progress', role:'draft', label:'起草', state:'started'
                                    });
                                    window.handleEvent({
                                        type:'role_progress', role:'initial', label:'初审',
                                        state:'failed', error:'测试未通过'
                                    });
                                    window.handleEvent({
                                        type:'role_progress', role:'final', label:'终审', state:'completed'
                                    });
                                    window.handleEvent({type:'text', text:'写作正文测试：这是 text 事件。'});
                                }""")
                                page.wait_for_timeout(120)
                                checks['writing_text_event'] = (
                                    '写作正文测试' in writing_frame.locator('#msgs').inner_text()
                                )
                                checks['writing_role_progress'] = (
                                    writing_frame.locator('.role-row').count() >= 3
                                    and writing_frame.locator('.role-row.err').count() == 1
                                )
                            else:
                                checks['writing_text_event'] = False
                                checks['writing_role_progress'] = False
                        if name == 'wiki':
                            checks['wiki_list'] = (
                                page.locator('.wiki-item').count() > 0
                                or page.locator('#v-wiki .empty').count() > 0
                            )
                        if name == 'eval':
                            checks['eval_metrics'] = page.locator('.eval-meter').count() > 0
                        if name.startswith('settings-'):
                            section = name.split('-', 1)[1]
                            checks['settings_tab'] = page.locator(
                                f'.set-panel.on[data-set="{section}"]'
                            ).count() == 1
                        if name == 'search':
                            page.fill('#searchInput', '网络安全等级保护')
                            page.click('#searchBtn')
                            try:
                                page.wait_for_selector('.result-card', timeout=20000)
                                checks['search_results'] = page.locator('.result-card').count() > 0
                            except Exception:
                                checks['search_results'] = page.locator('.empty').count() > 0
                        checks['no_console_errors'] = not errors
                        page.screenshot(path=str(out_dir / f'{width}x{height}_{name}.png'), full_page=False)
                        pages_checked += 1
                        bad = [key for key, value in checks.items() if not value]
                        if bad:
                            failures.append({
                                'profile': f'{width}x{height}', 'page': name, 'checks': checks,
                                'bad': bad, 'console_errors': errors, 'geometry': geometry,
                            })
                        print(f'{width}x{height} {name}: {"PASS" if not bad else "FAIL " + ",".join(bad)}')
                    except Exception as exc:  # noqa: BLE001
                        failures.append({
                            'profile': f'{width}x{height}', 'page': name,
                            'error': f'{type(exc).__name__}: {exc}', 'console_errors': errors,
                        })
                        print(f'{width}x{height} {name}: ERROR {exc}')
                    finally:
                        page.close()
                context.close()
        finally:
            browser.close()
    result = {'pass': not failures, 'profile_count': len(profiles), 'pages_checked': pages_checked,
              'failures': failures}
    (out_dir / 'audit.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', default=os.environ.get('KB_UI_URL', DEFAULT_URL))
    parser.add_argument('--profiles', default=DEFAULT_PROFILES)
    parser.add_argument('--quick', action='store_true')
    parser.add_argument('--pages', default='')
    parser.add_argument('--out', default=str(OUT))
    args = parser.parse_args()
    raw_profiles = QUICK_PROFILES if args.quick else args.profiles
    profiles = [_profile(item.strip()) for item in raw_profiles.split(',') if item.strip()]
    only = {item.strip() for item in args.pages.split(',') if item.strip()} or None
    result = run(args.url, profiles, Path(args.out), only)
    print('audit.json written:', Path(args.out) / 'audit.json')
    print(f'== FAIL: {len(result["failures"])} ==')
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
