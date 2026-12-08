// channels/node/src/config.mjs — 配置装配。
//
// 优先级：命令行 > 环境变量 > 默认值。
// 不给配置文件，是因为通道服务要能被 systemd / fpk 用环境变量拉起，
// 多一层配置文件只会让「装不上」的可能性变多。

import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

function parseArgv(argv) {
  const out = { _: [] };
  for (let i = 0; i < argv.length; i += 1) {
    const a = argv[i];
    if (!a.startsWith('--')) { out._.push(a); continue; }
    const eq = a.indexOf('=');
    if (eq > 0) {
      out[a.slice(2, eq)] = a.slice(eq + 1);
    } else {
      const k = a.slice(2);
      const next = argv[i + 1];
      if (next && !next.startsWith('--')) { out[k] = next; i += 1; }
      else out[k] = true;
    }
  }
  return out;
}

const bool = (v, d = false) => {
  if (v === undefined || v === null || v === '') return d;
  return ['1', 'true', 'yes', 'on'].includes(String(v).toLowerCase());
};

export function loadConfig(argv = process.argv.slice(2), env = process.env,
  { defaultHome = null } = {}) {
  const args = parseArgv(argv);
  const home = args.home || env.KB_CHANNEL_HOME || defaultHome ||
    path.join(os.homedir(), '.kb-channel');

  const cfg = {
    // 知识中枢主服务地址（同机部署，走回环）
    base: (args.base || env.KB_AGENT_BASE || 'http://127.0.0.1:8765').replace(/\/+$/, ''),
    // 本通道负责的平台，写进会话归属；没显式指定就跟着适配器走
    channel: args.channel || env.KB_CHANNEL_CHANNEL ||
      args.adapter || env.KB_CHANNEL_ADAPTER || 'console',
    // 用哪个适配器；内置 console（本项目自测用），T3.2 起接入 wechat 等
    adapter: args.adapter || env.KB_CHANNEL_ADAPTER || 'console',
    // 状态目录：游标、发件箱、日志
    home,
    stateFile: path.join(home, 'state.json'),
    outboxFile: path.join(home, 'outbox.jsonl'),
    inboxFile: path.join(home, 'inbox.jsonl'),
    logFile: path.join(home, 'channel.log'),
    // 本地健康口（只监听回环，给运维和 T3.7 用）
    healthPort: Number(args['health-port'] || env.KB_CHANNEL_HEALTH_PORT || 8767),
    healthHost: args['health-host'] || env.KB_CHANNEL_HEALTH_HOST || '127.0.0.1',
    // 拉事件的单次长轮询时长（秒）
    pollTimeout: Number(args['poll-timeout'] || env.KB_CHANNEL_POLL_TIMEOUT || 25),
    // 单条 IM 文本上限，超了按段落切
    maxTextLen: Number(args['max-text'] || env.KB_CHANNEL_MAX_TEXT || 1600),
    // 一个 run 最多发几条「还在写」的进度提示，防止刷屏
    maxProgressNotices: Number(env.KB_CHANNEL_MAX_PROGRESS || 5),
    progressMinGapMs: Number(env.KB_CHANNEL_PROGRESS_GAP_MS || 20000),
    // 文件回传允许的目录前缀（安全边界，防止通道被利用读任意文件）
    exportDirs: (env.KB_CHANNEL_EXPORT_DIRS || '').split(':').filter(Boolean),
    // 微信/飞书发来的文件落这里；必须与 Python 侧 AGENT_IM_INBOX 一致，
    // 否则 Python 会以「路径不允许」为由拒收附件
    inboxDir: args['inbox-dir'] || env.KB_CHANNEL_INBOX_DIR || null,
    logLevel: args['log-level'] || env.KB_CHANNEL_LOG || 'info',
    // --once "一句话"：脚本化自测，跑完就退
    once: typeof args.once === 'string' ? args.once : null,
    userId: args.user || env.KB_CHANNEL_USER || 'console_user',
  };

  // 0 = 不启健康口（一次性自测用）
  if (!Number.isFinite(cfg.healthPort) || cfg.healthPort < 0) cfg.healthPort = 8767;
  if (!Number.isFinite(cfg.maxTextLen) || cfg.maxTextLen < 200) cfg.maxTextLen = 1600;

  cfg.feishu = loadFeishu({ home, args, env });
  cfg.wecom = loadWecom({ home, args, env });
  return cfg;
}

/**
 * 飞书配置：环境变量 > feishu.json > 默认值。
 *
 * 为什么允许配置文件：App Secret 是要长期保存的凭据，塞进 cron/systemd 的
 * 环境变量里既难改又容易在 ps 里露出来；单独一个 0600 的 JSON 更合适。
 * 环境变量仍然优先，方便临时覆盖。
 */
