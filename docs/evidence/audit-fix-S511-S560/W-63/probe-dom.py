from playwright.sync_api import sync_playwright
CH='/Users/kevin/Library/Caches/ms-playwright/chromium-1208/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing'
B='http://127.0.0.1:18765'
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=CH)
    ctx=b.new_context(viewport={'width':1440,'height':900})
    pg=ctx.new_page()
    pg.goto(B+'/?page=dash', wait_until='domcontentloaded'); pg.wait_for_timeout(2800)
    print('highlight', pg.evaluate("() => {const a=document.querySelector('.side .nav-item.active:not(.primary)'); if(!a) return null; const cs=getComputedStyle(a); return {label:a.getAttribute('aria-label'), bgImage:cs.backgroundImage, bgColor:cs.backgroundColor, bgPos:cs.backgroundPosition, color:cs.color, cls:a.className}}"))
    print('navitems', pg.evaluate("() => [...document.querySelectorAll('.side .nav-item')].filter(e=>getComputedStyle(e).display!=='none').map(e=>[e.getAttribute('aria-label'),e.dataset.page])"))
    pg.click('.side .nav-item[data-page="settings"]'); pg.wait_for_timeout(1200)
    print('settoc', pg.evaluate("() => ({n:document.querySelectorAll('#setToc .set-toc-item').length, active:document.querySelector('#setToc .set-toc-item.active')?.dataset.sec, panels:document.querySelectorAll('#v-settings .set-panel').length, on:document.querySelector('#v-settings .set-panel.on')?.getAttribute('data-sec'), title:document.querySelector('#pageTitle')?.textContent})"))
    pg.click('#setToc .set-toc-item[data-sec="agent_model"]'); pg.wait_for_timeout(500)
    print('afterClick', pg.evaluate("() => ({active:document.querySelector('#setToc .set-toc-item.active')?.dataset.sec, on:[...document.querySelectorAll('#v-settings .set-panel.on')].map(p=>p.dataset.sec), aria:document.querySelector('#setToc .set-toc-item[data-sec=\"agent_model\"]')?.getAttribute('aria-current')})"))
    pg.click('#setToc .set-toc-item[data-sec="general"]'); pg.wait_for_timeout(300)
    print('back', pg.evaluate("() => document.querySelector('#setToc .set-toc-item.active')?.dataset.sec"))
    # 1024 viewport labels
    ctx2=b.new_context(viewport={'width':1024,'height':768}); pg2=ctx2.new_page(); pg2.goto(B+'/?page=settings',wait_until='domcontentloaded'); pg2.wait_for_timeout(2500)
    print('1024', pg2.evaluate("() => ({items:[...document.querySelectorAll('.side .nav-item')].filter(e=>getComputedStyle(e).display!=='none').map(e=>e.getAttribute('aria-label')), toc:document.querySelectorAll('#setToc .set-toc-item').length})"))
    ctx.close(); ctx2.close(); b.close()
