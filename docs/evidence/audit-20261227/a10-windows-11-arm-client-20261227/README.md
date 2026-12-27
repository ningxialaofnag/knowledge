# A-10 · Windows 11 ARM64 客户端桌面上的 2.0.72 正式版（Prism x64 模拟，AVX/AVX2）

时间：2026-12-27（北京时间 20:13–20:26，最终运行）。
对象：2.0.72 正式 Windows ZIP（`KnowledgeHub-2.0.72-Windows-x64.zip`，54,223,182 B，
SHA-256 `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`）；
**无产品代码、无版本改动、不动生产与 NAS**。

结论：在 GitHub 托管的 **Windows 11 Enterprise ARM64 客户端桌面**（25H2，10.0.26200.10251，
Cobalt 100，4 核，交互会话 2，`explorer` 运行）上，用官方安装器在 **ARM64 主机 + Prism x64 模拟**
的 x64 Python 3.12.10（`win-amd64`）里全新安装 2.0.72，七项自检全绿，**真实 PaddleOCR**
把只有一张图片、文本层 0 字的 PDF 识别为 1 块并经网关精确检索命中，四服务全部健康。
这补上了「**Windows 11 客户端桌面**」上的验证；本机 Parallels 的 Windows 11 ARM64 是 21H2
10.0.22000（x64 模拟层无 AVX），本次 25H2 的 Prism 暴露了 AVX/AVX2，故真实 PaddleOCR
不再被安装器拒绝。**不是**原生 ARM64 支持，也**不是** Windows 11 x64 原生 CPU 或 Windows 10。

## 环境与最终运行

