import os, json
from playwright.sync_api import sync_playwright
BASE='http://127.0.0.1:18765'
C=os.path.expanduser('~/Library/Caches/ms-playwright/chromium-1208/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing')
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=C,args=['--no-sandbox'])
    ctx=b.new_context(viewport={'width':1440,'height':900}); pg=ctx.new_page()
    pg.goto(BASE+'/?page=agent', wait_until='domcontentloaded'); pg.wait_for_timeout(3500)
    print('agent frames:', [(f.url[:120]) for f in pg.frames])
    for f in pg.frames:
        if f != pg.main_frame:
            try: print('  frame input?', f.evaluate("() => ({input: !!document.querySelector('#input'), matBtn: !!document.querySelector('#matBtn'), matPanel: !!document.querySelector('#matPanel'), embed: document.documentElement.classList.contains('embed')})"))
            except Exception as e: print('  frame err', e)
    print('iframe src:', pg.evaluate("() => {const f=document.querySelector('#agentFrame'); return f? f.getAttribute('src'):null}"))
    # nav
    print('nav items:', pg.evaluate("() => [...document.querySelectorAll('.side .nav-item')].map(e=>({label:e.getAttribute('aria-label'), active:e.classList.contains('active'), primary:e.classList.contains('primary')}))"))
    print('indicator:', pg.evaluate("() => {const e=document.querySelector('#navIndicator'); if(!e)return null; const cs=getComputedStyle(e), r=e.getBoundingClientRect(); const a=document.querySelector('.side .nav-item.active'); const ar=a?a.getBoundingClientRect():null; return {cls:e.className, opacity:cs.opacity, img:cs.backgroundImage, rect:[r.x,r.y,r.width,r.height], active: a?a.getAttribute('aria-label'):null, activeRect: ar?[ar.x,ar.y,ar.width,ar.height]:null, activeBg: a?getComputedStyle(a).backgroundColor:null, activeImg:a?getComputedStyle(a).backgroundImage:null, activeColor:a?getComputedStyle(a).color:null}}"))
    for label in ['语义检索','文档管理','Wiki知识','知识图谱','对话记录','评估优化','系统设置']:
        el = pg.query_selector(f'.side .nav-item[aria-label="{label}"]')
        if not el: print('hover MISSING', label); continue
        el.hover(); pg.wait_for_timeout(320)
        print('hover', label, el.evaluate("e => getComputedStyle(e).backgroundColor"))
    a = pg.query_selector('.side .nav-item.active')
    if a:
        a.hover(); pg.wait_for_timeout(350)
        print('active hovered:', pg.evaluate("() => {const a=document.querySelector('.side .nav-item.active'); const i=document.querySelector('#navIndicator'); const acs=getComputedStyle(a), ics=i?getComputedStyle(i):null; return {label:a.getAttribute('aria-label'), bg:acs.backgroundColor, img:acs.backgroundImage, color:acs.color, ind: i?{opacity:ics.opacity,img:ics.backgroundImage, cls:i.className}:null}}"))
    # docs at 390
    ctx2=b.new_context(viewport={'width':390,'height':844}); pg2=ctx2.new_page()
    pg2.goto(BASE+'/?page=docs', wait_until='domcontentloaded'); pg2.wait_for_timeout(5000)
    print('docs frames:', [(f.url[:160]) for f in pg2.frames])
    for f in pg2.frames:
        if f == pg2.main_frame: continue
        try:
            print(' docs frame ids/buttons:', f.evaluate("""() => ({ids: [...document.querySelectorAll('[id]')].map(e=>e.id).filter(x=>/doc|dir|tree|tab|seg|upload|article|cat/i.test(x)).slice(0,80), texts: [...document.querySelectorAll('button,[role=tab]')].map(e=>(e.innerText||'').trim()).filter(Boolean).slice(0,40), emb: document.documentElement.classList.contains('embed')})"""))
        except Exception as e: print(' docs frame err', e)
    print('docs main visible:', pg2.evaluate("() => ({frame: !!document.querySelector('#docsFrame'), frameSrc: document.querySelector('#docsFrame')?.getAttribute('src'), vis: document.querySelector('#v-docs .page-head') ? getComputedStyle(document.querySelector('#v-docs .page-head')).display : null, overflow: document.documentElement.scrollWidth - innerWidth})"))
    b.close()
