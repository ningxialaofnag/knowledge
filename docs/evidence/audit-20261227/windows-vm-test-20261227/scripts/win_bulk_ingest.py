import os, subprocess, sys, time
base = r'C:\kb60\知识中枢-2.0.60'
sys.path.insert(0, base)
from windows import kbctl
env, layout = kbctl.load_ports(base)
env['PYTHONUTF8'] = '1'
env['PYTHONIOENCODING'] = 'utf-8'
cmd = [layout['python'], os.path.join(base, 'bulk_ingest.py'),
       '--limit', '2', '--minutes', '8', '--threads', '1', '--cpus', '',
       '--no-ocr', '--cpu-watermark', '70']
print('RUN', ' '.join(cmd), flush=True)
print('ROOT', layout.get('root'), 'PORT', layout.get('ports'), flush=True)
t0 = time.time()
try:
    p = subprocess.run(cmd, cwd=base, env=env, timeout=560)
    rc = p.returncode
except subprocess.TimeoutExpired:
    rc = 124
print('INGEST_RC', rc, 'elapsed', round(time.time()-t0, 1), flush=True)
