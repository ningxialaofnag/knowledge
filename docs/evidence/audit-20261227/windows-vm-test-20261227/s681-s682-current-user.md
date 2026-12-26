# S-681 / S-682：Windows 11 当前用户实测（2.0.60）

日期：2026-12-27 05:50–06:13。VM：Parallels `Windows 11`，Windows 11
10.0.22000.2538 x64；用户 `kevinfang4787\kevin`，**console session 1 的交互桌面**
（不是此前的 SYSTEM session）。

## S-681：8765 被 BaiduPinyin 占用

- 首次用 2.0.60 初版源码包（`sha256 93b29ed8…`）在当前用户首装：
  两个 venv、旧站/智能体依赖、ONNX+tokenizer 模型均成功（`setup.py --check`
  全部 ✓），`setup.py` 却在 `start_services` 后返回 1。
- `C:\kb-root60\日志\gateway.log`（[`s681-gateway-8765-conflict.log`](s681-gateway-8765-conflict.log)）：
  `tcp listener failed on 127.0.0.1:8765 ... PermissionError(13)`；
  `netstat -ano` 显示 PID 7548 监听 `0.0.0.0:8765`，CIM 确认是
  `C:\Program Files (x86)\Baidu\BaiduPinyin\...\BaiduPinyin.exe`。
- 修复：`windows/kbctl.py` 新增 `choose_free_ports` / `prepare_ports` / `load_ports`；
  `start/restart` 在未显式传 `KB_*/RAG_*` 时选空闲端口并写
  `%APPDATA%\知识中枢\服务端口.json`（[`s681-ports-state.json`](s681-ports-state.json)）；
  `status/stop/logs`、kbshell、setup、uninstall 都读回；显式端口设置仍优先。
  实现与测试见 `kb-next/tests/product/test_windows_ports_s681.py` 6 条。
- **实机 overlay 复测**（`s681-phase2-overlay.ps1`、`s681-phase2-overlay-transcript.log`；
  为验证新代码，临时把新 kbctl/kbshell/setup/uninstall 覆盖到已装目录）：
  `kbctl.py start` 退出 0；status：api 8767、app 8770、agent 8771、gateway 8766；
  `kbctl.py status` 退出 0；监听均为 `127.0.0.1`，输入法的 `0.0.0.0:8765` 保留不动
  （没有杀用户程序）。`kbshell.py --check` → `KB_SHELL_CHECK_OK 桌面窗口可启动`。

## S-680 当前用户实机（overlay 后的窗口壳）

- 用 `Start-Process pythonw.exe windows/kbshell.py`：进程存在，主窗口 hwnd 67634、
  title「知识中枢」；`Get-CimInstance` 看到 6 个 `msedgewebview2.exe` 子进程。
  截图 [`windows-shell-2.0.60-focused.png`](windows-shell-2.0.60-focused.png) 显示
  真实「知识中枢 / 工作台 / 智能写作」界面（8766 的 UI，不是浏览器标签）。
  `shell.log`（[`s681-shell-launch-close-keep.log`](s681-shell-launch-close-keep.log)）
  记录 api/app/agent/gateway 全部已在/就绪。
- **单实例**：窗口在时再启动一次，第二 PID 10132 退出 0；只保留第一组
  6860/8972 进程与一个主窗口；`status` 仍 0。
- **关闭停服务**：对 hwnd `PostMessage WM_CLOSE`；窗口进程 8972 在 2 秒内消失；
  `kbctl status` 退出 1；8766/8767/8770/8771 监听全部消失，只有 BaiduPinyin 的
  8765 仍在；log 记录停止 gateway 8752 / agent 5004 / app 6244 / api 4932。
- **`--keep-running`**：用 `.cmd --keep-running` 起窗并关闭；`status` 退出 0，
  8766/8767/8770/8771 仍监听；随后手工 `kbctl.py stop` 退出 0、status 退出 1。

## S-682：LF-only `.cmd` 在当前用户不能可靠启动

- 同一条 `启动知识中枢.cmd`（291 B，LF-only）经 `Start-Process` 没打开窗口；
  PowerShell `cmd.exe /c` 调用报 `'et'`/`'st'` 两次命令错误（见对话中 06:10
  的捕获）。
- 用 `File.WriteAllBytes` 把同一路径覆盖为 **303 B、CRLF** 的启动脚本
  （`sha256 82f0cde5…`）后，`Start-Process`（等价双击）成功打开窗口
  （[`windows-shell-2.0.60-crlf-cmd.png`](windows-shell-2.0.60-crlf-cmd.png)；
  hwnd 133214，四服务就绪）。说明是 LF-only 而非 pythonw/WebView2 引起。
- 修复：6 个 `windows/*.cmd` 全部转 CRLF；新增 `.gitattributes`
  `*.cmd text eol=crlf`；`test_windows_cmd_crlf_s682.py` 1 条回归，验证
  `git archive` 产出。

## 边界

- 以上是 **Windows 11 ARM64（x64 模拟层） 当前用户会话**；Windows 10、ARM64/32 位、
  真实 PaddleOCR 首次模型下载/识别、杀毒拦截、图形安装/卸载向导与完整日常流程
  仍未验收。A-10 不关闭；NAS/Hnas 未动。
- 初次安装时是先用 2.0.60 初版包装好依赖/模型，再用 overlay 验修复；最终
  2.0.60 包的重装结果补在发布证据中。
