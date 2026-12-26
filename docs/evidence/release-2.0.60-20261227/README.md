# 知识中枢 2.0.60 发布与本机升级证据

日期：2026-12-27 05:35–07:25（Asia/Shanghai）。基线 2.0.59
（`7d1a5751f`，tag `v2.0.59`）。发布提交 **`281427d7c5f28015edc4dcb3d4b018df16e2a717`**，
tag `v2.0.60`（annotated `56031390bd70765420c5e4816247e43d30a91964`）。
`97dac4d0c` 是之后只追加证据文档的提交；`docs/下载.md` 的自动表另在一笔文档提交。

## 本版内容

1. **S-680 Windows WebView2 桌面窗口壳（2.0.60）**：新增 `windows/kbshell.py`，
   用 pywebview + Edge WebView2 打开独立窗口；复用 `kbctl` 四服务契约，关闭窗口默认
   停四服务（`--keep-running` 保留），单实例唤起，缺 WebView2/窗口失败回退浏览器。
   安装器、`启动知识中枢.cmd`、Windows 源码包、第三方告知与 requirements 同步；
   `--check` 检查壳。
2. **S-681 默认端口被占自动换端口（Windows 11 当前用户实测）**：BaiduPinyin 占
   `0.0.0.0:8765`，`gateway.log` `WinError 10013`。`kbctl.py` 新增
   `choose_free_ports/prepare_ports/load_ports`，状态写
   `%APPDATA%\知识中枢\服务端口.json`，start/restart/status/stop/logs、
   kbshell/setup/uninstall 统一读回；显式 `KB_*/RAG_*` 优先。实机四服务
   8766（http）/8767（api）/8770（legacy）/8771（agent），status=0。
3. **S-682 6 个 Windows `.cmd` 统一 CRLF**：Windows 11 当前用户实测 LF-only
   启动器不弹出窗口/报 `'et'`、`'st'`；CRLF 303 B 版本双击成功。新增
   `.gitattributes` `*.cmd text eol=crlf`（`git archive` 产出 CRLF，已验证 zip 内
   303 B/12 个 CRLF），CRLF 回归 1 条。
4. **S-683 Windows 中文程序目录卸载清理**：`DETACHED_PROCESS` 清理 cmd 对 UTF-8
   中文目标路径不可靠（`chcp 65001` 也无效）；脚本改 ASCII 模板，目标经
   CreateProcessW 的 Unicode 环境变量 `KBK_UNINSTALL_TARGET_<n>` 传入；保留
   固定等待 + 4 次 rmdir。实机覆盖修复版后 `APP_GONE_AFTER 21`。
5. **S-684 安装器 WebView2 探测改走旧站 venv**：`setup.py` 由系统 Python 执行，
   直接 import kbshell 会因为没有 pywebview 误判缺 WebView2；新增
   `setup.check_shell_problem()` 用 `layout['venv_python']` 子进程跑
   `kbshell.py --check`，不再在系统 Python import 壳。

## 代码与测试提交

- `f201299fa` S-680
- `1797956ef` 版本与说明 2.0.60
- `250b74241` 重建 2.0.60 通用 macOS 壳
- `7f4cb5dbe` S-681/S-682
- `ba942f643` S-683
- `281427d7c` S-684（发布提交/tag v2.0.60）
- `97dac4d0c` 最终 Windows 包证据

## 工程验证

