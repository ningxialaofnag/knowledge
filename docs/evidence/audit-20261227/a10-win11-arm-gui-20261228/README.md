# A-10 · Windows 11 ARM64 客户端桌面上的 2.0.72 WebView2 桌面壳

时间：2026-12-28 00:45–00:59（北京时间；运行 16:45:40Z–16:59:15Z，最终运行）。
对象：2.0.72 正式 Windows ZIP（`KnowledgeHub-2.0.72-Windows-x64.zip`，54,223,182 B，
SHA-256 `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`）；
**无产品代码、无版本改动、不安装产品到生产、不动生产与 NAS**。

结论：在 GitHub 托管的 **Windows 11 Enterprise ARM64 客户端桌面**（25H2，10.0.26200，
`InstallationType=Client`，交互会话 2，Prism x64 模拟并暴露 AVX/AVX2，WebView2 Runtime
159.0.4402.55）上用官方 ZIP 全新安装 2.0.72，再用与 `windows\启动知识中枢.cmd` 相同的
`pythonw` 入口启动 `windows\kbshell.py`：**pywebview + Edge WebView2 真实窗口出现**
（可见、标题「知识中枢」、`WindowsForms10…` 类、pid 在 shell 进程树内），CDP 读到
`title=知识中枢` 且 10 个 `.nav-item` 全在，逐项点击 10 个导航页均无报错、控制台 0 异常；
四服务全 200 且 `/api/about`=2.0.72；第二次启动退出 0 且仍只有 1 个窗口；`WM_CLOSE`
关闭后 shell 退出 0、四端口全部释放。**ARM 客户端镜像上的 WebView2 桌面壳补验通过**
（与 Windows Server 2022 x64 GUI 轮同一口径）。A-10 仍剩 Windows 10 客户端桌面、
Windows 11 x64 原生客户端桌面、商业杀毒实时防护与 SmartScreen 下载信誉未验收，
**A-10 不关闭**。

## 环境与最终运行

