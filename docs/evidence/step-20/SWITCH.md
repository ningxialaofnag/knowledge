# 第 20 步生产切换记录（2026-12-20）

用户确认：2026-12-20 用户对第 19 步样张给出“总体还行，格式/知识库校准/模板/流程校核待细抠；暂时先这样，继续下一步”。按此执行第 20 步；写作细节转为第 20 步后专项（S-377）。

## 1. 切换前备份

路径：`/vol2/@appdata/trim.knowledgehub/kb-backups/product-switch-20261220/`

- 旧 `rag-stack/data`：15450 文件、1,078,004,368 字节，sha256 `795f1a11…`。
- 旧 `rag-stack/sources`：7396 文件、10,268,544,145 字节，sha256 `425497a3…`（首次脚本运行被并行编辑打断，归档 `tar -tzf` EXIT=0 后从归档逐文件生成 manifest/sha）。
- 新 `rag-stack/data/product` 初始：107 文件、16,871,690 字节，sha256 `7184c71a…`。
- 旧单元/旧 `trim-app-ctl`/旧 app `cmd/main`/旧 `/etc/cron.d/trim-kb`/旧 kevin crontab 备份在 `units-and-cron-20261220/`。
- 旧 git HEAD 记录在 `units-and-cron-20261220/old-git-head.txt`。
- 旧 nightly 快照 `20261219_033002`（sources 9.6G/data 140M/code 31M）仍在 `kb-backups/snapshots/`。

## 2. 产品数据迁移

prod profile 写入 `rag-stack/data/product`，旧 data/agent 与旧 config 只读：

- models：provider `knowledgehub-deepseek` 创建，model `deepseek-v4-flash` 创建并设为默认；投影 ok（sha `1c75f88e…`）。
- sessions：旧 247 会话 / 1577 消息导入，6 附件；0 跳过；1 条旧附件 `冒烟测试.txt` 缺失按失败清单报告；产品库 `product_conversations=247`、`transcript=1577`。
- materials：7 项/3 档案/7 artifact，`old_unchanged=true`，0 失败。

## 3. 切换动作

1. 停止旧 `kb-gw`/`kb-api`/`kb-app`；杀掉孤儿 `api_server.py`（原 PID 2016）与旧 Node 微信桥（PID 2545）。
2. 安装并启用 `kb-next.service`（`main.py --profile prod`，127.0.0.1:8765，Plugin Runtime 子进程）、`kb-next-gw.service`（同一 `/vol2/@appdata/trim.knowledgehub/rag-stack/run/kb.sock`，飞牛 entry `/app/trim.knowledgehub` 不变）。
3. 停用旧 `kb-app`/`kb-api`/`kb-gw` 开机自启；旧 unit 文件保留可回退。
4. 修改 fnOS 应用生命周期：`/usr/local/sbin/trim-app-ctl` 的 `trim.knowledgehub` 改为启停 `kb-next/kb-next-gw`、探活 `kb-next`；`/var/apps/trim.knowledgehub/cmd/main` 的 status 改为 `kb-next`。
5. cron：`/etc/cron.d/trim-kb` 主站健康/重启/体检改指 `kb-next/scripts/health_guard.sh`、`restart_app.sh`、`doctor.py`；新增产品数据每日备份到 `kb-backups/product/`；**旧 rag-stack 行 18 条保持不动**（切换前 21 条动作行，3 条主站守护改为 kb-next，新增 1 条产品备份；现值 22 条动作行；原“15 条”无筛选口径，见文末补记）。另清掉 kevin 用户 crontab 里的旧 `kb-agent managed cron` 块（旧 health_guard 与 @reboot old start.sh）。
6. 旧 `kb-entry-health.sh`、旧 worker cron 保留；旧 worker 心跳在切换后继续更新（`.conv_sync.heartbeat` 15:38）。

## 4. 切换中发现并处理

