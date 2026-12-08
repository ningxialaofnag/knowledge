// channels/node/src/adapters/wecom.mjs — 企业微信自建应用渠道。
//
// 这一层只做「企业微信协议 ↔ 通道协议」的换算，不掺业务：
//   收：加密回调（HTTP）→ {userId,text,attachments,msgId}
//   发：文本 / 图片 / 文件 → message/send（文件先 media/upload 换 media_id）
//
// 为什么做它（在 QQ 之后补上）：
//   企业微信虽然也只能收文本/图片/语音，但**能往手机发文件**（20MB 的临时素材），
//   而且 access_token 体系比飞书简单，不需要「机器人被拉进会话」。
//   也就是说「手机上说一句 → NAS 干活 → docx 发回手机」这条主链是通的。
//
// 一个必须说清的平台限制（见 ADR-37）：
//   自建应用**收不到文件消息**（官方明确「自建应用暂不支持文件消息」，MsgType=file
//   不会推送）。用户想给智能体送 docx，只能走网页上传 / 飞书 / 微信，或者截图发图片。
//   这是平台限制，不是实现缺陷，所以文档里写清楚，不假装能收。
//
// 三个必须处理的特性：
//   1. 回调必须 5 秒内响应，否则企业微信重投 —— 先落盘再 ACK，模型放后台跑；
//   2. access_token 7200 秒过期、且**并发获取会互相踢掉** —— 单飞 + 提前 5 分钟刷新；
//   3. 文字消息上限是 **2048 字节**（不是字符），中文按 3 字节算必须按字节切。

import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';

import {
  parseCallback, parseUrlVerify, extractMessage, chunkByBytes, aesKey,
} from '../wecom/inbound.mjs';
import { detectImageExt, safeName, saveInboxFile } from '../media.mjs';

const DEFAULTS = {
  baseUrl: 'https://qyapi.weixin.qq.com',
  webhookHost: '0.0.0.0',
  webhookPort: 8781,
  webhookPath: '/wecom/callback',
  textChunkLimit: 1900,          // 字节，官方 2048
  maxFileBytes: 20 * 1024 * 1024,       // 临时素材文件上限 20MB
  maxImageBytes: 10 * 1024 * 1024,      // 图片素材上限 10MB
  maxAttachmentBytes: 20 * 1024 * 1024,
  apiTimeoutMs: 20000,
  ratePerMinute: 200,            // 应用消息上限宽松，按 200 条/分保守排队
  maxBodyBytes: 1024 * 1024,
};

const IMAGE_EXT = new Set(['.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp']);
// access_token 失效类错误码：41001 缺令牌、40014 不合法、42001 过期
const TOKEN_INVALID = new Set([40001, 40014, 41001, 42001]);
// 频率类错误码：45009 接口调用超过限制、45033 并发超限
const RATE_LIMIT = new Set([45009, 45033]);

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function wecomError(message, { errcode = 0, status = 0 } = {}) {
  const err = new Error(`${message}（errcode=${errcode} HTTP ${status}）`);
  err.errcode = errcode;
  err.status = status;
  return err;
}

/** 滑动窗口限流：一分钟内最多 n 条。 */
class RateLimiter {
  constructor(perMinute, log) {
    this.n = Math.max(1, perMinute);
    this.log = log;
    this.win = [];
  }

  async take() {
    for (;;) {
      const now = Date.now();
      this.win = this.win.filter((t) => now - t < 60000);
      if (this.win.length < this.n) {
        this.win.push(now);
        return;
      }
      const wait = 60000 - (now - this.win[0]) + 50;
      this.log.info(`企业微信发送频率受限（${this.win.length}/${this.n} 每分钟），等 ${Math.ceil(wait / 1000)}s`);
      await sleep(wait);
    }
  }
}

