import json, urllib.request
BASE='http://127.0.0.1:8766'
def get(path):
    with urllib.request.urlopen(BASE+path, timeout=30) as r:
        return json.load(r)
for path in ('/api/about','/api/health','/api/stats','/api/nebula/meta','/api/task_status','/api/update/status'):
    try:
        j=get(path)
        if path=='/api/about':
            print('ABOUT', {k:j.get(k) for k in ('version','commit','ok')})
        elif path=='/api/health':
            print('HEALTH', {k:j.get(k) for k in ('status','version','docs','chunks','nodes','edges')})
        elif path=='/api/stats':
            print('STATS', {k:j.get(k) for k in ('docs','chunks','nodes','edges','compiled','kpages','index_sources')})
        elif path=='/api/nebula/meta':
            print('META', {k:j.get(k) for k in ('nodes','edges')})
        elif path=='/api/task_status':
            print('TASKS', {k:{kk:v.get(kk) for kk in ('alive','pid','started','finished')} for k,v in (j.get('tasks') or {}).items()})
        elif path=='/api/update/status':
            c=j.get('check') or {}
            print('UPDATE', {k:c.get(k) for k in ('state','current_version','latest_version','can_apply')})
    except Exception as e:
        print(path, 'ERR', type(e).__name__, str(e)[:200])
inv=get('/api/doc_inventory?page_size=200')
print('DOCS', inv.get('total'), inv.get('counts'))
for x in inv.get('list',[]):
    print(' DOC', json.dumps({k:x.get(k) for k in ('name','path','status','compiled','ingested','progress','status_note','kpage')}, ensure_ascii=False))
kp=get('/api/kpages?limit=100')
print('KPAGES', kp.get('total'))
for x in kp.get('items', kp.get('list', []))[:50]:
    print(' KP', json.dumps({k:x.get(k) for k in ('title','quality','source','doc')}, ensure_ascii=False))
try:
    cfg=get('/api/config')
    ai=cfg.get('ai') or {}
    print('CONFIG_AI', {k:ai.get(k) for k in ('model','base_url') if k in ai})
    print('CONFIG_KEYS', sorted(cfg.keys())[:30])
except Exception as e:
    print('CONFIG ERR', type(e).__name__, str(e)[:200])
