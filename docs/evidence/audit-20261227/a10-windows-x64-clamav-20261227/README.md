# A-10 · 官方 2.0.72 Windows ZIP 的第三方引擎（ClamAV）扫描

时间：2026-12-27（北京时间 19:53–19:57，最终运行）。
对象：2.0.72 正式 Windows ZIP（`KnowledgeHub-2.0.72-Windows-x64.zip`，54,223,182 B，
SHA-256 `a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2`）；
**无产品代码、无版本改动**。
结论：在 GitHub 托管 **Windows Server 2022 x64** 上，用第三方开源杀毒引擎 **ClamAV 1.5.5**
（Cisco Talos 签名库，`freshclam` 从官方镜像更新成功）扫描发行 ZIP 与解压后全部文件：
**感染 0**。这是「第三方杀毒」项的第一份直接证据，但只覆盖 ClamAV 静默扫描，**不覆盖
商业杀毒套件、SmartScreen 信誉/实时防护拦截**，A-10 的第三方杀毒项不写成全部验收。

## 环境与最终运行

| 项 | 实测 |
|---|---|
| 运行 | [52104554993](https://github.com/ningxialaofnag/knowledge/actions/runs/52104554993)（`run_number=4`，job `161113129869`，`conclusion=success`），临时分支 `a10-win-x64-av-2072`，head `a20eda7a1` |
| 运行器 | GitHub 托管 `windows-2022`：`Windows-2022Server-10.0.20348-SP0`，`AMD64`，Python 3.12.10 `win-amd64`，`runneradmin` |
| 杀毒引擎 | Chocolatey `clamav` 1.5.5（安装包来自 Cisco-Talos 官方 `clamav-1.5.5.win.x64.zip`，215 MB 级，安装 1 分钟内；不是仓库内的代码） |
| 签名库 | `freshclam` 用官方默认镜像更新成功（6.0 s）：`main.cvd` v63 / 3,287,027 条签名（89,072,577 B）、`daily.cvd` v28223 / 355,842 条（23,445,786 B）、`bytecode.cvd` v339 / 80 条（281,702 B）；扫描时 `Known viruses: 3,628,216`（`freshclam.log`、`clamav-databases.json`） |

## 扫描结果（`runner/` 为原样上传的产物）

| 目标 | 退出码 | 耗时 | ClamAV 统计 | 感染 |
|---|---:|---:|---|---:|
| 正式 ZIP（单个压缩包） | 0 | 95.6 s | `Scanned files: 1`、`Data scanned: 176.46 MiB`（解压后的扫描量） | **0** |
| ZIP 解压目录（`知识中枢-2.0.72/`，实测 3990 个文件、488 个目录） | 0 | 55.5 s | `Scanned files: 3869`、`Data scanned: 121.38 MiB` | **0** |

- 两份输出均为 `...: OK`，无 `FOUND` 行；`scan_zip.infected_files=0`、
  `scan_extracted.infected_files=0`（`scan-zip.json`、`scan-extracted.json`、`scan-extracted.log`）。
- 扫描前重新校验 ZIP 的 SHA-256 与字节数；`result.success=true`、`errors=[]`、
  `elapsed_s=159.2`（从 ClamAV 检测到两份扫描完成；不含 choco 安装）。
- 只扫描发行物；没有安装程序、没有扫描安装期从 PyPI 下载的依赖，也没有触发
  ClamAV 的实时防护拦截——**扫描干净≠商业杀毒/SmartScreen 全部兼容**。

## 最终运行前的测试侧修正（非产品缺陷）

Chocolatey 的 ClamAV 1.5.5 zip 里只有 `conf_examples/freshclam.conf.sample`，没有
`freshclam.conf`；直接调用 `freshclam` 会 rc=2。依次修正后成功：

| 运行 | 失败点 | 修正（只在验收脚本内） |
|---|---|---|
| 52103915355 | `freshclam` rc=2：`Can't open/parse the config file ...\freshclam.conf` | 找到安装目录，复制自带 `conf_examples/freshclam.conf.sample` 为 `freshclam.conf` |
| 52104184805 | `freshclam` rc=2：`Please edit the example config file` | 示例里的 `Example` 指令要删掉——写入时过滤该行；`--datadir=C:\kb-av-db` 指向可写目录 |
| 52104368681 | 签名更新成功，但 `clamscan` rc=2：`cl_load: No such file or directory: ...\database` | 给 `clamscan` 也加 `--database=C:\kb-av-db` |
| 52104554993 | **success** | 最终归档；`result.success=true`、`errors=[]` |

## 边界（A-10 不关闭）

- 本轮只补「一家第三方开源引擎对官方发行 ZIP/解压目录的静默扫描 0 检出」；
  **商业杀毒（Kaspersky/ESET/McAfee 等）的安装拦截/实时防护与 Windows SmartScreen 信誉**
  没有验证，不能写成“第三方杀毒已全部通过”。
- **Windows 10/11 客户端桌面**仍未验收；仍是 Windows Server 2022 x64 CI。
- 原生 ARM64 / 32 位不受支持（安装器按 S-711/S-667 拒绝，未做受支持声明）。
- 无产品代码/版本/服务改动；NAS/Hnas 未动；主线只提交证据与文档。
- 门禁见文末（文档/证据更新后重跑）。

## 门禁（文档/证据改动后）

- `PATH="$PWD/venv/bin:$PATH" ./scripts/kb_ver.sh --check` → ✓ 版本一致 2.0.72
- `./venv/bin/python scripts/kb_release.py --check-docs` → ✓ 文档里没有陈旧的版本下载链接
- `./venv/bin/python scripts/kb_download_page.py --check-docs` → ✓ 下载页已是最新
- `git diff --check` → 无输出
- 首次完整门禁 `hv kb-check-a10-x64-clamav-final` 恰逢本机另一个项目（看谱软件）的重活占满 CPU：
  `tests/product/test_gateway.py::test_gateway_forwards_prefix_to_dev_core` 冷启动 30 s 等待超时，
  `1 failed, 1651 passed`（`final-gate-first-attempt.log`）。外部重活结束后同一用例单独重跑
  **1 passed in 8.26 s**；完整门禁重跑 `hv kb-check-a10-x64-clamav-final2` →
  **1652 + 182 passed**（106 s / 0.94 GB / rc0，`final-gate.log`）。本轮无代码改动，不把这次
  外部 CPU 抢占导致的超时写成产品缺陷。
