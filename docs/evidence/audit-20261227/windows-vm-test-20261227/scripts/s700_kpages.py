import json,time
from cdp_lib import CDP
c=CDP()
def kp():
    return json.loads(c.ev("fetch('/api/kpages?limit=30').then(r=>r.text())"))
b=kp(); print('BEFORE_KP',b['total'],flush=True)
c.ev("go('settings', document.querySelector('.nav-item[data-page=settings]'))")
time.sleep(1)
clicked=c.ev("""(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.offsetParent!==null && (x.getAttribute('onclick')||'').includes("runTask('gen_kpages'")); if(!b)return false; b.click(); return b.innerText.trim()})()""")
print('CLICKED',clicked)
print('TOAST',c.ev("[...document.querySelectorAll('.toast')].map(x=>x.innerText.trim()).join(' | ')"))
seen=None
for i in range(75):
    time.sleep(2)
    cur=kp(); pages=cur.get('pages',[])
    key=(cur.get('total'), [(p.get('source'),(p.get('quality') or {}).get('score')) for p in pages])
    if key!=seen:
        print('T+%ds'%((i+1)*2),'total=',cur.get('total'),'sources=',[p.get('source') for p in pages],flush=True); seen=key
    if cur.get('total',0)>b['total']:
        print('KPAGE_NEW_OK',cur['total'],flush=True); break
else:
    print('KPAGE_TIMEOUT',flush=True)
print('FINAL',json.dumps([{'id':p.get('id'),'title':p.get('title'),'source':p.get('source'),'score':(p.get('quality') or {}).get('score')} for p in kp().get('pages',[])],ensure_ascii=False))
print('TASK',c.ev("fetch('/api/task_status').then(r=>r.text())")[:600])
print('ERR',c.errors()[-5:])
c.screenshot(r'\\Mac\Home\kbwin-2064-gui\s700-kpages.png')
c.ws.close()
