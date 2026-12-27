import json,urllib.request
BASE='http://127.0.0.1:8768'; H={'X-KB-Shell':'1','Accept':'application/json','Content-Type':'application/json'}
def call(method,path,payload=None):
    data=None if payload is None else json.dumps(payload,ensure_ascii=False).encode()
    req=urllib.request.Request(BASE+path,data=data,headers=H,method=method)
    with urllib.request.urlopen(req,timeout=30) as r: return json.load(r)
rows=call('GET','/api/product/settings/models/llm')['models']
for m in rows:
    if m.get('context_length') is None:
        r=call('PUT','/api/product/settings/models/llm/'+m['uuid'],{'context_length':1048576})
        print('UPDATED',m['name'],'context_length=',(r.get('model') or {}).get('context_length'),flush=True)
rows=call('GET','/api/product/settings/models/llm')['models']
print('FINAL',json.dumps([{k:x.get(k) for k in ('name','context_length','abilities','is_default')} for x in rows],ensure_ascii=False),flush=True)
