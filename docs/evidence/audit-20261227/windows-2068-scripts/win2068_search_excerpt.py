import json, time
from cdp_lib import CDP
c=CDP(); c.events.clear()
c.cmd('Page.reload', {'ignoreCache': True})
c.wait("document.readyState==='complete' && !!document.querySelector('.nav-item[data-page=search]')",40)
time.sleep(2)
c.ev("go('search', document.querySelector('.nav-item[data-page=search]'))")
time.sleep(1)
q='蓝鲸七号'
c.ev("(()=>{const el=document.getElementById('q'); el.value=%s; el.dispatchEvent(new Event('input',{bubbles:true})); doSearch(); return 'started'})()" % json.dumps(q,ensure_ascii=False))
txt=''
for i in range(30):
    time.sleep(1)
    txt=c.ev("document.getElementById('sres').innerText")
    if txt and '混合检索中' not in txt and '正在' not in txt: break
print('QUERY',q,'seconds',i+1,'has_doc',('win2068-night-drill.docx' in txt),'has_phrase',(q in txt),'chars',len(txt),flush=True)
print('TEXT',txt.replace('\n',' | ')[:1500],flush=True)
print('HAS_MARK', c.ev("!!document.querySelector('#sres mark.result-mark')"),flush=True)
print('ERR',c.errors()[-5:],flush=True)
c.screenshot(r'\\Mac\Home\kbwin-2068-gui\win2068-search-excerpt-fixed.png')
c.ws.close()
raise SystemExit(0 if 'win2068-night-drill.docx' in txt and q in txt else 2)
