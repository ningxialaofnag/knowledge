#!/usr/bin/env node
// tests/test_feishu_e2e.mjs — 飞书通道端到端验收（不碰真飞书）。
//
// 做法：起一个假的飞书开放平台（本地 HTTP），把适配器的 baseUrl 指过去；
// 再用一个假「飞书云」回调通道，把事件 POST 到适配器的 webhook 端口。
//
//   假开放平台 ← 适配器（真的协议实现：验签/解密/上传/发消息）
//        │
//        ▼
//   pipeline（真的投递、长轮询、发件箱）
//        │
//        ▼
//   知识中枢 8765（真的 Python 服务，真的模型）
//
// 真机只能人工扫一次、看不到报文；这里能反复跑，并且能断言发出去的报文。
//
// 前置：知识中枢在 8765 上跑着。
// 跑法：node tests/test_feishu_e2e.mjs

import http from 'node:http';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';

import { createFeishuAdapter } from '../channels/node/src/adapters/feishu.mjs';
import { KbClient } from '../channels/node/src/kbclient.mjs';
import { State } from '../channels/node/src/state.mjs';
import { Outbox } from '../channels/node/src/queue.mjs';
import { Pipeline } from '../channels/node/src/pipeline.mjs';
import { signPayload } from '../channels/node/src/feishu/inbound.mjs';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), 'fs-e2e-'));
const ENCRYPT_KEY = 'e2e-encrypt-key';
const VERIFY_TOKEN = 'e2e-verify-token';
// 每次跑的 message_id 都不同：知识中枢按 msg_id 去重，复用会被当成平台重投
const RUN = Date.now().toString(36);

let pass = 0;
let fail = 0;
function check(name, cond, detail = '') {
  if (cond) { pass += 1; console.log(`  ok   ${name}`); }
  else { fail += 1; console.log(`  FAIL ${name}${detail ? `\n       ${detail}` : ''}`); }
}

const rec = { tokens: 0, messages: [], files: [], images: [], resources: 0, docBytes: null };

function jsonRes(res, code, obj) {
  const body = JSON.stringify(obj);
  res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8' });
  res.end(body);
}

function startFakeFeishu() {
  const server = http.createServer((req, res) => {
    const chunks = [];
    req.on('data', (c) => chunks.push(c));
    req.on('end', () => {
      const raw = Buffer.concat(chunks);
      const text = raw.toString('utf8');
      const u = new URL(req.url, 'http://x');

      if (u.pathname === '/open-apis/auth/v3/tenant_access_token/internal') {
        rec.tokens += 1;
        return jsonRes(res, 200, {
          code: 0, msg: 'ok', tenant_access_token: 't-e2e', expire: 7200,
        });
      }
      if (u.pathname === '/open-apis/im/v1/messages' && req.method === 'POST') {
        rec.messages.push({
          receiveIdType: u.searchParams.get('receive_id_type'),
          body: JSON.parse(text || '{}'),
          auth: req.headers.authorization || '',
        });
        return jsonRes(res, 200, {
          code: 0, msg: 'ok', data: { message_id: `om_e2e_${rec.messages.length}` },
        });
      }
      if (u.pathname === '/open-apis/im/v1/files') {
        rec.files.push({ ctype: req.headers['content-type'] || '', raw: text });
        return jsonRes(res, 200, { code: 0, msg: 'ok', data: { file_key: 'file_v2_e2e' } });
      }
      if (u.pathname === '/open-apis/im/v1/images') {
        rec.images.push({ ctype: req.headers['content-type'] || '', raw: text });
        return jsonRes(res, 200, { code: 0, msg: 'ok', data: { image_key: 'img_v2_e2e' } });
      }
      const m = u.pathname.match(/^\/open-apis\/im\/v1\/messages\/([^/]+)\/resources\/([^/]+)$/);
      if (m) {
        rec.resources += 1;
        const key = decodeURIComponent(m[2]);
        const buf = key === 'file_v2_e2e_doc' && rec.docBytes
          ? rec.docBytes
          : Buffer.from('E2E-RESOURCE');
        res.writeHead(200, { 'Content-Type': 'application/octet-stream', 'Content-Length': buf.length });
        return res.end(buf);
      }
      return jsonRes(res, 404, { code: 404, msg: `not found: ${u.pathname}` });
    });
  });
  return new Promise((resolve) => {
    server.listen(0, '127.0.0.1', () => {
      resolve({ server, base: `http://127.0.0.1:${server.address().port}` });
    });
  });
}

function httpPost(url, raw, headers = {}) {
  return new Promise((resolve, reject) => {
    const u = new URL(url);
    const req = http.request({
      hostname: u.hostname, port: u.port, path: u.pathname + u.search, method: 'POST',
      headers: { ...headers, 'Content-Length': Buffer.byteLength(raw) },
    }, (res) => {
      const chunks = [];
      res.on('data', (c) => chunks.push(c));
      res.on('end', () => {
        const text = Buffer.concat(chunks).toString('utf8');
        let json = {};
        try { json = JSON.parse(text); } catch { json = { raw: text }; }
        resolve({ status: res.statusCode, json });
      });
    });
    req.on('error', reject);
    req.end(raw);
  });
}

