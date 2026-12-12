#!/usr/bin/env node
// tests/test_wechat_login.mjs — 扫码登录的「别把进程带走」与「别把扫过的码丢掉」。
//
// 背景（2026-12-12 实测）：通道服务每 6 分钟被看护脚本重启一次，channel.log 里
// 713 张二维码全是 expired，一张都没扫成。两个原因叠加：
//   1) vendor/weixin/auth.js 的 login() 换满 3 张码就 throw，index.mjs 的
//      main().catch 直接 process.exit(1)，端口没了，看护脚本重启 —— 死循环；
//   2) 人扫码确认发生在「进程正被重启」的缝里时，微信那边已经建好机器人，
//      服务端却一张 token 都没留下，之后的消息永远没人回。
//
// 这组用例只碰假网关，不碰真微信：
//   1. 连续过期 5 次也不退出（旧代码第 4 次就 throw）
//   2. 扫过之后确认，token 落盘、pending 清掉
//   3. 「确认时进程刚好被重启」：新进程先拿存下的码复查，直接取回登录态，不重扫
//   4. 存下的码已经过期：清掉、出新码、照常完成
//   5. 网关一直 500：适配器 start() 不 reject（否则就是上面那个崩溃循环）
//
// 跑法：node tests/test_wechat_login.mjs      （不需要知识中枢，不调模型）

import http from 'node:http';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';

import {
  login, loadToken, loadPendingQrcode, savePendingQrcode, clearPendingQrcode,
} from '../channels/node/src/vendor/weixin/auth.js';
import { createWechatAdapter } from '../channels/node/src/adapters/wechat.mjs';

const quiet = () => {};   // login() 收的是「一个字符串参数的函数」，不是 logger 对象

let pass = 0;
let fail = 0;
function check(name, cond, detail = '') {
  if (cond) { pass += 1; console.log(`  ok   ${name}`); }
  else { fail += 1; console.log(`  FAIL ${name}${detail ? `\n       ${detail}` : ''}`); }
}

/** 假网关：qrScript 决定「第 n 张码被轮询时返回什么状态」。 */
function startGateway({ statusFor, port }) {
  const gw = { qrIssued: 0, qrStatusCalls: [], baseUrl: '' };
  const server = http.createServer((req, res) => {
    const url = req.url.split('?')[0];
    const q = new URL(req.url, 'http://x').searchParams;
    const send = (obj, code = 200) => {
      res.writeHead(code, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify(obj));
    };
    if (url === '/ilink/bot/get_bot_qrcode') {
      gw.qrIssued += 1;
      const key = `q${gw.qrIssued}`;
      return send({ qrcode: key, qrcode_img_content: `https://liteapp.example/q?qrcode=${key}` });
    }
    if (url === '/ilink/bot/get_qrcode_status') {
      const key = q.get('qrcode');
      gw.qrStatusCalls.push(key);
      const st = statusFor(key);
      if (st === 'boom') return send({ ret: 500, errmsg: 'boom' }, 500);
      return send({
        status: st,
        ...(st === 'confirmed'
          ? { bot_token: `tok-${key}`, ilink_bot_id: `bot-${key}`, ilink_user_id: 'u1@im.wechat' }
          : {}),
      });
    }
    return send({ ok: true });
  });
  gw.port = port;
  gw.baseUrl = `http://127.0.0.1:${gw.port}`;
  gw.listen = () => new Promise((r) => server.listen(gw.port, '127.0.0.1', r));
  gw.close = () => new Promise((r) => { server.closeAllConnections?.(); server.close(r); });
  return gw;
}

function tmpHome() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'wx-login-'));
}

