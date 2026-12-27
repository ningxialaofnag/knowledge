import json
import urllib.parse
import urllib.request

with urllib.request.urlopen('http://127.0.0.1:9223/json/list', timeout=5) as r:
    tabs = json.load(r)
target = next(t for t in tabs if t.get('type') == 'page' and str(t.get('url', '')).startswith('http'))
base = target['url'].split('/?')[0].rstrip('/')
print('BASE', base, flush=True)
for q in ['青松九号', '青松', '九号', 'KBQA', '巡检']:
    url = base + '/api/search?k=20&nocache=1&min_bm25=0&min_sim=-1&q=' + urllib.parse.quote(q)
    with urllib.request.urlopen(url, timeout=30) as r:
        d = json.load(r)
    print('QUERY', q, 'count', d.get('count'), 'reason', d.get('reason'), flush=True)
    for x in d.get('results', [])[:3]:
        print(' HIT', x.get('source'), 'exact', x.get('exact'), 'kw', x.get('kw_score'), 'vec', x.get('vec_score'), 'matched', x.get('matched'), 'has', ('青松九号' in (x.get('text') or '')), flush=True)
