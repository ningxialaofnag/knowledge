// channels/node/src/adapters/feishu.mjs — 飞书（Lark）渠道实现。
//
// 这一层只做「飞书协议 ↔ 通道协议」的换算，不掺业务：
//   收：事件回调（HTTP）→ {userId,text,attachments,msgId}
//   发：文本 / 图片 / 文件 → im/v1/messages
//
// 为什么是 HTTP 回调而不是长连接：
//   飞书的长连接（WebSocket）只有官方 SDK 实现了握手协议，而官方 SDK
//   （@larksuiteoapi/node-sdk，含 protobuf 定义）在当前离线环境里取不到。
//   本服务坚持「零 npm 依赖」，所以只实现官方文档完整的回调模式。
//   回调要求飞书能访问到本机 —— 公网域名、内网穿透、或飞牛自带的远程访问都行。
//   如果以后把 SDK 放进 vendor/ 再把这里改成 dynamic import，长连接模式可以补上，
//   但那是「有 SDK 才做」的事，不能让没 SDK 的用户装不起来。
//
// 飞书 API 的三个必须处理的特性：
//   1. 回调必须 3 秒内返回，否则飞书重投 —— 所以先落盘再 ACK，处理放后台；
//   2. tenant_access_token 2 小时过期 —— 缓存到剩余 2 分钟再刷新；
//   3. 发消息有频率限制（约 5 条/秒）—— 用滑动窗口排队，不硬打。

import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';

import {
  verifySignature, parseCallback, messageText, messageAttachment,
} from '../feishu/inbound.mjs';
import { detectImageExt, safeName, saveInboxFile } from '../media.mjs';
import { segment } from '../format.mjs';

const DEFAULTS = {
  baseUrl: 'https://open.feishu.cn',
  mode: 'webhook',
  webhookHost: '0.0.0.0',
  webhookPort: 8780,
  webhookPath: '/feishu/event',
  textChunkLimit: 3000,
  maxFileBytes: 30 * 1024 * 1024,
  maxAttachmentBytes: 50 * 1024 * 1024,
  apiTimeoutMs: 20000,
  ratePerSecond: 5,
  maxTargets: 5000,
  maxBodyBytes: 2 * 1024 * 1024,
};

const TOKEN_INVALID_CODES = new Set([99991661, 99991663, 99991668]);
const RATE_LIMIT_CODES = new Set([99991400, 99991401]);
const IMAGE_EXT = new Set(['.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp']);
const FILE_TYPES = {
  '.opus': 'opus', '.mp4': 'mp4', '.pdf': 'pdf',
  '.doc': 'doc', '.docx': 'doc',
  '.xls': 'xls', '.xlsx': 'xls',
  '.ppt': 'ppt', '.pptx': 'ppt',
};

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function feishuError(message, { code = 0, status = 0 } = {}) {
  const err = new Error(`${message}（code=${code} HTTP ${status}）`);
  err.feishuCode = code;
  err.status = status;
  return err;
}

/** 滑动窗口限流：默认每秒最多 5 条。 */
class RateLimiter {
  constructor(perSecond, log) {
    this.n = Math.max(1, perSecond);
    this.log = log;
    this.win = [];
  }

  async take() {
    for (;;) {
      const now = Date.now();
      this.win = this.win.filter((t) => now - t < 1000);
      if (this.win.length < this.n) {
        this.win.push(now);
        return;
      }
      const wait = 1000 - (now - this.win[0]) + 20;
      this.log.info(`飞书发送频率受限（${this.win.length}/${this.n} 每秒），等 ${Math.ceil(wait / 1000)}s`);
      await sleep(wait);
    }
  }
}

