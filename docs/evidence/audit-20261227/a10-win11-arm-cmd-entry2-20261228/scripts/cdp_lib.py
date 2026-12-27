"""Windows WebView2 CDP 小工具：只用于测试实例的日常 GUI 验收。"""
import base64
import json
import time
import urllib.request

import websocket


class CDP:
    def __init__(self, port=9222):
        self.port = port
        with urllib.request.urlopen("http://127.0.0.1:%d/json/list" % port, timeout=5) as r:
            rows = json.load(r)
        target = None
        for row in rows:
            if row.get("type") == "page" and str(row.get("url", "")).startswith("http"):
                target = row
                break
        if not target:
            raise RuntimeError("no page target")
        self.target = target
        self.ws = websocket.create_connection(target["webSocketDebuggerUrl"], timeout=60)
        self.seq = 0
        self.events = []
        for m in ("Runtime.enable", "Page.enable", "Log.enable", "Network.enable"):
            self.cmd(m)

    def cmd(self, method, params=None):
        self.seq += 1
        i = self.seq
        self.ws.send(json.dumps({"id": i, "method": method, "params": params or {}}))
        deadline = time.time() + 60
        while time.time() < deadline:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == i:
                if "error" in msg:
                    raise RuntimeError("%s: %s" % (method, msg["error"]))
                return msg.get("result", {})
            self.events.append(msg)
        raise TimeoutError(method)

    def pump(self, seconds=0.5):
        self.ws.settimeout(seconds)
        end = time.time() + seconds
        while time.time() < end:
            try:
                self.events.append(json.loads(self.ws.recv()))
            except Exception:
                break
        self.ws.settimeout(60)

    def ev(self, expr, await_promise=True):
        r = self.cmd("Runtime.evaluate", {"expression": expr, "returnByValue": True,
                                          "awaitPromise": await_promise, "userGesture": True})
        if r.get("exceptionDetails"):
            raise RuntimeError("JS exception: " + str(r["exceptionDetails"])[:800])
        return r["result"].get("value")

    def ev_object(self, expr):
        r = self.cmd("Runtime.evaluate", {"expression": expr, "returnByValue": False,
                                          "awaitPromise": True, "userGesture": True})
        if r.get("exceptionDetails"):
            raise RuntimeError("JS exception: " + str(r["exceptionDetails"])[:800])
        return r["result"].get("objectId")

    def wait(self, expr, timeout=30, interval=0.5):
        end = time.time() + timeout
        last = None
        while time.time() < end:
            try:
                last = self.ev(expr)
                if last:
                    return last
            except Exception as exc:  # noqa: BLE001
                last = "ERR:" + str(exc)[:120]
            time.sleep(interval)
        raise TimeoutError("wait %s; last=%r" % (expr[:120], last))

    def screenshot(self, path):
        r = self.cmd("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
        with open(path, "wb") as f:
            f.write(base64.b64decode(r["data"]))
        return path

    def errors(self):
        out = []
        for m in self.events:
            meth = m.get("method", "")
            if meth == "Runtime.exceptionThrown":
                out.append("EXC " + json.dumps(m.get("params", {}), ensure_ascii=False)[:500])
            elif meth == "Log.entryAdded":
                e = m.get("params", {}).get("entry", {})
                if e.get("level") in ("error", "warning"):
                    out.append("LOG %s %s" % (e.get("level"), str(e.get("text"))[:300]))
            elif meth == "Runtime.consoleAPICalled":
                p = m.get("params", {})
                if p.get("type") in ("error", "warning"):
                    vals = " ".join(str(x.get("value", x.get("description", "")))[:300]
                                     for x in (p.get("args") or []))
                    out.append("CONSOLE %s %s" % (p.get("type"), vals))
        return out
