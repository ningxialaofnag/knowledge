from __future__ import annotations

import json
import os
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = 'http://127.0.0.1:8765'
OUT = Path('/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/UX/U5/mobile')
OUT.mkdir(parents=True, exist_ok=True)

TEXT1 = ('请根据我的跟 DSH 的对话，就今天的对话，帮我总结一下咱们这个知识中枢企业版的这个改造的这个总结，'
         '写个这个总结，就是我们这个企业版主要帮企业解决什么问题？达到什么目标？实现哪些功能？'
         '嗯，就是这么一个，你帮我写一下，然后要快，我着急用')
TEXT2 = ('我这个就是要给用户做个介绍，所以你要简单，一两千字。我发给用户看一下。'
         '不要写存在的问题和下一年度打算，只讲产品能干啥、能为企业带来啥、怎么做到的、怎么开始。')
INTRO = ('帮我给用户写一个知识中枢企业版的对外介绍，一两千字，发给客户看，'
         '不要写存在的问题和下一年度打算，只讲产品能干啥、能为企业带来啥、怎么做到、怎么开始。')


def probe(page):
    return page.evaluate(
        """() => {
          const q = s => document.querySelector(s);
          const vis = e => !!e && e.getClientRects().length > 0
            && getComputedStyle(e).visibility !== 'hidden'
            && getComputedStyle(e).display !== 'none';
          const rect = e => { if (!e) return null; const r = e.getBoundingClientRect();
            return {left: Math.round(r.left), top: Math.round(r.top),
                    width: Math.round(r.width), height: Math.round(r.height),
                    bottom: Math.round(r.bottom), right: Math.round(r.right)}; };
          const msgs = [...document.querySelectorAll('#msgs .msg')];
          const lastAi = [...document.querySelectorAll('#msgs .msg.ai .bubble')].pop();
          return {
            overflow: document.documentElement.scrollWidth - window.innerWidth,
            bodyOverflow: document.body.scrollWidth - window.innerWidth,
            inputVisible: vis(q('#input')),
            sendVisible: vis(q('#sendBtn')),
            prepAcceptVisible: vis(q('#prepAccept')),
            prepConfirmVisible: vis(q('#prepConfirm')),
            prepBarVisible: vis(q('#prepBar')),
            prepText: (q('#prepText') || {}).textContent || '',
            replies: msgs.filter(m => m.classList.contains('ai')).length,
            userMessages: msgs.filter(m => m.classList.contains('user')).length,
            lastAi: lastAi ? lastAi.innerText : '',
            pipelineSummary: (q('#pfSummary') || {}).textContent || '',
            pipelineSteps: [...document.querySelectorAll('#flowDock .pf-step')].map(el => el.dataset.role),
            outputs: [...document.querySelectorAll('#outputsPanel .ot-item')].map(a => ({
              href: a.getAttribute('href') || '', text: a.innerText,
            })),
            outputsVisible: vis(q('#outputsPanel')),
            flowDockRect: rect(q('#flowDock')),
            composerRect: rect(q('#composer')),
            sendRect: rect(q('#sendBtn')),
            inputRect: rect(q('#input')),
            msgsRect: rect(q('#msgs')),
            sid: (typeof SID !== 'undefined' && SID) ? SID : '',
          };
        }"""
    )


def wait_reply(page, before_replies, timeout=240000):
    page.wait_for_function(
        """(before) => {
          const ai = document.querySelectorAll('#msgs .msg.ai').length;
          const btn = document.querySelector('#sendBtn');
          return ai > before && btn && !btn.disabled;
        }""",
        arg=before_replies,
        timeout=timeout,
    )


def wait_done(page, timeout=360000):
    page.wait_for_function(
        """() => {
          const sum = (document.querySelector('#pfSummary') || {}).textContent || '';
          const btn = document.querySelector('#sendBtn');
          return (sum.includes('全部完成') || sum.includes('未通过'))
            && (document.querySelectorAll('#outputsPanel .ot-item').length > 0)
            && btn && !btn.disabled;
        }""",
        timeout=timeout,
    )
    page.wait_for_timeout(700)