function loadFeishu({ home, args, env }) {
  const file = args['feishu-config'] || env.FEISHU_CONFIG || path.join(home, 'feishu.json');
  let saved = {};
  let fileError = '';
  try {
    saved = JSON.parse(fs.readFileSync(file, 'utf8')) || {};
    if (typeof saved !== 'object' || Array.isArray(saved)) {
      fileError = `${file} 不是 JSON 对象`;
      saved = {};
    }
  } catch (e) {
    if (e.code !== 'ENOENT') fileError = `读 ${file} 失败：${e.message}`;
  }

  const pick = (argName, envName, fileKey, fallback = '') => {
    if (args[argName] !== undefined) return String(args[argName]);
    if (env[envName] !== undefined && env[envName] !== '') return String(env[envName]);
    if (saved[fileKey] !== undefined && saved[fileKey] !== '') return String(saved[fileKey]);
    return fallback;
  };
  const num = (argName, envName, fileKey, fallback) => {
    const v = pick(argName, envName, fileKey, '');
    const n = Number(v);
    return Number.isFinite(n) && v !== '' ? n : fallback;
  };

  return {
    file,
    fileError,
    appId: pick('feishu-app-id', 'FEISHU_APP_ID', 'app_id'),
    appSecret: pick('feishu-app-secret', 'FEISHU_APP_SECRET', 'app_secret'),
    verificationToken: pick('feishu-verification-token', 'FEISHU_VERIFICATION_TOKEN', 'verification_token'),
    encryptKey: pick('feishu-encrypt-key', 'FEISHU_ENCRYPT_KEY', 'encrypt_key'),
    baseUrl: pick('feishu-base-url', 'FEISHU_BASE_URL', 'base_url', 'https://open.feishu.cn'),
    mode: pick('feishu-mode', 'FEISHU_MODE', 'mode', 'webhook'),
    webhookHost: pick('feishu-webhook-host', 'FEISHU_WEBHOOK_HOST', 'webhook_host', '0.0.0.0'),
    webhookPort: num('feishu-webhook-port', 'FEISHU_WEBHOOK_PORT', 'webhook_port', 8780),
    webhookPath: pick('feishu-webhook-path', 'FEISHU_WEBHOOK_PATH', 'webhook_path', '/feishu/event'),
    maxFileBytes: num('feishu-max-file-mb', 'FEISHU_MAX_FILE_MB', 'max_file_mb', 30) * 1024 * 1024,
    maxAttachmentBytes: num('feishu-max-attachment-mb', 'FEISHU_MAX_ATTACHMENT_MB', 'max_attachment_mb', 50) * 1024 * 1024,
  };
}

/**
 * 企业微信配置：环境变量 > wecom.json > 默认值。
 *
 * 参数比飞书多一个「Token + EncodingAESKey」：企业微信是加密回调，
 * 五个凭据（corp_id / corp_secret / agent_id / token / encoding_aes_key）
 * 少一个都收不到消息，所以启动时会逐条报缺哪个。
 */
function loadWecom({ home, args, env }) {
  const file = args['wecom-config'] || env.WECOM_CONFIG || path.join(home, 'wecom.json');
  let saved = {};
  let fileError = '';
  try {
    saved = JSON.parse(fs.readFileSync(file, 'utf8')) || {};
    if (typeof saved !== 'object' || Array.isArray(saved)) {
      fileError = `${file} 不是 JSON 对象`;
      saved = {};
    }
  } catch (e) {
    if (e.code !== 'ENOENT') fileError = `读 ${file} 失败：${e.message}`;
  }

  const pick = (argName, envName, fileKey, fallback = '') => {
    if (args[argName] !== undefined) return String(args[argName]);
    if (env[envName] !== undefined && env[envName] !== '') return String(env[envName]);
    if (saved[fileKey] !== undefined && saved[fileKey] !== '') return String(saved[fileKey]);
    return fallback;
  };
  const num = (argName, envName, fileKey, fallback) => {
    const v = pick(argName, envName, fileKey, '');
    const n = Number(v);
    return Number.isFinite(n) && v !== '' ? n : fallback;
  };
  const mb = (argName, envName, fileKey, fallbackMb) => num(argName, envName, fileKey, fallbackMb) * 1024 * 1024;

  return {
    file,
    fileError,
    corpId: pick('wecom-corp-id', 'WECOM_CORP_ID', 'corp_id'),
    corpSecret: pick('wecom-corp-secret', 'WECOM_CORP_SECRET', 'corp_secret'),
    agentId: pick('wecom-agent-id', 'WECOM_AGENT_ID', 'agent_id'),
    token: pick('wecom-token', 'WECOM_TOKEN', 'token'),
    encodingAESKey: pick('wecom-aes-key', 'WECOM_AES_KEY', 'encoding_aes_key'),
    baseUrl: pick('wecom-base-url', 'WECOM_BASE_URL', 'base_url', 'https://qyapi.weixin.qq.com'),
    webhookHost: pick('wecom-webhook-host', 'WECOM_WEBHOOK_HOST', 'webhook_host', '0.0.0.0'),
    webhookPort: num('wecom-webhook-port', 'WECOM_WEBHOOK_PORT', 'webhook_port', 8781),
    webhookPath: pick('wecom-webhook-path', 'WECOM_WEBHOOK_PATH', 'webhook_path', '/wecom/callback'),
    maxFileBytes: mb('wecom-max-file-mb', 'WECOM_MAX_FILE_MB', 'max_file_mb', 20),
    maxAttachmentBytes: mb('wecom-max-attachment-mb', 'WECOM_MAX_ATTACHMENT_MB', 'max_attachment_mb', 20),
  };
}

export function ensureDirs(cfg) {  fs.mkdirSync(cfg.home, { recursive: true });
}

export const __test__ = { parseArgv, bool };
