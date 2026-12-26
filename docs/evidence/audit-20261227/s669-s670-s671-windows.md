# S-669 / S-670 / S-671：Windows 登录启动、卸载器与 UTF-8 输出（2.0.54）

日期：2026-12-27 03:45–（Asia/Shanghai）。范围：只在代码/脚本层及 macOS 纯逻辑测试；
Windows 11 ARM64（x64 模拟层） Parallels 实机验证另行记录在 `windows-vm-test-20261227/README.md`。
A-10 仍未关闭（仍无 Windows 原生桌面壳，Windows 10/ARM64/32 位、完整普通用户日常流程未覆盖）。

## S-669：当前用户登录启动（可选）

- 新增 `windows/autostart.py`、`windows/开机启动.cmd`；只读写
  `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 的「知识中枢」值，不改系统服务、
  计划任务或其它启动项。
- 命令：`"<runtime>\venv\Scripts\pythonw.exe" "<安装目录>\windows\kbctl.py" start`；
  `pythonw` 不显示控制台，`kbctl` 自己把四个服务的日志写到文件。
- `windows/setup.py` 新增 `--autostart` / `--no-autostart`；默认不改已有设置。
  `windows/开机启动.cmd` 不带参数显示状态并询问，也可用 `--on/--off/--status`。
- 回归 `kb-next/tests/product/test_windows_autostart_s669.py` 4 条：fake winreg 往返、
  只删自己的值、pythonw→python 回退、命令/脚本契约；与 S-662/S-667 相邻合计 18 passed。
- 边界：测试用 fake winreg 验证，Windows 实机登录后是否真的启动见真机记录；不宣称
  Windows 10/ARM64/32 位已经验收。

## S-670：卸载器与安全删除边界

- 新增 `windows/uninstall.py`、`windows/卸载知识中枢.cmd`。
- 默认：停止四个本地服务 → 删除 `HKCU` 的「知识中枢」启动项 → 删除
  `<程序目录>\runtime\`（两个 venv、模型、缓存）；**知识根、其中全部数据和应用级
  `%APPDATA%\知识中枢\知识存储位置.txt` 始终保留。**
- `--keep-runtime`：只停服务、删启动项，保留运行环境。
- `--remove-program`：还在进程退出后删除整个程序目录；必须先通过
  `program_removal_problem()`：目录里要有 `windows/setup.py`、`windows/kbctl.py`、
  `config.py`、`kb-next/main.py` 四个标记；不能是用户主目录/磁盘根/系统目录；知识根
  不能在程序目录内；程序目录内如果存在旧 `data/` 或 `sources/` 数据也拒绝整删。
- 退出后清理：写临时 `.cmd`，等待当前 Python PID 退出，最多 60 秒，`rmdir /s /q`
  失败会重试 10 次；由 `schedule_cleanup()` 以 `DETACHED_PROCESS` 启动。
- 回归 `kb-next/tests/product/test_windows_uninstall_s670.py` 9 条：默认只删 runtime、
  拒绝知识根在程序目录内、拒绝非程序目录、拒绝旧 data、允许干净专用目录、
  `--keep-runtime`、清理命令等待/引用、临时目录直接删除、cmd 契约。

## S-671：中文 Windows 管道重定向输出的 GBK 崩溃

- **实机复现**：Windows 11（10.0.22000）上提取 2.0.53 zip 后，在 `chcp 65001` 下用
  `py -3.12 windows/setup.py --check`（Parallels 远程执行，stdout 为管道）：
  `UnicodeEncodeError: 'gbk' codec can't encode character '\u2713'`，发生在
  `print_inspect()` 的 ✓。
- 根因：管道/重定向下 Python 的 stdout 编码跟随 ANSI 代码页（中文 Windows 为 GBK），
  打印 ✓ 等字符失败；控制台窗口可能因 Unicode API 不暴露这个问题。
- 修法：`windows/console.py::use_utf8_stdio()` 在 setup/kbctl/autostart/uninstall 的
  `main()` 开头把 stdout/stderr 重新配置为 UTF-8（errors=replace）；六个 `.cmd`
  加 `set "PYTHONUTF8=1"`；`windows/build_zip.py` 必需清单加 `console.py`。
- 回归 `kb-next/tests/product/test_windows_utf8_stdio_s671.py` 3 条：真实 GBK
  `TextIOWrapper` 重配后写 ✓ 为 UTF-8 字节、stdout/stderr 为 None 不崩、入口与 cmd
  契约。

## 工程验证

- S-669/S-670/S-671 新增 16 条 + 相邻 Windows 安装/控制测试，定点合计 **30 passed**（27 + S-671 的 3 条）；加上 S-672–S-674 的 7 条，全量 `test_windows_*.py` 最终 **82 passed**（`windows-vm-test-20261227/windows-regressions.txt`）。
- S-669/S-670 完成后完整 `kb-next/scripts/check.sh`：
  **1576 passed + 180 passed**（63.16s + 1.99s；hv 71s / 0.82GB / 98%，rc=0），
  原始日志 `full-check-s669-s670-raw.log`。
- S-671 后完整门禁与 Windows 11 实机结果见 2.0.54 发布证据与
  `windows-vm-test-20261227/README.md`。

## 边界

- 本轮没有 Windows 原生桌面壳；A-10 不关闭。
- 不改 macOS 受保护隐私设置；为启动本机 Parallels Windows 11 做测试，临时关闭了
  该 VM 的「自动共享摄像头/蓝牙」（备份 `config.pvs`，详见真机证据），启动后恢复。
- NAS/Hnas 未动；A-01/A-03/A-06/A-07/A-09/A-12/A-13 未碰。
