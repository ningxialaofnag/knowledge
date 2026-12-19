# 定时任务与后台 worker 清单（基线 0.0.109）

| 项 | 值 |
|---|---|
| 采集时间 | 2026-12-19 14:29–14:30（Asia/Shanghai） |
| 主调度文件 | `/etc/cron.d/trim-kb`（由 `deploy/reanchor.py` 生成，注释写“勿手改”；基线生成时间 20261215-133435） |
| 主调度条数 | **21** 条（不含注释/环境变量行） |
| 第二调度源 | kevin 用户 crontab 的 `kb-agent managed cron (T4.2)` 块（`deploy/cron.sh` 生成） |
| 运行用户 | `kevin` |
| 关联文档 | [BASELINE-0.0.109.md](BASELINE-0.0.109.md)、[ROUTE-MAP.md](ROUTE-MAP.md)、[CHANNEL-INVENTORY.md](CHANNEL-INVENTORY.md) |

> 本清单只记录，不在第 1 步修改任何调度/脚本/服务。**第 20 步切生产时，旧知识维护 worker 继续运行；但旧主站看护必须先处置**，否则会把旧 0.0.109 拉回（见第 3 节）。

## 1. `/etc/cron.d/trim-kb` 逐条（21 条）

| # | 频率 | 任务（命令主体） | 作用 | 类别 | 本步处置 |
|---:|---|---|---|---|---|
| 1 | `*/15 * * * *` | `kb_ingest_daemon.sh` | 消费收件箱，自动入库/编译 | 知识 worker | **保留**（第 20 步不停） |
| 2 | `*/2 * * * *` | `RAG_GUARD_NO_RESTART=1 health_guard.sh` | 旧主站/API/网关健康看护、采样；`NO_RESTART=1` 时不重启主站/daemon | 旧主站看护 | 第 20 步切生产前必须处置；**第 1 步不动** |
| 3 | `*/2 * * * *` | `scripts/dsh_guard.sh` | DSH Web 进程探活/自愈 | DSH 看护（非 KB worker） | 保留（与 KB 切换独立） |
| 4 | `* * * * *` | `dsh_conv_sync.py --quiet` + 写 `.conv_sync.heartbeat` | 对话自动同步（DSH/WorkBuddy/巴比/豆包，按设置开关/间隔） | 知识 worker | **保留**（第 20 步不停） |
| 5 | `*/10 * * * *` | `kb_collect.py` | 资料采集 | 知识 worker | **保留** |
| 6 | `*/10 * * * *` | `python -m extlib.collector --if-due --trigger cron` | 外部采集库采集 | 知识 worker | **保留** |
| 7 | `*/10 * * * *` | `dirsync.py --if-due` | 系统设置→目录同步，按源频率扫描 | 知识 worker | **保留** |
| 8 | `*/10 * * * *` | `wb_files_sync.py` | WorkBuddy 生成的成品文件归档/关联 | 知识 worker | **保留** |
| 9 | `*/10 * * * *` | `stability.py --sample` | 稳定性/可用性采样台账 | 旧系统维护 | 保留；但用户 crontab 有重复，第 20 步前统一 |
| 10 | `*/30 * * * *` | `doctor.py --brief` | 全系统体检，异常写 `logs/cron.log` | 旧系统维护 | 保留；基线有 2 条 WARN（见第 4 节） |
| 11 | `30 3 * * *` | `kb_backup.sh` | 备份（备份根 `/vol2/@appdata/trim.knowledgehub/kb-backups`） | 知识维护 | **保留** |
| 12 | `30 5 * * *` | `hybrid_search.warm_sync(force=True)` | BM25 预热/重建 | 知识 worker | **保留** |
| 13 | `30 8 * * *` | `wiki_engine.py optimize` | 知识库优化 | 知识 worker | **保留** |
| 14 | `0 6 * * *` | `restart_app.sh daily-cron` | 每天重启旧主站 | 旧主站看护 | **第 20 步前必须停/改**；第 1 步不动 |
| 15 | `*/10 * * * *` | `kb_entry_health.sh` | 飞牛应用中心状态卡住时 `start` 旧应用（前置条件：旧 8765 健康） | 旧入口看护 | **第 20 步前必须停/改**；第 1 步不动 |
| 16 | `*/10 * * * *` | `night_run.sh` | 夜间知识编译（窗口/开关由设置控制） | 知识 worker | **保留** |
| 17 | `15 * * * *` | `tools/compact_db.py --if-needed` | 向量库碎片合并 | 知识 worker | **保留** |
| 18 | `7 * * * *` | `kb_kpage_daemon.sh` | 知识页补生成 | 知识 worker | **保留** |
| 19 | `23,43 * * * *` | `kb_reingest_daemon.sh` | 老格式文档重入库 | 知识 worker | **保留** |
| 20 | `*/30 * * * *` | `scripts/kb_snapshot.sh --reason cron` | 旧仓库自动存档/提交 | 旧系统维护 | 保留或随旧仓收尾决定；与知识 worker 无关 |
| 21 | `40 3 * * *` | `scripts/kb_push_mirror.sh` | 旧仓库历史镜像推送（本地裸仓/镜像） | 旧系统维护 | 保留或随旧仓收尾决定；用户不要求对外推送镜像 |

