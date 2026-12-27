import json, urllib.parse, urllib.request
with urllib.request.urlopen('http://127.0.0.1:9223/json/list',timeout=5) as r: tabs=json.load(r)
target=next(t for t in tabs if t.get('type')=='page' and str(t.get('url','')).startswith('http'))
base=target['url'].split('/?')[0].rstrip('/')
print('BASE',base,flush=True)
def get(path):
    with urllib.request.urlopen(base+path,timeout=60) as r: return json.load(r)
for q in ['松风八号','WIN2070-USR-FLOW','夜间值守交接时间和地点','蓝鲸七号']:
    d=get('/api/search?k=20&q='+urllib.parse.quote(q))
    print('QUERY',q,'mode',d.get('mode'),'count',d.get('count'),'elapsed',d.get('elapsed_ms'),'reason',d.get('reason'),flush=True)
    for i,r in enumerate(d.get('results',[])[:5]):
        text=(r.get('text') or '').replace('\n',' ')
        print(' HIT',i,r.get('source'),'score=',r.get('score'),'matched=',r.get('matched'),'exact=',r.get('exact'),'kw=',r.get('kw_score'),'vec=',r.get('vec_score'),'has_term=',(q in text),'text=',text[:500],flush=True)
print('STATS', {k:get('/api/stats').get(k) for k in ('docs','chunks','nodes','edges','compiled','kpages','index_sources')}, flush=True)
