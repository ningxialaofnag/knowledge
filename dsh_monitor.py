#!/usr/bin/env python3
"""汉尼斯实时监控: 捕获对话框内容 + 工具调用 + 执行过程"""
import os, sys, json, subprocess, time, threading, queue
BASE=os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import config
DSH_BIN=config.DSH_BIN
LOG_DIR=os.path.join(BASE,'logs/dsh')
os.makedirs(LOG_DIR, exist_ok=True)

def _key():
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

class DshSession:
    """持久会话: 可多轮对话, 全过程可观测"""
    def __init__(self, cwd=None, add_dirs=None, name='default'):
        self.cwd=cwd or BASE
        self.add_dirs=add_dirs or []
        self.name=name
        self.session_id=None
        self.transcript=[]
        self.tf=os.path.join(LOG_DIR, f'session_{name}_{time.strftime("%Y%m%d_%H%M%S")}.jsonl')

    def _log(self, obj):
        self.transcript.append(obj)
        with open(self.tf,'a',encoding='utf-8') as f:
            f.write(json.dumps(obj,ensure_ascii=False)+'\n')

    def send(self, task, timeout=1800, on_event=None):
        """发任务, 流式捕获所有事件"""
        env=os.environ.copy()
        k=_key()
        if k: env['DEEPSEEK_API_KEY']=k
        env['HOME']=env.get('HOME', config.DSH_HOME)

        cmd=[DSH_BIN,'--profile','headless','--approval-policy','never','--json']
        if self.session_id: cmd.extend(['--session-id',self.session_id])
        for d in self.add_dirs: cmd.extend(['--add-dir',d])
        cmd.append(task)

        self._log({'type':'task','time':time.strftime('%H:%M:%S'),'text':task})
        t0=time.time()
        assistant_text=[]
        tool_calls=[]
        try:
            p=subprocess.Popen(cmd,cwd=self.cwd,env=env,
                               stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                               text=True,bufsize=1)
            for line in p.stdout:
                line=line.rstrip()
                if not line: continue
                try:
                    ev=json.loads(line)
                except Exception:
                    ev={'type':'raw','text':line}
                self._log(ev)
                if on_event:
                    try: on_event(ev)
                    except Exception: pass
                et=ev.get('type','')
                # 提取助手文本
                if et in ('message','assistant','text'):
                    txt=ev.get('text') or (ev.get('message') or {}).get('content') or ''
                    if isinstance(txt,list):
                        txt=''.join(x.get('text','') for x in txt if isinstance(x,dict))
                    if txt: assistant_text.append(str(txt))
                # 提取工具调用(实际字段: tool / input)
                elif et in ('tool_call','tool','tool_use'):
                    nm = ev.get('tool') or ev.get('name')
                    args = ev.get('input') or ev.get('args') or {}
                    tool_calls.append({'name':nm,'args':str(args)[:300]})
                # 会话ID
                sid=ev.get('sessionId') or ev.get('session_id')
                if sid: self.session_id=sid
            p.wait(timeout=timeout)
            elapsed=time.time()-t0
            out={'ok':p.returncode==0,'elapsed':round(elapsed,1),
                 'answer':'\n'.join(assistant_text)[-3000:],
                 'tools':tool_calls[-20:],
                 'transcript':self.tf,'session_id':self.session_id}
            self._log({'type':'done','time':time.strftime('%H:%M:%S'),'ok':out['ok'],'elapsed':out['elapsed']})
            return out
        except subprocess.TimeoutExpired:
            p.kill()
            return {'ok':False,'error':f'超时{timeout}s','transcript':self.tf}
        except Exception as e:
            return {'ok':False,'error':str(e)[:200],'transcript':self.tf}

    def get_transcript(self, last=50):
        """读取对话记录"""
        if not os.path.exists(self.tf): return []
        lines=[]
        with open(self.tf,encoding='utf-8') as f:
            for l in f:
                try: lines.append(json.loads(l))
                except Exception: pass
        return lines[-last:]

if __name__=='__main__':
    mode=sys.argv[1] if len(sys.argv)>1 else 'test'
    if mode=='test':
        s=DshSession(name='test')
        print('=== 发送任务 ===')
        def show(ev):
            t=ev.get('type','?')
            if t in ('message','assistant','text','tool_call','tool'):
                txt=ev.get('text') or str(ev.get('name') or '')
                print(f'  [{t}] {str(txt)[:100]}')
        r=s.send('回复：监控测试成功', timeout=180, on_event=show)
        print('=== 结果 ===')
        print(json.dumps({k:v for k,v in r.items() if k!='tools'},ensure_ascii=False,indent=1))
