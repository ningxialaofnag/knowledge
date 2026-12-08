// channels/node/test/run.mjs — 通道服务自测（不联网、不起微信）。
//
// 分三层：
//   1. 纯函数：切段、去 Markdown、事件折叠
//   2. 组件：发件箱持久化/重放、状态原子写
//   3. 链路：用假客户端模拟「投递→长轮询→发件箱」整个流程，包括断线重连
//
// 跑法：cd channels/node && node test/run.mjs

import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import http from 'node:http';
import crypto from 'node:crypto';

import { segment, toPlain, buildDeliveries, collectFiles, isAllowedFile } from '../src/format.mjs';
import { Outbox } from '../src/queue.mjs';
import { State } from '../src/state.mjs';
import { Pipeline } from '../src/pipeline.mjs';
import { KbClient } from '../src/kbclient.mjs';
import { toInbound, extractText, detectImageExt } from '../src/wechat/inbound.mjs';
import { createFeishuAdapter } from '../src/adapters/feishu.mjs';
import { createWecomAdapter } from '../src/adapters/wecom.mjs';
import {
  signPayload, verifySignature, decryptPayload, parseCallback,
  messageText, messageAttachment, stripMentions,
} from '../src/feishu/inbound.mjs';
import {
  signMessage, encrypt as wecomEncrypt, decrypt as wecomDecrypt,
  parseXml, chunkByBytes, extractMessage, pad as wecomPad, unpad as wecomUnpad,
  aesKey, verifySignature as wecomVerify,
} from '../src/wecom/inbound.mjs';
import { loadConfig } from '../src/config.mjs';
import { splitText, sanitizeWeChatText } from '../src/vendor/weixin/send.js';

let pass = 0;
let fail = 0;

function test(name, fn) {
  try {
    const r = fn();
    if (r && typeof r.then === 'function') {
      return r.then(() => { pass += 1; console.log(`  ok   ${name}`); })
        .catch((e) => { fail += 1; console.log(`  FAIL ${name}\n       ${e.message}`); });
    }
    pass += 1;
    console.log(`  ok   ${name}`);
  } catch (e) {
    fail += 1;
    console.log(`  FAIL ${name}\n       ${e.message}`);
  }
  return Promise.resolve();
}

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'kb-chan-test-'));
const silent = { debug() {}, info() {}, warn() {}, error() {} };