export function createFeishuAdapter({ cfg, log }) {
  const opt = { ...DEFAULTS, ...(cfg.feishu || {}) };
  const stateDir = path.join(cfg.home, 'feishu');
  const spoolDir = path.join(stateDir, 'pending');
  const targetsFile = path.join(stateDir, 'targets.json');
  const inboxDir = cfg.inboxDir || path.join(cfg.home, 'im_inbox');

  const state = {
    token: '',
    tokenExp: 0,
    server: null,
    onMessage: null,
    targets: new Map(),
    seen: new Map(),          // eventId → 时间，防飞书重投
    limiter: new RateLimiter(opt.ratePerSecond, log),
    counts: { events: 0, delivered: 0, duplicates: 0, files: 0, errors: 0, replays: 0 },
    lastError: '',
    webhookPort: 0,
    startedAt: 0,
    inFlight: new Set(),
  };

  function requireCreds() {
    if (!opt.appId || !opt.appSecret) {
      throw Object.assign(new Error(
        `飞书未配置：请在 ${opt.file || path.join(cfg.home, 'feishu.json')} 里填 app_id / app_secret`
        + '（或设环境变量 FEISHU_APP_ID / FEISHU_APP_SECRET）',
      ), { fatal: true });
    }
  }

  // ── 租户令牌 ───────────────────────────────────────────────
  async function tenantToken(force = false) {
    if (!force && state.token && Date.now() < state.tokenExp - 120000) return state.token;
    const res = await fetch(`${opt.baseUrl.replace(/\/+$/, '')}/open-apis/auth/v3/tenant_access_token/internal`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ app_id: opt.appId, app_secret: opt.appSecret }),
      signal: AbortSignal.timeout(opt.apiTimeoutMs),
    });
    const data = await res.json().catch(() => ({}));
    if (data.code !== 0 || !data.tenant_access_token) {
      throw feishuError(`获取 tenant_access_token 失败：${data.msg || '未知错误'}`, {
        code: data.code, status: res.status,
      });
    }
    state.token = data.tenant_access_token;
    state.tokenExp = Date.now() + (Number(data.expire) || 7200) * 1000;
    log.info(`飞书 tenant_access_token 已刷新（${Math.round((Number(data.expire) || 7200) / 60)} 分钟有效）`);
    return state.token;
  }

  // ── 通用 HTTP 调用 ─────────────────────────────────────────
  async function apiRequest(apiPath, {
    method = 'GET', query = null, body = undefined, form = null,
    retries = 2, timeout = null,
  } = {}) {
    const base = opt.baseUrl.replace(/\/+$/, '');
    const url = new URL(base + apiPath);
    if (query) for (const [k, v] of Object.entries(query)) url.searchParams.set(k, String(v));

    let attempt = 0;
    let refreshed = false;
    for (;;) {
      const token = await tenantToken();
      const headers = { Authorization: `Bearer ${token}` };
      let payload;
      if (typeof form === 'function') payload = form();
      else if (body !== undefined) {
        headers['Content-Type'] = 'application/json; charset=utf-8';
        payload = JSON.stringify(body);
      }

      let res;
      try {
        res = await fetch(url, {
          method, headers, body: payload,
          signal: AbortSignal.timeout(timeout || opt.apiTimeoutMs),
        });
      } catch (e) {
        if (attempt < retries) {
          const wait = 500 * 2 ** attempt;
          log.warn(`飞书请求失败（${apiPath}），${wait}ms 后重试：${e.message}`);
          attempt += 1;
          await sleep(wait);
          continue;
        }
        throw feishuError(`飞书请求失败：${e.message}`, { code: 'network' });
      }

      const ct = res.headers.get('content-type') || '';
      if (!ct.includes('application/json')) {
        if (!res.ok) throw feishuError(`飞书返回 HTTP ${res.status}`, { status: res.status });
        return { ok: true, buffer: Buffer.from(await res.arrayBuffer()), headers: res.headers };
      }

      const data = await res.json().catch(() => ({}));
      if (data.code === 0) return data;

      if (TOKEN_INVALID_CODES.has(Number(data.code)) && !refreshed) {
        refreshed = true;
        state.token = '';
        log.warn(`飞书令牌失效（${data.code}），刷新后重试`);
        continue;
      }
      if ((RATE_LIMIT_CODES.has(Number(data.code)) || res.status === 429) && attempt < retries) {
        attempt += 1;
        const wait = 1200 * attempt;
        log.warn(`飞书限流（${data.code}），${wait}ms 后重试`);
        await sleep(wait);
        continue;
      }
      if (res.status >= 500 && attempt < retries) {
        attempt += 1;
        await sleep(500 * 2 ** attempt);
        continue;
      }
      throw feishuError(`飞书接口错误：${data.msg || '未知错误'}`, { code: data.code, status: res.status });
    }
  }

  // ── 发消息 ─────────────────────────────────────────────────
  function targetOf(openId) {
    const t = state.targets.get(String(openId));
    if (t && t.chatId) return { receiveId: t.chatId, receiveIdType: 'chat_id', chatType: t.chatType || '' };
    return { receiveId: String(openId), receiveIdType: 'open_id', chatType: '' };
  }

  async function sendMessage(receiveId, receiveIdType, msgType, content) {
    await state.limiter.take();
    const res = await apiRequest('/open-apis/im/v1/messages', {
      method: 'POST',
      query: { receive_id_type: receiveIdType },
      body: {
        receive_id: receiveId,
        msg_type: msgType,
        content: JSON.stringify(content),
      },
    });
    return res?.data?.message_id || '';
  }

  function saveTargets() {
    try {
      fs.mkdirSync(stateDir, { recursive: true, mode: 0o700 });
      const obj = {};
      for (const [k, v] of state.targets) obj[k] = v;
      const tmp = targetsFile + '.tmp';
      fs.writeFileSync(tmp, JSON.stringify(obj), { mode: 0o600 });
      fs.renameSync(tmp, targetsFile);
    } catch (e) {
      log.warn(`飞书会话映射写盘失败（不影响本次回复）：${e.message}`);
    }
  }

  function loadTargets() {
    try {
      const raw = JSON.parse(fs.readFileSync(targetsFile, 'utf8'));
      for (const [k, v] of Object.entries(raw || {})) {
        if (v && v.chatId) state.targets.set(k, v);
      }
      log.info(`已恢复 ${state.targets.size} 个飞书会话映射`);
    } catch (e) {
      if (e.code !== 'ENOENT') log.warn(`飞书会话映射读不了，按空启动：${e.message}`);
    }
  }

  async function uploadFile(filePath, name) {
    const buf = fs.readFileSync(filePath);
    const fname = safeName(name || path.basename(filePath));
    const ext = path.extname(fname).toLowerCase();
    const res = await apiRequest('/open-apis/im/v1/files', {
      method: 'POST',
      form: () => {
        const fd = new FormData();
        fd.append('file_type', FILE_TYPES[ext] || 'stream');
        fd.append('file_name', fname);
        fd.append('file', new Blob([buf]), fname);
        return fd;
      },
    });
    const key = res?.data?.file_key;
    if (!key) throw feishuError('上传文件后没拿到 file_key', { code: res?.code });
    return key;
  }

  async function uploadImage(filePath, name) {
    const buf = fs.readFileSync(filePath);
    const fname = safeName(name || path.basename(filePath));
    const res = await apiRequest('/open-apis/im/v1/images', {
      method: 'POST',
      form: () => {
        const fd = new FormData();
        fd.append('image_type', 'message');
        fd.append('image', new Blob([buf]), fname);
        return fd;
      },
    });
    const key = res?.data?.image_key;
    if (!key) throw feishuError('上传图片后没拿到 image_key', { code: res?.code });
    return key;
  }

  // ── 收消息：下载附件 ───────────────────────────────────────
  async function downloadResource(messageId, att) {
    const q = new URLSearchParams({ type: att.type });
    const url = `${opt.baseUrl.replace(/\/+$/, '')}/open-apis/im/v1/messages/`
      + `${encodeURIComponent(messageId)}/resources/${encodeURIComponent(att.fileKey)}?${q}`;
    const token = await tenantToken();
    const res = await fetch(url, {
      headers: { Authorization: `Bearer ${token}` },
      signal: AbortSignal.timeout(Math.max(opt.apiTimeoutMs, 60000)),
    });
    const ct = res.headers.get('content-type') || '';
    if (!res.ok || ct.includes('application/json')) {
      let detail = `HTTP ${res.status}`;
      if (ct.includes('application/json')) {
        const j = await res.json().catch(() => ({}));
        detail = `${j.msg || detail}（code=${j.code}）`;
      }
      throw feishuError(`下载飞书附件失败：${detail}`, { status: res.status });
    }
    const declared = Number(res.headers.get('content-length') || 0);
    if (declared > opt.maxAttachmentBytes) {
      throw feishuError(`附件 ${(declared / 1048576).toFixed(1)}MB 超过上限 ${(opt.maxAttachmentBytes / 1048576).toFixed(0)}MB`);
    }
    const buf = Buffer.from(await res.arrayBuffer());
    if (buf.length > opt.maxAttachmentBytes) {
      throw feishuError(`附件 ${(buf.length / 1048576).toFixed(1)}MB 超过上限`);
    }
    return buf;
  }

  async function saveAttachment(messageId, att) {
    const buf = await downloadResource(messageId, att);
    if (att.kind === 'image') {
      const name = `image.${detectImageExt(buf)}`;
      const p = saveInboxFile(inboxDir, buf, name);
      state.counts.files += 1;
      return { kind: 'image', name, path: p };
    }
    const name = safeName(att.name, 'file.bin');
    const p = saveInboxFile(inboxDir, buf, name);
    state.counts.files += 1;
    return { kind: 'file', name, path: p };
  }

  // ── 事件处理 ───────────────────────────────────────────────
  function spoolPath(eventId) {
    return path.join(spoolDir, `${String(eventId || 'unknown').replace(/[^\w.-]/g, '_')}.json`);
  }

  function spoolWrite(evt) {
    try {
      fs.mkdirSync(spoolDir, { recursive: true, mode: 0o700 });
      fs.writeFileSync(spoolPath(evt.eventId), JSON.stringify(evt), { mode: 0o600 });
    } catch (e) {
      log.warn(`事件落盘失败（继续处理，崩溃时可能丢这一条）：${e.message}`);
    }
  }

  function spoolDone(eventId) {
    try { fs.unlinkSync(spoolPath(eventId)); } catch { /* 已经没了 */ }
  }

  async function processEvent(evt) {
    state.counts.events += 1;
    if (evt.eventType !== 'im.message.receive_v1') return;
    const message = evt.event?.message;
    const sender = evt.event?.sender;
    if (!message) return;
    if (sender?.sender_type && sender.sender_type !== 'user') return;

    const openId = String(sender?.sender_id?.open_id || '').trim();
    if (!openId) { log.warn('飞书事件没有 sender.open_id，跳过'); return; }

    const text = messageText(message);
    const att = messageAttachment(message);
    const attachments = [];
    let attachFailed = '';
    if (att) {
      try {
        attachments.push(await saveAttachment(message.message_id, att));
      } catch (e) {
        state.counts.errors += 1;
        attachFailed = att.name;
        log.warn(`飞书附件没下下来：${e.message}`);
      }
    }
    // 纯附件消息下载失败时不能静默丢掉：至少让智能体/用户知道「收到了但没拿到」
    const deliverText = text || (attachFailed
      ? `（收到附件「${attachFailed}」，但下载失败，请重发一次）` : '');
    if (!deliverText && !attachments.length) return;

    // 记下 open_id → chat_id：私聊和群聊都要能回对地方
    if (message.chat_id) {
      state.targets.set(openId, {
        chatId: String(message.chat_id),
        chatType: String(message.chat_type || ''),
        at: Date.now(),
      });
      if (state.targets.size > opt.maxTargets) {
        const oldest = [...state.targets.entries()].sort((a, b) => (a[1].at || 0) - (b[1].at || 0))[0];
        if (oldest) state.targets.delete(oldest[0]);
      }
      saveTargets();
    }

    const msgId = `fs_${String(message.message_id || evt.eventId)}`;
    log.info(`收到飞书消息 from=${openId} chat=${message.chat_type || '?'} `
      + `${deliverText ? `"${deliverText.slice(0, 30)}"` : ''} 附件 ${attachments.length}`);
    try {
      await state.onMessage({ userId: openId, text: deliverText, attachments, msgId });
      state.counts.delivered += 1;
    } finally {
      spoolDone(evt.eventId);
    }
  }

  function schedule(evt) {
    const key = evt.eventId || `${evt.event?.message?.message_id || Date.now()}`;
    if (state.inFlight.has(key)) return;
    state.inFlight.add(key);
    spoolWrite(evt);
    // 先 ACK，再后台处理：飞书回调 3 秒超时会重投，不能在回调里等模型跑完
    setImmediate(() => {
      processEvent(evt)
        .catch((e) => {
          state.counts.errors += 1;
          state.lastError = e?.message || String(e);
          log.error(`处理飞书消息失败：${state.lastError}`);
        })
        .finally(() => state.inFlight.delete(key));
    });
  }

  async function replaySpool() {
    let names = [];
    try { names = fs.readdirSync(spoolDir).filter((n) => n.endsWith('.json')); } catch { return; }
    if (!names.length) return;
    log.info(`飞书待处理事件 ${names.length} 条，开始补处理`);
    for (const n of names) {
      try {
        const evt = JSON.parse(fs.readFileSync(path.join(spoolDir, n), 'utf8'));
        state.counts.replays += 1;
        await processEvent(evt);
      } catch (e) {
        log.warn(`补处理 ${n} 失败：${e.message}`);
        try { fs.unlinkSync(path.join(spoolDir, n)); } catch { /* ignore */ }
      }
    }
  }

  // ── Webhook 服务 ───────────────────────────────────────────
  function readBody(req) {
    return new Promise((resolve, reject) => {
      const chunks = [];
      let size = 0;
      req.on('data', (c) => {
        size += c.length;
        if (size > opt.maxBodyBytes) {
          reject(Object.assign(new Error('回调体过大'), { status: 413 }));
          req.destroy();
          return;
        }
        chunks.push(c);
      });
      req.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
      req.on('error', reject);
    });
  }

  function json(res, code, obj) {
    const body = JSON.stringify(obj);
    res.writeHead(code, {
      'Content-Type': 'application/json; charset=utf-8',
      'Content-Length': Buffer.byteLength(body),
    });
    res.end(body);
  }

  async function handleHttp(req, res) {
    const url = new URL(req.url || '/', 'http://local');
    if (url.pathname !== opt.webhookPath) return json(res, 404, { msg: 'not found' });
    if (req.method !== 'POST') return json(res, 405, { msg: 'POST only' });

    let raw;
    try {
      raw = await readBody(req);
    } catch (e) {
      return json(res, e.status || 400, { msg: e.message });
    }

    const headers = {
      timestamp: req.headers['x-lark-request-timestamp'],
      nonce: req.headers['x-lark-request-nonce'],
      signature: req.headers['x-lark-signature'],
    };
    try {
      if (!verifySignature({ ...headers, encryptKey: opt.encryptKey, rawBody: raw })) {
        log.warn('飞书回调签名不对，已拒绝（检查 Encrypt Key 是否与开放平台一致）');
        return json(res, 403, { msg: 'invalid signature' });
      }
      const parsed = parseCallback(raw, { encryptKey: opt.encryptKey });
      if (parsed.kind === 'challenge') {
        if (opt.verificationToken && parsed.token && parsed.token !== opt.verificationToken) {
          log.warn('飞书 URL 校验 token 不匹配');
          return json(res, 403, { msg: 'invalid token' });
        }
        log.info('飞书回调地址校验通过（challenge 已回）');
        return json(res, 200, { challenge: parsed.challenge });
      }
      if (parsed.kind === 'ignored') return json(res, 200, { code: 0 });

      // 没配 Encrypt Key 时没有签名可验，Verification Token 是唯一的防伪手段
      if (opt.verificationToken && parsed.token && parsed.token !== opt.verificationToken) {
        log.warn('飞书事件 token 不匹配（检查 Verification Token）');
        return json(res, 403, { msg: 'invalid token' });
      }

      // 同一个 event_id 飞书会重投（我们处理慢/网络抖动），本地先去重
      if (parsed.eventId && state.seen.has(parsed.eventId)) {
        state.counts.duplicates += 1;
        return json(res, 200, { code: 0 });
      }
      if (parsed.eventId) {
        state.seen.set(parsed.eventId, Date.now());
        if (state.seen.size > 2000) {
          const cutoff = Date.now() - 30 * 60 * 1000;
          for (const [k, t] of state.seen) if (t < cutoff) state.seen.delete(k);
        }
      }
      schedule(parsed);
      return json(res, 200, { code: 0 });
    } catch (e) {
      log.warn(`飞书回调处理失败：${e.message}`);
      return json(res, e.status || 400, { msg: e.message });
    }
  }

  // ── 适配器接口 ─────────────────────────────────────────────
  const adapter = {
    name: 'feishu',

    async start({ onMessage }) {
      requireCreds();
      if (String(opt.mode) !== 'webhook') {
        throw Object.assign(new Error(
          `飞书 mode=${opt.mode} 不支持：当前只实现 webhook（长连接需要官方 SDK，`
          + '离线环境取不到）。请把 feishu.json 的 mode 改成 webhook。',
        ), { fatal: true });
      }
      state.onMessage = onMessage;
      state.startedAt = Date.now();
      loadTargets();

      // 先验证凭据，避免「服务起来了但一条也发不出去」
      await tenantToken(true);
      log.info(`飞书应用已连接（app_id=${maskId(opt.appId)}）`);

      state.server = http.createServer((req, res) => {
        handleHttp(req, res).catch((e) => {
          log.error(`飞书回调异常：${e?.stack || e}`);
          try { json(res, 500, { msg: 'internal error' }); } catch { /* response gone */ }
        });
      });
      state.server.keepAliveTimeout = 10000;
      await new Promise((resolve, reject) => {
        const onErr = (e) => reject(Object.assign(new Error(`飞书 webhook 监听 ${opt.webhookHost}:${opt.webhookPort} 失败：${e.message}`), { fatal: true }));
        state.server.once('error', onErr);
        state.server.listen(Number(opt.webhookPort), opt.webhookHost, () => {
          state.server.off('error', onErr);
          state.webhookPort = state.server.address().port;
          resolve();
        });
      });
      log.info(`飞书通道已启动：回调地址 http://${opt.webhookHost}:${state.webhookPort}${opt.webhookPath}`);

      // 上次进程没处理完的事件（ACK 后崩了）在这里补上；Python 侧按 msg_id 去重
      replaySpool().catch((e) => log.warn(`补处理飞书事件失败：${e.message}`));
    },

    async sendText(to, text, meta = {}) {
      const body = String(text || '');
      if (!body.trim()) return;
      const { receiveId, receiveIdType } = targetOf(to);
      const chunks = segment(body, opt.textChunkLimit);
      for (const chunk of chunks) {
        if (!chunk.trim()) continue;
        await sendMessage(receiveId, receiveIdType, 'text', { text: chunk });
      }
      log.info(`飞书已发 ${chunks.length} 条文本 → ${to}`);
      if (meta.runId) state.lastSent = { to, runId: meta.runId, at: Date.now() };
    },

    async sendFile(to, { path: filePath, name }) {
      let stat;
      try { stat = fs.statSync(filePath); } catch {
        throw Object.assign(new Error(`文件不存在：${filePath}`), { fatal: true });
      }
      if (stat.size > opt.maxFileBytes) {
        throw Object.assign(new Error(
          `文件 ${(stat.size / 1048576).toFixed(1)}MB 超过飞书上限 ${(opt.maxFileBytes / 1048576).toFixed(0)}MB`,
        ), { fatal: true });
      }
      const fname = safeName(name || path.basename(filePath));
      const { receiveId, receiveIdType } = targetOf(to);
      const ext = path.extname(fname).toLowerCase();
      if (IMAGE_EXT.has(ext)) {
        try {
          const imageKey = await uploadImage(filePath, fname);
          await sendMessage(receiveId, receiveIdType, 'image', { image_key: imageKey });
          log.info(`飞书已发图片 ${fname} → ${to}`);
          return;
        } catch (e) {
          log.warn(`图片按图片发失败，改走文件：${e.message}`);
        }
      }
      const fileKey = await uploadFile(filePath, fname);
      await sendMessage(receiveId, receiveIdType, 'file', { file_key: fileKey });
      log.info(`飞书已发文件 ${fname} → ${to}`);
    },

    async stop() {
      const srv = state.server;
      if (!srv) return;
      await new Promise((resolve) => {
        const t = setTimeout(resolve, 3000);
        srv.close(() => { clearTimeout(t); resolve(); });
      });
      state.server = null;
    },

    status() {
      return {
        appId: maskId(opt.appId),
        mode: opt.mode,
        webhook: `http://${opt.webhookHost}:${state.webhookPort}${opt.webhookPath}`,
        tokenOk: Boolean(state.token && Date.now() < state.tokenExp),
        targets: state.targets.size,
        pendingSpool: (() => {
          try { return fs.readdirSync(spoolDir).filter((n) => n.endsWith('.json')).length; } catch { return 0; }
        })(),
        counts: state.counts,
        lastError: state.lastError,
        inboxDir,
        startedAt: state.startedAt,
      };
    },
  };

  return adapter;
}

function maskId(id) {
  const s = String(id || '');
  if (!s) return '';
  return s.length <= 8 ? `${s.slice(0, 2)}***` : `${s.slice(0, 6)}***${s.slice(-2)}`;
}

export default createFeishuAdapter;
