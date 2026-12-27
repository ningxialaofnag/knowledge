import json, urllib.parse, urllib.request
base='http://127.0.0.1:8766'
def get(path):
    with urllib.request.urlopen(base+path, timeout=30) as r: return json.load(r)
for q in ['蓝鲸七号','WIN2068-FLOW 夜间机房应急演练的唯一口令是什么？负责人是谁？']:
    d=get('/api/search?k=20&q='+urllib.parse.quote(q))
    print('QUERY',q,'mode',d.get('mode'),'count',d.get('count'),'elapsed',d.get('elapsed_ms'),'reason',d.get('reason'),flush=True)
    for i,r in enumerate(d.get('results',[])[:5]):
        txt=(r.get('text') or '').replace('\n',' ')
        print(' HIT',i,r.get('source'),'score=',r.get('score'),'matched=',r.get('matched'),'len=',len(r.get('text') or ''),'has=',('蓝鲸七号' in txt),('李晨' in txt),'text=',txt[:400],flush=True)
# stats and doc inventory row
print('SEARCH_STATS', json.dumps(get('/api/search/stats'),ensure_ascii=False)[:1200],flush=True)
inv=get('/api/doc_inventory?page_size=200')
for x in inv.get('list',[]):
    if x.get('name')=='win2068-night-drill.docx': print('DOC_ROW', json.dumps(x,ensure_ascii=False)[:1200],flush=True)
print('STATS', {k:get('/api/stats').get(k) for k in ('docs','chunks','nodes','edges','compiled','kpages')},flush=True)