export function createWecomAdapter({ cfg, log }) {
  const opt = { ...DEFAULTS, ...(cfg.wecom || {}) };
  const stateDir = path.join(cfg.home, 'wecom');
  const spoolDir = path.join(stateDir, 'pending');
  const inboxDir = cfg.inboxDir || path.join(cfg.home, 'im_inbox');

  const state = {
    token: '',
    tokenExp: 0,
    tokenAt: 0,
    tokenPending: null,     // 单飞：并发请求共用同一次 gettoken
    server: null,
    onMessage: null,
    seen: new Map(),        // msgId → 时间，防企业微信重投
    limiter: new RateLimiter(opt.ratePerMinute, log),
    counts: { events: 0, delivered: 0, duplicates: 0, files: 0, errors: 0, replays: 0, skipped: 0 },
    lastError: '',
    webhookPort: 0,
    startedAt: 0,
    inFlight: new Set(),
  };

  function requireCreds() {
    const miss = [];
    if (!opt.corpId) miss.push('corp_id（我的企业 → 企业ID）');
    if (!opt.corpSecret) miss.push('corp_secret（应用 → Secret）');
    if (!opt.agentId) miss.push('agent_id（应用 → AgentId）');
    if (!opt.token) miss.push('token（应用 → 接收消息 → Token）');
    if (!opt.encodingAESKey) miss.push('encoding_aes_key（应用 → 接收消息 → EncodingAESKey）');
    if (miss.length) {
      throw Object.assign(new Error(
        `企业微信未配置，缺少：${miss.join('、')}。`
        + `请跑 ./channels/channel.sh wecom-config <corp_id> <corp_secret> <agent_id> <token> <encoding_aes_key>`
        + `（或写 ${opt.file || path.join(cfg.home, 'wecom.json')}）`,
      ), { fatal: true });
    }
    // 提前把 EncodingAESKey 解一遍：配错了要在这里炸，而不是等第一条回调被拒
    aesKey(opt.encodingAESKey);
  }

  // ── 令牌 ───────────────────────────────────────────────────
  async function accessToken(force = false) {
    if (!force && state.token && Date.now() < state.tokenExp) return state.token;
    if (state.tokenPending) return state.tokenPending;
    state.tokenPending = (async () => {
      const url = new URL(`${opt.baseUrl.replace(/\/+$/, '')}/cgi-bin/gettoken`);
      url.searchParams.set('corpid', opt.corpId);
      url.searchParams.set('corpsecret', opt.corpSecret);
      const res = await fetch(url, { signal: AbortSignal.timeout(opt.apiTimeoutMs) });
      const data = await res.json().catch(() => ({}));
      if (Number(data.errcode) !== 0 || !data.access_token) {
        throw wecomError(`获取 access_token 失败：${data.errmsg || '未知错误'}`
          + '（corp_id / corp_secret 要对得上，且应用要可见范围里有你）',
        { errcode: data.errcode, status: res.status });
      }
      state.token = data.access_token;
      const ttl = (Number(data.expires_in) || 7200) * 1000;
      // 提前 5 分钟换，别在发送的瞬间过期
      state.tokenExp = Date.now() + Math.max(ttl - 300000, 60000);
      state.tokenAt = Date.now();
      log.info(`企业微信 access_token 已刷新（${Math.round(ttl / 60000)} 分钟有效）`);
      return state.token;
    })();
    try {
      return await state.tokenPending;
    } finally {
      state.tokenPending = null;
    }
  }

  // ── 通用调用 ───────────────────────────────────────────────
  async function apiRequest(apiPath, {
    method = 'GET', query = null, body = undefined, form = null, retries = 2, timeout = null,
  } = {}) {
    const base = opt.baseUrl.replace(/\/+$/, '');
    let attempt = 0;
    let refreshed = false;
    for (;;) {
      const token = await accessToken();
      const url = new URL(base + apiPath);
      url.searchParams.set('access_token', token);
      if (query) for (const [k, v] of Object.entries(query)) url.searchParams.set(k, String(v));

      const headers = {};
      let payload;
      if (typeof form === 'function') payload = form();
      else if (body !== undefined) {
        headers['Content-Type'] = 'application/json; charset=utf-8';
        payload = JSON.stringify(body);
      }

      let res;
      try {
        res = await fetch(url, { method, headers, body: payload, signal: AbortSignal.timeout(timeout || opt.apiTimeoutMs) });
      } catch (e) {
        if (attempt < retries) {
          const wait = 500 * 2 ** attempt;
          log.warn(`企业微信请求失败（${apiPath}），${wait}ms 后重试：${e.message}`);
          attempt += 1;
          await sleep(wait);
          continue;
        }
        throw wecomError(`企业微信请求失败：${e.message}`, { errcode: 'network' });
      }

      const ct = res.headers.get('content-type') || '';
      if (!ct.includes('application/json')) {
        if (!res.ok) throw wecomError(`企业微信返回 HTTP ${res.status}`, { status: res.status });
        return {
          ok: true, buffer: Buffer.from(await res.arrayBuffer()), headers: res.headers,
        };
      }

      const data = await res.json().catch(() => ({}));
      if (Number(data.errcode) === 0) return data;

      if (TOKEN_INVALID.has(Number(data.errcode)) && !refreshed) {
        refreshed = true;
        state.token = '';
        state.tokenExp = 0;
        log.warn(`企业微信令牌失效（${data.errcode}），刷新后重试`);
        continue;
      }
      if (RATE_LIMIT.has(Number(data.errcode)) && attempt < retries) {
        attempt += 1;
        const wait = 1500 * attempt;
        log.warn(`企业微信限流（${data.errcode}），${wait}ms 后重试`);
        await sleep(wait);
        continue;
      }
      if ((data.errcode === -1 || res.status >= 500) && attempt < retries) {
        attempt += 1;
        await sleep(600 * 2 ** attempt);
        continue;
      }
      throw wecomError(`企业微信接口错误：${data.errmsg || '未知错误'}`, {
        errcode: data.errcode, status: res.status,
      });
    }
  }

  // ── 发消息 ─────────────────────────────────────────────────
  async function sendMessage(msgtype, payload) {
    await state.limiter.take();
    const res = await apiRequest('/cgi-bin/message/send', {
      method: 'POST',
      body: {
        touser: payload.touser,
        msgtype,
        agentid: Number(opt.agentId) || opt.agentId,
        ...payload.body,
      },
    });
    // 企业微信不报错但会「静默失败」（invaliduser / unnotified），必须看 errcode
    if (res.invaliduser) throw Object.assign(new Error(`企业微信找不到用户 ${res.invaliduser}`), { fatal: true });
    if (res.unlicenseduser) log.warn(`企业微信用户未授权：${res.unlicenseduser}`);
    return res;
  }

  async function uploadMedia(filePath, name, type) {
    const buf = fs.readFileSync(filePath);
    const fname = safeName(name || path.basename(filePath));
    const res = await apiRequest('/cgi-bin/media/upload', {
      method: 'POST',
      query: { type },
      form: () => {
        const fd = new FormData();
        fd.append('media', new Blob([buf]), fname);
        return fd;
      },
      retries: 1,
    });
    if (!res.media_id) throw wecomError('上传素材后没拿到 media_id', { errcode: res.errcode });
    return res.media_id;
  }

  async function downloadMedia(mediaId) {
    const res = await apiRequest('/cgi-bin/media/get', {
      query: { media_id: mediaId },
      timeout: Math.max(opt.apiTimeoutMs, 60000),
    });
    if (!res.buffer) throw wecomError('企业微信没有返回附件字节');
    return { buffer: res.buffer, disposition: String(res.headers.get('content-disposition') || '') };
  }

  function filenameFromDisposition(h, fallback) {
    // attachment; filename="xxx.docx"  （中文常以 URL 编码出现）
    const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(String(h || ''));
    if (!m) return fallback;
    try { return safeName(decodeURIComponent(m[1]), fallback); } catch { return safeName(m[1], fallback); }
  }

  async function saveAttachment(att) {
    const { buffer, disposition } = await downloadMedia(att.mediaId);
    if (buffer.length > opt.maxAttachmentBytes) {
      throw wecomError(`附件 ${(buffer.length / 1048576).toFixed(1)}MB 超过上限`);
    }
    if (att.kind === 'image') {
      const name = `image.${detectImageExt(buffer)}`;
      state.counts.files += 1;
      return { kind: 'image', name, path: saveInboxFile(inboxDir, buffer, name) };
    }
    const name = filenameFromDisposition(disposition, safeName(att.name, 'file.bin'));
    state.counts.files += 1;
    return { kind: 'file', name, path: saveInboxFile(inboxDir, buffer, name) };
  }

  // ── 事件处理 ───────────────────────────────────────────────
  function spoolPath(msgId) {
    return path.join(spoolDir, `${String(msgId || 'unknown').replace(/[^\w.-]/g, '_')}.json`);
  }

  function spoolWrite(fields, msgId) {
    try {
      fs.mkdirSync(spoolDir, { recursive: true, mode: 0o700 });
      fs.writeFileSync(spoolPath(msgId), JSON.stringify({ fields, msgId }), { mode: 0o600 });
    } catch (e) {
      log.warn(`企业微信消息落盘失败（继续处理，崩溃时可能丢这一条）：${e.message}`);
    }
  }

  function spoolDone(msgId) {
    try { fs.unlinkSync(spoolPath(msgId)); } catch { /* 已经没了 */ }
  }

  async function processFields(fields, msgId) {
    state.counts.events += 1;
    const m = extractMessage(fields, { agentId: opt.agentId, corpId: opt.corpId });
    if (m.skip) {
      state.counts.skipped += 1;
      log.info(`企业微信消息跳过：${m.reason}`);
      if (msgId) spoolDone(msgId);
      return;
    }

    const attachments = [];
    let attachFailed = '';
    for (const att of m.attachments) {
      try {
        attachments.push(await saveAttachment(att));
      } catch (e) {
        state.counts.errors += 1;
        attachFailed = att.name;
        log.warn(`企业微信附件没下下来：${e.message}`);
      }
    }

    // 纯附件消息下载失败时不能静默丢掉
    const deliverText = m.text || (attachFailed
      ? `（收到附件「${attachFailed}」，但下载失败，请重发一次）` : '');
    if (!deliverText && !attachments.length) { if (msgId) spoolDone(msgId); return; }

    log.info(`收到企业微信消息 from=${m.userId} ${deliverText ? `"${deliverText.slice(0, 30)}"` : ''} 附件 ${attachments.length}`);
    try {
      await state.onMessage({
        userId: m.userId, text: deliverText, attachments, msgId: m.msgId,
      });
      state.counts.delivered += 1;
    } finally {
      if (msgId) spoolDone(msgId);
    }
  }

  function schedule(fields, msgId) {
    const key = msgId || `${fields.FromUserName}_${fields.CreateTime || Date.now()}`;
    if (state.inFlight.has(key)) return;
    state.inFlight.add(key);
    spoolWrite(fields, key);
    setImmediate(() => {
      processFields(fields, key)
        .catch((e) => {
          state.counts.errors += 1;
          state.lastError = e?.message || String(e);
          log.error(`处理企业微信消息失败：${state.lastError}`);
        })
        .finally(() => state.inFlight.delete(key));
    });
  }

  async function replaySpool() {
    let names = [];
    try { names = fs.readdirSync(spoolDir).filter((n) => n.endsWith('.json')); } catch { return; }
    if (!names.length) return;
    log.info(`企业微信待处理消息 ${names.length} 条，开始补处理`);
    for (const n of names) {
      try {
        const { fields, msgId } = JSON.parse(fs.readFileSync(path.join(spoolDir, n), 'utf8'));
        state.counts.replays += 1;
        await processFields(fields, msgId);
      } catch (e) {
        log.warn(`补处理 ${n} 失败：${e.message}`);
        try { fs.unlinkSync(path.join(spoolDir, n)); } catch { /* ignore */ }
      }
    }
  }

  // ── 回调服务 ───────────────────────────────────────────────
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

  function reply(res, code, body, contentType = 'text/plain; charset=utf-8') {
    const buf = Buffer.from(String(body ?? ''), 'utf8');
    res.writeHead(code, { 'Content-Type': contentType, 'Content-Length': buf.length });
    res.end(buf);
  }

  async function handleHttp(req, res) {
    const url = new URL(req.url || '/', 'http://local');

    // 企业微信要求配回调前先做「域名归属验证」：把一个 WW_verify_xxx.txt 放到
    // 域名根目录并能取到。没有 nginx 的场景下这里顺手代发一次，省一轮折腾。
    if (req.method === 'GET' && /^\/WW_verify_[A-Za-z0-9]+\.txt$/.test(url.pathname)) {
      try {
        const txt = fs.readFileSync(path.join(stateDir, path.basename(url.pathname)), 'utf8');
        return reply(res, 200, txt.trim());
      } catch {
        return reply(res, 404, `把企业微信给的 ${path.basename(url.pathname)} 放到 ${stateDir}/ 下即可`);
      }
    }

    if (url.pathname !== opt.webhookPath) return reply(res, 404, 'not found');

    const q = {
      timestamp: url.searchParams.get('timestamp') || '',
      nonce: url.searchParams.get('nonce') || '',
      msgSignature: url.searchParams.get('msg_signature') || '',
    };

    // 1) 后台配置回调地址时先打一发 GET 校验
    if (req.method === 'GET') {
      const echostr = url.searchParams.get('echostr') || '';
      if (!echostr) return reply(res, 400, 'missing echostr');
      try {
        const r = parseUrlVerify({
          ...q, echostr, token: opt.token, encodingAESKey: opt.encodingAESKey, corpId: opt.corpId,
        });
        log.info('企业微信回调地址校验通过（echostr 已回）');
        // 企业微信要求原样返回解密后的明文，不能包 JSON
        return reply(res, 200, r.echo);
      } catch (e) {
        log.warn(`企业微信 URL 校验失败：${e.message}`);
        return reply(res, e.status || 403, e.message);
      }
    }

    if (req.method !== 'POST') return reply(res, 405, 'GET/POST only');

    let raw;
    try { raw = await readBody(req); } catch (e) { return reply(res, e.status || 400, e.message); }

    let parsed;
    try {
      parsed = parseCallback(raw, {
        ...q, token: opt.token, encodingAESKey: opt.encodingAESKey, corpId: opt.corpId,
      });
    } catch (e) {
      log.warn(`企业微信回调被拒：${e.message}`);
      return reply(res, e.status || 400, e.message);
    }

    const fields = parsed.fields;
    const dedupeKey = String(fields.MsgId || `${fields.FromUserName}_${fields.CreateTime}_${fields.MsgType}`);
    if (state.seen.has(dedupeKey)) {
      state.counts.duplicates += 1;
      return reply(res, 200, '');
    }
    state.seen.set(dedupeKey, Date.now());
    if (state.seen.size > 2000) {
      const cutoff = Date.now() - 30 * 60 * 1000;
      for (const [k, t] of state.seen) if (t < cutoff) state.seen.delete(k);
    }

    // 先 ACK 再处理：企业微信 5 秒收不到响应会重投三次
    schedule(fields, String(fields.MsgId || dedupeKey));
    return reply(res, 200, '');
  }

  // ── 适配器接口 ─────────────────────────────────────────────
  const adapter = {
    name: 'wecom',

    async start({ onMessage }) {
      requireCreds();
      state.onMessage = onMessage;
      state.startedAt = Date.now();

      // 先验凭据，避免「服务起来了但一条也发不出去」
      await accessToken(true);
      log.info(`企业微信应用已连接（corp=${maskId(opt.corpId)} agentid=${opt.agentId}）`);

      state.server = http.createServer((req, res) => {
        handleHttp(req, res).catch((e) => {
          log.error(`企业微信回调异常：${e?.stack || e}`);
          try { reply(res, 500, 'internal error'); } catch { /* response gone */ }
        });
      });
      state.server.keepAliveTimeout = 10000;
      await new Promise((resolve, reject) => {
        const onErr = (e) => reject(Object.assign(
          new Error(`企业微信回调监听 ${opt.webhookHost}:${opt.webhookPort} 失败：${e.message}`), { fatal: true },
        ));
        state.server.once('error', onErr);
        state.server.listen(Number(opt.webhookPort), opt.webhookHost, () => {
          state.server.off('error', onErr);
          state.webhookPort = state.server.address().port;
          resolve();
        });
      });
      log.info(`企业微信通道已启动：回调地址 http://${opt.webhookHost}:${state.webhookPort}${opt.webhookPath}`);

      replaySpool().catch((e) => log.warn(`补处理企业微信消息失败：${e.message}`));
    },

    async sendText(to, text, meta = {}) {
      const body = String(text || '');
      if (!body.trim()) return;
      const chunks = chunkByBytes(body, opt.textChunkLimit);
      for (const chunk of chunks) {
        if (!chunk.trim()) continue;
        await sendMessage('text', { touser: String(to), body: { text: { content: chunk } } });
      }
      log.info(`企业微信已发 ${chunks.length} 条文本 → ${to}`);
      if (meta.runId) state.lastSent = { to, runId: meta.runId, at: Date.now() };
    },

    async sendFile(to, { path: filePath, name }) {
      let stat;
      try { stat = fs.statSync(filePath); } catch {
        throw Object.assign(new Error(`文件不存在：${filePath}`), { fatal: true });
      }
      if (stat.size > opt.maxFileBytes) {
        throw Object.assign(new Error(
          `文件 ${(stat.size / 1048576).toFixed(1)}MB 超过企业微信上限 ${(opt.maxFileBytes / 1048576).toFixed(0)}MB`,
        ), { fatal: true });
      }
      const fname = safeName(name || path.basename(filePath));
      const ext = path.extname(fname).toLowerCase();
      const touser = String(to);

      // 图片走 image 消息：手机上是直接看得到的缩略图，比「点开文件」好用
      if (IMAGE_EXT.has(ext) && stat.size <= opt.maxImageBytes) {
        try {
          const mediaId = await uploadMedia(filePath, fname, 'image');
          await sendMessage('image', { touser, body: { image: { media_id: mediaId } } });
          log.info(`企业微信已发图片 ${fname} → ${to}`);
          return;
        } catch (e) {
          log.warn(`图片按图片发失败，改走文件：${e.message}`);
        }
      }

      const mediaId = await uploadMedia(filePath, fname, 'file');
      await sendMessage('file', { touser, body: { file: { media_id: mediaId } } });
      log.info(`企业微信已发文件 ${fname} → ${to}`);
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
        corpId: maskId(opt.corpId),
        agentId: String(opt.agentId || ''),
        webhook: `http://${opt.webhookHost}:${state.webhookPort}${opt.webhookPath}`,
        tokenOk: Boolean(state.token && Date.now() < state.tokenExp),
        tokenAge: state.tokenAt ? Math.round((Date.now() - state.tokenAt) / 1000) : 0,
        counts: state.counts,
        lastError: state.lastError,
        pendingSpool: (() => {
          try { return fs.readdirSync(spoolDir).filter((n) => n.endsWith('.json')).length; } catch { return 0; }
        })(),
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

export default createWecomAdapter;
