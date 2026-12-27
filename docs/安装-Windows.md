# 在 Windows 10 / 11 上安装知识中枢

> **当前状态（2.0.72）**：2.0.72 修复安装入口误把原生 ARM64 Python 3.12 当成可用的 Windows x64 Python（S-711；同为 64 位，却到后续的 win_amd64 依赖轮子处才失败）。安装器现在按 `sysconfig.get_platform()` 只接受 `win-amd64`，遇到原生 ARM64 Python 立即明确拒绝并给出 Python 3.12 x64 的安装指引；没有新增 ARM64 支持。2.0.71 的多实例 Plugin Runtime 端口回退（S-710）、2.0.70 的单块精确检索（S-709）修复保留。本机 Parallels 的 Windows 11 ARM64 21H2 + x64 模拟层（Python 3.12.10 AMD64，无 AVX）已用标准非管理员临时用户、独立知识根走通上传、自动入库、检索、编译、知识页、Wiki 与带工具问答；该验收是已安装程序 + 本机测试配置，不是标准用户全新安装。2026-12-27 后续在 GitHub 托管 Windows Server 2022 x64（AVX/AVX2、Python 3.12.10 win-amd64）用 2.0.72 正式 ZIP 补验：管理员与临时标准非管理员用户（`is_admin=false`）各自从空知识根全新安装通过，`--check` 七项全绿，真实 PaddleOCR 识别仅图像 PDF（文本层 0 字）为 1 块并可精确检索，四服务健康。同一 Windows Server 2022 x64 运行器上又用正式 ZIP 验了 `windows\kbshell.py` 的 WebView2 桌面壳（真实 pywebview 窗口、10 个导航页点击、0 控制台异常、第二次启动退出 0 只保留一个窗口、WM_CLOSE 后 shell 退出 0 且四服务端口全部释放），至此 x64 上的 GUI 桌面壳也已验。另用第三方开源引擎 ClamAV 1.5.5（签名库已更新）扫描正式 ZIP 与解压后全部文件，**感染 0**，见 `docs/evidence/audit-20261227/a10-windows-x64-clamav-20261227/`；之后又在 GitHub 托管 **Windows 11 Enterprise ARM64 客户端桌面**（25H2，Prism x64 模拟，AVX/AVX2；官方 x64 Python 3.12.10 `win-amd64`）用同一 2.0.72 正式 ZIP 全新安装通过：`--check` 七项全 true，真实 PaddleOCR 把仅图像 PDF（文本层 0 字）识别为 1 块、81.8 s 入库并经网关精确检索命中，四服务 200（`docs/evidence/audit-20261227/a10-windows-11-arm-client-20261227/`）。仍未验收的是 Windows 10 客户端桌面、Windows 11 x64 原生客户端桌面、原生 ARM64/32 位与商业杀毒/SmartScreen，Windows 专项（A-10）不关闭。记录见 `docs/evidence/audit-20261227/a10-windows-x64-ci-20261227/`、`a10-windows-x64-gui-20261227/`、`s711-windows-arm64-python-arch/`、`a10-win-standard-user-fullflow-20261227/`、`a10-windows-11-arm-client-20261227/` 与 `a10-win-standard-user-20261227/`。2026-12-28 在同一 Windows 11 ARM64 客户端桌面镜像补验：带互联网标记的官方 `.cmd` 入口弹 `Open File - Security Warning`（Unknown Publisher，取消不运行）；官方 32 位 Python 3.12.10 被安装预检以 rc=1 拒绝（见 `a10-windows-11-arm-smartscreen-20261228/`）。同一镜像的 WebView2 桌面壳也已验：真实窗口、10 个导航页逐项点击、控制台 0 异常、单实例、关闭后四服务全停（见 `a10-win11-arm-gui-20261228/`）。同一镜像上标准非管理员用户 `kbci`（`is_admin=false`）也验了正式 ZIP 全新安装、真实 PaddleOCR（纯图像 PDF → 1 块 → 精确检索）与四服务（见 `a10-win11-arm-stduser-20261228/`）。
> macOS 请看 [安装-macOS.md](安装-macOS.md)，飞牛 NAS 请看 [安装-飞牛NAS.md](安装-飞牛NAS.md)。

## 你需要准备

