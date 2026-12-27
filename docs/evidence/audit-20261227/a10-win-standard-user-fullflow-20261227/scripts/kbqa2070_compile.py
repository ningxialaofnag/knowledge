import json, time
from cdp_lib import CDP
NAME='kbqa-fullflow-2070.txt'
c=CDP(9223); c.events.clear()
def state():
    return json.loads(c.ev("""(async()=>{const j=async u=>{try{return await (await fetch(u)).json()}catch(e){return {__err:String(e)}}}; const [i,t,k]=await Promise.all([j('/api/doc_inventory?page_size=200'),j('/api/task_status'),j('/api/kpages?limit=100')]); return JSON.stringify({inv:i,t:t.tasks||{},kp:k.total,pages:k.pages||[]})})()"""))
def row(s): return next((x for x in s['inv'].get('list',[]) if x.get('name')==NAME),None)
s0=state(); r=row(s0)
print('BEFORE',json.dumps({k:r.get(k) for k in ('name','status','compiled','ingested','kpage')} if r else None,ensure_ascii=False),'compiled_total=',sum(bool(x.get('compiled')) for x in s0['inv'].get('list',[])),'kp=',s0['kp'],flush=True)
if not r or not r.get('ingested'): raise SystemExit('new doc not ingested')
if r.get('compiled'): print('ALREADY_COMPILED',flush=True); raise SystemExit(0)
c.ev("go('settings', document.querySelector('.nav-item[data-page=settings]'))")
c.wait("document.readyState==='complete'",30)
c.wait("""!![...document.querySelectorAll('button')].find(x=>x.offsetParent!==null && (x.getAttribute('onclick')||'').includes("runTask('compile_docs'"))""",60)
print('SETTINGS_ONCLICK_COUNT', c.ev("""[...document.querySelectorAll('button')].filter(x=>(x.getAttribute('onclick')||'').includes("runTask('compile_docs'")).length"""),flush=True)
clicked=c.ev("""(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.offsetParent!==null && (x.getAttribute('onclick')||'').includes("runTask('compile_docs'")); if(!b)return false; b.click(); return b.innerText.trim()})()""")
print('CLICKED',clicked,flush=True)
time.sleep(1); print('TOAST',c.ev("[...document.querySelectorAll('.toast')].map(x=>x.innerText.trim()).join(' | ')"),flush=True)
seen=None; done=False; s=s0
for i in range(180):
    time.sleep(2)
    s=state(); r=row(s); t=s['t']; alive=(t.get('compile_docs') or {}).get('alive')
    key=(r.get('compiled'),r.get('status'),r.get('status_note'),sum(bool(x.get('compiled')) for x in s['inv'].get('list',[])),s['kp'],alive)
    if key!=seen:
        print('T+%03ds'%((i+1)*2),key,'new_kpage=',(r.get('kpage') or {}).get('title'),flush=True); seen=key
    if r and r.get('compiled'):
        time.sleep(2); s=state(); done=True; break
r=row(s)
print('FINAL_DONE',done,'compiled_total=',sum(bool(x.get('compiled')) for x in s['inv'].get('list',[])),'kp=',s['kp'],'task=',json.dumps(s['t'].get('compile_docs') or {},ensure_ascii=False),flush=True)
print('FINAL_ROW',json.dumps({k:r.get(k) for k in ('name','status','compiled','ingested','progress','status_note','kpage')} if r else None,ensure_ascii=False),flush=True)
print('ERRORS',c.errors()[-10:],flush=True)
c.screenshot(r'\\Mac\Home\kbwin-2068-gui\kbqa2070-after-compile.png')
c.ws.close(); raise SystemExit(0 if done else 2)
