# 知识中枢 2.0.67 发布与 Mac / Windows 官方升级证据

日期：2026-12-27 12:10–13:10（Asia/Shanghai）。基线 2.0.65。
发布 tag `v2.0.67`（annotated **`e9b1b80714d40e18a9b22f7a42d9d5b3737e61fe`**，
peeled **`4c63ef252f35e4af1038d026e5b3efe92fd3df2a`**）。
本版是供用户实测挑毛病的迭代版，不是用户要求的正式版。

## 一、本版内容

- **S-701（中，知识页漏文本格式）**：Windows 2.0.65 真实 GUI 上传 csv/html 自动向量入库成功，
  点「生成知识页 50」只新增 xlsx/pptx 两页。`knot.py` 候选仍缺
  `.markdown/.csv/.html`，`to_text` 没有 csv/html 分支（S-700 只修了
  fast_compile/night_worker）。修：候选补齐；直读 `.markdown/.csv`，HTML 去
  script/style 与标签。
- **S-702（高，数字文本 PDF 走 OCR 失败）**：同一数字 PDF 已 ingested/compiled 成功，
  但知识页因无 markitdown 落入无 AVX 不可用的 PaddleOCR，最终「内容不足」。修：
  `doc_pipeline` 新增 PyMuPDF `_pdf_direct_text`，放在 markitdown 之后、OCR 之前。
- **S-703（中，xlsx 文本是 XML 数字实体）**：xlsx 知识页 quality 0、5 条证据全部
  原文未找到；`knot.to_text(xlsx)` 是 `&#26426;...`。修：`doc_pipeline` 的
  `_ooxml_direct_text` / `_salvage_ooxml_text` 去掉标签后做 `html.unescape`。
- **S-704（高，发布阻塞 → 已修）**：2.0.66 的 Windows ZIP 为 106,174,947 B，
  超过 Gitee 附件 100 MiB 上限；Gitee 拒收 Windows zip，2.0.66 未完成三站发布。
  根因：Windows `git archive` 带入 3,997 条 `docs/evidence`（未压缩 69.74 MiB、
  压缩后 48.66 MiB），FPK/DMG 早已排除。修：`.gitattributes` 增加
  `/docs/evidence export-ignore`；新增真实 `git archive` 回归。
- **2.0.66 的处理**：2.0.66 已在 GitHub 上传三包、Gitee 只上传了 DMG/FPK，
  属于未完成发布；不移动已推送 tag，直接以 2.0.67 完整发布并清理 2.0.66 的
  release 与 tag（保留 Gitee 拒收日志 `release-2.0.66-gitee-reject.log`）。
  2.0.67 不是额外功能，包含 2.0.66 的代码修复和 S-704 打包修复。

完整多格式真实 GUI 验收另见
[`../audit-20261227/windows-vm-test-20261227/s701-windows-multiformat-kpages.md`](../audit-20261227/windows-vm-test-20261227/s701-windows-multiformat-kpages.md)。

## 二、代码 / 文档提交

- `d111a1f3c` S-701–S-703：Windows 多格式知识页链路补全（含证据和回归）
- `63ed0f72d` 2.0.66：版本、说明与 Windows 多格式知识页实测
- `573705c95` 2.0.66：重建通用 macOS KBShell
- `3332b0fd5` S-704：Windows ZIP 排除 `docs/evidence`（修复 Gitee 附件超限）
- `5449af63d` 2.0.67：S-704 打包修复的版本、说明与全量门禁
- `34c227136` 2.0.67：重建通用 macOS KBShell
- `96ce35069` / `16775ac32` / `4c63ef252` 2.0.67：说明数字校订与体积约数定稿
  （tag peeled 指向 **`4c63ef252`**）

## 三、工程验证

- S-701–S-703 新增 3 条回归，修复前 **3 failed** → 修后 **3 passed**；完整
  `kb-next/scripts/check.sh`（hv `kb-check-2066-pre`）**1641 passed + 180 passed**
  （66.95s + 2.17s；hv 71s / 0.87GB / rc=0，
  `../audit-20261227/full-check-2066-pre-raw.log`）。
- S-704 新增 1 条回归；旧 HEAD 属性下 `git archive` 含根 `docs/evidence` 3,996 条 /
  总 8,465，工作树新属性下 **0 条 / 总 4,468**；回归 **1 passed**。
