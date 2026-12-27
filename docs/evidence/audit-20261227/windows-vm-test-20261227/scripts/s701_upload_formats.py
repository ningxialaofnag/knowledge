"""WIN2065-S701：在 2.0.65 测试实例的真实 WebView2 文档管理页逐个上传多格式样本。"""
import json
import time

from cdp_lib import CDP

FILES = [
    "s701-值班安排表.xlsx",
    "s701-消防演练方案.pptx",
    "s701-机房出入管理办法.pdf",
    "s701-访客登记字段.csv",
    "s701-应急联络页.html",
]

c = CDP()
c.ev("go('docs', document.querySelector('.nav-item[data-page=\"docs\"]'))")
c.wait("!!(document.querySelector('#docsFrame').contentDocument && document.querySelector('#docsFrame').contentDocument.getElementById('docsTabUpload'))", 30)
c.ev("document.querySelector('#docsFrame').contentDocument.getElementById('docsTabUpload').click()")
c.wait("!!document.querySelector('#docsFrame').contentDocument.getElementById('fsFileInput')", 30)


def inv():
    return json.loads(c.ev("fetch('/api/doc_inventory?page_size=200').then(r=>r.text())"))


base = inv()
print("BEFORE total=%d counts=%s" % (base["total"], base.get("counts")), flush=True)
print("BEFORE_NAMES", [x["name"] for x in base.get("list", [])], flush=True)

all_ok = True
for name in FILES:
    path = "C:\\kbwin-2064-gui\\" + name
    obj = c.ev_object("document.querySelector('#docsFrame').contentDocument.getElementById('fsFileInput')")
    c.cmd("DOM.setFileInputFiles", {"files": [path], "objectId": obj})
    print("SUBMITTED", name, path, flush=True)
    row = None
    seen = None
    for i in range(150):
        time.sleep(2)
        cur = inv()
        row = next((x for x in cur.get("list", []) if x.get("name") == name), None)
        if row:
            key = (row.get("status"), row.get("compiled"), row.get("ingested"),
                   row.get("progress"), row.get("status_note"))
        else:
            key = None
        if key != seen:
            print("T+%03ds" % ((i + 1) * 2), key, flush=True)
            seen = key
        if row and row.get("status") == "completed" and row.get("ingested"):
            print("AUTO_INGEST_OK", name, "total=%d" % cur["total"], flush=True)
            break
    else:
        all_ok = False
        print("AUTO_INGEST_TIMEOUT", name, "row=", json.dumps(row, ensure_ascii=False), flush=True)

final = inv()
print("AFTER total=%d counts=%s" % (final["total"], final.get("counts")), flush=True)
print("AFTER_DOCS", json.dumps([
    {k: x.get(k) for k in ("name", "status", "status_note", "progress", "compiled", "ingested")}
    for x in final.get("list", [])
], ensure_ascii=False), flush=True)
print("INGEST_STATUS", c.ev("fetch('/api/ingest/status').then(r=>r.text())")[:1200], flush=True)
print("ERRORS", c.errors()[-10:], flush=True)
print("ALL_OK", all_ok, flush=True)
c.screenshot(r"\\Mac\Home\kbwin-2064-gui\win2065-s701-after-upload.png")
c.ws.close()
raise SystemExit(0 if all_ok else 1)
