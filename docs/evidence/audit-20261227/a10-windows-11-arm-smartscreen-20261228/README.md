# A-10 · Windows 11 ARM64 客户端桌面补验：MOTW 安全警告与 32 位 Python 拒装（2.0.72）

时间：2026-12-27 16:13:01Z–16:16:15Z（北京时间 2026-12-28 00:13–00:16）。
对象：2.0.72 正式 Windows ZIP（`KnowledgeHub-2.0.72-Windows-x64.zip`，54,223,182 B，
SHA-256 `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`）与 python.org 官方
`python-3.12.10-embed-win32.zip`（9,960,069 B，SHA-256
`084b9eb24cb848605c895d05b738fbc2572efc8b4c18c415a824065864a2b853`，本地对同一 URL 复算）。
**无产品代码、无版本改动、不安装产品、不启动服务、不动生产与 NAS。**

## 本轮补的是哪两项

A-10 边界里此前只做过 ClamAV/Defender **静默文件扫描**，没有覆盖「从浏览器下载后双击官方入口」的
实际拦截提示；32 位也只是代码层拒绝，没在真实 Windows 上用官方 32 位解释器跑过安装预检。
本轮在同一 GitHub 托管 `windows-11-arm` 客户端桌面镜像上补这两项。

## 环境与运行

