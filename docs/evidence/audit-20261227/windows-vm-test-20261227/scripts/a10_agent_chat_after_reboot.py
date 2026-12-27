import json,time
from cdp_lib import CDP
c=CDP()
c.ev("document.querySelector('.nav-item[data-page=\"agent\"]').click()")
c.wait("(()=>{const d=document.querySelector('#agentFrame').contentDocument;return !!(d&&d.getElementById('sendBtn')&&d.getElementById('input'))})()",30)
print('IS_AGENT_URL', c.ev("document.querySelector('#agentFrame').src"))
print('BEFORE_TEXT', c.ev("document.querySelector('#agentFrame').contentDocument.getElementById('msgs').innerText.slice(-500)"))
prompt='请只回复这一句，不要调用任何工具：WIN2067-S705 重启后对话链路正常。'
res=c.ev("""(()=>{const d=document.querySelector('#agentFrame').contentDocument;
 const i=d.getElementById('input'); i.value=%s; i.dispatchEvent(new Event('input',{bubbles:true}));
 d.getElementById('sendBtn').click(); return {val:i.value,dis:d.getElementById('sendBtn').disabled}})()""" % json.dumps(prompt,ensure_ascii=False))
print('SENT',res)
end=time.time()+150
state=None
while time.time()<end:
    time.sleep(2)
    try:
        state=c.ev("""(()=>{const d=document.querySelector('#agentFrame').contentDocument;
          const b=d.getElementById('sendBtn');
          const ms=[...d.querySelectorAll('#msgs .msg')].map(x=>({cls:x.className,t:x.innerText.slice(0,2500)}));
          return {disabled:b?b.disabled:null, n:ms.length, ms:ms.slice(-4), text:d.body.innerText.slice(0,1800)}})()""")
        if state and state['n']>=2 and not state['disabled'] and any(x['cls'].find('ai')>=0 or x['cls'].find('err')>=0 for x in state['ms']):
            break
    except Exception as e:
        print('POLL_ERR',str(e)[:200])
print('FINAL',json.dumps(state,ensure_ascii=False,indent=1)[:7000])
print('PREP_UI', c.ev("document.querySelector('#agentFrame').contentDocument.body.innerText.slice(0,1200)"))
print('ERR',c.errors()[-10:])
c.screenshot(r'\\Mac\Home\kbwin-2067-gui\s705-agent-chat-after-reboot.png')
c.ws.close()