- 2.0.67 完整 `kb-next/scripts/check.sh`（hv `kb-check-2067-pre`）**1642 passed +
  180 passed**（60.23s + 2.40s；hv 62s / rc=0，
  `../audit-20261227/full-check-2067-pre-raw.log`）。
- `ruff` All checks passed；`kb_ver.sh --check` ✓ 2.0.67；
  `kb_release.py --check-docs` ✓；`kb_download_page.py --check` ✓；
  `deploy/check_release_integrity.sh . source` OK；`secret_scan.sh` 阻断 0 / 提示 2；
  `git diff --check` 无输出（`release-ver-check.txt`、`release-check-docs.txt`、
  `download-page-check.txt`、`release-integrity.txt`、`secret-scan.txt`）。
- 真实 Windows 11 ARM64 + x64 模拟层（Python 3.12.10 AMD64，无 AVX）：2.0.65 测试副本上
  真实 WebView2 上传 xlsx/pptx/数字 PDF/csv/html（另有 1 个 73 字短 CSV 按设计失败），
  均自动入库成功；修复后重新生成知识页 4→8 页全部 quality 100，真实搜索 5/5，
  Wiki 8 页/9 块；无 console/page 错误。生产 Mac 未参与该测试。
- **Windows ZIP 最终 54,181,133 B**（约 51.7 MiB）；根 `docs/evidence` 条目为 0，
  源码 ZIP 总 4,470 条（3,983 文件），保留完整用户文档与公开源码。

