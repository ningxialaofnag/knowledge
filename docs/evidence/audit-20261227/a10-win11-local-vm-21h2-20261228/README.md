# A-10 · 本机 Parallels Windows 11 ARM64 VM（21H2）实地核对：2.0.72 正式包被安装器安全拒绝（无 AVX）

时间：2026-12-28 01:27–01:45（北京时间）。对象：本机 Parallels Desktop 27.1.0 (58756) 的
`Windows 11` 虚拟机，宿主机 `/Users/kevin`。**无产品代码改动、无版本改动、不动生产与 NAS。**

## 结论

- 用户 01:25 告知“虚拟机装好、Windows 装好、里面安装的东西都在”。开机实查：**该 VM 是旧的
  Windows 11 专业版 10.0.22000（21H2）ARM64 客户端桌面（ProductType=1，InstallDate 2022-04-01）**，
  是宿主用户 kevin 的个人环境（桌面/下载有大量个人文件与软件）；全盘搜索未发现任何知识中枢安装、
  ZIP 或 Python 3.12（`kbctl.py`/`kbshell.py`/`KnowledgeHub*.zip`/`setup.py` 均无命中，
  `C:\Users\kevin\AppData\Roaming\知识中枢` 不存在，PATH/注册表无 Python）。**此前的测试环境已不在
  这台 VM 里，“测试环境还在”的判断不成立**，已更正 HANDOFF。
- 在 VM 内用 python.org 官方安装包装好 64 位 Python 3.12.10（`C:\kb-test\python`；安装包 SHA-256
  `67b5635e80ea51072b87941312d00ec8927c4db9ba18938f7ad2d27b328b95fb` 与宿主另行下载核对一致），
  实测该环境 **AVX=False、AVX2=False**（`IsProcessorFeaturePresent(39/40)`）。
- 从 Gitee release 下载 2.0.72 正式 Windows ZIP：54,223,182 B，SHA-256
  `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`（与既有证据一致），
  解压到 `C:\kb-test\app\知识中枢-2.0.72`（3,997 个文件）。
- `python windows\setup.py --check --json` → **rc=1**、`ok=false`（全新未装，`steps` 七项皆 false，
  python=3.12.10 / win-amd64 被接受）；`python windows\setup.py --root C:\kb-test\kb-root --yes --no-start`
  → **rc=1**，输出「安装失败：当前 Windows 环境的处理器（ARM64）不提供 AVX，PaddlePaddle/PaddleOCR
  无法加载，扫描件 OCR 不可用。这常见于 Windows ARM64 上运行 x64 Python 的模拟层；请改用支持 AVX 的
  Windows x64，或暂不使用扫描件 OCR。」——**明确、快速拒绝，不开 venv、不建知识根、不起服务、
  不改自动启动**（`VENV_EXISTS=False`，kb 相关进程无，8765 监听者是原有的 baidupinyin.exe）。
- 因此本次**不构成**全新安装、真实 OCR、四服务或桌面壳通过；这些在本机 21H2 VM 上按设计不可行
  （Parallels 的 Windows 11 ARM x64 模拟要 25H2 / build 26200 起才由 Prism 暴露 AVX）。
  既有通过证据仍是 GitHub 托管 **25H2** 的四轮：全新安装+真实 OCR+四服务
  （`a10-windows-11-arm-client-20261227/`）、MOTW/32 位拒绝（`a10-windows-11-arm-smartscreen-20261228/`）、
  WebView2 桌面壳（`a10-win11-arm-gui-20261228/`）、标准非管理员用户（`a10-win11-arm-stduser-20261228/`）。
  **A-10 不关闭**（Windows 10 / Windows 11 x64 原生客户端桌面、商业杀毒实时防护与 SmartScreen 下载信誉未验收）。

## 环境与实测

| 项 | 实测 | 证据 |
|---|---|---|
| 宿主 / VM | Parallels Desktop 27.1.0 (58756)；VM `Windows 11`，启动前为 stopped；配置 `PauseIdleVM=1`（约 150 s 空闲自动暂停） | `vm-host-env.txt` |
| 客户机 | Microsoft Windows 11 专业版 10.0.22000 build 22000（21H2），ARM 64 位，ProductType=1，InstallDate 2022-04-01，4 vCPU 均为 Apple Silicon | `vm-environment.txt` |
| Python | 3.12.10 64 位 win-amd64 装于 `C:\kb-test\python` | `vm-environment.txt`、`scripts/install_python.ps1` |
| CPU 特性 | SSE4.2 True；**AVX False；AVX2 False** | `vm-avxcheck.txt`、`scripts/avxcheck.py` |
| 正式 ZIP | 54,223,182 B；SHA-256 `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`；3,997 个文件解压 | `vm-install.err` 同轮输出 |
| `--check --json` | rc=1、ok=false；python 3.12.10 / win-amd64 通过，步骤七项皆 false | `vm-check.json` |
| 安装尝试 | rc=1；「安装失败：当前 Windows 环境的处理器（ARM64）不提供 AVX…或暂不使用扫描件 OCR。」 | `vm-install.err` |
| 失败后状态 | `VENV_EXISTS=False`；无 kb 进程；8765 监听为原有 `baidupinyin.exe`（pid 8652） | `vm-environment.txt`、`port8765-pid.txt` |

## 边界与对宿主/VM 的改动

- 本机 21H2 VM 上只做了“环境事实核对 + 安装器拒绝行为验证”，**不是** Windows 10、Windows 11 x64
  原生、25H2 ARM64 或商业杀毒/SmartScreen 信誉验收；不支持环境下的拒绝不等于支持环境的通过。
- 为便于实查，操作期间临时把该 VM 的 `config.pvs` **`PauseIdleVM` 1→0**（原配置备份
  `/tmp/config.pvs.before-autopause-off.1798392990.bak`）；实测结束后已**还原为 1 并正常关机**（`prlctl list -a` 显示 stopped、config XML 校验通过）。
  其余 VM 配置、宿主系统配置未动。
- VM 内只新增 `C:\kb-test\`（Python 3.12.10、2.0.72 ZIP 与解压副本、日志）并用共享目录
  `\\Mac\Home\kb-vm-share` 传脚本/取回日志；未动 kevin 的个人文件与程序。
- 未改产品代码、配置、服务、版本（仍 2.0.72）；未动生产/NAS。
- 若要让本机 VM 也跑通完整流程，需要把客户机升到 Windows 11 25H2（Prism 才暴露 AVX）——本轮未做。

## 复现

`scripts/install_python.ps1`（装 Python）→ `scripts/verify_2072.ps1`（下载/核 hash/解压/`--check`/安装尝试）→
`scripts/verify_2072_clean.ps1`（UTF-8 原始输出与环境采集）。均为在 VM 内通过
`prlctl exec 'Windows 11' powershell -NoProfile -ExecutionPolicy Bypass -File '\\Mac\Home\kb-vm-share\<脚本>'` 执行。


## 门禁（文档/证据改动后）

- `./scripts/kb_ver.sh --check` → ✓ 版本一致 2.0.72
- `./venv/bin/python scripts/kb_release.py --check-docs` → ✓ 文档里没有陈旧的版本下载链接
- `./venv/bin/python scripts/kb_download_page.py --check-docs` → ✓ 下载页已是最新
- `git diff --check` → 无输出；`bash scripts/secret_scan.sh --staged` → 阻断 0 项
- 完整门禁（hv `kb-check-vm21h2-final`）→ **1662 + 182 passed**（86 s / 峰值 0.88 GB / rc0；`final-gate.log` 为本目录 hv 日志副本）
