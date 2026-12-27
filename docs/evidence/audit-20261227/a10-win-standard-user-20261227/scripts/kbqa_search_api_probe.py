import json
import urllib.parse
import urllib.request

with urllib.request.urlopen('http://127.0.0.1:9223/json/list', timeout=5) as r:
    tabs = json.load(r)
target = next(t for t in tabs if t.get('type') == 'page' and str(t.get('url', '')).startswith('http'))
base = target['url'].split('/?')[0].rstrip('/')
print('BASE', base, flush=True)


def get(path):
    with urllib.request.urlopen(base + path, timeout=30) as r:
        return json.load(r)


for q in ['青松九号', 'KBQA', '夜间巡检复核口令是什么']:
    d = get('/api/search?k=20&q=' + urllib.parse.quote(q))
    print('QUERY', q, 'mode', d.get('mode'), 'count', d.get('count'), 'elapsed', d.get('elapsed_ms'), 'reason', d.get('reason'), flush=True)
    for i, r in enumerate(d.get('results', [])[:5]):
        txt = (r.get('text') or '').replace('\n', ' ')
        print(' HIT', i, r.get('source'), 'score=', r.get('score'), 'matched=', r.get('matched'), 'exact=', r.get('exact'), 'kw=', r.get('kw_score'), 'vec=', r.get('vec_score'), 'len=', len(r.get('text') or ''), 'has=', ('青松九号' in txt), 'text=', txt[:500], flush=True)
print('SEARCH_STATS', json.dumps(get('/api/search/stats'), ensure_ascii=False)[:1600], flush=True)
inv = get('/api/doc_inventory?page_size=200')
print('DOC_TOTAL', inv.get('total'), inv.get('counts'), flush=True)
for x in inv.get('list', []):
    print('DOC_ROW', json.dumps({k: x.get(k) for k in ('name', 'status', 'status_note', 'compiled', 'ingested', 'progress', 'vector_chunks', 'kpage')}, ensure_ascii=False), flush=True)
print('STATS', {k: get('/api/stats').get(k) for k in ('docs', 'chunks', 'nodes', 'edges', 'compiled', 'kpages', 'index_sources')}, flush=True)
