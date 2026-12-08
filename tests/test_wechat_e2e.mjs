#!/usr/bin/env node
// tests/test_wechat_e2e.mjs — 微信通道端到端验收（不碰真微信）。
//
// 做法：起一个假的 iLink 网关（本地 HTTP），把通道的 baseUrl 指过去。
// 这样整条链路都是真的，只有「微信服务器」是假的：
//
//   假网关 → getupdates 吐一条用户消息
//        → 我们的 wechat 适配器（vendor 协议层，一字未改）解析
//        → pipeline 投给知识中枢（真的 Python 服务）
//        → 智能体跑一轮（真的模型）
//        → 结果经 sendmessage 回到假网关
//
// 顺带把「发文件」也验了：getuploadurl → CDN 上传（AES 加密）→ sendmessage(file)。
//
// 为什么要这么验：真机扫码只能人工做，而且只能验一次；假网关能反复跑，
// 还能断言「发出去的报文长什么样」——真机上看不到这些。
//
// 跑法（要求知识中枢在 8765 上跑着，会真的调一次模型）：
//     node tests/test_wechat_e2e.mjs

import http from 'node:http';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';

import { createWechatAdapter } from '../channels/node/src/adapters/wechat.mjs';
import { KbClient } from '../channels/node/src/kbclient.mjs';
import { State } from '../channels/node/src/state.mjs';
import { Outbox } from '../channels/node/src/queue.mjs';
import { Pipeline } from '../channels/node/src/pipeline.mjs';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), 'wx-e2e-'));
const PORT = 8891;
const BASE = `http://127.0.0.1:${PORT}`;

let pass = 0;
let fail = 0;
function check(name, cond, detail = '') {
  if (cond) { pass += 1; console.log(`  ok   ${name}`); }
  else { fail += 1; console.log(`  FAIL ${name}${detail ? `\n       ${detail}` : ''}`); }
}

const calls = { sendmessage: [], getuploadurl: 0, cdn: 0, getupdates: 0 };
let delivered = false;

function startFakeGateway() {
  const server = http.createServer((req, res) => {
    const chunks = [];
    req.on('data', (c) => chunks.push(c));
    req.on('end', () => {
      const raw = Buffer.concat(chunks).toString('utf8');
      let body = {};
      try { body = raw ? JSON.parse(raw) : {}; } catch { body = { raw }; }
      const auth = req.headers['authorization'] || '';
      const url = req.url.split('?')[0];

      const json = (obj, headers = {}) => {
        res.writeHead(200, { 'Content-Type': 'application/json', ...headers });
        res.end(JSON.stringify(obj));
      };

      if (url === '/ilink/bot/getupdates') {
        calls.getupdates += 1;
        if (!delivered) {
          delivered = true;
          json({
            ret: 0,
            msgs: [{
              message_id: 7001,
              from_user_id: 'wxuser1',
              message_type: 1,
              create_time_ms: Date.now(),
              context_token: 'ctx-1',
              item_list: [{ type: 1, text_item: { text: '用一句话说明你能帮我做什么，不要用工具' } }],
            }],
          });
          return;
        }
        // 之后就空转，稍微延迟一点，别把 CPU 打满
        setTimeout(() => json({ ret: 0, msgs: [], longpolling_timeout_ms: 200 }), 200);
        return;
      }

      if (url === '/ilink/bot/sendmessage') {
        calls.sendmessage.push({ auth, body });
        json({ message_id: 9000 + calls.sendmessage.length });
        return;
      }

      if (url === '/ilink/bot/getuploadurl') {
        calls.getuploadurl += 1;
        json({
          upload_param: 'up_param_1',
          upload_full_url: `${BASE}/cdn/upload?encrypted_query_param=up_param_1&filekey=k1`,
        });
        return;
      }

      if (url.startsWith('/cdn/upload')) {
        calls.cdn += 1;
        res.writeHead(200, { 'x-encrypted-param': 'enc_param_1' });
        res.end('ok');
        return;
      }

      if (url.startsWith('/ilink/bot/msg/notify')) {
        json({ ret: 0 });
        return;
      }

      json({ ret: 0 });
    });
  });
  return new Promise((resolve) => server.listen(PORT, '127.0.0.1', () => resolve(server)));
}

const log = {
  debug() {}, info() {}, warn() {}, error() {},
};