## 四、三平台包（2.0.67）

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.67_all.fpk` | 87,599,215 | `e73e51250eb01677fd46d234541f0de675658f34185eab7af8f47b82bee4032d` |
| `知识中枢-2.0.67-macOS.dmg` | 53,556,578 | `dccf30c13644be9d237dabdad295899c8284cfa0258037ecb2c4d70455fee237` |
| `知识中枢-2.0.67-Windows-x64.zip` | 54,181,133 | `321f4863d4dc73bfaa5f6a9763f772bb5198f770c53edd9326d5d775b73323bf` |

- 构建 hv：shell 3s / 0.00GB；FPK 15s / 0.01GB；DMG 25s / 0.35GB；Windows 3s /
  0.02GB，全部 rc=0（`build-*.log`、`sha256.txt`）。
- 包回读（`package-audit.txt`，脚本 `audit_packages.py`）：FPK 外层 38 条、app
  3,327 条（2,926 文件）、私有 0；Windows ZIP 4,470 条（3,983 文件）、私有 0；
  DMG payload 2,967 文件、私有 0；`ALL_KEY_MATCH=True`、`failures=[]`。
  三包 `KBShell` 均与仓库、Mac 安装壳同为
  `8cc9901f2948a3154e0013d8857075862b58ec3cf7b7018288c28472733f060d`
  （410,192 B）。
- **Gitee 三附件逐个完整下载回读 SHA-256 全匹配，HTTP 均 200；GitHub API 三附件
  size+digest 全匹配**（`remote-release-verify.txt`，`verify_remote.py`）。

## 五、双站发行版与旧版清理

- **GitHub** 发行版 **499188857**：v2.0.67 三附件（FPK、`KnowledgeHub-2.0.67-macOS.dmg`、
  `KnowledgeHub-2.0.67-Windows-x64.zip`）size/digest 与本地一致；仅保留 v2.0.67
  release。发布时自动清理了 2.0.66 的 GitHub release。
- **Gitee** 发行版 **1523020**：三附件（`知识中枢-2.0.67-macOS.dmg`、FPK、
  `知识中枢-2.0.67-Windows-x64.zip`）均完整下载回读一致；发布时清理了 2.0.65 与
  2.0.66 两个旧 release。
- 本地、Gitee、GitHub 的 `v2.0.65` 与 `v2.0.66` tag 已删除，三处均只剩
  **`v2.0.67`**；`git ls-remote` 核对见 `old-tag-cleanup.log`。
- `docs/下载.md` 自动生成 2.0.67 三平台表，`--check` ✓；`docs/下载.md` 提交随
  本证据一起收口。
- `push-gitee.log` / `push-github.log`：main 推送至 `4c63ef252f35…` 与 tag 推送均
  成功（Gitee 与 GitHub 的远端 main 均为发布提交）。

## 六、本机官方自升级（macOS）

- 操作 **`20261227-130445-5df436`**：**2026-12-27 13:04:45 → 13:05:36 done**
  （`update-apply.json`、`update-apply.log`、`post-update-status.json`）。
- 升级后 `/api/about` = **2.0.67 / `4c63ef252f35…`**；`/api/health` `status=ok`；
  `/api/update/status`：`up_to_date`、`can_apply=false`。
- `/api/stats`：docs 239 / chunks 28,629 / nodes 1,443 / edges 6,354 /
  compiled 237 / kpages 299 / index_sources 1,714（`post-stats.json`）。
- 安装副本 21 个关键源码/测试/文档文件与仓库逐字节一致
  （`installed-hashes-macos.txt`）；`/Applications/知识中枢.app/Contents/MacOS/知识中枢`、
  `~/Library/Application Support/知识中枢/mac/KBShell` 与仓库三处壳同为 `8cc99…`。
- 测试升级前后：基线 2.0.65 `0e3d…`（`pre-about.json`）。

## 七、Windows 官方自升级

- 强制更新检查后 `windows-update-status-before-apply.json`：
  `latest_version=2.0.67, current_version=2.0.65, can_apply=True, state=update_available`。
- `POST /api/update/apply` 操作 **`20261227-130614-2764c5`**：
  **2026-12-27 13:06:14 queued → 13:08:18 done**（约 124s；
  `windows-update-apply.json`、`windows-update-final-status.json`、`windows-update-apply.log`）。
  环境仍为 Windows 11 ARM64 主机的 x64 模拟层、无 AVX；安装根仍
  `C:\kb60\知识中枢-2.0.60` 原地更新，端口 8766/8767/8770/8771。
- 升级后 `/api/about` = **2.0.67 / `4c63ef252f35…`**；`/api/health` `status=ok`；
  `/api/stats`：docs 9 / chunks 9 / nodes 103 / edges 204 / compiled 8 / kpages 8 /
  index_sources 9；`/api/update/status` `up_to_date/can_apply=false`
  （`windows-post-*.json`）。
- 四服务 HTTP 200（8766 `/api/health`、8767 `/health`、8770 `/health`、8771 `/`）；
  WebView2 主窗 `pythonw` PID 10192、`MainWindowHandle=395546` 仍在；所有
  python.exe 控制台窗口句柄 0（`windows-post-services.txt`）。
- 安装副本 21 个关键源码/测试/文档文件与仓库逐字节一致；`.kb-release.json`：
  version=2.0.67 / tag=v2.0.67 / commit=`4c63ef252f35…`（`installed-hashes-windows.txt`、
  `windows-release-meta.txt`）。
- 安装前为 2.0.65 / `0e3d…`（`windows-pre-about.json`）；升级保留了本轮真实 GUI
  验收生成的 9 篇文档、8 张知识页、103 节点/204 边。

## 八、清理

- `dist/` 只留 2.0.67 三包、Windows zip `.sha256`、用户手册；旧 2.0.65、2.0.66
  三包与 `.sha256` 已删。
- 删除 `deploy/.build`（240M）、`mac/installer/.build`（5.3M）、知识根升级备份
  `系统数据/update/backups/20261227-130445-5df436`（179M）、临时 Windows 测试目录
  `/Users/kevin/kbwin-2064-gui`（7.1M）、DMG 挂载临时目录、已作废的
  `release-2.0.66-20261227` 证据目录（保留拒收日志在本目录）；详见 `cleanup.txt`。
- 生产数据未改；NAS/Hnas 未动；用户个人文件未动。

## 九、边界

- Windows 实机验证仍是 **Windows 11 ARM64 + x64 模拟层、无 AVX**；真正 x86-64 /
  Windows 10、原生 ARM64/32 位、真实 PaddleOCR 与普通交互用户完整流程仍未验收，
  **A-10 不关闭**；S-698（旧 Linux cron `doctor.py`）仍只登记。
- 2.0.67 是供用户实测的迭代版，不是正式版；用户实测问题集中修复后再定正式版。
- 未改界面模板/样式，本轮未重跑 UI 审计；文档未改为其他架构或产品方向。