| 项 | 实测 |
|---|---|
| 运行 | [52135782244](https://github.com/ningxialaofnag/knowledge/actions/runs/52135782244)（`run_number=1`，job `161212920205`，`conclusion=success`，16:13:01Z–16:16:15Z，`elapsed_s=106.4`），临时分支 `a10-win11-arm-smartscreen-2072`（head `d5fe103fa1e10e1b15b597664d62c09a96ae6fc7`） |
| 运行器 | GitHub 托管 `windows-11-arm`：Windows 11 Enterprise **25H2** 10.0.26200，ARM64 客户端桌面（`InstallationType=Client`），交互会话 2（`user_interactive=true`、`explorer` 在 s2、1024×768） |
| 解释器 | 官方 `python-3.12.10-amd64.exe` 装的 x64 Python 3.12.10（`win-amd64`，Prism x64 模拟，只用来跑探针，不安装产品）；另下载官方 32 位 embeddable `python-3.12.10-embed-win32.zip` 作被拒对象 |
| 证据 | `runner/` 为上传 artifact 原样内容；`scripts/` 为本次临时分支的脚本与工作流；`job-log.txt` 为全部步骤日志，唯一脱敏：upload-artifact 日志中的 11 位 Artifact ID 替换为 `<artifact-id>`；`github-actions.json` 记录运行/作业/产物与 artifact zip 的 SHA-256 |

## 结果一：带互联网标记的官方入口 `.cmd` 会弹 Windows 安全警告

- 方法：把官方 2.0.72 ZIP 解压后，给两个用户入口写入 NTFS `Zone.Identifier`
  （`[ZoneTransfer]` + `ZoneId=3`，模拟浏览器下载标记），再用 `os.startfile`
  （ShellExecute，与资源管理器双击同一路径）打开。**没有点 Run/运行**，检测到窗口后用取消/关闭关闭。
- 对照（`runner/control.json`、`runner/control-*-observe.json`）：
  - 无标记 `.cmd`：没有弹窗，脚本执行（marker 文件写入成功）。
  - 带标记的同一对照 `.cmd`：弹出 `Open File - Security Warning`，取消后 marker 在关闭前/后都不存在
    —— 说明「MOTW → 提示 → 不运行」机制在该镜像可用（`motw_prompt_mechanism_observed=true`）。
- 官方入口实测（`runner/entries.json` 与 `runner/*-observe.json`）：
  - `安装知识中枢.cmd`：`ZoneId=3` 回读为 `[ZoneTransfer]\nZoneId=3\n`；弹出窗口标题
    **Open File - Security Warning**（窗口类 `#32770`），子控件文本包括
    `The publisher could not be verified.  Are you sure you want to run this software?`、
    `Publisher: Unknown Publisher`、`Type: Windows Command Script`、按钮 `Run` / `Save` / `Cancel`。
    取消/关闭后 ShellExecute 抛 `WinError 1223`（用户取消），没有新进程，`install_started_after_probe=false`。
  - `启动知识中枢.cmd`：同样弹 `Open File - Security Warning`（Unknown Publisher / Windows Command Script）；
    取消后无进程启动。
- 说明：这是 Windows 附件管理器的 **文件打开安全警告**（带互联网标记的未知发布者脚本），不是
  Microsoft Defender SmartScreen 的「Windows 已保护你的电脑」信誉拦截；本次
  `runner/smartscreen-settings.json` 里 `EnableSmartScreen` / `ShellSmartScreenLevel` 与相关注册表值
  均未读到（null）。
- 结论：用户从浏览器下载官方 ZIP 并解压后首次双击 `.cmd` 入口，会看到上述安全警告；确认来源后
  可点 Run 继续，点 Cancel/关闭则不运行。SmartScreen 下载信誉/实时防护拦截仍未验收。

## 结果二：官方 32 位 Python 3.12.10 被安装器明确拒绝

- 官方 `python-3.12.10-embed-win32.zip` 在 ARM64 主机上可运行：`runner/python32-probe.json` →
  `version=3.12.10`、`bits=32`、`platform=win32`、`machine=ARM64`。
- 用它运行正式包 `windows\setup.py --check --json`：**rc=1、ok=false**，`python_bits=32`、
  `python_platform=win32`、`python_problem="Windows 安装器需要 64 位 Python 3.12（当前是 32 位）。
  请安装 64 位（x64）版本后重开。"`（`runner/python32-precheck.json` / `runner/python32-precheck.log`）。
- 结论：32 位不受支持在真实 Windows 上按设计明确拒绝，不会误解为可用。

## 截图说明

`runner/control-motw-dialog.png`、`runner/install-entry-dialog.png`、`runner/start-entry-dialog.png`
拍到的是该运行器登录后的 OOBE 隐私设置窗口（前台覆盖），**没有拍到安全警告弹窗**；
弹窗内容以同目录 `*-observe.json` 的窗口枚举与子控件文本为准，不依赖截图。

## 测试侧修正（非产品缺陷）

- 第 1 次运行 [52134148169](https://github.com/ningxialaofnag/knowledge/actions/runs/52134148169)
  （head `1c7ada002`）卡在 `os.startfile`：`ShellExecute` 在安全警告弹窗未关闭前阻塞，主线程无法轮询到窗口
  （约 10 分钟无进展，已取消）。
- 改为 `os.startfile` 放后台线程、主线程轮询窗口并关闭弹窗，并把进程快照换成 `tasklist`；
  第 2 次运行一次成功（106.4 s）。

## 边界（A-10 仍不关闭）

- 本轮是 **Windows 11 Enterprise ARM64 客户端桌面（25H2）+ Prism x64 模拟**；**不是**
  Windows 10 客户端桌面、**不是** Windows 11 x64 原生客户端桌面，也不是原生 ARM64 / 32 位支持。
- 只验证了「文件打开安全警告 + 32 位拒绝」；**商业杀毒实时防护、SmartScreen 下载信誉
  / Windows 已保护你的电脑拦截仍未验收**。
- 未改产品代码/版本/配置/服务，未安装产品，未动 NAS/Hnas。

## 门禁（文档/证据改动后）

- `./scripts/kb_ver.sh --check` → ✓ 版本一致 2.0.72
- `./venv/bin/python scripts/kb_release.py --check-docs` → ✓ 文档没有陈旧下载链接
- `./venv/bin/python scripts/kb_download_page.py --check-docs` → ✓ 下载页已是最新
- `git diff --check` → 无输出；`bash scripts/secret_scan.sh` → 阻断 0
- 完整门禁（hv `kb-check-a10-smartscreen-final`）→ **1660 + 182 passed**（81 s / 0.95 GB / rc0；`final-gate.log` 为本目录中的 hv 日志副本）
