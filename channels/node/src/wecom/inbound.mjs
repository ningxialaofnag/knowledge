// channels/node/src/wecom/inbound.mjs — 企业微信「接收消息」私有协议（纯函数，不联网）。
//
// 企业微信的回调比飞书麻烦一档，全部得自己实现：
//   1. **签名**：token/timestamp/nonce/密文 四个值按字典序排序后拼接，sha1；
//   2. **AES-256-CBC**：EncodingAESKey 是 43 个字符（补一个 = 才是 44 的 Base64），
//      解出 32 字节密钥，IV 取密钥前 16 字节；
//   3. **PKCS#7 但块长是 32**（不是 AES 常见的 16）—— 这是最容易写错的地方，
//      所以加解密都显式关掉 OpenSSL 自带的 padding，自己补/去；
//   4. **明文结构**：random(16) + msgLen(4, 大端) + msg + receiveid(corpid)，
//      最后一段必须等于自己的 corpId，否则就是别人家的报文；
//   5. **报文是 XML**，不是 JSON。
//
// 单独成文件是为了能直接喂样本做测试，不用起 HTTP 服务、不用连企业微信。

import crypto from 'node:crypto';

export const PKCS7_BLOCK = 32;
/** 应用消息里文字内容的硬上限（字节），官方 2048，这里留点余量。 */
export const TEXT_BYTE_LIMIT = 1900;

const sha1Hex = (s) => crypto.createHash('sha1').update(String(s), 'utf8').digest('hex');

// ── 签名 ─────────────────────────────────────────────────────
/**
 * 企业微信签名：把 token / timestamp / nonce / 密文（或 echostr）
 * 四个值按字典序排序，直接拼接，取 sha1 十六进制。
 */
export function signMessage({ token, timestamp, nonce, encrypted }) {
  const parts = [
    String(token ?? ''), String(timestamp ?? ''), String(nonce ?? ''), String(encrypted ?? ''),
  ].sort();
  return sha1Hex(parts.join(''));
}

