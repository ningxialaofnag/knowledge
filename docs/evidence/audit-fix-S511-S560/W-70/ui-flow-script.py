import os, json
from playwright.sync_api import sync_playwright
OUT='/private/tmp/kb-s584-20261226'
errors=[]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=os.environ['KB_CHROMIUM'], headless=True, args=['--no-sandbox'])
    pg=b.new_page(viewport={'width':1440,'height':900})
    pg.on('console', lambda m: errors.append(m.text) if m.type=='error' else None)
    pg.on('pageerror', lambda e: errors.append(str(e)))
    pg.goto('http://127.0.0.1:18865/agent-settings?embed=1&only=agent#agent_model', wait_until='domcontentloaded')
    pg.wait_for_selector('#agentProvPreset', timeout=15000)
    pg.wait_for_timeout(1500)
    info=pg.evaluate("""() => {
      const sels=document.querySelectorAll('#agentProvPreset option');
      const groups=Array.from(document.querySelectorAll('#agentProvPreset optgroup')).map(g=>[g.label,g.querySelectorAll('option').length]);
      const cs=id=>{const e=document.querySelector(id);const c=getComputedStyle(e);const r=e.getBoundingClientRect();return {h:Math.round(r.height),fs:c.fontSize,w:Math.round(r.width)}};
      return {options:sels.length, groups, preset:document.querySelector('#agentProvPreset').value,
        sizes:{preset:cs('#agentProvPreset'), key:cs('#agentProvKey'), base:cs('#agentProvBase')},
        summary:document.querySelector('#agentModelSummary').textContent,
        hasOldProjection: !!document.querySelector('#agentProjection'),
        hint:document.querySelector('#agentProvHint').textContent};
    }""")
    print('INITIAL', json.dumps(info, ensure_ascii=False))
    pg.select_option('#agentProvPreset','anthropic-messages')
    pg.wait_for_timeout(200)
    print('ANTHROPIC', pg.evaluate("() => ({base:agentProvBase.value, requester:agentProvRequester.value, name:agentProvName.value, hint:agentProvHint.textContent})"))
    pg.select_option('#agentProvPreset','ollama-chat')
    pg.wait_for_timeout(200)
    print('OLLAMA', pg.evaluate("() => ({base:agentProvBase.value, requester:agentProvRequester.value, name:agentProvName.value, keyPH:agentProvKey.placeholder, hint:agentProvHint.textContent})"))
    pg.select_option('#agentProvPreset','__custom__')
    pg.wait_for_timeout(200)
    print('CUSTOM_BEFORE', pg.evaluate("() => ({base:agentProvBase.value, requester:agentProvRequester.value, name:agentProvName.value, adv:agentProvAdvanced.open})"))
    pg.fill('#agentProvName','Stub 模型服务'); pg.fill('#agentProvRequester','openai-chat-completions'); pg.fill('#agentProvBase','http://127.0.0.1:19879/v1'); pg.fill('#agentProvKey','sk-test-stub-key')
    pg.click('#agentSaveProviderBtn')
    pg.wait_for_function("() => document.querySelectorAll('.agent-scan-check').length === 2", timeout=25000)
    pg.wait_for_timeout(500)
    print('AFTER_SAVE', pg.evaluate("() => ({state:agentScanState.textContent, checks:Array.from(document.querySelectorAll('.agent-scan-check')).map(e=>[e.value,e.checked,e.disabled]), provState:agentProvState.textContent, summary:agentModelSummary.textContent})"))
    pg.screenshot(path=OUT+'/flow-1-scan.png', full_page=True)
    pg.get_by_role('button', name='添加所选模型').click()
    pg.wait_for_function("() => { const t=document.querySelector('#agentModels')?.innerText||''; return t.includes('stub-chat-a') && t.includes('stub-chat-b'); }", timeout=25000)
    pg.wait_for_timeout(700)
    print('AFTER_IMPORT', pg.evaluate("() => ({scanState:agentScanState.textContent, defaultVal:agentDefaultModel.value, defaultText:agentDefaultModel.selectedOptions[0]?.textContent, summary:agentModelSummary.textContent, models:agentModels.innerText, picks:Array.from(document.querySelectorAll('.agent-scan-check')).map(e=>[e.value,e.checked,e.disabled])})"))
    pg.screenshot(path=OUT+'/flow-2-imported.png', full_page=True)
    print('CONSOLE_ERRORS', json.dumps(errors, ensure_ascii=False))
    b.close()
print('DONE')
