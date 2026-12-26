# S-683：Windows 中文程序目录卸载清理脚本（2.0.60）

日期：2026-12-27 06:14–06:22。环境：Windows 11 10.0.22000.2538 ARM64（x64 模拟），
当前 console 用户 `kevinfang4787\kevin`。程序目录
`C:\kb60\知识中枢-2.0.60`（测试 zip 解在这是为了同时验证中文路径）。

## 现象

- `runtime\venv\Scripts\python.exe windows\uninstall.py --yes --remove-program`
  退出 0，按 S-679 约 6 秒的固定等待后检查：25 秒后
  `C:\kb60\知识中枢-2.0.60` 仍在，临时目录 `kb-uninstall-*` 里的 `cleanup.cmd`
  已经自删（空目录残留），说明脚本运行过但 `rmdir` 未命中。
- S-683 修复尝试 1：给清理脚本加 `chcp 65001 >nul` 仍失败（app 目录
  `APP_EXISTS True`）。
- 原因：`schedule_cleanup` 用 `DETACHED_PROCESS` 启动无控制台的 cmd，脚本内容是
  UTF-8，但目标路径含中文 `知识中枢-2.0.60`；不能依赖该进程的控制台代码页。

## 修法

- `windows/uninstall.py`：
  - `cleanup_batch_text()` 不再把目标路径写进 `.cmd`，脚本全是 ASCII，
    用 `%KBK_UNINSTALL_TARGET_n%` 占位。
  - `cleanup_env_name(i)` 生成 ASCII 变量名；`schedule_cleanup()` 用
    `subprocess.Popen(env=...)` 经 CreateProcessW 的 Unicode 环境块传入真实路径。
  - 保留 S-679 的固定 3 秒等待 + 每目标最多 4 次 `rmdir`，没有 tasklist/PID
    轮询、标签循环。
- 回归：`test_windows_uninstall_s670.py` 新增“脚本纯 ASCII + 目标经 env 传递”
  1 条；原有清理契约仍验证 `ping -n 4`、不含 tasklist/find、4 次 rmdir。

## 实机复测

把含 S-683 的 `uninstall.py` 覆盖到同一程序目录后，以当前用户再次执行：

```
Set-Location C:\
& $py $app\windows\uninstall.py --yes --remove-program
UNINSTALL2_EXIT 0
APP_GONE_AFTER 21
APP_EXISTS False
LEFT kb.zip
```

（`C:\kb60\kb.zip` 是测试时另放的压缩包，不是程序目录内容，故保留。）
测试时先把 `C:\kb-root60` 和 `%APPDATA%\知识中枢` 的测试指针/端口状态清掉了，
所以本轮只验证 `--remove-program` 删除程序目录；S-679 的“保留知识根/指针”
契约未改且在 Windows 11 2.0.58 已实机通过。

## 验证汇总

- Windows 相关：**106 passed**（7.35s，`windows-regressions-2.0.60-final.txt`）。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-2060c`）：**1610 passed + 180
  passed**（81.32s + 2.66s；hv 87s / 0.81GB / 97% 单核；rc=0，
  `full-check-2060c-raw.log`）。
- A-10 仍未关闭：Windows 10、ARM64/32 位、真实 PaddleOCR、完整 GUI 流程未验收；
  NAS/Hnas 未动。