async function main() {
  // ── 1. 连续过期不退出 ───────────────────────────────────────
  console.log('\n[1] 二维码连换 5 张都不退出');
  {
    const dir = tmpHome();
    const qrSeen = [];
    const gw = startGateway({
      port: 8901,
      statusFor: (key) => {
        // q1..q5 都过期，q6 被确认
        const n = Number(key.slice(1));
        if (n <= 5) return 'expired';
        if (n === 6) return 'confirmed';
        return 'wait';
      },
    });
    await gw.listen();
    let err = null;
    let tok = null;
    try {
      tok = await login({
        baseUrl: gw.baseUrl, botType: '3', storageDir: dir, log: quiet,
        renderQrUrl: (u, q) => qrSeen.push(q),
        pollIntervalMs: 5,
      });
    } catch (e) { err = e; }
    await gw.close();
    check('没有抛出（旧代码第 4 张码就 throw）', err === null, String(err));
    check('换了 ≥5 张码', gw.qrIssued >= 5, `实际 ${gw.qrIssued}`);
    check('第 6 张码确认后拿到 token', Boolean(tok?.token), JSON.stringify(tok));
    check('token 落盘', Boolean(loadToken(dir)?.token));
    check('pending 已清掉', loadPendingQrcode(dir) === null);
    check('每张码都交给网页渲染', qrSeen.length === gw.qrIssued, `${qrSeen.length}/${gw.qrIssued}`);
  }

  // ── 2. 扫了、确认了，token 落盘 ─────────────────────────────
  console.log('\n[2] 扫码 → 确认 → 落盘');
  {
    const dir = tmpHome();
    const phases = [];
    const gw = startGateway({ port: 8902, statusFor: () => 'confirmed' });
    await gw.listen();
    const tok = await login({
      baseUrl: gw.baseUrl, botType: '3', storageDir: dir, log: quiet,
      pollIntervalMs: 5, onPhase: (p) => phases.push(p),
    });
    await gw.close();
    check('拿到 token', tok?.token === 'tok-q1', String(tok?.token));
    check('onPhase 报过 confirmed', phases.includes('confirmed'), phases.join(','));
    check('落盘的 accountId 正确', loadToken(dir)?.accountId === 'bot-q1');
  }

  // ── 3. 确认的那一刻进程被重启：新进程复查旧码直接取回 ─────────
  console.log('\n[3] 重启后不重扫：先复查存下的码');
  {
    const dir = tmpHome();
    // 上一个进程留下的现场：出过 q7，人已经确认，token 还没写
    savePendingQrcode(dir, {
      qrcode: 'q7', url: 'https://liteapp.example/q?qrcode=q7', botType: '3', at: Date.now(),
    });
    const gw = startGateway({ port: 8903, statusFor: (key) => (key === 'q7' ? 'confirmed' : 'wait') });
    await gw.listen();
    const tok = await login({
      baseUrl: gw.baseUrl, botType: '3', storageDir: dir, log: quiet, pollIntervalMs: 5,
    });
    const issued = gw.qrIssued;
    await gw.close();
    check('没有重新出码', issued === 0, `出了 ${issued} 张`);
    check('取回的正是那次确认的 token', tok?.token === 'tok-q7', String(tok?.token));
    check('token 已落盘', loadToken(dir)?.token === 'tok-q7');
    check('pending 已清掉', loadPendingQrcode(dir) === null);
  }

  // ── 4. 存下的码过期了：清掉、出新码、照常完成 ────────────────
  console.log('\n[4] 存下的码已过期 → 出新码');
  {
    const dir = tmpHome();
    savePendingQrcode(dir, {
      qrcode: 'q9', url: 'https://liteapp.example/q?qrcode=q9', botType: '3', at: Date.now(),
    });
    const gw = startGateway({
      port: 8904,
      statusFor: (key) => (key === 'q9' ? 'expired' : key === 'q1' ? 'confirmed' : 'wait'),
    });
    await gw.listen();
    const tok = await login({
      baseUrl: gw.baseUrl, botType: '3', storageDir: dir, log: quiet, pollIntervalMs: 5,
    });
    await gw.close();
    check('出了新码并拿到 token', tok?.token === 'tok-q1', String(tok?.token));
  }

  // ── 5. 网关一直 500：适配器 start() 不许 reject ──────────────
  console.log('\n[5] 网关全挂时 start() 不 reject（崩溃循环回归）');
  {
    const dir = tmpHome();
    const gw = startGateway({ port: 8905, statusFor: () => 'boom' });
    await gw.listen();
    // 适配器收的是 logger 对象（log.info/warn），login 收的是函数——别搞混
    const log = { info: () => {}, warn: () => {}, error: () => {}, debug: () => {} };
    const adapter = createWechatAdapter({
      cfg: { adapter: 'wechat', channel: 'wechat', base: 'http://127.0.0.1:1',
             home: dir, healthPort: 0, wechat: { baseUrl: gw.baseUrl } },
      log,
    });
    const p = adapter.start({ onMessage: () => {} });
    let rejected = false;
    let rejectReason = null;
    p.catch((e) => { rejected = true; rejectReason = String(e && e.stack || e); });
    await new Promise((r) => setTimeout(r, 400));
    check('start() 没有 reject', rejected === false, rejectReason || '');
    check('status 如实报未登录', adapter.status().loggedIn === false);
    check('status 带 loginPhase', typeof adapter.status().loginPhase === 'string');
    try { await adapter.stop(); } catch { /* stop 可能会等 */ }
    await gw.close();
  }

  console.log(`\n== pass ${pass} / fail ${fail} ==`);
  process.exit(fail === 0 ? 0 : 1);
}

main().catch((e) => { console.error(e); process.exit(1); });
