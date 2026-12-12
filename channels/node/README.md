# 通道服务（channels/node）

把微信 / 飞书 / QQ / 企业微信的消息转给知识中枢智能体，再把结果发回手机。

独立 Node 进程，**不依赖 DSH、不依赖任何第三方 npm 包**，只要 Node ≥ 20。
崩了不影响主程序，由 systemd 单独拉起。

## 为什么单独一个进程

1. IM 的 SDK 生态在 Node 侧最全（飞书、QQ、企微官方 SDK 都是 Node 优先）。
2. 主程序（Python）跑文档、检索、向量化，本来就重；把长连接塞进去，
   一个协议兼容问题就能把整个知识中枢带崩。
3. 通道层要频繁重启（改配置、换 token），独立进程重启代价小。

## 数据流

```
微信/飞书/QQ/企微
      │ 长连接
      ▼
  adapter（渠道实现：收消息、发消息、上传文件）
      │ onMessage({userId,text,attachments,msgId})
      ▼
  pipeline（本服务的核心）
      │ ① POST /api/im/inbound     投递，毫秒级拿到 run_id（投不通就落入口队列）
      │ ② GET  /api/im/events      长轮询，since 游标增量拉事件
      │ ③ POST /api/im/ack         回执，记录已投递到第几条
      ▼
  发件箱 outbox.jsonl（先落盘再发，发成功才删）
      │
      ▼
  知识中枢（Python, :8765）
```

状态目录里有两个队列，方向相反，缺一不可：

| 文件 | 方向 | 作用 |
|---|---|---|
| `inbox.jsonl` | 入 | 知识中枢宕机时，用户说的话先存这里；恢复后自动补投（**不丢**） |
| `outbox.jsonl` | 出 | 生成好的结果先存这里，发送成功才删；崩了重启补发（**不漏**） |

### 三条设计决定

**一、投递和执行分离。**
一份 8000 字的方案要跑 2–4 分钟，微信的回调/长轮询一般 5 秒超时。
同步等结果必然超时重发，导致同一件事做两遍。所以投递只做「登记」，
立刻返回 `run_id`，执行在 Python 侧的后台线程里跑。

**二、消息改不了，所以正文攒完再发。**
网页能流式刷字，微信不能。策略是：过程里最多发几条「还在写」的短提示
（默认 5 条、间隔 ≥20 秒），正文等 run 结束按段落切分发出（默认 1600 字/条）。
Markdown 会先降级成纯文本——微信不渲染 `**加粗**`、`##` 标题、`|表格|`，
原样发过去用户看到的是乱码。

**三、先落盘再发，发成功才删。**
文件生成好了但网络抖一下，结果不能丢。发件箱是 JSONL 追加写，
发一条删一条，进程崩了重启会补发。平台重发同一条消息（`msg_id` 相同）
在 Python 侧按 `im_inbox` 去重，不会重复执行。

## 跑起来

```bash
cd channels/node

# 自测（不联网，44 项，含飞书协议 21 项）
node test/run.mjs

# 控制台模式：命令行里直接和智能体对话
node src/index.mjs --adapter console

# 单条自测（脚本里用）
node src/index.mjs --adapter console --once "知识库里有多少份文件"

# 健康口
curl http://127.0.0.1:8767/health
```

## 日常运维（用仓库根目录的脚本）

```bash
cd /vol2/@appdata/trim.openclaw/rag-stack

./channels/channel.sh start wechat    # 启动微信（默认沿用上次的适配器）
./channels/channel.sh start feishu    # 启动飞书（需先配凭据）
./channels/channel.sh feishu-config   # 写/查看飞书凭据（0600 的 feishu.json）
./channels/channel.sh status          # pid + 健康口 JSON
./channels/channel.sh restart         # 重启
./channels/channel.sh logs 80         # 看日志
./channels/channel.sh stop

# 健康巡检（cron 每 2 分钟由 health_guard.sh 调用，也可以手动跑）
./venv/bin/python channels/watchdog.py            # 查一轮，挂了自动重启
./venv/bin/python channels/watchdog.py --status   # 只看状态
```

告警出口（`channels/watchdog.py`）：

| 变量 | 用途 |
|---|---|
| `KB_ALERT_WEBHOOK` | 企业微信/钉钉/飞书群机器人 URL，POST `{"msgtype":"text",...}` |
| `KB_ALERT_CMD` | 自定义命令，告警正文走 stdin（接 Server酱/邮件都行） |
| `KB_ALERT_COOLDOWN` | 同类告警冷却秒数，默认 1800（防轰炸） |

没配出口时告警只落 `logs/channel_guard.log` 与 `data/agent/channel/alert.json`，
网页横幅可以读后者。

标准 systemd 机器上用 `deploy/kb-channel.service`（已含 `Restart=always` 与收尾超时）。

## 配置

命令行参数优先，其次环境变量，最后默认值。

