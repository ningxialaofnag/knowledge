import time
from cdp_lib import CDP
TITLE='标准用户全流程演练'
c=CDP(9223); c.events.clear()
c.ev("go('wiki', document.querySelector('.nav-item[data-page=wiki]'))")
c.wait("document.readyState==='complete' && !!document.querySelector('#v-wiki')",30)
time.sleep(2)
def text(): return c.ev("document.querySelector('#v-wiki').innerText") or ''
txt=text()
if TITLE not in txt:
    clicked=c.ev("""(()=>{const root=document.querySelector('#v-wiki'); if(!root)return 'no-root'; const b=[...root.querySelectorAll('button,a')].find(x=>x.offsetParent!==null && /进入/.test(x.innerText||'')); if(!b)return 'no-btn'; b.click(); return (b.innerText||'').trim()})()""")
    print('CLICKED',clicked,flush=True)
    time.sleep(3)
    for i in range(30):
        txt=text()
        if TITLE in txt: break
        time.sleep(1)
else:
    print('ALREADY_IN_LIBRARY',flush=True)
print('HAS_NEW_TITLE',TITLE in txt,'HAS_Q100',('Q100' in txt or '质量 100' in txt),'HAS_ID',('kbqa-fullflow-2070' in txt),flush=True)
print('TEXT',txt[:2200].replace('\n',' | '),flush=True)
print('ERRORS',c.errors()[-10:],flush=True)
c.screenshot(r'\\Mac\Home\kbwin-2068-gui\kbqa2070-wiki.png')
c.ws.close(); raise SystemExit(0 if TITLE in txt else 2)
