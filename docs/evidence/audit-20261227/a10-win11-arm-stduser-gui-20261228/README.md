# A-10 · Windows 11 ARM64 客户端桌面：标准非管理员用户 + 2.0.72 WebView2 桌面壳

时间：2026-12-28 01:50–02:09（北京时间；运行 17:51:11Z–18:08:49Z）。
对象：2.0.72 正式 Windows ZIP（`KnowledgeHub-2.0.72-Windows-x64.zip`，54,223,182 B，
SHA-256 `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`）；
**无产品代码、无版本改动、不安装产品到生产、不动生产与 NAS**。

结论：在 GitHub 托管的 **Windows 11 Enterprise ARM64 客户端桌面**（25H2，10.0.26200，
`InstallationType=Client`，ProductType=1，Cobalt 100 4 核，交互会话 2，Prism x64 模拟并
暴露 AVX/AVX2，WebView2 Runtime 159.0.4402.55）上，管理员侧创建临时本地用户 `kbci`
（只属 Users，不是 Administrators），**ZIP 下载/解压、建两个 venv、装依赖与模型、全部自检、
启停四服务，以及用与 `windows\启动知识中枢.cmd` 相同的 `pythonw` 入口启动
`windows\kbshell.py`，全部以 `kbci` 身份执行**：`user=kbci`、`is_admin=false`、
`expected_standard_user=true`；桌面壳真实窗口可见（`WindowsForms10…`，标题「知识中枢」），
CDP 页面渲染、10 个导航页逐项点击无报错、控制台 0 异常；四服务全 200 且 `/api/about`=2.0.72；
第二次启动退出 0 且仍只有 1 个窗口；`WM_CLOSE` 后 shell 退出 0、四端口 8.0 s 内全部释放；
`--check --json` 七项全 true；清理 `REMOVED_USER=True`、`REMOVED_PROFILE=True`、
`CLEANUP_RC=0`、`REMOVE_DIR_RC=0`。**Windows 11 ARM64 客户端桌面上的标准非管理员用户
桌面壳补验通过**（与管理员会话 GUI 轮同一口径）。A-10 仍剩 Windows 10 客户端桌面、
Windows 11 x64 原生客户端桌面、商业杀毒实时防护与 SmartScreen 下载信誉未验收，
**A-10 不关闭**。

## 环境与最终运行

