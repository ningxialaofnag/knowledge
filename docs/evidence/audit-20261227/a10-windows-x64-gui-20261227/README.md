# A-10 · 真 x64 Windows 上的 2.0.72 WebView2 桌面壳

时间：2026-12-27（北京时间 19:24–19:39，最终运行）。
版本：2.0.72 正式 Windows ZIP（SHA-256 `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`，
54,223,182 B）；**未改产品代码、未升版本、未重发版**。
结论：在 GitHub 托管 **Windows Server 2022 x64** 上用正式包全新安装，真实的
`windows\kbshell.py`（pywebview + Edge WebView2）窗口成功打开、渲染页面、逐项点击 10 个
导航页、0 条控制台异常；第二次启动退出 0 且仍只有 1 个窗口；`WM_CLOSE` 关闭窗口后
shell 退出 0、四服务端口全部释放。**x64 GUI 桌面壳补验通过**；A-10 仍剩 Windows 10/11
客户端桌面版、第三方杀毒、原生 ARM64/32 位未验收，**A-10 不关闭**。

## 环境与最终运行

| 项 | 实测 |
|---|---|
| 运行 | [52101267296](https://github.com/ningxialaofnag/knowledge/actions/runs/52101267296)（`run_number=5`，job `161102500527`，`conclusion=success`），临时分支 `a10-win-x64-gui-2072` head `a6b984ebd` |
| 运行器 | GitHub 托管 `windows-2022`，`Windows-2022Server-10.0.20348-SP0`，`AMD64`，4 CPU，AVX/AVX2 |
| 用户 / 会话 | `runnervm4wwbs\runneradmin`，`is_admin=true`；`user_interactive=true`，PowerShell 在 **console session 2（Active）**，有 explorer；屏幕 **1024×768** |
| Python | CPython 3.12.10，`sysconfig.get_platform()=win-amd64`，64 位（MSC v.1943） |
| WebView2 | Edge WebView2 Runtime **131.0.2903.86** |
| 发布物 | 从 GitHub release v2.0.72 下载正式 Windows ZIP；下载后复核 SHA-256 与字节数一致；解压到 `D:\a\_temp\kb-a10-x64-gui-2.0.72\app\知识中枢-2.0.72` |
| 安装 | `windows\setup.py --root … --yes --no-start` 全程 787.6 s；`--check --json` 七项全 true、三个 problem 字段为空（见 `runner/precheck.json`、`runner/postcheck.json`） |

只用公开发行物与公开依赖（`actions/setup-python` + 测试侧 `pip install websocket-client`）；
没有配置模型、API Key、用户 token；工作流权限仅 `contents: read`。临时远端分支已删除，
主线不加入 CI 配置。

## 桌面壳验收（`runner/result.json`，`runner/` 为原样上传的证据）

1. **真实窗口壳**：`runtime\venv\Scripts\python.exe windows\kbshell.py --check` →
   `KB_SHELL_CHECK_OK 桌面窗口可启动`（rc=0，`runner/shell-check.log`）。
   以 `pythonw.exe windows\kbshell.py` 启动（与 `windows\启动知识中枢.cmd` 的 `pythonw`
   同一入口；venv 的 `pythonw.exe` 会派生真实解释器子进程）。CDP target 出现在
   `http://127.0.0.1:8765/`，`title=知识中枢`，**32.3 s**（含四服务就绪）。
2. **原生窗口**：`EnumWindows` 实测顶层窗口 `title=知识中枢`、
   `class=WindowsForms10.Window.8.app.0.aec740_r20_ad1`、`visible=true`、`hwnd=1114186`、
   `rect=[78,78,1122,866]`，**owner pid=5720**（是 `shell_pid=5300` 派生出的真实
   pythonw 子进程；见 `shell_process_tree`）。
3. **页面渲染**：`document.title=知识中枢`、`location=…/?page=agent`、`ready=complete`；
   10 个 `.nav-item` 全在（`agent, dash, search, docs, wiki, nebula, conv, eval, settings, env`）。
   `shell-home.png` 是 WebView2 CDP 页面截图（1028×749），`shell-desktop.png` 是
   1024×768 的真实桌面截屏（可见「知识中枢」窗口在桌面上）。页面显示 2.0.72 的智能写作
   首屏，空知识根显示「模型：未配置 / 不可用」「知识库：还是空的」和「第一次使用，三步」。
4. **逐项点击 10 个导航**（`runner/navigation.json`）：全部 `click_error=null`；各页
   `body.innerText` 长度 53/689/271/52/875/52/258/498/563/702；最后一项「运行环境」
   是整页跳转（`onclick=location.href=KB_BASE+'/env'`），落地 `http://127.0.0.1:8765/env`。
   `console_messages=0`、`console_exceptions=0`（`runner/console-errors.txt` 为空文件）。
5. **窗口打开期间**：`/api/health` 三口 + 网关 `/api/about` 全 **200**；`about.version=2.0.72`；
   端口 8765/8766/8770/8771；`kbctl.py status` 退出 0。
6. **单实例**：再启动一次 `kbshell.py` → 该进程退出 **0**；原窗口仍只有 1 个（按进程树
   匹配 `知识中枢` 标题），原 shell 仍存活。见 `windows_after_second_instance=1`、
   `first_shell_alive_after_second=true`。
7. **关闭窗口 → 停四服务**：用 `PostMessageW(hwnd, WM_CLOSE)` 模拟点窗口关闭 →
   `shell_exit_rc=0`、**0.8 s** 退出；四端口逐一探测全部关闭耗时 **8.0 s**；
   `runner/shell.log` 末尾即「停止 gateway / agent / app / api」四行；`tasklist` 查
   `msedgewebview2.exe` 无任务（`runner/webview-processes-after-close.txt`）；
   `shell_log_problem_lines=[]`。
8. 全程 `result.success=true`、`errors=[]`、`elapsed_s=867.9`（含安装 787.6 s）。
   `runner/summary.md` 是工作流 step summary 的原文，`job-log.txt` 是完整 job 日志（其中 3 处 GitHub artifact ID 的纯数字被替换为 `<artifact-id>`：11 位数字会被公开仓库 `scripts/secret_scan.sh` 的手机号正则误判；原值可从上述运行链接核对；`github-actions.json` 同样不带 artifact id）。

## 「1028 宽视口」：前两次失败是脚本断言错，不是产品缺陷

GitHub 运行器的屏幕是 **1024×768**，1280×840 的窗口被 Windows 约束成
**1028×749**（`outerW=1028`）。`templates/main.html` 的响应式设计写明
「平板（901–1180）：侧栏收成 76px 图标栏」（样式在 `static/ui-v2/shell.css`）：此时侧栏
文字标签与版本页脚被 CSS 隐藏，`document.body.innerText` 只剩 **53 字**（10 个
`.nav-item` 仍在 DOM，onclick 正常）。前两次 CI 用「body 里是否含 2.0.72」做验收，因此误报
失败；在隔离 VM 上用 `Emulation.setDeviceMetricsOverride` 实测：1267 宽时 `.side=232px`、
innerText=176 字；1028 宽时 `.side=76px`、innerText=53 字；改回 1280 宽又回到 176 字 —
同一份 2.0.72 代码、无任何页面异常。详见 [`width-diagnostic/viewport-diagnostics.md`](width-diagnostic/viewport-diagnostics.md)
与 `width-diagnostic/wide-1267.png`。验收改为按 `title` + 10 个 `.nav-item` + 侧栏宽度 +
版本 `/api/about=2.0.72` 判断；宽屏（侧栏 >100px）时才要求版本页脚文字。

## 最终运行前的测试脚本修正（全部是验收工具的问题，非产品缺陷）

| 运行 | 结果 | 失败点 / 处置 |
|---|---|---|
| 52095320966 | failure | 在 1028 宽平板布局下断言 `body.innerText` 含 2.0.72，误报「body 不含版本」；改为等 SPA 渲染后按导航项判断 |
| 52096625165 | failure | 同上（加长等待仍无版本文字，因为它是被 CSS 隐藏的）；用隔离 VM 视口仿真确认 901–1180 平板布局来解释 |
| 52098720625 | failure | `no native top-level window for kbshell pid`：venv `pythonw.exe` 派生子 pythonw，真正的窗口属主子进程 5720；改为按进程树匹配窗口 |
| 52100111125 | failure | 在整页点击循环里点「运行环境」触发 `location.href=…/env`，销毁执行上下文报 `Execution context was destroyed`；改为逐项点击、容忍 context destroyed 并重新读取页面状态 |
| 52101267296 | **success** | 最终归档；一次运行完成上述全部验收，从头到尾 15 分钟 |

`python.exe`/`pythonw.exe` 的 venv 启动器会派生子进程是 Windows CPython 的正常行为，
前一轮的 `kbshell` 窗口实际归属也如此；这不是壳的缺陷。

## 边界（A-10 不关闭）

- 这是 **Windows Server 2022 x64**（GitHub 托管），**不是 Windows 10/11 客户端桌面版**；
  也没有在客户端桌面上验收过 WebView2 壳的窗口外观差异。
- **第三方杀毒/SmartScreen** 未验证（早前 Windows Defender 对 2.0.69 ZIP 的 `MpCmdRun`
  扫描 0 威胁，不代表第三方杀毒）。**原生 ARM64 / 32 位**不受支持（安装器按 S-711/S-667 拒绝），
  未做受支持声明。
- 本轮没有重复真实 PaddleOCR/标准用户全新安装（上一轮 `a10-windows-x64-ci-20261227`
  两个作业已在同一 `windows-2022` 镜像通过：管理员 + 临时标准用户 `kbci`，真实 OCR 1/1 命中）；
  本轮只验桌面壳链路，使用全新空知识根，未配置模型。
- 无产品代码改动、无版本变更、NAS/Hnas 未动；主线只提交证据与文档。

## 门禁（本轮文档/证据改动后）

- `PATH="$PWD/venv/bin:$PATH" ./scripts/kb_ver.sh --check` → ✓ 版本一致 2.0.72
- `./venv/bin/python scripts/kb_release.py --check-docs` → ✓ 文档里没有陈旧版本下载链接
- `./venv/bin/python scripts/kb_download_page.py --check-docs` → ✓ 下载页已是最新
- `git diff --check` → 无输出
- `UV_NO_SYNC=1 hv kb-check-a10-x64-gui-final bash kb-next/scripts/check.sh` →
  **1652 + 182 passed**（113 s / 0.94 GB / rc0，`final-gate.log`）
