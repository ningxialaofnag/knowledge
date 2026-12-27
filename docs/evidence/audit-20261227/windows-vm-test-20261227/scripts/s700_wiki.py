import json,time
from cdp_lib import CDP
c=CDP()
c.ev("go('wiki', document.querySelector('.nav-item[data-page=wiki]'))")
time.sleep(3)
print(c.ev("document.querySelector('#v-wiki').innerText.slice(0,2000)"))
print('HAS', c.ev("document.querySelector('#v-wiki').innerText.includes('设备巡检补充规定') && document.querySelector('#v-wiki').innerText.includes('设备巡检制度')"))
print('ERR',c.errors()[-5:])
c.screenshot(r'\\Mac\Home\kbwin-2064-gui\s700-wiki.png')
c.ws.close()
