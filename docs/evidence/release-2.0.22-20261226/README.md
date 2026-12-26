# 2.0.22 发布证据（S-613：机器人渠道防误认）

日期：2026-12-26（Asia/Shanghai）
范围：新旧主壳的渠道命名、微信登录入口/状态/页头提示，以及对应后端平台目录、渠道说明、扫码错误和内置扩展文字；未改微信机器人、豆包登录或同步的实际行为。

## 构建与发布

- 版本提交：`fc4325fe`（`v2.0.22`），`./scripts/kb_ver.sh --check` ✓ 2.0.22。
- 全量门禁：`kb-next/scripts/check.sh` → **1479 + 180 passed，EXIT=0**（71s，峰值 0.58GB，97% CPU）；见 `full-check.txt`。
- 定向：`tests/test_conv_sync_simplify.py` **35/0**；`test_step15_channels.py` **26 passed**；`node --check`、`py_compile`、`kb_release.py --check-docs` 均通过。
- 两包：FPK `88055639` 字节，SHA-256 `e605335224271c560e7389df3f20052cab4aeee880f418977736a94cfa0dbe67`；DMG `55541011` 字节，SHA-256 `a30210794a731d0eabb5c484906240e904343ebcee7ced94e1919f806b334ef2`；DMG Info.plist 版本 2.0.22；见 `artifacts-sha256.txt`、`build-fpk.txt`、`build-dmg.txt`、`dmg-version.txt`。
- 双站：GitHub 发行版 `498124334`、Gitee `1518008`，各上传两附件并清理 v2.0.21 旧发行版；下载页已更新到 v2.0.22。见 `release-upload.txt`、`docs/下载.md`。

## 本机升级与运行核对

- 升级前备份：`~/Library/Application Support/知识中枢-backup-pre-2.0.22-20261226`（518M，0700）。
- 更新检查：`state=update_available`，`latest=v2.0.22`，`remote_commit=fc4325fe9a110ad1ec3d865fdc4b5af27bc15632`。
- 官方自升级操作 **`20261226-144335-57f26d`**：2.0.21 → 2.0.22，`done`；`/api/about` = **2.0.22 / fc4325fe**，`/api/update/status` = `up_to_date`。见 `update-*.json`、`about-after.json`。
- 生产界面巡检：`tools/ui/settings_check.py` → **SETTINGS: OK**（29s）；`tools/ui/audit.py --quick --pages dash,agent,search,docs,wiki,eval,settings` → **FAIL: 0**（138s，rc=0），见 `settings-check.txt`、`ui-audit-quick.txt`。
- 副作用核对：豆包登录态保留（`connected=true`, `name=老方`, `saved_at=14:07:23`），14:39:31 定时增量同步成功：6 条新消息、3 个文件、4.8 秒；两个误登录的微信机器人仍 `enabled=false`、`pollers=[]`；未见新的知识中枢崩溃报告。渠道列表见 `channels-after.json`。
- 浏览器环境注记：Playwright `chromium-1217` 本机缺 Framework，不能启动；最终巡检按既有可用路径改用 `chromium-1208`。这是审计工具环境问题，不是产品故障。
