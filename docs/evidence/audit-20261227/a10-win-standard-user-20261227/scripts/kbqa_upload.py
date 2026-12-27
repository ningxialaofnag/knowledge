import json
import time

from cdp_lib import CDP

NAME = 'kbqa-standard-user-a10.txt'
PATH = r'\\Mac\Home\kbwin-2068-gui\kbqa-standard-user-a10.txt'
c = CDP(9223)
c.events.clear()
c.ev("go('docs', document.querySelector('.nav-item[data-page=\"docs\"]'))")
c.wait("!!(document.querySelector('#docsFrame').contentDocument && document.querySelector('#docsFrame').contentDocument.getElementById('docsTabUpload'))", 30)
c.ev("document.querySelector('#docsFrame').contentDocument.getElementById('docsTabUpload').click()")
c.wait("!!document.querySelector('#docsFrame').contentDocument.getElementById('fsFileInput')", 30)


def inv():
    return json.loads(c.ev("fetch('/api/doc_inventory?page_size=200').then(r=>r.text())"))


b = inv()
print('BEFORE total=%d counts=%s' % (b.get('total'), b.get('counts')), flush=True)
if any(x.get('name') == NAME for x in b.get('list', [])):
    raise SystemExit('file already present: ' + NAME)
obj = c.ev_object("document.querySelector('#docsFrame').contentDocument.getElementById('fsFileInput')")
c.cmd('DOM.setFileInputFiles', {'files': [PATH], 'objectId': obj})
print('SUBMITTED', NAME, PATH, flush=True)
row = None
seen = None
ok = False
for i in range(90):
    time.sleep(2)
    cur = inv()
    row = next((x for x in cur.get('list', []) if x.get('name') == NAME), None)
    key = None if row is None else (row.get('status'), row.get('compiled'), row.get('ingested'), row.get('progress'), row.get('status_note'))
    if key != seen:
        print('T+%03ds' % ((i + 1) * 2), key, flush=True)
        seen = key
    if row and row.get('status') == 'completed' and row.get('ingested'):
        ok = True
        print('AUTO_INGEST_OK total=%d' % cur['total'], flush=True)
        break
print('FINAL', json.dumps({k: row.get(k) for k in ('name', 'status', 'status_note', 'compiled', 'ingested', 'progress', 'kpage')} if row else None, ensure_ascii=False), flush=True)
print('ERRORS', c.errors()[-10:], flush=True)
c.screenshot(r'\\Mac\Home\kbwin-2068-gui\a10-kbqa-after-upload.png')
c.ws.close()
raise SystemExit(0 if ok else 2)
