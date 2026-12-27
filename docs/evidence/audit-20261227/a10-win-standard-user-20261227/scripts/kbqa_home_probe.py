import time

from cdp_lib import CDP

c = CDP(9223)
c.events.clear()
time.sleep(1)
c.pump(1)
print('TARGET', c.target.get('url'), c.target.get('title'), flush=True)
print('TITLE', c.ev('document.title'), flush=True)
body = c.ev('document.body.innerText') or ''
print('BODY_HAS_VERSION_2_0_69', '2.0.69' in body, flush=True)
nav = c.ev("[...document.querySelectorAll('.nav-item')].map(e=>({text:e.innerText.trim(),page:e.dataset.page,cls:e.className}))")
print('NAV', nav, flush=True)
print('BODY', body[:1400].replace('\n', ' | '), flush=True)
print('ERRORS', c.errors()[-10:], flush=True)
print('SHOT', c.screenshot(r'\\Mac\Home\kbwin-2068-gui\a10-kbqa-home.png'), flush=True)
c.ws.close()
