# A-10 · Windows 11 ARM64 客户端桌面：官方 `.cmd` 安装/启动入口补验（PATH `python` 回退分支 + 标准非管理员用户）

时间：2026-12-28 04:26–04:44（北京时间；运行 20:26:01Z–20:44:09Z）。
对象：2.0.72 正式 Windows ZIP（`KnowledgeHub-2.0.72-Windows-x64.zip`，54,223,182 B，
SHA-256 `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`）；
**无产品代码、无版本改动、不安装产品到生产、不动生产与 NAS**。

结论：上一轮（[`a10-win11-arm-cmd-entry-20261228/`](../a10-win11-arm-cmd-entry-20261228/README.md)）
只走了 python.org 默认安装带的 `py -3.12` 分支、且只验了管理员 `runneradmin`。本轮在同一类
GitHub 托管 **Windows 11 Enterprise ARM64 客户端桌面**（25H2，10.0.26200，`InstallationType=Client`、
ProductType=1、交互会话 2、Prism x64 模拟、AVX/AVX2）上并行补两条：
① **管理员下 `安装知识中枢.cmd` 的 PATH `python` 回退分支**（`py -3.12` 探测 rc=1 → 分支 `python`，
`python` = `C:\kbpy312x64\python.exe` 3.12.10 `win-amd64`）：安装 rc=0（626.4 s）、`postcheck` ok=true 七项全 true；
② **标准非管理员用户 `kbci`（`is_admin=false`、`expected_standard_user=true`）下** 同一 `.cmd` 入口
（`python` = `C:\kbci-a10\python\python.exe` 3.12.10 `win-amd64`）：安装 rc=0（765.9 s）、`postcheck` ok=true 七项全 true。
两侧随后都执行 `windows\启动知识中枢.cmd`（rc=0）→ 各出现 **1 个可见原生窗口**（标题 `知识中枢`、
类 `WindowsForms10.Window.8.app.0.aec740_r18_ad1`）+ 四服务全 200、`/api/about`=2.0.72；对该窗口发
**WM_CLOSE** 后分别 **10.5 s / 10.2 s** 内核与四服务全部退出、四端口全关。
**官方 `.cmd` 安装/启动入口的 PATH `python` 回退分支与标准非管理员用户路径均补验通过**。
A-10 仍剩 Windows 10 客户端桌面、Windows 11 x64 原生客户端桌面、商业杀毒实时防护与 SmartScreen 下载信誉未验收，**A-10 不关闭**。

## 环境与最终运行

