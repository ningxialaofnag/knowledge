# 知识中枢 2.0.64 发布与本机/Windows 官方升级证据

日期：2026-12-27 11:02–11:17（Asia/Shanghai）。基线 2.0.63（`64d7eab76`）。
发布 tag `v2.0.64`（annotated `32ecc97c761d61c25703a8afbba28eef379ece8f`，
peeled **`92ffc33c7e36f77a6daccf44b957d3ebc0811304`**）。

## 本版内容

- **S-695（中，产品）**：旧站模型配置路径分叉。`_seed_deepseek()` 读
  `config.LLM_CONFIG`，`load()/save()` 用 `model_manager.CFG`；Windows 下两者是
  `...\config\models.json` 与 `...\config/models.json` 两种写法，设置
  `RAG_LLM_CONFIG` 时甚至会读写两个文件。修：`CFG = config.LLM_CONFIG`；
  新增 `test_model_manager_config_path_s695.py`（先红 1 failed）。
- **S-696（低，产品）**：Windows 自更新 `_requirements_path()` 返回混合斜杠
  `app\deploy/requirements-windows.txt`。修：主清单与 server 回退都
  `os.path.normpath(os.path.join(...))`，不改清单选择规则。
- **S-697（低，测试）**：真实 Windows 上 28 个 `test_windows*.py` 基线
  **12 failed / 106 passed / 1 skipped**；除 S-695/S-696 两项产品问题外，另 10 个
  失败是测试自身的 POSIX 假定（假 Python 用 `#!/bin/sh`、缺 `SYSTEMROOT`、
  `os.sysconf` / `asyncio.start_unix_server` 在 Windows 不存在、CRLF 换行、
  s657 缺 SDK 路径）。逐项修成跨平台测试；不改断言目标。
- **S-698（仅登记，未修）**：逐模块真实导入体检中只有旧站 Linux cron `doctor.py`
  失败（顶层调用 Unix `ps`）；Windows UI/四服务不导入它，登记待定，不宣称支持。

完整说明与原始日志：`../audit-20261227/windows-vm-test-20261227/s695-s696-real-windows-tests.md`。

## 代码 / 文档提交

- `df2aff250` S-695：旧站模型配置统一使用 `config.LLM_CONFIG`
- `c3700eda8` S-696：Windows 自更新依赖清单路径统一为原生分隔符
- `fce4c0872` S-697：Windows 专项回归移除 POSIX 假定
- `789253459` 2.0.64：版本、README/安装说明/CHANGELOG/PLAN/ISSUES 与真实 Windows 证据
- `92ffc33c7` 2.0.64：重建通用 macOS KBShell（tag peeled 指向本提交）

## 工程验证

- 真实 **Windows 11 ARM64 + x64 模拟环境**（Python 3.12.10 AMD64，agent-venv
  + pytest 9.2.0），同一 VM、同一批 28 个平台回归：2.0.63 干净归档基线
  **12 failed / 106 passed / 1 skipped**（18.33s）；修复后原 28 个 + S-695 新回归共
  29 个文件 **119 passed / 1 skipped**（30.51s；唯一 skipped 是
  `skipif(sys.platform == 'win32')` 的 non-Windows 分支，预期）。
  官方升级到 2.0.64 后的安装副本上再跑同一批：**119 passed / 1 skipped**（36.96s，
  `windows-tests-2.0.64-installed.txt`）。
- 逐模块导入：根 96 + kb-core 79 = 175 个生产模块，**174 OK / 1 失败**
  （`s695-production-import-smoke.json`）；唯一失败是 S-698 的旧 `doctor.py`。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-2064-final`）：**1632 passed + 180 passed**
  （76.48s + 3.59s；hv 84s / 1.02GB / rc=0，`../audit-20261227/full-check-2064-final-raw.log`）。
  此前候选树 `kb-check-2064-prebump` 也通过 **1632 + 180**（78s / 0.96GB）。
- `kb_ver.sh --check` ✓ 2.0.64；`kb_release.py --check-docs` ✓；
  `deploy/check_release_integrity.sh . source` OK；`secret_scan.sh` 阻断 0 / 提示 2；
  `git diff --check` 无输出。

## 三平台包（2.0.64）

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.64_all.fpk` | 87,583,826 | `00fcccdb6e28876b177eb6d38b63d10e74524747922fbc0cbaef62a23fbdd196` |
| `知识中枢-2.0.64-macOS.dmg` | 52,578,013 | `77b4f71401127ccca35ed2ef736c27825cf0901f315ca239c14ed9aef25d2250` |
| `知识中枢-2.0.64-Windows-x64.zip` | 101,581,448 | `79f8fb9c4bdea95952993944b17e9b87e9af2eeb5ae504451287570c26e2fa1d` |

- 构建 hv：shell 12s / 0.24GB；FPK 18s / 0.01GB；DMG 53s / 0.36GB；
  Windows 6s / 0.03GB；全部 rc=0（`build-*.log`）。
- 包回读（`package-audit.txt`）：FPK 外层 38 条目、app 3327 条目（2926 文件），
  private=0、amr=0；Windows ZIP 8301 条目，private=0、amr=0；DMG payload
  2975 文件，private=0、amr=0。
