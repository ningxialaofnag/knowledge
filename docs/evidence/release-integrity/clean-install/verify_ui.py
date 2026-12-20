"""隔离环境 UI 验收：旧站设置六节内嵌新智能体 + /writing 加载。"""
import json
import os
from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_CLEAN_BASE', 'http://127.0.0.1:19765')
SECS = ['agent_model', 'agent_chat', 'agent_channels', 'agent_flow', 'agent_ext', 'agent_policy']

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path='/usr/bin/chromium',
                                args=['--no-sandbox', '--disable-dev-shm-usage', '--no-proxy-server'])
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
    page = ctx.new_page()
    errors, bad_responses = [], []
    page.on('console', lambda m: errors.append(f'console.{m.type}: {m.text[:300]}') if m.type == 'error' else None)
    page.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)[:300]))
    page.on('response', lambda r: bad_responses.append(f'{r.status} {r.url[:240]}') if r.status >= 400 else None)
    page.goto(BASE + '/', wait_until='domcontentloaded')
    page.wait_for_function("typeof window.go === 'function' && typeof window.setSec === 'function'", timeout=30000)
    page.evaluate("go('settings', document.querySelector('.nav-item[data-page=settings]'))")
    page.wait_for_timeout(1500)
    frames = []
    for sec in SECS:
        page.evaluate(f"setSec('{sec}', 1)")
        page.wait_for_function(
            "sec => { const f=document.querySelector('.agent-settings-frame[data-sec=\"'+sec+'\"]'); return f && f.dataset.loaded && f.src; }",
            arg=sec, timeout=15000,
        )
        page.wait_for_timeout(800)
        frame = page.locator(f'.agent-settings-frame[data-sec="{sec}"]').element_handle().content_frame()
        info = {
            'section': sec,
            'iframe_src': page.locator(f'.agent-settings-frame[data-sec="{sec}"]').get_attribute('src'),
            'frame_url': frame.url if frame else '',
            'frame_title': frame.title() if frame else '',
        }
        if frame:
            try:
                info['body_text'] = ' '.join(frame.locator('body').inner_text().split())[:160]
            except Exception as e:
                info['body_text_error'] = str(e)[:160]
        frames.append(info)

    writing = ctx.new_page()
    w_errors = []
    writing.on('console', lambda m: w_errors.append(f'console.{m.type}: {m.text[:300]}') if m.type == 'error' else None)
    writing.on('pageerror', lambda e: w_errors.append('pageerror: ' + str(e)[:300]))
    writing.goto(BASE + '/writing', wait_until='domcontentloaded')
    writing.wait_for_timeout(1500)
    w_info = {
        'url': writing.url,
        'title': writing.title(),
        'body_text': ' '.join(writing.locator('body').inner_text().split())[:200],
    }

    result = {
        'iframe_count': page.locator('.agent-settings-frame').count(),
        'frames': frames,
        'writing': w_info,
        'console_page_errors': errors,
        'writing_console_errors': w_errors,
        'http_errors': bad_responses,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    browser.close()
