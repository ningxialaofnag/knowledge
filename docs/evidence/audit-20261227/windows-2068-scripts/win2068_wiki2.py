import time

from cdp_lib import CDP
c=CDP(); c.events.clear()
c.ev("go('wiki', document.querySelector('.nav-item[data-page=wiki]'))")
time.sleep(2)
clicked=c.ev("""(()=>{const root=document.querySelector('#v-wiki'); if(!root)return 'no-root'; const b=[...root.querySelectorAll('button,a')].find(x=>x.offsetParent!==null && /进入/.test(x.innerText||'')); if(!b)return 'no-btn'; b.click(); return (b.innerText||'').trim()})()""")
print('CLICKED',clicked,flush=True)
time.sleep(3)
txt=c.ev("document.querySelector('#v-wiki').innerText")
print('AFTER_CLICK',txt[:1800].replace('\n',' | '),flush=True)
print('HAS_NEW_TITLE','夜间机房应急演练规定' in txt,flush=True)
# try select if a list item exists, otherwise report
c.screenshot(r'\\Mac\Home\kbwin-2068-gui\win2068-wiki.png')
print('ERR',c.errors()[-5:])
c.ws.close()
raise SystemExit(0 if '夜间机房应急演练规定' in txt else 2)
