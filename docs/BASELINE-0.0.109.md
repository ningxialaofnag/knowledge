# 基线封存 · 知识中枢 0.0.109

| 项 | 值 |
|---|---|
| 采集时间 | 2026-12-19 14:29–14:30（Asia/Shanghai） |
| 现网版本 | **0.0.109**（运行中，未停、未重启） |
| 产品代码提交 | `ad2e29aac3e4d400a23531f02826b15c69ec2dc7`（`/api/version` 的实际 commit） |
| 仓库基线 HEAD | `1b255a58436deccf3ddc7d408e4346fb543e1355`（在本步开始前，仅含第 0 步后的文档提交） |
| 采集命令与原始输出 | [evidence/step-01/baseline.txt](evidence/step-01/baseline.txt) |
| 路由清单 | [ROUTE-MAP.md](ROUTE-MAP.md) + [evidence/step-01/routes.json](evidence/step-01/routes.json) |
| 定时任务清单 | [cron-inventory.md](cron-inventory.md) |
| 渠道/同步来源清单 | [CHANNEL-INVENTORY.md](CHANNEL-INVENTORY.md) |

> 本文件是第 1 步的**基线快照**，不是迁移完成报告。第 2 步建 `kb-next` 后把本文件与清单复制过去；此后以新仓库的版本为准。
> 本步没有改 `app.py`、旧 worker、`data/`、`sources/`、入口、服务或 fpk；只在旧仓库 `docs/` 下新增基线/清单文档。

## 1. 结论

- 旧 0.0.109 **仍在提供服务**：`/health` 返回 `status: ok`、`version: 0.0.109`；`kb-app` / `kb-api` / `kb-gw` 三个 unit 均 `active`；8767 通道健康口 `ok`，微信适配器已登录。
- 旧系统体检 `doctor.py --brief` 结论：**基本正常，2 项警告（不阻塞）**。两项警告来自旧的定时心跳表：`对话导入` 的旧心跳文件/旧脚本已被 B6 的 `dsh_conv_sync.py` 统一替代，但看护表未同步（详见第 8 节）。
- 旧数据只做**只读查询**：`data/agent/agent.db` 的 `sessions=247`、`messages=1577`，与开发手册 v1.2 的 247/1577 一致；知识统计 `docs=5818`、`chunks=107099`、`nodes=31612`、`edges=163122`。
- **方案核对发现一个数量口径差异**：手册/施工计划写「旧 `app.py` 的 125 个路由」；实测 `app.py` 是 125 个路由装饰器（126 个路径+方法行），另外实际注册的蓝图还有 71 个路由装饰器。旧 8765 主站实际是 **196 个装饰器 / 197 个路径+方法行**，另有 8766 独立检索 API 5 条。`/agent`、`/api/chat/*`、`/api/skills*`、`/api/im/*`、`/api/mobile/*` 等都在蓝图里，不在 125 条内。ROUTE-MAP 已按全部 197+5 条展开，不能按 125 条漏掉蓝图。

## 2. 环境与版本

| 项 | 基线值 |
|---|---|
| 主机 | KFNAS（飞牛 fnOS，Linux 6.18.18.c1274-trim） |
| 系统 Python | 3.11.2（未替换） |
| 旧系统 venv Python | 3.11.2（`rag-stack/venv`） |
| uv | 0.14.0（`/vol2/@appdata/trim.knowledgehub/tools/uv-venv/bin/uv`） |
| 第 0 步 uv 托管 Python | 3.12.16（未替换系统 Python） |
| Node | v24.22.3 |
| LangBot 上游 | v4.12.3，commit `df40f3d9e209f8bd3f2ad08bc26d296103fa6da8` |
| LocalAgent 源码只读副本 | `/vol2/@appdata/trim.knowledgehub/langbot-research/LangBot/plugins/Runner/LocalAgent` |
| 施工依据 | [方案 v1.2](PLAN-知识中枢重大改版技术方案-v1.2-评审稿.md)、[开发手册 v1.2](开发手册-知识中枢重大改版-v1.2-评审稿.md)（文件名保留历史“评审稿”字样，内容已由用户确认为最终依据） |
| v1.2 文本 sha256 | 方案 `f899ba4d…f1712e95`；手册 `f731021d…648f112`（完整值见 baseline.txt） |

