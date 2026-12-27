# 知识中枢 2.0.69 发布与 Mac / Windows 官方升级证据

日期：2026-12-27 14:47–15:12（Asia/Shanghai）。基线 **2.0.68**。
发布 tag `v2.0.69`（annotated **`877fb548a19d219fe875ce5558fc55d43a2c08bd`**，
peeled **`032c9d4a22390bc19e5697f8b3f3a749e38b4f3d`**）。
本版是供用户实测的迭代版，不是正式版。

## 一、本版内容

- **S-707（高）小库精确短关键词检索漏命中**：Windows 2.0.68 真实 10 篇测试库中，
  网页与 `/api/search` 搜索「蓝鲸七号」「每周五」「6677」均返回 0 条，但原文块明确包含
  这些词；两字词「蓝鲸」「七号」也漏。根因是 `hybrid_search.py` /
  `kb-next/src/kb_core/retrieval.py` 在给 exact 加分前先用相关性门槛过滤，小库 BM25
  达不到 8、短词向量分又为负；字面命中还硬要求至少 3 字。修法：`exact=True` 且
  `kw_score>0` 的结果跳过相关性门槛；精确字面命中最小长度 3→2，单字/常见虚词仍由
  `query_is_meaningful` 拦截；两份检索源同步。新增
  `tests/kb_core/test_retrieval_qa.py` 小库短词回归（旧 HEAD **1 failed** → 修后
  **10 passed**）。
- **S-708（中）命中词被证据摘录截掉**：S-707 修复后「蓝鲸七号」已有 1 条原文命中，
  但页面只显示正文前 600 字，而命中词在 698 字原文末尾。修法：`templates/main.html`
  新增 `_searchExcerpt`，按首个命中位置向前约 35%、向后约 65% 取约 600 字并加省略号，
  再交给高亮；无命中时保持原行为。新增
  `tests/product/test_search_excerpt_s708.py`（旧 HEAD **1 failed** → 修后
  **1 passed**）。

完整实测见
[`../audit-20261227/s707-s708-windows2068-daily-flow.md`](../audit-20261227/s707-s708-windows2068-daily-flow.md)
及同目录 `s707-*`、`s708-*`、`win2068-*`。

## 二、代码 / 版本提交

- `d9d5b366f` 2.0.69：检索与摘录修复、版本、CHANGELOG、README/README.en、
  `docs/安装-Windows.md`（`git show --stat` 为 13 个文件）。
- `032c9d4a2` 2.0.69：重建通用 macOS KBShell（tag peeled 指向本提交），410,192 B，
  SHA-256 `63c4679158468cb2aa7b6b7f46e90dedbe35371db14d346b580011150600ad20`。

## 三、工程验证

- 完整 `kb-next/scripts/check.sh`：**1645 + 181 passed**
  （hv `kb-check-2069-s707-s708b`，110s / 0.95GB / rc0，
  `../audit-20261227/full-check-s707-s708-raw.log`）。
- `kb_ver.sh --check` ✓ 2.0.69；`kb_release.py --check-docs` ✓；
  `deploy/check_release_integrity.sh . source` OK；`secret_scan.sh` 阻断 0 / 提示 2；
  `git diff --check` rc=0（同目录 `release-ver-check.txt`、`release-check-docs.txt`、
  `release-integrity.txt`、`secret-scan.txt`）。
- 构建 hv：shell 6s / 0.26GB；FPK 15s / 0.01GB；DMG 37s / 0.35GB；Windows 3s / 0.02GB，
  全部 rc=0（`build-shell.log`、`build-fpk.log`、`build-dmg.log`、`build-windows.log`）。
- 包回读（`package-audit.txt`，脚本 `audit_packages.py`）：FPK app 2,927 文件；
  Windows ZIP 4,476 条 / 3,988 文件；DMG payload 2,968 文件；三处私有条目 0，
  `ALL_KEY_MATCH=True failures=[]`。三包中 `hybrid_search.py`、`kb_core/retrieval.py`、
  `templates/main.html`、两套新回归、版本文件与 KBShell 均与主线 SHA-256 一致。
  **真实 API Key、加密密钥、`.models_secret` 与知识根运行配置均不在任何公开包内。**
