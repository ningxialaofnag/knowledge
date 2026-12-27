# 知识中枢 2.0.72 发布与 Mac / Windows 官方升级证据

日期：2026-12-27 16:44–17:10（Asia/Shanghai）。基线 **2.0.71**。

## 一、本版修复（S-711）

Windows 11 ARM64 上用 **原生 ARM64 Python 3.12.10**（`win-arm64`、64 位）运行
2.0.71 安装器的 `--check --json`：`python_bits=64`、`python_problem=""`，入口把
解释器判为可用；真正安装会在加载仅 `win_amd64` 的二进制依赖轮子时失败。

根因：S-667 的 `python_problem()` 只检查版本与指针位数，而 ARM64 Python 同为 64 位。
此外 Windows ARM64 的 x64 模拟层里，AMD64 Python 的 `platform.machine()` 也返回
`ARM64`，因此必须看 Python 自身的构建平台 `sysconfig.get_platform()`，不能看主机
架构或 `platform.machine()`。

修法：`windows/setup.py` 导入 `sysconfig`，新增
`SUPPORTED_PYTHON_PLATFORM = 'win-amd64'`；`python_problem()` 在版本和位数之后
校验构建平台，只接受 `win-amd64`，拒绝原生 ARM64 Python 时说明当前平台并给出
Python 3.12 x64 的安装指引。`inspect_install()` 增加 `python_platform` 字段。
不新增原生 ARM64 支持，不改依赖清单。

新增 `kb-next/tests/product/test_windows_setup_python_arch_s711.py` 3 条回归。
旧 HEAD `288efe0c9` 临时 worktree **3 failed** → 修复后新回归与相邻安装器测试
**21 passed**；macOS 全部 31 个 `test_windows*.py` **127 passed**。真实 Windows
11 ARM64 上先跑 2.0.71 安装副本的原有 30 个 `test_windows*.py`：
**123 passed / 1 skipped**（41.59s）；升级 2.0.72 后跑 31 个文件：
**126 passed / 1 skipped**（33.83s）。完整门禁 `kb-next/scripts/check.sh`
**1652 + 182 passed**（hv `kb-check-2072-postbump`，68s / 0.84GB / rc0，
`../audit-20261227/s711-windows-arm64-python-arch/08-full-check-postbump-1652-182.txt`）。

真实 Windows 复现/复核使用 python.org 官方
`python-3.12.10-embed-arm64.zip`（10,413,299 B，SHA-256
`3065efc3d382d1cda66757ac71ade11904fa6e350f5a97eb74811acd71ba5532`），只解压，
未安装、未改 PATH。2.0.71 上 `python_problem=""`；候选修复和升级后的 2.0.72
安装副本均报 `python_platform=win-arm64` 并明确拒绝
（`arm64-installed-check.json`）。诊断详情和原始日志见
[`../audit-20261227/s711-windows-arm64-python-arch/README.md`](../audit-20261227/s711-windows-arm64-python-arch/README.md)。

## 二、代码 / 版本 / KBShell

- `874612eba`：S-711 修复、3 条回归、S-667 测试显式传入平台、台账与初版证据。
- `498597a95`：统一版本 2.0.72、CHANGELOG、README/README.en/`docs/安装-Windows.md`、
  审计证据与门禁日志、重建通用 `mac/KBShell`、发布前壳构建日志。
- `mac/KBShell` 410,192 B，SHA-256
  `1123571fc295d0cdfe1ef86590a65ceb0fc727e9b6e147856d267fce982609d9`；
  仓库、`/Applications/知识中枢.app/Contents/MacOS/知识中枢`、
  `~/Library/Application Support/知识中枢/mac/KBShell` 三处一致。
- tag **`v2.0.72`** annotated `003123793c859221c53b3b02c2671da80ef01444` →
  peeled `498597a9525bc1078dbb444424e2ef13b631a46f`。

