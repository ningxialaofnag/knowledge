import json,time
from cdp_lib import CDP
c=CDP()
c.ev("go('search', document.querySelector('.nav-item[data-page=search]'))")
time.sleep(1)
q='机房温度达到 30 摄氏度时值班员要做什么？'
c.ev("(()=>{const el=document.getElementById('q'); el.value=%s; el.dispatchEvent(new Event('input',{bubbles:true})); doSearch(); return 'started'})()" % json.dumps(q,ensure_ascii=False))
txt=''
for i in range(40):
    time.sleep(1)
    txt=c.ev("document.getElementById('sres').innerText")
    if txt and '混合检索中' not in txt and '检索失败' not in txt: break
print('AFTER_SECONDS',i+1)
print(txt[:3000])
print('HAS_NEW_DOC', 's700-设备巡检补充规定.md' in txt, 'HAS_30DEG', '30' in txt and '值班长' in txt)
print('ERR',c.errors()[-5:])
c.screenshot(r'\\Mac\Home\kbwin-2064-gui\s700-search-result.png')
c.ws.close()
