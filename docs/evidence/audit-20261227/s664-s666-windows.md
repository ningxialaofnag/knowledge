# S-664 / S-665 / S-666：Windows 自升级重启、首装依赖探针与环境页（2.0.52，代码层）

日期：2026-12-27 02:56–03:02（Asia/Shanghai）。基线：2.0.51（`b6358a12c`）。
边界：**仍未在 Windows 实机运行**。本轮只做代码层修复 + macOS 上可复现的进程树/venv/单元回归；
没有 Windows 实机安装、升级重启、桌面壳截图或点击验收，**A-10 不关闭**。

## S-664：Windows 自升级重启不再误杀更新 worker

- 现象：Windows 升级 worker 调 `windows/kbctl.py restart`。`_stop_one()` 对
  `app.children(recursive=True)` 无差别 `terminate()`；Windows 的 `DETACHED_PROCESS`
  不改变父子关系，调用链 `app → self_update worker → kbctl` 中的 worker 与 kbctl
  也会被一起杀掉，升级停在重启中。等待退出用 `p.wait(timeout=remaining)`，在 POSIX
  上对非自身子进程（祖先 app）即使已退出也会等满 30 秒。
- 修法（`windows/kbctl.py`）：新增 `_caller_guard()` 收集 kbctl 自己与全部祖先 pid；
  `_stop_one()` 只对 guard 之外的 app 子孙 `terminate`。等待改为 0.05–0.2s 短轮询
  `is_running()` / `status()`，已退出或僵尸立即跳出。
- 回归：`test_windows_kbctl_worker_tree_s664.py::test_kbctl_stop_protects_the_updater_ancestor_chain`
  用真实子进程搭 `app → worker → killer(kbctl)` 进程树；旧代码失败，修后 1 passed。
  与 `test_windows_kbctl_s661.py` 合计 10 passed。
- 提交：`50efe4f34`（S-664），`5d5a0ec3c`（只修回归测试 import 排序）。

## S-665：Windows 首装不再跳过新智能体依赖

- 现象：全新 Windows venv 装完旧站后，安装器只以 `find_spec('langbot')` 判断智能体
  依赖是否装好。`_agent_env()` 把 `kb-next/src` 放进 PYTHONPATH，本地源码
  `langbot/langbot_plugin` 总能被找到 → 判定“已装”，跳过
  `deploy/requirements-agent.txt`，之后智能体因缺第三方包起不来。
- 修法（`windows/setup.py`）：新增 `AGENT_BASE_MODULES`（quart、hypercorn、litellm、
  aiocqhttp、pydantic、sqlalchemy、sqlmodel、alembic、cryptography、httpx、aiohttp、
  tiktoken）与 `agent_deps_missing()`；安装决策 `ensure_deps()`、安装后自检
  `verify_runtime()`、只读预检 `inspect_install()`（`--check`）共用同一批第三方探针，
  不再拿 langbot 源码当依赖证据。
- 回归：`test_windows_setup_agent_probe_s665.py` 2 条
  （`test_agent_probe_sees_missing_third_party_deps_despite_local_langbot`、
  `test_ensure_deps_installs_agent_requirements_on_fresh_venv`，真实全新 venv +
  monkeypatch 安装器）；旧代码 2 failed，修后与 `test_windows_setup_s662.py` 合计
  13 passed。
- 提交：`e344e1791`。

## S-666：Windows 环境页不再声称没有 Windows 版

- 现象：2.0.51 已有 Windows 首次安装器，但 `/env` 在 Windows 仍返回
  `mode=unsupported`，页面写「知识中枢没有 Windows 版」，已装依赖显示成无发行版；
  Windows venv 路径与依赖探针也没有 PaddleOCR。
- 修法（`env_web.py`、`templates/env.html`）：Windows 返回只读 `managed`，`start`
  指向 `windows\安装知识中枢.cmd`（不误跑 mac 安装器）；页面文案改为 Windows 首次
  安装器说明；venv 用 `Scripts/python.exe` 或 `sys.prefix`，Windows 额外检查
  paddle/paddleocr。
- 回归：`test_windows_env_page_s666.py` 3 passed
  （平台形态、start 入口、页面不含旧文案）。
- 提交：`9c543a0f2`。

## 门禁与证据

- 本轮定点回归：`tests/product/test_windows_kbctl_worker_tree_s664.py`、
  `test_windows_kbctl_s661.py`、`test_windows_setup_agent_probe_s665.py`、
  `test_windows_setup_s662.py`、`test_windows_env_page_s666.py` 共 **26 passed in 1.88s**
  （2026-12-27 03:05 复跑）。
- 完整 `kb-next/scripts/check.sh`（hv，2026-12-27 02:59:44 起）：ruff /
  compileall / check_no_flask / check_no_cloud 通过；**1560 passed + 180 passed**
  （66.03s + 2.08s，hv 71s / 峰值 0.87GB / 100% 单核，退出码 0）。
  日志 `full-check-s664-s666.log`。
  先一次 02:59:32 因上一提交的测试 I001 失败（3s，退出码 1），修 import 排序
  （`5d5a0ec3c`）后重跑通过。
- 仍未做：Windows 10/11 x64 实机上的安装、`kbctl restart` 升级重启、pip 安装、
  PaddleOCR 首次模型下载与识别、环境页真实渲染；无 Windows 桌面壳/卸载器/开机启动。