/** 按飞书的 AES-256-CBC 规则加密一个事件体。 */
function encryptBody(obj, key) {
  const iv = crypto.randomBytes(16);
  const k = crypto.createHash('sha256').update(key).digest();
  const c = crypto.createCipheriv('aes-256-cbc', k, iv);
  const enc = Buffer.concat([iv, c.update(JSON.stringify(obj), 'utf8'), c.final()]);
  return JSON.stringify({ encrypt: enc.toString('base64') });
}

function eventBody(eventId, message, { openId = 'ou_e2e', chatId = 'oc_e2e' } = {}) {
  return {
    schema: '2.0',
    header: {
      event_id: eventId, event_type: 'im.message.receive_v1',
      create_time: String(Date.now()), token: VERIFY_TOKEN, app_id: 'cli_e2e',
    },
    event: {
      sender: { sender_id: { open_id: openId }, sender_type: 'user' },
      message: {
        message_id: message.message_id, chat_id: chatId, chat_type: 'p2p',
        message_type: message.message_type || 'text',
        content: message.content, create_time: String(Date.now()),
      },
    },
  };
}

async function main() {
  console.log('\n[0] 前置：知识中枢在跑');
  const health = await fetch('http://127.0.0.1:8765/api/im/health', {
    signal: AbortSignal.timeout(5000),
  }).then((r) => r.json()).catch((e) => ({ ok: false, error: e.message }));
  check('知识中枢 /api/im/health 可用', health.ok === true, JSON.stringify(health).slice(0, 200));
  if (!health.ok) {
    console.log(`\n结果：${pass} 通过，${fail} 失败（服务没起来，后续无法验）`);
    process.exit(1);
  }

  const fake = await startFakeFeishu();
  const home = path.join(TMP, 'channel');
  const cfg = {
    channel: 'feishu',
    home,
    base: 'http://127.0.0.1:8765',
    maxTextLen: 1600,
    maxProgressNotices: 2,
    progressMinGapMs: 3000,
    pollTimeout: 5,
    exportDirs: [path.join(ROOT, 'exports')],
    repoRoot: ROOT,
    // 必须用真实收件目录：Python 只接受 AGENT_IM_INBOX/exports 下的附件路径
    inboxDir: path.join(ROOT, 'data/agent/im_inbox'),
    feishu: {
      appId: 'cli_e2e',
      appSecret: 'secret',
      verificationToken: VERIFY_TOKEN,
      encryptKey: ENCRYPT_KEY,
      baseUrl: fake.base,
      webhookHost: '127.0.0.1',
      webhookPort: 0,
      webhookPath: '/feishu/event',
    },
  };

  const logger = {
    info: (m) => console.log(`       · ${m}`),
    warn: (m) => console.log(`       ! ${m}`),
    error: (m) => console.log(`       ✗ ${m}`),
    debug: () => {},
  };

  const adapter = createFeishuAdapter({ cfg, log: logger });
  const client = new KbClient({ base: cfg.base, channel: 'feishu', logger });
  const state = new State(path.join(home, 'state.json'), logger);
  const outbox = new Outbox(path.join(home, 'outbox.jsonl'), logger);
  const inbox = new Outbox(path.join(home, 'inbox.jsonl'), logger);
  const pipeline = new Pipeline({
    client, outbox, inbox, state, adapter, logger, cfg,
  });

  await adapter.start({ onMessage: (m) => pipeline.handle(m) });
  const u = new URL(adapter.status().webhook);
  const wh = `http://127.0.0.1:${u.port}${u.pathname}`;

  async function post(raw) {
    const ts = String(Date.now());
    const nonce = crypto.randomBytes(4).toString('hex');
    return httpPost(wh, raw, {
      'Content-Type': 'application/json',
      'X-Lark-Request-Timestamp': ts,
      'X-Lark-Request-Nonce': nonce,
      'X-Lark-Signature': signPayload(ts, nonce, ENCRYPT_KEY, raw),
    });
  }


  console.log('\n[1] URL 校验');
  const ch = await post(JSON.stringify({
    challenge: 'e2e-challenge', token: VERIFY_TOKEN, type: 'url_verification',
  }));
  check('challenge 原样返回', ch.status === 200 && ch.json.challenge === 'e2e-challenge', JSON.stringify(ch));

  console.log('\n[2] 加密事件 → 真模型 → 回消息');
  const ev = eventBody(`ev_e2e_text_${RUN}`, {
    message_id: `om_e2e_text_${RUN}`,
    content: JSON.stringify({ text: '用一句话说明你是谁，不要用任何工具' }),
  });
  const t0 = Date.now();
  const r = await post(encryptBody(ev, ENCRYPT_KEY));
  check('回调 200 立刻返回（不等模型）', r.status === 200 && (Date.now() - t0) < 3000, `耗时 ${Date.now() - t0}ms`);

  // 等回复出现在假飞书（模型一般 5-60 秒）
  const deadline = Date.now() + 180000;
  while (Date.now() < deadline && rec.messages.length === 0) {
    await new Promise((rr) => setTimeout(rr, 500));
  }
  const sent = rec.messages.filter((m) => m.body.msg_type === 'text');
  check('飞书侧收到回执消息', sent.length >= 1, `收到 ${rec.messages.length} 条`);
  if (sent.length) {
    const txt = JSON.parse(sent[0].body.content).text;
    check('回复正文非空且不是报错', txt.trim().length >= 5 && !txt.includes('⚠️'), txt.slice(0, 120));
    check('回复发回原 chat_id', sent[0].receiveIdType === 'chat_id'
      && sent[0].body.receive_id === 'oc_e2e', JSON.stringify(sent[0].body).slice(0, 160));
    check('带 Bearer 令牌', sent[0].auth === 'Bearer t-e2e', sent[0].auth);
    console.log(`       回复预览：${txt.slice(0, 80).replace(/\n/g, ' ')}`);
  }

  console.log('\n[2b] 附件 → 智能体真读文件');

  const docPath = path.join(TMP, '测试公文.docx');
  execFileSync(path.join(ROOT, 'venv/bin/python'), ['-c', `
import sys
from docx import Document
d = Document()
d.add_heading('E2E 测试公文标题', level=1)
d.add_paragraph('这是一份用于飞书附件链路的测试公文。')
d.save(sys.argv[1])
`, docPath], { cwd: ROOT });
  rec.docBytes = fs.readFileSync(docPath);

  const msgsBefore = rec.messages.length;
  const evFile = eventBody(`ev_e2e_file_${RUN}`, {
    message_id: `om_e2e_file_${RUN}`,
    message_type: 'file',
    content: JSON.stringify({ file_key: 'file_v2_e2e_doc', file_name: '测试公文.docx' }),
  });
  await post(encryptBody(evFile, ENCRYPT_KEY));

  const dl = Date.now() + 180000;
  let fileReply = '';
  while (Date.now() < dl) {
    const texts = rec.messages.slice(msgsBefore)
      .filter((m) => m.body.msg_type === 'text')
      .map((m) => { try { return JSON.parse(m.body.content).text; } catch { return ''; } });
    const hit = texts.find((t) => t.includes('E2E 测试公文标题'));
    if (hit) { fileReply = hit; break; }
    if (texts.length && texts.some((t) => t.includes('没看到') || t.includes('没有附件'))) break;
    await new Promise((rr) => setTimeout(rr, 500));
  }
  check('附件被下载并交给智能体', rec.resources >= 1, `resources=${rec.resources}`);
  check('智能体读到了附件里的标题', fileReply.includes('E2E 测试公文标题'),
    `回复：${fileReply.slice(0, 160) || '（没等到）'}`);

  console.log('\n[3] 投递链路收尾');
  const pend = await client.pending({ limit: 10 }).catch(() => ({ runs: [] }));
  check('没有遗留未投递的 run', (pend.runs || []).length === 0, JSON.stringify(pend).slice(0, 200));
  check('发件箱已清空', pipeline.outbox.size() === 0);

  console.log('\n[4] 平台重投同一事件不重复执行');
  const hAfterFile = await fetch('http://127.0.0.1:8765/api/im/health', {
    signal: AbortSignal.timeout(5000),
  }).then((x) => x.json());
  const runsAfterFile = hAfterFile.total_runs || 0;
  const before = rec.messages.length;
  await post(encryptBody(ev, ENCRYPT_KEY));
  await new Promise((rr) => setTimeout(rr, 1500));
  const h2 = await fetch('http://127.0.0.1:8765/api/im/health', {
    signal: AbortSignal.timeout(5000),
  }).then((x) => x.json());
  check('本地按 event_id 去重', adapter.status().counts.duplicates >= 1,
    JSON.stringify(adapter.status().counts));
  check('没有多跑一轮模型', (h2.total_runs || 0) === runsAfterFile,
    `expected=${runsAfterFile} after=${h2.total_runs}`);
  check('没有多发消息', rec.messages.length === before, `${before} → ${rec.messages.length}`);

  await adapter.stop();
  await new Promise((rr) => fake.server.close(rr));

  console.log(`\n结果：${pass} 通过，${fail} 失败`);
  try { fs.rmSync(TMP, { recursive: true, force: true }); } catch { /* ignore */ }
  process.exit(fail ? 1 : 0);
}

main().catch((e) => {
  console.error('测试自身崩了:', e);
  process.exit(1);
});
