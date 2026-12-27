import json, time
from cdp_lib import CDP

c=CDP(9223); c.events.clear(); time.sleep(1); c.pump(1)
print('TARGET', c.target.get('url'), flush=True)
print('TITLE', c.ev('document.title'), flush=True)
body=c.ev('document.body.innerText') or ''
print('BODY_HAS_VERSION_2_0_70', '2.0.70' in body, flush=True)
print('NAV', c.ev("[...document.querySelectorAll('.nav-item')].map(e=>e.dataset.page||e.innerText.trim())"), flush=True)
res=c.ev("""(async()=>{const j=async u=>{try{const r=await fetch(u);return {status:r.status,body:await r.text()}}catch(e){return {err:String(e)}}}; const out={}; for(const u of ['/api/about','/api/health','/api/stats','/api/doc_inventory?page_size=200','/api/kpages?limit=100','/api/update/status']){const r=await j(u); out[u]=r.err||r.body.slice(0,20000)} return JSON.stringify(out)})()""")
print('API', res, flush=True)
print('ERRORS', c.errors()[-10:], flush=True)
print('SHOT', c.screenshot(r'\\Mac\Home\kbwin-2068-gui\kbqa2070-home.png'), flush=True)
c.ws.close()
