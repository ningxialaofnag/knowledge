# A-10 · Windows 11 ARM64 客户端桌面标准非管理员用户：2.0.72 全新安装、真实 PaddleOCR 与四服务

时间：2026-12-28 01:06–01:24（北京时间；运行 17:06:23Z–17:23:56Z，最终运行）。
对象：2.0.72 正式 Windows ZIP（`KnowledgeHub-2.0.72-Windows-x64.zip`，54,223,182 B，
SHA-256 `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`）；
**无产品代码、无版本改动、不安装到生产、不动生产与 NAS**。

结论：在 GitHub 托管的 **Windows 11 Enterprise ARM64 客户端桌面**（25H2，10.0.26200，
`InstallationType=Client`，Cobalt 200 4 核，交互会话 2，Prism x64 模拟并暴露 AVX/AVX2）
上，管理员侧创建临时本地用户 `kbci`（只属 Users，不是 Administrators）。**ZIP 下载、
解压、建两个 venv、装依赖与模型、全部自检、启停四服务、真实 PaddleOCR 与检索都在
`kbci` 身份下执行**：`is_admin=false`、`expected_standard_user=true`、`user=kbci`；
`--check --json` 七项全 `true`；纯图像 PDF（0 字、1 张图）被真实 PaddleOCR 识别为 1 块
（97.7 s 入库），`/api/search?q=20261227` 命中 1 条（`exact=true`、原文含序列号）；
四服务全 200、`/api/about`=2.0.72。清理：`REMOVED_USER=True`、`REMOVED_PROFILE=True`、
`CLEANUP_RC=0`、`REMOVE_DIR_RC=0`。**Windows 11 ARM64 客户端桌面上的标准非管理员
用户全新安装、真实 OCR 与四服务补验通过**；A-10 仍不关闭（边界见文末）。

## 环境与最终运行

