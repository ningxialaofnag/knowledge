import json
import urllib.request

with urllib.request.urlopen('http://127.0.0.1:9223/json/list', timeout=5) as r:
    tabs = json.load(r)
target = next(t for t in tabs if t.get('type') == 'page' and str(t.get('url', '')).startswith('http'))
BASE = target['url'].split('/?')[0].rstrip('/')
print('BASE', BASE, flush=True)


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as r:
        return json.load(r)


for path in ('/api/about', '/api/health', '/api/stats', '/api/doc_inventory?page_size=200', '/api/update/status'):
    try:
        j = get(path)
        if path == '/api/about':
            print('ABOUT', {k: j.get(k) for k in ('version', 'commit', 'ok')}, flush=True)
        elif path == '/api/health':
            print('HEALTH', {k: j.get(k) for k in ('status', 'version', 'docs', 'chunks', 'nodes', 'edges')}, flush=True)
        elif path == '/api/stats':
            print('STATS', {k: j.get(k) for k in ('docs', 'chunks', 'nodes', 'edges', 'compiled', 'kpages', 'index_sources')}, flush=True)
        elif path == '/api/doc_inventory?page_size=200':
            print('DOCS', j.get('total'), j.get('counts'), flush=True)
            for x in j.get('list', []):
                print(' DOC', json.dumps({k: x.get(k) for k in ('name', 'path', 'status', 'compiled', 'ingested', 'progress', 'status_note', 'kpage')}, ensure_ascii=False), flush=True)
        elif path == '/api/update/status':
            c = j.get('check') or {}
            print('UPDATE', {k: c.get(k) for k in ('state', 'current_version', 'latest_version', 'can_apply')}, flush=True)
    except Exception as exc:  # noqa: BLE001
        print(path, 'ERR', type(exc).__name__, str(exc)[:200], flush=True)
