import json,time
from cdp_lib import CDP
c=CDP()
c.ev("go('settings', document.querySelector('.nav-item[data-page=settings]'))")
time.sleep(1)
clicked=c.ev("""(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.offsetParent!==null && (x.getAttribute('onclick')||'').includes("runTask('compile_docs'")); if(!b)return false; b.click(); return {t:b.innerText.trim(), onclick:b.getAttribute('onclick')}})()""")
print('CLICKED', clicked)
time.sleep(2)
print('TOAST', c.ev("[...document.querySelectorAll('.toast')].map(x=>x.innerText.trim()).join(' | ')"))
JS="""(async()=>{const j=async u=>{try{return await (await fetch(u)).json()}catch(e){return {__err:String(e)}}}; const [s,t,n,k,d]=await Promise.all([j('/api/settings/status'),j('/api/task_status'),j('/api/nebula/meta'),j('/api/kpages?limit=3'),j('/api/doc_inventory?page_size=10')]);
return JSON.stringify({inv:s.inventory, run:s.running_tasks, task:t.tasks, graph:{nodes:n.nodes,edges:n.edges}, kp:{total:k.total,pages:(k.pages||[]).map(p=>({id:p.id,title:p.title,source:p.source,quality:p.quality}))}, docs:(d.list||[]).map(x=>({name:x.name,status:x.status,compiled:x.compiled,ingested:x.ingested,kpage:x.kpage,progress:x.progress}))})})()"""
seen=False
for i in range(70):
    time.sleep(4)
    raw=c.ev(JS)
    try: st=json.loads(raw)
    except Exception: print('BAD',raw[:300]); continue
    task=st.get('task',{}).get('compile_docs') or {}
    print('POLL', (i+1)*4, 'alive=',task.get('alive'),'inv=',st.get('inv',{}).get('counts'),'kp=',st.get('kp',{}).get('total'),'graph=',st.get('graph'),'docs=',st.get('docs'))
    if task.get('alive'): seen=True
    if (seen and task.get('alive') is False) or st.get('docs') and any(x.get('status')=='completed' for x in st.get('docs',[])):
        break
print('FINAL_RAW', c.ev(JS)[:4000])
print('SETTINGS_TEXT', c.ev("document.querySelector('#v-settings').innerText.includes('任务已启动')"))
print('ERR',c.errors()[-10:])
c.screenshot(r'\\Mac\Home\kbwin-2064-gui\s699-after-compile.png')
c.ws.close()
