# 2.0.23 发布证据（S-618：WorkBuddy 应用内实时同步）

日期：2026-12-26（Asia/Shanghai）
范围：WorkBuddy（老版 `~/.workbuddy` + 新版 WorkBuddy AI `~/.workbuddy-ai`）本机会话文件的运行期间增量同步、实时状态与对话记录页提示；不改豆包、个人微信或外部渠道行为。S-616/S-617 仍只是台账登记，未在本版实施。

## 代码与门禁

- 代码提交：`d87beb34`（tag `v2.0.23`），`./scripts/kb_ver.sh --check` ✓ 2.0.23。
- 全量门禁：`kb-next/scripts/check.sh` → **1479 + 180 passed，EXIT=0**（77s，峰值 0.58GB，97% CPU）；见 `full-check.txt`。
- 定向：`tests/test_wb_live_sync.py` **15/0**、`tests/test_conv_sync_simplify.py` 35/0、`test_conv_auto.py`/`test_conv_sync_lock.py`/`test_conv_sources.py` 通过。
- 隔离端到端监听（真实 `wb_live_sync.py` 子进程 + 真实 `dsh_conv_sync.py --wb-only --no-ingest`，临时目录、无模型、已清理）：初始同步 **0.31s**，追加一条消息后 **0.51s** 归档从 1 条变 2 条、指纹更新、`pending=false`；见 `wb-live-e2e-isolated.txt`。
- 关键实现：`wb_live_sync.py` 应用内线程（2 秒轮询、1.5 秒防抖、变化时只跑 `--wb-only`、共用 `.dsh_conv_sync.lock`、`KB_WORKBUDDY_LIVE=1` 才启动、NAS 不设则不启动）；`wb_conv_export.py` 同时读两个数据根；`/api/conv/sync/status` 增加 `workbuddy_live`；对话记录页显示实时状态/失败原因；顺带把该页残留的“系统设置 → 渠道 → 微信”改成「系统设置 → 机器人渠道 → 微信机器人」。

## 构建与发布

- 两包：FPK `88071181` 字节，SHA-256 `9ab8f5c81dae5b2f22159a36e8d74a19c73db76945c7a213d810a83e4a75d71a`；DMG `57946562` 字节，SHA-256 `77cef4b53d45bbf9387ece7e6050364ebba48afb9fd9f6a53127bab4c743ba27`；DMG Info.plist 版本 2.0.23；载荷内有 `wb_live_sync.py`、`app.py` 的启动代码和 `mac/env.mac.sh` 的 `KB_WORKBUDDY_LIVE=1`。见 `artifacts-sha256.txt`、`build-fpk.txt`、`build-dmg.txt`、`dmg-version.txt`。
- 双站：GitHub 发行版 `498142530`、Gitee `1518128`，各上传两附件并清理 v2.0.22 旧发行版；下载页更新到 v2.0.23。见 `release-upload.txt`、`docs/下载.md`。

## 本机升级与真实运行态

- 升级前备份：`~/Library/Application Support/知识中枢-backup-pre-2.0.23-20261226`（538M，0700）。
- 官方自升级操作 **`20261226-151105-e5d66d`**：2.0.22 → 2.0.23 done；`/api/about` = **2.0.23 / d87beb34**，`/api/update/status` = `up_to_date`。
- **实时监听已在本机生产启动**：`/api/conv/sync/status` 的 `workbuddy_live` = `enabled:true, running:true, auto:true, pending:false, last_ok:true, last_sync_at:2026-12-26 15:12:32, last_chunks:8, last_secs:2.3`；`last_homes` 同时包含 `/Users/kevin/.workbuddy` 与 `/Users/kevin/.workbuddy-ai`；`babi` 来源显示 4 个会话/33 条已归档。启动日志 `WorkBuddy 实时同步线程已启动（projects/*.jsonl 变化触发）`（15:12:28）。见 `conv-sync-status-after.json`、`conv-sync-status-final.json`、`wb-live-state-after.json`、`wb-conv-state-after.json`。
- 生产界面巡检：`tools/ui/settings_check.py` → **SETTINGS: OK**（34s，rc=0）；`tools/ui/audit.py --quick --pages dash,agent,search,docs,wiki,eval,settings` → **FAIL: 0**（147s，rc=0）。见 `settings-check.txt`、`ui-audit-quick.txt`。
- 回归核对：豆包仍 `connected=true, name=老方`，15:09:54 定时同步成功（0 条新增）；桌面壳 PID 41940 持续存活（14:13 起），后端 app PID 2279；最新崩溃报告仍是 14:07:29 的旧 2.0.20 记录，没有新崩溃。见 `doubao-status-final.json`、`about-after.json`。
- 审计工具注记：沿用本机可用的 Playwright `chromium-1208`；`chromium-1217` 本机缺 Framework（环境问题，不影响产品）。