def run_case(browser, name, width, height, mode):
    context = browser.new_context(viewport={'width': width, 'height': height},
                                  device_scale_factor=1)
    page = context.new_page()
    errors = []
    console_errors = []
    page.on('pageerror', lambda exc: errors.append(str(exc)))
    page.on('console', lambda m: console_errors.append(m.text) if m.type == 'error' else None)
    result = {'name': name, 'viewport': f'{width}x{height}', 'mode': mode, 'phases': {}}
    started = time.monotonic()
    page.goto(BASE + '/writing', wait_until='domcontentloaded', timeout=60000)
    page.wait_for_timeout(1500)
    result['phases']['empty'] = {'probe': probe(page), 'elapsed_ms': int((time.monotonic() - started) * 1000)}
    page.screenshot(path=str(OUT / f'{name}-empty.png'), full_page=False)

    # 第 1 条用户消息
    page.locator('#input').fill(TEXT1 if mode == 'sample' else INTRO)
    page.locator('#sendBtn').click()
    page.wait_for_timeout(300)
    before = 0
    wait_reply(page, before, timeout=300000)
    result['phases']['prep'] = {'probe': probe(page), 'elapsed_ms': int((time.monotonic() - started) * 1000)}
    page.screenshot(path=str(OUT / f'{name}-prep.png'), full_page=False)

    if mode == 'sample':
        # 用户改口：给用户做个介绍
        before = result['phases']['prep']['probe']['replies']
        page.locator('#input').fill(TEXT2)
        page.locator('#sendBtn').click()
        page.wait_for_timeout(300)
        wait_reply(page, before, timeout=300000)
        result['phases']['correction'] = {'probe': probe(page),
                                          'elapsed_ms': int((time.monotonic() - started) * 1000)}
        page.screenshot(path=str(OUT / f'{name}-correction.png'), full_page=False)
        if not probe(page)['prepConfirmVisible']:
            # 若改口后仍停在访谈，点按推荐再等一次；保留到证据，不隐藏。
            if probe(page)['prepAcceptVisible']:
                before = probe(page)['replies']
                page.locator('#prepAccept').click()
                page.wait_for_timeout(300)
                wait_reply(page, before, timeout=300000)
                result['phases']['accept_after_correction'] = {'probe': probe(page)}
    else:
        # 320 直接提出对外介绍；若停在访谈，点「按推荐」
        if probe(page)['prepAcceptVisible'] and not probe(page)['prepConfirmVisible']:
            before = probe(page)['replies']
            page.locator('#prepAccept').click()
            page.wait_for_timeout(300)
            wait_reply(page, before, timeout=300000)
            result['phases']['accept'] = {'probe': probe(page),
                                          'elapsed_ms': int((time.monotonic() - started) * 1000)}
            page.screenshot(path=str(OUT / f'{name}-accept.png'), full_page=False)

    if not probe(page)['prepConfirmVisible']:
        result['failure'] = '未出现“确认并开始写作”'
        result['probe'] = probe(page)
        page.screenshot(path=str(OUT / f'{name}-failed.png'), full_page=False)
        context.close()
        return result

    result['phases']['confirm'] = {'probe': probe(page), 'elapsed_ms': int((time.monotonic() - started) * 1000)}
    page.screenshot(path=str(OUT / f'{name}-confirm.png'), full_page=False)
    confirm_start = time.monotonic()
    page.locator('#prepConfirm').click()
    wait_done(page, timeout=420000)
    result['confirm_ms'] = int((time.monotonic() - confirm_start) * 1000)
    result['phases']['done'] = {'probe': probe(page), 'elapsed_ms': int((time.monotonic() - started) * 1000)}
    page.screenshot(path=str(OUT / f'{name}-done.png'), full_page=False)
    if mode == 'sample':
        try:
            with page.expect_download(timeout=60000) as info:
                page.locator('#outputsPanel .ot-item').first.click()
            dl = info.value
            target = OUT / f'{name}-download-{dl.suggested_filename}'
            dl.save_as(str(target))
            result['download'] = {'filename': dl.suggested_filename,
                                  'path': str(target), 'size': target.stat().st_size}
        except Exception as exc:  # noqa: BLE001
            result['download_error'] = f'{type(exc).__name__}: {exc}'

    result['console_errors'] = console_errors[:10]
    result['page_errors'] = errors[:10]
    result['final_probe'] = probe(page)
    # 最终会话 id 与后端 meta 供核对
    result['session_id'] = result['final_probe']['sid']
    context.close()
    return result


with sync_playwright() as playwright:
    executable = next(
        (
            path
            for path in (
                os.environ.get('KB_CHROMIUM'),
                '/usr/bin/chromium',
                '/usr/bin/chromium-browser',
                '/usr/bin/google-chrome',
            )
            if path and os.path.exists(path)
        ),
        None,
    )
    if not executable:
        raise RuntimeError('找不到 chromium（可用 KB_CHROMIUM 指定路径）')
    browser = playwright.chromium.launch(headless=True, executable_path=executable,
                                        args=['--no-sandbox'])
    try:
        results = [
            run_case(browser, 'ux-u5-390', 390, 844, 'sample'),
            run_case(browser, 'ux-u5-320', 320, 568, 'direct'),
        ]
    finally:
        browser.close()

(OUT / 'mobile-real.json').write_text(json.dumps(results, ensure_ascii=False, indent=2),
                                      encoding='utf-8')
for row in results:
    print('CASE', row['name'], 'failure=', row.get('failure'),
          'confirm_ms=', row.get('confirm_ms'),
          'done=', ((row.get('phases') or {}).get('done') or {}).get('probe', {}).get('pipelineSummary'),
          'outputs=', len(((row.get('phases') or {}).get('done') or {}).get('probe', {}).get('outputs') or []),
          'errors=', row.get('page_errors'), row.get('console_errors'))
