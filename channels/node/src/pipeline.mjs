// channels/node/src/pipeline.mjs — 一条 IM 消息的完整处理链路。
//
//   onMessage
//     → 按用户串行化（同一个人的消息不能并发跑，会把会话历史写乱）
//     → POST /api/im/inbound 拿 run_id（毫秒级返回，不等结果）
//     → 长轮询 /api/im/events 增量拉事件（since 游标持久化，断线续拉）
//     → 过程中发少量「还在处理」提示；结束时把正文切段 + 文件入发件箱
//     → 发成功才 ack，进程崩了重启能补发
//
// 这套顺序是 T3.6（拔网线 5 分钟消息不丢不重）的基础，所以每一步都要能重入。

import path from 'node:path';
import fs from 'node:fs';

import {
  buildDeliveries, latestProgress, progressLabel, isAllowedFile,
} from './format.mjs';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export class Pipeline {
  constructor({ client, outbox, inbox, state, adapter, logger, cfg }) {
    this.client = client;
    this.outbox = outbox;
    // 入口队列：知识中枢宕机时用户说的话先存这里，恢复后自动补投（T3.6）
    this.inbox = inbox || null;
    this._outageNotified = false;
    this._draining = null;
    this.state = state;
    this.adapter = adapter;
    this.log = logger;
    this.cfg = cfg;
    this._chains = new Map();
    this._active = 0;
    this._lastError = '';
    // 允许发出去的目录。以前默认 <repo>/exports，换个机器/换了交付目录就跟
    // Python 侧对不上（用户明明生成了文件，通道说「路径不在允许范围」）。
    // 现在：显式配了就用配置，没配就问知识中枢（/api/im/health 的 output_dirs），
    // 问不到才退回 <repo>/exports；缓存 60 秒，别每条消息都打一次。
    this.allowedDirs = (cfg.exportDirs && cfg.exportDirs.length) ? cfg.exportDirs : null;
    this._dirs = null;
    this._dirsAt = 0;
  }

  async _allowedDirs() {
    if (this.allowedDirs && this.allowedDirs.length) return this.allowedDirs;
    if (this._dirs && Date.now() - this._dirsAt < 60000) return this._dirs;
    let dirs = [];
    try {
      const h = await this.client.health();
      dirs = (Array.isArray(h.output_dirs) ? h.output_dirs : []).filter(Boolean);
    } catch (e) {
      this.log.warn(`取交付目录失败（用兜底目录）: ${e.message}`);
    }
    if (!dirs.length) dirs = [path.resolve(this.cfg.repoRoot || '.', 'exports')];
    this._dirs = dirs;
    this._dirsAt = Date.now();
    return dirs;
  }

  status() {
    return {
      adapter: this.adapter?.name || 'none',
      channel: this.cfg.channel,
      active: this._active,
      queued: this.outbox.size(),
      inbox: this.inbox ? this.inbox.size() : 0,
      lastError: this._lastError,
      cursors: Object.keys(this.state.data.cursors || {}).length,
      exportDirs: this.allowedDirs || this._dirs || [],
      stats: this.state.data.stats,
    };
  }

  /** 入口：按用户串行处理。 */
  handle(msg) {
    const key = `${msg.channel || this.cfg.channel}:${msg.userId || 'unknown'}`;
    const prev = this._chains.get(key) || Promise.resolve();
    const next = prev.catch(() => {}).then(() => this._process(msg))
      .catch((e) => {
        this._lastError = e?.message || String(e);
        this.log.error(`处理消息失败: ${this._lastError}`);
        this._safeSend(msg.userId, `⚠️ 出了点问题：${trim(e?.message || e, 200)}`).catch(() => {});
      })
      .finally(() => {
        if (this._chains.get(key) === next) this._chains.delete(key);
      });
    this._chains.set(key, next);
    return next;
  }

  async _process(msg) {
    const userId = msg.userId || 'unknown';
    const text = String(msg.text || '').trim();
    const attachments = Array.isArray(msg.attachments) ? msg.attachments : [];
    if (!text && !attachments.length) return;
    if (attachments.length) this.log.info(`收到 ${attachments.length} 个附件: ${attachments.map((a) => a.name).join('、')}`);

    this._active += 1;
    this.state.bump('messages');
    const t0 = Date.now();
    try {
      let res;
      try {
        res = await this.client.inbound({
          userId,
          text,
          attachments: attachments.length ? attachments : null,
          msgId: msg.msgId || null,
        });
      } catch (e) {
        // 知识中枢连不上：消息落盘，等它恢复再投，绝不静默丢掉
        if (this.inbox) {
          this.inbox.push({
            channel: this.cfg.channel,
            to: userId,
            text,
            attachments: attachments.length ? attachments : null,
            msgId: msg.msgId || null,
            attempts: 0,
          });
          this._lastError = e.message;
          this.log.warn(`知识中枢不可用，消息已存入口队列（${this.inbox.size()} 条待投）: ${e.message}`);
          if (!this._outageNotified) {
            this._outageNotified = true;
            await this._safeSend(userId, '📥 后台服务暂时连不上，这句我先记下了，恢复后接着办。');
          }
          return;
        }
        throw e;
      }
      this._outageNotified = false;
      if (!res.ok) {
        await this._safeSend(userId, `⚠️ ${res.error || '投递失败'}`);
        this.state.bump('errors');
        return;
      }
      if (res.dedup) {
        this.log.info(`重复消息已忽略 msg=${msg.msgId} run=${res.run_id}`);
        return;
      }
      this.log.info(`run 已创建 ${res.run_id} (session=${res.session_id}) 耗时 ${Date.now() - t0}ms`);

      // 命令类消息（/help 之类）服务端会直接给终态
      if (res.command) {
        await this._pollRun(res.run_id, { userId, since: 0 });
        return;
      }
      await this._pollRun(res.run_id, { userId, since: 0 });
    } finally {
      this._active -= 1;
    }
  }

  /**
   * 拉事件直到 run 结束，然后把结果投递出去。
   * since 允许从中间续上（通道重启 / 网络断开后用）。
   */
  async _pollRun(runId, { userId, since = 0 } = {}) {
    const cursorKey = `run:${runId}`;
    const saved = this.state.getCursor(cursorKey);
    let from = saved?.since != null ? Math.max(saved.since, since) : since;
    const startedAt = Date.now();
    const maxRunMs = 45 * 60 * 1000;

    let notices = 0;
    let lastNoticeAt = 0;
    let lastProgress = '';
    let collected = [];
    let fails = 0;
    let donePayload = null;

    while (true) {
      if (Date.now() - startedAt > maxRunMs) {
        await this._safeSend(userId, '⏱ 这单跑太久了，我先停在这里。已经做出来的东西在发件箱里，需要的话说一声我接着做。');
        this.state.bump('errors');
        return;
      }

      let d = null;
      try {
        d = await this.client.events(runId, { since: from, timeout: this.cfg.pollTimeout });
        fails = 0;
      } catch (e) {
        if (e.status === 404) {
          this.log.warn(`run ${runId} 服务端已无记录（可能重启过）`);
          this.state.dropCursor(cursorKey);
          return;
        }
        fails += 1;
        const wait = Math.min(20000, 500 * 2 ** Math.min(fails, 5));
        this.log.warn(`拉事件失败（第 ${fails} 次），${wait}ms 后重试: ${e.message}`);
        this._lastError = e.message;
        await sleep(wait);
        continue; // 同一个 since 重试，服务端事件还在
      }

      if (Array.isArray(d.events) && d.events.length) {
        collected = collected.concat(d.events);
        from = d.cursor;
        this.state.setCursor(cursorKey, { since: from, runId, at: Date.now() });
        const p = latestProgress(d.events);
        if (p) lastProgress = p;
      }

      if (d.done) { donePayload = d; break; }

      // 过程中的进度提示：有进展才发，且限制频率与条数
      const now = Date.now();
      if (notices < this.cfg.maxProgressNotices && now - lastNoticeAt >= this.cfg.progressMinGapMs) {
        const label = progressLabel(collected);
        const detail = lastProgress ? trim(lastProgress, 60) : '';
        const msg = detail ? `⏳ ${label}…（${detail}）` : `⏳ ${label}…`;
        // 没有任何具体进展时别发「在处理…」这种空话，纯噪音
        if (label !== '在处理' || detail) {
          await this._safeSend(userId, msg);
          notices += 1;
          lastNoticeAt = now;
        }
      }
    }

    // run 结束：组装正文 + 文件
    const reply = donePayload?.reply || '';
    const status = donePayload?.status || 'completed';

    const parts = buildDeliveries({
      reply, events: collected, maxTextLen: this.cfg.maxTextLen,
    });
    if (!reply.trim() && !parts.some((p) => p.kind === 'file')) {
      // 内容为空（比如进程重启后事件已丢）：ack 掉，别让它一直在待补发里打转
      this.log.warn(`run ${runId} 没有可发送的内容，直接 ack`);
      try { await this.client.ack(runId, donePayload?.cursor ?? from); } catch { /* ignore */ }
      this.state.dropCursor(cursorKey);
      return;
    }

    const accepted = [];
    for (const p of parts) {
      if (p.kind === 'file') {
        if (!isAllowedFile(p.path, await this._allowedDirs()) || !fs.existsSync(p.path)) {
          this.log.warn(`跳过不允许或已消失的文件: ${p.path}`);
          accepted.push({ kind: 'text', text: `📎 ${p.name}（文件路径不在允许范围，没发出来）` });
          continue;
        }
      }
      accepted.push(p);
    }

    await this._deliver(userId, {
      runId, parts: accepted, status, sessionId: donePayload?.session_id || '',
    });

    // 只有全部发成功才推进 ack
    const left = this.outbox.list().filter((it) => it.runId === runId).length;
    if (left === 0) {
      try {
        await this.client.ack(runId, donePayload?.cursor ?? from);
      } catch (e) {
        this.log.warn(`ack 失败（无妨，重启后会补发）: ${e.message}`);
      }
      this.state.dropCursor(cursorKey);
    } else {
      this.log.warn(`run ${runId} 还有 ${left} 条没发出去，留在发件箱`);
    }

    const elapsed = Date.now() - startedAt;
    this.log.info(`run ${runId} 完成 status=${status} 用时 ${(elapsed / 1000).toFixed(1)}s 段数=${accepted.length}`);
  }

  /** 入发件箱 → 立即尝试投递。 */
  async _deliver(userId, { runId, parts, status, sessionId }) {
    if (!parts.length) return;
    const records = parts.map((p, i) => ({
      channel: this.cfg.channel,
      runId,
      sessionId,
      to: String(userId),
      kind: p.kind,
      text: p.kind === 'text' ? p.text : null,
      path: p.kind === 'file' ? p.path : null,
      name: p.kind === 'file' ? p.name : null,
      part: i + 1,
      total: parts.length,
      status,
    }));
    this.outbox.pushMany(records);
    await this.flushOutbox();
  }

  /** 把发件箱里能发的都发掉（启动时补发也走这里）。 */
  async flushOutbox() {
    await this.outbox.flush(async (item) => {
      await this._sendItem(item);
    }, { stopOnError: true });
  }

  async _sendItem(item) {
    const to = item.to;
    if (item.kind === 'file') {
      if (!isAllowedFile(item.path, await this._allowedDirs())) {
        throw new Error(`文件路径不允许: ${item.path}`);
      }
      if (!fs.existsSync(item.path)) throw new Error(`文件不存在: ${item.path}`);
      await this.adapter.sendFile(to, { path: item.path, name: item.name, runId: item.runId });
      this.log.info(`已发送文件 ${item.name} → ${to}`);
    } else {
      await this.adapter.sendText(to, item.text, {
        runId: item.runId, runLast: item.part === item.total,
      });
      this.log.info(`已发送文本 ${String(item.text || '').length} 字 → ${to}`);
    }
    this.state.bump('replies');
    this.state.save();
  }

  async _safeSend(userId, text) {
    try {
      await this.adapter.sendText(String(userId), text, {});
    } catch (e) {
      this.log.warn(`提示发送失败: ${e.message}`);
    }
  }

  /**
   * 把入口队列里的消息补投出去。
   * 同一个 msgId 重复投递会被 Python 侧去重，所以这里可以放心重试。
   */
  async drainInbox() {
    if (!this.inbox || this.inbox.size() === 0) return 0;
    if (this._draining) return this._draining;
    this._draining = (async () => {
      let n = 0;
      try {
        n = await this.inbox.flush(async (item) => {
          const res = await this.client.inbound({
            userId: item.to,
            text: item.text,
            attachments: item.attachments,
            msgId: item.msgId,
          });
          if (!res.ok) throw new Error(res.error || '投递被拒');
          this.log.info(`入口队列补投成功 → ${item.to} run=${res.run_id}`);
          // 补投成功后立刻把这一轮跑完并投递结果
          await this._pollRun(res.run_id, { userId: item.to });
          this._outageNotified = false;
        }, { stopOnError: true });
      } catch (e) {
        this.log.warn(`入口队列补投失败: ${e.message}`);
      } finally {
        this._draining = null;
      }
      if (n) this.log.info(`入口队列补投 ${n} 条，剩余 ${this.inbox.size()}`);
      return n;
    })();
    return this._draining;
  }

  /**
   * 启动补发：服务端有「没投递完」的 run。
   * - 事件还在内存里 → 接着长轮询，拿到完整结果再发
   * - 服务端重启过事件没了但已有回复全文 → 整段补发一次
   */
  async recover() {
    let res = null;
    try {
      res = await this.client.pending({ limit: 20 });
    } catch (e) {
      this.log.warn(`查待补发失败: ${e.message}`);
      return 0;
    }
    const runs = (res && res.runs) || [];
    if (!runs.length) return 0;
    this.log.info(`发现 ${runs.length} 个未投递完的 run，开始补发`);
    let n = 0;
    for (const r of runs) {
      try {
        if (r.has_events) {
          await this._pollRun(r.run_id, { userId: r.user_id, since: r.delivered || 0 });
        } else {
          const reply = r.reply || '';
          if (!reply.trim()) { this.log.warn(`run ${r.run_id} 无内容可补发`); continue; }
          const parts = buildDeliveries({ reply, events: [], maxTextLen: this.cfg.maxTextLen });
          await this._deliver(r.user_id, {
            runId: r.run_id, parts, status: r.status, sessionId: r.session_id,
          });
          await this.client.ack(r.run_id, r.n_events || 0);
        }
        n += 1;
      } catch (e) {
        this.log.warn(`补发 run ${r.run_id} 失败: ${e.message}`);
      }
    }
    return n;
  }
}

function trim(s, n) {
  const t = String(s || '').replace(/\s+/g, ' ').trim();
  return t.length > n ? t.slice(0, n) + '…' : t;
}
