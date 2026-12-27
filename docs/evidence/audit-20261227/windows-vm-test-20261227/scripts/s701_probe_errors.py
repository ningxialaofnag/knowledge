"""只读诊断：刷新 2.0.65 Windows 测试实例并列出网络失败/控制台错误的具体 URL。"""
import json
import time

from cdp_lib import CDP

c = CDP()
c.events.clear()
c.ev("location.reload()")
time.sleep(8)
c.pump(8)
reqs = {}
for m in c.events:
    meth = m.get("method", "")
    p = m.get("params", {})
    if meth == "Network.requestWillBeSent":
        reqs[p.get("requestId")] = (p.get("request", {}).get("method"), p.get("request", {}).get("url"))
    elif meth == "Network.loadingFailed":
        print("FAILED", reqs.get(p.get("requestId")), p.get("errorText"), p.get("type"), flush=True)
    elif meth == "Network.responseReceived":
        if int(p.get("response", {}).get("status", 0)) >= 400:
            print("HTTP", p["response"].get("status"), reqs.get(p.get("requestId")), flush=True)
    elif meth == "Log.entryAdded":
        e = p.get("entry", {})
        if e.get("level") in ("error", "warning"):
            print("LOG", e.get("level"), e.get("text"), e.get("url"), flush=True)
    elif meth == "Runtime.exceptionThrown":
        print("EXC", json.dumps(p, ensure_ascii=False)[:500], flush=True)
    elif meth == "Runtime.consoleAPICalled" and p.get("type") in ("error", "warning"):
        vals = " ".join(str(x.get("value", x.get("description", "")))[:300] for x in (p.get("args") or []))
        print("CONSOLE", p.get("type"), vals, flush=True)
print("REQUESTS", len(reqs), "EVENTS", len(c.events), flush=True)
print("PAGE", c.ev("location.href + ' | ' + document.title"), flush=True)
c.ws.close()
