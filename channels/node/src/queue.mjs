// channels/node/src/queue.mjs — 持久化发件箱。
//
// 为什么需要发件箱而不是「拿到就发」：
//   微信发消息可能因为网络抖动失败，此时结果已经生成好了，绝不能丢。
//   先把要发的东西写进磁盘，发成功一条删一条，进程崩了重启还能补发。
//
// 文件格式：一行一个 JSON（JSONL），追加写。删条目时整体重写并原子替换。
// 单条记录：
//   { id, channel, runId, to, kind:"text"|"file", text?, path?, name?, part, total, createdAt, attempts }

import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';

export class Outbox {
  constructor(file, log = null) {
    this.file = file;
    this.log = log;
    this.items = [];
    this.load();
  }

  load() {
    try {
      const raw = fs.readFileSync(this.file, 'utf8');
      this.items = raw.split('\n').filter(Boolean).map((line) => {
        try { return JSON.parse(line); } catch { return null; }
      }).filter(Boolean);
      if (this.items.length) this.log?.info(`发件箱有 ${this.items.length} 条待补发`);
    } catch (e) {
      if (e.code !== 'ENOENT') this.log?.warn(`发件箱读不了: ${e.message}`);
      this.items = [];
    }
    return this;
  }

  size() { return this.items.length; }

  list() { return this.items.slice(); }

  /**
   * 批量入箱。整批先落盘再发，避免「发了一半进程挂了，剩下的没记录」。
   * @returns {Array} 入箱后的记录
   */
  pushMany(records) {
    if (!records.length) return [];
    const staged = records.map((r, i) => ({
      id: r.id || `m_${Date.now().toString(36)}_${crypto.randomBytes(3).toString('hex')}_${i}`,
      attempts: 0,
      createdAt: Date.now(),
      ...r,
    }));
    this.items.push(...staged);
    this._append(staged);
    return staged;
  }

  push(record) {
    return this.pushMany([record])[0];
  }

  _append(records) {
    try {
      fs.mkdirSync(path.dirname(this.file), { recursive: true });
      fs.appendFileSync(this.file, records.map((r) => JSON.stringify(r)).join('\n') + '\n');
    } catch (e) {
      this.log?.error(`发件箱写盘失败: ${e.message}`);
    }
  }

  remove(id) {
    const before = this.items.length;
    this.items = this.items.filter((it) => it.id !== id);
    if (this.items.length !== before) this._rewrite();
  }

  /** 挪到队尾：一条发不出去的消息不该把后面所有消息都堵死。 */
  rotate(id) {
    const i = this.items.findIndex((it) => it.id === id);
    if (i < 0 || i === this.items.length - 1) return false;
    const [it] = this.items.splice(i, 1);
    this.items.push(it);
    this._rewrite();
    return true;
  }

  _rewrite() {
    const tmp = this.file + '.tmp';
    try {
      fs.writeFileSync(tmp, this.items.map((r) => JSON.stringify(r)).join('\n') + (this.items.length ? '\n' : ''));
      fs.renameSync(tmp, this.file);
    } catch (e) {
      this.log?.error(`发件箱重写失败: ${e.message}`);
      try { fs.unlinkSync(tmp); } catch { /* ignore */ }
    }
  }

  /**
   * 依次投递，成功即出箱。
   * @param {(item)=>Promise<void>} send 真正发送；抛异常表示失败，队列保留该条。
   * @param {{stopOnError?:boolean}} opts
   */
  async flush(send, { stopOnError = true, max = 200, maxAttempts = 30 } = {}) {
    let sent = 0;
    for (const item of this.list().slice(0, max)) {
      try {
        await send(item);
        this.remove(item.id);
        sent += 1;
      } catch (e) {
        item.attempts = (item.attempts || 0) + 1;
        if (e && e.fatal) {
          // 重试也不会成功的（文件过大、内容被平台拒绝）：出箱，否则永远卡在最前面
          this.log?.error(`放弃发送（不可重试）: ${e.message}`);
          this.remove(item.id);
          continue;
        }
        // 连续失败太多次说明这条永远发不出去了（用户被移出可见范围/机器人被删）。
        // 不出箱就会把后面的消息全堵死，所以到上限就丢弃并留日志。
        if (item.attempts >= maxAttempts) {
          this.log?.error(`放弃发送（连续 ${item.attempts} 次失败）: ${e.message}`);
          this.remove(item.id);
          continue;
        }
        this.log?.warn(`发送失败（第 ${item.attempts} 次），留在发件箱: ${e.message}`);
        if (stopOnError) {
          // 每 3 次把它挪到队尾，让后面能发出去的消息先走
          if (item.attempts % 3 === 0 && this.items.length > 1) {
            this.rotate(item.id);
            this.log?.warn(`把连续失败 ${item.attempts} 次的这条挪到队尾，先发后面的`);
            continue;
          }
          break;
        }
      }
    }
    return sent;
  }
}
