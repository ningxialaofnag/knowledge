# 知识中枢 2.0.70 发布与 Mac / Windows 官方升级证据

日期：2026-12-27 15:44–15:56（Asia/Shanghai）。基线 **2.0.69**。

## 一、本版修复（S-709）

标准非管理员临时用户 `kbqa` 在独立空知识根经真实 WebView2 上传 230 字文本
（1 块，T+36s 自动入库）后，网页与 `/api/search` 搜原文精确词「青松九号」返回 0 条；
长句向量查询能命中同一块，放宽阈值可召回但 `exact=false`、`kw_score=0`，App 日志确认
BM25 已按 1 块重建。

根因：单块语料 `N=1` 时 BM25 的 ATIRE IDF 全为负；`hybrid_search.py` /
`kb-next/src/kb_core/retrieval.py` 只保留 `scores[i] > 0` 的 keyword 候选，且只在
keyword 候选上计算 `exact`，滤除还要求 `kw_score>0`。S-707 只覆盖正 BM25 低于阈值。

修法：向量候选与 BM25 候选都独立检测字面精确命中；含查询原文的负分 BM25 候选也保留；
exact 不再依赖 `kw_score>0`（`query_is_meaningful` 仍拒绝单字/虚词）；两份检索源同步。
回归旧 HEAD `ac283060c`：kb-next 1 failed、根测试 4 项 FAILED → 修后 11 passed、根测试
全过；完整门禁 **1645+182 passed**（hv `kb-check-2070-s709`、`kb-check-2070-postbump`）。

标准用户安装目录覆盖修复文件并重启后：网页搜「青松九号」1 条「原文命中」，API
`exact=true`、`kw_score=-0.55`、`vec_score=0.0133`、`matched=向量+关键词`；原主用户词
「蓝鲸七号」仍 0 条（知识根隔离）；页面错误 `[]`。详见
[`../audit-20261227/s709-standard-user-single-chunk-exact/README.md`](../audit-20261227/s709-standard-user-single-chunk-exact/README.md)
与 [`../audit-20261227/a10-win-standard-user-20261227/README.md`](../audit-20261227/a10-win-standard-user-20261227/README.md)。

## 二、代码 / 版本提交

- `7d86b644a`：S-709 修复、两份回归、版本 2.0.70、README/CHANGELOG/Windows 文档、
  ISSUES/PLAN/审计记录与标准用户证据。
- `dec077375`：重建通用 macOS KBShell（arm64 + x86_64），410,192 B，
  SHA-256 `3efff105e378574f11a0f9f15c915f0a7739c50395b44ae1ffa01a0efed41dc0`；
  tag **`v2.0.70`** annotated `aa8267fee6e6945fcc875261adb98967519fdf7a` →
  peeled `dec077375f4af83767b207b48b73e1ebc4372891`。

## 三、工程验证

- `kb-check-2070-s709`（版本 bump 前）：**1645 + 182 passed**，84s / 0.90GB / rc0。
- `kb-check-2070-postbump`（版本 bump 后）：**1645 + 182 passed**，
  103s / 0.95GB / rc0（`full-check-postbump-summary.txt`、`full-check-postbump-raw.txt`
  在 `../audit-20261227/s709-standard-user-single-chunk-exact/`）。
- `ruff`、`compileall`、`kb_ver.sh --check` ✓ 2.0.70、`kb_release.py --check-docs` ✓、
  `check_release_integrity.sh . source` OK、`secret_scan.sh` 阻断 0 / 提示 2。

