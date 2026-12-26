# S-684：Windows 安装器误判缺 WebView2（2.0.60）

日期：2026-12-27 06:24–06:42。Windows 11 ARM64（x64 模拟层） 当前用户
`kevinfang4787\kevin`（console session 1）。

## 现象

从 2.0.60 包（S-683 提交 `ba942f643` 构建）在空环境重走 `setup.py --yes
--root C:\kb-root60 --no-autostart`：

- 旧站/智能体 venv、依赖（含 pywebview 6.2.1）、ONNX/tokenizer、编码/导入自检、
  四服务均成功；`setup` 最终打印「安装完成」并回退默认浏览器。
- 但它也打印「桌面窗口暂时不可用：…（No module named 'webview'）」。
- 根因：`setup.py` 由系统 `C:\Program Files\Python312\python.exe` 执行，旧站
  venv 才有 pywebview；旧代码 `setup.start_services()` 直接
  `from windows import kbshell` 并调用 `webview2_problem()`，在系统 Python 里
  导入 `webview` 失败，于是即使 runtime venv 已装好也误判。

## 修法

- `windows/setup.py` 新增 `check_shell_problem(base, env, layout)`：
  用 `layout['venv_python']` 子进程执行 `windows/kbshell.py --check`，读回
  `KB_SHELL_CHECK_OK` / `KB_SHELL_CHECK_FAIL`；不再从系统 Python import 壳。
- 新增 `kb-next/tests/product/test_windows_shell_probe_s684.py` 3 条：验证用
  runtime venv Python 而非系统 Python、失败原因透传、源码不再直接 import kbshell。

## 实机复测（修复版 setup.py 覆盖）

- 此前安装的依赖/模型与四服务仍在；把 S-684 的 `setup.py` 覆盖到测试程序目录后
  重跑同一 `setup.py --yes --root C:\kb-root60 --no-autostart`：
  - `RETEST_SETUP_EXIT 0`（`s684-setup-retest.log`）
  - `pythonw` 窗口出现：PID 9872、hwnd 68590、title「知识中枢」；
  - 主窗口聚焦截图 [`final-install-shell-focused.png`](final-install-shell-focused.png)
    显示已成功打开真实 WebView2 首屏（工作台/智能写作）；
  - 同一时刻 `kbctl status` 退出 0，服务端口仍是 8766/8767/8770/8771（BaiduPinyin
    继续占 8765，未杀用户程序）。
- 证明安装器本身会优先打开桌面窗口，不是只有手动 `Start-Process kbshell.py` 才可。

## 最终 2.0.60 包（S-684 提交后重建）复测

- 先用修复后的 uninstall 卸载上一轮测试程序（`CLEAN_UNINSTALL_EXIT 0`、
  `APP_GONE_AFTER 27`），删除测试知识根/指针/端口状态；再从
  `dist/知识中枢-2.0.60-Windows-x64.zip`（HEAD `281427d7c` 构建）干净解压到
  `C:\kb60\知识中枢-2.0.60`。
- 第一次跑 setup 时测试 harness 自己把 `ErrorActionPreference=Stop` 用在合并
  stderr 的重定向 `*>` 上，onnxruntime 的未知 CPU 告警被 PowerShell 当终止错误，
  脚本在模型下载后结束（不是产品异常；应用目录、依赖/模型已写入）。改为不把
  stderr 告警当终止错误后，同一条 `setup.py --yes --root C:\kb-root60
  --no-autostart` 重跑：**`FINAL_SETUP_RERUN_EXIT 0`**。
- 同一修复版 setup 在运行时 venv Python 里成功探测 WebView2，并自动打开窗口：
  `pythonw` PID 10168 / hwnd 134140；`kbctl status` 退出 0；四服务在
  8766/8767/8770/8771（BaiduPinyin 仍占 8765）；截图
  [`final-package-shell-2.0.60.png`](final-package-shell-2.0.60.png) 显示
  真实 WebView2 首屏。日志 `s684-final-package-setup-rerun.log`。

## 验证汇总

- Windows 相关 **109 passed**（8.20s，`windows-regressions-2.0.60-final.txt`）。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-2060d`）：**1613 passed + 180
  passed**（117.42s + 2.83s；hv 126s / 0.82GB / 97% 单核；rc=0，
  `full-check-2060d-raw.log`）。
- 最终 2.0.60 包已用 `281427d7c` 重建；S-680…S-684 代码与测试在同一版本。
  A-10 仍未关闭：Windows 10、ARM64/32 位、真实 PaddleOCR、完整 GUI 流程未验收；
  NAS/Hnas 未动。
