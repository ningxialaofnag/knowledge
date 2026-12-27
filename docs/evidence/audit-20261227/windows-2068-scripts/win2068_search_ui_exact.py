import json, time
from cdp_lib import CDP
c=CDP(); c.events.clear()
c.ev("go('search', document.querySelector('.nav-item[data-page=search]'))")
time.sleep(1)
for q in ['蓝鲸七号','蓝鲸','每周五']:
    c.ev("(()=>{const el=document.getElementById('q'); el.value=%s; el.dispatchEvent(new Event('input',{bubbles:true})); doSearch(); return 'started'})()" % json.dumps(q,ensure_ascii=False))
    txt=''
    for i in range(30):
        time.sleep(1)
        txt=c.ev("document.getElementById('sres').innerText")
        if txt and '混合检索中' not in txt and '正在' not in txt: break
    print('QUERY',q,'seconds',i+1,'has_doc',('win2068-night-drill.docx' in txt),'has_phrase',(q in txt),'has_李晨',('李晨' in txt),'chars',len(txt),flush=True)
    print('TEXT',txt.replace('\n',' | ')[:1600],flush=True)
print('ERRORS',c.errors()[-5:],flush=True)
c.screenshot(r'\\Mac\Home\kbwin-2068-gui\win2068-search-exact-after-fix.png')
c.ws.close()
