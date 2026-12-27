"""Read-only CDP diagnostic #2: fresh-root shell at default width vs forced 1028 width."""
import json
import sys
import time
import urllib.request

from websocket import create_connection

PORT = 9224
OUT = r'\\Mac\Home\kbwin-2068-gui'


def get_rows():
    with urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=5) as r:
        return json.loads(r.read().decode('utf-8'))


rows = get_rows()
print('ROWS', json.dumps([{k: x.get(k) for k in ('id', 'type', 'url', 'title')} for x in rows],
                         ensure_ascii=False)[:1500], flush=True)
row = None
for r in rows:
    if r.get('type') == 'page' and str(r.get('url', '')).startswith('http'):
        row = r
        break
if not row:
    print('NO_PAGE_TARGET')
    sys.exit(2)

ws = create_connection(row['webSocketDebuggerUrl'], timeout=60)
seq = 0
events = []


def cmd(method, params=None):
    global seq
    seq += 1
    i = seq
    ws.send(json.dumps({'id': i, 'method': method, 'params': params or {}}))
    end = time.time() + 90
    while time.time() < end:
        msg = json.loads(ws.recv())
        if msg.get('id') == i:
            if 'error' in msg:
                raise RuntimeError('%s: %s' % (method, msg['error']))
            return msg.get('result', {})
        events.append(msg)
    raise TimeoutError(method)


for m in ('Runtime.enable', 'Page.enable', 'Log.enable', 'Network.enable'):
    cmd(m)


def ev(expr, await_promise=True):
    try:
        r = cmd('Runtime.evaluate', {'expression': expr, 'returnByValue': True,
                                      'awaitPromise': await_promise, 'userGesture': True})
    except Exception as exc:
        return '__EV_ERROR__ %s' % exc
    if r.get('exceptionDetails'):
        return '__EXCEPTION__ ' + json.dumps(r['exceptionDetails'])[:500]
    return r['result'].get('value')


JS_SNAP = r'''(() => {
  const q = (s) => document.querySelectorAll(s).length;
  const st = (s) => { const e = document.querySelector(s); if (!e) return null;
    const c = getComputedStyle(e); const r = e.getBoundingClientRect();
    return {display:c.display, visibility:c.visibility, opacity:c.opacity,
            transform:c.transform, w:Math.round(r.width), h:Math.round(r.height),
            top:Math.round(r.top), left:Math.round(r.left), overflow:c.overflow}; };
  return {
    tag: __TAG__, href: location.href, title: document.title, ready: document.readyState,
    inner: [window.innerWidth, window.innerHeight], outer: [window.outerWidth, window.outerHeight],
    dpr: devicePixelRatio,
    html_len: document.documentElement.outerHTML.length,
    body_len: (document.body.innerText || '').length,
    body_text: (document.body.innerText || '').slice(0, 400),
    counts: {nav_item:q('.nav-item'), side:q('.side'), nav:q('.nav'), logo:q('.logo'),
             topbar:q('.topbar'), view:q('.view'), agentFrame:q('#agentFrame'),
             docsFrame:q('#docsFrame'), script:q('script'), link:q('link')},
    styles: {side:st('.side'), nav:st('.nav'), logo:st('.logo'), topbar:st('.topbar'),
             app:st('.app'), main:st('.main'), content:st('#contentArea'),
             agentFrame:st('#agentFrame')},
    body_children: [...document.body.children].map(e => e.tagName + '#' + e.id + '.' + (typeof e.className === 'string' ? e.className : '')).slice(0, 60)
  };
})()'''


def snap(tag):
    value = ev(JS_SNAP.replace('__TAG__', json.dumps(tag)))
    text = json.dumps(value, ensure_ascii=False)
    print('SNAP', tag, text[:3000], flush=True)
    return value


def errs():
    out = []
    for m in events:
        meth = m.get('method', '')
        if meth == 'Runtime.exceptionThrown':
            out.append('EXC ' + json.dumps(m.get('params', {}), ensure_ascii=False)[:400])
        elif meth == 'Log.entryAdded':
            e = m.get('params', {}).get('entry', {})
            if e.get('level') in ('error', 'warning'):
                out.append('LOG %s %s' % (e.get('level'), str(e.get('text'))[:300]))
        elif meth == 'Runtime.consoleAPICalled':
            p = m.get('params', {})
            if p.get('type') in ('error', 'warning'):
                out.append('CONSOLE %s %s' % (p.get('type'), json.dumps(p.get('args', []))[:300]))
        elif meth == 'Network.loadingFailed':
            out.append('NETFAIL ' + json.dumps(m.get('params', {}))[:300])
        elif meth == 'Network.responseReceived':
            resp = m.get('params', {}).get('response', {})
            if resp.get('status', 200) >= 400:
                out.append('HTTP %s %s' % (resp.get('status'), resp.get('url')))
    return out


a = snap('default_now')
print('ERRS_A', json.dumps(errs()[:20], ensure_ascii=False)[:2000], flush=True)

# Force the viewport that the GitHub-hosted runner produced (1028 x 749).
cmd('Emulation.setDeviceMetricsOverride', {'width': 1028, 'height': 749,
                                           'deviceScaleFactor': 1, 'mobile': False})
time.sleep(2)
b = snap('emulated_1028')
print('ERRS_B', json.dumps(errs()[-20:], ensure_ascii=False)[:2000], flush=True)

cmd('Page.reload', {'ignoreCache': True})
for i in range(8):
    time.sleep(2)
    ready = ev('document.readyState')
    bl = ev("(document.body.innerText || '').length")
    n = ev("document.querySelectorAll('.nav-item').length")
    print('AFTER_RELOAD', i, ready, n, bl, flush=True)
c = snap('emulated_1028_reloaded')
print('ERRS_C', json.dumps(errs()[-20:], ensure_ascii=False)[:2000], flush=True)

# back to a wide viewport, reload once more
cmd('Emulation.setDeviceMetricsOverride', {'width': 1280, 'height': 800,
                                           'deviceScaleFactor': 1, 'mobile': False})
time.sleep(2)
d = snap('emulated_1280')
try:
    cmd('Page.reload', {'ignoreCache': True})
    time.sleep(5)
except Exception as exc:
    print('RL1280_ERR', exc)
e = snap('emulated_1280_reloaded')
print('ERRS_E', json.dumps(errs()[-20:], ensure_ascii=False)[:2000], flush=True)
print('DIAG2_DONE', flush=True)