## 三、三平台包（2.0.72）

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.72_all.fpk` | 87,627,950 | `84853cfa15e86c65129cc51656545ce04b72f7f39cd85ba5b4cb5d4dfaadebb6` |
| `知识中枢-2.0.72-macOS.dmg` | 52,437,960 | `a166204085723b1f2529879a93d593e85a616bd4755b43015e170d289e336799` |
| `知识中枢-2.0.72-Windows-x64.zip` | 54,223,182 | `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2` |

三包回读 `package-audit.txt`：FPK outer 38 条、app 3,328 条 / 2,927 文件；
Windows ZIP 4,478 条 / 3,990 文件、**根 `docs/evidence` 0 条**；DMG payload 2,968
文件；三包私有条目 0；关键文件（含 `windows/setup.py` 与 S-711 新回归）SHA 全部
匹配仓库，`ALL_KEY_MATCH=True`。

## 四、双站发行版与标签清理

- GitHub 发行版 **499353703**、Gitee **1524297**，两站均保留且只保留 `v2.0.72`；
  发布脚本清理了旧 `v2.0.71` 发行版（GitHub 499336163、Gitee 1524173）。
- 本地、Gitee、GitHub 的旧 `v2.0.71` tag 已删；GitHub API 查旧 tag 返回 **404**、
  `v2.0.72` 返回 200，标签只剩 `v2.0.72`（`old-tag-cleanup.txt`）。
- GitHub API 逐附件核对 size/digest 全部匹配；Gitee 三个附件逐一重新取链接并完整
  下载，HTTP 200、字节数和 SHA-256 全部匹配（`remote-release-verify.txt`）。
- `docs/下载.md` 由发布脚本更新到 2.0.72。

## 五、Mac 官方升级（macOS）

- 操作 **`20261227-170035-21fc83`**：**17:00:35 → 17:01:19 done**（44s）。
- `/api/about`=2.0.72 / `498597a9525bc1078dbb444424e2ef13b631a46f`，
  `/api/health` status=ok；`/api/update/status` up_to_date / can_apply=false。
- `/api/stats`：docs 239 / chunks 28,629 / nodes 1,443 / edges 6,354 /
  compiled 237 / kpages 299 / index_sources 1,714，升级前后一致。
- 安装副本 34 个关键文件与主线 SHA 全匹（`installed-hashes-macos.txt`）；
  `.kb-release.json` version=2.0.72 / tag=v2.0.72 / commit=`498597a95…`；
  三处 KBShell 均 `1123571f…09d9`（`macos-kbshell-compare.txt`）。

## 六、Windows 官方升级（Windows 11 ARM64 + x64 模拟层）

- 操作 **`20261227-170138-661e06`**：**17:01:38 → 17:03:16 done**（98s，一次
  升级期间连接失败属重启窗口）。
- `/api/about`=2.0.72 / `498597a95…`；8766/8767/8770/8771 `/health` 全部 200；
  `/api/update/status` up_to_date / can_apply=false。
- `/api/stats`：docs 10 / chunks 10 / nodes 111 / edges 212 / compiled 9 /
  kpages 9 / index_sources 10，升级前后一致；`.kb-release.json` version=2.0.72 /
  tag=v2.0.72 / commit=`498597a95…`。
- 安装副本 34 个关键文件与主线 SHA 全匹（`installed-hashes-windows-compare.txt`）；
  WebView2 主窗口仍在（HWND 525512、PID 5288，`post-upgrade-windows.json`）。
- 升级后在同一安装副本用 ARM64 Python 跑 `windows\setup.py --check --json`：
  `python_platform=win-arm64`、`python_problem` 明确拒绝；其余已装项仍是
  root/venv/agent_venv/base_deps/agent_deps/models 通过，OCR 仍是已知无 AVX 边界
  （`arm64-installed-check.json`）。

## 七、清理

- 本机 `dist/` 只留 2.0.72 三包、Windows `.sha256` 与用户手册；旧 2.0.71 四件
  （共 194,471,310 B）已删；`deploy/.build`（245,092,840 B）、
  `mac/installer/.build`（5,492,375 B）、本机升级备份
  `20261227-170035-21fc83`（99,425,234 B）已删，`MAC_BACKUPS_LEFT: []`。
- Windows 旧升级备份 `20261227-170138-661e06`（81,002,084 B）已删，
  `BACKUPS_LEFT=` 空；临时目录 `C:\Users\kevin\kbwin-2072`（23,142,518 B）与
  本机暂存 `/Users/kevin/kbwin-2072`（10,460,309 B）已删。安装根、知识根与
  `C:\kb-root60` 数据保留；`git worktree` 临时旧 HEAD 目录已移除。

## 八、边界

- 仍是 Windows 11 ARM64 主机 + x64 模拟层（无 AVX）；不是实际 x86-64 / Windows 10。
- 标准用户流程是已安装程序 + 本地测试配置，不是标准用户全新安装；本版只改安装器
  解释器架构预检，未改界面、桌面壳、OCR 或渠道。真正 x64/Windows 10、原生 ARM64
  支持、真实 PaddleOCR、第三方杀毒与标准用户全新安装仍未验收，A-10 不关闭。
- NAS/Hnas 未动；S-698 仅登记；不宣称原生 ARM64 平台受支持。
