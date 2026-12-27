"""WIN2065-S701：设置页点“生成知识页 50”，检查五种新格式都产出知识页。"""
import json
import time

from cdp_lib import CDP

EXPECT = {
    "s701-值班安排表.xlsx", "s701-消防演练方案.pptx", "s701-机房出入管理办法.pdf",
    "s701-访客登记与升级规则.csv", "s701-应急联络页.html",
}
c = CDP()
c.events.clear()


def kp():
    return json.loads(c.ev("fetch('/api/kpages?limit=100').then(r=>r.text())"))


b = kp()
print("BEFORE_KP", b["total"], "sources=", [p.get("source") for p in b.get("pages", [])], flush=True)
c.ev("go('settings', document.querySelector('.nav-item[data-page=settings]'))")
time.sleep(1)
clicked = c.ev("""(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.offsetParent!==null && (x.getAttribute('onclick')||'').includes("runTask('gen_kpages'")); if(!b)return false; b.click(); return b.innerText.trim()})()""")
print("CLICKED", clicked, flush=True)
print("TOAST", c.ev("[...document.querySelectorAll('.toast')].map(x=>x.innerText.trim()).join(' | ')"), flush=True)

seen = None
done = False
for i in range(180):
    time.sleep(2)
    cur = kp()
    pages = cur.get("pages", [])
    key = (cur.get("total"), [(p.get("source"), (p.get("quality") or {}).get("score")) for p in pages])
    if key != seen:
        print("T+%03ds" % ((i + 1) * 2), "total=", cur.get("total"), "sources=",
              [p.get("source") for p in pages], flush=True)
        seen = key
    got = {p.get("source") for p in pages}
    if EXPECT.issubset(got) and (cur.get("total") or 0) >= len(pages) and not c.ev("fetch('/api/task_status').then(r=>r.json()).then(j=>!!(j.tasks && j.tasks.gen_kpages && j.tasks.gen_kpages.alive))"):
        done = True
        break

cur = kp()
print("FINAL_DONE", done, "total=", cur.get("total"), flush=True)
print("FINAL_PAGES", json.dumps([
    {"id": p.get("id"), "title": p.get("title"), "source": p.get("source"),
     "score": (p.get("quality") or {}).get("score")} for p in cur.get("pages", [])
], ensure_ascii=False), flush=True)
print("TASK", c.ev("fetch('/api/task_status').then(r=>r.text())")[:800], flush=True)
print("ERRORS", c.errors()[-10:], flush=True)
c.screenshot(r"\\Mac\Home\kbwin-2064-gui\win2065-s701-kpages.png")
c.ws.close()
raise SystemExit(0 if done else 1)