## 四、三平台包（2.0.70）

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.70_all.fpk` | 87,619,203 | `5146f089ebdfdb1f5dc66d4f76f76c4f542976987046a597dd0cfa15d6ce66e5` |
| `知识中枢-2.0.70-macOS.dmg` | 52,882,012 | `71feeb270f2d6ced592dadc7f26040f78799938b9770a17691810217e95c8443` |
| `知识中枢-2.0.70-Windows-x64.zip` | 54,212,121 | `b257c8bf6f723d6b283d84d7d5ab9a6a30f5a200e4578fb571f5fc6b6ca758a4` |

包回读（`package-audit.txt`、`audit_packages.py`）：FPK `entries=38`、app `2,927` 文件；
Windows ZIP `4,476` 条 / `3,988` 文件、**根 `docs/evidence` 条目 0**；DMG payload `2,968` 文件；
三包私有条目 0、关键文件 SHA 全匹配、`ALL_KEY_MATCH=True`。

## 五、双站发行版与标签清理

- GitHub 发行版 **499302621**，Gitee 发行版 **1523883**；三附件在 GitHub 的 size/digest
  与本地一致，Gitee 三附件逐个完整下载 SHA-256 全一致（`remote-release-verify.txt`）。
- 两站发行版只保留 v2.0.70；旧 v2.0.69 发行版已删。旧 `v2.0.69` tag 同时在本地、
  Gitee、GitHub 删除，三处 tag 只剩 `v2.0.70`。
- `docs/下载.md` 由发布脚本自动更新为 2.0.70（`kb_download_page.py --check` ✓）。
  推送日志见 `push-gitee.txt`、`push-github.txt`。

## 六、本机官方自升级（macOS）

- 操作 **`20261227-155149-7b1d6f`**：**2026-12-27 15:51:49 → 15:52:47 done**（58s）；
  升级后 `/api/about`=2.0.70 / `dec077375f4af83767b207b48b73e1ebc4372891`、
  `/api/health` status=ok、`/api/update/status` up_to_date/can_apply=false。
- `/api/stats`：docs 239 / chunks 28,629 / nodes 1,443 / edges 6,354 / compiled 237 /
  kpages 299 / index_sources 1,714。安装副本 **31** 个关键文件与主线 SHA 全匹，
  三处 KBShell（仓库、`/Applications/知识中枢.app`、Application Support）均
  `3efff105…`（`installed-hashes-macos.txt`、`macos-update-result.json`）。

## 七、Windows 官方自升级（Windows 11 ARM64 + x64 模拟层）

- 操作 **`20261227-155306-2833fb`**：**2026-12-27 15:53:06 → 15:55:13 done**（127s）；
  安装根仍 `C:\kb60\知识中枢-2.0.60`，环境仍为 ARM64 + x64 模拟层、无 AVX；
  升级后 `/api/about`=2.0.70 / `dec07737…`、health ok、update up_to_date/can_apply=false；
  docs 10 / chunks 10 / nodes 111 / edges 212 / compiled 9 / kpages 9 / index_sources 10。
- 安装副本 **31** 个关键文件与主线 SHA 全匹，`.kb-release.json` version=2.0.70 /
  tag=v2.0.70 / commit=`dec07737…`，知识根仍 `C:\kb-root60`
  （`installed-hashes-windows.json`、`verify_windows_2070.py`）。
- 升级后四服务 8766/8767/8770/8771 `/health` 全 200，WebView2 `pythonw` 窗口标题
  「知识中枢」仍在。S-707/S-709 回归词：API 对「蓝鲸七号」「蓝鲸」「七号」「6677」
  「WIN2068-FLOW」「应急演练」均命中 `win2068-night-drill.docx`（exact=true）；
  「每周五」2 篇、「设备巡检」3 篇。`windows-post-upgrade.txt`。
- 桌面窗口保持 2.0.70；此次未改 UI 模板/样式，无新增 UI 审计要求。

## 八、清理

- 本机 `dist/` 只留 2.0.70 三包、Windows zip `.sha256`、用户手册；2.0.69 三包与
  `.sha256` 已删；`deploy/.build`、`mac/installer/.build`、DMG 挂载与
  知识根升级备份 `20261227-155149-7b1d6f` 已删。
- Windows 测试根 `update\backups` 为空；程序目录遗留的 `data\`（581 B，旧知识根投影
  + 旧 `.models_secret`）已删除并复核 `REMOVED_OLD_PROGRAM_DATA=True`，四服务仍 200
  （`windows-cleanup.txt`）。这关闭了 2.0.69 时“保留待清理”的本地测试残留。
- 测试共享目录中的 `a10_*` / `kbqa_*` / `s709-*` 临时文件已删；标准用户、profile、
  隔离知识根已删（`../audit-20261227/a10-win-standard-user-20261227/26-cleanup-user.txt`）。

## 九、边界

本次 Windows 仍是 Windows 11 ARM64 的 x64 模拟层且无 AVX；真正 x86-64 Windows 10、
原生 ARM64/32 位、真实 PaddleOCR、标准用户全新安装与第三方杀毒仍未验收。
Windows 专项（计划中简称 A-10）不关闭；S-698 低优先级仅登记、当前不扩为 Windows
doctor CLI。NAS/Hnas 未动；`docs/ISSUES.md` 已关闭的历史 A 项不再列为待决。