| 参数 | 环境变量 | 默认 | 说明 |
|---|---|---|---|
| `--base` | `KB_AGENT_BASE` | `http://127.0.0.1:8765` | 知识中枢地址 |
| `--channel` | `KB_CHANNEL_CHANNEL` | `console` | 渠道标识，写进会话归属 |
| `--adapter` | `KB_CHANNEL_ADAPTER` | `console` | 用哪个渠道实现 |
| `--home` | `KB_CHANNEL_HOME` | `~/.kb-channel` | 状态目录（游标/发件箱/日志） |
| `--health-port` | `KB_CHANNEL_HEALTH_PORT` | `8767` | 健康口端口（只监听回环） |
| `--poll-timeout` | `KB_CHANNEL_POLL_TIMEOUT` | `25` | 单次长轮询秒数 |
| `--max-text` | `KB_CHANNEL_MAX_TEXT` | `1600` | 单条文本上限，超了切段 |
| | `KB_CHANNEL_MAX_PROGRESS` | `5` | 进度提示最多几条 |
| | `KB_CHANNEL_PROGRESS_GAP_MS` | `20000` | 进度提示最小间隔 |
| | `KB_CHANNEL_EXPORT_DIRS` | 问知识中枢 `/api/im/health` 的 `output_dirs`（取不到才用仓库 `exports/`） | 允许回传的文件目录，`:` 分隔。**不要自己猜**：交付目录由知识中枢决定（`tools/output_dir.py` 可看可改），两边各记一份就会「文件明明生成了，通道说越界不发」 |
| `--inbox-dir` | `KB_CHANNEL_INBOX_DIR` | `<仓库>/data/agent/im_inbox` | 用户发来的文件落这里（必须与 Python 侧一致） |
| `--log-level` | `KB_CHANNEL_LOG` | `info` | debug/info/warn/error |
| `--feishu-app-id` | `FEISHU_APP_ID` | — | 飞书应用 App ID（也可写 `feishu.json`） |
| `--feishu-app-secret` | `FEISHU_APP_SECRET` | — | 飞书应用 App Secret |
| `--feishu-encrypt-key` | `FEISHU_ENCRYPT_KEY` | — | 事件加密密钥，配了就必须签名/解密 |
| `--feishu-verification-token` | `FEISHU_VERIFICATION_TOKEN` | — | 事件校验 Token |
| `--feishu-webhook-port` | `FEISHU_WEBHOOK_PORT` | `8780` | 飞书回调监听端口 |
| `--feishu-webhook-path` | `FEISHU_WEBHOOK_PATH` | `/feishu/event` | 回调路径 |
| `--feishu-base-url` | `FEISHU_BASE_URL` | `https://open.feishu.cn` | 国际版改 `open.larksuite.com` |

飞书凭据默认从 `<home>/feishu.json` 读（环境变量优先），格式与申请步骤见
`docs/渠道接入-飞书.md`。密钥文件是 0600，不要放进 git。

状态目录里的东西：

```
~/.kb-channel/
├── state.json          游标、计数（原子写：tmp + rename）
├── outbox.jsonl        待补发的消息（发成功才删）
├── channel.log         按天滚动，20MB 截断
└── feishu/
    ├── targets.json    open_id → chat_id 映射（重启后还能回对地方）
    └── pending/        ACK 了但还没处理完的事件（崩溃后补处理）
```

## 写一个渠道适配器

`src/adapters/console.mjs` 是完整范例，接口就四个方法：

```js
export function createXxxAdapter({ log }) {
  return {
    name: 'wechat',

    // 收到用户消息就调 onMessage；必须带稳定的 userId 和 msgId
    async start({ onMessage }) {
      onMessage({
        userId: 'openid-xxx',
        text: '写一份归档通知',
        attachments: [{ kind: 'file', name: 'a.docx', path: '/abs/path/a.docx' }],
        msgId: '平台消息 ID',       // 用于去重，没有就自己拼一个
      });
    },

    async sendText(to, text, meta) {},              // 发文本
    async sendFile(to, { path, name }),             // 发文件（本地绝对路径）
    async stop() {},                                // 收尾
  };
}
```

约束：

- **附件必须是本地绝对路径**，Python 侧只接受
  `data/agent/attachments`、`data/agent/im_inbox`、以及知识中枢当前交付目录（`/api/im/health` 的
  `output_dirs`，本机是 `/vol2/1000/输出文件/知识中枢输出文件`）下的文件。
- `sendText` 失败要抛异常（发件箱靠异常判断要不要留着重发），不要吞掉。
- `msgId` 一定要稳定：同一条平台消息重投时必须一样，否则去重失效。
- 不要在适配器里做业务逻辑（切段、Markdown 降级、进度提示都在 pipeline 里）。

## 协议（与 Python 侧）

| 方向 | 接口 | 用途 |
|---|---|---|
| → Python | `POST /api/im/inbound` | 投递消息，返回 `run_id` |
| → Python | `GET /api/im/events?run_id=&since=&timeout=` | 长轮询拉事件，`cursor` 作下次 `since` |
| → Python | `POST /api/im/ack` | 回执 `{run_id, cursor}` |
| → Python | `GET /api/im/pending?channel=` | 没投递完的 run（重启补发） |
| → Python | `GET /api/im/health` | 健康口 |

事件类型见 `agent/events.py`：`text_delta / text / tool_call / tool_result /
progress / file / error / run_end`。**协议不绑定任何 IM 平台**，
换渠道只换 adapter，Python 一行不用改。

## 已实现的适配器

| 适配器 | 状态 | 说明 |
|---|---|---|
| `console` | ✅ 可用 | 命令行对话，自测与排障用 |
| `wechat` | ✅ 代码完成，待真机联调 | 复用上游微信协议层（`src/vendor/`），扫码登录、文字/图片/文件收发、限频与切分；切换步骤见 `docs/WECHAT-SWITCH.md` |
| `feishu` / `qq` / `wecom` | 未开始 | 等开放平台凭据；按 `adapters/wechat.mjs` 同一契约实现即可 |

⚠️ 微信同一个 bot token **只能有一个客户端在拉消息**。通道服务和 DSH 的微信插件
同时在线会互相抢消息（表现为「有时候不回话」）。切换前先停一侧。

## 已知边界

- 发件箱是「至少一次」语义：如果进程在「发送成功」和「删除记录」之间被杀，
  重启会重发那一条。IM 侧重复一条无害，丢一条才是事故。
- 微信 iLink 是非公开接口，腾讯改协议时受影响的面被限制在
  `src/adapters/wechat/` 一个目录里，可整体替换。
