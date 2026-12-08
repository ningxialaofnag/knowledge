// channels/node/src/format.mjs — 把 agent 事件折叠成 IM 能发的消息。
//
// IM 与网页最大的不同：**发出去的消息改不了**。
// 网页可以流式刷字符，微信不行——所以策略是：
//   · 正文攒到 run 结束再发，按段落切分成多条；
//   · 过程中只在「有明显进展」时发一条短提示（最多 N 条），让用户知道没死；
//   · 生成的文件单独一条（微信侧是文件消息，console 侧打印路径）。
//
// 另外要处理模型爱写的 Markdown：IM 里渲染不了 **加粗**、## 标题、|表格|，
// 原样发过去用户看到的是一堆符号，所以这里做一层轻量清理。

import path from 'node:path';

const FILE_KINDS = new Set(['.docx', '.doc', '.pptx', '.ppt', '.xlsx', '.xls', '.pdf', '.md', '.txt', '.csv']);

/** 从事件流里挑出产出文件（去重保序）。 */
export function collectFiles(events) {
  const out = [];
  const seen = new Set();
  for (const ev of events || []) {
    if (ev?.type !== 'file') continue;
    const p = String(ev.path || '');
    if (!p || seen.has(p)) continue;
    seen.add(p);
    out.push({ path: p, name: String(ev.name || p.split('/').pop()), kind: String(ev.kind || '') });
  }
  return out;
}

/** 最近一条进度事件的文字（用于「还在写」提示）。 */
export function latestProgress(events) {
  for (let i = (events || []).length - 1; i >= 0; i -= 1) {
    const ev = events[i];
    if (ev?.type === 'progress' && ev.text) return String(ev.text);
  }
  return '';
}

/** 用过的工具名（提示用，例如「在查资料」「在写文档」）。 */
export function toolsUsed(events) {
  const names = [];
  for (const ev of events || []) {
    if (ev?.type === 'tool_call' && ev.name && !names.includes(ev.name)) names.push(ev.name);
  }
  return names;
}

const TOOL_LABEL = {
  kb_search: '在翻知识库',
  kb_stats: '在看知识库规模',
  kb_ingest: '在存档',
  doc_read: '在读你发的文件',
  doc_write: '在写文档',
  doc_long_write: '在写长文',
  doc_template_list: '在看模板',
  doc_template_outline: '在拟大纲',
  doc_from_template: '在套模板成文',
  doc_revise: '在改稿',
  ppt_write: '在做 PPT',
  xlsx_write: '在做表格',
  pdf_write: '在出 PDF',
};

export function progressLabel(events) {
  const tools = toolsUsed(events);
  if (tools.length) {
    const last = tools[tools.length - 1];
    return TOOL_LABEL[last] || `在用 ${last}`;
  }
  return '在处理';
}

/**
 * 把正文切成 IM 友好的一段段。
 * 优先按空行切段落，段落太长再按句号/问号切，最后兜底硬切。
 */
export function segment(text, maxLen = 1600) {
  const s = String(text || '').trim();
  if (!s) return [];
  if (s.length <= maxLen) return [s];

  const out = [];
  let buf = '';
  const pushBuf = () => {
    if (buf.trim()) out.push(buf.trim());
    buf = '';
  };
  const pushLong = (piece) => {
    // 一段本身就超长：按句子切
    const sentences = piece.split(/(?<=[。！？；\n])/);
    for (const sen of sentences) {
      if (!sen) continue;
      if (buf.length + sen.length > maxLen) pushBuf();
      if (sen.length > maxLen) {
        // 单句还超长（比如没有标点的长表格），硬切
        for (let i = 0; i < sen.length; i += maxLen) {
          const chunk = sen.slice(i, i + maxLen);
          if (buf.length + chunk.length > maxLen) pushBuf();
          buf += chunk;
          if (buf.length >= maxLen) pushBuf();
        }
      } else {
        buf += sen;
      }
    }
  };

  for (const para of s.split(/\n{2,}/)) {
    if (!para) continue;
    if (buf.length + para.length + 2 > maxLen) pushBuf();
    if (para.length > maxLen) pushLong(para);
    else buf += (buf ? '\n\n' : '') + para;
  }
  pushBuf();
  return out.length ? out : [s.slice(0, maxLen)];
}

/**
 * Markdown → IM 纯文本。只做「不变成乱码」这一档，不做排版。
 * - 去掉标题/引用/列表的标记符号，保留文字
 * - 表格：`| a | b |` 改成 `a、b`（IM 里没等宽字体，竖线只会更乱）
 * - 行内代码反引号去掉；链接保留文字
 * - `**加粗**` 去掉星号（微信不渲染）
 */
export function toPlain(text) {
  let s = String(text || '');
  s = s.replace(/^```[\w-]*\n([\s\S]*?)```$/gm, (_, code) => code.trim());
  s = s.replace(/^#{1,6}\s+/gm, '');
  s = s.replace(/^>\s?/gm, '');
  s = s.replace(/\*\*([^*]+)\*\*/g, '$1');
  s = s.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1$2');
  s = s.replace(/`([^`]+)`/g, '$1');
  s = s.replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1');
  s = s.replace(/\[([^\]]+)\]\([^)]*\)/g, '$1');
  // 表格：连续两行以上以 | 开头的，压成一行一条
  s = s.replace(/^\|?([^\n|]+(\|[^\n|]*)+)\|?$/gm, (line) => {
    if (/^[|\s:-]+$/.test(line)) return '';
    return line.replace(/^\||\|$/g, '').split('|').map((c) => c.trim()).filter(Boolean).join('，');
  });
  s = s.replace(/\n{3,}/g, '\n\n');
  return s.trim();
}

/**
 * 组装最终要发的消息列表。
 * @returns {Array<{kind:'text',text:string}|{kind:'file',path:string,name:string}>}
 */
export function buildDeliveries({ reply = '', events = [], maxTextLen = 1600 } = {}) {
  const text = toPlain(reply) || '（这轮没有文字输出，可能有文件，看看下面）';
  const parts = segment(text, maxTextLen).map((t) => ({ kind: 'text', text: t }));
  const files = collectFiles(events);
  for (const f of files) {
    parts.push({ kind: 'file', path: f.path, name: f.name });
  }
  if (!files.length) {
    // 事件里没有 file 事件但正文提到了 exports 下的文件，兜一下
    const m = String(reply).match(/(\/[^\s，。；、）()"']+\.(?:docx|pptx|xlsx|pdf))/g) || [];
    const seen = new Set();
    for (const p of m) {
      if (seen.has(p) || parts.some((x) => x.path === p)) continue;
      seen.add(p);
      parts.push({ kind: 'file', path: p, name: p.split('/').pop() });
    }
  }
  return parts;
}

export function isAllowedFile(p, dirs = []) {
  const raw = String(p || '');
  if (!raw.startsWith('/')) return false;
  if (!dirs.length) return false;
  // 必须 normalize：`/exports/../secret.docx` 字符串前缀能过，真实路径却越界
  const full = path.normalize(raw);
  for (const d of dirs) {
    const dd = path.normalize(String(d)).replace(/\/+$/, '');
    if (!dd) continue;
    if (full === dd || full.startsWith(dd + '/')) {
      const ext = full.slice(full.lastIndexOf('.')).toLowerCase();
      if (FILE_KINDS.has(ext)) return true;
    }
  }
  return false;
}
