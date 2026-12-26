# 知识中枢 2.0.53 发布与本机升级证据（S-667 / S-668）

日期：2026-12-27 03:22–03:49（Asia/Shanghai）。基线 2.0.52（`d803a25a8`，tag `v2.0.52`）。

- 代码提交 **`60ea65d91`**（S-667/S-668 修复与测试）
- 发布提交 **`48e134c8e`**（2.0.53 版本源、CHANGELOG、台账、计划、证据）
- 壳重建提交 **`48ca8d3ba`**（KBShell）
- 文档对齐提交 **`78b08de41`**；tag **`v2.0.53`**（annotated tag 对象
  `bcfa360d65483baffeb179672b386ae3c0f6e442`，peeled commit
  `78b08de41fa1bb5cf0eeaab1fd04275e61c7faac`）

## 本版内容

- **S-667（低，Windows 安装自检，代码层；A-10 未关闭）**：Windows 安装器原来
  只比较 Python 版本 3.12，32 位解释器也会通过并让 `--check` 返回 ok；
  `requirements-windows.txt` 只有 win_amd64 轮子，错位数到 pip 安装才失败。
  新增 `windows/setup.py::python_problem()`，`ensure_python()`、
  `inspect_install()`（`--check`）和 `print_inspect()` 共用同一判断，明确提示
  需要 64 位；新增 `kb-next/tests/product/test_windows_setup_python_s667.py` 3 条。
- **S-668（中，Windows 状态退出码，代码层；A-10 未关闭）**：
  `windows/kbctl.py status()` 在四服务全停或不健康时仍返回 0，而
  `windows/查看状态.cmd` 只在非零时 `pause`，双击后窗口一闪而过。现在任一
  服务不健康或未运行返回 1，全部健康才 0；生命周期测试在 stop 后新增
  `status(...) == 1` 断言。

## 工程验证

- 旧源码 worktree：S-667 三条 **3 failed**、S-668 lifecycle **1 failed**。
- 修复后：`test_windows_kbctl_s661.py` + `test_windows_setup_python_s667.py`
  **12 passed**（1.32s）。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-after-s667-s668`，03:25:08 起）：
  **1563 passed + 180 passed**（72.96s + 2.74s；hv 80s / 0.79GB / 97% 单核，
  退出码 0）；原始日志 `full-check-s667-s668-raw.log`。
- `kb_ver.sh --check` ✓ 2.0.53；`kb_release.py --check-docs` ✓（发布重试前已对齐）；
  打包 integrity OK，DMG 挂载后验签与 KBShell 一致性校验通过。
  详见 `docs/evidence/audit-20261227/s667-s668-windows.md`。

## 构建物

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.53_all.fpk` | 87,613,814 | `cc70cf40c76414000d35caf2d29c53cf9e73c82674faa760f3b86e073797ab9e` |
| `知识中枢-2.0.53-macOS.dmg` | 51,210,988 | `cbf8305da9cbf7c7e41873182481deb758c6412477b34f710aa546723a948d42` |
| `知识中枢-2.0.53-Windows-x64.zip` | 93,281,004 | `c10033f6a38c169178b8b267ea05555430157e48da97966dd21e2c51fd87b4af` |

- KBShell：410,192 B，SHA-256
  `0d147f9040ba0b0f9e373ed15defe00faac55b2bb632f47e5abd33523cfb74d6`；
  仓库、安装副本、`/Applications/知识中枢.app/Contents/MacOS/知识中枢` 三处一致。
- 三包由 `48ca8d3ba` 源码树构建（发布提交 + 壳重建）；Windows zip 用
  `windows/build_zip.py --ref 48ca8d3ba` 生成，93,281,004 B。
- `build-fpk.log`（18s / 0.01GB）、`build-dmg.log`（28s / 0.33GB）、
  `build-windows-zip.log`；日志中的完成与完整性/签名检查均通过。

