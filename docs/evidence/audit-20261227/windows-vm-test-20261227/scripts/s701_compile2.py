"""WIN2065-S701：第二次设置页“编译文档 30”，验证达标长度的 CSV 能进入知识图谱。"""
import json
import time

from cdp_lib import CDP

TARGET = "s701-访客登记与升级规则.csv"
c = CDP()
c.events.clear()


def state():
    raw = c.ev("""(async()=>{const j=async u=>{try{return await (await fetch(u)).json()}catch(e){return {__err:String(e)}}}; const [i,t,n,k,m]=await Promise.all([j('/api/doc_inventory?page_size=200'),j('/api/task_status'),j('/api/nebula/meta'),j('/api/kpages?limit=100'),j('/api/ingest/status')]); return JSON.stringify({inv:i,t:t.tasks,meta:{nodes:n.total_nodes,edges:n.total_edges},kp:k.total,ingest:m})})()""")
    return json.loads(raw)


def row_of(s, name):
    return next((x for x in s["inv"].get("list", []) if x.get("name") == name), None)


s0 = state()
print("BEFORE graph=", s0["meta"], "kp=", s0["kp"], "compiled=", sum(bool(x.get("compiled")) for x in s0["inv"].get("list", [])), flush=True)
print("BEFORE_TARGET", json.dumps(row_of(s0, TARGET), ensure_ascii=False), flush=True)
c.ev("go('settings', document.querySelector('.nav-item[data-page=settings]'))")
time.sleep(1)
clicked = c.ev("""(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.offsetParent!==null && (x.getAttribute('onclick')||'').includes("runTask('compile_docs'")); if(!b)return false; b.click(); return b.innerText.trim()})()""")
print("CLICKED", clicked, flush=True)
time.sleep(2)
print("TOAST", c.ev("[...document.querySelectorAll('.toast')].map(x=>x.innerText.trim()).join(' | ')"), flush=True)

saw_alive = False
done = False
seen = None
for i in range(120):
    time.sleep(3)
    s = state()
    docs = s["inv"].get("list", [])
    task = s["t"].get("compile_docs") or {}
    alive = task.get("alive")
    if alive:
        saw_alive = True
    target = row_of(s, TARGET)
    key = (sum(bool(x.get("compiled")) for x in docs), s["meta"], s["kp"], alive,
           target.get("compiled") if target else None)
    if key != seen:
        print("T+%03ds" % ((i + 1) * 3), "compiled=", sum(bool(x.get("compiled")) for x in docs),
              "target=", (target or {}).get("compiled"), "graph=", s["meta"], "kp=", s["kp"], "alive=", alive, flush=True)
        seen = key
    if target and target.get("compiled") and not alive:
        done = True
        break

s = state()
print("FINAL_DONE", done, "graph=", s["meta"], "kp=", s["kp"], flush=True)
print("FINAL_DOCS", json.dumps([
    {k: x.get(k) for k in ("name", "status", "compiled", "ingested", "progress")}
    for x in s["inv"].get("list", [])
], ensure_ascii=False), flush=True)
print("TASK", json.dumps(s["t"], ensure_ascii=False), flush=True)
print("ERRORS", c.errors()[-10:], flush=True)
c.screenshot(r"\\Mac\Home\kbwin-2064-gui\win2065-s701-after-compile2.png")
c.ws.close()
raise SystemExit(0 if done else 1)
