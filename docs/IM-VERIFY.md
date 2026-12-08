# T2.9 · IM 通道原型验证报告

> 日期：2026-12-05 ｜ 结论：**可剥离，工作量 5-7 人日**（含微信单渠道打通）

## 一、验证对象

计划里写的是「复用 dsh-im 渠道层」。实测本机装的是**按渠道拆分的插件**，没有统一的 `dsh-im` 包：

| 包 | 版本 | 体积 | 说明 |
|---|---|---|---|
| `dsh-wechat` | 0.17.1 | 3.2 MB | 微信 iLink 机器人 ↔ DSH 的桥 |

```json
"peerDependencies": { "@deepseek-ai/dsh": ">=0.2.1-0 <0.3.0-0" },
"dependencies": null
```

**关键发现**：`dependencies` 为空，`peerDependencies` 只有一个 DSH 版本约束。包内注释明确写着
「Zero runtime dependencies on `@deepseek-ai/*` packages: every DSH service is read through `ctx.get(...)`」。
也就是说，它跟 DSH 的耦合是**运行时服务注入**，不是编译期依赖，这正是剥离的前提。

## 二、微信通道确实跑通过

| 证据 | 内容 |
|---|---|
| `~/.dsh-wechat/auth/token.json` | 微信登录态，2026-12-04 换取 |
| `~/.dsh-wechat/state.json` | 45 KB 运行状态，2026-12-05 15:38 仍在写 |
| `~/.dsh-wechat/audit.jsonl` | 144 条收发审计记录 |
| 最近一条 | 2026-12-05 15:38:21，向下游发送 1218 字文本，队列长度 9，走缓存 |
| `~/.dsh-wechat/tempfile/` | 两张用户发来的图片已落盘 |

结论：登录、长连接、收文本、发文本、收图片都验证过，不是纸面方案。

## 三、代码结构（`dist/`，JS 行数）

| 目录 | 行数 | 职责 | 剥离时 |
|---|---|---|---|
| `weixin/` | 1 397 | iLink 协议：扫码登录、长轮询取消息、AES 媒体解密、CDN 上传、发消息 | **原样复用** |
| `utils/` | 658 | 安全落盘、网络重试 | **原样复用** |
| `adapter/` | 1 330 | 消息格式转换、审批卡片、命令解析 | 大部分复用 |
| `bridge/` | 9 951 | 与 DSH 会话系统的胶水 | 保留格式化/去重/续发，换掉会话部分 |
| `dsh/` | 1 674 | DSH 会话、消息、操作的封装 | **整体替换**成 HTTP 客户端 |
| `index.js` | 563 | Cordis 插件入口 | **不需要**，改成独立进程入口 |

### 协议层有多干净

`weixin/*.js` 的全部 import：

```
node:crypto / node:fs / node:path
./media.js  ./api.js  ./types.js
../utils/secure-fs.js  ../utils/network.js
```

没有一个 DSH 符号。把 `weixin/` + `utils/` 两个目录（约 2 000 行）搬到 `channels/node/` 下，
配一个自己的入口文件，就能独立跑。

### 与宿主的接触点有多少

`ctx.get(...)` 全文只出现 6 处：`workspaceRegistry`、`agents`、`webServer`、`agentPresets`，
另外 `context.on(...)` 8 处、`context.inject(...)` 4 处、`context.effect(...)` 2 处。
会话相关的核心调用只有 `listSessions`（4 处）。

接触面小，替换成「HTTP 调知识中枢」的成本可控。

## 四、剥离方案

```
channels/node/
├── package.json
├── src/
│   ├── index.mjs          # 独立进程入口（轮询 → 收 → 转 → 发），替代 index.js
│   ├── weixin/            # 从 dsh-wechat/dist/weixin 原样搬
│   ├── utils/             # 从 dsh-wechat/dist/utils 原样搬
│   ├── format.mjs         # 从 bridge 里摘出来的消息分段/合并逻辑
│   └── kbclient.mjs       # 新增：调 Python 的 HTTP 客户端
└── README.md
```

`kbclient.mjs` 只需要三个接口：

| 方向 | 接口 | 用途 |
|---|---|---|
| Node → Python | `POST /api/im/inbound` | 投递一条用户消息（含附件路径），拿 run_id |
| Python → Node | `GET  /api/im/events?run_id=` | 拉事件流（复用现有 SSE 契约） |
| Node → Python | `POST /api/im/ack` | 回执，用于游标推进 |

现有 `agent/events.py` 的事件契约已经为这个场景设计过（「IM 通道把事件折叠成一条或多条消息」），不用改。

## 五、工作量估算

| 工作 | 人日 | 说明 |
|---|---|---|
| 搬协议层 + 独立入口 | 1 | 目录复制 + 写 index.mjs |
| 消息收发与会话映射 | 1.5 | 微信 openid → 知识中枢 session_id |
| 事件折叠成微信消息 | 1 | 长文本分段、工具进度合并、文件发送 |
| 幂等与断点续发 | 1.5 | 游标持久化、重复消息丢弃 |
| 守护与重连 | 1 | systemd + 指数退避 |
| 联调 | 1 | 真机收发 |

**合计 5-7 人日**，与计划里 T3.2「剥离 dsh-im 渠道层 5 天」基本吻合，**不需要退回「只做飞书+QQ+企微」**。

## 六、对计划的影响

1. T3.2 的实施对象从「dsh-im 渠道层」改为「dsh-wechat 的 weixin/ + utils/ 两个目录」，
   范围更小、更确定。
2. 飞书（T3.3）、QQ（T3.4）没有现成可搬的插件，仍按官方 Node SDK 新写，原工期不变。
3. 企业微信（T3.5 备选）同理。
4. 微信 iLink 是非公开接口这一风险（风险表第 1 条）保持有效：一旦腾讯改动，
   受影响的面被限定在 `channels/node/src/weixin/` 这一个目录里，可整体替换。

## 七、遗留问题

1. 微信侧「发文件」已实现（`weixin/media.js` 有 CDN 上传），但 DSH 桥里用得少，
   实际发 docx 到手机的链路还没验证过，T3.5 联调时要专门试。
2. `dsh-wechat` 的会话状态存在 `state.json`（45 KB），剥离后要换成自己的存储格式，
   迁移脚本可以顺手写掉。
