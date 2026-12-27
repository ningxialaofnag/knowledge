import json, pathlib, subprocess, time
arm=r'C:\Users\kevin\kbwin-2072\arm64py\python.exe'
setup=r'C:\kb60\知识中枢-2.0.60\windows\setup.py'
t=time.time(); rec={'cmd':[arm,setup,'--check','--json']}
try:
    p=subprocess.run([arm,setup,'--check','--json'],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=60)
    rec.update(rc=p.returncode, stdout=p.stdout, stderr=p.stderr)
except subprocess.TimeoutExpired as e:
    rec.update(rc=None,timeout=True,stdout=(e.stdout or b'').decode('utf-8','replace') if isinstance(e.stdout,bytes) else (e.stdout or ''),stderr=(e.stderr or b'').decode('utf-8','replace') if isinstance(e.stderr,bytes) else (e.stderr or ''))
rec['elapsed']=round(time.time()-t,1)
pathlib.Path(r'\\Mac\Home\kbwin-2072\arm64-installed-check.json').write_text(json.dumps(rec,ensure_ascii=False,indent=1),encoding='utf-8')
print('RC',rec.get('rc'),'TIMEOUT',rec.get('timeout'),'ELAPSED',rec['elapsed'])