async function main() {
  console.log('\n[1] 格式化');

  await test('短文本不切', () => {
    assert.deepEqual(segment('你好', 100), ['你好']);
  });

  await test('长文本按段落切且不超长', () => {
    const para = '这是一段用于测试的文字，'.repeat(20);
    const text = Array.from({ length: 6 }, () => para).join('\n\n');
    const chunks = segment(text, 500);
    assert.ok(chunks.length > 1, '应该切成多段');
    for (const c of chunks) assert.ok(c.length <= 520, `单段超长: ${c.length}`);
    assert.equal(chunks.join('').replace(/\s/g, ''), text.replace(/\s/g, ''));
  });

  await test('Markdown 表格与加粗被清理', () => {
    const md = '## 结论\n\n**重点**：这么做\n\n| 项目 | 金额 |\n|---|---|\n| 一 | 2 |';
    const t = toPlain(md);
    assert.ok(!t.includes('**'), '加粗标记应去掉');
    assert.ok(!t.includes('##'), '标题标记应去掉');
    assert.ok(!t.includes('|'), '表格竖线应去掉');
    assert.ok(t.includes('结论') && t.includes('重点') && t.includes('项目'));
  });

  await test('文件事件去重保序', () => {
    const evs = [
      { type: 'file', path: '/a/x.docx', name: 'x.docx' },
      { type: 'text_delta', text: '好的' },
      { type: 'file', path: '/a/x.docx', name: 'x.docx' },
      { type: 'file', path: '/a/y.pptx', name: 'y.pptx' },
    ];
    assert.deepEqual(collectFiles(evs).map((f) => f.name), ['x.docx', 'y.pptx']);
  });

  await test('结束产物包含正文段与文件', () => {
    const parts = buildDeliveries({
      reply: '做好了。\n\n文件在下面。',
      events: [{ type: 'file', path: '/tmp/kb-chan-test-x/a.docx', name: 'a.docx' }],
      maxTextLen: 500,
    });
    assert.equal(parts[0].kind, 'text');
    assert.ok(parts.some((p) => p.kind === 'file' && p.name === 'a.docx'));
  });

  await test('文件白名单挡住越界路径与危险后缀', () => {
    const dirs = ['/vol2/x/exports'];
    assert.equal(isAllowedFile('/vol2/x/exports/a.docx', dirs), true);
    assert.equal(isAllowedFile('/etc/passwd', dirs), false);
    assert.equal(isAllowedFile('/vol2/x/exports/../secret.docx', dirs), false);
    assert.equal(isAllowedFile('/vol2/x/exports/a.sh', dirs), false);
  });

  console.log('\n[1b] 微信消息转换');

  await test('取正文：纯文本 / 引用 / 语音转写', () => {
    assert.equal(extractText([{ type: 1, text_item: { text: '写个通知' } }]), '写个通知');
    assert.equal(extractText([{
      type: 1, text_item: { text: '改成这样' },
      ref_msg: { title: '交接单', message_item: { text_item: { text: '原文在此' } } },
    }]), '[引用: 交接单 | 原文在此]\n改成这样');
    assert.equal(extractText([{ type: 3, voice_item: { text: '语音转出来的字' } }]), '语音转出来的字');
  });

  await test('图片扩展名按魔数识别', () => {
    assert.equal(detectImageExt(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0, 0, 0, 0, 0, 0, 0, 0])), 'png');
    assert.equal(detectImageExt(Buffer.from([0xff, 0xd8, 0xff, 0, 0, 0, 0, 0, 0, 0, 0, 0])), 'jpg');
    assert.equal(detectImageExt(Buffer.alloc(4)), 'jpg');
  });

  await test('机器人自己发的消息被丢弃', async () => {
    assert.equal(await toInbound({ message_type: 2, from_user_id: 'u' }, {}), null);
    assert.equal(await toInbound({ message_type: 1 }, {}), null);
  });

  await test('msgId 用平台 message_id，保证重投可去重', async () => {
    const a = await toInbound({ message_type: 1, from_user_id: 'u1', message_id: 99,
      item_list: [{ type: 1, text_item: { text: '你好' } }] }, {});
    const b = await toInbound({ message_type: 1, from_user_id: 'u1', message_id: 99,
      item_list: [{ type: 1, text_item: { text: '你好' } }] }, {});
    assert.equal(a.msgId, 'wx_99');
    assert.equal(a.msgId, b.msgId);
  });

  await test('空消息（无文字无媒体）不投递', async () => {
    assert.equal(await toInbound({ message_type: 1, from_user_id: 'u1', item_list: [] }, {}), null);
  });

  await test('微信 4000 字切分：不超限且内容不丢', () => {
    const body = Array.from({ length: 300 }, (_, i) => `第${i + 1}段：`.padEnd(24, '内容')).join('\n\n');
    assert.ok(body.length > 4000);
    const chunks = splitText(body, 4000);
    assert.ok(chunks.length > 1, '应切成多条');
    for (const c of chunks) assert.ok(c.length <= 4000, `单条超限 ${c.length}`);
    // 多条时上游会加「（1/2）」前缀，比对内容前先去掉
    const stripped = chunks.map((c) => c.replace(/^（\d+\/\d+）/, '')).join('').replace(/\s/g, '');
    assert.equal(stripped, body.replace(/\s/g, ''));
    assert.ok(chunks[0].startsWith('（1/'), '多条时应带序号前缀');
  });

  await test('不合法 UTF-16 代理对被清理（微信会拒收）', () => {
    const bad = '正常文字\uD83D';
    const fixed = sanitizeWeChatText(bad);
    assert.ok(!/[\uD800-\uDBFF](?![\uDC00-\uDFFF])/.test(fixed), '不应残留孤立代理项');
  });

  console.log('\n[2] 发件箱与状态');

  await test('发件箱入箱即落盘，重启能读回', () => {
    const f = path.join(tmp, 'outbox1.jsonl');
    const q1 = new Outbox(f, silent);
    q1.pushMany([{ kind: 'text', text: '一' }, { kind: 'text', text: '二' }]);
    assert.equal(q1.size(), 2);
    const q2 = new Outbox(f, silent);
    assert.equal(q2.size(), 2, '重开应读到 2 条');
  });

  await test('发送成功才出箱，失败保留', async () => {
    const f = path.join(tmp, 'outbox2.jsonl');
    const q = new Outbox(f, silent);
    q.pushMany([{ kind: 'text', text: 'ok' }, { kind: 'text', text: 'boom' }]);
    let n = 0;
    await q.flush(async (item) => {
      n += 1;
      if (item.text === 'boom') throw new Error('网络断了');
      return true;
    });
    assert.equal(n, 2);
    assert.equal(q.size(), 1, '失败的那条要留着');
    assert.equal(new Outbox(f, silent).size(), 1, '磁盘上也要留着');
  });

  await test('坏消息不堵队：每失败 3 次挪到队尾，后面的先发', async () => {
    const f = path.join(tmp, 'outbox_rotate.jsonl');
    const q = new Outbox(f, silent);
    q.pushMany([{ kind: 'text', text: '坏' }, { kind: 'text', text: '好' }]);
    const tried = [];
    // stopOnError 默认 true：第一次就失败，坏消息挪到队尾后才轮到好消息
    for (let round = 0; round < 4; round += 1) {
      await q.flush(async (item) => {
        tried.push(item.text);
        if (item.text === '坏') throw new Error('这个用户收不到');
        return true;
      });
    }
    assert.ok(tried.includes('好'), `好消息应该被发出去，实际尝试 ${tried}`);
    assert.equal(q.size(), 1, '只剩坏的那条');
    assert.equal(q.list()[0].text, '坏');
  });

  await test('连续失败到上限就放弃（不会永远卡住）', async () => {
    const f = path.join(tmp, 'outbox_cap.jsonl');
    const q = new Outbox(f, silent);
    q.push({ kind: 'text', text: '永远发不出去' });
    for (let i = 0; i < 35; i += 1) {
      await q.flush(async () => { throw new Error('平台说这个用户不存在'); });
    }
    assert.equal(q.size(), 0, '到 30 次上限应出箱');
    assert.equal(new Outbox(f, silent).size(), 0, '磁盘上也清掉');
  });

  await test('状态原子写与游标增删', () => {
    const f = path.join(tmp, 'state.json');
    const s = new State(f, silent);
    s.setCursor('run:abc', { since: 7 });
    s.bump('messages');
    s.save();
    const s2 = new State(f, silent);
    assert.equal(s2.getCursor('run:abc').since, 7);
    assert.equal(s2.data.stats.messages, 1);
    s2.dropCursor('run:abc');
    s2.save();
    assert.equal(new State(f, silent).getCursor('run:abc'), null);
  });

  console.log('\n[3] 端到端链路（假客户端）');

  const fake = makeFakeClient();
  const outboxFile = path.join(tmp, 'outbox3.jsonl');
  const stateFile = path.join(tmp, 'state3.json');
  const sent = [];
  const adapter = {
    name: 'fake',
    async start() {},
    async sendText(to, text) { sent.push({ to, kind: 'text', text }); },
    async sendFile(to, f) { sent.push({ to, kind: 'file', ...f }); },
    async stop() {},
  };
  const cfg = {
    channel: 'console', maxTextLen: 500, maxProgressNotices: 2, progressMinGapMs: 0,
    pollTimeout: 0.1, exportDirs: [path.join(tmp, 'exports')], repoRoot: tmp,
  };
  fs.mkdirSync(path.join(tmp, 'exports'), { recursive: true });
  const docPath = path.join(tmp, 'exports', '方案.docx');
  fs.writeFileSync(docPath, 'x');

  const pipe = new Pipeline({
    client: fake, outbox: new Outbox(outboxFile, silent),
    state: new State(stateFile, silent), adapter, logger: silent, cfg,
  });

  await test('一条消息跑完能收到正文与文件', async () => {
    fake.reset([
      { type: 'run_start' }, { type: 'text_delta', text: '好的。' },
      { type: 'tool_call', name: 'doc_long_write' },
      { type: 'progress', text: '第 3 章' },
      { type: 'file', path: docPath, name: '方案.docx' },
      { type: 'run_end', status: 'completed' },
    ], '做好了，文件如下。');
    await pipe.handle({ userId: 'u1', text: '写个方案', msgId: 'm1' });
    const texts = sent.filter((s) => s.kind === 'text');
    const files = sent.filter((s) => s.kind === 'file');
    assert.ok(texts.some((t) => t.text.includes('做好了')), '正文应发出');
    assert.equal(files.length, 1, '文件应发出');
    assert.equal(pipe.outbox.size(), 0, '发完应清空发件箱');
  });

  await test('平台重发同一 msg_id 不会重复执行', async () => {
    fake.reset([{ type: 'text_delta', text: 'x' }, { type: 'run_end' }], 'x');
    const n0 = fake.inboundCalls;
    await pipe.handle({ userId: 'u1', text: '写个方案', msgId: 'm1' });
    assert.equal(fake.inboundCalls, n0 + 1, '只多一次 HTTP 投递');
    assert.equal(fake.runsExecuted, 1, '服务端只有一次真正执行');
  });

  await test('中途断线后从断点续拉，不丢内容', async () => {
    fake.reset([
      { type: 'run_start' }, { type: 'text_delta', text: 'A' },
      { type: 'text_delta', text: 'B' }, { type: 'run_end' },
    ], 'AB', { failAfter: 1 });
    const before = sent.length;
    await pipe.handle({ userId: 'u2', text: '写点东西', msgId: 'm2' });
    const after = sent.slice(before);
    assert.ok(after.some((s) => s.text && s.text.includes('AB')), '断线后仍应拿到完整正文');
  });

  await test('服务端重启（无事件仅有回复）也能补发', async () => {
    fake.pendingRuns = [{
      run_id: 'run_gone', user_id: 'u3', session_id: 's1', delivered: 0,
      n_events: 5, status: 'completed', reply: '这是重启前的结果。', has_events: false,
    }];
    const before = sent.length;
    const ackedBefore = fake.acked.length;
    await pipe.recover();
    const after = sent.slice(before);
    assert.ok(after.some((s) => s.text && s.text.includes('重启前的结果')), '应整段补发');
    assert.equal(fake.acked.length, ackedBefore + 1);
  });

  await test('坏文件路径不发给用户', async () => {
    fake.reset([
      { type: 'file', path: '/etc/shadow', name: 'shadow' },
      { type: 'run_end' },
    ], '好了');
    const before = sent.length;
    await pipe.handle({ userId: 'u4', text: 'x', msgId: 'm4' });
    const files = sent.slice(before).filter((s) => s.kind === 'file');
    assert.equal(files.length, 0, '越界文件不能发');
  });

  console.log('\n[4] 知识中枢宕机：消息不丢，恢复后补投');

  await test('投递失败入队，恢复后自动补投并回复', async () => {
    const inboxFile = path.join(tmp, 'inbox1.jsonl');
    const inbox = new Outbox(inboxFile, silent);
    const flaky = makeFakeClient();
    flaky.reset([{ type: 'text_delta', text: '补投成功' }, { type: 'run_end' }], '补投成功');
    let down = true;
    const realInbound = flaky.inbound.bind(flaky);
    flaky.inbound = async (a) => {
      if (down) { const e = new Error('连接被拒绝'); e.code = 'network'; throw e; }
      return realInbound(a);
    };
    const sent2 = [];
    const adapter2 = {
      name: 'fake2',
      async start() {},
      async sendText(to, text) { sent2.push(String(text)); },
      async sendFile() {},
      async stop() {},
    };
    const pipe2 = new Pipeline({
      client: flaky, outbox: new Outbox(path.join(tmp, 'outbox4.jsonl'), silent),
      inbox, state: new State(path.join(tmp, 'state4.json'), silent),
      adapter: adapter2, logger: silent, cfg,
    });

    await pipe2.handle({ userId: 'u9', text: '帮我写个通知', msgId: 'm9' });
    assert.equal(inbox.size(), 1, '消息应入口队列里等着');
    assert.ok(sent2.some((t) => t.includes('先记下了')), '应告诉用户已记下');

    down = false;
    await pipe2.drainInbox();
    assert.equal(inbox.size(), 0, '补投成功后应出队');
    assert.ok(sent2.some((t) => t.includes('补投成功')), '补投后应拿到回复');
  });

  await test('入口队列落盘，进程重启后还在', async () => {
    const f = path.join(tmp, 'inbox2.jsonl');
    const q = new Outbox(f, silent);
    q.push({ kind: 'inbound', to: 'u1', text: '断电前说的话', msgId: 'mx' });
    assert.equal(new Outbox(f, silent).size(), 1);
  });

  console.log('\n[5] 飞书协议（假网关）');

  await test('签名与解密：用自己的加密实现回环验证', () => {
    const sig = signPayload('1700000000', 'nonce1', 'ekey', '{"a":1}');
    assert.match(sig, /^[0-9a-f]{64}$/);
    assert.equal(verifySignature({
      timestamp: '1700000000', nonce: 'nonce1', signature: sig,
      encryptKey: 'ekey', rawBody: '{"a":1}',
    }), true);
    assert.equal(verifySignature({
      timestamp: '1700000000', nonce: 'nonce1', signature: sig,
      encryptKey: 'ekey', rawBody: '{"a":2}',
    }), false);
    assert.equal(verifySignature({
      timestamp: '', nonce: '', signature: '', encryptKey: 'ekey', rawBody: '{}',
    }), false, '配了 Encrypt Key 却没有签名头，必须拒绝');

    // 模拟飞书的 AES-256-CBC 加密，再让 decryptPayload 解回来
    const iv = crypto.randomBytes(16);
    const key = crypto.createHash('sha256').update('ekey').digest();
    const cipher = crypto.createCipheriv('aes-256-cbc', key, iv);
    const enc = Buffer.concat([iv, cipher.update('{"hello":"世界"}', 'utf8'), cipher.final()]);
    assert.deepEqual(decryptPayload(enc.toString('base64'), 'ekey'), { hello: '世界' });
  });

  await test('回调拆包：challenge / 事件 v2 / 非事件', () => {
    const ch = parseCallback(JSON.stringify({ challenge: 'c1', token: 't1', type: 'url_verification' }));
    assert.equal(ch.kind, 'challenge');
    assert.equal(ch.challenge, 'c1');
    const ev = parseCallback(JSON.stringify({
      header: { event_id: 'e1', event_type: 'im.message.receive_v1' },
      event: { message: { message_id: 'm1' } },
    }));
    assert.equal(ev.kind, 'event');
    assert.equal(ev.eventId, 'e1');
    assert.equal(ev.eventType, 'im.message.receive_v1');
    assert.equal(parseCallback(JSON.stringify({ foo: 1 })).kind, 'ignored');
    assert.throws(() => parseCallback('不是 JSON'), /合法 JSON/);
  });

  await test('取正文：text 去 @ 占位、post 富文本拼接', () => {
    assert.equal(stripMentions('@_user_1 帮我写个通知'), '帮我写个通知');
    assert.equal(messageText({
      message_type: 'text', content: JSON.stringify({ text: '@_user_1 你好' }),
    }), '你好');
    assert.equal(messageText({
      message_type: 'post',
      content: JSON.stringify({
        title: '周报',
        content: [[{ tag: 'text', text: '本周完成 ' }, { tag: 'a', text: '方案', href: 'https://x' }],
          [{ tag: 'text', text: '下周计划' }]],
      }),
    }), '周报\n本周完成 方案\n下周计划');
    assert.equal(messageText({ message_type: 'image', content: '{"image_key":"k"}' }), '');
  });

  await test('附件键：图片 / 文件 / 富文本夹图', () => {
    assert.deepEqual(messageAttachment({
      message_type: 'image', content: JSON.stringify({ image_key: 'img_1' }),
    }), { kind: 'image', type: 'image', fileKey: 'img_1', name: 'image' });
    const f = messageAttachment({
      message_type: 'file',
      content: JSON.stringify({ file_key: 'file_1', file_name: '需求.docx' }),
    });
    assert.equal(f.kind, 'file');
    assert.equal(f.name, '需求.docx');
    const p = messageAttachment({
      message_type: 'post',
      content: JSON.stringify({ content: [[{ tag: 'img', image_key: 'img_2' }]] }),
    });
    assert.equal(p.fileKey, 'img_2');
    assert.equal(messageAttachment({ message_type: 'text', content: '{"text":"x"}' }), null);
  });

  await test('配置：环境变量优先于 feishu.json', () => {
    const d = path.join(tmp, 'cfg-home');
    fs.mkdirSync(d, { recursive: true });
    fs.writeFileSync(path.join(d, 'feishu.json'), JSON.stringify({
      app_id: 'file-app', app_secret: 'file-secret', webhook_port: 9999,
    }));
    const c = loadConfig([], {
      KB_CHANNEL_HOME: d,
      FEISHU_APP_ID: 'env-app',
    }, { defaultHome: d });
    assert.equal(c.feishu.appId, 'env-app', '环境变量应覆盖文件');
    assert.equal(c.feishu.appSecret, 'file-secret', '文件里的 secret 应该读得到');
    assert.equal(c.feishu.webhookPort, 9999);
    assert.equal(c.feishu.baseUrl, 'https://open.feishu.cn');
    assert.equal(c.feishu.fileError, '');
  });

  // 假飞书开放平台：只实现本适配器用到的 5 个接口
  const fsRec = { tokens: 0, messages: [], files: [], images: [], auth: '' };
  const fakeFeishu = await startFakeFeishu(fsRec);

  const fhome = path.join(tmp, 'feishu-home');
  const finbox = path.join(tmp, 'feishu-inbox');
  const fcfg = {
    home: fhome,
    inboxDir: finbox,
    channel: 'feishu',
    feishu: {
      appId: 'cli_test_app',
      appSecret: 'test-secret',
      verificationToken: 'vtok',
      encryptKey: 'ekey',
      baseUrl: fakeFeishu.base,
      webhookHost: '127.0.0.1',
      webhookPort: 0,
      webhookPath: '/feishu/event',
      maxFileBytes: 5 * 1024 * 1024,
      maxAttachmentBytes: 5 * 1024 * 1024,
    },
  };

  const received = [];
  const fadapter = createFeishuAdapter({ cfg: fcfg, log: silent });
  await fadapter.start({ onMessage: async (m) => { received.push(m); } });
  const u = new URL(fadapter.status().webhook);
  const wh = `http://127.0.0.1:${u.port}${u.pathname}`;

  async function postCallback(raw, { sign = true } = {}) {
    const ts = String(Date.now());
    const nonce = crypto.randomBytes(4).toString('hex');
    const headers = { 'Content-Type': 'application/json' };
    if (sign) {
      headers['X-Lark-Request-Timestamp'] = ts;
      headers['X-Lark-Request-Nonce'] = nonce;
      headers['X-Lark-Signature'] = signPayload(ts, nonce, 'ekey', raw);
    }
    return httpPost(wh, raw, headers);
  }

  function eventBody(eventId, message, { openId = 'ou_user1', chatType = 'p2p', chatId = 'oc_chat1' } = {}) {
    return JSON.stringify({
      schema: '2.0',
      header: {
        event_id: eventId, event_type: 'im.message.receive_v1',
        create_time: String(Date.now()), token: 'vtok', app_id: 'cli_test_app',
      },
      event: {
        sender: { sender_id: { open_id: openId }, sender_type: 'user' },
        message: {
          message_id: message.message_id || `om_${eventId}`,
          chat_id: chatId, chat_type: chatType,
          message_type: message.message_type || 'text',
          content: message.content, create_time: String(Date.now()),
        },
      },
    });
  }

  async function waitFor(fn, ms = 4000) {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) {
      if (fn()) return true;
      await new Promise((r) => setTimeout(r, 20));
    }
    return false;
  }

  await test('URL 校验：challenge 原样返回', async () => {
    const r = await postCallback(JSON.stringify({ challenge: 'chal-1', token: 'vtok', type: 'url_verification' }));
    assert.equal(r.status, 200);
    assert.equal(r.json.challenge, 'chal-1');
  });

  await test('明文事件：投递成通道消息（@ 占位被去掉）', async () => {
    const raw = eventBody('ev_text', {
      message_id: 'om_1', content: JSON.stringify({ text: '@_user_1 帮我写个通知' }),
    });
    const r = await postCallback(raw);
    assert.equal(r.status, 200);
    assert.equal(await waitFor(() => received.length === 1), true, '适配器应在 4 秒内投递');
    const m = received[0];
    assert.equal(m.userId, 'ou_user1');
    assert.equal(m.text, '帮我写个通知');
    assert.equal(m.msgId, 'fs_om_1');
    assert.deepEqual(m.attachments, []);
  });

  await test('发文本：私聊回到原 chat_id，带 Bearer 令牌', async () => {
    await fadapter.sendText('ou_user1', '你好，这是回复');
    assert.equal(fsRec.messages.length, 1);
    const call = fsRec.messages[0];
    assert.equal(call.receiveIdType, 'chat_id');
    assert.equal(call.body.receive_id, 'oc_chat1');
    assert.equal(call.body.msg_type, 'text');
    assert.equal(JSON.parse(call.body.content).text, '你好，这是回复');
    assert.equal(call.auth, 'Bearer t-test');
    assert.equal(fsRec.tokens, 1, '令牌应缓存复用');
  });

  await test('同一 event_id 重投只处理一次', async () => {
    const raw = eventBody('ev_text', {
      message_id: 'om_1', content: JSON.stringify({ text: '@_user_1 帮我写个通知' }),
    });
    await postCallback(raw);
    await new Promise((r) => setTimeout(r, 100));
    assert.equal(received.length, 1, '重复事件不应再次投递');
    assert.equal(fadapter.status().counts.duplicates, 1);
  });

  await test('加密事件：解开后照样投递', async () => {
    const inner = JSON.parse(eventBody('ev_enc', {
      message_id: 'om_2', content: JSON.stringify({ text: '加密通道也能用' }),
    }));
    const iv = crypto.randomBytes(16);
    const key = crypto.createHash('sha256').update('ekey').digest();
    const cipher = crypto.createCipheriv('aes-256-cbc', key, iv);
    const enc = Buffer.concat([iv, cipher.update(JSON.stringify(inner), 'utf8'), cipher.final()]);
    const raw = JSON.stringify({ encrypt: enc.toString('base64') });
    const r = await postCallback(raw);
    assert.equal(r.status, 200);
    assert.equal(await waitFor(() => received.some((m) => m.text === '加密通道也能用')), true);
  });

  await test('签名不对：403，且不投递', async () => {
    const before = received.length;
    const ts = String(Date.now());
    const r = await httpPost(wh, eventBody('ev_bad_sig', {
      message_id: 'om_bad', content: JSON.stringify({ text: '不该被处理' }),
    }), {
      'Content-Type': 'application/json',
      'X-Lark-Request-Timestamp': ts,
      'X-Lark-Request-Nonce': 'n',
      'X-Lark-Signature': 'deadbeef',
    });
    assert.equal(r.status, 403);
    await new Promise((r2) => setTimeout(r2, 100));
    assert.equal(received.length, before);
  });

  await test('Verification Token 不对：403，不投递', async () => {
    const before = received.length;
    const evt = JSON.parse(eventBody('ev_bad_token', {
      message_id: 'om_bad_token', content: JSON.stringify({ text: '不该被处理' }),
    }));
    evt.header.token = 'wrong-token';
    const r = await postCallback(JSON.stringify(evt));
    assert.equal(r.status, 403);
    await new Promise((r2) => setTimeout(r2, 100));
    assert.equal(received.length, before);
  });

  await test('群聊：回复回到群 chat_id', async () => {
    const raw = eventBody('ev_group', {
      message_id: 'om_3', content: JSON.stringify({ text: '群里也能用' }),
    }, { openId: 'ou_group_user', chatType: 'group', chatId: 'oc_group' });
    await postCallback(raw);
    assert.equal(await waitFor(() => received.some((m) => m.userId === 'ou_group_user')), true);
    await fadapter.sendText('ou_group_user', '群回复');
    const call = fsRec.messages[fsRec.messages.length - 1];
    assert.equal(call.receiveIdType, 'chat_id');
    assert.equal(call.body.receive_id, 'oc_group');
  });

  await test('文件消息：下载落盘，附件交给智能体', async () => {
    const raw = eventBody('ev_file', {
      message_id: 'om_4',
      message_type: 'file',
      content: JSON.stringify({ file_key: 'file_v2_in', file_name: '需求.docx' }),
    });
    await postCallback(raw);
    assert.equal(await waitFor(() => received.some((m) => m.msgId === 'fs_om_4')), true);
    const m = received.find((x) => x.msgId === 'fs_om_4');
    assert.equal(m.attachments.length, 1);
    const a = m.attachments[0];
    assert.equal(a.kind, 'file');
    assert.equal(a.name, '需求.docx');
    assert.equal(fs.readFileSync(a.path, 'utf8'), 'DOCX-CONTENT');
    assert.ok(a.path.startsWith(finbox), '必须落在收件目录内');
  });

  await test('图片消息：按魔数补扩展名', async () => {
    const raw = eventBody('ev_img', {
      message_id: 'om_5',
      message_type: 'image',
      content: JSON.stringify({ image_key: 'img_v2_in' }),
    });
    await postCallback(raw);
    assert.equal(await waitFor(() => received.some((m) => m.msgId === 'fs_om_5')), true);
    const a = received.find((x) => x.msgId === 'fs_om_5').attachments[0];
    assert.equal(a.kind, 'image');
    assert.equal(a.name, 'image.png');
    assert.deepEqual([...fs.readFileSync(a.path).subarray(0, 4)], [0x89, 0x50, 0x4e, 0x47]);
  });

  await test('附件下载失败：不拖死消息，明确告诉用户没拿到', async () => {
    const raw = eventBody('ev_badfile', {
      message_id: 'om_6',
      message_type: 'file',
      content: JSON.stringify({ file_key: 'bad_key', file_name: '坏的.docx' }),
    });
    await postCallback(raw);
    assert.equal(await waitFor(() => received.some((m) => m.msgId === 'fs_om_6')), true);
    const bad = received.find((x) => x.msgId === 'fs_om_6');
    assert.equal(bad.attachments.length, 0);
    assert.match(bad.text, /下载失败/);
  });

  await test('发文件：先上传拿 file_key，再发 file 消息', async () => {
    const f = path.join(tmp, '方案.docx');
    fs.writeFileSync(f, 'PK-DOCX');
    await fadapter.sendFile('ou_user1', { path: f, name: '方案.docx' });
    assert.equal(fsRec.files.length, 1);
    assert.match(fsRec.files[0].ctype, /multipart\/form-data/);
    assert.ok(fsRec.files[0].raw.includes('name="file_type"') && fsRec.files[0].raw.includes('doc'), 'docx 应标成 doc');
    assert.ok(fsRec.files[0].raw.includes('方案.docx'));
    const call = fsRec.messages[fsRec.messages.length - 1];
    assert.equal(call.body.msg_type, 'file');
    assert.equal(JSON.parse(call.body.content).file_key, 'file_v2_upload');
  });

  await test('发图片：走 images 接口，按图片消息发', async () => {
    const p = path.join(tmp, '图.png');
    fs.writeFileSync(p, Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 0]));
    await fadapter.sendFile('ou_user1', { path: p, name: '图.png' });
    assert.equal(fsRec.images.length, 1);
    assert.ok(fsRec.images[0].raw.includes('image_type'));
    const call = fsRec.messages[fsRec.messages.length - 1];
    assert.equal(call.body.msg_type, 'image');
    assert.equal(JSON.parse(call.body.content).image_key, 'img_v2_upload');
  });

  await test('超大文件：本地就拦住，不浪费一次上传', async () => {
    const n0 = fsRec.files.length;
    const p = path.join(tmp, 'big.bin');
    fs.writeFileSync(p, Buffer.alloc(6 * 1024 * 1024));
    await assert.rejects(
      () => fadapter.sendFile('ou_user1', { path: p, name: 'big.bin' }),
      /超过飞书上限/,
    );
    assert.equal(fsRec.files.length, n0);
  });

  await test('事件落盘：ACK 后在处理中崩溃，重启能补处理', async () => {
    await fadapter.stop();
    const spool = path.join(fhome, 'feishu', 'pending');
    fs.mkdirSync(spool, { recursive: true });
    const evt = JSON.parse(eventBody('ev_replay', {
      message_id: 'om_7', content: JSON.stringify({ text: '崩了也要补上' }),
    }));
    // 与适配器落盘的形状一致：parseCallback 的输出
    fs.writeFileSync(path.join(spool, 'ev_replay.json'), JSON.stringify({
      kind: 'event', eventId: evt.header.event_id,
      eventType: evt.header.event_type, event: evt.event, header: evt.header,
    }));
    const replay = [];
    const a2 = createFeishuAdapter({ cfg: { ...fcfg, feishu: { ...fcfg.feishu, webhookPort: 0 } }, log: silent });
    await a2.start({ onMessage: async (m) => { replay.push(m); } });
    assert.equal(await waitFor(() => replay.some((m) => m.msgId === 'fs_om_7')), true);
    assert.equal(fs.existsSync(path.join(spool, 'ev_replay.json')), false, '补完应删除');
    assert.ok(a2.status().counts.replays >= 1);
    await a2.stop();
  });

  await test('健康口状态：能看到连接、会话映射与计数', () => {
    const st = fadapter.status();
    assert.equal(st.mode, 'webhook');
    assert.equal(st.tokenOk, true);
    assert.ok(st.targets >= 2, `应有 open_id→chat 映射，实际 ${st.targets}`);
    assert.ok(st.counts.events >= 6);
    assert.ok(st.counts.files >= 2);
  });

  // ── 企业微信 ────────────────────────────────────────────────
  console.log('\n[6] 企业微信协议（假网关）');

  // 官方文档的示例 EncodingAESKey（43 字符），用它跑相当于按文档口径验算法
  const WC_AES = 'jWmYm7qr5nMoAUwZRjGtBxmz3KA1tkAj3ykkR6q2B2C';
  const WC_CORP = 'ww_test_corp';
  const WC_TOKEN = 'wtok_e2e';

  await test('加解密回环：明文与归属原样回来', () => {
    const msg = '<xml><Content><![CDATA[你好，企业微信]]></Content></xml>';
    const enc = wecomEncrypt(msg, WC_AES, { corpId: WC_CORP });
    assert.equal(Buffer.from(enc, 'base64').length % 16, 0, '密文应是 16 的倍数');
    const r = wecomDecrypt(enc, WC_AES, { corpId: WC_CORP });
    assert.equal(r.msg, msg);
    assert.equal(r.receiveId, WC_CORP);
  });

  await test('块长 32 的 PKCS#7：0/31/32/33/65 字节都能原样还原', () => {
    for (const n of [0, 1, 31, 32, 33, 64, 65]) {
      const buf = Buffer.alloc(n, 0x41);
      const padded = wecomPad(buf);
      assert.equal(padded.length % 32, 0, `${n} 字节补齐后应是 32 的倍数，实际 ${padded.length}`);
      assert.ok(padded.length > n, `${n} 字节必须补填充`);
      assert.deepEqual(wecomUnpad(padded), buf, `${n} 字节还原不一致`);
    }
  });

  await test('EncodingAESKey 配错：明确报错而不是静默用错密钥', () => {
    assert.throws(() => aesKey(WC_AES.slice(0, 42)), /43 个字符/);
    assert.throws(() => wecomDecrypt('AAAA', WC_AES), /密文太短/);
    // 用别的密钥解，必须失败（填充字节校验兜底）
    const enc = wecomEncrypt('<xml/>', WC_AES, { corpId: WC_CORP });
    const other = 'A'.repeat(43);
    assert.throws(() => wecomDecrypt(enc, other), /填充字节不合法|长度字段/);
  });

  await test('归属不符（别人家的报文）被拒', () => {
    const enc = wecomEncrypt('<xml/>', WC_AES, { corpId: 'ww_other' });
    assert.throws(() => wecomDecrypt(enc, WC_AES, { corpId: WC_CORP }), /CorpID 不匹配/);
  });

  await test('签名：四个值字典序排序后 sha1', () => {
    const sig = signMessage({ token: 'b', timestamp: '3', nonce: '2', encrypted: 'a' });
    assert.equal(sig, crypto.createHash('sha1').update('23ab').digest('hex'));
    assert.equal(wecomVerify({
      token: 'b', timestamp: '3', nonce: '2', encrypted: 'a', signature: sig,
    }), true);
    assert.equal(wecomVerify({
      token: 'b', timestamp: '3', nonce: '2', encrypted: 'a', signature: 'deadbeef',
    }), false);
  });

  await test('XML：CDATA 与普通值都能取到', () => {
    const x = '<xml><ToUserName><![CDATA[corp]]></ToUserName><AgentID>1000002</AgentID>'
      + '<MsgType><![CDATA[text]]></MsgType></xml>';
    assert.deepEqual(parseXml(x), { ToUserName: 'corp', AgentID: '1000002', MsgType: 'text' });
  });

  await test('按字节切分：中文不会超 2048 字节上限', () => {
    const text = '中'.repeat(1500); // 4500 字节
    const chunks = chunkByBytes(text, 1900);
    assert.ok(chunks.length >= 3, `应切成多条，实际 ${chunks.length}`);
    for (const c of chunks) {
      assert.ok(Buffer.byteLength(c, 'utf8') <= 1900, `单条 ${Buffer.byteLength(c, 'utf8')} 字节超限`);
    }
    assert.equal(chunks.join(''), text, '内容不能丢');
  });

  await test('消息提取：文本/语音识别/图片/事件/别的应用', () => {
    const base = {
      ToUserName: WC_CORP, FromUserName: 'zhangsan', AgentID: '1000002', MsgId: '1001',
    };
    const text = extractMessage({ ...base, MsgType: 'text', Content: ' 帮我写个通知 ' });
    assert.equal(text.skip, false);
    assert.equal(text.text, '帮我写个通知');
    assert.equal(text.msgId, 'wc_1001');
    assert.deepEqual(text.attachments, []);

    const voice = extractMessage({
      ...base, MsgType: 'voice', MediaId: 'med_v', Format: 'amr', Recognition: '明天的会推到下午',
    });
    assert.equal(voice.text, '明天的会推到下午', '有语音识别结果就用它');
    assert.equal(voice.attachments[0].kind, 'file');

    const img = extractMessage({ ...base, MsgType: 'image', MediaId: 'med_i', PicUrl: 'http://x' });
    assert.equal(img.attachments[0].kind, 'image');
    assert.equal(img.attachments[0].mediaId, 'med_i');

    assert.equal(extractMessage({ ...base, MsgType: 'event', Event: 'enter_agent' }).skip, true);
    assert.equal(extractMessage({ ...base, MsgType: 'text', Content: 'x', AgentID: '999' },
      { agentId: '1000002' }).skip, true, '别的应用的消息不归我们');
  });

  const wcRec = { tokens: 0, sends: [], uploads: [], gets: [], docBytes: null };
  const fakeWecom = await startFakeWecom(wcRec);
  const whome = path.join(tmp, 'wecom-home');
  const wcfg = {
    home: whome,
    inboxDir: path.join(tmp, 'wecom-inbox'),
    channel: 'wecom',
    wecom: {
      corpId: WC_CORP,
      corpSecret: 'test-secret',
      agentId: '1000002',
      token: WC_TOKEN,
      encodingAESKey: WC_AES,
      baseUrl: fakeWecom.base,
      webhookHost: '127.0.0.1',
      webhookPort: 0,
      webhookPath: '/wecom/callback',
      maxFileBytes: 5 * 1024 * 1024,
      maxAttachmentBytes: 5 * 1024 * 1024,
    },
  };
  const wreceived = [];
  const wadapter = createWecomAdapter({ cfg: wcfg, log: silent });
  await wadapter.start({ onMessage: async (m) => { wreceived.push(m); } });
  const wurl = new URL(wadapter.status().webhook);
  const wbase = `http://127.0.0.1:${wurl.port}${wurl.pathname}`;

  /** 造一条加密回调并 POST 过去（相当于企业微信服务器）。 */
  async function postWecom(msgFields, {
    sign = true, msgId = null, corpId = WC_CORP, agentId = '1000002',
  } = {}) {
    const fields = {
      ToUserName: corpId,
      FromUserName: 'zhangsan',
      CreateTime: String(Math.floor(Date.now() / 1000)),
      MsgType: 'text',
      AgentID: agentId,
      ...msgFields,
    };
    if (msgId) fields.MsgId = msgId;
    const inner = `<xml>${Object.entries(fields)
      .map(([k, v]) => `<${k}><![CDATA[${v}]]></${k}>`).join('')}</xml>`;
    const encrypted = wecomEncrypt(inner, WC_AES, { corpId });
    const ts = String(Date.now());
    const nonce = crypto.randomBytes(4).toString('hex');
    const sig = sign ? signMessage({
      token: WC_TOKEN, timestamp: ts, nonce, encrypted,
    }) : 'deadbeefdeadbeefdeadbeefdeadbeefdeadbeef';
    const body = `<xml><ToUserName><![CDATA[${corpId}]]></ToUserName>`
      + `<AgentID><![CDATA[${agentId}]]></AgentID>`
      + `<Encrypt><![CDATA[${encrypted}]]></Encrypt></xml>`;
    return httpPost(`${wbase}?msg_signature=${sig}&timestamp=${ts}&nonce=${nonce}`, body,
      { 'Content-Type': 'text/xml' });
  }

  await test('配置：缺一个凭据就点名（不让服务带病启动）', () => {
    const c = loadConfig([], { KB_CHANNEL_HOME: path.join(tmp, 'nohome') }, { defaultHome: tmp });
    assert.equal(c.wecom.corpId, '');
    assert.equal(c.wecom.webhookPort, 8781);
    // 环境变量优先
    const c2 = loadConfig([], {
      KB_CHANNEL_HOME: path.join(tmp, 'nohome2'), WECOM_CORP_ID: 'ww_env', WECOM_AGENT_ID: '1000003',
    }, { defaultHome: tmp });
    assert.equal(c2.wecom.corpId, 'ww_env');
    assert.equal(c2.wecom.agentId, '1000003');
  });

  await test('URL 校验：GET 返回解密后的明文 echostr', async () => {
    const echo = wecomEncrypt('echo-plain-123', WC_AES, { corpId: WC_CORP });
    const ts = String(Date.now());
    const nonce = 'n1';
    const sig = signMessage({
      token: WC_TOKEN, timestamp: ts, nonce, encrypted: echo,
    });
    const r = await httpGet(`${wbase}?msg_signature=${sig}&timestamp=${ts}&nonce=${nonce}`
      + `&echostr=${encodeURIComponent(echo)}`);
    assert.equal(r.status, 200);
    assert.equal(r.text, 'echo-plain-123', `实际返回：${r.text.slice(0, 80)}`);
  });

  await test('URL 校验签名不对：403', async () => {
    const echo = wecomEncrypt('x', WC_AES, { corpId: WC_CORP });
    const r = await httpGet(`${wbase}?msg_signature=bad&timestamp=1&nonce=1&echostr=${encodeURIComponent(echo)}`);
    assert.equal(r.status, 403);
  });

  await test('加密文本事件：解密后投递成通道消息', async () => {
    const r = await postWecom({ Content: '帮我写个会议通知' }, { msgId: '2001' });
    assert.equal(r.status, 200);
    assert.equal(await waitFor(() => wreceived.length === 1), true, '适配器应在 4 秒内投递');
    const m = wreceived[0];
    assert.equal(m.userId, 'zhangsan');
    assert.equal(m.text, '帮我写个会议通知');
    assert.equal(m.msgId, 'wc_2001');
    assert.deepEqual(m.attachments, []);
  });

  await test('签名不对：403，且不投递', async () => {
    const before = wreceived.length;
    const r = await postWecom({ Content: '这条应该被拒' }, { msgId: '2002', sign: false });
    assert.equal(r.status, 403);
    await new Promise((rr) => setTimeout(rr, 300));
    assert.equal(wreceived.length, before, '被拒的报文不能进管道');
  });

  await test('事件消息（进入应用）不投递也不报错', async () => {
    const before = wreceived.length;
    const r = await postWecom({ MsgType: 'event', Event: 'enter_agent' }, { msgId: '2003' });
    assert.equal(r.status, 200);
    await new Promise((rr) => setTimeout(rr, 300));
    assert.equal(wreceived.length, before);
    assert.ok(wadapter.status().counts.skipped >= 1);
  });

  await test('同一 MsgId 重投只处理一次', async () => {
    const before = wreceived.length;
    await postWecom({ Content: '重投测试' }, { msgId: '2004' });
    await waitFor(() => wreceived.length === before + 1);
    await postWecom({ Content: '重投测试' }, { msgId: '2004' });
    await new Promise((rr) => setTimeout(rr, 500));
    assert.equal(wreceived.length, before + 1, '第二次重投应被本地去重');
    assert.ok(wadapter.status().counts.duplicates >= 1);
  });

  await test('入站图片：media/get 下载落盘并按魔数改名', async () => {
    const before = wreceived.length;
    await postWecom({ MsgType: 'image', MediaId: 'media_png', PicUrl: 'http://x' }, { msgId: '2005' });
    assert.equal(await waitFor(() => wreceived.length === before + 1), true);
    const att = wreceived[before].attachments[0];
    assert.equal(att.kind, 'image');
    assert.ok(att.name.endsWith('.png'), `应按魔数识别成 png，实际 ${att.name}`);
    assert.ok(fs.existsSync(att.path), '文件应已落盘');
    assert.ok(att.path.includes('wecom-inbox'), `应收在收件目录：${att.path}`);
  });

  await test('入站附件下载失败：不拖死消息，明确告诉用户没拿到', async () => {
    const before = wreceived.length;
    await postWecom({ MsgType: 'image', MediaId: 'bad_media' }, { msgId: '2006' });
    assert.equal(await waitFor(() => wreceived.length === before + 1), true);
    const m = wreceived[before];
    assert.equal(m.text.includes('下载失败'), true, `实际文本：${m.text}`);
    assert.deepEqual(m.attachments, []);
  });

  await test('发文本：按字节切分，touser 正确，令牌带在 URL 上', async () => {
    wcRec.sends.length = 0;
    await wadapter.sendText('zhangsan', '中'.repeat(1500)); // 4500 字节，必须切成多条
    assert.ok(wcRec.sends.length >= 3, `应切成多条，实际 ${wcRec.sends.length}`);
    for (const s of wcRec.sends) {
      assert.equal(s.body.touser, 'zhangsan');
      assert.equal(s.body.msgtype, 'text');
      assert.equal(String(s.body.agentid), '1000002');
      assert.ok(Buffer.byteLength(s.body.text.content, 'utf8') <= 2048, '单条不能超企业微信 2048 字节');
      assert.equal(s.token, 'wc-token', '应带 access_token');
    }
    assert.equal(wcRec.tokens, 1, '令牌应缓存复用');
  });

  await test('发文件：先 media/upload 换 media_id，再发 file 消息', async () => {
    wcRec.sends.length = 0;
    wcRec.uploads.length = 0;
    const p = path.join(tmp, '报告.docx');
    fs.writeFileSync(p, 'DOCX-CONTENT');
    await wadapter.sendFile('zhangsan', { path: p, name: '报告.docx' });
    assert.equal(wcRec.uploads.length, 1);
    assert.equal(wcRec.uploads[0].type, 'file');
    assert.ok(wcRec.uploads[0].ctype.includes('multipart/form-data'), '应是 multipart 上传');
    assert.equal(wcRec.sends.length, 1);
    assert.equal(wcRec.sends[0].body.msgtype, 'file');
    assert.equal(wcRec.sends[0].body.file.media_id, 'media_file_up');
  });

  await test('发图片：走 image 消息（手机上能直接看）', async () => {
    wcRec.sends.length = 0;
    wcRec.uploads.length = 0;
    const p = path.join(tmp, '图.png');
    fs.writeFileSync(p, Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]));
    await wadapter.sendFile('zhangsan', { path: p, name: '图.png' });
    assert.equal(wcRec.uploads[0].type, 'image');
    assert.equal(wcRec.sends[0].body.msgtype, 'image');
    assert.equal(wcRec.sends[0].body.image.media_id, 'media_image_up');
  });

  await test('超限文件：本地就拦住，不浪费一次上传', async () => {
    wcRec.uploads.length = 0;
    const p = path.join(tmp, 'big.bin');
    fs.writeFileSync(p, Buffer.alloc(6 * 1024 * 1024));
    let err = null;
    try { await wadapter.sendFile('zhangsan', { path: p, name: 'big.bin' }); } catch (e) { err = e; }
    assert.ok(err && err.fatal, '应报致命错误');
    assert.ok(err.message.includes('超过企业微信上限'), err.message);
    assert.equal(wcRec.uploads.length, 0, '不该上传');
  });

  await test('消息落盘：ACK 后在处理中崩溃，重启能补处理', async () => {
    const spool = path.join(whome, 'wecom/pending');
    fs.mkdirSync(spool, { recursive: true });
    fs.writeFileSync(path.join(spool, '7777.json'), JSON.stringify({
      msgId: '7777',
      fields: {
        ToUserName: WC_CORP, FromUserName: 'zhangsan', MsgType: 'text', Content: '崩溃前收到的', AgentID: '1000002', MsgId: '7777',
      },
    }));
    const again = [];
    const a2 = createWecomAdapter({
      cfg: { ...wcfg, wecom: { ...wcfg.wecom, webhookPort: 0 } }, log: silent,
    });
    await a2.start({ onMessage: async (m) => { again.push(m); } });
    assert.equal(await waitFor(() => again.length === 1, 5000), true, '应补处理落盘的消息');
    assert.equal(again[0].text, '崩溃前收到的');
    assert.equal(fs.existsSync(path.join(spool, '7777.json')), false, '补完应删除');
    await a2.stop();
  });

  await test('健康口状态：能看到应用、令牌与计数', () => {
    const st = wadapter.status();
    assert.equal(st.tokenOk, true);
    assert.equal(st.agentId, '1000002');
    assert.ok(String(st.corpId).includes('***'), 'corpId 应打码');
    assert.ok(st.counts.delivered >= 3, `delivered=${st.counts.delivered}`);
    assert.ok(st.counts.files >= 1);
  });

  await wadapter.stop();
  await new Promise((r) => fakeWecom.server.close(r));

  await new Promise((r) => fakeFeishu.server.close(r));

  console.log(`\n结果：${pass} 通过，${fail} 失败`);
  try { fs.rmSync(tmp, { recursive: true, force: true }); } catch { /* ignore */ }
  process.exit(fail ? 1 : 0);
}

