import json,time
from cdp_lib import CDP
c=CDP()
c.ev("document.querySelector('.nav-item[data-page=\"docs\"]').click()")
c.wait("!!(document.querySelector('#docsFrame').contentDocument && document.querySelector('#docsFrame').contentDocument.getElementById('docsTabUpload'))",30)
c.ev("document.querySelector('#docsFrame').contentDocument.getElementById('docsTabUpload').click()")
c.wait("!!document.querySelector('#docsFrame').contentDocument.getElementById('fsFileInput')",30)
path=r'C:\kbwin-2064-gui\s699-设备巡检制度.txt'
UI = "(()=>{const d=document.querySelector('#docsFrame').contentDocument; const g=id=>d.getElementById(id)?d.getElementById(id).textContent.trim():null; return JSON.stringify({title:g('upTitle'),pct:g('upPct'),eta:g('upEta'),count:g('upCount'),log:g('upLog'),files:d.getElementById('fsFileInput').files.length})})()"
print('BEFORE', c.ev(UI))
obj=c.ev_object("document.querySelector('#docsFrame').contentDocument.getElementById('fsFileInput')")
print('OBJ', bool(obj))
print('SET', c.cmd('DOM.setFileInputFiles', {'files':[path], 'objectId':obj}))
time.sleep(3)
info=c.ev(UI)
print('AFTER_SET', info)
if '"title":"上传"' in info and '"files":0' in info:
    print('DISPATCH', c.ev("(()=>{const d=document.querySelector('#docsFrame').contentDocument; d.getElementById('fsFileInput').dispatchEvent(new Event('change',{bubbles:true})); return 'dispatched'})()"))
    time.sleep(2)
    info=c.ev(UI)
    print('AFTER_CHANGE', info)
for i in range(60):
    time.sleep(1)
    info=c.ev(UI)
    if '"title":"上传完成"' in info or '"title":"上传中断"' in info or '"title":"已取消"' in info:
        break
print('FINAL_UP', info)
time.sleep(4)
print('TEXT', c.ev("document.querySelector('#docsFrame').contentDocument.body.innerText.slice(0,3000)"))
try:
    print('STATUS', c.ev("fetch('/api/settings/status').then(r=>r.text())")[:1500])
    print('DOCS', c.ev("fetch('/api/doc_inventory?page_size=10').then(r=>r.text())")[:2500])
except Exception as e:
    print('STATUS_ERR', str(e)[:200])
c.screenshot(r'\\Mac\Home\kbwin-2064-gui\s699-after-upload.png')
print('ERR',c.errors()[-10:])
c.ws.close()