## 3. 运行拓扑（基线）

| 组件 | systemd unit / 进程 | 监听 | 绑定 | 说明 |
|---|---|---|---|---|
| 旧 Web 主站 | `kb-app.service`，`./venv/bin/python app.py`，PID 3618346 | 8765 | `0.0.0.0:8765` | Flask 主站；**当前 LAN 可直连**（第 16 步按方案关闭） |
| 旧检索 API | `kb-api.service`，`./venv/bin/python api_server.py`，PID 2864078 | 8766 | `0.0.0.0:8766` | 独立检索服务；新产品要同进程化，旧服务在第 4/20 步退役 |
| 飞牛入口桥 | `kb-gw.service`，`python3 kb_gateway.py`，PID 2865535 | Unix socket `/vol2/@appdata/trim.knowledgehub/rag-stack/run/kb.sock` | 本机 socket | 上游 `127.0.0.1:8765`，前缀 `/app/trim.knowledgehub` |
| IM 通道 | `channels/node/src/index.mjs --adapter wechat ... --base http://127.0.0.1:8765`，PID 8799 | 8767 | `127.0.0.1:8767` | 健康口 8767；旧 Node 通道，由 `channels/channel.sh` 管理，`health_guard.sh` 调 `channels/watchdog.py` |
| DSH / WorkBuddy / 豆包 / 巴比 | 不在 KB unit 内 | — | — | 属于旧对话同步来源，由 `dsh_conv_sync.py` 读取；不在本步写入范围 |

- `kb-app`、`kb-api`、`kb-gw` 三个 unit 均为 `enabled`、`active`；旧服务由 systemd + cron 看护。
- 8767 健康口和 `/health` 的进程/监听验证见 `baseline.txt`；旧 `app.py` 8765 与 `api_server.py` 8766 的 `0.0.0.0` 绑定是基线事实，不是新产品目标形态。

## 4. 数据基线

### 4.1 旧 Agent 数据库（只读 SQLite，`mode=ro`）

| 表 | 行数 |
|---|---:|
| `sessions` | 247 |
| `messages` | 1577 |
| `tool_runs` | 382 |
| `summaries` | 32 |
| `attachments` | 13 |
| `im_bindings` | 1 |
| `im_inbox` | 140 |
| `im_runs` | 141 |
| `im_picks` | 1 |

与开发手册 v1.2 的 `247 sessions / 1577 messages` 对得上。旧资料目录 `data/agent_materials` 76K；`data/agent/attachments` 13 条记录。

### 4.2 知识与运行数据（`/api/stats` 与 `du`）

| 指标 | 基线值 |
|---|---:|
| docs | 5818 |
| chunks | 107099 |
| nodes / edges | 31612 / 163122 |
| knowledge pages | 6181 |
| 对话记录天数 / 消息 | 407 / 19511 |
| 已编译（nightly） | 5535 / 5547（failed 12） |
| doc status | completed 5818，failed 0，pending 0，processing 0 |
| knowledge page coverage | 5759 |

| 数据根 | 大小 / 文件数 |
|---|---:|
| `rag-stack/data` 合计 | 1.1G（14885 个文件） |
| `data/agent` | 11M |
| `data/agent_materials` | 76K |
| `data/lancedb` | 323M |
| `data/bm25_fast` | 263M |
| `data/knowledge_pages` | 35M |
| `data/conversations` | 24M |
| `sources` | 9.6G（7347 个文件） |

- 旧产品根：`/vol2/@appdata/trim.knowledgehub/rag-stack`。
- 旧数据写入边界：`data/`、`sources/`、`data/agent/agent.db`、`data/agent/channel/`。本步未对这些路径发起写操作；只读 SQLite 查询使用 `mode=ro`。
- 旧 worker 在本步期间仍按 cron 持续运行；上述计数/大小是 2026-12-19 14:29–14:30 的快照，不是冻结文件。
- 备份根：`/vol2/@appdata/trim.knowledgehub/kb-backups`（旧 `kb_backup.sh` 继续运行；本步不动）。

## 5. 渠道与同步来源（摘要）

