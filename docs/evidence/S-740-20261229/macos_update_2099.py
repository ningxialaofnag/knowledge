"""2.0.99 本机 macOS 桌面版升级：走应用内自升级 API（Gitee v2.0.99 发行版）。"""
import json
import time
import urllib.request

BASE = 'http://127.0.0.1:8765'
OUT = 'docs/evidence/S-740-20261229/macos-update-result.json'
TARGET = '2.0.99'
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
log = []


def logline(x):
    print(x, flush=True)
    log.append(str(x))


def req(method, path, body=None, timeout=20):
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={'Accept': 'application/json', 'Content-Type': 'application/json',
                 'X-Requested-With': 'kb-update', 'X-KB-Shell': '1'})
    with opener.open(r, timeout=timeout) as resp:
        raw = resp.read()
        return resp.status, (json.loads(raw) if raw else None)


def get(path, timeout=15):
    try:
        return req('GET', path, timeout=timeout)[1]
    except Exception as e:
        return {'_error': type(e).__name__ + ': ' + str(e)[:100]}


res = {'steps': log}
try:
    pre = get('/api/about')
    res['pre_about'] = pre
    logline('PRE_ABOUT ' + str({k: pre.get(k) for k in ('version', 'commit', 'ok')}))
    ps = get('/api/update/status')
    res['pre_update_status'] = ps
    logline('PRE_UPDATE ' + str({k: (ps.get('check') or {}).get(k)
                                  for k in ('state', 'latest_version', 'current_version')}))
    st = req('POST', '/api/update/check', {})[1]
    logline('CHECK ' + str(st))
    deadline = time.time() + 120
    latest = ''
    while time.time() < deadline:
        time.sleep(2)
        s = get('/api/update/status')
        ck = s.get('check') or {}
        latest = str(ck.get('latest_version') or '')
        if latest == TARGET and ck.get('can_apply'):
            res['checked_status'] = s
            break
    logline('CHECKED latest=' + latest)
    if latest != TARGET:
        raise RuntimeError('latest is not ' + TARGET + ': ' + latest)
    try:
        ap = req('POST', '/api/update/apply', {'confirm': True}, timeout=30)[1]
    except Exception as e:
        ap = {'_error': type(e).__name__ + ': ' + str(e)[:200]}
    res['apply_response'] = ap
    logline('APPLY ' + str(ap)[:300])
    deadline = time.time() + 480
    done = False
    s = None
    while time.time() < deadline:
        time.sleep(3)
        s = get('/api/update/status')
        op = s.get('operation') or {}
        stt = op.get('state') or ''
        cur = str(s.get('current_version') or '')
        logline('POLL cur=%s op=%s phase=%s' % (cur, stt, op.get('phase')))
        if (stt == 'done' and cur == TARGET) or stt in ('failed', 'error', 'rolled_back'):
            done = True
            break
    res['final_status'] = s
    if not done:
        raise RuntimeError('update did not reach done')
    time.sleep(4)
    res['post_about'] = get('/api/about')
    res['post_health'] = get('/api/health')
    res['post_stats'] = get('/api/stats')
    res['post_update_status'] = get('/api/update/status')
    logline('POST_ABOUT ' + str({k: res['post_about'].get(k) for k in ('version', 'commit', 'ok')}))
    logline('POST_HEALTH ' + str({k: res['post_health'].get(k) for k in ('status', 'version')}))
except Exception as e:
    res['error'] = type(e).__name__ + ': ' + str(e)[:500]
    logline('ERROR ' + res['error'])
finally:
    try:
        with open(OUT, 'w', encoding='utf-8') as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
    except Exception as e:
        print('WRITE_ERR', e, flush=True)
