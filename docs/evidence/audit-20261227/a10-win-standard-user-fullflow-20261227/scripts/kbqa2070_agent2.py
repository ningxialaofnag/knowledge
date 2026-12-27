import json, time
from cdp_lib import CDP
c=CDP(9223); c.events.clear()
c.ev("document.querySelector('.nav-item[data-page=\"agent\"]').click()")
c.wait("(()=>{const d=document.querySelector('#agentFrame')?.contentDocument;return !!(d&&d.getElementById('sendBtn')&&d.getElementById('input')&&d.getElementById('newBtn'))})()",45)
def snap():
    return c.ev("""(()=>{const d=document.querySelector('#agentFrame').contentDocument;const b=d.getElementById('sendBtn');return {disabled:b?b.disabled:null, n:d.querySelectorAll('#msgs .msg').length, ms:[...d.querySelectorAll('#msgs .msg')].map(x=>({cls:x.className,t:x.innerText.slice(0,4000)})).slice(-8)}})()""")
print('BEFORE_RELOAD',snap(),flush=True)
# Start a new conversation for this check.
c.ev("document.querySelector('#agentFrame').contentDocument.getElementById('newBtn').click()")
time.sleep(1)
print('AFTER_NEW_BTN',snap()['n'],flush=True)
if snap()['n']!=0:
    print('NEW_CHAT_DID_NOT_CLEAR',json.dumps(snap(),ensure_ascii=False)[:1000],flush=True); c.ws.close(); raise SystemExit(3)
before=snap()
prompt='请根据知识库回答：WIN2070-USR-FLOW 演练的唯一口令是什么？夜间值守每天几点交接、在哪里交接？值班分机是多少？请逐条回答并说明来源。'
res=c.ev("""(()=>{const d=document.querySelector('#agentFrame').contentDocument; const i=d.getElementById('input'); i.value=%s; i.dispatchEvent(new Event('input',{bubbles:true})); d.getElementById('sendBtn').click(); return {val:i.value,dis:d.getElementById('sendBtn').disabled}})()""" % json.dumps(prompt,ensure_ascii=False))
print('SENT','emitted',bool(res),flush=True)
state=None; end=time.time()+240; done=False
while time.time()<end:
    time.sleep(2)
    try:
        state=snap()
        ms=state.get('ms') or []
        if state['n']>before['n'] and not state['disabled'] and ms and ms[-1]['cls'].endswith('ai'):
            done=True; break
        if state['n']>before['n'] and not state['disabled'] and any('err' in x['cls'] for x in ms[-2:]):
            done=True; break
    except Exception as e:
        print('POLL_ERR',str(e)[:200],flush=True)
print('DONE',done,'AFTER_N',state['n'] if state else None,flush=True)
print('FINAL',json.dumps(state,ensure_ascii=False,indent=1)[:10000],flush=True)
txt=' '.join(x['t'] for x in (state or {}).get('ms',[])[1:])
print('HAS_PHRASE',('松风八号' in txt),'HAS_TIME',('22:30' in txt),'HAS_PLACE',('值班室' in txt),'HAS_PHONE',('603' in txt),flush=True)
print('ERR',c.errors()[-10:],flush=True)
c.screenshot(r'\\Mac\Home\kbwin-2068-gui\kbqa2070-agent-chat2.png')
c.ws.close()
ok=done and ('松风八号' in txt) and ('22:30' in txt) and ('值班室' in txt) and ('603' in txt) and not any('err' in x['cls'] for x in (state or {}).get('ms',[])[-2:])
raise SystemExit(0 if ok else 2)
