# 知识中枢 2.0.47 发布与本机升级证据（S-653）

日期：2026-12-27 01:19–01:31（Asia/Shanghai）；基线 2.0.46（`9b8c4253a`）。
发布提交 `610df4ccb6f9e18b20c3ef07077923f26ab36a3d`，tag `v2.0.47`。
台账 S-653；上一版证据见 `docs/evidence/release-2.0.46-20261227/`。

## 现象与根因

- **S-653（Windows，中）**：`upload_handler.kick_compile()` 写 `.compile_kick` 后固定
  `subprocess.Popen(['/bin/bash', night_run.sh])`，Windows 没有 `/bin/bash`，
  `FileNotFoundError` 被吞，上传后的自动编译不触发；新版壳上传只写 marker，
  而 `app.py::_compile_kick_loop()` 原来只在 `os.name != 'nt'` 且
  `KB_COMPILE_KICK_WATCH=1` 时启用。
- 这是跨平台审计的最后一个代码层 Windows 硬阻断；Windows 安装包/桌面壳/真机仍属
  A-10，不在本次发布宣称范围内。

## 修法

- Windows `kick_compile()` 只写信号即返回，不再尝试 bash。
- `app.py` 的编译信号线程在 Windows 自动启用；看到 `.compile_kick` 时调用
  `upload_handler.windows_compile_kick_once()`，以 `sys.executable` 直接运行
  `night_worker.py`，不经过 shell。
- 调度沿用设置：`enable_night=true` 时只在夜间窗口内编译；关闭时仅补上传触发的小批
  （day 模式、禁 OCR、`KB_DAY_BATCH`/`KB_DAY_MINUTES`）；worker 完成且 backlog=0
  才清信号；状态文件未前进（另一个 worker 持锁）时保留信号、下一轮再试。
- POSIX 仍走原 `night_run.sh` 路径。版本全源升 2.0.47，CHANGELOG、README、README.en、
  docs/README、用户手册、说明书、技术架构、macOS / 飞牛 NAS 安装说明对齐；
  重建通用壳并构建 FPK/DMG。无 UI 改动，未重跑全页 UI 审计。

## 测试与门禁

- 新增 `kb-next/tests/product/test_windows_compile_kick_s653.py` 5 条：旧代码临时
  worktree `5 failed` → 修后 `5 passed`（`docs/evidence/audit-20261227/s653-before.log`）。
- 相邻 Windows 回归 S-646/S-647/S-649–S-654 共 17 条通过（2.48s）。
- 全量 `kb-next/scripts/check.sh` 等价命令：**1521 passed, 21 warnings**
  + **180 passed, 7 warnings**；`kb-check-2047` 用时 78.70s+4.83s / 峰值 0.81GB / rc=0
  （`full-check.log`）。
- `./scripts/kb_ver.sh --check` 2.0.47 通过；`bash deploy/check_release_integrity.sh . source`
  OK；`scripts/secret_scan.sh` 阻断 0 / 提示 2；`git diff --check` 无输出。

## 发布物

- 版本 `2.0.47`，发布提交 `610df4ccb6f9e18b20c3ef07077923f26ab36a3d`，tag `v2.0.47`
  （`a3d28f3d0` 通用壳重建；`82e5a7d78` 代码与版本）。
- FPK：`kb-agent_2.0.47_all.fpk`，**87,587,431 B**，SHA-256
  `68cc8da54dbe9106c694ef77132541830d3ef999e6db5324458328d3934ba6a4`。
- DMG：`知识中枢-2.0.47-macOS.dmg`，**53,106,816 B**，SHA-256
  `df134421f4a64346ebb0ad516fcaa8a02f178c90a7a521da141e31235c197533`。
- KBShell：**410,192 B**，SHA-256
  `a83d024876cc1447dc054c1dc5b3549396173099d851941702cb83132d6f9b77`；
  升级后 app 可执行文件、Support/mac/KBShell、仓库 mac/KBShell 三处一致
  （`launcher-hashes-after.txt`）。
- GitHub release **498672736**（v2.0.47）附件 `kb-agent_2.0.47_all.fpk` 87,587,431 B、
  `KnowledgeHub-2.0.47-macOS.dmg` 53,106,816 B；Gitee release **1521472**（v2.0.47）
  附件同名两包。两站列表均只有 v2.0.47；旧 v2.0.46 发行版已清；两站及本地旧 tag
  v2.0.46 已删（`remote-release-verify.txt`、`push-and-tag-replace.log`）。
- 下载页由 `scripts/kb_download_page.py` 重生成；`kb_release.py --check-docs` ✓。

## 本机官方自升级

- 升级前 `/api/about` = 2.0.46 / `a6fdb401a`（`pre-about.json`）；`/api/health` ok。
- POST `/api/update/check` 等 1 次可用后返回最新 v2.0.47、can_apply=true；
  POST `/api/update/apply` `{confirm:true}` → 操作 **`20261227-012935-7ac0d5`**，
  from 2.0.46 / target 2.0.47（`apply-response.json`、`update-status-wait.json`）。
- `/api/about` = 2.0.47 / `610df4ccb6f9e18b20c3ef07077923f26ab36a3d`
  （`post-about.json`）；`/api/health` = ok / 2.0.47（`post-health.json`）；
  update status state=`done`；再查更新 `up_to_date`、`can_apply=false`
  （`post-update-check-status.json`、`post-update-status.json`）。
- 安装运行副本 `upload_handler.py` 与源码 SHA-256 一致
  `bb9d1a00…`，包含 `windows_compile_kick_once`；`app.py` 一致 `20d526bd…`。
  三处壳均为 `a83d0248…`。
- 自动编译按用户既有 `schedule.enable_night=true` 设置，从 2.0.46 收口时的
  **173/237 / backlog 64** 运行到 **237/237 / backlog 0 / 100%**（01:28 最后成功，
  `post-ingest-progress.json`）；升级后 `knot.py 100` 正在生成知识页，所以
  `compile.running=true` 但仍为 237/237。本轮没有手工发起批量编译。

## 边界

- **A-10 Windows 仍未关闭**：没有 Windows 安装包/桌面壳/安装器；没有上传信号时的
  Windows 夜间调度、`self_update._restart_cmd()` 的 Windows 重启入口、Box Windows 路径
  仍未验收，不宣称 Windows 实机可用。
- NAS / Hnas 未动；本轮无 UI 改动，沿用 2.0.42/2.0.43 的 quick UI 审计基线，
  不写成“重跑全页通过”。