- Windows 10 / 11 **x64（处理器支持 AVX）**；**不支持原生 ARM64**：原生 ARM64 Python 没有对应依赖轮子，安装器按 S-711 只接受 `win-amd64`。Windows 11 ARM64 上的 x64 模拟层能否运行取决于 Prism 是否暴露 AVX：21H2（如本机 Parallels）没有 AVX，安装器会明确拒绝；**25H2 的 Prism 已支持 AVX/AVX2**，2026-12-27 已在 Windows 11 Enterprise 25H2 ARM64 客户端桌面上用官方 x64 Python 3.12.10 验通 2.0.72 全新安装与真实 PaddleOCR。这只是 x64 模拟层可用的补充证据，不等于原生 ARM64 受支持。
- 64 位 **Python 3.12**（安装时勾选 “Add python.exe to PATH” 更方便）；
  - 官网：<https://www.python.org/downloads/windows/>
- **Microsoft Visual C++ 2015–2022 x64 运行库**：ONNX Runtime 的 Windows 二进制依赖；
  全新 Windows 可能没有它。安装器检测到 `import onnxruntime` 失败时会在下载模型前
  停下，并给出微软下载链接 <https://aka.ms/vs/17/release/vc_redist.x64.exe>；装完后
  重跑安装器会复用已建好的 venv 与模型。运行库安装通常需要管理员，这一步不由安装器
  自动提权。
- 能访问模型站点与 PyPI 镜像的网络；
- 首次安装建议至少 5 GB 可用空间（两个 venv、依赖与模型；PaddleOCR 模型在第一次
  OCR 时另下）；
- 一个用来保存全部知识数据的文件夹（第一次安装会先问）。不要选桌面程序目录本身；
  可以是任意可写磁盘上的文件夹，例如 `D:\知识中枢资料`。

## 下载与首次安装

1. 从 [下载页](下载.md) 下载当前版本的 `知识中枢-<版本>-Windows-x64.zip`。
2. 解压到普通用户可写的位置（不要解压到 `C:\Windows`、`C:\Program Files` 或
   `C:\Program Files (x86)`）。
3. 双击解压目录里的 `windows\安装知识中枢.cmd`。
   > **首次运行提示（Windows 安全警告）**：若 ZIP 从浏览器下载，首次双击 `安装知识中枢.cmd` 或
   > `启动知识中枢.cmd` 时可能弹出 **Open File - Security Warning**（Publisher: Unknown Publisher，
   > Type: Windows Command Script）。核对来源为官方发布页后点 **Run** 继续，点 Cancel/关闭则不运行。
4. 安装器先问 **知识存储目录**，再依次：
   - 建 `runtime\venv`（旧站）与 `runtime\agent-venv`（新智能体）；
   - 装旧站依赖 `deploy\requirements-windows.txt`（含 ONNX 编码器与 PaddleOCR）
     和新智能体依赖 `deploy\requirements-agent.txt`；
   - 下载并校验 ONNX 向量模型与 tokenizer；
   - 做一次实际编码/导入自检（含 Paddle/PaddleOCR 实际 import；无 AVX 会直接报错并停止）；
   - 调 `windows\kbctl.py start` 启动四个本地服务，再打开桌面窗口（WebView2）；
     窗口壳不可用时回退浏览器 `http://127.0.0.1:8765/`。
5. 看到「安装完成」后即可使用；以后双击 `windows\启动知识中枢.cmd` 打开桌面窗口，
   `windows\停止知识中枢.cmd` 停止，`windows\查看状态.cmd` 看四个服务状态。

## Windows 桌面窗口（2.0.60）

- **启动**：`windows\启动知识中枢.cmd` 用 `runtime\venv\Scripts\pythonw.exe` 运行
  `windows\kbshell.py`。它复用 `kbctl.py` 的知识根、端口和四服务契约，服务健康后
  用 pywebview 原生窗口（Edge WebView2）显示实际入口（默认 `http://127.0.0.1:8765/`；
  8765 被输入法、浏览器等其它程序占用时自动选空闲端口，如 8766）。
- **关闭**：关闭窗口默认停止四个本地服务；命令行加 `--keep-running`（例如
  `windows\启动知识中枢.cmd --keep-running`）则保留服务。重复双击只唤起已有窗口，
  不会启动第二套服务；窗口壳自身日志在 `<知识根>\日志\shell.log`。
- **WebView2**：Windows 11 通常已带 Edge WebView2 运行时；缺失时窗口壳会提示并回退
  默认浏览器，也可从 <https://developer.microsoft.com/microsoft-edge/webview2/> 安装。
  只做环境检查：
  `runtime\venv\Scripts\python.exe windows\kbshell.py --check`。
- **端口与批处理**：未显式设置 `KB_HTTP_PORT` / `KB_LEGACY_PORT` / `RAG_API_PORT` /
  `KB_AGENT_PORT` 时，启动会从默认端口起选空闲端口，并把实际端口写入
  `%APPDATA%\知识中枢\服务端口.json`；`status/stop/logs`、窗口壳、安装器、卸载器
  都读同一份；显式端口设置仍优先。`windows\*.cmd` 必须是 CRLF（仓库用
  `.gitattributes` 保证打包为 CRLF）。

