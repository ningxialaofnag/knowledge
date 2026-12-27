import time
from cdp_lib import CDP
c=CDP(); c.events.clear()
print('BEFORE_URL',c.ev('location.href'),flush=True)
c.ev("go('wiki', document.querySelector('.nav-item[data-page=wiki]'))")
time.sleep(4)
print('VWIKI_EXISTS',c.ev("!!document.querySelector('#v-wiki')"),flush=True)
print('BODY',c.ev("document.body.innerText.slice(0,2500)").replace('\n',' | '),flush=True)
print('KP',c.ev("fetch('/api/kpages?limit=100').then(r=>r.text()).then(t=>t.slice(0,500))"),flush=True)
print('ERR',c.errors()[-10:])
c.ws.close()
