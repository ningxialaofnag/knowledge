#!/usr/bin/env node
// tests/test_wecom_e2e.mjs — 企业微信通道端到端验收（不碰真企业微信）。
//
// 做法：起一个假企业微信网关（本地 HTTP），把适配器的 baseUrl 指过去；
// 再用「假企业微信服务器」的姿势把加密回调 POST 到适配器的回调端口。
//
//   假企业微信网关 ← 适配器（真的协议实现：验签/AES 解密/上传素材/发消息）
//        │
//        ▼
//   pipeline（真的投递、长轮询、发件箱）
//        │
//        ▼
//   知识中枢 8765（真的 Python 服务，真的模型）
//
// 验的是那条主链：手机上说一句 → NAS 上写 Word → 文件发回手机。
// 真机只差 corp_id/secret/agent_id/token/aes_key 五个值，这里先把逻辑跑通。
//
// 前置：知识中枢在 8765 上跑着。
// 跑法：node tests/test_wecom_e2e.mjs

import http from 'node:http';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';

import { createWecomAdapter } from '../channels/node/src/adapters/wecom.mjs';
import { KbClient } from '../channels/node/src/kbclient.mjs';
import { State } from '../channels/node/src/state.mjs';
import { Outbox } from '../channels/node/src/queue.mjs';
import { Pipeline } from '../channels/node/src/pipeline.mjs';
import { signMessage, encrypt as wecomEncrypt } from '../channels/node/src/wecom/inbound.mjs';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), 'wc-e2e-'));
const AES_KEY = 'jWmYm7qr5nMoAUwZRjGtBxmz3KA1tkAj3ykkR6q2B2C'; // 官方示例（43 字符）
const CORP_ID = 'ww_e2e_corp';
const WC_TOKEN = 'e2e-wecom-token';
// 每次跑的 MsgId 都不同：知识中枢按 msg_id 去重，复用会被当成平台重投
const RUN = Date.now().toString(36);
// 本测试开始时间（秒）：知识库里可能有上一轮测试没投完的 run，不能算到这一轮头上
const TEST_START = Math.floor(Date.now() / 1000);

let pass = 0;
let fail = 0;
function check(name, cond, detail = '') {
  if (cond) { pass += 1; console.log(`  ok   ${name}`); }
  else { fail += 1; console.log(`  FAIL ${name}${detail ? `\n       ${detail}` : ''}`); }
}

const rec = {
  tokens: 0, sends: [], uploads: [], gets: [], docBytes: null, health: [],
};

function jsonRes(res, code, obj) {
  res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8' });
  res.end(JSON.stringify(obj));
}

/** 假企业微信网关：gettoken / message/send / media/upload / media/get。 */
function startFakeWecom() {
  const server = http.createServer((req, res) => {
    const chunks = [];
    req.on('data', (c) => chunks.push(c));
    req.on('end', () => {
      const raw = Buffer.concat(chunks);
      const u = new URL(req.url, 'http://x');
      const token = u.searchParams.get('access_token');

      if (u.pathname === '/cgi-bin/gettoken') {
        rec.tokens += 1;
        return jsonRes(res, 200, {
          errcode: 0, errmsg: 'ok', access_token: 'wc-e2e-token', expires_in: 7200,
        });
      }
      if (u.pathname === '/cgi-bin/message/send' && req.method === 'POST') {
        rec.sends.push({
          token, body: JSON.parse(raw.toString('utf8') || '{}'), at: Date.now(),
        });
        return jsonRes(res, 200, {
          errcode: 0, errmsg: 'ok', invaliduser: '', msgid: `mid_${rec.sends.length}`,
        });
      }
      if (u.pathname === '/cgi-bin/media/upload' && req.method === 'POST') {
        rec.uploads.push({
          type: u.searchParams.get('type'),
          token,
          ctype: req.headers['content-type'] || '',
          size: raw.length,
        });
        return jsonRes(res, 200, {
          errcode: 0, errmsg: 'ok', media_id: `media_${u.searchParams.get('type')}_e2e`,
        });
      }
      if (u.pathname === '/cgi-bin/media/get') {
        const id = u.searchParams.get('media_id') || '';
        rec.gets.push(id);
        if (id.startsWith('bad_')) return jsonRes(res, 200, { errcode: 40007, errmsg: 'invalid media_id' });
        // 1x1 透明 PNG，够验证「按魔数识别 + 落盘 + 交给智能体」
        const buf = Buffer.from(
          'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR42mP8/x8AAusB9Y9Zl1sAAAAASUVORK5CYII=',
          'base64',
        );
        res.writeHead(200, {
          'Content-Type': 'application/octet-stream',
          'Content-Length': buf.length,
        });
        return res.end(buf);
      }
      return jsonRes(res, 404, { errcode: 404, errmsg: `not found: ${u.pathname}` });
    });
  });
  return new Promise((resolve) => {
    server.listen(0, '127.0.0.1', () => {
      resolve({ server, base: `http://127.0.0.1:${server.address().port}` });
    });
  });
}