| 项 | 实测 |
|---|---|
| 运行 | [52166687067](https://github.com/ningxialaofnag/knowledge/actions/runs/52166687067)（`run_number=1`，`conclusion=success`，20:26:01Z–20:44:09Z），临时分支 `a10-win11-arm-cmd-entry2-2072`（head `fc072c1c4`，运行后已删除） |
| 作业 | `python-fallback`（`161311938913`，success，20:26:03Z–20:39:41Z，测试 `elapsed_s=732.8`、`errors=[]`）；`standard-user`（`161311939267`，success，20:26:03Z–20:44:08Z，测试 `elapsed_s=861.0`、`errors=[]`，admin 侧驱动 `elapsed_s=1026.1`） |
| 运行器 | GitHub 托管 `windows-11-arm`：Windows 11 Enterprise **25H2** 10.0.26200，ARM64 客户端桌面，交互会话 2，Prism x64 模拟并暴露 AVX/AVX2 |
| Python | 两作业均用官方 `python-3.12.10-amd64.exe` 按 `/quiet InstallAllUsers=1 PrependPath=0 Include_launcher=0 Include_test=0 TargetDir=C:\kbpy312x64 Shortcuts=0` 安装；标准用户作业把该 x64 CPython 复制到 `C:\kbci-a10\python` 供 `kbci` 使用 |
| 解释器分支 | 两作业 `py_launcher_probe_rc=1` → `interpreter_branch=python`；`python_probe_rc=0`，实测 `python` 分别是 `C:\kbpy312x64\python.exe` / `C:\kbci-a10\python\python.exe`，均 `3.12.10 … 64 bit (AMD64)`、`win-amd64` |
| 知识根指针 | 管理员 `C:\Users\runneradmin\AppData\Roaming\知识中枢\知识存储位置.txt`；标准用户 `C:\Users\kbci\AppData\Roaming\知识中枢\知识存储位置.txt`；两侧 `pointer_after_install_points_to_root=true` |

## 入口验收（`fallback/result.json`、`standard-user/result.json`）

| 断言 | 管理员 `python-fallback`（`fallback/`） | 标准用户 `standard-user`（`standard-user/`） |
|---|---|---|
| 身份 | `runneradmin`，`is_admin=true` | `kbci`，`is_admin=false`、`expected_standard_user=true`，会话 2 |
| 安装入口 | `windows\安装知识中枢.cmd --root <空知识根> --yes --no-start`（`cmd.exe /d /c`）；`install_cmd_rc=0`、`install_cmd_elapsed_s=626.4`、`install_cmd_reported_done=true`，日志末行「安装完成。下次启动可双击：windows\启动知识中枢.cmd」 | 同一入口与参数；`install_cmd_rc=0`、`install_cmd_elapsed_s=765.9`、`install_cmd_reported_done=true`，同末行 |
| 安装后自检 | `postcheck_ok=true`、`steps` 七项（root/venv/agent_venv/base_deps/ocr/agent_deps/models）全 true，`python_platform=win-amd64`，三个 problem 字段为空，`runtime_python_exists=true` | 同左，全 true |
| 启动入口 | `windows\启动知识中枢.cmd`（`cmd.exe /d /c`）；`start_cmd_rc=0`、`start-cmd.log` 为空（`start` 静默启动） | 同左，`start_cmd_rc=0` |
| 窗口 | `kbshell_pids=[7976, 11028]`、`shell_window_count=1`，`shell_window={"hwnd":262338,"title":"知识中枢","class":"WindowsForms10.Window.8.app.0.aec740_r18_ad1","pid":7976,"visible":true,"rect":[156,156,1200,944]}` | `kbshell_pids=[1860, 7460]`、`shell_window_count=1`，`shell_window={"hwnd":131848,"title":"知识中枢","class":"WindowsForms10.Window.8.app.0.aec740_r18_ad1","pid":7460,"visible":true,"rect":[26,26,1070,814]}` |
| 服务 | `ports_open_with_shell` 8765/8766/8770/8771 全 true；`api_health` status=ok、version=2.0.72；`about_version=2.0.72`、`about_ok=true` | 同左，全 true / 2.0.72 |
| 关闭 | 对 `hwnd=262338` 发 WM_CLOSE；`shell_close_to_all_gone_s=10.5`；`ports_open_after_close` 全 false；`kbshell_pids_after_close=[]` | 对 `hwnd=131848` 发 WM_CLOSE；`shell_close_to_all_gone_s=10.2`；端口全 false；`kbshell_pids_after_close=[]` |
| 清理 | `pointer_cleanup_done=true`、`work_dir_removed=false`（测试目录清理时序，一次性 runner） | `pointer_cleanup_done=true`、`work_dir_removed=false`；驱动侧 `REMOVED_USER=True`、`REMOVED_PROFILE=True`、`CLEANUP_RC=0`、`REMOVE_DIR_RC=0` |

## 测试侧说明（非产品缺陷）

- **`py` 不可用的确定性模拟**：镜像可能自带 `py.exe`，仅靠 `Include_launcher=0` 不足以让 `py -3.12` 失败。
  两个作业都在 PATH 最前放了一个测试专用 `py.exe`（复制系统无副作用的 `where.exe` 改名；对它收到的
  `py -3.12 -c "import sys,…"` 参数返回非零），以模拟机器上没有可用 `py` 启动器。`.cmd` 首行
  `py -3.12 -c "import sys" >nul 2>nul && set "PYCMD=py -3.12"` 因此失败并走 `python` 回退分支。
  没有改产品文件或系统文件；这是**模拟 `py` 不可用**，不是「该镜像真实缺 `py`」。
- 探测方式：驱动把 `py …` / `python …` 写进临时 `.cmd` 用 `cmd.exe /d /c` 执行，与官方 `.cmd` 的
  `cmd.exe` 搜索顺序（当前目录 → PATH → PATHEXT）一致，而不是用 `CreateProcess` 的顺序。
- 标准用户的 Python 是管理员把 runner 的 x64 CPython 3.12.10 复制到 `C:\kbci-a10\python` 使用
  （不是以标准用户身份运行 Python 安装器）；`kbci` 由管理员用
  `Start-Process -Credential -LoadUserProfile` 放进运行器交互会话 2（不是独立控制台登录）。
- 驱动在 `finally` 里停服务、尝试删除测试目录（`work_dir_removed=false`，与上一轮同属测试侧清理时序；
  runner 为一次性环境）并清掉测试指针。

## 边界

- 仍是 **Windows 11 Enterprise ARM64 客户端桌面 25H2 + Prism x64 模拟**，**不是** Windows 10 客户端桌面、
  **不是** Windows 11 x64 原生客户端桌面，也不是原生 ARM64 / 32 位支持；
  **商业杀毒实时防护、SmartScreen 下载信誉拦截**仍未验收，**A-10 不关闭**。
- 两作业都走的是 `安装知识中枢.cmd` 的 `python` 回退分支（管理员、标准用户各一次）；`py -3.12` 分支见上一轮
  `a10-win11-arm-cmd-entry-20261228/`（仅管理员）。`启动知识中枢.cmd` 的窗口断言只覆盖「能拉起真实窗口 +
  四服务 + WM_CLOSE 全停」；10 个导航页、控制台 0 异常、单实例等见既有 GUI 证据。
- 测试脚本是临时分支 `.github/ci/` 的 CI 代码，**不改产品源码**；`scripts/` 为最终提交 `fc072c1c4` 的提取。
- 未改产品代码/版本/配置/服务；未动 NAS/Hnas；主线只提交证据与文档。

## 门禁（文档/证据改动后）

- `./scripts/kb_ver.sh --check` → ✓ 版本一致 2.0.72
- `./venv/bin/python scripts/kb_release.py --check-docs` → ✓ 文档里没有陈旧的版本下载链接
- `./venv/bin/python scripts/kb_download_page.py --check-docs` → ✓ 下载页已是最新
- `git diff --check` → 无输出；`bash scripts/secret_scan.sh --staged` → 阻断 0 项
- 完整门禁（hv `kb-check-a10-win11arm-cmd-entry2-final`）→ **1662 + 182 passed**（84 s / 峰值 1.05 GB / rc0；`final-gate.log` 为本目录 hv 日志副本）
