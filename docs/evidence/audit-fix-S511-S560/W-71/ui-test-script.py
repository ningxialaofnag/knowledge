import os, json
from playwright.sync_api import sync_playwright
OUT='/private/tmp/kb-s585-20261226'
errors=[]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=os.environ['KB_CHROMIUM'], headless=True, args=['--no-sandbox'])
    # 1) full old-shell path, click through to settings
    pg=b.new_page(viewport={'width':1440,'height':900})
    pg.on('console', lambda m: errors.append(m.text) if m.type=='error' else None)
    pg.on('pageerror', lambda e: errors.append(str(e)))
    pg.goto('http://127.0.0.1:18865/?page=agent', wait_until='domcontentloaded'); pg.wait_for_timeout(1500)
    pg.locator('[data-page="agent"]').first.click(); pg.wait_for_timeout(4000)
    fr=None
    for f in pg.frames:
        if f.locator('#modelManage').count(): fr=f; break
    assert fr, 'writing frame not found'
    info=fr.evaluate("""() => { const a=document.querySelector('#modelManage'), s=document.querySelector('#modelSelect');
      const ar=a.getBoundingClientRect(), sr=s.getBoundingClientRect();
      const top=document.elementFromPoint(ar.left+ar.width/2, ar.top+ar.height/2);
      return {w:innerWidth, link:{x:ar.x,y:ar.y,w:ar.width,h:ar.height,display:getComputedStyle(a).display,fs:getComputedStyle(a).fontSize,text:a.innerText.trim(),href:a.getAttribute('href'),hit: top===a||a.contains(top)}, select:{h:sr.height,fs:getComputedStyle(s).fontSize,disabled:s.disabled,options:Array.from(s.options).map(o=>o.textContent)}}; }""")
    print('OLD_SHELL_1440', json.dumps(info, ensure_ascii=False))
    pg.screenshot(path=OUT+'/writing-1440.png')
    fr.locator('#modelManage').click(); pg.wait_for_timeout(2500)
    state=pg.evaluate("""() => ({href:location.href, page:(window.CURRENT_PAGE||''), sec:(window.SET_SEC||''), on:Array.from(document.querySelectorAll('#v-settings .set-panel.on')).map(x=>x.dataset.sec), iframe:(()=>{const f=document.querySelector('.agent-settings-frame[data-sec="agent_model"]');return f?{src:f.src.slice(-60),loaded:f.dataset.loaded}:null})()})""")
    print('AFTER_CLICK', json.dumps(state, ensure_ascii=False))
    pg.screenshot(path=OUT+'/settings-after-click.png')
    pg.close()

    # 2) widths on direct writing page
    for w in (1440, 900, 700, 560, 390):
        pg=b.new_page(viewport={'width':w,'height':820})
        pg.goto('http://127.0.0.1:18865/agent?embed=1', wait_until='domcontentloaded'); pg.wait_for_timeout(3500)
        info=pg.evaluate("""() => { const a=document.querySelector('#modelManage'), s=document.querySelector('#modelSelect');
          const r=a.getBoundingClientRect(), sr=s.getBoundingClientRect(); const top=document.elementFromPoint(r.left+r.width/2, r.top+r.height/2);
          const t=a.querySelector('.mm-t'); const tr=t.getBoundingClientRect();
          return {w:innerWidth, scrollW:document.documentElement.scrollWidth, link:{x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),display:getComputedStyle(a).display,textShown:tr.width>0,fs:getComputedStyle(a).fontSize,hit: top===a||a.contains(top)}, select:{w:Math.round(sr.width),h:Math.round(sr.height),fs:getComputedStyle(s).fontSize,disabled:s.disabled}}; }""")
        print('WIDTH', w, json.dumps(info, ensure_ascii=False))
        if w in (1440, 560): pg.screenshot(path=OUT+f'/writing-{w}.png')
        pg.close()

    # 3) loadModels failure: select must stay enabled
    pg=b.new_page(viewport={'width':1440,'height':900})
    pg.route('**/api/chat/models*', lambda route: route.abort())
    pg.goto('http://127.0.0.1:18865/agent?embed=1', wait_until='domcontentloaded'); pg.wait_for_timeout(3500)
    print('LOAD_FAIL', pg.evaluate("""() => { const s=document.querySelector('#modelSelect'); return {disabled:s.disabled, options:Array.from(s.options).map(o=>o.textContent), title:s.title, linkVisible:!!document.querySelector('#modelManage')&&getComputedStyle(document.querySelector('#modelManage')).display!=='none'}; }"""))
    pg.close()
    print('CONSOLE_ERRORS', json.dumps(errors, ensure_ascii=False))
    b.close()
print('DONE')
