# A-10 · 真 x64 Windows 上的 2.0.72 全新安装与真实 PaddleOCR

日期：2026-12-27（北京时间 17:53–18:20 最终运行）
版本：2.0.72（正式发布 ZIP，**未改产品代码、未升版本**）
结论：管理员与**临时标准非管理员用户**在两次独立的真 x64 Windows CI 作业中各做了一次全新安装；真实 PaddleOCR、四服务和精确检索均通过。Windows 专项 A-10 **不关闭**——剩余边界见文末。

## 环境与发布物

| 项 | 最终运行实测 |
|---|---|
| 运行器 | GitHub 托管 `windows-2022`，作业 `161069356985`（管理员）/ `161074470346`（标准用户） |
| 操作系统 | `Windows-2022Server-10.0.20348-SP0`，`OSArchitecture=AMD64`，4 CPU |
| 处理器能力 | `PROCESSOR_ARCHITECTURE=AMD64`；`IsProcessorFeaturePresent(39/40)=True`（AVX/AVX2） |
| Python | CPython 3.12.10，`sysconfig.get_platform()=win-amd64`，64 位（MSC v.1943） |
| 发布 ZIP | `KnowledgeHub-2.0.72-Windows-x64.zip`，54,223,182 B，SHA-256 `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`（GitHub release v2.0.72 附件） |
| 目录 | 管理员侧 `D:\a\_temp\kb-a10-x64-2.0.72`；标准用户侧 `C:\kbci-a10`（各自独立空知识根） |

这是 GitHub 托管 **Windows Server 2022 x64**，不是 Windows 10/11 客户端桌面版。安装器按发布 ZIP 的真实顶层目录（`知识中枢-2.0.72/`）解压；没有用 Mac 源码树或本机已装环境。

## 最终 CI 运行

