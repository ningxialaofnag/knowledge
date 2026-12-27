import time
from cdp_lib import CDP
c=CDP(); c.events.clear()
c.ev("go('wiki', document.querySelector('.nav-item[data-page=wiki]'))")
c.wait("document.querySelector('#v-wiki') && document.querySelector('#v-wiki').innerText.includes('夜间机房应急演练规定')",45)
time.sleep(2)
txt=c.ev("document.querySelector('#v-wiki').innerText")
print('HAS_NEW_TITLE', '夜间机房应急演练规定' in txt, 'HAS_QUALITY', '100' in txt, flush=True)
print(txt[:2500].replace('\n',' | '),flush=True)
print('ERR',c.errors()[-5:])
c.screenshot(r'\\Mac\Home\kbwin-2068-gui\win2068-wiki.png')
c.ws.close()
raise SystemExit(0 if '夜间机房应急演练规定' in txt else 2)
