# A-10 续验：Windows 2.0.67 登录后自启动、重启后数据与对话

2026-12-27 13:20–13:25 CST。Parallels `Windows 11`，**Windows 11 ARM64 + x64 模拟层**
（Python 3.12.10 AMD64，无 AVX）；安装目录 `C:\kb60\知识中枢-2.0.60`（已通过官方升级到
2.0.67），测试知识根 `C:\kb-root60`。Mac 生产未参与，本轮无产品代码改动、无新版本。

## 一、登录自启动实测

1. **基线**：`/api/about` = 2.0.67 / `4c63ef252f35e4af1038d026e5b3efe92fd3df2a`；
   `/api/stats` docs 9 / compiled 8 / kpages 8；WebView2 窗口 `pythonw` PID 10192，
   `MainWindowHandle=395546`；HKCU Run 里没有「知识中枢」值（登录自启关闭）。
2. **开启**：`runtime\venv\Scripts\python.exe windows\autostart.py --on` 退出 0，
   写入
   `"C:\kb60\知识中枢-2.0.60\runtime\venv\Scripts\pythonw.exe" "C:\kb60\知识中枢-2.0.60\windows\kbctl.py" start`。
3. **关闭窗口**：向 PID 10192 发 WM_CLOSE，窗口退出；8766/8767/8770/8771 四端口全部
   DOWN。
4. **重启**：`shutdown.exe /r /t 0 /f` 返回 0；宿主 `prlctl exec` 在 VM 断开时返回 255，
   这是重启导致连接中断，不是 Windows 关机失败。
5. **没有手动启动，登录后由 HKCU Run 拉起**：重启后约 50 秒首次探测时只有旧站
   8770=200，8766/8767/8771 尚在启动；13:22:20 复测四服务全部 200：
   - `/api/about` = 2.0.67 / `4c63ef252f35e4af1038d026e5b3efe92fd3df2a`
   - `/api/health` = ok；`/api/stats` docs 9 / compiled 8 / kpages 8（测试数据保留）
   - 10 个 `python.exe` 的 `MainWindowHandle=0`，HKCU Run 仍为上面的命令
   - 该登录启动只拉起后台四服务，不打开桌面窗口（命令只调用 `kbctl.py start`）。
6. **打开桌面窗口**：在服务已在运行的情况下，用与 `windows\启动知识中枢.cmd` 相同的
   `pythonw windows\kbshell.py` 重开（测试时带 WebView2 CDP 调试端口）。真实 WebView2
   页面 `http://127.0.0.1:8766/?page=agent`，标题「知识中枢」，窗口句柄 131478；页面
   导航到 dash / docs / wiki / search / settings 均加载，`Runtime.exceptionThrown` /
   console error 为 0。首页显示 **v2.0.67**、**知识页 8**；Wiki 显示 **9 文档 / 8 页面 /
   9 知识块**；系统设置概览显示 9 文档、8 知识页、103 节点、204 边。
   （测试脚本列出的 `kpages` 不是导航项，`clicked=False` 属预期；知识页数量以接口与
   页面显示为准，不是产品失败。）
7. **重启后模型与对话**：真实智能写作页仍列出 `deepseek-flash`、`deepseek-v4-pro`
   两个模型和重启前对话历史；发送
   「请只回复这一句，不要调用任何工具：WIN2067-S705 重启后对话链路正常。」，
   模型实际回复 **「WIN2067-S705 重启后对话链路正常。」**，0 console/page error。
8. **恢复**：`autostart.py --off` 退出 0，HKCU Run 的「知识中枢」值读回为空；关窗后四
   端口 DOWN；`shutdown.exe /s /t 0 /f` 后宿主 `prlctl status` 为 **stopped**。

## 二、证据

- 登录自启动过程：`a10-windows-logon-autostart.txt`（原 PowerShell 进度流
  CLIXML 噪声已去除；约 50 秒首次探测的时序和部分服务未就绪状态原样保留）
- 重开桌面窗口：`a10-windows-gui-reopen.txt`、`a10-windows-reopen-settings.png`
- 重启后智能写作：`a10-windows-agent-chat-after-reboot.txt`、
  `a10-windows-agent-chat-after-reboot.png`
- 驱动脚本：`scripts/a10_gui_reopen.py`、`scripts/a10_agent_chat_after_reboot.py`

## 三、边界

- 这是真实 Windows 内核 / 文件系统 / WebView2 / 注册表重启流程，但环境仍是
  **Windows 11 ARM64 + x64 模拟层**、无 AVX。真正 x86-64、Windows 10、原生 ARM64/32 位、
  真实 PaddleOCR、杀毒拦截等仍未验收，**A-10 不关闭**。
- 登录自启动仅启动后台四服务，不会自动弹出窗口；登录后需双击
  `windows\启动知识中枢.cmd` 打开窗口。这一点已在 `docs/安装-Windows.md` 写明。
- 本轮没有改产品代码、版本、服务或生产数据；NAS/Hnas 未动，用户个人文件未动。