## 登录启动与卸载

- **可选登录启动**：安装时可在命令行加 `--autostart`（安装器会透传 `%*` 给
  `windows\setup.py`），或安装后双击 `windows\开机启动.cmd`——不带参数会显示
  当前状态并询问，也可加 `--on` / `--off` / `--status` 直接设置。只写当前用户
  `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 的「知识中枢」值，
  不需要管理员；用 `runtime\venv\Scripts\pythonw.exe` 直接调用
  `windows\kbctl.py start`。`--no-autostart` 关闭它，不动其它启动项。
  **登录启动只拉起四个后台服务，不会自动弹出桌面窗口**；登录后双击
  `windows\启动知识中枢.cmd` 打开窗口（服务已在运行时桌面壳会直接接入）。
- **卸载**：双击 `windows\卸载知识中枢.cmd`。默认停止四个服务、移除登录启动项并
  删除 `runtime\`（两个 venv、模型、缓存）；**知识存储根、其中的知识数据以及应用级
  指针 `%APPDATA%\知识中枢\知识存储位置.txt` 始终保留**。`--keep-runtime` 只停服务
  和清启动项；`--remove-program` 才会在退出后删除整个程序目录，且先核对程序标记、
  拒绝知识根在程序目录里或存在旧 `data/`、`sources/` 数据的目录；不会为卸载删除
  知识根。删除正在使用的 venv 时由退出后的临时 `.cmd` 等待并重试。
  若从较早版本升级后程序目录仍留有 `data/`（2.0.68 不会静默删除旧文件），卸载器会按
  旧布局保护规则拒绝 `--remove-program`；请先确认并备份该目录内容，再由用户处理，
  不会自动删除知识根。2.0.68 新安装与卸载器自身不再在程序目录创建 `data/`。

安装中途失败会保留已完成的步骤：重新双击 `安装知识中枢.cmd` 会跳过已完成项；
旧站和智能体的 pip 日志分别在 `runtime\cache\pip-win-旧站.log` 与
`runtime\cache\pip-win-新智能体.log`，四个服务的日志在所选知识根的 `日志\`（旧布局为
程序目录 `logs\`）。

## 数据放在哪里

- 首次安装选定的目录就是**唯一知识存储根**：原件库、整理库、对话记录、外部采集、
  系统数据、日志与导出都在它下面。
- 应用级指针是 `%APPDATA%\知识中枢\知识存储位置.txt`；服务通过
  `windows\kbctl.py` 读取它。
- 程序目录 `runtime\`（Python 虚拟环境）和 `runtime\models\`（向量模型）是可重建的
  运行环境，不是知识数据；升级只换程序文件，不覆盖它们。

## 当前边界

- **桌面窗口已提供并在 Windows 11 ARM64 的 x64 模拟环境当前用户会话实测**：2.0.60 起入口是 `.cmd` 调
  WebView2 窗口壳；缺 WebView2 时回退浏览器。已有首次安装器、停止/查看状态、可选
  登录启动与卸载脚本，**仍没有图形安装/卸载向导弹窗**；GitHub 托管 Windows 11 Enterprise ARM64 客户端桌面（25H2，Prism x64 模拟，AVX/AVX2）也已验 2.0.72 全新安装、真实 PaddleOCR 与四服务；Windows 11 ARM64 客户端桌面（25H2）另验：带互联网标记（ZoneId=3）的官方 `.cmd` 入口会弹
  `Open File - Security Warning`（Unknown Publisher，取消不运行；无标记对照不弹并执行），官方 32 位
  embeddable Python 3.12.10 被安装预检以 rc=1 拒绝（32 位不受支持）；Windows 10 客户端桌面、
  Windows 11 x64 原生客户端桌面、商业杀毒实时防护与 SmartScreen 下载信誉仍未验收（ClamAV 第三方引擎静默扫描 0 检出）；标准非管理员账户的全新安装已于 2026-12-27
  在 Windows Server 2022 x64 CI 上验过（独立空知识根、`is_admin=false`）；同一 x64 CI 上还验过
  2.0.72 正式包的 WebView2 桌面壳（真实窗口、10 个导航页点击、单实例、关闭后四服务停止）；2026-12-28 又在 GitHub 托管 Windows 11 Enterprise ARM64 客户端桌面（25H2，Prism x64 模拟）上用临时标准非管理员用户 `kbci`（`is_admin=false`）全新安装，并验过该用户下的 WebView2 桌面壳（真实窗口、10 个导航页点击、单实例、关闭后四服务停止）；同一 25H2 客户端镜像上还验过 2.0.72 官方卸载器：`windows\卸载知识中枢.cmd --yes --remove-program` rc=0（1.0 s），四服务全停、HKCU Run 启动项移除、约 11 s 后程序目录删除，知识根（含标记文件与嵌套文件）与指针保留、四端口全关；同一镜像上临时标准非管理员用户 `kbci`（`is_admin=false`）下也验过该官方卸载器：rc=0（1.0 s），四服务全停、该用户 HKCU Run 启动项移除、约 38 s 后程序目录删除，知识根（含标记文件与嵌套文件）与指针保留、四端口全关；2026-12-28 在 GitHub 托管 Windows Server 2022 x64（原生 AMD64）上也验过 2.0.72 官方卸载器：管理员与临时标准非管理员用户 `kbci` 下均 rc=0（0.4 s），四服务全停、HKCU Run 启动项移除、约 8.4 s / 31.4 s 后程序目录删除，知识根（含标记文件与嵌套文件）与指针保留、四端口全关；2026-12-28 同一客户端镜像上官方 `安装知识中枢.cmd`/`启动知识中枢.cmd` 双击入口也端到端验过（`py -3.12` 分支：安装 rc=0（538 s）、postcheck 七项全 true、启动出真实窗口与四服务、WM_CLOSE 后 10.8 s 全停）；2026-12-28 又补验了 PATH `python` 回退分支（管理员与临时标准非管理员用户 `kbci` 各一次：安装 rc=0（626.4 s / 765.9 s）、postcheck 七项全 true、启动出窗口与四服务、WM_CLOSE 后 10.5 s / 10.2 s 全停）；当前用户非提升桌面会话的
  WebView2 日常链路，以及标准用户启动已安装程序、上传、自动入库与精确检索已实测
  （见 `docs/evidence/audit-20261227/s707-s708-windows2068-daily-flow.md`、
  `a10-win-standard-user-20261227/` 和 `a10-win-defender-20261227/`）。
- **需要 Python 3.12 x64**：安装器不会自动下载 Python；Python 不在时 `.cmd` 会给出
  python.org 下载地址。
- 自动升级（源码包模式）会使用 `windows\kbctl.py restart` 重启，并优先比对
  `deploy\requirements-windows.txt`；2.0.60 会把 pywebview / pythonnet / clr-loader
  装入旧站 venv；Windows 11 ARM64 + x64 模拟记录见 2.0.60 发布证据。
- Windows 11 ARM64 的 x64 模拟环境已验证：首次安装（需 VC++ 运行库）、四服务启动/状态/重启、
  `/api/about`、登录启动注册表开关、当前用户 WebView2 窗口显示/单实例/关闭停服务/
  `--keep-running`/8765 被占时自动换端口，且 2.0.61 起服务不再弹黑窗。
  2026-12-27 在 GitHub 托管 Windows Server 2022 x64 上另验：2.0.72 正式 ZIP 的用户级全新安装、
  标准非管理员用户全新安装、真实 PaddleOCR 扫描件识别与检索、四服务全部通过；同一镜像上的
  WebView2 桌面壳（窗口、10 个导航页、单实例、WM_CLOSE 后四服务停止）也已验。
  GitHub 托管 Windows 11 Enterprise ARM64 客户端桌面（25H2，Prism x64 模拟，AVX/AVX2）另验 2.0.72 正式 ZIP 全新安装、真实 PaddleOCR 与四服务通过；同一 Windows 11 ARM64 客户端桌面镜像另验带互联网标记的官方 `.cmd` 入口弹 `Open File - Security Warning`（Unknown Publisher，取消不运行）、官方 32 位 embeddable Python 3.12.10 被安装预检以 rc=1 拒绝（32 位不受支持）；该镜像上的临时标准非管理员用户 `kbci`（`is_admin=false`）全新安装、真实 PaddleOCR、四服务与该用户下的 WebView2 桌面壳也已验（真实窗口、10 个导航页、单实例、关闭后四服务停止）；同一 25H2 客户端镜像上官方卸载器 `--remove-program` 也已验（管理员与标准非管理员用户 `kbci` 下均通过：四服务停、登录启动项移除、程序目录退出后删除，知识根与指针保留）；同一 Windows Server 2022 x64（原生 AMD64）上官方卸载器 `--remove-program` 也已验（管理员与标准非管理员用户下均通过：四服务停、登录启动项移除、程序目录退出后删除，知识根与指针保留）；同一 25H2 客户端镜像上官方 `安装知识中枢.cmd`/`启动知识中枢.cmd` 双击入口也端到端验过（`py -3.12` 分支：安装 rc=0（538 s）、postcheck 七项全 true、启动出窗口与四服务、WM_CLOSE 后全停）；2026-12-28 又补验了 PATH `python` 回退分支（管理员与临时标准非管理员用户 `kbci` 各一次：安装 rc=0、postcheck 七项全 true、启动出窗口与四服务、WM_CLOSE 后全停）；Windows 10 客户端桌面、Windows 11 x64 原生客户端桌面、商业杀毒实时防护与 SmartScreen 下载信誉仍未验收（ClamAV 第三方引擎对 2.0.72 ZIP 与解压目录扫描感染 0）；Windows Defender 对 2.0.69 ZIP 的自定义扫描已追加通过
  （2026-12-27，见 `docs/evidence/audit-20261227/a10-win-defender-20261227/`）；
  本次 x64 安装与 OCR 证据见 `docs/evidence/audit-20261227/a10-windows-x64-ci-20261227/`，
  x64 桌面壳证据见 `docs/evidence/audit-20261227/a10-windows-x64-gui-20261227/`，x64 卸载证据见 `docs/evidence/audit-20261227/a10-win-x64-uninstall-20261228/`；Windows 11 ARM64 客户端桌面 `.cmd` 安装/启动入口端到端证据见 `docs/evidence/audit-20261227/a10-win11-arm-cmd-entry-20261228/`；PATH `python` 回退分支与标准非管理员用户 `.cmd` 入口证据见 `docs/evidence/audit-20261227/a10-win11-arm-cmd-entry2-20261228/`；
  Windows 11 ARM64 客户端桌面证据见 `docs/evidence/audit-20261227/a10-windows-11-arm-client-20261227/`；标准非管理员用户安装/OCR 证据见 `docs/evidence/audit-20261227/a10-win11-arm-stduser-20261228/`，标准用户桌面壳证据见 `docs/evidence/audit-20261227/a10-win11-arm-stduser-gui-20261228/`；
  **不支持原生 ARM64（win-arm64）Python；Windows 11 ARM64 上只有 Prism 暴露 AVX 的 25H2 等 x64 模拟层可试装**。

## 故障排查

1. **提示需要 Python 3.12**：装 64 位 Python 3.12 后重开命令行；确认 `py -3.12 -V`
   或 `python -V` 可用。
2. **依赖安装失败**：看 `runtime\cache\pip-win-*.log` 的末尾；安装器会自动依次尝试
   清华、阿里云、PyPI 三个源。
3. **模型下载/校验失败**：重跑安装器会重下缺失或校验不一致的 `.part`；确认网络能打开
   `modelscope.cn`。
4. **启动失败**：先运行 `windows\查看状态.cmd` 看实际端口（默认入口被占会自动换），
   再按上面的日志路径看对应服务日志；若显式设置了 `KB_*`/`RAG_*` 端口，要保证它们
   没有被其它程序占用。
5. **知识存储目录没接上/不可写**：`windows\kbctl.py` 会拒绝启动，不会偷偷写程序目录或
   新建缺失的外接盘目录；把盘接好后重新启动即可。
6. **提示 ONNX Runtime 无法加载 / DLL load failed**：安装或重装 Microsoft Visual C++
   2015–2022 x64 运行库（<https://aka.ms/vs/17/release/vc_redist.x64.exe>），重启
   命令行后重跑 `windows\安装知识中枢.cmd`；已有 venv、模型与知识数据会保留。
7. **桌面窗口没出现/提示缺 WebView2**：先看 `<知识根>\日志\shell.log`，运行
   `runtime\venv\Scripts\python.exe windows\kbshell.py --check`；缺组件时重跑安装器
   安装 pywebview，并按提示安装 Microsoft Edge WebView2 运行时。此时窗口壳会自动
   回退默认浏览器，服务仍可用；窗口没出现时不要重复启动多份服务。
8. **提示“当前 Windows 环境的处理器（…）不提供 AVX，PaddleOCR 无法加载”**：
   `windows\setup.py --check` 的“扫描件 OCR”会是 ✗，2.0.61 的安装器会拒绝继续，
   因为 PaddlePaddle 3.3.1 的 `libpaddle.pyd` 需要 AVX。常见于 Windows 11 ARM64
   的 x64 模拟层；请改用支持 AVX 的 Windows x64。不要绕过检查强行启动——旧版本
   上传扫描 PDF 可能让 app 服务直接退出。
