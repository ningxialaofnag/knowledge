import json, time
from cdp_lib import CDP
NAME='kbqa-fullflow-2070.txt'
c=CDP(9223); c.events.clear()
def state():
    return json.loads(c.ev("""(async()=>{const j=async u=>{try{return await (await fetch(u)).json()}catch(e){return {__err:String(e)}}}; const [i,t,k]=await Promise.all([j('/api/doc_inventory?page_size=200'),j('/api/task_status'),j('/api/kpages?limit=100')]); return JSON.stringify({inv:i,t:t.tasks||{},kp:k.total,pages:k.pages||[]})})()"""))
b=state()
print('BEFORE kp=',b['kp'],'sources=',[p.get('source') for p in b['pages']], flush=True)
if any(p.get('source')==NAME for p in b['pages']):
    print('ALREADY_KPAGE', flush=True); raise SystemExit(0)
c.ev("go('settings', document.querySelector('.nav-item[data-page=settings]'))")
time.sleep(1)
clicked=c.ev("""(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.offsetParent!==null && (x.getAttribute('onclick')||'').includes("runTask('gen_kpages'")); if(!b)return false; b.click(); return b.innerText.trim()})()""")
print('CLICKED', clicked, flush=True)
print('TOAST', c.ev("[...document.querySelectorAll('.toast')].map(x=>x.innerText.trim()).join(' | ')"), flush=True)
seen=None; done=False; s=b
for i in range(160):
    time.sleep(2)
    s=state(); pages=s['pages']; key=(s['kp'],[(p.get('source'),(p.get('quality') or {}).get('score')) for p in pages])
    if key!=seen:
        print('T+%03ds'%((i+1)*2),'total=',s['kp'],'sources=',[p.get('source') for p in pages], flush=True); seen=key
    p=next((p for p in pages if p.get('source')==NAME),None)
    if p:
        print('NEW_PAGE', json.dumps({k:p.get(k) for k in ('id','title','source','category')}, ensure_ascii=False), 'quality=',p.get('quality'), flush=True); done=True; break
p=next((p for p in s['pages'] if p.get('source')==NAME),None)
r=next((x for x in s['inv'].get('list',[]) if x.get('name')==NAME),None)
print('FINAL_DONE',done,'total=',s['kp'],'task=',json.dumps(s['t'].get('gen_kpages') or {},ensure_ascii=False), flush=True)
print('FINAL_PAGE', json.dumps(p, ensure_ascii=False)[:3000], flush=True)
print('FINAL_ROW', json.dumps({k:r.get(k) for k in ('name','compiled','ingested','kpage')} if r else None, ensure_ascii=False), flush=True)
print('ERRORS', c.errors()[-10:], flush=True)
c.screenshot(r'\\Mac\Home\kbwin-2068-gui\kbqa2070-after-kpages.png')
c.ws.close(); raise SystemExit(0 if done else 2)
