import json, urllib.parse, urllib.request
base='http://127.0.0.1:8766'
for q in ['蓝鲸七号','每周五','6677']:
    for extra in ('','&min_sim=-1&min_bm25=0','&min_sim=0&min_bm25=0','&min_sim=-1&min_bm25=0.01'):
        u=base+'/api/search?k=10&nocache=1&q='+urllib.parse.quote(q)+extra
        with urllib.request.urlopen(u,timeout=30) as r: d=json.load(r)
        print('Q',q,extra or 'default','count',d.get('count'),'reason',d.get('reason'),flush=True)
        for r in d.get('results',[])[:2]:
            print(' ',r.get('source'),'vec',r.get('vec_score'),'kw',r.get('kw_score'),'matched',r.get('matched'),'exact',r.get('exact'),flush=True)
