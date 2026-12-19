# 渠道与对话同步来源清单（基线 0.0.109）

| 项 | 值 |
|---|---|
| 采集时间 | 2026-12-19 14:29–14:31（Asia/Shanghai） |
| 当前运行适配器 | **wechat**（唯一） |
| 通道健康 | `ok: true`，PID 8799，uptime 242131s（约 2.8 天），`active=0`，`queued=0`，`inbox=0`，`lastError=""` |
| 登录态 | `adapterDetail.loggedIn=true`，`sessionOk=true`，`loginPhase=idle`；账号 ID 不写入本文件 |
| 关联文档 | [BASELINE-0.0.109.md](BASELINE-0.0.109.md)、[cron-inventory.md](cron-inventory.md)、[ROUTE-MAP.md](ROUTE-MAP.md) |

> 本清单是第 1 步基线，不是渠道迁移方案。渠道路由在第 15 步迁到 LangBot 渠道；旧 Node 通道/旧 `/api/im/*` 按 [ROUTE-MAP.md](ROUTE-MAP.md) 处理。

## 1. 当前渠道矩阵

| 渠道 | 运行状态 | 凭据/登录态 | 旧历史记录 | 基线判断 |
|---|---|---|---|---|
| **微信 wechat** | **运行中**（`--adapter wechat`） | 有登录态：`data/agent/channel/wechat/auth/token.json`（0600）；`data/agent/channel/adapter` 内容为 `wechat` | `im_inbox` 2 条、`im_runs` 2 条、`im_bindings` 1 条、`im_picks` 1 条 | 当前唯一在用的渠道；第 15 步迁移时必须先保证单轮询者 |
| 飞书 feishu | 未运行 | 基线未见 `data/agent/channel/feishu.json` 凭据文件 | `im_inbox` 9 条、`im_runs` 9 条（历史/测试记录） | 未配置；不凭空启用；第 15 步按手册支持清单处理 |
| 企业微信 wecom | 未运行 | 基线未见 `data/agent/channel/wecom.json` 凭据文件 | `im_inbox` 21 条、`im_runs` 21 条（历史/测试记录） | 未配置；不凭空启用；第 15 步按手册支持清单处理 |
| QQ qq | 未运行 | 未见运行适配器/凭据 | — | 通道日志列出“可用渠道 console/wechat/qq/feishu/wecom”，但只有 wechat 运行 |
| console | 未运行 | — | `im_inbox` 108 条、`im_runs` 109 条（历史/测试记录） | 本地测试适配器；不当作生产渠道 |

数据口径：`im_inbox` 共 140 条、`im_runs` 共 141 条、`im_picks` 1 条；`im_bindings` 1 条（wechat）。这些是旧 `data/agent/agent.db` 的历史/测试记录，本清单只读查询，不修改。

## 2. 运行事实

- 进程：`/usr/bin/node /vol2/@appdata/trim.knowledgehub/rag-stack/channels/node/src/index.mjs --adapter wechat --home .../data/agent/channel --base http://127.0.0.1:8765`。
- 健康口：`http://127.0.0.1:8767/health`；只监听 `127.0.0.1`（不是 LAN）。
- `channels/node` 是旧 Node 通道；它调用旧主站 `/api/im/*`（inbound/events/ack/pending/runs/health）回传消息与收结果。旧路由在 `agent/web.py` 蓝图中，共 6 条。
- 旧主站的通道管理 API 在 `mobile_pair.py` 蓝图（`/api/mobile/*`，7 条）；旧“手机与配对”设置页负责微信登录/飞书/企微配置；本步基线与 7 条全量路由见 ROUTE-MAP。
- 频道看护：`channels/channel.sh` 启停；`health_guard.sh` 每轮调用 `channels/watchdog.py`，watchdog 检查主站 `/api/im/health`、通道 8767、微信登录态、发件积压，并在通道挂时自动拉起（`data/agent/channel/enabled` 为“应该运行”标记）。没有独立 cron 行；`deploy/kb-channel.service` 是未安装的 unit 模板。
- 通道日志基线：`data/agent/channel/channel.log` 最后启动于 2026-12-16 19:16，显示“已有微信登录态… 微信通道已启动，等消息”；当前 `alert.json` 为 `channel_down=false`、`agent_down=false`、`wechat_logged_out=false`。
- 发送文件允许目录（通道健康口返回）：`data/agent/attachments`、`data/agent/im_inbox`、`/vol2/1000/输出文件/知识中枢输出文件`；第 15 步新 Artifact/渠道文件交付要按新产品规则重新核对，不能默认沿用旧目录。

## 3. 对话同步来源（不是出站渠道）

`/api/conv/sync/status` 基线（自动同步开启，间隔 30 分钟；最近成功 2026-12-19 14:22:30；新增 18 条，索引 3938 块）：

| 来源 | 状态 | 文件/归档计数 | 说明 |
|---|---|---:|---|
| 豆包 doubao | ready | 76 文件 / 11998 归档 | 导出 Markdown 会话包 |
| WorkBuddy（巴比/小蜜）babi | ready | 5 文件 / 1603 归档 | `.workbuddy/projects/*.jsonl` |
| DSH | ready | 58 文件 / 5910 归档 | DSH 自己的会话（含总线消息） |
| 微信 wechat | channel | 0 归档 | live 渠道本身；不是离线文件导入 |

这些来源的旧 worker 是 `dsh_conv_sync.py`（每分钟被 cron 调起，按 `conversation.auto_sync` 和间隔判断是否真正同步）；对应 UI/API 是旧 `/api/conv/sync/*`（5 条，`conv_sync.py` 蓝图），按 ROUTE-MAP 的初稿“迁入设置·对话记录同步”。本步只记录，不改 worker、不触发同步。

## 4. 第 15/20 步必须验证的边界

1. **同一微信账号只允许一个轮询者**：第 15 步启用新渠道前，先停旧 Node 通道（`channels/channel.sh stop`，并确认 `enabled` 标记/watchdog 不会拉起）；不能新旧同时轮询。
2. **登录态不是可随意复制的配置**：基线有 `wechat/auth/token.json`（0600）和二维码文件；迁移/重新扫码要在第 15 步单独验证，不把 token/二维码内容写进文档或日志。回退时保留旧登录态备份（旧仓库原样不动）。
3. **旧通道看护的切换风险**：`health_guard.sh` 的 watchdog 会在标记 enabled 时拉起旧通道；`kb-entry-health`/`restart_app` 还看护旧主站。第 20 步必须按 [cron-inventory.md](cron-inventory.md) 的清单先处置，避免旧通道被自动拉回。
4. **白名单**：新渠道入站必须有白名单（方案/手册要求）；旧 Node 通道是否有等价白名单，本步未验证，不在本步改动；第 15 步以新实现为准并实测。
5. **不支持平台如实记录**：当前只微信配置；飞书/企微/QQ 不在基线运行态，不得写成“已支持/已实测”。第 15 步按实际适配器完成度记录。

## 5. 证据

- `data/agent/agent.db`（只读）：`im_inbox`/`im_runs` 按 channel 计数、`im_bindings`/`im_picks` 行数。
- `GET http://127.0.0.1:8767/health`（不保存账号 ID）。
- `data/agent/channel/alert.json`、`data/agent/channel/adapter`、`data/agent/channel/enabled` 的存在/元数据。
- 原始采集命令与进程/端口见 [evidence/step-01/baseline.txt](evidence/step-01/baseline.txt)；路由见 [evidence/step-01/routes.json](evidence/step-01/routes.json)。
