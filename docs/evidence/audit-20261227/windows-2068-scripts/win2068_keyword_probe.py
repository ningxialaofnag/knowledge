import json, urllib.parse, urllib.request
base='http://127.0.0.1:8766'
def get(path):
    with urllib.request.urlopen(base+path, timeout=30) as r: return json.load(r)
for q in ['蓝鲸七号','蓝鲸','七号','6677','WIN2068-FLOW','应急演练','每周五','设备巡检','机房温度 30 摄氏度','机房温度达到 30 摄氏度时值班员要做什么？']:
    d=get('/api/search?k=20&nocache=1&q='+urllib.parse.quote(q))
    print('Q',q,'count',d.get('count'),'mode',d.get('mode'),'bm25_ready',d.get('bm25_ready'),'reason',d.get('reason'),flush=True)
    for r in d.get('results',[])[:3]:
        print('  ',r.get('source'),'matched',r.get('matched'),'vec',r.get('vec_score'),'kw',r.get('kw_score'),'exact',r.get('exact'),'score',r.get('score'),flush=True)
