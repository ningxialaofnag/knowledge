import json
import time

from cdp_lib import CDP

c = CDP(9223)
c.events.clear()
c.ev("go('search', document.querySelector('.nav-item[data-page=search]'))")
c.wait("!!document.getElementById('q')", 30)
time.sleep(1)
for q in ['青松九号', '蓝鲸七号']:
    c.ev("(()=>{const el=document.getElementById('q'); el.value=%s; el.dispatchEvent(new Event('input',{bubbles:true})); doSearch(); return 'started'})()" % json.dumps(q, ensure_ascii=False))
    txt = ''
    for i in range(30):
        time.sleep(1)
        txt = c.ev("document.getElementById('sres').innerText") or ''
        if txt and '混合检索中' not in txt and '正在' not in txt and '检索中' not in txt:
            break
    print('QUERY', q, 'seconds', i + 1,
          'has_kbqa_doc', ('kbqa-standard-user-a10.txt' in txt),
          'has_phrase', (q in txt),
          'has_kevin_doc', ('win2068-night-drill.docx' in txt),
          'chars', len(txt), flush=True)
    print('TEXT', txt.replace('\n', ' | ')[:1600], flush=True)
print('ERRORS', c.errors()[-10:], flush=True)
print('SHOT', c.screenshot(r'\\Mac\Home\kbwin-2068-gui\a10-kbqa-search.png'), flush=True)
c.ws.close()
