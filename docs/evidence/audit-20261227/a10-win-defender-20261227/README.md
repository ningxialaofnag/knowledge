# Windows 专项追加验收：非提升交互会话与 Windows Defender（2.0.69）

时间：2026-12-27 15:16–15:21（Asia/Shanghai）。无产品代码、配置、版本或发行版改动；
这是 2.0.69 发布后的追加只读验收。

## 环境

- 宿主机：本机 Mac；VM `Windows 11`（Parallels Desktop），仍处运行状态。
- 客户机：Windows 11 专业版 10.0.22000，OS 架构 ARM64，x64 模拟层中运行
  Python 3.12.10 AMD64；该模拟层无 AVX（见
  [`../windows-vm-test-20261227/s685-architecture.txt`](../windows-vm-test-20261227/s685-architecture.txt)）。
- 交互账号：`KEVINFANG4787\kevin`，**`ELEVATED=False`**；进程会话 1，`explorer`
  也在会话 1；`pythonw.exe` PID 8316 的 `MainWindowTitle=知识中枢`，PID 5984 为
  同会话的 WebView2 辅助进程（`08-gui-session.txt`）。管理员组的令牌属性为
  `Group used for deny only`（UAC 筛选令牌）。
- 安装副本：`C:\kb60\知识中枢-2.0.60`，升级后 `/api/about` = 2.0.69 /
  `032c9d4a22390bc19e5697f8b3f3a749e38b4f3d`；知识根 `C:\kb-root60`。

## Windows Defender 状态

- `Get-MpComputerStatus`：`AntivirusEnabled=True`、`RealTimeProtectionEnabled=True`、
  `BehaviorMonitorEnabled=True`、`IoavProtectionEnabled=True`；防病毒签名
  `1.467.193.0`（`02-mpstatus.txt`）。
- 以 SYSTEM 身份只读查看 `Get-MpPreference`：`ExclusionPath`、`ExclusionExtension`、
  `ExclusionProcess` 均为空（非提升用户无权查看排除项，故用 SYSTEM 只读核对）；
  `Get-MpThreat` 与 `Get-MpThreatDetection` 均为空（`04-defender-system.txt`）。
- Windows 安全中心报告 `Windows Defender`，productState `397568`。

## 对 2.0.69 官方 Windows ZIP 的自定义扫描

- 扫描文件：`知识中枢-2.0.69-Windows-x64.zip`，**54,203,164 字节**，
  SHA-256 `38b914e3e785dd164a34d2556a3b68685a805551824884a1ff867b2bb55e2804`，
  与 2.0.69 发布证据中的 Windows 包完全一致（宿主机与客户机 `Get-FileHash` 两侧一致）。
- 扫描器：`C:\ProgramData\Microsoft\Windows Defender\Platform\4.18.26110.10-0\X64\MpCmdRun.exe`。
- 命令：`MpCmdRun.exe -Scan -ScanType 3 -File <上述 ZIP>`；未关闭实时保护、
  未临时添加任何排除项。
- 结果：**退出码 0**，`Scanning ...zip found no threats.`；
  `DETECTED_THREATS=0`、`DETECTED_ITEMS=0`；客户机整次操作耗时 31.3 秒
  （`06-defender-custom-scan.txt`、`09-defender-scan-windows-raw.txt`）。
- 扫描后 15:19:41 四服务 `/health` 全为 HTTP 200；网关 `/api/about` 仍为
  2.0.69 / `032c9d4a22390bc19e5697f8b3f3a749e38b4f3d`；WebView2 `pythonw`
  PID 8316 标题「知识中枢」仍在（`07-services-after-scan.txt`）。

## 结论与边界

- 该 Windows 11 ARM64 + x64 模拟层的 **Windows Defender 实时保护开启、无排除项、
  无历史检出**；对 2.0.69 官方 ZIP 的自定义扫描无威胁，扫描后服务与桌面壳仍正常。
  这只证明 Windows Defender 这一款防病毒产品在本环境下的该项验收，不等同于
  第三方杀毒/SmartScreen 行为，也不等同于真正 x86-64 或 Windows 10 的验收。
- 当前用户是管理员组成员但以**非提升令牌**运行；未新建标准非管理员本地账户，
  因此不把本次写成“标准用户验收通过”。
- 仍待真实 x86-64 / Windows 10、原生 ARM64/32 位、真实 PaddleOCR 与第三方杀毒
  等平台矩阵；Windows 专项（文档沿用 A-10 简称）不关闭。

## 原始文件

- `01-user.txt`、`02-mpstatus.txt`、`04-defender-system.txt`
- `05-zip-host-sha256.txt`、`06-defender-custom-scan.txt`
- `07-services-after-scan.txt`、`08-gui-session.txt`、`09-defender-scan-windows-raw.txt`
