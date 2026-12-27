import json, time
from cdp_lib import CDP
c=CDP(); c.events.clear()
c.ev("go('search', document.querySelector('.nav-item[data-page=search]'))")
time.sleep(1)
q='WIN2068-FLOW 夜间机房应急演练的唯一口令是什么？负责人是谁？'
c.ev("(()=>{const el=document.getElementById('q'); el.value=%s; el.dispatchEvent(new Event('input',{bubbles:true})); doSearch(); return 'started'})()" % json.dumps(q,ensure_ascii=False))
txt=''
for i in range(60):
    time.sleep(1)
    txt=c.ev("document.getElementById('sres').innerText")
    if txt and '混合检索中' not in txt and '正在' not in txt and '检索中' not in txt: break
print('AFTER_SECONDS',i+1)
print('HAS_NEW_SOURCE', 'win2068-night-drill.docx' in txt, 'HAS_TITLE', '夜间机房应急演练规定' in txt)
print('HAS_PHRASE', '蓝鲸七号' in txt, 'HAS_OWNER', '李晨' in txt)
print('RESULT_TEXT_BEGIN')
print(txt[:4000])
print('RESULT_TEXT_END')
print('ERR',c.errors()[-5:])
c.screenshot(r'\\Mac\Home\kbwin-2068-gui\win2068-search-result.png')
c.ws.close()
ok=('win2068-night-drill.docx' in txt) and ('蓝鲸七号' in txt) and ('李晨' in txt)
raise SystemExit(0 if ok else 2)