function httpSend(url, { method = 'POST', raw = null, headers = {} } = {}) {
  return new Promise((resolve, reject) => {
    const u = new URL(url);
    const h = { ...headers };
    if (raw !== null) h['Content-Length'] = Buffer.byteLength(raw);
    const req = http.request({
      hostname: u.hostname, port: u.port, path: u.pathname + u.search, method, headers: h,
    }, (res) => {
      const chunks = [];
      res.on('data', (c) => chunks.push(c));
      res.on('end', () => resolve({ status: res.statusCode, text: Buffer.concat(chunks).toString('utf8') }));
    });
    req.on('error', reject);
    req.end(raw === null ? undefined : raw);
  });
}

/** 等到「没有在跑的 run、没有待发的消息」——平台重投测试必须先安静下来。 */
async function awaitQuiet(pipeline, timeoutMs = 180000) {
  const t0 = Date.now();
  let quietSince = 0;
  while (Date.now() - t0 < timeoutMs) {
    const h = await fetch('http://127.0.0.1:8765/api/im/health', { signal: AbortSignal.timeout(5000) })
      .then((r) => r.json()).catch(() => ({}));
    const busy = (h.running || 0) > 0 || pipeline.outbox.size() > 0
      || (pipeline.inbox && pipeline.inbox.size() > 0);
    if (!busy) {
      if (!quietSince) quietSince = Date.now();
      if (Date.now() - quietSince > 2500) return true;
    } else quietSince = 0;
    await new Promise((r) => setTimeout(r, 500));
  }
  return false;
}

