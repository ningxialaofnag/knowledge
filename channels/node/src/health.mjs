// channels/node/src/health.mjs — 本地健康口（只监听回环）。
//
// 运维和 T3.7 的告警都从这里读：
//   GET /health → {ok, adapter, queue, active, lastError, ...}
// 端口被占不致命：记一条警告继续跑，通道本身不靠它活着。

import http from 'node:http';

export function startHealth({ host = '127.0.0.1', port = 8767, getStatus, log }) {
  const server = http.createServer((req, res) => {
    if (req.url === '/health' || req.url === '/' || req.url.startsWith('/health?')) {
      let st = {};
      try { st = getStatus() || {}; } catch (e) { st = { ok: false, error: e.message }; }
      const body = JSON.stringify({
        ok: true,
        service: 'kb-channel',
        pid: process.pid,
        uptimeSec: Math.round(process.uptime()),
        ...st,
        lastError: st.lastError || '',
        ts: Date.now(),
      });
      res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
      res.end(body);
      return;
    }
    res.writeHead(404, { 'Content-Type': 'application/json; charset=utf-8' });
    res.end(JSON.stringify({ ok: false, error: 'not found' }));
  });

  return new Promise((resolve) => {
    server.once('error', (e) => {
      log?.warn(`健康口 ${host}:${port} 起不来（${e.code || e.message}），通道继续跑`);
      resolve({ close: () => {}, port: 0 });
    });
    server.listen(port, host, () => {
      log?.info(`健康口 http://${host}:${port}/health`);
      resolve({
        port,
        close: () => new Promise((r) => server.close(() => r())),
      });
    });
  });
}
