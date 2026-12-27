"""WIN2065-S701：修复后 Wiki 页展示 8 张知识页（含五类新格式）。"""
import json
import re
import time

from cdp_lib import CDP

c = CDP()
c.events.clear()
c.ev("go('wiki', document.querySelector('.nav-item[data-page=\"wiki\"]'))")
time.sleep(3)
txt = c.ev("document.querySelector('#v-wiki').innerText")
kp = json.loads(c.ev("fetch('/api/kpages?limit=100').then(r=>r.text())"))
norm = re.sub(r"\s+", " ", txt)
checks = {"私有文档库": "私有文档库" in norm, "八页总数": "8 个页面" in norm, "八页进度": "知识页 8/9" in norm}
print("KP_TOTAL", kp.get("total"), flush=True)
print("WIKI_CHECKS", checks, flush=True)
print("WIKI_TEXT_HEAD", txt[:300].replace("\n", " | "), flush=True)
print("ERRORS", c.errors()[-10:], flush=True)
ok = kp.get("total") == 8 and all(checks.values())
c.screenshot(r"\\Mac\Home\kbwin-2064-gui\win2065-s701-wiki.png")
c.ws.close()
raise SystemExit(0 if ok else 1)
