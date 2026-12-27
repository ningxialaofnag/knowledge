"""仅测试知识根：移除 xlsx/pdf 的旧知识页与状态，用修复后代码重新真实生成。"""
import glob
import json
import os
import sys

APP = r"C:\kb60\知识中枢-2.0.60"
sys.path.insert(0, APP)
import storage_root  # noqa: E402

os.environ.update(storage_root.env_for(r"C:\kb-root60"))
import knot  # noqa: E402

TARGETS = {"s701-值班安排表.xlsx", "s701-机房出入管理办法.pdf"}
name_of = lambda p: os.path.basename(p)  # noqa: E731

st = knot.load_state()
print("BEFORE done=", [name_of(p) for p in st.get("done", [])], flush=True)
print("BEFORE failed=", [name_of(p) for p in st.get("failed", [])], flush=True)
print("BEFORE attempts=", {name_of(k): v for k, v in (st.get("failed_attempts") or {}).items()}, flush=True)
removed = []
for f in glob.glob(os.path.join(knot.PAGES_DIR, "*.json")):
    try:
        d = json.load(open(f, encoding="utf-8"))
    except Exception:
        continue
    if d.get("source") in TARGETS:
        os.remove(f)
        removed.append(d.get("source"))
st["done"] = [p for p in st.get("done", []) if name_of(p) not in TARGETS]
st["failed"] = [p for p in st.get("failed", []) if name_of(p) not in TARGETS]
st["failed_attempts"] = {k: v for k, v in (st.get("failed_attempts") or {}).items() if name_of(k) not in TARGETS}
knot.save_state(st)
print("REMOVED_PAGE_FILES", removed, flush=True)
print("AFTER done=", [name_of(p) for p in st.get("done", [])], flush=True)
print("AFTER failed=", [name_of(p) for p in st.get("failed", [])], flush=True)
