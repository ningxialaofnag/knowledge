import json, time
from cdp_lib import CDP
c=CDP(); c.events.clear()
c.ev("document.querySelector('.nav-item[data-page=\"agent\"]').click()")
c.wait("(()=>{const d=document.querySelector('#agentFrame').contentDocument;return !!(d&&d.getElementById('sendBtn')&&d.getElementById('input'))})()",45)
print('IS_AGENT_URL', c.ev("document.querySelector('#agentFrame').src"), flush=True)
def snap():
    return c.ev("""(()=>{const d=document.querySelector('#agentFrame').contentDocument;const b=d.getElementById('sendBtn');return {disabled:b?b.disabled:null, n:d.querySelectorAll('#msgs .msg').length, ms:[...d.querySelectorAll('#msgs .msg')].map(x=>({cls:x.className,t:x.innerText.slice(0,2000)})).slice(-6)}})()""")
before=snap(); print('BEFORE_N',before['n'],flush=True)
prompt='请根据知识库回答：WIN2068-FLOW 夜间机房应急演练的唯一口令是什么？请用一句中文回答并说明来源。'
res=c.ev("""(()=>{const d=document.querySelector('#agentFrame').contentDocument; const i=d.getElementById('input'); i.value=%s; i.dispatchEvent(new Event('input',{bubbles:true})); d.getElementById('sendBtn').click(); return {val:i.value,dis:d.getElementById('sendBtn').disabled}})()""" % json.dumps(prompt,ensure_ascii=False))
print('SENT',res,flush=True)
state=None; end=time.time()+180; done=False
while time.time()<end:
    time.sleep(2)
    try:
        state=snap()
        if state['n']>before['n'] and not state['disabled'] and any(('ai' in x['cls'] or 'err' in x['cls']) for x in state['ms']):
            done=True; break
    except Exception as e:
        print('POLL_ERR',str(e)[:200],flush=True)
print('DONE',done,'AFTER_N',state['n'] if state else None,flush=True)
print('FINAL',json.dumps(state,ensure_ascii=False,indent=1)[:7000],flush=True)
print('HAS_PHRASE',bool(state and any('蓝鲸七号' in x['t'] for x in state['ms'])),flush=True)
print('ERR',c.errors()[-10:],flush=True)
c.screenshot(r'\\Mac\Home\kbwin-2068-gui\win2068-agent-chat.png')
c.ws.close()
raise SystemExit(0 if done and any('蓝鲸七号' in x['t'] for x in state['ms']) else 2)