| 项 | 实测 |
|---|---|
| 运行 | [52142383429](https://github.com/ningxialaofnag/knowledge/actions/runs/52142383429)（`run_number=1`，job `161234110402`，`conclusion=success`，17:06:23Z–17:23:56Z），临时分支 `a10-win11-arm-stduser-2072`，head `03980022a44dd22f1b3b6fe76d97720a0e0e06e6`（已删除） |
| 运行器 | GitHub 托管 `windows-11-arm`：Windows 11 Enterprise **25H2** 10.0.26200，ARM64 客户端桌面，**Cobalt 200** 4 核，交互会话 2，`user_interactive` 不参与本次断言（安装/服务/OCR 均为非交互脚本），`runneradmin` 是管理员 |
| 解释器 | 官方 `python-3.12.10-amd64.exe` 装的 x64 Python 3.12.10（`win-amd64`、64 位、Prism x64 模拟、AVX/AVX2 为 true）；测试复制这份 CPython 到 `C:\kbci-a10\python` 供 `kbci` 使用（对应“先准备 64 位 Python 3.12”，不是 Python 安装器流程） |
| 标准用户 | 临时本地账号 `kbci`（SID `S-1-5-21-…-1001`），只属 Users；随机密码只在进程内，不写入 artifact、不打印；由 `Start-Process -Credential -LoadUserProfile` 启动子进程 |
| 隔离 | 独立空知识根 `C:\kbci-a10\work\kb-root`、独立程序目录与 `%APPDATA%`、独立模型缓存；未借用管理员的数据或运行目录 |
| 证据 | `standard-user/` 为上传 artifact 原样内容；`scripts/` 为临时分支的脚本与工作流；`job-log.txt` 为全部步骤日志，唯一脱敏：upload-artifact 步骤里的 11 位 Artifact ID 替换为 `<artifact-id>`（仓库 secret_scan 把它误判成手机号） |

## 结果（`standard-user/result.json`、`summary.md`）

- **身份断言**：`user=kbci`、`is_admin=false`、`expected_standard_user=true`；
  `create-user.log`：`STD_USER_CREATED=True`。
- **安装前/后自检**：`precheck_python=3.12.10`、`precheck_python_platform=win-amd64`、
  `precheck_python_problem=""`；装后 `postcheck_ok=true`、`postcheck_steps` 七项全 `true`
  （root / venv / agent_venv / base_deps / ocr / agent_deps / models），三个 problem 字段为空，
  `runtime_python_exists=true`（`precheck*.log`、`postcheck*.log`、`install.log`）。
- **真实 OCR**：夹具 `ocr-scan-ci.pdf` 由 Pillow 画入文字转 PDF，文本层 0 字、图片 1 张；
  `POST /api/upload?sync=1` → HTTP 200、`upload_ingested=1`、`details=[{chunks:1, ok:true,
  error:null, file:"ocr-scan-ci.pdf"}]`，`upload_elapsed_s=97.7`。
- **检索**：`/api/search?q=20261227` → `count=1`、`mode=hybrid`、`matched=向量+关键词`、
  `exact=true`、`text_contains_serial=true`；`/api/stats` docs=1 / chunks=1 / index_sources=1。
- **四服务**：8765/8766/8770/8771 全 `health_all_200=true`；`/api/about`=`{version:"2.0.72",
  ok:true}`。
- **账号/目录清理**：`REMOVED_USER=True`、`REMOVED_PROFILE=True`、`CLEANUP_RC=0`、
  `REMOVE_DIR_RC=0`（`cleanup.txt`）；driver `rc=0`、`elapsed_s=981.1`；子流程
  `success=true`、`errors=[]`、`elapsed_s=797.9`。

## 方法（测试侧，不改产品）

- `a10-windows-x64-ci-20261227` 的标准用户驱动按 ARM 客户端适配为
  `scripts/a10_windows_11_arm_standard_user.py`：管理员侧建临时本地用户 `kbci`、给
  `C:\kbci-a10` 授予权限、复制 runner 的 x64 CPython 与本目录的验证脚本，再用
  `Start-Process -Credential -LoadUserProfile` 以 `kbci` 启动 `run-as-user.ps1`；
- 子进程 `a10_standard_user_verify_arm.py` 复用同一份
  `a10_windows_11_arm_verify.py`（仅把 WORK/OUT 指向 `C:\kbci-a10\work` 与 `out`），
  全程以 `A10_EXPECT_STANDARD_USER=1` 断言非管理员身份；
- 结束时删除 `kbci`、其 profile 与 `C:\kbci-a10`；托管 runner 随后销毁。

## 说明

- `standard-user/summary.md` 由复用的验证核心静态生成，末尾的
  `Evidence artifact: a10-windows-11-arm-2072-evidence` 与 `Not covered: … Windows GUI shell`
  是**管理侧 ARM 轮**的旧文案；本次实际 artifact 为
  `a10-win11-arm-stduser-2072-evidence`，桌面壳另在 `a10-win11-arm-gui-20261228/`
  （同一类 ARM 客户端镜像、管理员会话）中验收。以 `result.json` / 本 README 为准。
- 本次标准用户流程不启动 WebView2 桌面壳（只做安装/真实 OCR/四服务/检索）；
  标准用户下的 GUI 壳未验收。

## 边界（A-10 仍不关闭）

- 本轮是 **Windows 11 Enterprise ARM64 客户端桌面（25H2）+ Prism x64 模拟**（x64 Python）；
  **不是** Windows 10 客户端桌面、**不是** Windows 11 x64 原生客户端桌面，也不是原生
  ARM64 / 32 位支持。
- Python 由测试复制 x64 CPython 到用户可写目录（不是运行 python.org 安装器）；正式发布
  安装包面向“先装 64 位 Python 3.12”。
- **商业杀毒实时防护、SmartScreen 下载信誉拦截**仍未验收。
- 未改产品代码/版本/配置/服务；未动 NAS/Hnas；主线只提交证据与文档。

## 门禁（文档/证据改动后）

- `./scripts/kb_ver.sh --check` → ✓ 版本一致 2.0.72
- `./venv/bin/python scripts/kb_release.py --check-docs` → ✓ 文档里没有陈旧的版本下载链接
- `./venv/bin/python scripts/kb_download_page.py --check-docs` → ✓ 下载页已是最新
- `git diff --check` → 无输出；`bash scripts/secret_scan.sh --staged` → 阻断 0 项
- 完整门禁（hv `kb-check-a10-win11arm-stduser-final`）→ **1660 + 182 passed**（86 s / 1.00 GB / rc0；`final-gate.log` 为本目录 hv 日志副本）
