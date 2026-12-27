import ctypes, json, os, pathlib, socket, sys, sysconfig, urllib.request
out={}
out['user']=os.environ.get('USERNAME','')
out['host_arch']=os.environ.get('PROCESSOR_ARCHITEW6432') or os.environ.get('PROCESSOR_ARCHITECTURE')
out['python']=sys.version.replace('\n',' ')
out['python_platform']=sysconfig.get_platform()
out['elevated']=bool(ctypes.windll.shell32.IsUserAnAdmin())
out['ports']={}
for port in (8766,8767,8770,8771):
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/health',timeout=5) as r:
            b=r.read(); out['ports'][str(port)]={'status':r.status,'body':json.loads(b)}
    except Exception as e:
        out['ports'][str(port)]={'error':type(e).__name__+': '+str(e)[:200]}
def get(path):
    with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=10) as r:
        return json.load(r)
a=get('/api/about'); out['about']={k:a.get(k) for k in ('version','commit','ok')}
s=get('/api/stats'); out['stats']={k:s.get(k) for k in ('docs','chunks','nodes','edges','compiled','kpages','index_sources','doc_status')}
u=get('/api/update/status'); out['check']={k:(u.get('check') or {}).get(k) for k in ('state','latest_version','current_version','latest_tag','can_apply')}
out['operation']={k:(u.get('operation') or {}).get(k) for k in ('id','state','phase','from_version','result_version','started_at_text','finished_at_text','message')}
out['release_meta']=json.loads(pathlib.Path(r'C:\kb60\知识中枢-2.0.60\.kb-release.json').read_text(encoding='utf-8'))
try:
    hwnd=ctypes.windll.user32.FindWindowW(None,'知识中枢')
    pid=ctypes.c_ulong(); ctypes.windll.user32.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
    out['window']={'hwnd':hwnd,'pid':pid.value}
except Exception as e:
    out['window']={'error':str(e)[:200]}
text=json.dumps(out,ensure_ascii=False,indent=1)
pathlib.Path(r'\\Mac\Home\kbwin-2072\post-upgrade-windows.json').write_text(text,encoding='utf-8')
print(text)