- **补跑统一界面审计**（2.0.69 改了 `templates/main.html`，按 AGENTS 必须补）：
  2.0.69 已升级的真实生产 8765，`hv kb-ui-audit-2069-quick ./venv/bin/python
  tools/ui/audit.py --quick`；**8 页 × 6 档 = 48 项全部 ok，`== FAIL: 0 ==`**，
  142s，峰值内存 0.85GB / 单核 CPU 89%，rc0（`ui-audit-quick-2069.log`、
  `ui-audit-quick-2069.json`）。审计后 `/api/about` 仍为 2.0.69 /
  `032c9d4a2239…`，`/api/health` ok、nodes 1,443 / edges 6,354。

## 四、三平台包（2.0.69）

| 包 | 字节数 | SHA-256 |
|---|---:|---|
| `kb-agent_2.0.69_all.fpk` | 87,606,070 | `78541271b77129ce131741cabe44f1d0723bc40ea3dc61ef4351018241440c47` |
| `知识中枢-2.0.69-macOS.dmg` | 52,945,346 | `67b1037b5b62da6712862206e22a13fd3b85a02e88aaa3bc5a3933fb42f8ebb3` |
| `知识中枢-2.0.69-Windows-x64.zip` | 54,203,164 | `38b914e3e785dd164a34d2556a3b68685a805551824884a1ff867b2bb55e2804` |

## 五、双站发行版与旧版清理

- GitHub 发行版 **499266917**：v2.0.69 三附件 size/digest 与本地一致；
  Gitee 发行版 **1523589**：三附件逐个完整下载回读 SHA-256 全部一致（HTTP 200）。
  两站发行版均只剩 v2.0.69；发布时清理了 v2.0.68 的旧发行版。
  见 `release-upload.log`、`remote-release-verify.txt`。
- 旧 tag 清理：本机 / Gitee / GitHub `v2.0.68` 已删除；tag 只剩 `v2.0.69`
  （`old-tag-cleanup.log`）。
- 推送：`git push gitee sync-055:main` 与 `v2.0.69`、`kb_gh_push.sh`
  均把 main 推到 `032c9d4a2` 并推送 tag（`push-gitee.log`、`push-github.log`）。
- `docs/下载.md` 由发布脚本更新为 2.0.69，`kb_download_page.py --check` ✓。

## 六、本机官方自升级（macOS）

- 操作 **`20261227-145955-1f5c2f`**：**2026-12-27 14:59:55 → 15:00:40 done**
  （45s；`update-apply-start.json`、`post-update-status.json`）。
- 升级后 `/api/about` = **2.0.69 / `032c9d4a2239…`**；`/api/health` `status=ok`；
  `/api/update/status` `up_to_date`、`can_apply=false`。
- `/api/stats`：docs 239 / chunks 28,629 / nodes 1,443 / edges 6,354 / compiled 237 /
  kpages 299 / index_sources 1,714；`doc_status` completed 237 / failed 0 / pending 0。
  安装副本 31 个关键文件 SHA 全匹（`installed-hashes-macos.txt`）；
  仓库、`/Applications/知识中枢.app/Contents/MacOS/知识中枢` 与
  `~/Library/Application Support/知识中枢/mac/KBShell` 三处均为 `63c46791…`。

## 七、Windows 官方自升级（本机测试虚拟机）

- 升级前 `windows-update-apply.log`：2.0.68 / `779c7d15…`，强制检查后
  latest=2.0.69、can_apply=true。
- `POST /api/update/apply` 操作 **`20261227-150211-d4c405`**：
  **2026-12-27 15:02:11 queued → 15:04:56 done**，`windows-update-apply.log`
  15:02:07 开始、178s 后退出码 0，`POLL cur=2.0.69 op=done phase=升级完成`
  （`windows-update-2069-result.json`）。环境仍为 Windows 11 ARM64 + x64 模拟层、
  无 AVX；安装根 `C:\kb60\知识中枢-2.0.60` 原地更新；端口 8766/8767/8770/8771。
- 升级后 `/api/about` = **2.0.69 / `032c9d4a2239…`**；`/api/health` `status=ok`；
  `/api/update/status` `up_to_date` / `can_apply=false`；`/api/stats`：
  docs 10 / chunks 10 / nodes 111 / edges 212 / index_sources 10。
