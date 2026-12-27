# 在 Windows 10 / 11 上安装知识中枢

> **当前状态（2.0.71）**：2.0.71 修复同机两个用户同时运行时的 Plugin Runtime 调试端口冲突（S-710）：第二个实例的 Runtime 子进程退出会让 Host 工具不可见，智能写作只能显示工具调用标记；现在按实际 `0.0.0.0` 探测，5401 被占用就自动改用下一个空闲端口并同步调试 URL。2.0.70 的单块/极小知识库精确关键词（S-709）以及 2.0.69 的小库短词检索（S-707）与命中摘录（S-708）修复保留。Windows 11 ARM64 + x64 模拟层（Python 3.12.10 AMD64，无 AVX）已用标准非管理员临时用户、独立知识根，经真实 WebView2 走通上传、自动入库、精确/语义检索、编译、质量 100 的知识页、Wiki 和带 33 个 Host 工具的问答；0 页面错误。该验收是在已安装程序上运行且知识根复制了本机测试配置，不是标准用户全新安装。Windows Defender 实时保护开启且无排除项时，2.0.69 ZIP 自定义扫描无威胁（2026-12-27 追加）。真正 x64 Windows、Windows 10、原生 ARM64/32 位、真实 PaddleOCR、标准用户的全新安装与第三方杀毒仍未验收，Windows 专项（A-10）不关闭。记录见 `docs/evidence/audit-20261227/a10-win-standard-user-fullflow-20261227/`、`a10-win-standard-user-20261227/` 与 `s709-standard-user-single-chunk-exact/`。
> macOS 请看 [安装-macOS.md](安装-macOS.md)，飞牛 NAS 请看 [安装-飞牛NAS.md](安装-飞牛NAS.md)。

## 你需要准备

- Windows 10 / 11 **x64（处理器支持 AVX）**；**不支持 ARM64**：ARM64 上的 x64 模拟层没有 AVX，安装器会明确拒绝；原生 ARM64 Python 也没有对应依赖轮子。也不要按本文给 ARM64 设备安装。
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
  登录启动与卸载脚本，**仍没有图形安装/卸载向导弹窗**；Windows 10、真正 x64、
  原生 ARM64/32 位、标准非管理员账户的全新安装仍未验收；当前用户非提升桌面会话的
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
  `--keep-running`/8765 被占时自动换端口，且 2.0.61 起服务不再弹黑窗。Windows 10、
  真正 x64、原生 ARM64 与 32 位系统、第三方杀毒软件、标准非管理员账户的全新安装、真实 PaddleOCR
  首次模型下载与识别仍未验收；Windows Defender 对 2.0.69 ZIP 的自定义扫描已追加通过
  （2026-12-27，见 `docs/evidence/audit-20261227/a10-win-defender-20261227/`）；
  **ARM64 请勿按本文安装**。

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
