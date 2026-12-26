# S-661 · Windows 本地服务控制器与自动升级重启入口（2.0.50，代码层）

日期：2026-12-27 02:10–02:20（Asia/Shanghai）；基线 2.0.49（`fd2d89170`）。
修复提交：`034461b82`（`S-661：Windows 本地服务入口与自动升级重启`）。

## 现象

- Windows 上没有 `bash` / `systemctl` / `mac/kbctl`；源码或运行时装好后没有启动、停止、
  重启四个本地服务的入口。
- `deploy/self_update.py::_restart_cmd()` 只识别 `mac/kbctl`、`deploy/restart_all.sh`、
  `restart_app.sh`、`run.sh`，Windows 自动升级最后仍会去调 `bash`。
- Windows 的源码树也带 `mac/kbctl` 与 `mac/env.mac.sh`；仅按“文件存在”判断会误走 macOS
  分支。

## 修法

- 新增 `windows/kbctl.py`（只使用标准库与项目已有的 `rag_utils`、`storage_root`）：
  - `start|stop|restart|status|logs` 管理 `api_server.py`、`app.py`、`kb-next/main.py`、
    `kb-next/gateway/kb_gateway.py` 四个本地进程。
  - 读现有知识根指针（环境变量 > 应用级指针 > 程序目录指针），复用
    `storage_root.env_for()` 的固定路径映射；知识根已配置但不存在/不可写时拒绝启动，
    不创建缺失根，不回落写程序目录。
  - 默认端口与 mac 版一致：网关 8765、旧站 8770、检索 API 8766、新产品 8771；
    `KB_LEGACY_PORT`/`RAG_PORT` 的非法值与重复端口在启动前报错。
  - Python 选择 `KB_PY` / `KB_AGENT_PY`，否则运行时 `runtime/venv` → `venv`（Windows
    为 `Scripts/python.exe`），新产品回退 `runtime/agent-venv` → `kb-next/.venv`。
  - 清除本机代理，设置 `NO_PROXY=*`；服务输出写 `<知识根>/日志` 或 `logs/`；进程用
    `rag_utils.detached_process_kwargs()` 脱离控制台；用本机 `/health` 判断就绪；
    stop 前用 pid 文件 + 端口所属进程命令行核对脚本，防误杀复用的 pid。
  - 支持 `KB_HTTP_PORT` 等环境变量覆盖端口（与 App 壳/测试隔离实例兼容）。
- `deploy/self_update.py::_restart_cmd()` 在 `os.name == 'nt'` 时优先返回
  `[sys.executable, <base>/windows/kbctl.py, 'restart']`；该分支放在 `_is_mac_base`
  之前，避免 Windows 源码树带 `mac/kbctl` 时误判。缺控制器给出明确 UpdateError。
- 新增 `kb-next/tests/product/test_windows_kbctl_s661.py` **9** 条。

## 验证

- 定向：`kb-next/.venv/bin/python -m pytest -q kb-next/tests/product/test_windows_kbctl_s661.py`
  → **9 passed**（含四个假本地服务真实子进程完成 启动→健康→状态→停止；脱离参数/无 shell；
  根缺失不创建空目录；Windows 重启分支在带 mac 文件的源码树上仍选 `windows/kbctl.py`）。
- 根自升级回归：`./venv/bin/python -m unittest tests.test_self_update` → **5 tests OK**（18.0s）。
- 新代码 ruff（项目 `E,F,I` 配置）通过；`py_compile` 通过。
- 完整 `kb-next/scripts/check.sh`：**1543 passed + 180 passed**（61.37s + 2.56s，hv 68s，
  峰值 0.85GB，rc=0），日志 `full-check-s661.log`。较 2.0.49 的 1534+180 只增加 S-661
  的 9 条，无删除/跳过既有测试。

## 边界（不冒充实机可用）

- **A-10 未关闭**：本版没有 Windows 安装包、桌面壳、安装器，也没有 Windows 真机；新增的是
  源码/已装运行时上的本地入口与升级重启分支。
- 未在 Windows 实际运行 `subprocess` 的 `creationflags`/msvcrt 锁/端口归属查询；这些沿用
  S-639/S-640/S-658 的跨平台分支与模拟回归。
- 安装包识别（`installation_info` 的 archive 模式）仍只认 macOS 包或带 Gitee 远端的 Git
  源码安装；Windows 安装器落地后另接。NAS/Hnas 未动。
