# 知识中枢 2.0.44 发布与本机升级证据

日期：2026-12-27 00:19–00:29（Asia/Shanghai）
主线：`sync-055`；基线 2.0.43（`2cda659169fd`）；发布提交 `4c8b753a60003e5c2760a18bcae21727def05f44`；
tag `v2.0.44`；审计与问题清单见 `docs/审计-20261227-跨平台与可用性.md`、
`docs/PLAN-20261227-审计修复.md`、`docs/ISSUES.md`（S-639–S-654）。

## 本版内容

- **S-648 高（macOS）**：恢复上传后的自动知识编译链。`night_run.sh` 平台化（KB_PY/runtime-venv、
  `RAG_DATA_DIR`/`RAG_LOG_DIR`、mkdir lockdir+pid、Python mtime、`/sys` 条件化）；`app.py`
  增加 `_compile_kick_loop`，`mac/env.mac.sh` 默认 `KB_COMPILE_KICK_WATCH=1`，看到
  `.compile_kick` 启动 `night_run.sh`。NAS 不设该变量，仍用 cron。
- **S-641 高**：`fast_compile` 写 backlog；`ingest_progress._compile_state(inv)` 对旧 state 缺
  backlog 时从 inventory.docs 推导。生产只读复算 `7/229=3.06%`，不再显示 7/7=100%。
- **S-642 中**：`insights.inventory` 把同内容重复（`[dup]` 跳过）的文件标 `completed` +
  `duplicate_of`，不再永远 pending。生产 pending 2→0、completed 239。
- **S-639/S-640/S-650 高（Windows）**：跨平台 `rag_utils.lock_fd/unlock_fd`（msvcrt）与
  `pid_alive`（Windows psutil.pid_exists，不用会 TerminateProcess 的 os.kill(pid,0)）；
  根与 kb-next 的 fcntl/os.kill 调用替换；`bulk_ingest` 删未使用的 os.sysconf 常量；
  `_find_ingest_procs` 加 psutil fallback。
- **S-643/S-644/S-645/S-649/S-651/S-652/S-654**：跨盘符 commonpath/relpath、os.pathsep、
  Windows 文件名净化、OCR SIGALRM 平台保护、网关 Windows TCP-only、ProductFileService
  目录 fsync、os.nice AttributeError、KOOK /tmp 调试写。
- **S-653 未修**：Windows 上 `upload_handler.kick_compile` 仍硬编码 `/bin/bash`，归 A-10
  Windows 专项；本轮不声称 Windows 可用/已验收。
- 另：`docs/DSH-QQ语音去噪补丁-修复手册.md` 入库；`extract_kb_core.py` 的
  `BASE=config.KB_ROOT` 后处理回归已修。

## 工程验证

- 新增 18 条回归全部通过（详见 CHANGELOG 2.0.44）：S-639/S-640 5 条、S-641 2 条、S-642 1 条、
  S-645 1 条、S-650–S-654 6 条、既有僵尸 PID 3 条。
- 全量 `kb-next/scripts/check.sh`：**1510 passed + 180 passed**，64s，峰值 0.74GB，
  CPU 99%，rc=0；`docs/evidence/audit-20261227/full-check-after-audit.log`。
- `bash deploy/check_release_integrity.sh . source` → OK（`integrity.txt`）；`secret_scan`
  阻断 0 提示 2（`secret-scan.txt`）；`git diff --check` 无输出（`diff-check.txt`）；
  `kb_ver.sh --check` 2.0.44 一致。
- 隔离知识根实测 `night_run.sh`：KICK→IDLE（无待编译文档）→ 清 marker/lockdir，rc=0
  （`docs/evidence/audit-20261227/` 与审计记录）。
- 开发机备注：本机 PATH 的 Homebrew Python 3.15 仍有 `_dup3`；提交/检查用
  `PATH="$PWD/venv/bin:$PATH"` 的仓库 Python 3.12，未改用户系统环境。

## 发布物

- 版本 `2.0.44`，发布提交 `4c8b753a60003e5c2760a18bcae21727def05f44`，tag `v2.0.44`。
- FPK：`kb-agent_2.0.44_all.fpk`，**87,570,847 B**，SHA-256
  `cee283758a3303d2334f07409dbbbb05a7fdfbea4aff13411e726aa5c2ea2e81`。
- DMG：`知识中枢-2.0.44-macOS.dmg`，**52,372,290 B**，SHA-256
  `0bc27feec6445ca35e0d468dbb7fa9cb2b42729cd9a65eca491c479e955eb1ac`。
