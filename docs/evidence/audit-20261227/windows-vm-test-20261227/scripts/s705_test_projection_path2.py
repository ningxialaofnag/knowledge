import hashlib, json, os, sys, time, urllib.request
from pathlib import Path
base=next(p for p in Path('C:/kb60').iterdir() if p.is_dir())
root=Path('C:/kb-root60')
port=int(sys.argv[1]) if len(sys.argv)>1 else 8766
print('PORT',port,'BASE',base)
def info(p):
    v={'exists':p.exists()}
    if p.exists():
        b=p.read_bytes(); v.update(size=len(b),sha=hashlib.sha256(b).hexdigest()[:12],mtime=int(p.stat().st_mtime_ns),mtime_local=time.strftime('%H:%M:%S',time.localtime(p.stat().st_mtime)))
        try:
            j=json.loads(b.decode('utf-8')); v['ai.model']=(j.get('ai') or {}).get('model')
        except Exception: pass
    return v
paths={
 'root_models':root/'系统数据/config/models.json',
 'root_system':root/'系统数据/config/system.json',
 'app_data_models':base/'data/config/models.json',
 'app_data_system':base/'data/config/system.json',
 'agent_cwd_models':base/'kb-next/data/config/models.json',
}
def snap(label):
    print('SNAP',label)
    for k,p in paths.items(): print(' ',k,info(p))
def req(method,path,data=None):
    body=None if data is None else json.dumps(data).encode()
    r=urllib.request.Request(f'http://127.0.0.1:{port}'+path,data=body,method=method,headers={'Content-Type':'application/json','Accept':'application/json','X-KB-Shell':'1'})
    try:
        with urllib.request.urlopen(r,timeout=20) as resp: return resp.status,json.load(resp)
    except Exception as e:
        print('HTTPERR',method,path,type(e).__name__,str(e)[:160]); return None,None
snap('before')
st,inf=req('GET','/api/product/settings/models/llm'); print('GET',st)
if not inf: raise SystemExit(1)
print('MODELS',[(m.get('uuid'),m.get('name')) for m in inf['models']]); cur=inf.get('default_model_uuid'); print('DEFAULT',cur)
alt=next(m['uuid'] for m in inf['models'] if m['uuid']!=cur)
st,res=req('PUT','/api/product/settings/models/default',{'model_uuid':alt}); print('SWITCH',st,res)
time.sleep(2); snap('after_switch')
st,res=req('PUT','/api/product/settings/models/default',{'model_uuid':cur}); print('RESTORE',st,res)
time.sleep(2); snap('after_restore')
st,inf=req('GET','/api/product/settings/models/llm'); print('RESTORED_DEFAULT',inf.get('default_model_uuid') if inf else None)
