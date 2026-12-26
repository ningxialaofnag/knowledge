# 知识中枢 2.0.46 发布与本机升级证据（S-646 / S-647）

日期：2026-12-27 01:08–01:16（Asia/Shanghai）；基线 2.0.45（`7f6b600aa`）。
发布提交 `a6fdb401aaca957e764d5430e04f2d3cd1490791`，tag `v2.0.46`。
下载页提交 `b78c84eea6bc0ed98effdf991cb3671fc125df60`。
台账 S-646、S-647；上一版证据见 `docs/evidence/release-2.0.45-20261227/`。

## 现象与根因

- **S-646（Windows 默认文本编码）**：生产源码逐文件复核出 31 个文件、66 处文本
  `open()` 未指定 encoding。Windows 非中文代码页下，稳定性 JSONL、批处理进度、
  界面审计/分类 JSON、模型配置与日志读回中文可能抛
  `UnicodeEncodeError` / `UnicodeDecodeError`。
- **S-647（Windows 跨盘符路径，代码层部分）**：程序在 C:、知识根在 D: 时
  `os.path.relpath` 抛 `ValueError`；状态接口、模型设置、失败名单清理、入库/编译
  路径映射会被打断。该问题需 Windows 真机才能最终验收，本轮只收代码层兜底。

## 修法

- 66 处文本 `open()` 全部补 `encoding='utf-8'`；`kb-next` 的 `bm25_build.py`
  通过 `extract_kb_core.py --only bm25_build.py` 重抽，`dirsync.py`、SDK
  `pkgmgr.py`、LangBot `alembic_runner.py` 同步。
- 6 个文件/7 处 `relpath` 的展示/兼容分支补绝对路径回退：`conv_sync.py`
  `status().state_file`、`model_manager.py` `apiKeyRef`/`configFile`、
  `night_worker.py` `prune_failed_set()`、`bulk_ingest.py` `rel_of()`、
  `fast_compile.py` `apply_one()`、`wb_files_sync.py` 详细日志的 `INDEX`。
  已存在的目录边界拒绝语义不放宽。
- 版本全源升 2.0.46；CHANGELOG、README、README.en、用户手册、说明书、
  技术架构、macOS / 飞牛 NAS 安装说明、下载页对齐；重建 `mac/KBShell`。
  无界面代码改动，未重跑全页 UI 审计。

## 测试与门禁

- `test_windows_utf8_s646.py` 2 条：先红 2 failed（66 处静态门禁 +
  ASCII 默认编码下 `stability._load` 的 `UnicodeDecodeError`）→ 修后 2 passed。
- `test_windows_paths_s647.py` 4 条：在临时 worktree 的旧代码上 4 failed →
  修后 4 passed（`s647-before.log`）。
- 全量 `kb-next/scripts/check.sh`（版本改动后复跑）：**1516 passed, 21 warnings**
  + **180 passed, 7 warnings**；`kb-check-2046` 用时 99s / 峰值 0.82GB / rc=0
  （`full-check.log`）。另留修复后首次门禁 `audit-20261227/full-check-s647.log`
  （71s / 0.82GB）及 S-646 门禁 `audit-20261227/full-check-s646.log`。
- `kb_ver.sh --check` 2.0.46 通过；`bash deploy/check_release_integrity.sh . source`
  OK；`scripts/secret_scan.sh` 阻断 0 / 提示 2；`git diff --check` 无输出。

## 发布物

- 版本 `2.0.46`，发布提交 `a6fdb401aaca957e764d5430e04f2d3cd1490791`，tag `v2.0.46`。
- FPK：`kb-agent_2.0.46_all.fpk`，**87,579,661 B**，SHA-256
  `41d28770b8028201172e5672fe0c7a2828b55abac56a4568773ec917d9a535c7`。
- DMG：`知识中枢-2.0.46-macOS.dmg`，**51,472,863 B**，SHA-256
  `3e7d29835d7d95e291580c570a6103cbac4808be9334071f69a0f17ea63db5fe`。
- KBShell：**410,192 B**，SHA-256
  `db3606be60371b7800b2c93509765253fe53f31cc2d15b5a4c30ed0de0a3abbd`；
  三处壳（app 可执行文件、`~/Library/Application Support/知识中枢/mac/KBShell`、
  仓库 `mac/KBShell`）一致（`launcher-hashes-after.txt`）。
- GitHub release **498659090**（v2.0.46）附件：`kb-agent_2.0.46_all.fpk`
  87,579,661 B、`KnowledgeHub-2.0.46-macOS.dmg` 51,472,863 B；
  Gitee release **1521430**（v2.0.46）附件同名两包，并有 Gitee 自动生成的源码包。
  两站 releases 列表均只剩 v2.0.46；旧 v2.0.45 发行版已清；旧 tag v2.0.45
  两站及本地已删（`remote-release-verify.txt`、`push-and-tag-replace.log`）。
- 下载页由 `scripts/kb_download_page.py` 重生成，`kb_release.py --check-docs` ✓；
  提交 `b78c84eea`。

## 本机官方自升级

- 升级前 `/api/about` = 2.0.45 / `7f6b600aa`（`pre-about.json`）。
- POST `/api/update/check`（`X-Requested-With: kb-update`）→ latest v2.0.46、
  can_apply=true（`update-status-after-check.json`）。
- POST `/api/update/apply` `{confirm:true}` → 操作 **`20261227-011516-64bab9`**，
  from 2.0.45 / target 2.0.46（`apply-response.json`、`update-status-wait.json`）。
- `/api/about` = 2.0.46 / `a6fdb401aaca957e764d5430e04f2d3cd1490791`
  （`post-about.json`）；`/api/health` = ok / 2.0.46（`post-health.json`）；
  再查更新 `up_to_date`、`can_apply=false`（`post-update-check-status.json`）。
- 01:16:20 生产读回 `/api/ingest/progress`：compile `compiled=173 backlog=64 total=237`
  `percent=73.0 running=true`（`post-ingest-progress.json`）；升级没有清空/重算
  总量，自动编译按用户原设置继续运行（未手工发起批量编译）。

## 边界

- **A-10 Windows 仍未关闭**：没有 Windows 安装包/桌面壳/安装器；S-653 的
  `/bin/bash` 编译触发、`deploy/self_update.py::_restart_cmd()` 的 Windows
  updater 入口与 Box Windows 路径复核仍随 A-10 实机验证，不宣称 Windows 可用。
- NAS / Hnas 未动；本轮无 UI 改动，沿用 2.0.42/2.0.43 的 quick UI 审计基线，
  不写成“重跑全页通过”。剩余编译由用户既有自动调度继续，不手工全量。