/**
 * 假客户端：模拟服务端的投递、增量事件、断线与重启。
 * 只实现 Pipeline 用到的四个方法，行为按真实接口对齐。
 */
function makeFakeClient() {
  const st = {
    queue: [], reply: '', since: 0, failAfter: null, calls: 0,
    inboundCalls: 0, runsExecuted: 0, acked: [], pendingRuns: [], seenMsgs: new Set(),
  };

  return {
    get inboundCalls() { return st.inboundCalls; },
    get runsExecuted() { return st.runsExecuted; },
    get acked() { return st.acked; },
    set pendingRuns(v) { st.pendingRuns = v; },
    get pendingRuns() { return st.pendingRuns; },
    reset(events, reply, { failAfter = null } = {}) {
      st.queue = events.slice();
      st.reply = reply;
      st.since = 0;
      st.calls = 0;
      st.failAfter = failAfter;
    },
    async inbound({ msgId }) {
      st.inboundCalls += 1;
      if (msgId && st.seenMsgs.has(msgId)) {
        return { ok: true, dedup: true, run_id: 'run_dup', session_id: 's0' };
      }
      if (msgId) st.seenMsgs.add(msgId);
      st.runsExecuted += 1;
      st.calls = 0;
      return { ok: true, run_id: 'run_1', session_id: 's0' };
    },
    async events(runId, { since }) {
      st.calls += 1;
      if (st.failAfter != null && st.calls > st.failAfter) {
        st.failAfter = null; // 只断一次
        const e = new Error('连接被重置');
        e.code = 'network';
        throw e;
      }
      if (st.queue.length === 0) {
        return { events: [], cursor: st.since, done: true, status: 'completed', reply: st.reply, has_events: true, session_id: 's0' };
      }
      const ev = st.queue.shift();
      st.since = Math.max(st.since, since) + 1;
      return { events: [ev], cursor: st.since, done: false, status: 'running', reply: '', has_events: true };
    },
    async ack(runId, cursor) { st.acked.push({ runId, cursor }); return { ok: true }; },
    async pending() { return { ok: true, runs: st.pendingRuns }; },
    async health() { return { ok: true }; },
  };
}