- 15:36 旧 health_guard 仍被 kevin 用户 crontab 调起，重启了旧 `api_server.py` 与旧 Node 微信桥；清理用户 crontab 后杀掉新起的旧进程。当前 `8766/8767` 无监听，`legacy_bridge.reachable=false`。
- 新 `/healthz` 返回 `{"code":0,"knowledge_ready":true,...}`，不是旧 `{"status":"ok"}`；新 `health_guard.sh`/`restart_app.sh` 已改为判 `code:0`，避免 2 分钟误重启。
- 旧 `doctor.py` 切换后会报 `api:8766/app/api_server/索引` 失败；改为 `scripts/doctor.py` 包装：保留旧 worker 检查、去掉旧主站/API 项，并新增新主站/版本/知识索引/socket/旧 worker 心跳检查。

## 5. 切换后验证

- systemd：`kb-next active`、`kb-next-gw active`、`kb-app/kb-api/kb-gw inactive`；`enabled/disabled` 对应正确。
- 端口：127.0.0.1:8765 为新主进程；8766/8767 无监听；Plugin Runtime 5401 子进程存在（历史行为）。
- 入口：`curl --unix-socket /var/apps/trim.knowledgehub/kb.sock http://localhost/app/trim.knowledgehub/writing` 200，`/api/about` 200；`/writing` 页面含子路径前缀。
- appcenter：`/usr/trim/bin/appcenter-cli status trim.knowledgehub` = `running`；desktop lifecycle 已指向新单元。
- 产品 API：`/healthz` 200 code 0；`/api/version` 200 version 1.0.0-rc.1 profile prod；`/api/knowledge/overview` 200 docs=5818 chunks=107716；`/api/search` 200 hybrid 8 条；`/api/ask` 200 mode=llm 8 证据；UI Playwright `/writing`、`/`、设置`agent_ext` 200，page/console error 0。
- 数据：`product_conversations=247`、`transcript=1577`；旧知识索引 `docs=5818/chunks=107716`；旧 worker 心跳持续。
- 未完成：真实微信扫码/文本/图片/文件收发（需用户扫码）；另一台电脑经飞牛入口实测（本机只能验证 socket 200）；G6 独立复核与用户最终确认。正式回退演练已完成，见 `ROLLBACK.md`。
- 手册第 20 步写的 `/api/product/version` 实际规范路由为 `/api/version`（ROUTE-MAP 第 39 行保留 `/api/version`）；已按规范路由验证并记台账。

## 6. 重启脚本验证（切换后）

- `./scripts/restart_app.sh post-switch`：EXIT=0；`kb-next`/`kb-next-gw` 重新 active；`/api/about` commit 更新为 `10a32ae`，version `1.0.0-rc.1`；8765 仅 127.0.0.1 监听，8766/8767 无监听。
- 真实微信仍待用户扫码；QR 会话仅服务端保留，不写日志/证据明文。

## 7. 正式回退演练（G6 前）

2026-12-20 15:42:51–15:43:23 完成：停新核心/网关 → 旧 `kb-api`/`kb-app` 11 秒恢复（8765/8766 健康）→ 旧网关 12 秒 socket 200 → 停旧恢复新核心/网关 9 秒、socket 200；总 23 秒。旧 worker 心跳 15:42:01→15:43:01 连续。最终新 `1.0.0-rc.1`、知识 5818/107716 不变。见 `ROLLBACK.md` 与 `rollback-drill.log`。

## 8. 后续补记（2026-12-20 16:45）

- 15:45 微信已扫码登录；文本、图片用户确认通过；Word 文件正文由 S-386 修复（计划内），待用户重发复验。
- 语音转写 S-387 为计划外能力，已清理（`27bb599`）；不再作为本步成果。
- 旧 worker cron 实测口径：切换前 21 条动作行，现值 22 条动作行；保留的 rag-stack 行 **18 条**，不是 15 条。
- G6 独立复核、另一台电脑飞牛入口实测、用户最终确认仍未完成；本证据不计为 G6 通过。
