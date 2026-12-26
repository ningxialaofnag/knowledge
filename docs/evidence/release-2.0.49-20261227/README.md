# 知识中枢 2.0.49 发布与本机升级证据（S-657–S-660）

日期：2026-12-27 02:00–02:10（Asia/Shanghai）；基线 2.0.48（`f308e52ac`）。
代码+版本提交 `0fea1257a`，通用壳提交 `3954689c4`，tag `v2.0.49`（指向 `3954689c4`）。
台账 S-657–S-660；上一版证据见 `docs/evidence/release-2.0.48-20261227/`。
注释 tag 对象为 `d6e28eb4ab174425559751b26cf2e71228fd2ca2`。

## 本轮修法

- **S-657（Windows Box，中）**：Box 内 read/glob/grep 的路径边界原用
  `path.startswith(allowed_root + '/')`，Windows 反斜杠路径会把合法工作区文件判成越界。
  三处脚本改用 Box 环境 `os.path.abspath + normcase + os.sep` 的 `_kb_path_allowed`。
- **S-658（Windows，高，代码层）**：app 的任务/刷新 6 处、`update_engine._launch_detached`
  1 处、kb-next `dirsync` 1 处给 Popen 传 `start_new_session=True`；Windows 上该参数
  会直接 ValueError。新增 `rag_utils.detached_process_kwargs()`：POSIX 保持
  `start_new_session`，Windows 用 `DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP`。
- **S-659（Windows/macOS，中，代码层）**：`stability._pid_of` 直接读 `/proc`，没有 `/proc`
  就崩；Windows 没有 `os.statvfs`。无 `/proc` 时返回 None，pid 文件兜底改用跨平台
  `rag_utils.pid_alive`；磁盘空闲改 `shutil.disk_usage`。
- **S-660（测试门禁，低）**：S-653 回归测试的局部 import 被 ruff I001 拦下，
  完整 `check.sh` 会在测试前退出；只调整该测试 import 分组。
- 版本全源升 2.0.49，CHANGELOG、README、README.en、docs/README、用户手册、说明书、
  技术架构、macOS/飞牛 NAS 安装说明对齐；重建通用壳并构建 FPK/DMG。无 UI 改动，
  未重跑全页 UI 审计。

## 测试与门禁

- S-657 新增 3 条、S-658 新增 4 条、S-659 新增 2 条回归全部通过；
  `ruff` 与 `py_compile` 通过；SDK `test_windows_workspace_operations.py` **11 passed**。
- 完整 `kb-next/scripts/check.sh`：**1534 passed + 180 passed**
  （75.77s + 3.63s，峰值 0.81GB，rc=0；`full-check.log`、`full-check.hv.txt`）。
  该完整命令包含 compileall、ruff、产品/原生 Agent 与 kb_core 测试；此前缺失的 ruff 步骤
  由 S-660 恢复。
- `./scripts/kb_ver.sh --check` 2.0.49；`deploy/check_release_integrity.sh . source` rc=0；
  `scripts/secret_scan.sh` 阻断 0 / 提示 2（`integrity.txt`、`secret-scan.txt`）；
  `git diff --check` 无输出。
- Windows 部分仍是代码层/模拟验证：没有 Windows 实机、安装包、桌面壳或安装器。

## 发布物

- FPK：`kb-agent_2.0.49_all.fpk`，**87,596,163 B**，SHA-256
  `451509d39dfc1ca75ed9cb864104f48f7e38da843402abf32e97aec15b54afdd`。
- DMG：`知识中枢-2.0.49-macOS.dmg`，**53,335,555 B**，SHA-256
  `2edd2d412eb8bb26df0a9f5833378c6c3114c7dc9b0ec7c933523eddf44e30b2`。
- KBShell：**410,192 B**，SHA-256
  `714a836666910bbff1581debe43f6842c31366d7615919232c7814c40efd4788`；
  app 可执行文件、Support/mac/KBShell、仓库 `mac/KBShell` 三处一致。
- GitHub release **498705063**（v2.0.49）附件
  `kb-agent_2.0.49_all.fpk` 87,596,163 B、`KnowledgeHub-2.0.49-macOS.dmg` 53,335,555 B；
  Gitee release **1521571**（v2.0.49）有 FPK、DMG 和两个源码包。两站发行版列表均只剩
  v2.0.49，旧 v2.0.48 发行版已清，旧 v2.0.48 tag 已从本地、Gitee、GitHub 删除
  （`remote-release-verify.txt`、`delete-old-tags.log`）。
- **GitHub 首次 FPK 上传失败**：`upload.log` 显示 DMG 成功、FPK HTTP 000；02:04:30 重跑，
  跳过已有 DMG，FPK 上传成功并完成旧版清理（`upload-attempt2.log`）。
- 下载页已由 `scripts/kb_download_page.py` 重生成；Gitee HEAD 的 Content-Length
  87,596,163 / 53,335,555 与本地一致（`gitee-download-headers.txt`）。

## 本机官方自升级

- 升级前 `/api/about` = 2.0.48 / `f308e52ac7b638e00ad5cb4579cdf76e079a7dba`；
  `/api/health` ok（`pre-about.json`、`pre-health.json`、`pre-update-status.json`）。
- `POST /api/update/check`（`X-Requested-With: kb-update`）后，更新状态报
  `update_available`，latest 2.0.49 / remote `3954689c4d2f...` / can_apply=true。
- `POST /api/update/apply {"confirm":true}` → 操作 **`20261227-020543-be597e`**，
  from 2.0.48 / target 2.0.49，状态 `done`（`apply-response.json`、`update-status-wait.json`）。
- 升级后 `/api/about` = **2.0.49 / 3954689c4d2f574feb3b396b40563e780f4e3d43**；
  `/api/health` = ok / 2.0.49；更新检查 `up_to_date`、`can_apply=false`。
- 三处壳均为 `714a8366…`；安装运行副本 `rag_utils.py`、`stability.py`、`app.py`、
  `update_engine.py`、kb-next `rag_utils.py`/`dirsync.py`/`native.py` 与主线 SHA-256 一致
  （`launcher-code-hashes-after.txt`）。
- 升级后 `/api/ingest/progress` compile = **237/237、backlog 0、100%**，`running=true`
  表示 `knot.py` 仍在生成知识页；本轮未手工发起批量编译。

## 边界

- **A-10 Windows 仍未关闭**：没有 Windows 安装包/桌面壳/安装器，也没有 Windows 实机；
  `self_update._restart_cmd()` 的 Windows 重启入口仍需 Windows 启动器/安装器落地。
- `selected_files.py` 的 Windows 分支由既有 `windows_export_script` 处理，SDK 测试
  11 passed，但仍是本机 SDK 测试，不是 Windows 实机。
- NAS / Hnas 未动；本轮无 UI 改动，沿用 2.0.42/2.0.43 的 quick UI 审计基线。
  工程验证不代表用户个人签收。
