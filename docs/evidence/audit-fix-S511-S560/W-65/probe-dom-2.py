import os
from playwright.sync_api import sync_playwright
BASE='http://127.0.0.1:18765'
C=os.path.expanduser('~/Library/Caches/ms-playwright/chromium-1208/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing')
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=C,args=['--no-sandbox'])
    ctx=b.new_context(viewport={'width':1440,'height':900}); pg=ctx.new_page()
    pg.goto(BASE+'/?page=dash', wait_until='domcontentloaded'); pg.wait_for_timeout(2500)
    print('dash active:', pg.evaluate("() => {const a=document.querySelector('.side .nav-item.active'); const i=document.querySelector('#navIndicator'); const r=a.getBoundingClientRect(), ir=i.getBoundingClientRect(); const cs=getComputedStyle(a), ics=getComputedStyle(i); return {label:a.getAttribute('aria-label'), primary:a.classList.contains('primary'), bg:cs.backgroundColor, img:cs.backgroundImage, color:cs.color, ind:{cls:i.className, opacity:ics.opacity, img:ics.backgroundImage, d:[r.x-ir.x,r.y-ir.y,r.width-ir.width,r.height-ir.height]}}}"))
    a = pg.query_selector('.side .nav-item.active')
    a.hover(); pg.wait_for_timeout(400)
    print('after hover active:', pg.evaluate("() => {const a=document.querySelector('.side .nav-item.active'); const i=document.querySelector('#navIndicator'); const r=a.getBoundingClientRect(), ir=i.getBoundingClientRect(); const cs=getComputedStyle(a), ics=getComputedStyle(i); return {label:a.getAttribute('aria-label'), bg:cs.backgroundColor, img:cs.backgroundImage, color:cs.color, ind:{cls:i.className, opacity:ics.opacity, img:ics.backgroundImage, d:[r.x-ir.x,r.y-ir.y,r.width-ir.width,r.height-ir.height]}}}"))
    ctx2=b.new_context(viewport={'width':390,'height':844}); pg2=ctx2.new_page()
    pg2.goto(BASE+'/?page=docs', wait_until='domcontentloaded'); pg2.wait_for_timeout(5000)
    fr=None
    for f in pg2.frames:
        if 'agent-settings' in f.url and 'embed=1' in f.url: fr=f
    print('docs frame found:', bool(fr))
    if fr:
        print('before:', fr.evaluate("() => ({dirs: !!document.querySelector('#docsTabDirs'), toggle: !!document.querySelector('#fsTreeToggle'), treeOpen: !!document.querySelector('.fs-wrap.tree-open'), paneDirsActive: (document.querySelector('#docsPaneDirs')||{}).className, embed: document.documentElement.classList.contains('embed'), bodyClass: document.body.className})"))
        fr.click('#docsTabDirs'); pg2.wait_for_timeout(700)
        print('after tab:', fr.evaluate("() => ({toggle: !!document.querySelector('#fsTreeToggle'), toggleVis: (()=>{const e=document.querySelector('#fsTreeToggle'); if(!e)return null; const r=e.getBoundingClientRect(); return [r.width,r.height, getComputedStyle(e).display]})(), treeOpen: !!document.querySelector('.fs-wrap.tree-open'), paneDirsActive: (document.querySelector('#docsPaneDirs')||{}).className, title: document.title})"))
        el = fr.query_selector('#fsTreeToggle')
        if el:
            el.click(); pg2.wait_for_timeout(600)
            print('after toggle:', fr.evaluate("() => ({treeOpen: !!document.querySelector('.fs-wrap.tree-open'), toggleAria: document.querySelector('#fsTreeToggle')?.getAttribute('aria-expanded'), panel: (()=>{const e=document.querySelector('#fsTreePanel'); if(!e)return null; const r=e.getBoundingClientRect(); return {w:Math.round(r.width),h:Math.round(r.height),x:Math.round(r.x)}})(), overflow: document.documentElement.scrollWidth-innerWidth})"))
        print('dark fn input:', fr.evaluate("() => ({mainFrame: window.frameElement ? true : false})"))
    b.close()
