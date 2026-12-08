// channels/node/src/kbclient.mjs — 调知识中枢的 HTTP 客户端。
//
// 只有三个正经接口（外加两个运维接口），协议见 agent/im.py 头部注释：
//
//   POST /api/im/inbound   {channel,user_id,text,attachments,msg_id} → {run_id}
//   GET  /api/im/events    ?run_id=&since=&timeout=  → {events,cursor,done,reply}
//   POST /api/im/ack       {run_id,cursor}           → {ok}
//
// 约定：
//   - inbound 幂等（带 msg_id 时服务端去重），网络错误可以放心重试。
//   - events 是长轮询，超时返回空 events 属正常；网络错误由调用方决定重试。
//   - 所有请求都带超时，绝不允许一个卡住的连接把通道吊死。

export class KbError extends Error {
  constructor(message, { status = 0, code = '', body = null } = {}) {
    super(message);
    this.name = 'KbError';
    this.status = status;
    this.code = code;
    this.body = body;
  }
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export class KbClient {
  constructor({ base, channel = 'console', logger, timeoutMs = 15000 } = {}) {
    this.base = (base || 'http://127.0.0.1:8765').replace(/\/+$/, '');
    this.channel = channel;
    this.log = logger;
    this.timeoutMs = timeoutMs;
  }

  async _json(path, { method = 'GET', body = null, timeoutMs = null } = {}) {
    const url = this.base + path;
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), timeoutMs || this.timeoutMs);
    try {
      const res = await fetch(url, {
        method,
        headers: body ? { 'Content-Type': 'application/json' } : undefined,
        body: body ? JSON.stringify(body) : undefined,
        signal: ctrl.signal,
      });
      const text = await res.text();
      let data = null;
      try { data = text ? JSON.parse(text) : null; } catch { data = { raw: text }; }
      if (!res.ok) {
        const msg = (data && (data.error || data.message)) || `HTTP ${res.status}`;
        throw new KbError(msg, { status: res.status, body: data });
      }
      return data || {};
    } catch (e) {
      if (e instanceof KbError) throw e;
      if (e.name === 'AbortError') {
        throw new KbError(`请求超时 ${(timeoutMs || this.timeoutMs)}ms: ${path}`, { code: 'timeout' });
      }
      throw new KbError(`连不上知识中枢(${this.base}): ${e.message}`, { code: 'network' });
    } finally {
      clearTimeout(t);
    }
  }

  /**
   * 投递消息。网络层错误自动重试（服务端按 msg_id 去重，不会重复执行）。
   * 业务错误（400/500）直接抛出，让上层告诉用户。
   */
  async inbound({ userId, text = '', attachments = null, msgId = null, model = null }, { retries = 3 } = {}) {
    const payload = {
      channel: this.channel,
      user_id: String(userId || 'unknown'),
      text: text || '',
      msg_id: msgId || null,
    };
    if (attachments && attachments.length) payload.attachments = attachments;
    if (model) payload.model = model;

    let lastErr = null;
    for (let i = 0; i <= retries; i += 1) {
      try {
        return await this._json('/api/im/inbound', {
          method: 'POST', body: payload, timeoutMs: 30000,
        });
      } catch (e) {
        lastErr = e;
        const retriable = e.code === 'network' || e.code === 'timeout' ||
          e.status === 502 || e.status === 503 || e.status === 504;
        if (!retriable || i === retries) break;
        const wait = Math.min(8000, 500 * 2 ** i) + Math.floor(Math.random() * 300);
        this.log?.warn(`投递失败，${wait}ms 后重试（${i + 1}/${retries}）: ${e.message}`);
        await sleep(wait);
      }
    }
    throw lastErr;
  }

  async events(runId, { since = 0, timeout = 25, wait = true } = {}) {
    const q = new URLSearchParams({
      run_id: runId,
      since: String(int(since)),
      timeout: String(Math.max(0, Math.min(60, int(timeout)))),
      wait: wait ? '1' : '0',
    });
    // 长轮询的服务端等待时间之外再留 10s 传输余量
    return this._json(`/api/im/events?${q}`, { timeoutMs: (Number(timeout) + 15) * 1000 });
  }

  async ack(runId, cursor) {
    return this._json('/api/im/ack', {
      method: 'POST', body: { run_id: runId, cursor: int(cursor) }, timeoutMs: 8000,
    });
  }

  async pending({ limit = 20 } = {}) {
    return this._json(`/api/im/pending?channel=${encodeURIComponent(this.channel)}&limit=${int(limit)}`);
  }

  async health() {
    return this._json('/api/im/health', { timeoutMs: 5000 });
  }
}

function int(v) {
  const n = Number(v);
  return Number.isFinite(n) && n >= 0 ? Math.floor(n) : 0;
}
