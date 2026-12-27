"""WIN2065-S701：重新上传超过 100 字阈值的 CSV（首个 73 字样本按设计判内容过短）。"""
import json
import time

from cdp_lib import CDP

NAME = "s701-访客登记与升级规则.csv"
c = CDP()
c.events.clear()
c.ev("go('docs', document.querySelector('.nav-item[data-page=\"docs\"]'))")
c.wait("!!(document.querySelector('#docsFrame').contentDocument && document.querySelector('#docsFrame').contentDocument.getElementById('docsTabUpload'))", 30)
c.ev("document.querySelector('#docsFrame').contentDocument.getElementById('docsTabUpload').click()")
c.wait("!!document.querySelector('#docsFrame').contentDocument.getElementById('fsFileInput')", 30)


def inv():
    return json.loads(c.ev("fetch('/api/doc_inventory?page_size=200').then(r=>r.text())"))


print("BEFORE_CSV2", next((x for x in inv().get("list", []) if x["name"] == NAME), None), flush=True)
obj = c.ev_object("document.querySelector('#docsFrame').contentDocument.getElementById('fsFileInput')")
c.cmd("DOM.setFileInputFiles", {"files": ["C:\\kbwin-2064-gui\\" + NAME], "objectId": obj})
print("SUBMITTED", NAME, flush=True)
row = None
seen = None
for i in range(120):
    time.sleep(2)
    cur = inv()
    row = next((x for x in cur.get("list", []) if x.get("name") == NAME), None)
    key = None if row is None else (row.get("status"), row.get("ingested"), row.get("compiled"), row.get("progress"))
    if key != seen:
        print("T+%03ds" % ((i + 1) * 2), key, flush=True)
        seen = key
    if row and row.get("status") == "completed" and row.get("ingested"):
        print("AUTO_INGEST_OK", NAME, flush=True)
        break
print("FINAL_CSV2", json.dumps(row, ensure_ascii=False), flush=True)
print("ERRORS", c.errors()[-10:], flush=True)
c.ws.close()
raise SystemExit(0 if row and row.get("status") == "completed" and row.get("ingested") else 1)
