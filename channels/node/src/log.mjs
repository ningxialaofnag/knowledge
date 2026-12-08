// channels/node/src/log.mjs — 极简日志：stdout 给人看，文件给事后查。
//
// 不引第三方库是硬要求：通道服务要能塞进 fpk，依赖越少越不容易在别人的
// NAS 上装不上。日志级别可用环境变量 KB_CHANNEL_LOG=debug|info|warn|error 调。

import fs from 'node:fs';
import path from 'node:path';

const LEVELS = { debug: 10, info: 20, warn: 30, error: 40 };

function ts() {
  const d = new Date();
  const p = (n, w = 2) => String(n).padStart(w, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ` +
    `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}.${p(d.getMilliseconds(), 3)}`;
}

export function createLogger({ name = 'channel', file = null, level = 'info' } = {}) {
  const min = LEVELS[level] ?? LEVELS.info;
  let stream = null;
  let written = 0;
  let day = new Date().toISOString().slice(0, 10);

  if (file) {
    try {
      fs.mkdirSync(path.dirname(file), { recursive: true });
      stream = fs.createWriteStream(file, { flags: 'a' });
    } catch (e) {
      process.stderr.write(`[log] 打不开日志文件 ${file}: ${e.message}\n`);
    }
  }

  function rotateIfNeeded() {
    if (!stream) return;
    const today = new Date().toISOString().slice(0, 10);
    if (today !== day) {
      day = today;
      try { stream.end(); } catch { /* ignore */ }
      // 按天分文件，保留由外部清理（fpk 里用 logrotate 或脚本）
      const next = file.replace(/\.log$/, '') + `.${day}.log`;
      stream = fs.createWriteStream(next, { flags: 'a' });
    }
  }

  function write(lv, msg, extra) {
    if (LEVELS[lv] < min) return;
    const line = `${ts()} ${lv.toUpperCase().padEnd(5)} [${name}] ${msg}`;
    const tail = extra ? ' ' + safeJson(extra) : '';
    process.stdout.write(line + tail + '\n');
    if (stream) {
      rotateIfNeeded();
      try {
        stream.write(line + tail + '\n');
        written += 1;
        // 简单容量控制：超过 20MB 就截断重开，够用且不用引库
        if (written % 500 === 0 && stream.bytesWritten > 20 * 1024 * 1024) {
          stream.end();
          fs.truncateSync(file, 0);
          stream = fs.createWriteStream(file, { flags: 'a' });
        }
      } catch { /* 日志写不进去不能影响主流程 */ }
    }
  }

  return {
    debug: (m, e) => write('debug', m, e),
    info: (m, e) => write('info', m, e),
    warn: (m, e) => write('warn', m, e),
    error: (m, e) => write('error', m, e),
    close: () => { try { stream?.end(); } catch { /* ignore */ } },
  };
}

function safeJson(v) {
  try { return JSON.stringify(v); } catch { return String(v); }
}