- 运行：[52090944994](https://github.com/ningxialaofnag/knowledge/actions/runs/52090944994)，`conclusion=success`
- 临时分支：`a10-win-x64-ci-2072`，head `c1b59db1905a9827b9dc3c669ae4e07ab36bb053`
- 两个作业均 success，完整元数据在 [`github-actions.json`](github-actions.json)
- 工作流和脚本原样归档在 [`scripts/`](scripts/)；临时 GitHub 分支已删除，主线没有加入 CI 配置
- 只下载公开 release 附件与公开的 Python/PyPI/模型；没有配置模型、API Key、用户 token，没有向仓库写入凭据。工作流权限只有 `contents: read`

## 管理员全新安装（`verify/`）

证据：[`verify/summary.md`](verify/summary.md)、[`verify/result.json`](verify/result.json)、[`verify/install.log`](verify/install.log)、[`verify/postcheck.json`](verify/postcheck.json)、[`verify/environment.json`](verify/environment.json)。

- `runneradmin`，`is_admin=true`；Python 预检 `win-amd64` / `python_problem=""`
- `windows/setup.py --root … --yes --no-start` 从 ZIP 全新安装；创建旧站与新智能体两个 venv，依赖、模型、编码器与 `langbot` 自检均成功（`KB_ENCODER_OK 2 512`、`KB_AGENT_IMPORT_OK`）
- 安装后 `--check --json`：`ok=true`；`root` / `venv` / `agent_venv` / `base_deps` / `ocr` / `agent_deps` / `models` 七项全 true；`python_problem` / `onnxruntime_problem` / `ocr_problem` 均空
- 四个服务均健康、`/api/about` 版本 2.0.72，端口为 gateway `8765`、search API `8766`、旧站 app `8770`、agent `8771`
- 端到端 OCR：用 Pillow 画一张含 `KnowledgeHub OCR` / `Windows x64 verification` / `Serial 20261227` 的图片并保存为 PDF；PyMuPDF 读回 **文本 0 字、图片 1 张**。经网关 `POST /api/upload?sync=1` 上传，**86.8 s** 后入库 **1 篇 / 1 块**；`/api/search?q=20261227&slim=1&nocache=1` 返回 **1 条、精确命中、向量+关键词**，摘录就是三行 OCR 文本
- 结果 `success=true`、`errors=[]`，全程 814.6 s；服务在 `finally` 中停止

## 标准非管理员用户全新安装（`standard-user/`）

证据：[`standard-user/summary.md`](standard-user/summary.md)、[`standard-user/result.json`](standard-user/result.json)、[`standard-user/environment.json`](standard-user/environment.json)、[`standard-user/create-user.log`](standard-user/create-user.log)、[`standard-user/cleanup.txt`](standard-user/cleanup.txt)。

- 管理侧创建临时本地用户 `kbci`（SID `S-1-5-21-…-1003`，仅 Users，不是 Administrators）；子进程由 `Start-Process -Credential -LoadUserProfile` 启动，实测 **`is_admin=false`、`expected_standard_user=true`**
- 标准用户拥有独立的程序目录、空知识根、用户级 AppData/模型缓存；**ZIP 下载、解压、创建两个 venv、依赖与模型下载、全部自检、服务启动/停止、OCR 上传与检索都在 `kbci` 身份下执行**，没有借用管理员的运行目录或知识数据
- 测试环境将 runner 的 CPython 3.12.10 复制到 `C:\kbci-a10\python` 供该用户使用（对应文档“先准备 64 位 Python 3.12”；不是把 Python 变成管理员专属，也不是 Python 安装器流程）
- 安装后 `--check --json`：同样 **七项全 true**、`ok=true`、三个 problem 字段为空；四服务 `/health` 全 200，version=2.0.72
- 同一张 0 文本层的图片 PDF 上传后 **105.2 s** 入库 **1 篇 / 1 块**；搜索 `20261227` 精确命中 1 条，OCR 文本三行完全一致
- `success=true`、`errors=[]`，标准用户安装+OCR+检索 677.3 s（不含账号/拷贝准备）
- 清理：`REMOVED_USER=True`、`REMOVED_PROFILE=True`、`CLEANUP_RC=0`、`REMOVE_DIR_RC=0`；临时账号、profile、`C:\kbci-a10` 测试根均删。托管 runner 随后销毁

## 最终运行前的临时验证工具修正（非产品缺陷）

| 运行 | 结果 | 原因 / 处置 |
|---|---|---|
| 52086634315 | failure | 验证脚本假设 ZIP 根直接是 `windows/`；实际有一个版本名顶层目录。改脚本按唯一子目录定位，未改产品 |
| 52086773828 | success | 管理员安装/OCR 首轮通过 |
| 52088040477 | verify success / standard-user failure | 标准作业的 `powershell.exe` 继承了 PowerShell 7 的 `PSModulePath`，5.1 无法载入 `Microsoft.PowerShell.Security` 的 `ConvertTo-SecureString`；启动 5.1 前移除该变量 |
| 52089262111 | standard-user success | 标准用户流程通过，但测试根一个只读文件的权限使目录删除失败；账号/profile 已删。改用 `Remove-Item -Force` 并加 Python 兜底 |
| 52090944994 | **两个作业均 success** | 最终归档；管理员 09:53:22–10:07:22 UTC，标准用户 10:07:24–10:20:19 UTC；标准用户清理全部成功 |

## 结论与未验收边界

已补足的证据：**真实 x86-64 Windows 环境**（Windows Server 2022 x64，有 AVX/AVX2）上的 2.0.72 Windows ZIP 全新安装、真实 PaddleOCR 首次模型下载与识别、扫描 PDF 转为可检索知识块、四服务健康；以及**标准非管理员用户的真正全新安装**（独立空知识根和用户级运行环境）。

仍不能写成验收通过：

- **Windows 10 / 11 客户端桌面版**（本次是 Windows Server 2022 x64；ARM64 模拟层也不等同于客户端 x64）
- **x64 上的 WebView2 GUI 桌面壳**（本轮用 CLI 安装、API/真实 OCR；GUI 壳的显示/操作证据仍来自 Windows 11 ARM64 的 x64 模拟环境）
- 第三方杀毒/SmartScreen 拦截（Windows Defender 对包的扫描是另一份证据）
- 原生 ARM64、32 位 Windows 平台（安装器明确拒绝或没有依赖轮子，不支持）

因此 A-10 继续打开；S-698 只登记。产品代码未改，故没有新版本或重新发版；此项是已发布 2.0.72 的验证证据补充。

入库时只把 Windows 输出的 CRLF/UTF-16 文本证据统一转为仓库常用的 UTF-8+LF，内容未改；`ocr-scan-ci.pdf` / `ocr-scan-ci.png` 保持原字节。`console.log` 即标准用户子进程的原始控制台文本转码。

## 主线文档与门禁

这次只追加验证证据并同步用户可见文档事实，没有产品代码改动、没有升版本、没有重新发版。改动后的主线检查：

- `./scripts/kb_ver.sh --check`：11 个版本源与 CHANGELOG 一致，**2.0.72**（用项目 venv 的有效 Python 3.12 执行；本机另一个 PATH 里的 Python 3.15 有本机 dyld 故障，与本项目无关）
- `./venv/bin/python scripts/kb_release.py --check-docs`：无陈旧版本下载链接
- `./venv/bin/python scripts/kb_download_page.py --check-docs`：下载页最新
- 完整门禁 `hv kb-check-a10-x64-ci-final kb-next/scripts/check.sh`：**1652 passed + 182 passed**，109 s，峰值 0.95 GB，rc=0，输出见 [`final-gate.log`](final-gate.log)
- `git diff --check`：通过

主线当前 production 仍为 2.0.72；A-10 的未验收边界如上。
