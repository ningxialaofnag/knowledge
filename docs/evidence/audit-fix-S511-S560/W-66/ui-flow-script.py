import json, os, sys
from playwright.sync_api import sync_playwright

BASE = 'http://127.0.0.1:18871'
OUT = '/private/tmp/kb-s579-20261226'
errors = []
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ['KB_CHROMIUM'], headless=True, args=['--no-sandbox'])
    page = browser.new_page(viewport={'width': 1440, 'height': 900})
    page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(BASE + '/?page=settings#agent_model', wait_until='domcontentloaded')
    page.wait_for_selector('.set-panel.on[data-set="agent_model"]', timeout=15000)
    page.wait_for_timeout(1200)

    initial = page.evaluate("""() => ({
      preset: document.querySelector('#agentProvPreset')?.value,
      name: document.querySelector('#agentProvName')?.value,
      requester: document.querySelector('#agentProvRequester')?.value,
      base: document.querySelector('#agentProvBase')?.value,
      advancedOpen: document.querySelector('#agentProvAdvanced')?.open,
      state: document.querySelector('#agentProvState')?.textContent,
    })""")
    print('INITIAL', json.dumps(initial, ensure_ascii=False))

    page.locator('#agentProvDetails > summary').click()
    page.select_option('#agentProvPreset', 'custom')
    custom = page.evaluate("""() => ({
      name: document.querySelector('#agentProvName')?.value,
      requester: document.querySelector('#agentProvRequester')?.value,
      base: document.querySelector('#agentProvBase')?.value,
      advancedOpen: document.querySelector('#agentProvAdvanced')?.open,
    })""")
    print('CUSTOM_DEFAULTS', json.dumps(custom, ensure_ascii=False))

    page.fill('#agentProvName', 'Stub 模型服务')
    page.fill('#agentProvRequester', 'openai-chat-completions')
    page.fill('#agentProvBase', 'http://127.0.0.1:19878/v1')
    page.fill('#agentProvKey', 'sk-test-stub-key')
    page.get_by_role('button', name='保存 Provider').click()
    page.wait_for_function("() => document.querySelectorAll('.agent-scan-check').length === 2", timeout=25000)
    page.wait_for_timeout(400)
    scan1 = page.evaluate("""() => ({
      state: document.querySelector('#agentScanState')?.textContent,
      checks: Array.from(document.querySelectorAll('.agent-scan-check')).map(el => ({name: el.value, checked: el.checked, disabled: el.disabled})),
      providers: document.querySelector('#agentProviders')?.innerText,
    })""")
    print('AFTER_SAVE', json.dumps(scan1, ensure_ascii=False))
    page.screenshot(path=OUT + '/ui-flow-1-scan.png', full_page=True)

    page.get_by_role('button', name='添加所选模型').click()
    page.wait_for_function("() => { const t = document.querySelector('#agentModels')?.innerText || ''; return t.includes('stub-chat-a') && t.includes('stub-chat-b'); }", timeout=25000)
    page.wait_for_timeout(600)
    after = page.evaluate("""() => ({
      scanState: document.querySelector('#agentScanState')?.textContent,
      modelsText: document.querySelector('#agentModels')?.innerText,
      defaultModel: document.querySelector('#agentDefaultModel')?.value,
      defaultText: document.querySelector('#agentDefaultModel')?.selectedOptions?.[0]?.textContent,
      checks: Array.from(document.querySelectorAll('.agent-scan-check')).map(el => ({name: el.value, checked: el.checked, disabled: el.disabled})),
    })""")
    print('AFTER_IMPORT', json.dumps(after, ensure_ascii=False))
    page.screenshot(path=OUT + '/ui-flow-2-imported.png', full_page=True)
    print('CONSOLE_ERRORS', json.dumps(errors, ensure_ascii=False))
    browser.close()
print('DONE')
