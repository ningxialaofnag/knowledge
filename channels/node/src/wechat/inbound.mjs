// channels/node/src/wechat/inbound.mjs — 微信消息 → 通道能用的形状。
//
// 只做四件事：取文字、下载媒体、起个稳定 msgId、记下 context_token。
// 不做合并、不做命令解析、不碰 DSH —— 那些要么在 pipeline 里，要么不需要。

import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';

import { MessageItemType, MessageType } from '../vendor/weixin/types.js';
import { parseAesKey, downloadAndDecrypt } from '../vendor/weixin/media.js';
import { ensurePrivateDir, writePrivateFile } from '../vendor/utils/secure-fs.js';

/** 从 item_list 里取正文（含引用消息、语音转写）。 */
export function extractText(itemList) {
  if (!itemList?.length) return '';
  for (const item of itemList) {
    if (item.type === MessageItemType.TEXT && item.text_item?.text != null) {
      const text = String(item.text_item.text);
      const ref = item.ref_msg;
      if (!ref) return text;
      const parts = [];
      if (ref.title) parts.push(ref.title);
      if (ref.message_item?.text_item?.text) parts.push(ref.message_item.text_item.text);
      return parts.length ? `[引用: ${parts.join(' | ')}]\n${text}` : text;
    }
    if (item.type === MessageItemType.VOICE && item.voice_item?.text) {
      return item.voice_item.text;
    }
  }
  return '';
}

/** 找到第一条可下载的媒体。 */
export function findMediaItem(itemList) {
  if (!itemList) return undefined;
  const has = (m) => typeof m?.encrypt_query_param === 'string' && m.encrypt_query_param.length > 0;
  return itemList.find((i) => i.type === MessageItemType.IMAGE && has(i.image_item?.media))
    || itemList.find((i) => i.type === MessageItemType.FILE && has(i.file_item?.media))
    || itemList.find((i) => i.type === MessageItemType.VIDEO && has(i.video_item?.media));
}

/** 按魔数判断图片真实格式：微信图片常常没有扩展名。 */
export function detectImageExt(buf) {
  if (!buf || buf.length < 12) return 'jpg';
  if (buf[0] === 0x89 && buf[1] === 0x50) return 'png';
  if (buf[0] === 0xff && buf[1] === 0xd8) return 'jpg';
  if (buf[0] === 0x47 && buf[1] === 0x49) return 'gif';
  if (buf[0] === 0x52 && buf[1] === 0x49 && buf[8] === 0x57) return 'webp';
  return 'jpg';
}

function safeName(name, fallback) {
  const base = path.basename(String(name || fallback));
  const clean = base.replace(/[\\/:*?"<>|\x00-\x1f]/g, '_').replace(/^\.+/, '');
  return clean || fallback;
}

function save(inboxDir, buffer, fileName) {
  ensurePrivateDir(inboxDir);
  const stored = `${Date.now()}-${crypto.randomBytes(3).toString('hex')}-${fileName}`;
  const full = path.join(inboxDir, stored);
  writePrivateFile(full, buffer);
  return full;
}

/**
 * 转成 pipeline 认识的入站消息。
 * @returns {Promise<null | {userId,text,attachments,msgId,contextToken}>}
 */
export async function toInbound(msg, { cdnBaseUrl, inboxDir, log = () => {} } = {}) {
  // 自己发的消息（回声）和没有来源的消息直接丢
  if (!msg || msg.message_type === MessageType.BOT) return null;
  const userId = String(msg.from_user_id || '').trim();
  if (!userId) return null;

  const text = extractText(msg.item_list).trim();
  const attachments = [];
  const media = findMediaItem(msg.item_list);

  if (media) {
    try {
      const aesKey = parseAesKey(media.media);
      if (aesKey && media.media?.encrypt_query_param) {
        const buf = await downloadAndDecrypt(
          media.media.encrypt_query_param, aesKey, cdnBaseUrl, media.media.filekey);
        if (media.type === MessageItemType.IMAGE) {
          const p = save(inboxDir, buf, `image.${detectImageExt(buf)}`);
          attachments.push({ kind: 'image', name: path.basename(p), path: p });
        } else if (media.type === MessageItemType.FILE) {
          const name = safeName(media.file_item?.file_name, 'file.bin');
          const p = save(inboxDir, buf, name);
          attachments.push({ kind: 'file', name, path: p });
        } else {
          const p = save(inboxDir, buf, 'video.mp4');
          attachments.push({ kind: 'file', name: 'video.mp4', path: p });
        }
        log(`媒体已落盘 ${path.basename(attachments[attachments.length - 1].path)}`);
      }
    } catch (e) {
      log(`媒体下载失败，按无附件处理: ${e.message}`);
    }
  }

  if (!text && !attachments.length) return null;

  // message_id 是平台给的稳定标识，重投时不变 → 直接用作去重键
  const mid = msg.message_id != null ? String(msg.message_id)
    : (msg.client_id ? String(msg.client_id) : `${msg.seq ?? Date.now()}`);
  return {
    userId,
    text,
    attachments,
    msgId: `wx_${mid}`,
    contextToken: msg.context_token || '',
    at: msg.create_time_ms || Date.now(),
  };
}
