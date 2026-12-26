# S-662 / S-663：Windows 首次安装器与自升级依赖入口（2.0.51，代码层）

日期：2026-12-27 02:30–02:50（Asia/Shanghai）。基线：2.0.50（`ae71171b8`）。
边界：**仍未在 Windows 实机运行**；本轮是安装器代码、跨平台依赖解析、真实模型下载
和隔离服务启动验证。没有 Windows 桌面壳/卸载器/自动开机启动，A-10 不关闭。

## S-661 追加实测：Windows 控制器在 macOS 上拉起四个真实服务

用 `windows/kbctl.py` 的同一套 `build_env` / `service_specs` / `start` / `stop`，
在临时知识根和四个临时端口上启动了**真实**的 `api_server.py`、`app.py`、
`kb-next/main.py`、`kb-next/gateway/kb_gateway.py`（不是 9 条单测里的假服务）：

- 根目录：`/private/var/folders/.../T/kb-winctl-root-ikx_rwoh`（用后由测试脚本清理服务）
- 端口：58701/58702/58703/58704（网关/旧站/检索/智能体）
- `START_RC 0 SECS 6.7`；四个服务全部健康；`/api/about` 200 且 version=2.0.50，
  `api/health` 200；
- `STATUS_RC 0`：四行均为「正常」；`STOP_RC 0` 后四个健康探针全部 False；
- `hv` 账单：9s / 峰值 1.20GB / 峰值 CPU 97%（`s661-real-services-hv.log`）。

这只证明控制器的环境映射与四服务启动契约在 macOS 上对真实代码有效；不能代替 Windows
实机（路径形式、进程权限、Paddle 依赖、端口/服务行为仍需 Windows 验收）。

## S-662：Windows 首次安装器

- 新增 `windows/setup.py`：先选知识存储目录（`--root` / 默认交互 / `--yes` 用默认），
  建 `runtime/venv` 与 `runtime/agent-venv`，按 `deploy/requirements-windows.txt`
  与 `deploy/requirements-agent.txt` 安装，下载并 SHA-256 校验 ONNX（94,851,877 B）与
  tokenizer（439,125 B），实际跑一次编码器与 `import langbot` 自检，调用
  `windows/kbctl.py start` 并打开 `http://127.0.0.1:8765/`。
- 新增 `windows/安装知识中枢.cmd`、`启动知识中枢.cmd`、`停止知识中枢.cmd`、
  `查看状态.cmd`；不调用 bash/git，不要求管理员，`.cmd` 强制找 Python 3.12。
- 新增 `deploy/requirements-windows.txt`：沿用 ONNX/tokenizer 方案，去掉 macOS 的
  PyObjC 与 gunicorn，加入 `paddlepaddle==3.3.1` / `paddleocr==3.8.0` 以提供 Windows OCR。
- 根指针沿用 `windows/kbctl.py` 的 `%APPDATA%\知识中枢\知识存储位置.txt`；目录
  不存在/不可写拒绝启动，不创建缺失外接盘、不回落写程序目录。
- 新增 11 条回归 `test_windows_setup_s662.py`（路径、根指针、拒绝静默换根、只读预检、
  错误哈希、清单与 SHA 和 mac/install.sh 对齐、cmd 不含 bash、自升级选择 Windows 清单
  与 `Scripts/python.exe`、Windows 源码包识别为 archive）。

验证：

- `test_windows_setup_s662.py` **11 passed**（`s662-targeted-tests.log`）；
- `uv pip compile --python-platform windows --python-version 3.12` 对
  `requirements-windows.txt` **110 个包**、`requirements-agent.txt` **182 个包**均
  rc=0（`s662-uv-windows-requirements.txt`、`s662-uv-windows-agent.txt`）；
- `windows/setup.py` 的 `_download_file` 在 macOS 上真实下载并校验：tokenizer
  439,125 B / SHA `48cea5d4…`、ONNX 94,851,877 B / SHA `69a0b846…`（同一公开 ModelScope
  来源与 mac/install.sh 常量）；
- 根 `tests/test_self_update.py` **5 passed**（18.3s）；`tests/test_archive_update.py`
  **24 passed**；`tests/test_update_engine.py` **11 passed**。
- 完整 `UV=… uv UV_NO_SYNC=1 hv kb-full-check-s662 bash kb-next/scripts/check.sh`：
  **1554 passed + 180 passed**（63.03s + 2.01s，hv 68s / 0.81GB / 99%，rc=0，
  `full-check-s662.log`）。前一次因 hv 环境没有 `uv` 立即失败，未计入结果
  （`full-check-s662-missing-uv.log`）。

## S-663：自升级在 Windows 选择 Windows 清单与 Scripts/python

- `deploy/self_update.py`：新增 `_venv_python()`、`_requirements_rel()`、
  `_requirements_path()`；`_agent_python()` 的兜底改成按平台取
  `Scripts/python.exe` / `bin/python`，不再只找 bin。归档与 git 升级比较
  Windows 的 `deploy/requirements-windows.txt`，旧版没有该文件时视为依赖变更并在切换后
  安装；回滚旧版无该文件时退回 `requirements-server.txt`。
- `update_engine.installation_info()` 与 `deploy/self_update._run_archive()` 增加
  `_is_windows_package()`（`windows/kbctl.py` + `windows/setup.py`），不再依赖
  `mac/*` 文件把 Windows 源码包误认成 macOS 包才允许归档升级。
- 现有 5 条 self-update、24 条 archive-update、11 条 update-engine 回归仍全部通过；
  新路径识别有 1 条回归。

## 明确未做 / 未验收

- **A-10 未关闭**：没有 Windows 实机（启动、安装、升级、文件权限、杀软、端口、Paddle
  OCR 模型下载与识别、`Scripts/python.exe` 的真实运行都未验），没有 Windows 桌面壳、
  卸载器或开机启动。
- Windows ARM64 / 32 位不支持；安装器要求 x64 Python 3.12（不自动下载 Python）。
- 本轮没有改 macOS UI，没有重跑 UI 审计；生产只做了后续 2.0.51 自升级/读回。
- NAS / Hnas 未动；A-01/A-03/A-06/A-07/A-09/A-12/A-13 仍留给用户决定或另排期。
