#!/usr/bin/env python3
"""智能写作页“最近对话”侧栏收起/展开巡检。

覆盖独立页 /writing、嵌入页 /writing?embed=1，以及旧知识中枢外层壳里的 iframe；
桌面验证收起按钮、再次展开、正文列变宽；手机验证现有抽屉不被破坏。
运行环境需要 playwright（本机可用 rag-stack/venv/bin/python）。

用法：
  rag-stack/venv/bin/python tools/ui/check_writing_sidebar.py \
      --url http://127.0.0.1:18765 \
      --out docs/evidence/step-20/writing-sidebar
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

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / 'docs' / 'shots' / 'ui-writing-sidebar'

STATE_JS = """() => {
  const q = s => document.querySelector(s);
  const vis = e => !!e && e.getClientRects().length > 0
    && getComputedStyle(e).visibility !== 'hidden'
    && getComputedStyle(e).opacity !== '0';
  const rect = e => e ? Math.round(e.getBoundingClientRect().width) : 0;
  const side = q('#side');
  const st = q('#sideToggle');
  const so = q('#sideOpen');
  return {
    embed: document.documentElement.classList.contains('embed'),
    sideOff: document.body.classList.contains('side-off'),
    sideOn: !!side && side.classList.contains('on'),
    sideVisible: vis(side),
    toggleVisible: vis(q('#sideToggle')),
    openVisible: vis(q('#sideOpen')),
    menuVisible: vis(q('#menuBtn')),
    closeVisible: vis(q('#sideClose')),
    toggleText: st ? st.innerText.replace(/\\s+/g, ' ').trim() : '',
    openText: so ? so.innerText.replace(/\\s+/g, ' ').trim() : '',
    openHeight: so && vis(so) ? Math.round(so.getBoundingClientRect().height) : 0,
    countText: (q('#sideCount') && vis(q('#sideCount')) ? q('#sideCount').innerText.trim() : ''),
    mainW: rect(q('#main')),
    chatW: parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--chat-w')) || 0,
    innerW: rect(q('#composer .inner')),
    overflow: document.documentElement.scrollWidth - window.innerWidth,
  };
}"""


def _chromium(playwright):
    candidates = [
        os.environ.get('KB_CHROMIUM'),
        '/usr/bin/chromium',
        '/usr/bin/chromium-browser',
        '/usr/bin/google-chrome',
    ]
    executable = next((p for p in candidates if p and os.path.exists(p)), None)
    if not executable:
        raise RuntimeError('找不到 chromium（可用 KB_CHROMIUM 指定路径）')
    return playwright.chromium.launch(headless=True, executable_path=executable, args=['--no-sandbox'])


def _state(target) -> dict:
    return target.evaluate(STATE_JS)


def _check(cond: bool, label: str, failures: list[str]) -> None:
    if not cond:
        failures.append(label)


def _open_page(browser, url: str, width: int, height: int):
    context = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=1)
    page = context.new_page()
    errors: list[str] = []
    page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
    page.on('pageerror', lambda exc: errors.append(str(exc)))
    page.goto(url, wait_until='domcontentloaded', timeout=45000)
    page.wait_for_timeout(700)
    return context, page, errors


def _desktop_case(browser, base: str, width: int, mode: str, out: Path) -> dict:
    path = '/writing?embed=1' if mode == 'embed' else '/writing'
    height = 900
    context, page, errors = _open_page(browser, base + path, width, height)
    case = {'name': f'{mode}-{width}', 'ok': False, 'errors': errors, 'failures': []}
    try:
        page.wait_for_selector('#sideToggle', state='visible', timeout=15000)
        before = _state(page)
        case['before'] = before
        if width in (1440, 1024) and mode == 'embed':
            page.screenshot(path=str(out / f'{mode}-{width}-open.png'), full_page=False)
        _check(before['toggleVisible'], '侧栏按钮不可见', case['failures'])
        _check('收起' in before['toggleText'], '收起按钮没有直接文字', case['failures'])
        _check(not before['openVisible'], '展开入口未收起', case['failures'])
        _check(not before['sideOff'], '初始侧栏已收起', case['failures'])

        page.locator('#sideToggle').click()
        page.wait_for_timeout(350)
        collapsed = _state(page)
        case['collapsed'] = collapsed
        _check(collapsed['sideOff'], '点击后侧栏未收起', case['failures'])
        _check(not collapsed['sideVisible'], '点击后旧侧栏仍显示', case['failures'])
        _check(collapsed['openVisible'], '收起后展开入口不可见', case['failures'])
        _check('历史对话' in collapsed['openText'], '收起后竖条没有历史对话文字', case['failures'])
        _check(collapsed['openHeight'] >= 200, '收起后没有保留竖条', case['failures'])
        _check(collapsed['mainW'] > before['mainW'], '收起后主区未变宽', case['failures'])
        _check(collapsed['chatW'] > before['chatW'], '收起后正文列未变宽', case['failures'])
        _check(collapsed['innerW'] > before['innerW'], '收起后输入区未变宽', case['failures'])
        _check(collapsed['overflow'] <= 1.5, '收起后页面横向溢出', case['failures'])
        if width in (1440, 1024) and mode == 'embed':
            page.screenshot(path=str(out / f'{mode}-{width}-collapsed.png'), full_page=False)

        if collapsed['openVisible']:
            page.locator('#sideOpen').click()
            page.wait_for_timeout(350)
            reopened = _state(page)
            case['reopened'] = reopened
            _check(not reopened['sideOff'], '点击展开入口后侧栏未恢复', case['failures'])
            _check(reopened['toggleVisible'], '展开后侧栏按钮不可见', case['failures'])
            _check(not reopened['openVisible'], '展开后入口仍显示', case['failures'])
            _check(abs(reopened['mainW'] - before['mainW']) <= 2, '展开后主区宽度未恢复', case['failures'])
            _check(abs(reopened['chatW'] - before['chatW']) <= 2, '展开后正文列宽度未恢复', case['failures'])
            _check(reopened['overflow'] <= 1.5, '展开后页面横向溢出', case['failures'])
        case['ok'] = not case['failures'] and not errors
        if errors:
            case['failures'].append('console/page error: ' + '; '.join(errors[:3]))
    except Exception as exc:  # noqa: BLE001
        case['failures'].append('exception: %r' % (exc,))
    finally:
        context.close()
    return case


def _mobile_case(browser, base: str, width: int, mode: str, out: Path) -> dict:
    path = '/writing?embed=1' if mode == 'embed' else '/writing'
    context, page, errors = _open_page(browser, base + path, width, 844)
    case = {'name': f'{mode}-{width}', 'ok': False, 'errors': errors, 'failures': []}
    try:
        before = _state(page)
        case['before'] = before
        _check(not before['toggleVisible'], '手机端不应显示桌面收起按钮', case['failures'])
        _check(not before['openVisible'], '手机端不应显示桌面展开入口', case['failures'])
        _check(before['menuVisible'], '手机端缺少历史入口', case['failures'])
        if before['menuVisible']:
            page.locator('#menuBtn').click()
            page.wait_for_timeout(400)
            opened = _state(page)
            case['opened'] = opened
            _check(opened['sideOn'], '手机端历史抽屉未打开', case['failures'])
            _check(opened['closeVisible'], '手机端历史抽屉缺少关闭按钮', case['failures'])
            if width == 390 and mode == 'embed':
                page.screenshot(path=str(out / f'{mode}-{width}-drawer.png'), full_page=False)
            if opened['closeVisible']:
                page.locator('#sideClose').click()
                page.wait_for_timeout(400)
                closed = _state(page)
                case['closed'] = closed
                _check(not closed['sideOn'], '手机端历史抽屉未关闭', case['failures'])
        _check(before['overflow'] <= 1.5, '手机端页面横向溢出', case['failures'])
        case['ok'] = not case['failures'] and not errors
        if errors:
            case['failures'].append('console/page error: ' + '; '.join(errors[:3]))
    except Exception as exc:  # noqa: BLE001
        case['failures'].append('exception: %r' % (exc,))
    finally:
        context.close()
    return case


def _wrapper_case(browser, base: str, width: int, out: Path) -> dict:
    context, page, errors = _open_page(browser, base + '/?page=agent', width, 900)
    case = {'name': f'wrapper-{width}', 'ok': False, 'errors': errors, 'failures': []}
    try:
        page.wait_for_selector('#agentFrame', timeout=30000)
        frame = None
        for _ in range(80):
            frame = next((f for f in page.frames if '/writing' in f.url or '/agent?' in f.url), None)
            if frame is not None:
                break
            page.wait_for_timeout(100)
        _check(frame is not None, '旧壳里找不到智能写作 iframe', case['failures'])
        if frame is None:
            return case
        frame.locator('#sideToggle').wait_for(state='visible', timeout=20000)
        before = _state(frame)
        case['before'] = before
        _check(before['embed'], '旧壳里的写作页未处于嵌入模式', case['failures'])
        _check(before['toggleVisible'], '旧壳里的侧栏按钮不可见', case['failures'])
        _check('收起' in before['toggleText'], '旧壳里的收起按钮没有直接文字', case['failures'])
        frame.locator('#sideToggle').click()
        frame.wait_for_timeout(350)
        collapsed = _state(frame)
        case['collapsed'] = collapsed
        _check(collapsed['sideOff'], '旧壳里点击后侧栏未收起', case['failures'])
        _check(collapsed['openVisible'], '旧壳里收起后展开入口不可见', case['failures'])
        _check('历史对话' in collapsed['openText'], '旧壳里收起后竖条没有历史对话文字', case['failures'])
        _check(collapsed['openHeight'] >= 200, '旧壳里收起后没有保留竖条', case['failures'])
        _check(collapsed['mainW'] > before['mainW'], '旧壳里收起后主区未变宽', case['failures'])
        _check(collapsed['overflow'] <= 1.5, '旧壳里收起后横向溢出', case['failures'])
        if collapsed['openVisible']:
            frame.locator('#sideOpen').click()
            frame.wait_for_timeout(350)
            reopened = _state(frame)
            case['reopened'] = reopened
            _check(not reopened['sideOff'], '旧壳里点击展开入口后侧栏未恢复', case['failures'])
        case['ok'] = not case['failures'] and not errors
        if errors:
            case['failures'].append('console/page error: ' + '; '.join(errors[:3]))
    except Exception as exc:  # noqa: BLE001
        case['failures'].append('exception: %r' % (exc,))
    finally:
        context.close()
    return case


def main() -> int:
    ap = argparse.ArgumentParser(description='智能写作最近对话侧栏收起/展开巡检')
    ap.add_argument('--url', default='http://127.0.0.1:18765', help='服务根地址')
    ap.add_argument('--out', default=str(DEFAULT_OUT), help='结果与截图输出目录')
    ap.add_argument('--widths', default='1440,1024,768,390,320', help='多档视口宽度')
    args = ap.parse_args()
    base = args.url.rstrip('/')
    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    out.mkdir(parents=True, exist_ok=True)
    widths = [int(x) for x in args.widths.split(',') if x.strip()]

    cases: list[dict] = []
    with sync_playwright() as playwright:
        browser = _chromium(playwright)
        try:
            for width in widths:
                modes = ('embed', 'standalone')
                for mode in modes:
                    if width > 900:
                        cases.append(_desktop_case(browser, base, width, mode, out))
                    else:
                        cases.append(_mobile_case(browser, base, width, mode, out))
            if 1440 in widths:
                cases.append(_wrapper_case(browser, base, 1440, out))
        finally:
            browser.close()

    failures = [(c['name'], f) for c in cases for f in c['failures']]
    result = {
        'url': base,
        'passed': sum(1 for c in cases if c['ok']),
        'failed': sum(1 for c in cases if not c['ok']),
        'cases': cases,
        'failures': [{'case': n, 'reason': f} for n, f in failures],
    }
    (out / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    for case in cases:
        print(('PASS' if case['ok'] else 'FAIL'), case['name'],
              '|', '; '.join(case['failures']) if case['failures'] else 'ok')
    print('RESULT', 'PASS' if not failures else 'FAIL', f"({result['passed']}/{len(cases)})")
    return 0 if not failures else 1


if __name__ == '__main__':
    raise SystemExit(main())
