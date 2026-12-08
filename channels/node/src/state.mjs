// channels/node/src/state.mjs — 通道自身状态（游标、最近 run、统计）。
//
// 只存「通道重启后还需要知道」的东西，别把业务数据塞进来。
// 写入必须是原子的：先写临时文件再 rename，断电也不会留下半个 JSON。

import fs from 'node:fs';
import path from 'node:path';

export class State {
  constructor(file, log = null) {
    this.file = file;
    this.log = log;
    this.data = { version: 1, cursors: {}, stats: { startedAt: Date.now(), messages: 0, replies: 0, errors: 0 } };
    this._timer = null;
    this.load();
  }

  load() {
    try {
      const raw = fs.readFileSync(this.file, 'utf8');
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object') {
        this.data = { ...this.data, ...parsed };
        this.data.cursors = parsed.cursors || {};
        this.data.stats = { ...this.data.stats, ...(parsed.stats || {}) };
      }
    } catch (e) {
      if (e.code !== 'ENOENT') this.log?.warn(`状态文件读不了，按新状态启动: ${e.message}`);
    }
    return this;
  }

  get cursorKey() { return 'cursors'; }

  getCursor(key) {
    return this.data.cursors[key] || null;
  }

  setCursor(key, value) {
    this.data.cursors[key] = value;
    this.saveSoon();
  }

  dropCursor(key) {
    if (key in this.data.cursors) {
      delete this.data.cursors[key];
      this.saveSoon();
    }
  }

  bump(name, delta = 1) {
    const s = this.data.stats;
    s[name] = (s[name] || 0) + delta;
    s.lastAt = Date.now();
    this.saveSoon();
  }

  snapshot() {
    return JSON.parse(JSON.stringify(this.data));
  }

  // 频繁 set 时合并写盘，避免每条事件都 fsync
  saveSoon(delay = 300) {
    if (this._timer) return;
    this._timer = setTimeout(() => { this._timer = null; this.save(); }, delay);
    this._timer.unref?.();
  }

  save() {
    const tmp = this.file + '.tmp';
    try {
      fs.mkdirSync(path.dirname(this.file), { recursive: true });
      fs.writeFileSync(tmp, JSON.stringify(this.data, null, 2));
      fs.renameSync(tmp, this.file);
      return true;
    } catch (e) {
      this.log?.error(`状态写盘失败: ${e.message}`);
      try { fs.unlinkSync(tmp); } catch { /* ignore */ }
      return false;
    }
  }

  close() {
    if (this._timer) { clearTimeout(this._timer); this._timer = null; }
    this.save();
  }
}
