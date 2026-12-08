// channels/node/src/media.mjs — 落盘附件的小工具（与平台无关）。
//
// 微信、飞书都会发来「一串字节 + 一个可能带路径的文件名」，共同的风险是：
//   1. 文件名里带 ../ 或控制字符，直接写会逃出收件目录；
//   2. 图片常常没有扩展名，得按魔数补一个（Python 侧按扩展名判图片/文件）；
//   3. 收件目录必须 0700、文件 0600 —— 这里放的是用户资料。

import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';

/** 按魔数判断图片真实格式（飞书/微信的图片都可能没有扩展名）。 */
export function detectImageExt(buf) {
  if (!buf || buf.length < 12) return 'jpg';
  if (buf[0] === 0x89 && buf[1] === 0x50) return 'png';
  if (buf[0] === 0xff && buf[1] === 0xd8) return 'jpg';
  if (buf[0] === 0x47 && buf[1] === 0x49) return 'gif';
  if (buf[0] === 0x52 && buf[1] === 0x49 && buf[8] === 0x57) return 'webp';
  return 'jpg';
}

/** 只留文件名本身，去掉路径分隔符、控制字符和前导点。 */
export function safeName(name, fallback = 'file.bin') {
  const base = path.basename(String(name || fallback));
  const clean = base.replace(/[\\/:*?"<>|\x00-\x1f]/g, '_').replace(/^\.+/, '');
  return clean || fallback;
}

/**
 * 写进收件目录。文件名前缀时间戳 + 随机串，避免同名覆盖。
 * @returns {string} 绝对路径
 */
export function saveInboxFile(inboxDir, buffer, name) {
  fs.mkdirSync(inboxDir, { recursive: true, mode: 0o700 });
  const stored = `${Date.now()}-${crypto.randomBytes(3).toString('hex')}-${safeName(name)}`;
  const full = path.join(inboxDir, stored);
  fs.writeFileSync(full, buffer, { mode: 0o600 });
  return full;
}
