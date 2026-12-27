import json,time
from cdp_lib import CDP
c=CDP()
c.ev("document.querySelector('.nav-item[data-page=\"docs\"]').click()")
c.wait("!!(document.querySelector('#docsFrame').contentDocument && document.querySelector('#docsFrame').contentDocument.getElementById('docsTabUpload'))",30)
c.ev("document.querySelector('#docsFrame').contentDocument.getElementById('docsTabUpload').click()")
c.wait("!!document.querySelector('#docsFrame').contentDocument.getElementById('fsFileInput')",30)
def inv():
    return json.loads(c.ev("fetch('/api/doc_inventory?page_size=50').then(r=>r.text())"))
b=inv(); print('BEFORE',b['total'],[(x['name'],x['status']) for x in b['list']],flush=True)
path=r'C:\kbwin-2064-gui\s700-设备巡检补充规定.md'
obj=c.ev_object("document.querySelector('#docsFrame').contentDocument.getElementById('fsFileInput')")
c.cmd('DOM.setFileInputFiles', {'files':[path], 'objectId':obj})
name='s700-设备巡检补充规定.md'
seen=None
for i in range(100):
    time.sleep(2)
    cur=inv()
    row=next((x for x in cur['list'] if x['name']==name),None)
    key=None if row is None else (row['status'],row['compiled'],row['ingested'],bool(row.get('kpage')),row.get('status_note'))
    if key!=seen:
        print('T+%02ds'%((i+1)*2),key,flush=True); seen=key
    if row and row['status']=='completed' and row['ingested']:
        print('AUTO_INGEST_OK total=%d'%cur['total'],flush=True)
        break
else:
    print('AUTO_INGEST_TIMEOUT',flush=True)
print('FINAL',json.dumps({k:row.get(k) for k in ('name','status','status_note','compiled','ingested','kpage','progress')} if row else None,ensure_ascii=False))
print('INGEST_STATUS',c.ev("fetch('/api/ingest/status').then(r=>r.text())"))
print('ERR',c.errors()[-5:])
c.screenshot(r'\\Mac\Home\kbwin-2064-gui\s700-auto-ingest.png')
c.ws.close()
