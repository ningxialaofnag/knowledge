// channels/node/src/adapters/wechat.mjs — 微信 iLink 渠道实现。
//
// 这一层只做「协议 ↔ 通道协议」的换算：
//   收：WeixinMessage → {userId,text,attachments,msgId}
//   发：文本/文件 → iLink sendmessage
// 协议细节（扫码、长轮询、AES、CDN）全在 src/vendor/ 里，原样复用上游实现。
//
// 三个必须自己处理的微信特性：
//   1. **每分钟只能发 10 条**（超了返回 ret=-2 prepare failed），所以要有令牌桶；
//   2. **单条上限 4000 字**，超了要切（切分逻辑沿用上游 splitText，它会保护代码块和表格）；
//   3. **会话可能失效（-14）**，此时不能继续发，要等 monitor 的 notifyStart 恢复。

import fs from 'node:fs';
import path from 'node:path';

import { login, loadToken, LoginCancelledError } from '../vendor/weixin/auth.js';
import { startMonitor, clearSyncBuf } from '../vendor/weixin/monitor.js';
import {
  sendTextMessage, sendMediaMessage, sanitizeWeChatText, splitText,
} from '../vendor/weixin/send.js';
import { isMessageLimitError, isInvalidRequestError } from '../vendor/weixin/api.js';
import { toInbound } from '../wechat/inbound.mjs';

const DEFAULTS = {
  baseUrl: 'https://ilinkai.weixin.qq.com',
  cdnBaseUrl: 'https://novac2c.cdn.weixin.qq.com/c2c',
  botType: '3',
  textChunkLimit: 4000,
  ratePerMinute: 10,
  maxFileBytes: 20 * 1024 * 1024,
};

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** 令牌桶：一分钟内最多 n 条，超了就等到窗口滑动。 */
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
      this.log.info(`微信发送频率受限（${this.win.length}/${this.n} 每分钟），等 ${Math.ceil(wait / 1000)}s`);
      await sleep(wait);
    }
  }
}

