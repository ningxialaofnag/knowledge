import json,time
from cdp_lib import CDP
c=CDP()
c.ev("document.querySelector('.nav-item[data-page=\"docs\"]').click()")
c.wait("!!(document.querySelector('#docsFrame').contentDocument && document.querySelector('#docsFrame').contentDocument.getElementById('docsTabUpload'))",30)
c.ev("document.querySelector('#docsFrame').contentDocument.getElementById('docsTabUpload').click()")
c.wait("!!document.querySelector('#docsFrame').contentDocument.getElementById('fsFileInput')",30)
def inv():
    return json.loads(c.ev("fetch('/api/doc_inventory?page_size=50').then(r=>r.text())"))
b=inv(); print('BEFORE',b['total'],[(x['name'],x['status']) for x in b['list']])
path=r'C:\kbwin-2064-gui\s699-设备巡检制度.docx'
obj=c.ev_object("document.querySelector('#docsFrame').contentDocument.getElementById('fsFileInput')")
print('SET', c.cmd('DOM.setFileInputFiles', {'files':[path], 'objectId':obj}))
seen=False
for i in range(25):
    time.sleep(2)
    cur=inv()
    if cur['total']>b['total']:
        seen=True
        print('AFTER',cur['total'],[(x['name'],x['status']) for x in cur['list']])
        break
print('SEEN',seen)
time.sleep(3)
print('UI',c.ev("(()=>{const d=document.querySelector('#docsFrame').contentDocument;return JSON.stringify({title:(d.getElementById('upTitle')||{}).textContent,eta:(d.getElementById('upEta')||{}).textContent,log:(d.getElementById('upLog')||{}).textContent})})()"))
c.screenshot(r'\\Mac\Home\kbwin-2064-gui\s699-docx-uploaded.png')
print('ERR',c.errors()[-10:])
c.ws.close()
