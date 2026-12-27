import json, time, urllib.request
BASE='http://127.0.0.1:8771'; OLD='http://127.0.0.1:8770'
def req(method,url,data=None):
    body=None if data is None else json.dumps(data).encode()
    q=urllib.request.Request(url,data=body,method=method,headers={'Content-Type':'application/json','Accept':'application/json','X-KB-Shell':'1'})
    with urllib.request.urlopen(q,timeout=15) as r:
        raw=r.read(); return r.status, json.loads(raw) if raw else None
def old_model():
    st,j=req('GET',OLD+'/api/config'); return st,(j.get('ai') or {}).get('model')
st,llm=req('GET',BASE+'/api/product/settings/models/llm'); cur=llm['default_model_uuid']; alt=next(m['uuid'] for m in llm['models'] if m['uuid']!=cur)
print('DEFAULT_CUR',cur,'OLD_MODEL_BEFORE',old_model())
print('SWITCH',req('PUT',BASE+'/api/product/settings/models/default',{'model_uuid':alt})[0]); time.sleep(1)
print('OLD_MODEL_AFTER_SWITCH',old_model())
print('RESTORE',req('PUT',BASE+'/api/product/settings/models/default',{'model_uuid':cur})[0]); time.sleep(1)
print('OLD_MODEL_AFTER_RESTORE',old_model())
print('PRODUCT_DEFAULT_AFTER',req('GET',BASE+'/api/product/settings/models/llm')[1].get('default_model_uuid'))