| 项 | 实测 |
|---|---|
| 运行 | [52106800474](https://github.com/ningxialaofnag/knowledge/actions/runs/52106800474)（`run_number=1`，job `161120350411`，`conclusion=success`，12:13:31Z–12:26:38Z），临时分支 `a10-win11-arm-client-2072`，head `d11b7bb45`，第 1 次运行即通过 |
| 运行器 | GitHub 托管 `windows-11-arm`：`Microsoft Windows 11 Enterprise` **25H2**，`10.0.26200`（UBR 10251），`OSArchitecture=ARM 64-bit Processor`，`InstallationType=Client`，`ProductType=1`，CPU `Cobalt 100` 4 核；`RUNNER_ARCH=ARM64`；`runneradmin`，`is_admin=true`，`session_id=2`，`explorer` 在会话 2 |
| 解释器 | 官方 `python-3.12.10-amd64.exe`（python.org）静默安装到 `C:\kbpy312x64`；`sysconfig.get_platform()=win-amd64`、64 位 AMD64、`platform.machine()=ARM64`、`PROCESSOR_IDENTIFIER=ARMv8 (64-bit)…`；x64 进程内 `IsProcessorFeaturePresent(39/40)` = `AVX=True`、`AVX2=True` |
| 先导探针 | [52106647679](https://github.com/ningxialaofnag/knowledge/actions/runs/52106647679)（head `51241c9de`，`success`）：用 x64 embeddable Python 先确认该镜像的零配置 `python.exe` 是 `3.13.17\arm64`（会被 S-711 安装器按设计拒绝），而 x64 Python 在 Prism 下 `AVX True AVX2 True`。原生 ARM64 支持没有新增 |

## 结果（`runner/` 为原样上传的产物）

| 检查 | 结果 |
|---|---|
| `windows\setup.py --check --json`（装前） | `python=3.12.10`、`python_bits=64`、`python_platform=win-amd64`，`python_problem/onnxruntime_problem/ocr_problem` 均为空（`precheck.json`） |
| 全新安装 | `setup.py --root D:\a\_temp\kb-a10-win11arm-2.0.72\kb-root --yes --no-start` 成功：两个 venv、旧站/智能体依赖、ONNX 向量模型（90.5 MB）、tokenizer、`KB_ENCODER_OK 2 512`、`KB_AGENT_IMPORT_OK`（`install.log`） |
| `--check --json`（装后） | `ok=true`；`steps={root, venv, agent_venv, base_deps, ocr, agent_deps, models}` 全 `true`；`python_problem/onnxruntime_problem/ocr_problem` 全空；`model.onnx_ok=true`、`tokenizer_ok=true`（`postcheck.json`） |
| 四服务 | `kbctl start` 后 `http/http=8765`、`api=8766`、`legacy=8770`、`agent=8771`；三个 `/health` 与网关 `/api/about` 均 200，`version=2.0.72`、`ok=true`（`ports.json`、`health.json`、`about.json`） |
| 真实 PaddleOCR | 夹具 PDF 由 Pillow 画入三行字；PyMuPDF 读回 `text_len=0`、`images=1`；经网关 `POST /api/upload?sync=1` 上传，**81.8 s** 后 200，`ingested=1`、1 篇 1 块、`error=null`（`make-ocr-pdf.log`、`upload.json`） |
| 检索 | `/api/search?q=20261227` → `count=1`，`source=ocr-scan-ci.pdf`、`exact=true`、`matched=向量+关键词`，摘录 `KnowledgeHub OCR / Windows x64 verification / Serial 20261227`（`search-1.json`、`search-evidence.json`） |
| 规模/收尾 | `stats` docs 1 / chunks 1 / index_sources 1；`kbctl stop` 退出后进程清理完成（`stop-services.log`） |

`result.json`：`success=true`、`errors=[]`、`elapsed_s=703.1`（从环境探测到收尾；含安装约 12 分钟）。
`job-log.txt` 是本次运行全部步骤日志原样，唯一例外：upload-artifact 步骤日志里的 11 位 Artifact ID 被替换为 `<artifact-id>`（仓库 secret_scan 把它误判成中国大陆手机号；原始 ID 可在 GitHub run 页面查看）；`probe/probe-log.txt` 是先导探针原样日志。

## 本轮与前几轮的关系

- 2026-12-27 18:20 / 19:39 / 19:57 在 GitHub 托管 **Windows Server 2022 x64**（AMD64 原生、
  AVX/AVX2）上补过：管理员与标准用户全新安装、真实 PaddleOCR、WebView2 桌面壳、ClamAV 扫描 0 检出；
  Server 是 **ProductType=3**（Server），不是 Windows 11 客户端桌面。
- 本机 Parallels **Windows 11 ARM64**（10.0.22000，x64 模拟无 AVX）此前验过安装/升级/桌面窗口/
  标准用户日常链路，但真实 PaddleOCR 被 AVX 预检按设计拒绝。
- 本轮是 **Windows 11 Enterprise ARM64 客户端桌面（25H2，Prism x64 模拟且 AVX/AVX2 可用）**：
  2.0.72 正式 ZIP 全新安装 + 真实 OCR + 四服务 + 检索一次通过。首次尝试即成功，没有测试侧失败重试。

## 边界（A-10 仍不关闭）

- **这次是 ARM64 主机上的 x64 模拟（Prism）**，不是真正的 x86-64 CPU，也不是 Windows 11 x64 原生
  客户端桌面；Windows 10 客户端桌面仍未验收。
- **原生 ARM64 不受支持**：安装器仍按 S-711 只接受 `win-amd64`；本轮探针再次确认该镜像预装的
  原生 ARM64 Python 3.13 不是受支持解释器。32 位同样不受支持（S-667）。
- **商业杀毒/SmartScreen 的信誉、实时防护拦截**仍没有覆盖（只有 ClamAV/Defender 的静默文件扫描）。
- 本轮只做安装/OCR/检索，**没有在本镜像上重验 WebView2 桌面壳**（桌面壳此前已在 Windows Server
  2022 x64 与 Parallels Windows 11 ARM64 上验证，见对应证据目录）。
- 未改产品代码/版本/端口/服务；NAS/Hnas 未动；主线只提交证据与文档。

## 门禁（文档/证据改动后）

- `PATH="$PWD/venv/bin:$PATH" ./scripts/kb_ver.sh --check` → ✓ 版本一致 2.0.72
- `./venv/bin/python scripts/kb_release.py --check-docs` → ✓ 文档里没有陈旧的版本下载链接
- `./venv/bin/python scripts/kb_download_page.py --check-docs` → ✓ 下载页已是最新
- `git diff --check` → 无输出
- 首次完整门禁 `hv kb-check-a10-win11arm-final` 3 s 即以 rc1 结束：`找不到 uv`（调用
  `hv` 时的 PATH 未包含 `uv`；不是产品/测试失败，见 `final-gate-first-attempt.log`）。
  把 `venv/bin` 与 `~/.hermes/tools/uv-0.13.5-darwin-arm64` 加进 PATH 后重跑
  `hv kb-check-a10-win11arm-final2` → **1652 + 182 passed**（60.30 s + 2.34 s；65 s / 0.95 GB / rc0，
  `final-gate.log`）。
