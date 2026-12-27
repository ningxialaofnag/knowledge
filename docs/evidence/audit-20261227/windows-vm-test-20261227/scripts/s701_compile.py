"""WIN2065-S701：真实设置页点击“编译文档 30”，等待 5 个新格式文档全部 compiled。"""
import json
import time

from cdp_lib import CDP

c = CDP()
c.events.clear()


def state():
    raw = c.ev("""(async()=>{const j=async u=>{try{return await (await fetch(u)).json()}catch(e){return {__err:String(e)}}}; const [i,t,n,k,m]=await Promise.all([j('/api/doc_inventory?page_size=200'),j('/api/task_status'),j('/api/nebula/meta'),j('/api/kpages?limit=100'),j('/api/ingest/status')]); return JSON.stringify({inv:i,t:t.tasks,meta:{nodes:n.nodes,edges:n.edges},kp:k.total,ingest:m})})()""")
    return json.loads(raw)


s0 = state()
print("BEFORE graph=", s0["meta"], "kp=", s0["kp"], "tasks=", s0["t"], flush=True)
c.ev("go('settings', document.querySelector('.nav-item[data-page=settings]'))")
time.sleep(1)
clicked = c.ev("""(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.offsetParent!==null && (x.getAttribute('onclick')||'').includes("runTask('compile_docs'")); if(!b)return false; b.click(); return b.innerText.trim()})()""")
print("CLICKED", clicked, flush=True)
time.sleep(2)
print("TOAST", c.ev("[...document.querySelectorAll('.toast')].map(x=>x.innerText.trim()).join(' | ')"), flush=True)

done = False
seen = None
for i in range(180):
    time.sleep(3)
    s = state()
    docs = s["inv"].get("list", [])
    key = (s["inv"].get("counts"), sum(bool(x.get("compiled")) for x in docs), s["meta"], s["kp"],
           (s["t"].get("compile_docs") or {}).get("alive"))
    if key != seen:
        print("T+%03ds" % ((i + 1) * 3), "counts=", s["inv"].get("counts"),
              "compiled=", sum(bool(x.get("compiled")) for x in docs), "graph=", s["meta"],
              "kp=", s["kp"], "alive=", (s["t"].get("compile_docs") or {}).get("alive"), flush=True)
        seen = key
    if docs and all(x.get("compiled") for x in docs if x.get("ingested")) and sum(bool(x.get("compiled")) for x in docs) >= 8:
        done = True
        break

s = state()
print("FINAL_DONE", done, "graph=", s["meta"], "kp=", s["kp"], flush=True)
print("FINAL_DOCS", json.dumps([
    {k: x.get(k) for k in ("name", "status", "compiled", "ingested", "progress", "status_note")}
    for x in s["inv"].get("list", [])
], ensure_ascii=False), flush=True)
print("TASK", json.dumps(s["t"], ensure_ascii=False), flush=True)
print("ERRORS", c.errors()[-10:], flush=True)
c.screenshot(r"\\Mac\Home\kbwin-2064-gui\win2065-s701-after-compile.png")
c.ws.close()
raise SystemExit(0 if done else 1)
