import json,time
from cdp_lib import CDP
c=CDP()
c.ev("go('search', document.querySelector('.nav-item[data-page=search]'))")
time.sleep(1)
q='设备管理员每周五几点完成巡检？异常多久内报修？'
r=c.ev("(()=>{const q=document.getElementById('q'); if(!q)return 'noq'; q.value=%s; q.dispatchEvent(new Event('input',{bubbles:true})); doSearch(); return 'started'})()" % json.dumps(q,ensure_ascii=False))
print('START',r)
for i in range(30):
    time.sleep(1)
    txt=c.ev("document.getElementById('sres').innerText")
    if txt and '混合检索中' not in txt and '检索失败' not in txt:
        break
print('AFTER_SECONDS',i+1)
print('RESULT_TEXT',txt[:5000])
print('RESULT_HTML_SNIP', c.ev("document.getElementById('sres').innerHTML.slice(0,1500)"))
print('SEARCH_STATE', c.ev("JSON.stringify({n:(window.SEARCH_RESULTS||[]).length, q:window.SEARCH_QUERY||'', mode:window.SEARCH_MODE||'', reason:window.SEARCH_REASON||''})"))
print('URL',c.ev("location.href"))
print('ERR',c.errors()[-10:])
c.screenshot(r'\\Mac\Home\kbwin-2064-gui\s699-search-result.png')
c.ws.close()