| 项 | 实测 |
|---|---|
| 运行 | [52147896714](https://github.com/ningxialaofnag/knowledge/actions/runs/52147896714)（`run_number=1`，job `161251751445`，`conclusion=success`，17:51:11Z–18:08:49Z，测试 `elapsed_s=790.4`、驱动 `elapsed_s=974.4`），临时分支 `a10-win11-arm-stduser-gui-2072`，head `667055594816527fa707c3dd7ddeaba58ba8e671` |
| 运行器 | GitHub 托管 `windows-11-arm`：Windows 11 Enterprise **25H2** 10.0.26200，ARM64 客户端桌面，Cobalt 100 4 核，交互会话 2；`desktop.json`：进程用户 `runnervm6bgbx\kbci`、`user_interactive=true`、`powershell_session=2`、`explorer` 在 s2、屏幕 1024×768 |
| 解释器 / 运行时 | 官方 `python-3.12.10-amd64.exe` 装的 x64 Python 3.12.10（`win-amd64`、64 位，Prism x64 模拟，AVX/AVX2）；Edge WebView2 Runtime **159.0.4402.55**；测试复制这份 CPython 到 `C:\kbci-a10\python` 供 `kbci` 使用（对应“先准备 64 位 Python 3.12”，不是 Python 安装器流程） |
| 标准用户 | 临时本地账号 `kbci`（只属 Users）；随机密码只在进程内，不写入 artifact、不打印；由 `Start-Process -Credential -LoadUserProfile` 在运行器交互会话 2 内启动子进程 |
| 隔离 | 独立空知识根 `C:\kbci-a10\work\kb-root`、独立程序目录与 `%APPDATA%`、独立模型缓存；未借用管理员的数据或运行目录 |
| 证据 | `standard-user/` 为上传 artifact 内容；`scripts/` 为本次临时分支的脚本与工作流；`job-log.txt` 为全部步骤日志。脱敏（仓库 secret_scan 规则）：`job-log.txt` 的 11 位 Artifact ID 替换为 `<artifact-id>`（被误判成手机号）；`standard-user/listening-ports.txt` 中运行器虚拟网络的 2 个内网 IP 替换为 `<runner-internal-ip-1/2>`；`standard-user/webview2-cmdlines.txt` 中被误判成 10.x IP 的 Windows/WebView 版本串替换为 `<windows-build>` / `<webview-version>`；其余原样 |

只用公开的 2.0.72 发行 ZIP 与公开依赖；测试侧 `pip install websocket-client` 只用于 CDP
读页面。没有配置模型或 API Key、没有用户凭据；工作流权限仅 `contents: read`。临时远端
分支已删除，主线不加入 CI 配置。

## 桌面壳验收（`standard-user/result.json`，`standard-user/` 为原样上传的证据）

1. **身份与安装**：子进程断言 `user=kbci`、`is_admin=false`、`expected_standard_user=true`
   （`environment.json`、`create-user.log`）。全新安装（`setup.py --root … --yes --no-start`）后
   `postcheck_ok=true`、七项 `root/venv/agent_venv/base_deps/ocr/agent_deps/models` 全 true，
   三个 problem 字段为空（`postcheck.json`）。本轮不再重复真实 OCR 入库，见上一轮
   `a10-win11-arm-stduser-20261228/`。
2. **真实窗口壳**：`windows\kbshell.py --check` → `KB_SHELL_CHECK_OK 桌面窗口可启动`（rc=0，
   `shell-check.log`）。以 runtime venv 的 `pythonw.exe` 启动（与
   `windows\启动知识中枢.cmd` 同一入口）。测试专用启动器 `cdp_launch.py` 只在启动前设
   pywebview 自带的 `REMOTE_DEBUGGING_PORT=<动态空闲端口>`，再以 `runpy` 运行原样的
   `windows\kbshell.py`，**不改产品源码与用户配置**。CDP target
   `http://127.0.0.1:8765/?page=agent`（`title=知识中枢`）在 **49.3 s** 出现
   （`cdp_available=true`）。
3. **原生窗口**：`EnumWindows` 实测顶层窗口 `title=知识中枢`、
   `class=WindowsForms10.Window.8.app.0.aec740_r18_ad1`、`visible=true`、`hwnd=131844`、
   `pid=9820`（`shell_pid` 的进程树内）、`rect=[156,156,1200,944]`。
4. **页面渲染**：`document.title=知识中枢`、`location=…/?page=agent`、`ready=complete`；
   10 个 `.nav-item` 全在（`agent, dash, search, docs, wiki, nebula, conv, eval, settings, env`）。
5. **逐项点击导航**：10 个导航项逐个真实点击，全部无 click error，每页 `body_len` ≥ 20
   （`navigation.json`）；控制台 `console_messages=0`、`console_exceptions=0`
   （`console-errors.txt` 为空）。
6. **四服务与单实例**：窗口打开时四服务 `GET /health` 全 200（gateway 为 `/api/about`，
   version 2.0.72）、`kbctl status` rc=0；第二次 `pythonw` 启动退出 0，窗口仍只有 1 个，
   首个 shell 仍存活（`second_instance_rc=0`、`windows_after_second_instance=1`）。
7. **关闭即停服**：对原生窗口 `PostMessage(WM_CLOSE)` 模拟点右上角关闭，shell 在 1.9 s
   内退出 0；四端口（由 `%APPDATA%\知识中枢\服务端口.json` 读出，动态端口）在 8.0 s 内全部
   不再监听；`shell.log` 无 Traceback / 启动失败字样（`shell_log_problem_lines=[]`）。
8. **清理**：`REMOVED_USER=True`、`REMOVED_PROFILE=True`、`CLEANUP_RC=0`、`REMOVE_DIR_RC=0`
   （`cleanup.txt`）；驱动 rc=0。

## 视口与截图说明

- 运行器 1024×768 屏幕把 1280×840 窗口约束为 **1028×749**，应用按设计切到 901–1180 的
  平板布局（76 px 图标栏，首页 `body.innerText` 53 字、无版本页脚，但 10 个导航项全在）；
  与 Windows Server 2022 x64 GUI 轮、管理员会话 ARM 轮诊断一致，不是缺陷。
- `standard-user/shell-home.png` 是 **CDP 截图**：真实渲染的「智能写作」首页，底部可见
  `知识中枢 v2.0.72` 版本页脚。`standard-user/shell-desktop.png` 是整屏截图，里面前台是
  Windows Security 防火墙询问（Python：是否允许在公用/专用网络访问）叠在 OOBE 隐私设置页上，
  **不能当作应用窗口的视觉证据**；窗口本身由 `EnumWindows` 的实测记录与 CDP 截图证明。
- `desktop.json` 中 `qwinsta` 的 console 登录用户是 `runneradmin`（会话 2），`kbci` 不是
  控制台登录用户；它的进程由管理员用 `Start-Process -Credential -LoadUserProfile` 放进
  同一交互会话 2，`user_interactive=true`、窗口在该桌面可见。这验证的是标准非管理员账号的
  权限与桌面壳运行，**不是** `kbci` 独立登录的会话。

## 边界（A-10 仍不关闭）

- 本轮是 **Windows 11 Enterprise ARM64 客户端桌面（25H2）+ Prism x64 模拟**、标准非管理员
  用户 `kbci` 的进程（管理员将其启动在运行器交互会话 2）；**不是** Windows 10 客户端桌面、
  **不是** Windows 11 x64 原生客户端桌面，也不是原生 ARM64 / 32 位支持。
- Python 由测试复制 x64 CPython 到用户可写目录（不是运行 python.org 安装器）；正式发布
  安装包面向“先装 64 位 Python 3.12”。
- **商业杀毒实时防护、SmartScreen 下载信誉拦截**仍未验收。
- 未改产品代码/版本/配置/服务；未动 NAS/Hnas；主线只提交证据与文档。

## 门禁（文档/证据改动后）

- `./scripts/kb_ver.sh --check` → ✓ 版本一致 2.0.72
- `./venv/bin/python scripts/kb_release.py --check-docs` → ✓ 文档里没有陈旧的版本下载链接
- `./venv/bin/python scripts/kb_download_page.py --check-docs` → ✓ 下载页已是最新
- `git diff --check` → 无输出；`bash scripts/secret_scan.sh --staged` → 阻断 0 项
- 完整门禁（hv `kb-check-a10-win11arm-stduser-gui-final`）→ **1662 + 182 passed**（77 s / 峰值 1.11 GB / rc0；`final-gate.log` 为本目录 hv 日志副本）