- KBShell：**410,192 B**，SHA-256
  `cc74c6265c90446ed3cd72169ce55038483523c6374450cb81a99cb457dfd611`；随 2.0.44 重建并入库。
- GitHub release **498612204**（v2.0.44）；Gitee release **1521218**（v2.0.44）；
  两站旧发行版已清理，只剩 v2.0.44；GitHub/Gitee 旧 tag v2.0.43 已删
  （`push-and-tag-replace.log`、`remote-release-verify.txt`）。GitHub 附件名为
  `KnowledgeHub-2.0.44-macOS.dmg` 与 `kb-agent_2.0.44_all.fpk`，大小与本地一致。
- 发布上传说明：`kb_release.py` 前几次遇到代理短暂 HTTP 0（`建发行版失败 HTTP 0`），
  随后重试成功；最终用 GitHub/Gitee API 逐个核对附件和 tag 状态（`remote-release-verify.txt`），
  `kb_download_page.py --check` 通过；`docs/下载.md` 已更新到 2.0.44（提交 `a2c45a824`）。
- 远端 main 在发布提交后包含下载页提交 `a2c45a824`；tag `v2.0.44` 仍固定指发布提交。

## 本机官方自升级

- POST `/api/update/check`（带 `X-Requested-With: kb-update`）→ `update_available`：
  current=2.0.43 / latest=2.0.44 / can_apply=true（`update-status-after-check.json`）。
- POST `/api/update/apply` `{confirm:true}` → 操作 **`20261227-002720-91a2f6`**，`from_version=2.0.43`、
  `target_version=2.0.44`（`apply-response.json`）。
- 约 1 分钟后 `/api/about` = `2.0.44` / `4c8b753a60003e5c2760a18bcae21727def05f44`
  （`post-about.json`）；`/api/health` = `ok / 2.0.44`（`post-health.json`）；
  再查更新 `up_to_date / can_apply=false`（`post-update-check-status.json`）。
- 三处壳 SHA-256 全部 `cc74c626…`：`/Applications/知识中枢.app/Contents/MacOS/知识中枢`、
  `~/Library/Application Support/知识中枢/mac/KBShell`、仓库 `mac/KBShell`
  （`launcher-hashes-after.txt`）。

## 升级后生产读回（2026-12-27 00:28:50）

- `app.log`：`00:28:09 编译信号监视线程已启动（KB_COMPILE_KICK_WATCH=1）`；
  `00:28:24 检测到 .compile_kick，启动 night_run.sh`。
- `night.log`：`00:28:24 [START] ... 夜间批=50`；`00:28:28 === 夜间编译开始 W0/1 ... 待编译=50 已编译=7`；
  `00:28:44 [1/50] ✓ 附件1数据同步与调度建设项目可研报告.docx`；
  `00:28:49 [2/50] ✓ 附件2网络安全和信息化项目费用编制.docx`。
- 进程：`night_run.sh` 与 `night_worker.py 50 60` 正在运行（随 app 启动，退出时清理锁）。
- `/api/ingest/progress`：`compile={compiled:8, backlog:230, total:238, percent:3.36, running:true}`；
  **不再是 7/7=100%**；`/api/docs?status=pending` 返回 counts `completed=239, pending=0, failed=0`。
  记录：`auto-compile-after-upgrade.txt`。
- 说明：`backlog=230` 是 night_worker 口径（含 `.doc/.wps` 等）与 fast_compile 的 222 不同，
  不是 bug；`total=238` 因 0 字节等不计。自动编译正在按既有设置（enable_night=true，
  50 篇/批，18:00–08:30）处理 222+ 积压，并非本轮手工全量编译。

## 未做 / 边界

- **A-10 Windows 原生安装包/桌面壳/安装器/真机验收仍未做**；本轮是代码层 + 模拟导入 +
  单元测试，不写成 Windows 可用。S-653（upload kick `/bin/bash`）未修，属 A-10。
- S-646（74 处文本 open 默认编码）、S-647（其余 Windows relpath/venv 路径）只登记未修；
  QA 未列风险（native.py `'/'` 前缀、selected_files Linux fd API、self_update bash 重启）
  归 A-10。
- 未重跑全页 UI 审计（本轮无 UI 改动）；2.0.42/2.0.43 的 48 项 quick 通过仍有效，
  不宣称 2.0.44 新 UI 审计通过。
- 未改 NAS/Hnas；未触碰用户待决 A-01/A-03/A-06/A-07/A-09/A-12、A-13。
- 自动编译会在用户已设的夜间窗口继续运行；若要停下，可在设置页关闭「知识编译」或
  停掉 `night_run.sh` 进程（本轮不擅自改用户设置）。