## 双站发布

- 首轮上传：`hv kb-release-2053` 在 03:29:31 起运行 913s；GitHub DMG 成功，
  FPK 与 Windows zip HTTP 000（curl 900s 超时），Gitee 建版空响应。发行版按
  脚本保护规则保留旧版，未清理；原始记录 `release-upload-hv.txt` /
  `release-upload.log`。
- 分站重试：**Gitee** `kb-release-2053-gitee` 49s 成功，release **1521761**，
  三附件齐全并清理旧 v2.0.52 发行版；**GitHub** `kb-release-2053-github` 45s
  成功，release **498778679**，跳过已有 DMG、补传 FPK 与 Windows zip，
  清理旧 v2.0.52 发行版 `498759559`。
- 公网 HEAD 核对三附件 Content-Length 与本地字节数一致
  （`remote-release-verify.txt`）；双站当前发行版均只有 `v2.0.53`。
- 旧 tag `v2.0.52` 已从本地、Gitee、GitHub 删除；本地与远端只留 `v2.0.53`。
- `docs/下载.md` 已由 `kb_download_page.py` 更新为 2.0.53 三平台表并通过 `--check`。

## 本机官方自升级

- 升级前 `/api/about` = 2.0.52 / `d803a25a851132d1e3d72c78e5161afd0b0d500a`
  （`pre-about.json`、`pre-update-status.json`）。
- `POST /api/update/check` → latest 2.0.53 / `can_apply=true`、mode=archive
  （`update-check-response.json`、`update-available.json`）。
- `POST /api/update/apply {"confirm":true}` → 操作
  **`20261227-034718-c88ce7`**：`state=done`，message「已升级到 2.0.53」
  （`apply-response.json`、`update-status-wait.json`）。
- 升级后 `/api/about` = **2.0.53 / `78b08de41fa1bb5cf0eeaab1fd04275e61c7faac`**，
  `/api/health` status=ok/version=2.0.53；`/api/update/status` 的 check.state 为
  `up_to_date`、`current_version=2.0.53`、`can_apply=false`
  （`post-about.json`、`post-health.json`、`post-update-status.json`）。
- 安装副本 `windows/setup.py`、`windows/kbctl.py`、`config.py`、`CHANGELOG.md`、
  `mac/KBShell` 与主线逐字节一致，`/Applications` 壳二进制与仓库一致
  （`installed-hashes-after.txt`、`installed-hashes-match.txt`）。
- 升级后 `/api/stats`：nodes=1443、edges=6354、docs=239、kpages=299、compiled=237；
  `/api/ingest/progress` compile=237/237、100%、backlog=0（`post-stats.json`、
  `post-ingest-progress.json`）。

## 清理

- `dist/` 只保留 2.0.53 三包（及 Windows `.sha256`）与 `用户手册.pdf`；
  已删 2.0.52 旧包。
- `deploy/.build`、`mac/installer/.build` 与知识根
  `系统数据/update/backups/20261227-034718-c88ce7`（167M）已清空（`cleanup.log`）。

## 边界 / Windows 实机尝试

- **A-10 仍未关闭**：没有 Windows 实机验收，没有 Windows 桌面壳/卸载器/开机启动；
  本版只做代码层修复。Windows 实机尝试启动本机 Parallels Windows 11 时停在
  macOS 摄像头/麦克风/蓝牙隐私授权提示（只可由用户处理），没有取得任何
  Windows 命令输出；强制停止后原挂起内存快照已丢失，磁盘未改。详见
  `docs/evidence/audit-20261227/s667-s668-windows.md`。
- 本版未改 UI 页面（`查看状态.cmd` 未改，只改 `kbctl.py` 退出码），未重跑全页
  UI 审计；NAS/Hnas 未动；A-01/A-03/A-06/A-07/A-09/A-12/A-13 留待用户。
- 工程验证不等于用户个人签收。