async function main() {
  const server = await startFakeGateway();
  console.log(`[0] 假 iLink 网关已起在 ${BASE}`);

  // 造一个登录态，跳过扫码
  const home = path.join(TMP, 'home');
  const authDir = path.join(home, 'wechat/auth');
  fs.mkdirSync(authDir, { recursive: true });
  fs.writeFileSync(path.join(authDir, 'token.json'), JSON.stringify({
    token: 'test-token-abc', baseUrl: BASE, accountId: 'bot@test',
    userId: 'owner@test', savedAt: new Date().toISOString(),
  }));

  const cfg = {
    channel: 'wechat', home, base: 'http://127.0.0.1:8765',
    inboxDir: path.join(TMP, 'im_inbox'),
    maxTextLen: 1600, maxProgressNotices: 1, progressMinGapMs: 0,
    pollTimeout: 0.2, exportDirs: [path.join(ROOT, 'exports')], repoRoot: ROOT,
    wechat: { baseUrl: BASE, cdnBaseUrl: `${BASE}/cdn` },
  };

  const adapter = createWechatAdapter({ cfg, log });
  const client = new KbClient({ base: cfg.base, channel: 'wechat', logger: log });
  const state = new State(path.join(TMP, 'state.json'), log);
  const pipeline = new Pipeline({
    client,
    outbox: new Outbox(path.join(TMP, 'outbox.jsonl'), log),
    inbox: new Outbox(path.join(TMP, 'inbox.jsonl'), log),
    state, adapter, logger: log, cfg,
  });

  console.log('[1] 适配器启动（读本地 token，不扫码）');
  await adapter.start({ onMessage: (msg) => pipeline.handle({ channel: 'wechat', ...msg }) });
  check('适配器报已登录', adapter.status().loggedIn === true, JSON.stringify(adapter.status()));
  check('accountId 读对了', adapter.status().accountId === 'bot@test');

  console.log('[2] 等假网关把消息喂进来，看是不是走通了整条链路（真调模型，约 10-30s）');
  const t0 = Date.now();
  const deadline = t0 + 180000;
  let reply = null;
  while (Date.now() < deadline) {
    reply = calls.sendmessage.find((c) => {
      const it = c.body?.msg?.item_list?.[0];
      const text = it?.text_item?.text || '';
      return text && text.length > 15 && !text.startsWith('⏳');
    });
    if (reply) break;
    await new Promise((r) => setTimeout(r, 1000));
  }
  check('收到了智能体的回复', Boolean(reply), `sendmessage 次数=${calls.sendmessage.length}`);
  if (reply) {
    console.log(`       回复：${reply.body.msg.item_list[0].text_item.text.slice(0, 60)}…`);
    check('回复发给了正确的用户', reply.body.msg.to_user_id === 'wxuser1', reply.body.msg.to_user_id);
    check('带上了 Bearer token', reply.auth === 'Bearer test-token-abc', reply.auth);
    check('消息类型是机器人消息', reply.body.msg.message_type === 2, String(reply.body.msg.message_type));
    check('带了会话 context_token', reply.body.msg.context_token === 'ctx-1', String(reply.body.msg.context_token));
    check('耗时在合理范围', Date.now() - t0 < 120000, `${((Date.now() - t0) / 1000).toFixed(0)}s`);
  }

  console.log('[3] 发文件：getuploadurl → CDN 加密上传 → sendmessage(file)');
  const docSrc = fs.readdirSync(path.join(ROOT, 'exports')).find((f) => f.endsWith('.docx'));
  if (!docSrc) {
    check('找到可发的 docx', false, 'exports/ 里没有 docx');
  } else {
    const src = path.join(ROOT, 'exports', docSrc);
    const before = calls.sendmessage.length;
    await adapter.sendFile('wxuser1', { path: src, name: docSrc });
    check('申请了上传地址', calls.getuploadurl === 1, String(calls.getuploadurl));
    check('上传到了 CDN', calls.cdn === 1, String(calls.cdn));
    const sent = calls.sendmessage.slice(before);
    const fileMsg = sent.map((c) => c.body?.msg?.item_list?.[0]).find((it) => it?.type === 4);
    check('发出了文件消息', Boolean(fileMsg), JSON.stringify(sent.map((c) => c.body?.msg?.item_list?.[0]?.type)));
    if (fileMsg) {
      check('文件名带上了', fileMsg.file_item?.file_name === docSrc, String(fileMsg.file_item?.file_name));
      check('带了 CDN 加密参数', Boolean(fileMsg.file_item?.media?.encrypt_query_param));
      check('文件大小正确', Number(fileMsg.file_item?.len) > 1000, String(fileMsg.file_item?.len));
    }
  }

  console.log('[4] 超大文件被本地拦住（不白跑一趟 CDN）');
  const big = path.join(TMP, 'big.docx');
  fs.writeFileSync(big, Buffer.alloc(21 * 1024 * 1024));
  let fatal = null;
  try {
    await adapter.sendFile('wxuser1', { path: big, name: 'big.docx' });
  } catch (e) {
    fatal = e;
  }
  check('抛错且标记为不可重试', Boolean(fatal && fatal.fatal), fatal ? fatal.message : '没抛错');

  await adapter.stop();
  server.close();
  try { fs.rmSync(TMP, { recursive: true, force: true }); } catch { /* ignore */ }

  console.log(`\n结果：${pass} 通过，${fail} 失败`);
  process.exit(fail ? 1 : 0);
}

main().catch((e) => {
  console.error('测试自身崩了:', e);
  process.exit(1);
});