| 项 | 实测 |
|---|---|
| 运行 | [52139834523](https://github.com/ningxialaofnag/knowledge/actions/runs/52139834523)（`run_number=3`，job `161225940574`，`conclusion=success`，16:45:40Z–16:59:15Z，`elapsed_s=731.0`），临时分支 `a10-win11-arm-gui-2072`，head `76e7ca3e6bc0ab72e706a86a547b7d9c3065bfb9` |
| 运行器 | GitHub 托管 `windows-11-arm`：Windows 11 Enterprise **25H2** 10.0.26200，ARM64 客户端桌面，Cobalt 100 4 核，交互会话 2（`user_interactive=true`、`explorer` 在 s2、屏幕 1024×768、`runneradmin`、`is_admin=true`） |
| 解释器 / 运行时 | 官方 `python-3.12.10-amd64.exe` 装的 x64 Python 3.12.10（`win-amd64`、64 位，Prism x64 模拟，AVX/AVX2）；Edge WebView2 Runtime **159.0.4402.55**（`C:\Program Files (x86)\Microsoft\EdgeWebView\Application` 下） |
| 安装 | 正式 ZIP 解压后 `windows\setup.py --root <空知识根> --yes --no-start` 全新安装；`--check --json` 七项全 `true`、三个 problem 字段为空（`runner/postcheck.json`） |
| 证据 | `runner/` 为上传 artifact 内容；`scripts/` 为本次临时分支的脚本与工作流；`first-attempt/` 为第一次失败的摘要产物（测试侧问题，见下）；`job-log.txt` 为全部步骤日志。脱敏（仓库 secret_scan 规则）：`job-log.txt` 里 upload-artifact 的 11 位 Artifact ID 替换为 `<artifact-id>`；`runner/webview2-cmdlines.txt` 只保留本应用 `pythonw` 相关的两行（去掉系统 SearchHost 组件行，其 User-Agent 版本串会误触内网 IP 规则）；`runner/listening-ports.txt` 中两条运行器内网监听地址替换为 `<private-ip>`（保留 `127.0.0.1` 行） |

只用公开的 2.0.72 发行 ZIP 与公开依赖；测试侧 `pip install websocket-client` 只用于 CDP
读页面。没有配置模型或 API Key、没有用户凭据；工作流权限仅 `contents: read`。临时远端
分支已删除，主线不加入 CI 配置。

## 桌面壳验收（`runner/result.json`，`runner/` 为原样上传的证据）

1. **真实窗口壳**：`windows\kbshell.py --check` → `KB_SHELL_CHECK_OK 桌面窗口可启动`（rc=0，
   `runner/shell-check.log`）。以 runtime venv 的 `pythonw.exe` 启动（与
   `windows\启动知识中枢.cmd` 同一入口；venv 的 `pythonw.exe` 派生真实解释器子进程）。
   测试专用启动器 `cdp_launch.py` 只在启动前设 pywebview 自带的
   `REMOTE_DEBUGGING_PORT=<动态空闲端口 54450>`，再以 `runpy` 运行原样的
   `windows\kbshell.py`，**不改产品源码与用户配置**。CDP target
   `http://127.0.0.1:8765/?page=agent`（`title=知识中枢`）在 **45.9 s** 出现
   （`cdp_available=true`）。
2. **原生窗口**：`EnumWindows` 实测顶层窗口 `title=知识中枢`、
   `class=WindowsForms10.Window.8.app.0.aec740_r18_ad1`、`visible=true`、`hwnd=131850`、
   `pid=5148`（`shell_pid=9112` 的进程树内）、`rect=[26,26,1070,814]`。
3. **页面渲染**：`document.title=知识中枢`、`location=…/?page=agent`、`ready=complete`；
   10 个 `.nav-item` 全在（`agent, dash, search, docs, wiki, nebula, conv, eval, settings, env`）。
4. **逐项点击导航**：10 个导航项逐个真实点击，全部无 click error，每页 `body_len` ≥ 20
   （`navigation.json`；最后一页「运行环境」是整页跳转 `…/env`）；控制台
   `console_messages=0`、`console_exceptions=0`（`console-errors.txt` 为空）。
5. **四服务与单实例**：窗口打开时四服务 `GET /health` 全 200（gateway 为 `/api/about`，
   version 2.0.72）、`kbctl status` rc=0；第二次 `pythonw` 启动退出 0，窗口仍只有 1 个，
   首个 shell 仍存活（`second_instance_rc=0`、`windows_after_second_instance=1`）。
6. **关闭即停服**：对原生窗口 `PostMessage(WM_CLOSE)` 模拟点右上角关闭，shell 在 1.7 s
   内退出 0；四端口（8765/8766/8770/8771）在 8.0 s 内全部不再监听；
   `shell.log` 无 Traceback / 启动失败字样（`shell.log_problem_lines=[]`）。

## 首轮测试侧失败与修正（非产品缺陷）

- 第 1 次运行 [52136966038](https://github.com/ningxialaofnag/knowledge/actions/runs/52136966038)
  （`run_number=2`，head `eda432cc5`，`failure`，`elapsed_s=1139.8`）：`kbshell --check`
  已通过、页面也已加载（`service-logs/agent.log` 出现 `GET /writing`、静态资源与 API 请求），
  但用进程环境变量 `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9223`
  时 CDP 端口在 480 s 内始终未监听（`WinError 10061`），脚本超时失败。
- 修正（只改测试工具）：改用 pywebview 自身的 `REMOTE_DEBUGGING_PORT` 设置（写入 WebView2 的
  `CreationProperties.AdditionalBrowserArguments`）并把端口改为运行时动态空闲端口 54450；
  同时在失败路径采集 WebView2 进程命令行、监听端口、窗口列表与桌面截图。
  第 2 次运行一次成功（731.0 s，`errors=[]`）。成功运行的 `runner/webview2-cmdlines.txt` 中，
  本应用 WebView2 进程命令行可见
  `--user-data-dir="…\AppData\Roaming\知识中枢\WebView2\EBWebView"` 与
  `--remote-debugging-port=54450`。首轮产物在 `first-attempt/`。
- 未进一步定位环境变量方式未生效的原因（WebView2 159 下 env 与 `CreationProperties`
  的合并行为或端口占用），不影响产品代码与结论。

## 视口与截图说明

- 运行器 1024×768 屏幕把 1280×840 窗口约束为 **1028×749**，应用按设计切到 901–1180 的
  平板布局（76 px 图标栏，首页 `body.innerText` 53 字、无版本页脚，但 10 个导航项全在）；
  与 Windows Server 2022 x64 GUI 轮诊断一致，不是缺陷。
- `runner/shell-home.png` 是 **CDP 截图**：真实渲染的「智能写作」首页，底部可见
  `知识中枢 v2.0.72` 版本页脚。`runner/shell-desktop.png` 是整屏截图，里面前台是
  Windows Security 防火墙询问（Python：是否允许在公用/专用网络访问）叠在 OOBE 隐私设置页上，
  **不能当作应用窗口的视觉证据**；窗口本身由 `EnumWindows` 的实测记录与 CDP 截图证明。

## 边界（A-10 仍不关闭）

- 本轮是 **Windows 11 Enterprise ARM64 客户端桌面（25H2）+ Prism x64 模拟**、管理员
  `runneradmin` 的交互会话；**不是** Windows 10 客户端桌面、**不是** Windows 11 x64 原生
  客户端桌面，也不是原生 ARM64 / 32 位支持；未验标准非管理员用户在本镜像上的桌面壳。
- 只验证桌面壳与四服务生命周期；**商业杀毒实时防护、SmartScreen 下载信誉拦截**仍未验收。
- 未改产品代码/版本/配置/服务；未动 NAS/Hnas；主线只提交证据与文档。

## 门禁（文档/证据改动后）

- `./scripts/kb_ver.sh --check` → ✓ 版本一致 2.0.72
- `./venv/bin/python scripts/kb_release.py --check-docs` → ✓ 文档里没有陈旧的版本下载链接
- `./venv/bin/python scripts/kb_download_page.py --check-docs` → ✓ 下载页已是最新
- `git diff --check` → 无输出；`bash scripts/secret_scan.sh` → 阻断 0 项
- 完整门禁（hv `kb-check-a10-win11arm-gui-final`）→ **1660 + 182 passed**（73 s / 1.00 GB / rc0；`final-gate.log` 为本目录 hv 日志副本）。
