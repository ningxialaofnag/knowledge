import json, urllib.request
H={'X-KB-Shell':'1','Accept':'application/json'}
for port in (8766,8768):
    print('PORT',port,flush=True)
    for path in ('/api/product/settings/models/providers','/api/product/settings/models/llm'):
        try:
            req=urllib.request.Request(f'http://127.0.0.1:{port}'+path,headers=H)
            with urllib.request.urlopen(req,timeout=20) as r: data=json.load(r)
            if path.endswith('providers'):
                rows=[{k:p.get(k) for k in ('uuid','name','requester','base_url','api_keys_set')} for p in data.get('providers',[])]
                print(' PROVIDERS',json.dumps(rows,ensure_ascii=False),flush=True)
            else:
                rows=[{k:m.get(k) for k in ('uuid','provider_uuid','name','is_default','abilities')} for m in data.get('models',[])]
                print(' MODELS',json.dumps(rows,ensure_ascii=False),'default=',data.get('default_model_uuid'),flush=True)
        except Exception as e:
            print(' ERR',path,type(e).__name__,str(e)[:200],flush=True)