async function waitUntil(fn, ms, step = 500) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    if (await fn()) return true;
    await new Promise((r) => setTimeout(r, step));
  }
  return false;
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

  const fake = await startFakeWecom();
  const home = path.join(TMP, 'channel');
  const cfg = {
    channel: 'wecom',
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
    wecom: {
      corpId: CORP_ID,
      corpSecret: 'test-secret',
      agentId: '1000002',
      token: WC_TOKEN,
      encodingAESKey: AES_KEY,
      baseUrl: fake.base,
      webhookHost: '127.0.0.1',
      webhookPort: 0,
      webhookPath: '/wecom/callback',
    },
  };

  const logger = {
    info: (m) => console.log(`       · ${m}`),
    warn: (m) => console.log(`       ! ${m}`),
    error: (m) => console.log(`       ✗ ${m}`),
    debug: () => {},
  };

  const adapter = createWecomAdapter({ cfg, log: logger });
  const client = new KbClient({ base: cfg.base, channel: 'wecom', logger });
  const state = new State(path.join(home, 'state.json'), logger);
  const outbox = new Outbox(path.join(home, 'outbox.jsonl'), logger);
  const inbox = new Outbox(path.join(home, 'inbox.jsonl'), logger);
  const pipeline = new Pipeline({
    client, outbox, inbox, state, adapter, logger, cfg,
  });

  await adapter.start({ onMessage: (m) => pipeline.handle(m) });
  const u = new URL(adapter.status().webhook);
  const whBase = `http://127.0.0.1:${u.port}${u.pathname}`;

  /** 造一条加密回调并 POST 过去（相当于企业微信服务器）。 */
  async function postWecom(msgFields, msgId, { sign = true } = {}) {
    const fields = {
      ToUserName: CORP_ID,
      FromUserName: 'zhangsan_e2e',
      CreateTime: String(Math.floor(Date.now() / 1000)),
      MsgType: 'text',
      AgentID: '1000002',
      MsgId: msgId,
      ...msgFields,
    };
    const inner = `<xml>${Object.entries(fields)
      .map(([k, v]) => `<${k}><![CDATA[${v}]]></${k}>`).join('')}</xml>`;
    const encrypted = wecomEncrypt(inner, AES_KEY, { corpId: CORP_ID });
    const ts = String(Date.now());
    const nonce = crypto.randomBytes(4).toString('hex');
    const sig = sign
      ? signMessage({ token: WC_TOKEN, timestamp: ts, nonce, encrypted })
      : 'deadbeefdeadbeefdeadbeefdeadbeefdeadbeef';
    const body = `<xml><ToUserName><![CDATA[${CORP_ID}]]></ToUserName>`
      + `<AgentID><![CDATA[1000002]]></AgentID>`
      + `<Encrypt><![CDATA[${encrypted}]]></Encrypt></xml>`;
    return httpSend(`${whBase}?msg_signature=${sig}&timestamp=${ts}&nonce=${nonce}`, {
      raw: body, headers: { 'Content-Type': 'text/xml' },
    });
  }

  console.log('\n[1] URL 校验（企业微信配回调地址时打的 GET）');
  const echo = wecomEncrypt('e2e-echo-ok', AES_KEY, { corpId: CORP_ID });
  const ts = String(Date.now());
  const nonce = 'e2e';
  const vsig = signMessage({ token: WC_TOKEN, timestamp: ts, nonce, encrypted: echo });
  const vr = await httpSend(
    `${whBase}?msg_signature=${vsig}&timestamp=${ts}&nonce=${nonce}&echostr=${encodeURIComponent(echo)}`,
    { method: 'GET' },
  );
  check('echostr 解密后原样返回', vr.status === 200 && vr.text === 'e2e-echo-ok', `${vr.status} ${vr.text.slice(0, 80)}`);

  console.log('\n[2] 加密事件 → 真模型 → 回文本');
  const t0 = Date.now();
  const r1 = await postWecom(
    { Content: '用一句话说明你是谁，不要用任何工具' },
    `1001_${RUN}`,
  );
  check('回调 200 立刻返回（不等模型）', r1.status === 200 && (Date.now() - t0) < 3000,
    `耗时 ${Date.now() - t0}ms`);

  const gotText = await waitUntil(
    () => rec.sends.some((s) => s.body.msgtype === 'text'), 180000,
  );
  check('企业微信侧收到文本回执', gotText, `收到 ${rec.sends.length} 条`);
  const textSends = rec.sends.filter((s) => s.body.msgtype === 'text');
  if (textSends.length) {
    const body = textSends[0].body;
    const txt = String(body.text?.content || '');
    check('回复正文非空且不是报错', txt.trim().length >= 5 && !txt.includes('⚠️'), txt.slice(0, 120));
    check('回复发给原用户', body.touser === 'zhangsan_e2e', String(body.touser));
    check('带本应用的 agentid', String(body.agentid) === '1000002', String(body.agentid));
    check('带 access_token', textSends[0].token === 'wc-e2e-token', String(textSends[0].token));
    console.log(`       回复预览：${txt.slice(0, 80).replace(/\n/g, ' ')}`);
  }

  console.log('\n[3] 主场景：手机上说一句 → 生成 Word → 文件发回');
  const uploadsBefore = rec.uploads.length;
  // 指令要写成「不要查资料、不要反问、直接写」：模型前面几轮若搜到「缺事实就别写」的
  // 历史对话，会倾向于反过来问你要素，测试就变成验模型心情了。
  const r2 = await postWecom(
    { Content: '不要查资料、不要问问题，直接写：一份 200 字左右的会议通知，'
      + '标题用「关于召开季度工作会议的通知」，时间 2026 年 12 月 10 日上午 9 点，'
      + '地点三楼会议室，参会人员为各部门负责人。写完保存成 Word 文档并发给我。' },
    `1002_${RUN}`,
  );
  check('第二条回调也秒回', r2.status === 200);

  const gotFile = await waitUntil(
    () => rec.sends.some((s) => s.body.msgtype === 'file'), 240000,
  );
  const fileSends = rec.sends.filter((s) => s.body.msgtype === 'file');
  check('企业微信侧收到文件消息', gotFile, `收到 ${rec.sends.length} 条，文件 ${fileSends.length} 条`);
  if (fileSends.length) {
    check('文件消息带 media_id', /^media_/.test(String(fileSends[0].body.file?.media_id)),
      JSON.stringify(fileSends[0].body).slice(0, 160));
    const up = rec.uploads.slice(uploadsBefore).find((x) => x.type === 'file');
    check('先上传素材再发文件', Boolean(up), `uploads=${JSON.stringify(rec.uploads.slice(uploadsBefore))}`);
    if (up) check('上传走 multipart', up.ctype.includes('multipart/form-data'), up.ctype);
  }

  console.log('\n[4] 入站图片：下载落盘 → 交给智能体');
  const getsBefore = rec.gets.length;
  const r3 = await postWecom(
    { MsgType: 'image', MediaId: 'media_img_e2e', PicUrl: 'http://fake/pic' },
    `1003_${RUN}`,
  );
  check('图片回调秒回', r3.status === 200);
  const gotImage = await waitUntil(() => rec.gets.length > getsBefore, 30000);
  check('适配器真的调了 media/get 下载', gotImage, `gets=${rec.gets.length}`);
  check('适配器计数里记了附件', adapter.status().counts.files >= 1,
    JSON.stringify(adapter.status().counts));
  // 图没有文字，模型可能回一句「收到图片」——等它回完，后面的重投测试才不会被这条回复干扰
  await waitUntil(() => rec.sends.length > textSends.length + fileSends.length, 120000);

  console.log('\n[5] 投递链路收尾');
  // 先等这一轮的 run 真正落地：刚发出去的图片 run 还在跑时，pending 里当然有它
  await awaitQuiet(pipeline);
  const pend = await client.pending({ limit: 50 }).catch(() => ({ runs: [] }));
  // 只看本轮产生的：知识库里可能躺着上一轮测试被强杀时留下的 run
  const mine = (pend.runs || []).filter((r) => Number(r.created_at || 0) >= TEST_START);
  check('本轮没有遗留未投递的 run', mine.length === 0, JSON.stringify(mine).slice(0, 200));
  check('发件箱已清空', pipeline.outbox.size() === 0);

  console.log('\n[6] 平台重投同一 MsgId 不重复执行');
  const quiet = await awaitQuiet(pipeline);
  check('投递链路已安静（后面才能断言「没有多发」）', quiet, '仍有 run 在跑或发件箱没清空');
  const hBefore = await fetch('http://127.0.0.1:8765/api/im/health', {
    signal: AbortSignal.timeout(5000),
  }).then((x) => x.json());
  const runsBefore = hBefore.total_runs || 0;
  const sendsBefore = rec.sends.length;
  await postWecom({ Content: '用一句话说明你是谁，不要用任何工具' }, `1001_${RUN}`);
  await new Promise((rr) => setTimeout(rr, 2000));
  const hAfter = await fetch('http://127.0.0.1:8765/api/im/health', {
    signal: AbortSignal.timeout(5000),
  }).then((x) => x.json());
  check('本地按 MsgId 去重', adapter.status().counts.duplicates >= 1,
    JSON.stringify(adapter.status().counts));
  check('没有多跑一轮模型', (hAfter.total_runs || 0) === runsBefore,
    `expected=${runsBefore} after=${hAfter.total_runs}`);
  check('没有多发消息', rec.sends.length === sendsBefore, `${sendsBefore} → ${rec.sends.length}`);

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