详见 [CHANNEL-INVENTORY.md](CHANNEL-INVENTORY.md)。基线：当前运行适配器 **wechat**，通道 `ok`、队列 0、入口 0、`wechat_logged_out=false`；只在 `data/agent/channel/adapter` 写有 `wechat`，未发现 feishu/wecom 凭据文件；旧 `im_bindings` 1 条、旧 `im_inbox` 140 条（含 console/wecom/feishu/wechat 的历史/测试记录）。旧 Node 通道入站调用 `/api/im/*`，第 15 步由 LangBot 渠道替代。

对话同步来源（`/api/conv/sync/status`）：豆包（76 文件 / 11998 归档）、WorkBuddy（5 文件 / 1603）、DSH（58 文件 / 5910）、微信（live channel）。自动同步开启，间隔 30 分钟，最近一次 2026-12-19 14:22:30 成功（新增 18 条，索引 3938 块）。

## 6. 定时任务与 worker（摘要）

详见 [cron-inventory.md](cron-inventory.md)。`/etc/cron.d/trim-kb` 当前 **21** 条定时任务，另有 kevin 用户 crontab 的 `kb-agent managed cron` 块（含 `health_guard`、`stability`、`@reboot start.sh`）。基线事实：

- 知识维护 worker（入库、采集、目录同步、对话同步、夜间编译、kpage/reingest、向量合并、BM25 预热、优化、备份、doctor）继续保留旧仓库运行；第 20 步不停止。
- `health_guard.sh` 会 `systemctl restart kb-app`、`restart_app.sh daily-cron` 每天 06:00 重启旧主站；`kb_entry_health.sh` 会在旧 8765 健康而 appcenter 状态卡住时 `start` 旧应用。**第 20 步切生产之前必须处置这三条旧主站看护**，否则旧 0.0.109 会被自动拉回。这是切换前置项，不是第 1 步要修的代码。
- 当前 crontab 的 `health_guard` 与 `/etc/cron.d/trim-kb` 的 `health_guard` 重复；`stability` 也重复；`logs/channel_guard.log` 每轮可见 4 条相同 CHECK。属于旧系统基线现象，本步只记录，未改调度。
- 旧 `doctor` 的 2 项 WARN 来自 `tools/cron_watch.py` 的 `对话导入 -> conv_import_doubao.py` 旧映射，现网实际是 `dsh_conv_sync.py`；属于旧看护表未随 B6 更新的基线问题，不影响旧服务存活；在旧系统维护项中处理，见第 8 节。

## 7. 路由面（摘要）

详见 [ROUTE-MAP.md](ROUTE-MAP.md)。初稿覆盖：

- `app.py`：125 个路由装饰器，按方法展开 126 行（`/api/ingest/trigger` 同时 GET/POST）；
- 实际注册蓝图：71 个路由装饰器（71 行）：`agent/web.py` 25、`web_ext.py` 20、`mobile_pair.py` 7、`conv_sync.py` 5、`mcp_http.py` 5、`env_web.py` 5、`update_web.py` 4；
- 主站合计 196 个装饰器 / 197 个路径+方法行；另列 8766 `api_server.py` 5 条；
- 处置初稿（按 197 行计）：保留 100、替换 14、迁入设置 62、删除 21。正式迁移清单在第 16 步逐条复核；`routes_agent.py` 等拟新增文件名也在第 16 步核定。

**为什么不能只按 125 条做**：125 条不含 `/agent`、`/api/chat/*`、`/api/skills*`、`/api/im/*`、`/api/mobile/*`、`/api/conv/sync/*`、`/api/extlib/*`、`/api/env/*`、`/api/update/*`、`/mcp` 等蓝图路由；这些恰恰是智能体改版要替换/迁入/删除的主要对象。本发现不改变 v1.2 的目标，只把实际旧路由面补全。

## 8. 健康检查、已知告警与证据

2026-12-19 14:29–14:30 实测：

```text
/api/version -> {"version":"0.0.109","commit":"ad2e29a...","ok":true}
/api/health  -> {"status":"ok","version":"0.0.109","docs":5818,"chunks":107099,...}
doctor.py --brief ->
! 定时链路   1/16 条没动静：对话导入（10 分钟一次，97.0 小时没动静）
! 调度对账   清单里有、cron 里没有：对话导入
结论: 基本正常，2 项警告（不阻塞）
```