/** 真发一个 HTTP POST，用来看回调返回码。 */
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
        resolve({ status: res.statusCode, json, text });
      });
    });
    req.on('error', reject);
    req.end(raw);
  });
}

/** 真发一个 HTTP GET（企业微信 URL 校验是 GET，返回纯文本不是 JSON）。 */
function httpGet(url, headers = {}) {
  return new Promise((resolve, reject) => {
    const u = new URL(url);
    const req = http.request({
      hostname: u.hostname, port: u.port, path: u.pathname + u.search, method: 'GET', headers,
    }, (res) => {
      const chunks = [];
      res.on('data', (c) => chunks.push(c));
      res.on('end', () => resolve({ status: res.statusCode, text: Buffer.concat(chunks).toString('utf8') }));
    });
    req.on('error', reject);
    req.end();
  });
}

/**
 * 假企业微信网关：实现本适配器用到的 4 个接口（gettoken / message/send /
 * media/upload / media/get）。断言「发出去的报文长什么样」，真机上做不到。
 */
function startFakeWecom(rec) {
  const server = http.createServer((req, res) => {
    const chunks = [];
    req.on('data', (c) => chunks.push(c));
    req.on('end', () => {
      const raw = Buffer.concat(chunks);
      const u = new URL(req.url, 'http://x');
      const json = (code, obj) => {
        res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(JSON.stringify(obj));
      };
      const token = u.searchParams.get('access_token');

      if (u.pathname === '/cgi-bin/gettoken') {
        rec.tokens += 1;
        return json(200, { errcode: 0, errmsg: 'ok', access_token: 'wc-token', expires_in: 7200 });
      }
      if (u.pathname === '/cgi-bin/message/send' && req.method === 'POST') {
        rec.sends.push({ token, body: JSON.parse(raw.toString('utf8') || '{}') });
        return json(200, {
          errcode: 0, errmsg: 'ok', invaliduser: '', msgid: `msg_${rec.sends.length}`,
        });
      }
      if (u.pathname === '/cgi-bin/media/upload' && req.method === 'POST') {
        rec.uploads.push({
          type: u.searchParams.get('type'), token,
          ctype: req.headers['content-type'] || '', size: raw.length,
        });
        return json(200, { errcode: 0, errmsg: 'ok', media_id: `media_${u.searchParams.get('type')}_up` });
      }
      if (u.pathname === '/cgi-bin/media/get') {
        const id = u.searchParams.get('media_id') || '';
        rec.gets.push(id);
        if (id.startsWith('bad_')) return json(400, { errcode: 40007, errmsg: 'invalid media_id' });
        const buf = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 0]);
        res.writeHead(200, {
          'Content-Type': 'application/octet-stream',
          'Content-Disposition': `attachment; filename="${encodeURIComponent('测试公文.docx')}"`,
          'Content-Length': buf.length,
        });
        return res.end(buf);
      }
      return json(404, { errcode: 404, errmsg: `not found: ${u.pathname}` });
    });
  });
  return new Promise((resolve) => {
    server.listen(0, '127.0.0.1', () => {
      resolve({ server, base: `http://127.0.0.1:${server.address().port}` });
    });
  });
}

