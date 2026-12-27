import json,time
from cdp_lib import CDP
c=CDP(9223); c.events.clear()
c.ev("go('search', document.querySelector('.nav-item[data-page=search]'))")
c.wait("!!document.getElementById('q') && document.querySelector('#q').offsetParent!==null",30)
time.sleep(1)
out=[]
for q in ['松风八号','WIN2070-USR-FLOW','夜间值守交接时间和地点','蓝鲸七号']:
    c.ev("(()=>{const el=document.getElementById('q'); el.value=%s; el.dispatchEvent(new Event('input',{bubbles:true})); doSearch(); return 'started'})()" % json.dumps(q, ensure_ascii=False))
    txt=''
    for i in range(45):
        time.sleep(1); txt=c.ev("document.getElementById('sres').innerText") or ''
        if txt and '混合检索中' not in txt and '正在' not in txt and '检索中' not in txt: break
    row={'query':q,'seconds':i+1,'text':txt,'has_doc':'kbqa-fullflow-2070.txt' in txt,'has_phrase':q in txt,'has_kevin_doc':'win2068-night-drill.docx' in txt}
    out.append(row)
    print('Q',out[-1]['query'].encode('unicode_escape').decode(),'sec',row['seconds'],'has_doc',row['has_doc'],'has_phrase',row['has_phrase'],'has_kevin_doc',row['has_kevin_doc'],'chars',len(txt),flush=True)
stats=c.ev("fetch('/api/stats').then(r=>r.text())")
inv=c.ev("fetch('/api/doc_inventory?page_size=200').then(r=>r.text())")
kp=c.ev("fetch('/api/kpages?limit=100').then(r=>r.text())")
result={'queries':out,'stats':json.loads(stats),'inventory':json.loads(inv),'kpages':json.loads(kp),'errors':c.errors()[-10:]}
open(r'\\Mac\Home\kbwin-2068-gui\kbqa2070-search-ui-after-s710.json','w',encoding='utf-8').write(json.dumps(result,ensure_ascii=False,indent=1))
print('STATS', {k:result['stats'].get(k) for k in ('docs','chunks','nodes','edges','compiled','kpages','index_sources')},flush=True)
print('ERRORS',len(c.errors()),flush=True)
print('SHOT',c.screenshot(r'\\Mac\Home\kbwin-2068-gui\kbqa2070-search-after-s710.png'),flush=True)
c.ws.close()