export function createWechatAdapter({ cfg, log }) {
  const opt = {
    ...DEFAULTS,
    ...(cfg.wechat || {}),
  };
  const storageDir = path.join(cfg.home, 'wechat');
  const inboxDir = cfg.inboxDir || path.join(cfg.home, 'im_inbox');

  const state = {
    token: null,
    abort: null,
    monitor: null,
    onMessage: null,
    ctxTokens: new Map(),   // userId → context_token（回复时带上，保持会话连续）
    limiter: new RateLimiter(opt.ratePerMinute, log),
    sessionOk: true,
    loginPhase: 'idle',
  };

  async function ensureToken() {
    let token = loadToken(storageDir);
    if (token?.token) {
      log.info(`已有微信登录态（${token.accountId || '未知机器人'}，${token.savedAt || ''}）`);
      return token;
    }
    // 登录失败绝不能把进程带走：index.mjs 的 main().catch 会 process.exit(1)，
    // 而看护脚本探活发现端口没了就重启——于是「出码 → 到点退出 → 重启 → 再出码」，
    // 每 6 分钟一轮，人永远扫不上（2026-12-12 实测：channel.log 里 713 张码全
    // expired，一次都没扫成）。这里改成原地重试，进程活着、端口在、码继续换。
    log.info('没有微信登录态，开始扫码登录（出码后 5 分钟内确认有效；换码不重启进程）');
    for (;;) {
      try {
        token = await login({
          baseUrl: opt.baseUrl,
          botType: opt.botType,
          storageDir,
          log: (m) => log.info(m),
          renderQrUrl: async (url) => {
            log.info(`请用微信扫码：${url}`);
            const dir = path.join(storageDir, 'auth');
            try {
              fs.mkdirSync(dir, { recursive: true });
              // 链接一定要落盘：万一截不了图，运维还能照链接自己打开
              fs.writeFileSync(path.join(dir, 'qrcode.txt'), url + '\n');
            } catch { /* 写不下也不影响扫码 */ }

            // iLink 的这个地址返回的是**扫码网页**，不是图片。以前直接 res.arrayBuffer()
            // 存成 qrcode.png，存下来的其实是一坨 HTML，双击打不开、也没法扫。
            // 现在先看 content-type：真是图片才直接存；是网页就用 chromium 截一张真 PNG。
            let saved = false;
            try {
              const res = await fetch(url, { signal: AbortSignal.timeout(15000) });
              const ct = String(res.headers.get('content-type') || '').toLowerCase();
              if (res.ok && ct.startsWith('image/')) {
                fs.writeFileSync(path.join(dir, 'qrcode.png'),
                                 Buffer.from(await res.arrayBuffer()));
                log.info(`二维码已存到 ${path.join(dir, 'qrcode.png')}`);
                saved = true;
              }
            } catch (e) {
              log.warn(`二维码直连下载失败: ${e.message}`);
            }
            if (!saved) {
              // 网页端（设置页 07「移动端配置」）已经用 qrcode 库把同一个 URL 画成干净
              // 的 460×460 PNG，扫得更准。这里再用 chromium 截一次网页纯属重复劳动：
              // 每出一次码起 1~2 个浏览器进程（还有 60 秒超时），而截图的 760×860 里
              // 二维码只占中间一块。channel.sh 拉通道时会把 KB_QR_SCREENSHOT 设成 0。
              if (process.env.KB_QR_SCREENSHOT === '0') {
                log.info('二维码已存成链接（网页端直接渲染，不截网页）');
                return;
              }
              const bin = process.env.KB_CHROMIUM || '/usr/bin/chromium';
              const png = path.join(dir, 'qrcode.png');
              const env = { ...process.env };
              for (const k of ['HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY',
                               'http_proxy', 'https_proxy', 'all_proxy']) env[k] = '';
              env.NO_PROXY = '*';
              for (const headless of ['--headless=new', '--headless']) {
                try {
                  const { execFileSync } = await import('node:child_process');
                  execFileSync(bin, [headless, '--no-sandbox', '--disable-gpu',
                                     '--no-proxy-server', '--hide-scrollbars',
                                     '--window-size=760,860', `--screenshot=${png}`, url],
                               { timeout: 60000, env, stdio: 'ignore' });
                  if (fs.existsSync(png) && fs.statSync(png).size > 2000) {
                    log.info(`二维码已截成图片：${png}（浏览器打开即可扫）`);
                    saved = true;
                    break;
                  }
                } catch (e) {
                  log.warn(`二维码截图失败(${headless}): ${e.message}`);
                }
              }
            }
            if (!saved) {
              log.warn(`二维码没能存成图片，直接用上面的链接扫：${url}`);
            }
          },
          abortSignal: state.abort?.signal,
          onPhase: (p) => { state.loginPhase = p; },
        });
        // 换了机器人身份，旧的拉取游标必须作废，否则会从上一个会话续拉
        try { clearSyncBuf(storageDir); } catch { /* ignore */ }
        state.loginPhase = 'confirmed';
        log.info(`登录成功，机器人 ${token.accountId}`);
        return token;
      } catch (e) {
        if (e instanceof LoginCancelledError || state.abort?.signal?.aborted) throw e;
        state.loginPhase = 'error';
        log.warn(`这一轮扫码没完成（${e.message}），5 秒后重新出码；进程不退出`);
        await sleep(5000);
      }
    }
  }

  async function sendWithRetry(fn, what) {
    let lastErr = null;
    for (let attempt = 0; attempt < 4; attempt += 1) {
      await state.limiter.take();
      try {
        return await fn();
      } catch (e) {
        lastErr = e;
        if (isMessageLimitError(e)) {
          log.warn(`微信限流（${what}），25s 后重试`);
          await sleep(25000);
          continue;
        }
        if (isInvalidRequestError(e)) {
          // 内容本身被拒（比如不合法字符），重试没有意义
          const err = new Error(`微信拒绝该消息内容: ${e.message}`);
          err.fatal = true;
          throw err;
        }
        const wait = 1000 * 2 ** attempt;
        log.warn(`${what} 失败，${wait}ms 后重试: ${e.message}`);
        await sleep(wait);
      }
    }
    throw lastErr;
  }

  const adapter = {
    name: 'wechat',

    async start({ onMessage }) {
      state.onMessage = onMessage;
      state.abort = new AbortController();
      state.token = await ensureToken();

      // 不 await：长轮询是常驻循环，await 会把启动流程挂住
      state.monitor = startMonitor({
        baseUrl: state.token.baseUrl || opt.baseUrl,
        token: state.token.token,
        storageDir,
        abortSignal: state.abort.signal,
        log: (m) => log.info(m),
        onSessionInvalid: () => {
          state.sessionOk = false;
          log.warn('微信会话失效（-14），暂停外发，等网关重建会话');
        },
        onSessionRecovered: () => {
          if (!state.sessionOk) log.info('微信会话已恢复，继续外发');
          state.sessionOk = true;
        },
        onSessionGiveUp: () => {
          log.error('微信会话重建失败，需要重新扫码登录（删掉 auth/token.json 后重启通道服务）');
        },
        onMessage: (msg) => {
          handleMessage(msg).catch((e) => log.error(`处理微信消息失败: ${e.message}`));
        },
      }).catch((e) => {
        if (e instanceof LoginCancelledError || state.abort.signal.aborted) return;
        log.error(`微信长轮询退出: ${e.message}`);
      });
      log.info('微信通道已启动，等消息');
    },

    async sendText(to, text, meta = {}) {
      if (!state.sessionOk) throw new Error('微信会话失效，暂不能发送');
      if (!state.token?.token) throw new Error('微信还没登录（等扫码确认），这条先留在发件箱');
      const body = sanitizeWeChatText(String(text || ''));
      if (!body) return;
      const chunks = splitText(body, opt.textChunkLimit);
      const ctx = state.ctxTokens.get(to) || '';
      for (let i = 0; i < chunks.length; i += 1) {
        await sendWithRetry(
          () => sendTextMessage(to, chunks[i], {
            baseUrl: state.token.baseUrl || opt.baseUrl,
            token: state.token.token,
            contextToken: ctx,
            retries: 1,
          }),
          `发文本(${i + 1}/${chunks.length})`,
        );
      }
      log.info(`微信已发 ${chunks.length} 条文本 → ${to}`);
      if (meta.runId) state.lastSent = { to, runId: meta.runId, at: Date.now() };
    },

    async sendFile(to, { path: filePath, name }) {
      if (!state.sessionOk) throw new Error('微信会话失效，暂不能发送');
      let stat;
      try { stat = fs.statSync(filePath); } catch { throw Object.assign(new Error(`文件不存在: ${filePath}`), { fatal: true }); }
      if (stat.size > opt.maxFileBytes) {
        const err = new Error(`文件 ${(stat.size / 1048576).toFixed(1)}MB 超过微信上限 ${(opt.maxFileBytes / 1048576).toFixed(0)}MB`);
        err.fatal = true;
        throw err;
      }
      const buf = fs.readFileSync(filePath);
      const ctx = state.ctxTokens.get(to) || '';
      await sendWithRetry(
        () => sendMediaMessage(to, 3 /* FILE */, buf, {
          baseUrl: state.token.baseUrl || opt.baseUrl,
          token: state.token.token,
          contextToken: ctx,
          cdnBaseUrl: opt.cdnBaseUrl,
          fileName: name || path.basename(filePath),
          mimeType: mimeOf(name || filePath),
        }),
        `发文件(${name})`,
      );
      log.info(`微信已发文件 ${name} → ${to}`);
    },

    async stop() {
      try { state.abort?.abort(); } catch { /* ignore */ }
      try { await state.monitor; } catch { /* ignore */ }
    },

    // 供健康口/自检读
    status() {
      return {
        loggedIn: Boolean(state.token?.token),
        accountId: state.token?.accountId || '',
        sessionOk: state.sessionOk,
        // idle / waiting / scaned / confirmed / error —— 网页端据此显示真实阶段，
        // 别再出现「手机说登录成功、页面还说待扫码」这种两边对不上的情况
        loginPhase: state.loginPhase || 'idle',
        inboxDir,
      };
    },
  };

  async function handleMessage(msg) {
    const m = await toInbound(msg, { cdnBaseUrl: opt.cdnBaseUrl, inboxDir, log });
    if (!m) return;
    if (m.contextToken) state.ctxTokens.set(m.userId, m.contextToken);
    log.info(`收到微信消息 from=${m.userId} ${m.text ? `"${m.text.slice(0, 30)}"` : ''} 附件 ${m.attachments.length}`);
    await state.onMessage({
      userId: m.userId,
      text: m.text,
      attachments: m.attachments,
      msgId: m.msgId,
    });
  }

  return adapter;
}

function mimeOf(name) {
  const ext = path.extname(String(name || '')).toLowerCase();
  return {
    '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    '.pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    '.pdf': 'application/pdf',
    '.md': 'text/markdown',
    '.txt': 'text/plain',
    '.csv': 'text/csv',
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.zip': 'application/zip',
  }[ext] || 'application/octet-stream';
}

export default createWechatAdapter;