- Windows 相关 `test_windows_*.py`：**109 passed**（8.20s，
  `docs/evidence/audit-20261227/windows-regressions-2.0.60-final.txt`）。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-2060d`）：**1613 passed + 180
  passed**（117.42s + 2.83s；hv 126s / 0.82GB / 97% 单核；rc=0，
  `full-check-2060d-raw.log`）。此前 2.0.60 版本树（1602+180）、S-681/682 后
  （1609+180）、S-683 后（1610+180）的日志都在 `audit-20261227/`。
- `uv pip compile --python-platform windows --python-version 3.12` 通过：
  pywebview 6.2.1 / pythonnet 3.2.1 / clr-loader 0.3.1 / cffi 2.1.1 等
  （`audit-20261227/windows-pywebview-resolve-2.0.60.txt`）。
- `kb_ver.sh --check` ✓ 2.0.60；`kb_release.py --check-docs` ✓；
  `docs/下载.md` 自动表为三平台 2.0.60（GitHub/Gitee 行齐全）。

## Windows 11 实机（当前用户，不只是 SYSTEM）

- **S-685 更正**：本节的 “x64” 当时按 Python AMD64 写成，实际 VM 是
  **Windows 11 ARM64**（OSArchitecture=ARM 64 位，CPU Apple Silicon ARMv8）上运行
  x64 Python 的模拟层，并非真正 x64 硬件。证据见
  `audit-20261227/windows-vm-test-20261227/s685-architecture.txt`；真正 x64/Windows 10
  仍未验收。
- VM：Parallels `Windows 11`，10.0.22000.2538 ARM64，console session 1，
  用户 `kevinfang4787\kevin`；86/64-bit Python 3.12.10，VC++ 运行库仍在。
- 首次装 2.0.60 初版（S-681 前）暴露 8765 被 BaiduPinyin 占、`WinError 10013`；
  S-681 overlay 后用 8766/8767/8770/8771 四服务全健康。
- 真实 WebView2 窗口：标题「知识中枢」、6 个 `msedgewebview2.exe`、当前用户
  桌面截图（`windows-shell-2.0.60-focused.png`）；`--check` 输出
  `KB_SHELL_CHECK_OK 桌面窗口可启动`。
- 单实例：第二 PID 10132 退出 0、原窗口保留；关闭 `WM_CLOSE` 后窗口 2s 内退出、
  四服务全停（status=1，只余 BaiduPinyin 8765）；`--keep-running` 关闭后四服务
  保持（status=0）再手工 stop。详见
  `audit-20261227/windows-vm-test-20261227/s681-s682-current-user.md`。
- 卸载：S-683 修复版 `--remove-program` 退出 0、21 秒内删程序目录
  `C:\kb60\知识中枢-2.0.60`（父目录只留测试 zip）；S-679 的保留知识根/指针契约
  保留。另一次清理测试 `APP_GONE_AFTER 27`。
- 最终包（`281427d7c` 构建）：干净解压到 `C:\kb60\知识中枢-2.0.60` → setup
  首次运行因测试 harness 自己的 `ErrorActionPreference=Stop` 把 onnxruntime 的
  CPU 告警当终止错误中断（产品异常不是原因；依赖与模型已写入）；改回 Continue
  重跑同一 setup 退出 0，自动打开窗口 PID 10168/hwnd 134140，status 0，
  `final-package-shell-2.0.60.png`。证据 `s684-installer-shell-probe.md`。
- **A-10 仍不关闭**：Windows 10、ARM64/32 位、真实 PaddleOCR 首次模型下载/识别、
  杀毒软件拦截、普通用户完整 GUI 流程未验收；图形安装/卸载向导仍无；
  NAS/Hnas 未动；A-01/A-03/A-06/A-07/A-09/A-12/A-13 未碰。

## 构建物

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.60_all.fpk` | 87,650,066 | `3c55dc4d83b8e5b559c45b36ddf006f1499dd76d58fd872e2ae5c80bc7850ac2` |
| `知识中枢-2.0.60-macOS.dmg` | 53,523,515 | `b31d18bb940cfc64ec974851e44e63f5fcf5fa0bc5962c0261be64ae804c0c95` |
| `知识中枢-2.0.60-Windows-x64.zip` | 94,173,807 | `f7155ed8555f4b944417e6017aa2db68be024766b664c87512d217f1662c8dbe` |

- macOS KBShell：410,192 B，SHA-256
  `5763edc313d4c885d13d514c78629ea9305b21a7b906ad2bfc272b5cdd86ea74`；
  三处（仓库、安装副本、`/Applications/知识中枢.app/Contents/MacOS/知识中枢`）一致。
- 构建命令：`hv kb-build-2060-shell bash mac/installer/build_shell.sh`；
  最终三包分别 `hv kb-build-2060-fpk-final3 bash deploy/build_fpk.sh`、
  `hv kb-build-2060-dmg-final3 bash mac/installer/build.sh`、
  `hv kb-build-2060-win-final3 ./venv/bin/python windows/build_zip.py`。
  构建日志 `build-shell(.raw).log`、`build-*-final3(.raw).log`。

## 双站发布与本机升级

- **Gitee**：发行版 **1521943**，三附件；`release-upload-gitee.log`（Gitee=✓；
  首轮脚本因 GitHub 尚未上传而返回 1，是跨站下载页检查，非 Gitee 上传失败），
  `release-upload-gitee-raw.log`。
- **GitHub**：发行版 **498953022**；首轮 macOS/FPK ✓、Windows zip HTTP 000（943s），
  保留旧发行版；重试 24s 补齐 zip 并清理 v2.0.59，`GitHub=✓，下载页=✓`。
  日志 `release-upload-github*.log` / `*-raw.log`。两站当前只留 v2.0.60；
  本地/Gitee/GitHub tag 也只剩 v2.0.60（v2.0.59 已删）。
- **本机官方自升级**：操作 **`20261227-072025-5945a7`** queued→fetching→updating→
  **done**（`update-final-status.json`），`2026-12-27 07:21:45 已升级到 2.0.60`；
  `/api/about` = 2.0.60 / `281427d7c5f28015edc4dcb3d4b018df16e2a717`；
  `/api/health` ok，nodes 1443 / edges 6354 / docs 239 / kpages 299 / compiled 237；
  `/api/update/status` current=latest=2.0.60、can_apply=false（`post-*.json`）。
  安装副本 `config.py/windows/{kbshell,kbctl,setup,uninstall}.py/
  deploy/requirements-windows.txt/.gitattributes/启动知识中枢.cmd/mac/KBShell`
  与主线逐字节一致（`installed-hashes-check.txt`）。
- **清理**：`dist/` 只留 2.0.60 FPK/DMG/Windows zip + `.sha256` + `用户手册.pdf`；
  `deploy/.build`、`mac/installer/.build` 与知识根升级备份
  `系统数据/update/backups/20261227-072025-5945a7` 已删；本地/Gitee/GitHub 旧
  tag v2.0.59 已删，只留 v2.0.60；两站旧 v2.0.59 发行版由发布脚本清理。