/**
 * 假飞书开放平台：实现本适配器用到的 5 个接口。
 * 断言「发出去的报文长什么样」，真机上做不到这一点。
 */
async function startFakeFeishu(rec) {
  const server = http.createServer((req, res) => {
    const chunks = [];
    req.on('data', (c) => chunks.push(c));
    req.on('end', () => {
      const raw = Buffer.concat(chunks);
      const text = raw.toString('utf8');
      const u = new URL(req.url, 'http://x');
      const json = (code, obj) => {
        res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(JSON.stringify(obj));
      };

      if (u.pathname === '/open-apis/auth/v3/tenant_access_token/internal') {
        rec.tokens += 1;
        return json(200, { code: 0, msg: 'ok', tenant_access_token: 't-test', expire: 7200 });
      }
      if (u.pathname === '/open-apis/im/v1/messages' && req.method === 'POST') {
        rec.messages.push({
          receiveIdType: u.searchParams.get('receive_id_type'),
          body: JSON.parse(text || '{}'),
          auth: req.headers.authorization || '',
        });
        return json(200, { code: 0, msg: 'ok', data: { message_id: `om_sent_${rec.messages.length}` } });
      }
      if (u.pathname === '/open-apis/im/v1/files') {
        rec.files.push({ ctype: req.headers['content-type'] || '', raw: text });
        return json(200, { code: 0, msg: 'ok', data: { file_key: 'file_v2_upload' } });
      }
      if (u.pathname === '/open-apis/im/v1/images') {
        rec.images.push({ ctype: req.headers['content-type'] || '', raw: text });
        return json(200, { code: 0, msg: 'ok', data: { image_key: 'img_v2_upload' } });
      }
      const mRes = u.pathname.match(/^\/open-apis\/im\/v1\/messages\/([^/]+)\/resources\/([^/]+)$/);
      if (mRes) {
        const key = decodeURIComponent(mRes[2]);
        if (key.startsWith('bad_')) return json(404, { code: 234, msg: 'resource not found' });
        const buf = u.searchParams.get('type') === 'image'
          ? Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 0])
          : Buffer.from('DOCX-CONTENT');
        res.writeHead(200, { 'Content-Type': 'application/octet-stream', 'Content-Length': buf.length });
        return res.end(buf);
      }
      return json(404, { code: 404, msg: `not found: ${u.pathname}` });
    });
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  return { server, base: `http://127.0.0.1:${server.address().port}` };
}

main().catch((e) => {
  console.error('测试自身崩了:', e);
  process.exit(1);
});
