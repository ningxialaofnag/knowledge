# S-685–S-687：Windows 11 ARM64 架构更正、真实 OCR 阻断与后台控制台窗口

日期：2026-12-27 07:30–07:58。环境：本机 Parallels Desktop 20.1.3，VM `Windows 11`，
Windows 11 专业版 10.0.22000.2538，当前用户 `kevinfang4787\kevin`。

## S-685：此前记录的 “Windows 11 x64” 实为 Windows 11 ARM64 + x64 模拟

- `Win32_OperatingSystem.OSArchitecture` = **ARM 64 位处理器**；`Win32_Processor`
  Name=`Apple Silicon`、Architecture=12；CPUID=`Apple Silicon / ARMv8 (64-bit)`。
- 安装的 Python 是 `3.12.10 ... [MSC v.1943 64 bit (AMD64)]`，即 x64 Python 在
  ARM64 Windows 的 x64 模拟层里运行；`PROCESSOR_ARCHITECTURE=AMD64` 是 x64 进程视角，
  不能据此把整机写成 x64。
- 因此 **2.0.54–2.0.60 的 Windows 测试记录** 应读作“Windows 11 ARM64 主机上的
  x64 模拟环境”；真正 x86-64 Windows、Windows 10、原生 ARM64/32 位仍未验收。
  A-10 仍不关闭。
- 原文证据：`s685-architecture.txt`；旧 `system.txt` 只记了 “64” 和 Python AMD64，
  没有核对 OSArchitecture/CPU，这是误标来源。

## S-686：该环境没有 AVX，真实 PaddleOCR 会使 app 服务消失

旧 2.0.60 代码（`find_spec` 只看包在不在）的读回：

- `setup.py --check` 退出 **0**、7 项全 ✓（`s686-setup-check-old-before-fix.txt`）。
- 直接跑真实 `ocr_engine.ocr_pdf(kb-ocr-scan.pdf, max_pages=1)`（3.6 MB、无文字层、
  1 页扫描图像）：`import paddle` 报
  `ImportError: DLL load failed while importing libpaddle: 动态链接库(DLL)初始化例程失败`
  → `NameError: name 'libpaddle' is not defined`；OCR 返回 0 字；进程退出码
  **-1073741819 (0xC0000005)**。详见 `s686-ocr-probe-before-guard.log`、
  `s686-paddle-diag.log`。
- 上传到运行中的 `http://127.0.0.1:8766/api/upload?sync=1`：HTTP 200，但
  `processed.details[0] = {ok:false, error:"解析结果为空"}`；随后 **app 8770 进程消失**，
  `kbctl status` 退出 **1**（`app 未运行`、`gateway 进程在但不健康`），
  `GET http://127.0.0.1:8766/api/about` = **502**，三服务中仅 api/agent/gateway 在。
  证据：`s686-before-guard-upload.log`、`s686-before-guard-repro.txt`、
  `s686-after-crash-status.txt`、`s686-app-log-before-guard-tail.txt`、
  `s686-after-crash-shell.png`。
- 根因：`IsProcessorFeaturePresent(39 PF_AVX_INSTRUCTIONS_AVAILABLE)=False`（同机
  AVX2/AVX512 也为 False）；PaddlePaddle 3.3.1 的 `libpaddle.pyd` 在此环境不能完成
  DLL 初始化。旧安装器只做 `find_spec`，所以把“包能查到”误判成“OCR 可用”。

修法与覆盖验收（2.0.61）：

- `paddle_boot.runtime_problem()` 在 Windows 无 AVX 时给出明确原因；
  `ocr_engine.get_ocr()` 在导入 Paddle 前抛 `RuntimeError`，不让失败 import 污染进程；
  `windows/setup.py::paddle_ocr_problem()` 真实 import Paddle/PaddleOCR，
  `install()` 在无 AVX 时提前拒绝，`inspect_install()/--check` 把 OCR 计入 ok。
- 覆盖后同一 `setup.py --check` 退出 **1**、新增一行
  `扫描件 OCR：✗ …不提供 AVX…`（`s686-setup-check-after-overlay.txt`）。
  再跑安装器 `setup.py --yes --root C:\kb-root60 --no-autostart`：提前退出 1，明确报
  “当前 Windows 环境的处理器（ARM64）不提供 AVX…”（`s686-install-refusal.txt`）。
- 覆盖后同一扫描 PDF 上传：**0.4s**返回（未再崩溃），`kbctl status` 退出 **0**、
  `/api/about` 200，日志记下 AVX 原因（`s686-after-guard-upload.log`、
  `s686-after-guard-summary.txt`、`s686-status-after-guard.txt`）。
- 新建 `kb-next/tests/product/test_windows_ocr_avx_s686.py` 7 条；Windows 相关
  `pytest -k windows`：**119 passed**。

**边界**：上述是 Windows 11 ARM64 + x64 模拟层的真实结果；没有取得真正 x64
Windows 上 Paddle 首次模型下载/识别的结果，所以不能写“真实 OCR 已验收”。

## S-687：Windows 服务多出可见控制台黑窗

- 2.0.60 当前用户首装后，四个服务的基 `python.exe` 各有 `MainWindowHandle≠0`，
  桌面截图里主窗口背后有多个 `python.exe` 黑窗（`s687-before-visible-console-windows.png`）。
- 子进程探针（`s687-spawn-window-probe.log`）：venv `python.exe` + `DETACHED_PROCESS |
  CREATE_NEW_PROCESS_GROUP` 的 `GetConsoleWindow()` = **133100**；改用
  `CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP` 后 = **0**（pythonw 两种均为 0）。
  根因：DETACHED_PROCESS 经 venv launcher 转发给基解释器后仍新建控制台。
- 修法：根 `rag_utils.py` 与 `kb-next/src/kb_core/rag_utils.py` 的
  `detached_process_kwargs()` 改用 `CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP`；
  同步 `test_windows_detached_spawn_s658.py` 断言。
- Windows 当前用户覆盖后：`kbctl start` 四服务健康、四端口 8766/8767/8770/8771
  监听、所有 `python.exe` 的 `MainWindowHandle=0`（`s687-overlay-test.txt`、
  `s687-after-no-console.png`）。
- WM_CLOSE 关闭窗口：四个服务端口全部不再监听；再执行
  `windows\启动知识中枢.cmd`：四端口恢复、`kbctl status` 退出 0、`/api/about`
  200、出现标题「知识中枢」的窗口（`s687-close-reopen.txt`、
  `s687-close-reopen-status.txt`、`s687-reopened-no-console.png`）。
- Windows 相关回归：**119 passed**（新增/调整含 `test_windows_detached_spawn_s658.py`）。
