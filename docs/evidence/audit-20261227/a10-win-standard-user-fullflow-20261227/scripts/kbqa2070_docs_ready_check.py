import time, json
from cdp_lib import CDP
c=CDP(9223); c.events.clear()
c.ev("go('docs', document.querySelector('.nav-item[data-page=\"docs\"]'))")
c.wait("!!(document.querySelector('#docsFrame').contentDocument && document.querySelector('#docsFrame').contentDocument.readyState==='complete' && typeof document.querySelector('#docsFrame').contentWindow.docsTab==='function')", 45)
print('READY', c.ev("(()=>{const d=document.querySelector('#docsFrame').contentDocument;return {state:d.readyState, docsTab:typeof document.querySelector('#docsFrame').contentWindow.docsTab, active:d.querySelector('.docs-tab.active')?.innerText.trim()}})()"), flush=True)
print('CLICK', c.ev("(()=>{try{const d=document.querySelector('#docsFrame').contentDocument;d.getElementById('docsTabUpload').click();return 'OK:'+d.querySelector('.docs-tab.active').id}catch(e){return 'ERR:'+e}})()"), flush=True)
time.sleep(2); c.pump(1)
errs=c.errors(); print('ERRORS_N',len(errs),flush=True)
for e in errs: print(e,flush=True)
print('ACTIVE', c.ev("document.querySelector('#docsFrame').contentDocument.querySelector('.docs-tab.active').innerText.trim()"), flush=True)
c.ws.close()
