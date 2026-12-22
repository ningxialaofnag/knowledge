#!/usr/bin/env python3
"""S-460：写作流被手机端断开后，前台自动从历史恢复最终结果。

用法:
    venv/bin/python tools/smoke_s460_stream_recovery.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = (os.environ.get('KB_WEB_BASE') or 'http://127.0.0.1:8765').rstrip('/')
CHROMIUM = os.environ.get('KB_CHROMIUM') or '/usr/bin/chromium'

SCRIPT = r"""
async () => {
  const sid = 's460-test';
  let historyCalls = 0;
  const finalText = '后台已完成的结果';
  const history = (final) => ({
    ok: true,
    session: {id: sid, title: '恢复测试'},
    messages: final
      ? [{role: 'user', content: '测试问题'}, {role: 'assistant', content: finalText}]
      : [{role: 'user', content: '测试问题'}],
    prep: null,
    pipeline: null,
    outputs: [],
  });
  const json = (obj) => new Response(JSON.stringify(obj), {
    status: 200, headers: {'Content-Type': 'application/json'}
  });
  const originalFetch = window.fetch.bind(window);
  window.fetch = async (url, opt) => {
    const u = String(url);
    if (u.includes('/api/chat/stream')) {
      const enc = new TextEncoder();
      const body = new ReadableStream({
        start(controller) {
          controller.enqueue(enc.encode('data: ' + JSON.stringify({
            type: 'session', session_id: sid,
            conversation: {uuid: sid, meta: {}},
            prep: null, pipeline: null
          }) + '\n\n'));
          controller.enqueue(enc.encode('data: ' + JSON.stringify({
            type: 'role_progress', role: 'interview', state: 'completed', round: 1
          }) + '\n\n'));
          setTimeout(() => controller.error(new TypeError('Load failed')), 80);
        }
      });
      return new Response(body, {status: 200, headers: {'Content-Type': 'text/event-stream'}});
    }
    if (u.includes('/api/chat/history')) {
      historyCalls += 1;
      return json(history(historyCalls >= 2));
    }
    if (u.includes('/api/chat/sessions')) return json({ok: true, sessions: []});
    if (u.includes('/api/chat/models')) {
      return json({ok: true, models: [], default_model_uuid: '', session_model_uuid: ''});
    }
    if (u.includes('/api/agent/materials/adopt')) return json({ok: true, moved: 0});
    if (u.includes('/api/agent/materials')) return json({ok: true, items: [], total: 0});
    return originalFetch(url, opt);
  };
  SID = sid;
  PREP = null;
  PIPELINE = null;
  busy = false;
  modelTask = Promise.resolve();
  modelReady = false;
  document.querySelector('#msgs').innerHTML = '';
  document.querySelector('#input').value = '测试问题';
  await send();
  return {
    sid: SID,
    historyCalls,
    recovered: document.querySelector('#msgs').textContent.includes(finalText),
    errors: document.querySelectorAll('#msgs .msg.err').length,
    streamEnded: (typeof streamEnded === 'undefined') ? null : streamEnded,
  };
}
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--html', default='', help='用指定 HTML 响应 /writing（修复前复现）')
    args = ap.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROMIUM)
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        page.set_default_timeout(60000)
        if args.html:
            old = Path(args.html).read_text(encoding='utf-8')
            page.route('**/writing', lambda route: route.fulfill(
                status=200, content_type='text/html; charset=utf-8', body=old))
        page.goto(BASE + '/writing', wait_until='domcontentloaded', timeout=60000)
        page.wait_for_selector('#msgs', state='attached', timeout=30000)
        result = page.evaluate(SCRIPT)
        browser.close()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    ok = (result['historyCalls'] >= 2 and result['recovered']
          and result['errors'] == 0 and not result['streamEnded'])
    print('== S-460 recovery:', 'PASS' if ok else 'FAIL', '==')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