## 2. 其他调度与常驻入口

| 位置 | 内容 | 说明 |
|---|---|---|
| kevin crontab `# >>> kb-agent managed cron (T4.2)` | `*/2 health_guard.sh`、`*/10 stability.py --sample`、`@reboot start.sh` | `deploy/cron.sh` 生成；与 `/etc/cron.d/trim-kb` 的 `health_guard`、`stability` **重复**（基线现象）。注意：crontab 的 `health_guard.sh` **没有** `RAG_GUARD_NO_RESTART=1`，具备重启旧主站/拉起 daemon 的路径 |
| systemd `kb-app.service` | `app.py`（8765） | enabled/active；第 20 步旧主站停用时应一并处理 |
| systemd `kb-api.service` | `api_server.py`（8766） | enabled/active；第 4/20 步退役 |
| systemd `kb-gw.service` | `kb_gateway.py`（Unix socket → 8765） | enabled/active；第 20 步由新产品网关切管 |
| `channels/channel.sh` / `channels/watchdog.py` | 8767 通道 | 没有独立 cron 行；`health_guard.sh` 每轮调用 `channels/watchdog.py`；通道进程当前 PID 8799，父 PID 1（cgroup `cron.service`），启停经 `channels/channel.sh` |
| `deploy/kb-channel.service` | 通道 systemd unit 模板 | 当前主机未安装此 unit；实际由 channel.sh + 看护脚本管理 |

## 3. 第 20 步切换前置（必须记住，不是本步动作）

切生产时要停旧 0.0.109、让新核心/网关接管，但**旧知识维护 worker 仍要跑**。因此必须区分：

- **必须处置的旧主站启动源**：
  1. `kb-app.service`（enabled）；
  2. 用户 crontab 的 `health_guard.sh`（无 `NO_RESTART`，可 `systemctl restart kb-app`/启动 daemon）；
  3. `restart_app.sh daily-cron`（每天 06:00 重启旧主站）；
  4. `kb_entry_health.sh`（旧 8765 健康且 appcenter 状态卡住时会 `start` 旧应用）；
  5. `/etc/cron.d/trim-kb` 的 `health_guard.sh`（带 `NO_RESTART=1`，但会在 daemon 侧做其他看护；切换时按新方案改指新产品或停用）。
- **不能停的旧知识维护**：序号 1、4、5、6、7、8、11、12、13、16、17、18、19，以及 doctor 的检查/备份链路；它们的脚本与数据根留在旧仓库。
- 切换前演练必须验证：停旧主站后不会被 `health_guard`/`restart_app`/`kb_entry_health` 自动拉起；同时旧 worker 心跳仍在刷新。
- 切换目标是停旧**服务**，不是停旧**worker**；当前 8765 `kb-app.service` 与新核心是否复用 8765 的端口决策，须在第 16/20 步按手册确认后再定；若复用，`kb_entry_health` 的旧应用判断要先改。

## 4. 基线异常（只记录，不在第 1 步改）

1. **doctor 2 条 WARN**：`_CRON_WATCH` 仍用 `对话导入 -> conv_import_doubao.py` / `logs/doubao_import.log`；B6 已改为 `dsh_conv_sync.py` / `logs/.conv_sync.heartbeat`（当前每分钟在跑，14:26 心跳正常）。`tools/cron_watch.py` 的映射与 `deploy/reanchor.py` 的实际调度不一致，导致：
   - `定时链路 1/16 条没动静：对话导入（97.0 小时没动静）`
   - `调度对账 清单里有、cron 里没有：对话导入`
   处置：旧系统维护项；登记在 HANDOFF/后续维护，不在第 1 步改旧业务代码。
2. **重复调度**：`health_guard` 在用户 crontab 和 `/etc/cron.d/trim-kb` 各一条；`stability` 也重复。`logs/channel_guard.log` 每轮出现 4 条相同 CHECK，与重复调用一致。
   处置：第 20 步前做旧调度收口（只留一套）；本步只保留基线记录。
3. **通道进程没有 systemd 单元托管**：当前 PID 8799 父 PID 为 1，cgroup 属 `cron.service`；health_guard 调 watchdog 会在标记 enabled 时拉起。第 15 步迁渠道/第 20 步切入口时不得让旧通道与新通道同时轮询同一微信账号；切换时先停旧通道、保留登录态备份。
4. **`/etc/cron.d/trim-kb` 是生成物**：任何修改要改 `deploy/reanchor.py` 模板并重锚；不要只手改 cron 文件（会被覆盖）。第 20 步的旧看护处置必须走模板，或明确停用整个生成块。

## 5. 证据

```text
/etc/cron.d/trim-kb jobs: 21
kevin crontab KB lines: 15-20（managed cron block）
unit status: kb-app active; kb-api active; kb-gw active
```

原样输出见 [evidence/step-01/baseline.txt](evidence/step-01/baseline.txt)；定时心跳/doctor 当前输出亦见第 0 步与第 1 步证据。