- 原样输出、进程/端口、SQLite 只读计数、cron 行、unit 状态、v1.2 sha256 均在 [evidence/step-01/baseline.txt](evidence/step-01/baseline.txt)。
- `doctor` 的“对话导入”警告根因（只记录，不在第 1 步改旧代码）：`tools/cron_watch.py` 仍映射 `conv_import_doubao.py` / `logs/doubao_import.log`；`deploy/reanchor.py` 在 B6 已把自动同步统一为 `dsh_conv_sync.py` / `logs/.conv_sync.heartbeat`（当前心跳更新正常，14:26 仍在跳）。因此它既不代表对话同步停摆，也不代表旧服务不可用；但会一直产生 2 条 WARN，且属于旧看护清单的陈旧项（已登记为 docs/ISSUES.md 的 S-182）。
- 本步的停止/上报条件（旧服务不可用、数据写坏、路由/渠道核对失败）均未触发；不跳过第 1 步。

## 9. G0 复核

- 用户 2026-12-19 明确确认 v1.2 为最终施工依据；记录见 `docs/施工计划-第二步智能体改版.md` 与 `docs/HANDOFF.md`。
- 施工依据文本与哈希见 baseline.txt；v1.2 文件名保留历史“评审稿”字样，不影响其作为最终依据的效力。
- G0 复核通过；第 1 步 V0 的结论：旧 0.0.109 仍健康、旧数据未改、基线/路由/cron/渠道清单已落盘。

## 10. 遗留项（明确登记，不在第 1 步偷改旧业务）

| 编号 | 事项 | 处置 |
|---|---|---|
| B-01 | 路由数量口径 125 vs 实际 196 装饰器/197 行（另 8766 5 条） | 已写入 ROUTE-MAP 与 HANDOFF；第 16 步按全量表复核；v1.2 不改文本，差异保留记录 |
| B-02 | `doctor` 2 条 WARN：`对话导入` 看护映射陈旧 | 旧系统维护项；已登记 ISSUES S-182 与 HANDOFF；不阻塞第 1 步；不得把“基本正常”写成“全绿” |
| B-03 | 用户 crontab 与 `/etc/cron.d/trim-kb` 的 `health_guard` / `stability` 重复；`channel_guard.log` 每轮 4 条 CHECK | 旧系统基线现象；登记在 cron-inventory；第 20 步前统一清理/接管，不在第 1 步改调度 |
| B-04 | 旧主站看护 `health_guard` / `restart_app daily-cron` / `kb_entry_health` 会把旧 0.0.109 拉回 | 第 20 步切生产的硬前置：停旧主站前先停/改这三条旧看护；worker 继续链路不受影响 |
| B-05 | 旧 8765/8766 均绑定 `0.0.0.0`，8767 本机 | 旧网络面基线；第 16 步按要求关闭 LAN 直连 8765，仅走飞牛入口；第 4/20 步停 8766 |
| B-06 | `/api/ask` 仍承担知识问答与写作意图分流 | 第 7 步新意图路由实现时保留知识问答，写作走新对话/写作入口；不得把旧 `/api/agent/ask` 当唯一入口 |
| B-07 | 旧 Node 通道/`/api/im/*` 旧入站 | 第 15 步由 LangBot 渠道替换；旧路由按 ROUTE-MAP 删除；旧微信登录态迁移需单列验证 |

## 11. 完成判定

V0 / 第 1 步验收：

- [x] 方案核对：G0 已满足；v1.2 文件在库、哈希已记录；125 vs 196 差异已登记；
- [x] 旧 0.0.109 仍健康：/health ok、三个 unit active、通道 ok；
- [x] 旧数据未写入：本步只有只读查询；旧 worker 自有写入不属本步改动；`git status` 只会新增 `docs/` 文档；
- [x] `BASELINE-0.0.109.md`、`ROUTE-MAP.md` 初稿、`cron-inventory.md`、`CHANNEL-INVENTORY.md`、`evidence/step-01/baseline.txt`、`routes.json` 已落盘；
- [x] 未创建 `kb-next`、未改旧业务代码、未重启旧服务、未打 fpk。

**下一步**：第 2 步（建 `kb-next` 仓库、导入 LangBot v4.12.3 源/SDK/许可、uv/Python 3.12、最小开发核心）。第 1 步已通过，进入条件已满足；G1 是第 2 步的完成门，需在 V1 证据齐备后判定。
