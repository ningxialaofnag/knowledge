import base64, hashlib, hmac, json, urllib.request, urllib.error
BASE='http://127.0.0.1:8768'
ROOT=r'C:\Users\kbqa\kb-root-fullflow\系统数据\config'
H={'X-KB-Shell':'1','Accept':'application/json','Content-Type':'application/json'}
def req(method,path,payload=None):
    data=None if payload is None else json.dumps(payload,ensure_ascii=False).encode('utf-8')
    r=urllib.request.Request(BASE+path,data=data,headers=H,method=method)
    try:
        with urllib.request.urlopen(r,timeout=60) as x: return x.status,json.load(x)
    except urllib.error.HTTPError as e:
        body=e.read().decode('utf-8','replace')
        try: msg=json.loads(body).get('message') or json.loads(body).get('error') or body
        except Exception: msg=body
        raise RuntimeError(f'{method} {path} HTTP {e.code}: {str(msg)[:300]}')
def decrypt(enc):
    if not enc or not enc.startswith('enc:v1:'): return enc or ''
    secret=bytes.fromhex(open(ROOT+r'\.models_secret',encoding='utf-8').read().strip())
    raw=base64.urlsafe_b64decode(enc[7:].encode('ascii'))
    nonce,tag,ct=raw[:16],raw[16:32],raw[32:]
    if not hmac.compare_digest(tag,hmac.new(secret,nonce+ct,hashlib.sha256).digest()[:16]): raise RuntimeError('legacy key tag mismatch')
    out=bytearray(); counter=0
    while len(out)<len(ct):
        out+=hashlib.sha256(secret+nonce+counter.to_bytes(8,'big')).digest(); counter+=1
    return bytes(a^b for a,b in zip(ct,out)).decode('utf-8')
cfg=json.load(open(ROOT+r'\models.json',encoding='utf-8'))
st,cur=req('GET','/api/product/settings/models/providers')
print('BEFORE_PROVIDERS',len(cur.get('providers',[])),flush=True)
if not cur.get('providers'):
    created=[]
    for key,pv in (cfg.get('providers') or {}).items():
        plain=decrypt(pv.get('apiKeyEnc'))
        if not plain: raise RuntimeError('empty key after decrypt')
        typ=str(pv.get('type') or 'deepseek')
        requester=typ if typ.endswith('-chat-completions') else typ+'-chat-completions'
        st,res=req('POST','/api/product/settings/models/providers',{'name':pv.get('name') or typ,'requester':requester,'base_url':pv.get('baseUrl') or '','api_keys':[plain]})
        provider=(res.get('provider') or {})
        puuid=provider.get('uuid')
        if not puuid: raise RuntimeError('no provider uuid in response keys='+','.join(res.keys()))
        created.append(puuid); print('PROVIDER_CREATED',typ,requester,'uuid_set',bool(puuid),'key_set',bool(provider.get('api_keys_set')),flush=True)
        for m in pv.get('models') or []:
            name=m if isinstance(m,str) else (m.get('id') or m.get('name') or m.get('model'))
            abilities=['func_call','reasoning'] + (['vision'] if name=='deepseek-flash' else [])
            st,res=req('POST','/api/product/settings/models/llm',{'provider_uuid':puuid,'name':name,'abilities':abilities,'reasoning_config':{'level':'provider_default'}})
            row=res.get('model') or res
            print('MODEL_CREATED',name,'uuid_set',bool(row.get('uuid')),flush=True)
    st,models=req('GET','/api/product/settings/models/llm')
    rows=models.get('models') or []
    default=next((r for r in rows if r.get('name')=='deepseek-flash'),None) or (rows[0] if rows else None)
    if default:
        req('PUT','/api/product/settings/models/default',{'model_uuid':default['uuid']})
        print('DEFAULT_SET',default.get('name'),flush=True)
else:
    print('ALREADY_CONFIGURED',flush=True)
st,provs=req('GET','/api/product/settings/models/providers'); st,ms=req('GET','/api/product/settings/models/llm')
print('AFTER_PROVIDERS',json.dumps([{k:x.get(k) for k in ('name','requester','base_url','api_keys_set')} for x in provs.get('providers',[])],ensure_ascii=False),flush=True)
print('AFTER_MODELS',json.dumps([{k:x.get(k) for k in ('name','is_default','abilities')} for x in ms.get('models',[])],ensure_ascii=False),'default=',ms.get('default_model_uuid'),flush=True)
