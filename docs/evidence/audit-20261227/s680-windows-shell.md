# S-680：Windows WebView2 桌面窗口壳（2.0.60）

日期：2026-12-27。代码提交：`f201299fa`。范围是 A-10 中可独立落地的 Windows
桌面窗口；**不关闭 A-10**。

## 现象与根因

2.0.59 的 Windows 入口只有 `windows\启动知识中枢.cmd`：先 `kbctl.py start`，再
`start "" http://127.0.0.1:8765/` 交给默认浏览器；没有自己的应用窗口，也谈不上
窗口与服务的生命周期绑定。A-10 一直把「Windows 桌面壳」列为未完成项。

## 修法

- 新增 `windows/kbshell.py`：
  - 复用 `windows/kbctl.py` 的知识根、四端口和四服务契约；启动服务成功后才创建
    pywebview 窗口（`gui='edgechromium'`，Edge WebView2）。
  - 关闭窗口默认调用同一 `kbctl.stop()` 停四个服务；`--keep-running` 可保留服务。
  - 单实例锁在 `<知识根>\日志\.kbshell.lock`，第二次运行用 Win32 `FindWindowW`
    唤起已有标题为「知识中枢」的窗口；锁是操作系统文件锁，进程退出自动释放。
  - 缺少 pywebview/WebView2 或窗口创建失败时：前者回退默认浏览器，后者停止已启动
    的服务并弹 Windows 消息框；日志写 `<知识根>\日志\shell.log`（pythonw 无控制台）。
  - `--check` 检查 pywebview、pythonnet/WebView2 装载及 Edge WebView2 版本。
- `windows/启动知识中枢.cmd` 改由 `pythonw.exe` 启动窗口壳；`windows/setup.py`
  首次安装启动服务后优先开壳，窗口壳不可用回退浏览器，并在旧站依赖探针中加入
  `webview`；`windows/build_zip.py` 的必需文件加入 kbshell。
- `deploy/requirements-windows.txt` 增加 `pywebview==6.2.1`（Windows 依赖自动带
  `pythonnet==3.2.1`、`clr-loader==0.3.1`、`cffi`、bottle、proxy-tools），
  `THIRD-PARTY-NOTICES.md` 记录 BSD-3-Clause/MIT 与上游地址。

## 验证

- 新增 `kb-next/tests/product/test_windows_shell_s680.py` 9 条：启动→窗口→关闭、
  keep-running、单实例唤起、WebView2 缺失回退、启动失败不误停、窗口失败清理、
  pywebview 参数、`--check`、启动脚本/打包/许可契约。
- 相邻 Windows 测试：S-680 单独落地时 **98 passed**（7.56s，
  `windows-regressions-2.0.60.txt`）；合入 S-681/S-682/S-683/S-684 后
  **109 passed**（8.20s，`windows-regressions-2.0.60-final.txt`）。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-shell-s680`）：**1602 passed +
  180 passed**（62.28s + 2.00s；hv 68s / 0.81GB / 100% 单核；rc=0，
  `full-check-shell-s680-raw.log`）。版本与文档同步后的版本树另跑 hv
  `kb-check-2060`：同样 **1602 + 180 passed**（114.44s + 2.62s；hv 121s /
  0.82GB；rc=0，`full-check-2060-raw.log`）。
- `uv pip compile --python-platform windows --python-version 3.12` 通过
  （`windows-pywebview-resolve-2.0.60.txt`）：`pywebview==6.2.1`、
  `pythonnet==3.2.1`、`clr-loader==0.3.1`、`cffi==2.1.1`、bottle、proxy-tools 可解析。
- 运行壳测试时曾在 `hv` 内因 PATH 缺 uv 而 3s 退出（`找不到 uv`，不属于产品失败）；
  设置 `UV=…/uv` 与 `UV_NO_SYNC=1` 后重跑通过，日志见
  `full-check-shell-s680-hv.log` 与 hv 原始日志 `~/Library/Logs/heavy/20261227-054115_kb-check-shell-s680.log`。
- **Windows 11 当前用户会话**（后续 S-681/S-682 验证）实际显示了
  WebView2 窗口并完成单实例、关闭停服务、`--keep-running`；见
  `s681-s682-current-user.md` 与同目录截图。

## 仍未做

- **Windows 11 当前用户窗口显示、关闭停服务、单实例、`--keep-running` 已实测**；
  升级后 requirements 安装、Windows 10 与完整 GUI 流程仍未验收。
- Windows 10、ARM64/32 位、真实 PaddleOCR 首次模型下载/识别、杀毒软件拦截未验收；
  仍没有图形安装/卸载向导。
- A-10 未关闭；NAS/Hnas 未动；A-01/A-03/A-06/A-07/A-09/A-12/A-13 未碰。
