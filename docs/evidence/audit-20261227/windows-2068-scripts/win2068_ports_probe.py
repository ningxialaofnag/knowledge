import json, urllib.parse, urllib.request
for port in (8766,8767,8770,8771):
    base='http://127.0.0.1:%d'%port
    try:
        about=urllib.request.urlopen(base+'/api/about',timeout=10).read(200).decode('utf-8','replace')
    except Exception as e:
        about='ERR '+str(e)[:80]
    print('PORT',port,'ABOUT',about[:150],flush=True)
    try:
        u=base+'/api/search?k=20&nocache=1&q='+urllib.parse.quote('蓝鲸七号')
        with urllib.request.urlopen(u,timeout=30) as r: d=json.load(r)
        print(' SEARCH code result', {k:d.get(k) for k in ('ok','reason','mode','count','bm25_ready','error')},flush=True)
    except Exception as e: print(' SEARCH ERR',type(e).__name__,str(e)[:120],flush=True)