- 20 个关键源文件在对应包中逐一按路径/逐字节 SHA 匹配（`ALL_KEY_MATCH=True`），
  三包 `mac/KBShell` 均为 **`5294a4140682f00b64b87baf86791c8478f7ae651a85096eaabd89dfdd16ffd0`**
  （410,192 B）。
- **Gitee 三附件逐个完整下载回读 SHA-256 全匹配**（134s，
  `gitee-assets-verify.log`）；**GitHub 三附件 API 的 size + sha256 digest 全匹配**
  （`remote-release-verify.txt`）。

## 双站发行版

- **GitHub**：发行版 **499120404**，`v2.0.64` 的三个附件（ASCII 名
  `kb-agent_2.0.64_all.fpk`、`KnowledgeHub-2.0.64-macOS.dmg`、
  `KnowledgeHub-2.0.64-Windows-x64.zip`）size/digest 与本地一致。
- **Gitee**：发行版 **1522557**，主附件
  `知识中枢-2.0.64-macOS.dmg`、`kb-agent_2.0.64_all.fpk`、
  `知识中枢-2.0.64-Windows-x64.zip` 均完整下载回读一致；Gitee API 另带自动源码包
  `v2.0.64.zip` / `.tar.gz`（非上传附件）。
- 两站与本地均只保留 `v2.0.64` 标签/发行版；旧 `v2.0.63` 发行版（GitHub
  499083011 / Gitee 1522372）由发布脚本清理，旧 `v2.0.63` tag 由本地/两站手动删除
  （`old-tag-cleanup.log`、`remote-release-verify.txt`）。

## 本机官方自升级（macOS）

- 操作 **`20261227-111107-061a9b`**：`2026-12-27 11:11:07` 开始 →
  `11:12:20` 完成 → **done**，2.0.63 → 2.0.64（`update-final-status.json`）。
  hv 79s，一次预期内的重启连接失败（11:12:08–11:12:17）。
- 升级后 `/api/about` = **2.0.64 / `92ffc33c7e36f77a6daccf44b957d3ebc0811304`**；
  `/api/health` ok / version 2.0.64；`/api/stats`：docs 239 / chunks 28,558 /
  nodes 1,443 / edges 6,354 / compiled 237 / kpages 299 /
  doc_status={completed:237, failed:0, pending:0, processing:2}；
  `/api/update/status`：up_to_date、can_apply=false。
- 安装副本 `model_manager.py`、`deploy/self_update.py`、`config.py`、README/CHANGELOG、
  `docs/安装-Windows.md`、版本文件与 `mac/KBShell` 逐文件 SHA-256 与主线一致
  （`installed-hashes-macos.txt`）；`/Applications/知识中枢.app/Contents/MacOS/知识中枢`
  与 repo `mac/KBShell` 同为 `5294a414…`（410,192 B）。

## Windows 官方自升级

- 官方接口 `POST /api/update/check` 11:12:48 从 `up_to_date` 读到
  `update_available latest=2.0.64 can_apply=True`；`POST /api/update/apply`
  操作 **`20261227-111250-e0aa95`** 11:12:50 queued → fetching → checking → updating
  → 重启期间连接失败 → **11:15:52 done，已升级到 2.0.64**（`windows-update-apply.log`）。
- 环境仍是 Windows 11 ARM64 主机上的 x64 模拟层、空知识根、无 AVX；8766 为实际入口，
  8767/8770/8771 为 api/app/agent，四个 `/health` 200。`/api/about` =
  **2.0.64 / `92ffc33c7e36f77a6daccf44b957d3ebc0811304`**，health ok、
  update=up_to_date/can_apply=false；所有 `python.exe` `MainWindowHandle=0`，
  原有 WebView2 窗口 pythonw PID 5396 / 标题「知识中枢」仍在。
- 安装副本 `model_manager.py`、`deploy/self_update.py`、`config.py`、README/CHANGELOG、
  版本文件与 `mac/KBShell` 的 SHA-256 与主线一致；`.kb-release.json` version=2.0.64 /
  tag=v2.0.64 / commit=`92ffc33…`（`installed-hashes-windows.txt`）。
- 升级后原 29 个平台回归文件 **119 passed / 1 skipped**（36.96s，见上；
  `windows-tests-2.0.64-installed.txt`）。

## 清理

- `dist/` 只留 2.0.64 三包、Windows zip `.sha256`、`用户手册.pdf`；旧 2.0.63 三包及
  `.sha256` 已删。
- `deploy/.build`、`mac/installer/.build` 已删；知识根升级备份
  `/Users/kevin/知识中枢资料/系统数据/update/backups/20261227-111107-061a9b` 已删；
  `系统数据/update/backups` 现为空（`cleanup.txt`）。
- 生产数据未改；NAS/Hnas 未动。

## 边界

A-10 仍不关闭：本 VM 是 Windows 11 ARM64 的 x64 模拟环境、无 AVX，真实 PaddleOCR
不可用；真正 x86-64 Windows、Windows 10、原生 ARM64/32 位、真实 x64 OCR 与配置模型后的
完整日常 GUI 仍未验收。S-698 旧 `doctor.py` CLI 仅登记未修。本轮未改产品 UI，因此未重跑
UI 审计。NAS/Hnas 未动；A-01/A-03/A-06/A-07/A-09/A-12/A-13 仍待用户。
