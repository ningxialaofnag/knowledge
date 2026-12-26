# S-667 / S-668：Windows 安装自检与状态退出码（2.0.53）

日期：2026-12-27 03:22–03:27（Asia/Shanghai）。两个问题都在 Windows 安装器
与本地服务控制器；只在 macOS 上验证了代码层，未取得 Windows 实机结果，A-10 仍未关闭。

## S-667：Python 3.12 与 64 位必须一起判断

- 修前：`ensure_python()` 只比较 `sys.version_info[:2]`；32 位 Python 3.12
  能通过；`inspect_install()` 的 `ok` 只看依赖目录/模型等，`print_inspect()`
  按字符串 `3.12.` 打 ✓。依赖清单是 win_amd64 轮子，错位数要到 pip 阶段才报错。
- 修后：`windows/setup.py` 新增 `python_problem()`；`ensure_python()`、
  `inspect_install()`（`--check`）与 `print_inspect()` 使用同一结果；
  错版本或 32 位时 `ok=false` 并打印明确原因。
- 回归：`kb-next/tests/product/test_windows_setup_python_s667.py` 3 条。

## S-668：服务异常时 status 必须返回非零

- 修前：四服务全停时 `windows/kbctl.py status` 仍返回 0；`查看状态.cmd` 仅在
  非零时 `pause`，所以窗口关闭，用户看不到「未运行 / 进程在但不健康」。
- 修后：任一服务不健康或未运行返回 1，全部健康才 0。
- 回归：`kb-next/tests/product/test_windows_kbctl_s661.py` 生命周期测试在
  `stop` 全停后新增 `status(...) == 1` 断言。

## 红 → 绿证据

- 旧源码 worktree（`/tmp/kb-s667-red`，临时已删）：新 S-667 测试 **3 failed**
  （旧 `windows.setup` 没有 `python_problem`）。
- 旧源码 worktree（`/tmp/kb-s668-red`，临时已删）：s661 生命周期测试 **1 failed**
  （全停后旧 `status` 仍返回 0）。
- 修复后：
  `kb-next/.venv/bin/python -m pytest -q test_windows_kbctl_s661.py test_windows_setup_python_s667.py`
  → **12 passed in 1.32s**。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-after-s667-s668`，03:25:08 起）：
  **1563 passed + 180 passed**（72.96s + 2.74s；hv 80s / 0.79GB / 97% 单核，退出码 0）。
  原始日志：`docs/evidence/audit-20261227/full-check-s667-s668-raw.log`。

## Windows 实机尝试与阻塞（未计入验收）

本机有 `Parallels/Windows 11.pvm`。尝试用 `prlctl start "Windows 11"` 做真实
Windows 验证时，VM 一直停在 `resuming`；`parallels.log` 显示在
macOS 摄像头/麦克风/蓝牙隐私授权提示处等待用户（`Privacy restrictions ...:
asking user (show UI)`）。这是只能由用户处理的系统权限提示，没有绕过，也没有
取得任何 Windows 命令输出，因此不记为 Windows 实机验收。

强制停止该次恢复后，`prlctl list` 回到 `suspended`，但该 VM 目录内原来的
`.mem`/`.mem.sh` 挂起内存快照已不在（只剩磁盘文件，105GB），下次启动预计为
冷启动；没有修改 VM 磁盘内容，也没有改动 macOS 隐私设置或 VM 共享设备设置。
（该 VM 原本处于挂起态。）

## 边界

- 没有 Windows 实机测试，没有桌面壳/卸载器/开机启动；A-10 不关闭。
- 没有改界面页面（`windows/查看状态.cmd` 未改，只改 `kbctl.py` 的退出码），
  未重跑全页 UI 审计；NAS/Hnas 未动；用户待决的 A-01/A-03/A-06/A-07/A-09/A-12/
  A-13 未碰。
