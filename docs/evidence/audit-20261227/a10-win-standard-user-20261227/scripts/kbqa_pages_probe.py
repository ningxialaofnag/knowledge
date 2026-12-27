import time

from cdp_lib import CDP

c = CDP(9223)
c.events.clear()
for page in ['dash', 'docs', 'wiki', 'settings', 'env']:
    c.ev("go(%s)" % repr(page))
    time.sleep(2)
    body = c.ev('document.body.innerText') or ''
    print('PAGE', page, 'title', c.ev('document.title'), 'chars', len(body), 'version', '2.0.69' in body, flush=True)
    print('BODY', body[:300].replace('\n', ' | '), flush=True)
print('ERRORS', c.errors()[-20:], flush=True)
print('SHOT_DASH', c.screenshot(r'\\Mac\Home\kbwin-2068-gui\a10-kbqa-env.png'), flush=True)
c.ws.close()
