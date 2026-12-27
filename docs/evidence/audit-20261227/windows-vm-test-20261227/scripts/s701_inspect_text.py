"""只读诊断：打印 Windows 2.0.65 知识页生成看到的 xlsx/pdf 文本和质量校验。"""
import json
import os
import sys
import urllib.request

APP = r"C:\kb60\知识中枢-2.0.60"
sys.path.insert(0, APP)
import storage_root  # noqa: E402
os.environ.update(storage_root.env_for(r"C:\kb-root60"))
import knot  # noqa: E402
import kpage_quality as kq  # noqa: E402
from urllib.parse import quote  # noqa: E402

print("SRC_ROOT", knot.SRC_ROOT, flush=True)
for name in ["s701-值班安排表.xlsx", "s701-机房出入管理办法.pdf"]:
    path = os.path.join(knot.SRC_ROOT, name)
    t = knot.to_text(path)
    print("TEXT", name, "len", len(t), "repr", repr(t[:900]), flush=True)

url = "http://127.0.0.1:8766/api/kpages/" + quote("s701-值班安排表-8196d380")
with urllib.request.urlopen(url, timeout=10) as r:
    page = json.load(r)["page"]
t = knot.to_text(os.path.join(knot.SRC_ROOT, "s701-值班安排表.xlsx"))
ns = kq.norm(t)
for p in page.get("points", []):
    ne = kq.norm(p.get("evidence", ""))
    print("EVID", ne in ns, repr(p.get("evidence")), "normlen", len(ne), flush=True)
print("NORM_SRC_HEAD", repr(ns[:900]), flush=True)
