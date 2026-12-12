#!/usr/bin/env node
// channels/node/src/index.mjs — 通道服务独立进程入口。
//
// 与 DSH 插件不同，这里没有 Cordis 上下文、没有 ctx.get()，
// 只有「适配器 ↔ 知识中枢」两件事：
//
//   node src/index.mjs --adapter console --channel console
//   node src/index.mjs --adapter wechat  --channel wechat   （T3.2 起）
//
// 退出方式：SIGTERM / SIGINT 会先把发件箱落盘再退出，不丢已生成的结果。

import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { loadConfig, ensureDirs } from './config.mjs';
import { createLogger } from './log.mjs';
import { KbClient } from './kbclient.mjs';
import { State } from './state.mjs';
import { Outbox } from './queue.mjs';
import { Pipeline } from './pipeline.mjs';
import { startHealth } from './health.mjs';
import { createConsoleAdapter } from './adapters/console.mjs';
import { createWechatAdapter } from './adapters/wechat.mjs';
import { createFeishuAdapter } from './adapters/feishu.mjs';
import { createWecomAdapter } from './adapters/wecom.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '../../..'); // channels/node/src → rag-stack

const ADAPTERS = {
  console: (cfg, log) => createConsoleAdapter({
    log, userId: cfg.userId, once: cfg.once,
  }),
  wechat: (cfg, log) => createWechatAdapter({ cfg, log }),
  feishu: (cfg, log) => createFeishuAdapter({ cfg, log }),
  wecom: (cfg, log) => createWecomAdapter({ cfg, log }),
};

async function main() {
  const cfg = loadConfig(process.argv.slice(2), process.env, {
    // 默认把状态放仓库 data/agent/channel，和 Python 侧数据挨着，便于一起备份
    defaultHome: path.join(REPO_ROOT, 'data/agent/channel'),
  });
  cfg.repoRoot = REPO_ROOT;
  // 与 Python 的 AGENT_IM_INBOX 保持一致：data/agent/im_inbox
  if (!cfg.inboxDir) cfg.inboxDir = path.join(REPO_ROOT, 'data/agent/im_inbox');
  ensureDirs(cfg);

  const log = createLogger({ name: 'channel', file: cfg.logFile, level: cfg.logLevel });
  if (cfg.feishu?.fileError) log.warn(cfg.feishu.fileError);
  if (cfg.wecom?.fileError) log.warn(cfg.wecom.fileError);
  log.info('通道服务启动', {
    base: cfg.base, channel: cfg.channel, adapter: cfg.adapter, home: cfg.home,
  });

  const factory = ADAPTERS[cfg.adapter];
  if (!factory) {
    log.error(`未知适配器 '${cfg.adapter}'，可选：${Object.keys(ADAPTERS).join(', ')}`);
    process.exit(2);
  }

  const state = new State(cfg.stateFile, log);
  const outbox = new Outbox(cfg.outboxFile, log);
  const inbox = new Outbox(cfg.inboxFile, log);
  const client = new KbClient({ base: cfg.base, channel: cfg.channel, logger: log });
  const adapter = factory(cfg, log);
  const pipeline = new Pipeline({ client, outbox, inbox, state, adapter, logger: log, cfg });

  // 先看看活的是不是同一个知识中枢
  try {
    const h = await client.health();
    log.info(`知识中枢在线：会话 ${h.live_runs ?? '?'} 个在跑，可用渠道 ${(h.channels || []).join('/')}`);
  } catch (e) {
    log.warn(`暂时连不上知识中枢（会持续重试）: ${e.message}`);
  }
  // 把「哪些目录的文件能发给用户」先问一次：交付目录由知识中枢决定
  // （换机器可能是 /mnt/... 或 <repo>/exports），通道不该自己猜。
  try {
    const dirs = await pipeline._allowedDirs();
    log.info(`允许回传的目录：${dirs.join('、')}`);
  } catch (e) {
    log.warn(`取交付目录失败（用兜底）: ${e.message}`);
  }

  const health = cfg.healthPort > 0 ? await startHealth({
    host: cfg.healthHost, port: cfg.healthPort,
    getStatus: () => ({
      ok: true, ...pipeline.status(), base: cfg.base,
      adapterDetail: adapter.status ? adapter.status() : null,
    }),
    log,
  }) : { close: async () => {} };

  // 1) 补发：入口队列（知识中枢当时的宕机期间收下的消息）先投
  try { await pipeline.drainInbox(); } catch { /* 已在内部记日志 */ }

  // 入口队列 + 发件箱的定时重投（20 秒一次，空队列时几乎零开销）
  const drainTimer = setInterval(() => {
    pipeline.drainInbox().catch(() => {});
    pipeline.flushOutbox().catch(() => {});
  }, 20000);
  drainTimer.unref?.();

  // 2) 开收：先把适配器起来（凭据错了要在这里就炸，别等到发件箱里那几条
  //    全都拿空令牌去打平台接口才报错——那既浪费调用，日志也难读）
  await adapter.start({
    onMessage: (msg) => pipeline.handle({ channel: cfg.channel, ...msg }),
  });

  // 3) 补发：上次没发完的先补（此时适配器可用）
  await pipeline.recover();
  await pipeline.flushOutbox();

  // --once 自测模式：跑完一条就退出（等发件箱清空）
  if (cfg.once) {
    const deadline = Date.now() + 10 * 60 * 1000;
    while (outbox.size() > 0 && Date.now() < deadline) {
      await new Promise((r) => setTimeout(r, 500));
    }
    await pipeline.flushOutbox();
    log.info(`自测结束，发件箱剩余 ${outbox.size()} 条`);
    state.close();
    log.close();
    await health.close();
    process.exit(outbox.size() > 0 ? 1 : 0);
  }

  let stopping = false;
  const shutdown = async (sig) => {
    if (stopping) return;
    stopping = true;
    log.info(`收到 ${sig}，收尾中（发件箱 ${outbox.size()} 条）`);
    try { await adapter.stop(); } catch { /* ignore */ }
    try { await pipeline.flushOutbox(); } catch { /* ignore */ }
    state.close();
    try { await health.close(); } catch { /* ignore */ }
    log.close();
    process.exit(0);
  };
  process.on('SIGTERM', () => shutdown('SIGTERM'));
  process.on('SIGINT', () => shutdown('SIGINT'));
  process.on('unhandledRejection', (e) => log.error(`未处理的 Promise 拒绝: ${e?.message || e}`));
  process.on('uncaughtException', (e) => {
    log.error(`未捕获异常: ${e?.stack || e}`);
    // 不退出：通道挂掉比单个任务失败严重得多
  });
}

main().catch((e) => {
  process.stderr.write(`启动失败: ${e?.stack || e}\n`);
  process.exit(1);
});
