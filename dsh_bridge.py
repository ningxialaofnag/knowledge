#!/usr/bin/env python3
"""DeepSeek Harness 调用适配层
统一封装, dsh 升级时只改这个文件
"""
import os, sys, json, subprocess, time, hashlib
BASE=os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import config
DSH_BIN=config.DSH_BIN
LOG_DIR=os.path.join(BASE,'logs/dsh')
os.makedirs(LOG_DIR, exist_ok=True)

def _api_key():
    """DeepSeek key：环境变量优先，其次 DSH 的 env 文件；不写死部署路径。"""
    k=os.environ.get('DEEPSEEK_API_KEY','').strip()
    if k: return k
    try:
        with open(config.DSH_ENV_FILE, encoding='utf-8') as f:
            for line in f:
                if line.strip().startswith('DEEPSEEK_API_KEY='):
                    return line.split('=',1)[1].strip().strip('"\'')
    except OSError:
        pass
    return ''

def run_task(task, cwd=None, timeout=600, add_dirs=None, session_id=None, json_events=False, approval='never'):
    """
    派任务给汉尼斯执行
    返回: {'ok':bool, 'output':str, 'events':list, 'elapsed':float, 'log':str}
    """
    if not os.path.exists(DSH_BIN):
        return {'ok':False,'error':'dsh未安装','output':'','events':[],'elapsed':0}

    env=os.environ.copy()
    key=_api_key()
    if key: env['DEEPSEEK_API_KEY']=key
    env['HOME']=env.get('HOME', config.DSH_HOME)

    cmd=[DSH_BIN,'--profile','headless',
         '--approval-policy', approval]
    if json_events: cmd.append('--json')
    if session_id: cmd.extend(['--session-id',session_id])
    for d in (add_dirs or []):
        cmd.extend(['--add-dir',d])
    cmd.append(task)

    ts=time.strftime('%Y%m%d_%H%M%S')
    hid=hashlib.md5(task.encode()).hexdigest()[:8]
    logfile=os.path.join(LOG_DIR, f'{ts}_{hid}.log')

    t0=time.time()
    events=[]
    out_lines=[]
    try:
        p=subprocess.Popen(cmd, cwd=cwd or BASE, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, bufsize=1)
        try:
            for line in p.stdout:
                line=line.rstrip('\n')
                if not line: continue
                out_lines.append(line)
                if json_events:
                    try: events.append(json.loads(line))
                    except Exception: pass
            p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            return {'ok':False,'error':f'超时{timeout}s','output':'\n'.join(out_lines),
                    'events':events,'elapsed':time.time()-t0,'log':logfile}
        err=p.stderr.read() if p.stderr else ''
        elapsed=time.time()-t0
        output='\n'.join(out_lines)
        # 写日志
        with open(logfile,'w',encoding='utf-8') as f:
            f.write(f'=== TASK ===\n{task}\n\n=== OUTPUT ===\n{output}\n\n=== STDERR ===\n{err}\n')
        return {'ok': p.returncode==0,
                'output':output,
                'error':err[-800:] if p.returncode!=0 else '',
                'events':events,
                'elapsed':round(elapsed,1),
                'log':logfile}
    except Exception as e:
        return {'ok':False,'error':str(e)[:300],'output':'','events':[],
                'elapsed':time.time()-t0,'log':logfile}

def health_check():
    """检查 dsh 是否可用"""
    r=run_task('回复OK两个字', timeout=120)
    return {'available':r['ok'], 'sample':r.get('output','')[:80], 'elapsed':r.get('elapsed')}

if __name__=='__main__':
    mode=sys.argv[1] if len(sys.argv)>1 else 'health'
    if mode=='health':
        print(json.dumps(health_check(),ensure_ascii=False,indent=1))
    elif mode=='run':
        task=sys.argv[2]
        cwd=sys.argv[3] if len(sys.argv)>3 else None
        r=run_task(task, cwd=cwd, timeout=int(os.environ.get('DSH_TIMEOUT','600')))
        print(json.dumps(r,ensure_ascii=False,indent=1))
