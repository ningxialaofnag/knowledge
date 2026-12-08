// channels/node/src/feishu/inbound.mjs — 飞书回调报文 → 通道能用的形状。
//
// 只做协议换算，不发任何请求：
//   * 验签（X-Lark-Signature）
//   * 解密（配置了 Encrypt Key 时，body 只有一个 encrypt 字段）
//   * 拆事件（URL 校验 / im.message.receive_v1 / 其它忽略）
//   * 取正文与附件键
//
// 单独成文件是为了这些纯函数能被测试直接喂样本，
// 不用起 HTTP 服务、不用真的连飞书。

import crypto from 'node:crypto';

const sha256Hex = (s) => crypto.createHash('sha256').update(s).digest('hex');

/** 飞书签名：sha256(timestamp + nonce + encrypt_key + rawBody)，十六进制。 */
export function signPayload(timestamp, nonce, encryptKey, rawBody) {
  return sha256Hex(`${timestamp ?? ''}${nonce ?? ''}${encryptKey ?? ''}${rawBody ?? ''}`);
}

/**
 * 校验回调签名。
 * 没配 Encrypt Key 时飞书不发签名头，此时不校验（配置了就必须校验）。
 */
export function verifySignature({ timestamp, nonce, signature, encryptKey, rawBody }) {
  if (!encryptKey) return true;
  if (!timestamp || !nonce || !signature) return false;
  const expect = signPayload(timestamp, nonce, encryptKey, rawBody);
  const a = Buffer.from(String(signature).toLowerCase(), 'utf8');
  const b = Buffer.from(expect, 'utf8');
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

/**
 * 解密飞书回调。
 * 飞书用 AES-256-CBC：key = sha256(encrypt_key) 的 32 字节，iv = 密文前 16 字节。
 */
export function decryptPayload(encrypt, encryptKey) {
  if (!encryptKey) throw new Error('收到加密回调，但没有配置 Encrypt Key');
  const buf = Buffer.from(String(encrypt || ''), 'base64');
  if (buf.length <= 16) throw new Error('加密回调太短，不是合法密文');
  const key = crypto.createHash('sha256').update(encryptKey).digest();
  const iv = buf.subarray(0, 16);
  const decipher = crypto.createDecipheriv('aes-256-cbc', key, iv);
  const plain = Buffer.concat([decipher.update(buf.subarray(16)), decipher.final()]).toString('utf8');
  return JSON.parse(plain);
}

/**
 * 把原始回调体拆成三种之一：
 *   {kind:'challenge', challenge, token}
 *   {kind:'event', eventId, eventType, event, header}
 *   {kind:'ignored', reason}
 *
 * rawBody 必须是原始字符串（验签要按字节算，不能先 JSON.parse 再 stringify）。
 */
export function parseCallback(rawBody, { encryptKey = '' } = {}) {
  let body;
  try {
    body = JSON.parse(rawBody);
  } catch {
    throw Object.assign(new Error('回调体不是合法 JSON'), { status: 400 });
  }
  if (body && typeof body.encrypt === 'string' && body.encrypt) {
    body = decryptPayload(body.encrypt, encryptKey);
  }

  // 1) 配置回调地址时飞书先打一发 URL 校验
  if (body.type === 'url_verification' || body.challenge) {
    return { kind: 'challenge', challenge: String(body.challenge || ''), token: String(body.token || '') };
  }

  // 2) 事件 v2：header.event_type / event
  const header = body.header || {};
  if (header.event_type) {
    return {
      kind: 'event',
      eventId: String(header.event_id || ''),
      eventType: String(header.event_type || ''),
      token: String(header.token || ''),
      event: body.event || {},
      header,
    };
  }

  return { kind: 'ignored', reason: '不是飞书事件 v2 报文' };
}

function parseContent(message) {
  const raw = message?.content;
  if (!raw) return {};
  if (typeof raw === 'object') return raw;
  try { return JSON.parse(raw); } catch { return {}; }
}

/** 去掉 @ 占位符（飞书把 @某人 写成 @_user_1，对智能体是噪音）。 */
export function stripMentions(text) {
  return String(text || '')
    .replace(/@_user_\d+/g, ' ')
    .replace(/@_all/g, ' ')
    .replace(/[ \t]{2,}/g, ' ')
    .replace(/^[ \t]+|[ \t]+$/g, '');
}

function postText(content) {
  const node = content.zh_cn || content.en_us || content;
  const rows = Array.isArray(node.content) ? node.content : [];
  const lines = [];
  for (const row of rows) {
    if (!Array.isArray(row)) continue;
    const line = row.map((el) => {
      if (!el || typeof el !== 'object') return '';
      if (el.tag === 'text') return String(el.text || '');
      if (el.tag === 'a') return String(el.text || el.href || '');
      if (el.tag === 'at') return el.user_name ? `@${el.user_name}` : '';
      return '';
    }).join('').trim();
    if (line) lines.push(line);
  }
  const title = String(node.title || '').trim();
  return [title, ...lines].filter(Boolean).join('\n');
}

/** 从消息里取正文；没有文字（图片/文件）时返回空串。 */
export function messageText(message) {
  const type = String(message?.message_type || '');
  const content = parseContent(message);
  let text = '';
  switch (type) {
    case 'text': text = String(content.text || ''); break;
    case 'post': text = postText(content); break;
    default: text = '';
  }
  return stripMentions(text).trim();
}

/**
 * 从消息里取附件描述（还没下载）。
 * @returns {null | {kind:'image'|'file', fileKey:string, type:'image'|'file', name:string}}
 */
export function messageAttachment(message) {
  const type = String(message?.message_type || '');
  const content = parseContent(message);

  if (type === 'image' && content.image_key) {
    return { kind: 'image', type: 'image', fileKey: String(content.image_key), name: 'image' };
  }
  if (type === 'file' && content.file_key) {
    return {
      kind: 'file', type: 'file', fileKey: String(content.file_key),
      name: String(content.file_name || 'file.bin'),
    };
  }
  if (type === 'audio' && content.file_key) {
    return { kind: 'file', type: 'file', fileKey: String(content.file_key), name: 'audio.mp3' };
  }
  if (type === 'media' && content.file_key) {
    return { kind: 'file', type: 'file', fileKey: String(content.file_key), name: 'video.mp4' };
  }
  if (type === 'post') {
    // 富文本里可能夹着图片：取第一张
    const node = content.zh_cn || content.en_us || content;
    const rows = Array.isArray(node.content) ? node.content : [];
    for (const row of rows) {
      if (!Array.isArray(row)) continue;
      const img = row.find((el) => el && el.tag === 'img' && el.image_key);
      if (img) {
        return { kind: 'image', type: 'image', fileKey: String(img.image_key), name: 'image' };
      }
    }
  }
  return null;
}

export const __test__ = { sha256Hex, postText };