- 安装副本 **31 个关键文件全部与主线 SHA-256 一致**，`.kb-release.json`
  version=2.0.69 / tag=v2.0.69 / commit=`032c9d4a2239…`；知识根指针仍
  `C:\kb-root60`（`installed-hashes-windows.txt`、`verify_windows_2069.py`）。
- 升级后重启真实 WebView2：`CLOSE_SENT` → `OLD_SHELL_EXITED` → 新壳 2.0.69，
  页面 `http://127.0.0.1:8766/?page=agent` 可取到 CDP（`windows-gui-start-post.txt`）。
- 升级后功能复测：`/api/search` 搜「蓝鲸七号」「蓝鲸」「七号」「6677」
  「WIN2068-FLOW」均命中 `win2068-night-drill.docx`（exact=True），「每周五」
  命中 2 篇现有制度，长句检索仍 3 条（`windows-search-probe-post.txt`）。
  真实页面搜「蓝鲸七号」显示 1 条结果与「原文命中」，证据摘录包含命中词且
  `mark.result-mark` 存在、页面错误 `[]`（`windows-ui-excerpt-post.txt`、
  `windows-ui-excerpt-post.png`）。
- 升级保留了测试知识根原有文档/知识页/图谱；测试升级备份
  `20261227-150211-d4c405`（80.9MB）已删，`update\backups` 为空。
  程序目录 `data\` 的 **581 字节旧投影**当时保留未动，属于本地测试残留，不在任何发行包中；
  后续 2.0.70 发布时已删除并复核四服务 200，见 `../release-2.0.70-20261227/windows-cleanup.txt`。

## 八、清理

- 本机 `dist/` 只留 2.0.69 三包、Windows zip `.sha256`、用户手册；2.0.68 三包与
  `.sha256` 已删。`deploy/.build`、`mac/installer/.build` 已删；DMG 挂载已卸载，
  `/tmp/kb2069*` 审计临时目录已删；知识根升级备份
  `系统数据/update/backups/20261227-145955-1f5c2f` 已删。
- Windows 测试根升级备份已删（见上）；Windows VM 保持可继续验收状态，
  未改动态端口、知识根或登录自启动设置。

## 九、边界（Windows 专项未关闭）

真实环境只是 Windows 11 ARM64 的 x64 模拟层，且无 AVX；真正 x86-64 Windows 10、
原生 ARM64/32 位、真实 PaddleOCR、标准非管理员账户与第三方杀毒仍未验收。
当前交互会话的新增验收见第十节：非提升 `ELEVATED=False` 的桌面会话、Windows
Defender 实时保护开启且无排除项时，2.0.69 Windows ZIP 自定义扫描无威胁。

**口径更正（2026-12-27 15:20）**：此前写的 `A-01/A-03/A-06/A-07/A-09/A-12/A-13`
在 `docs/ISSUES.md` 已于 2026-12-22/23 经用户验收关闭，不是待决项；WPS 版 `A-10`
亦已关闭。这里沿用计划中的 `A-10` 仅指 Windows 专项。S-698 仅低优先级登记未修。

## 十、发布后追加验收：非提升交互会话与 Windows Defender（2026-12-27 15:20）

- 交互账号 `KEVINFANG4787\kevin`：`ELEVATED=False`，进程会话 1、`explorer` 同为
  会话 1；`pythonw.exe` PID 8316 的标题为「知识中枢」，`/api/about` 仍为 2.0.69 /
  `032c9d4a2239…`（`../audit-20261227/a10-win-defender-20261227/08-gui-session.txt`）。
- Windows Defender：实时保护、行为监控、IOAV 均为 True；签名 `1.467.193.0`；
  路径/扩展名/进程排除项均为空，无历史威胁/检出。
- 对与本发布完全一致的 Windows ZIP（54,203,164 B，SHA-256 `38b914e3…2804`）执行
  `MpCmdRun.exe -Scan -ScanType 3 -File ...`：**exit 0、found no threats、
  0 threats / 0 detections**，31.3 秒；未关闭实时保护、未加排除项。扫描后四服务
  `/health` 均 200，网关 `/api/about`=2.0.69 / `032c9d4a2239…`，WebView2 窗口仍在。
  详见 `../audit-20261227/a10-win-defender-20261227/README.md`。
- 该结果只覆盖本机 Windows Defender 的这一项；第三方杀毒/SmartScreen、真正
  x86-64/Windows 10、原生 ARM64/32 位、真实 PaddleOCR 仍未验收。