export function verifySignature({ token, timestamp, nonce, encrypted, signature }) {
  if (!token) throw new Error('企业微信未配置 Token，无法校验回调');
  if (!timestamp || !nonce || !signature) return false;
  const expect = signMessage({ token, timestamp, nonce, encrypted });
  const a = Buffer.from(String(signature).toLowerCase(), 'utf8');
  const b = Buffer.from(expect, 'utf8');
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

// ── 加解密 ───────────────────────────────────────────────────
export function aesKey(encodingAESKey) {
  const k = String(encodingAESKey || '').trim();
  if (k.length !== 43) {
    throw new Error(`EncodingAESKey 应该是 43 个字符（当前 ${k.length} 个），请从企业管理后台复制完整`);
  }
  const key = Buffer.from(`${k}=`, 'base64');
  if (key.length !== 32) throw new Error(`EncodingAESKey 解出 ${key.length} 字节，应该是 32`);
  return key;
}

/** PKCS#7 补齐，块长 32。 */
export function pad(buf, block = PKCS7_BLOCK) {
  const rem = buf.length % block;
  const fill = rem === 0 ? block : block - rem;
  return Buffer.concat([buf, Buffer.alloc(fill, fill)]);
}

/** 去 PKCS#7 填充，块长 32；填得不合法就报错（不猜）。 */
export function unpad(buf, block = PKCS7_BLOCK) {
  if (!buf.length) throw new Error('密文解出来是空的');
  const n = buf[buf.length - 1];
  if (n < 1 || n > block || n > buf.length) {
    throw new Error(`填充字节不合法（${n}），多半是 EncodingAESKey 配错了`);
  }
  return buf.subarray(0, buf.length - n);
}

/**
 * 解密回调密文。
 * @returns {{msg:string, receiveId:string}}
 */
export function decrypt(encrypted, encodingAESKey, { corpId = '' } = {}) {
  const key = aesKey(encodingAESKey);
  const buf = Buffer.from(String(encrypted || ''), 'base64');
  if (buf.length <= 16) throw new Error('密文太短，不是合法报文');
  const decipher = crypto.createDecipheriv('aes-256-cbc', key, key.subarray(0, 16));
  decipher.setAutoPadding(false);
  const plain = unpad(Buffer.concat([decipher.update(buf), decipher.final()]));
  if (plain.length < 20) throw new Error('解密后长度不足 20 字节');
  const msgLen = plain.readUInt32BE(16);
  if (msgLen <= 0 || 20 + msgLen > plain.length) {
    throw new Error(`报文长度字段不合法（${msgLen}），多半是 EncodingAESKey 配错了`);
  }
  const msg = plain.subarray(20, 20 + msgLen).toString('utf8');
  const receiveId = plain.subarray(20 + msgLen).toString('utf8');
  if (corpId && receiveId && receiveId !== corpId) {
    throw new Error(`报文归属 CorpID 不匹配：期望 ${corpId}，收到 ${receiveId}`);
  }
  return { msg, receiveId };
}

/** 加密（只在测试里造报文用；也留着以后做被动回复）。 */
export function encrypt(msg, encodingAESKey, { corpId = '' } = {}) {
  const key = aesKey(encodingAESKey);
  const msgBuf = Buffer.from(String(msg), 'utf8');
  const len = Buffer.alloc(4);
  len.writeUInt32BE(msgBuf.length, 0);
  const body = pad(Buffer.concat([
    crypto.randomBytes(16), len, msgBuf, Buffer.from(String(corpId), 'utf8'),
  ]));
  const cipher = crypto.createCipheriv('aes-256-cbc', key, key.subarray(0, 16));
  cipher.setAutoPadding(false);
  return Buffer.concat([cipher.update(body), cipher.final()]).toString('base64');
}

// ── XML ──────────────────────────────────────────────────────
/**
 * 企业微信报文是扁平的 XML：一层 <xml>，里面全是 string 字段。
 * 这里只认「一层键值」，够用且不会误伤——因为它是官方固定形状，
 * 不是通用 XML 场景，不引第三方解析器。
 */
export function parseXml(xml) {
  const text = String(xml || '')
    .replace(/^\uFEFF/, '')
    .replace(/^\s*<xml\b[^>]*>/, '')
    .replace(/<\/xml>\s*$/, '');
  const out = {};
  const re = /<([A-Za-z_][\w.:-]*)\s*>\s*(?:<!\[CDATA\[([\s\S]*?)\]\]>|([\s\S]*?))\s*<\/\1>/g;
  let m = re.exec(text);
  while (m) {
    out[m[1]] = m[2] !== undefined ? m[2] : (m[3] ?? '');
    m = re.exec(text);
  }
  return out;
}

// ── 拆回调 ───────────────────────────────────────────────────
/**
 * URL 校验（GET）：验证签名 → 解密 echostr → 原样返回明文。
 */
export function parseUrlVerify({ token, timestamp, nonce, echostr, msgSignature, encodingAESKey, corpId = '' }) {
  if (!verifySignature({ token, timestamp, nonce, encrypted: echostr, signature: msgSignature })) {
    throw Object.assign(new Error('URL 校验签名不对（检查 Token 是否与后台一致）'), { status: 403 });
  }
  const { msg } = decrypt(echostr, encodingAESKey, { corpId });
  return { kind: 'echo', echo: msg };
}

/**
 * 事件回调（POST）：body 是 <xml><ToUserName/><AgentID/><Encrypt/></xml>。
 * 返回统一形状，交给适配器决定要不要投递。
 */
export function parseCallback(bodyXml, {
  token, timestamp, nonce, msgSignature, encodingAESKey, corpId = '',
} = {}) {
  const outer = parseXml(bodyXml);
  const encrypted = outer.Encrypt || outer.encrypt || '';
  if (!encrypted) {
    throw Object.assign(new Error('回调报文里没有 Encrypt 字段（检查是否开启了「安全模式」）'), { status: 400 });
  }
  if (!verifySignature({ token, timestamp, nonce, encrypted, signature: msgSignature })) {
    throw Object.assign(new Error('回调签名不对（检查 Token 是否与后台一致）'), { status: 403 });
  }
  const { msg, receiveId } = decrypt(encrypted, encodingAESKey, { corpId });
  const fields = parseXml(msg);
  return { kind: 'event', encrypted, fields, receiveId, outer };
}

// ── 消息提取 ─────────────────────────────────────────────────
/** 企业微信应用消息能收到的类型（官方只推这几种，文件不推）。 */
export const INBOUND_TYPES = new Set(['text', 'image', 'voice', 'video', 'location', 'link']);

export function messageText(fields) {
  const type = String(fields.MsgType || '').toLowerCase();
  if (type === 'text') return String(fields.Content || '').trim();
  // 位置/链接给一句人话，AI 才知道用户发了什么
  if (type === 'location') {
    const label = String(fields.Label || '').trim();
    const where = label || `${fields.Location_Y || '?'},${fields.Location_X || '?'}`;
    return `（发来一个位置：${where}）`;
  }
  if (type === 'link') {
    const title = String(fields.Title || '').trim();
    const url = String(fields.Url || '').trim();
    return `（发来一个链接：${title}${title && url ? ' ' : ''}${url}）`;
  }
  return '';
}

/**
 * 附件描述（还没下载）。企业微信只给 MediaId，字节得自己再去 media/get 拉。
 * @returns {null | {kind:'image'|'file', mediaId:string, name:string}}
 */
export function messageAttachment(fields) {
  const type = String(fields.MsgType || '').toLowerCase();
  const mediaId = String(fields.MediaId || '');
  if (!mediaId) return null;
  if (type === 'image') return { kind: 'image', mediaId, name: 'image.jpg' };
  if (type === 'voice') {
    const format = String(fields.Format || 'amr').toLowerCase();
    return { kind: 'file', mediaId, name: `voice.${format === 'speex' ? 'speex' : 'amr'}` };
  }
  if (type === 'video') return { kind: 'file', mediaId, name: 'video.mp4' };
  if (type === 'file') return { kind: 'file', mediaId, name: String(fields.FileName || 'file.bin') };
  return null;
}

/** 语音自带文字识别结果（开了「语音识别」才有），比原始 amr 有用得多。 */
export function voiceAsrText(fields) {
  return String(fields.Recognition || '').trim();
}

/**
 * 从事件字段里抽出通道能用的形状。
 * 事件（关注/进入应用等）返回 null —— 我们不做菜单引导，没必要回。
 */
export function extractMessage(fields, { agentId = '', corpId = '' } = {}) {
  const type = String(fields.MsgType || '').toLowerCase();
  if (type === 'event') {
    return { skip: true, reason: `事件 ${fields.Event || '?'}（不回复）` };
  }
  const userId = String(fields.FromUserName || '').trim();
  if (!userId) return { skip: true, reason: '没有 FromUserName' };
  // 只处理发给本应用的消息：后台可能配了多个应用共用一个回调地址
  if (agentId && fields.AgentID && String(fields.AgentID) !== String(agentId)) {
    return { skip: true, reason: `AgentID ${fields.AgentID} 不是本应用` };
  }
  if (corpId && fields.ToUserName && fields.ToUserName !== corpId) {
    return { skip: true, reason: `ToUserName ${fields.ToUserName} 不是本企业` };
  }
  if (INBOUND_TYPES.has(type) === false && !fields.MediaId) {
    return { skip: true, reason: `不支持的消息类型 ${type || '?'}` };
  }

  const asr = type === 'voice' ? voiceAsrText(fields) : '';
  const text = (asr || messageText(fields)).trim();
  const att = messageAttachment(fields);
  const rawId = String(fields.MsgId || '');
  const msgId = rawId ? `wc_${rawId}` : `wc_${userId}_${String(fields.CreateTime || '')}`;
  return {
    skip: false,
    userId,
    text,
    attachments: att ? [att] : [],
    msgId,
    msgType: type,
    agentId: String(fields.AgentID || agentId || ''),
  };
}

/**
 * 按字节切文本：企业微信 text 消息内容上限 2048 字节（不是字符），
 * 中文一个字 3 字节，按字符切一定会被拒。
 */
export function chunkByBytes(text, limit = TEXT_BYTE_LIMIT) {
  const s = String(text || '');
  const out = [];
  let cur = '';
  const flush = () => { if (cur) { out.push(cur); cur = ''; } };
  for (const ch of s) {
    if (ch === '\n') {
      if (Buffer.byteLength(cur + ch, 'utf8') > limit) flush();
      else cur += ch;
      continue;
    }
    if (Buffer.byteLength(cur + ch, 'utf8') > limit) flush();
    cur += ch;
  }
  flush();
  return out.length ? out : [''];
}

export const __test__ = { sha1Hex };
