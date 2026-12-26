# 2.0.7 发布与本机升级记录（2026-12-26 07:53–08:25）

> 2.0.7 交付一项修复：W-74 / S-586（旧站其它模块 8 处兜底默认模型 `deepseek-v4-flash` → 当前 `deepseek-flash`）。本文件不含密钥。

## 1. 版本与两包

- `kb_ver.sh` 2.0.6 → **2.0.7**（版本源 + 5 个内置扩展 + UPSTREAM + CHANGELOG 空条）；CHANGELOG 2.0.7 写 W-74/S-586 + 待决说明；README.md / README.en.md / docs/README.md / docs/安装-macOS.md / docs/安装-飞牛NAS.md → 2.0.7；测试计数仍 **1461+173**（W-74 新回归在根 `tests/`，不在 kb-next check 计数内）。
- 门禁：`kb_ver.sh --check` ✓ 2.0.7；`kb_release.py --check-docs` ✓；`deploy/check_release_integrity.sh "$PWD" source` OK；`kb-next/scripts/check.sh` **1461 + 173 passed，rc=0**（[full-check.txt](full-check.txt)）；`secret_scan` 工作区 / `--rev HEAD` 阻断 0 / 提示 2（[secret-scan-worktree.txt](secret-scan-worktree.txt)、[secret-scan-revHEAD.txt](secret-scan-revHEAD.txt)）；`git diff --check` rc=0。
- 发布提交 **b87b685f16467da971e62f9f06c436c9c88b9940**；注释 tag **v2.0.7**（tag 对象 `4643a22eea7f8b89236d64c7744ed189aa934b6b`）。

| 包 | 字节数 | SHA-256 |
|---|---|---|
| `dist/kb-agent_2.0.7_all.fpk` | 87,582,771 | `aab8f04f1251f9e19ca46117b8041468af11a3293ee3876f5ab8b8477ba44e03` |
| `dist/知识中枢-2.0.7-macOS.dmg` | 58,578,500 | `497c6813aae65edbf081d2c5fb3bb6e3e9642fd1a26eb7a8f38af0fd879e7a73` |

- `deploy/build_fpk.sh` rc=0（载荷 3276 文件，[build-fpk.txt](build-fpk.txt)）；`mac/installer/build.sh` rc=0（签名自检通过，[build-dmg.txt](build-dmg.txt)）；见 [artifacts.txt](artifacts.txt)。

## 2. 推送 / 发行版

- 推送：Gitee main `e6f3ef79..b87b685f`（快进，`./scripts/gitee.sh push` rc=0）；tag `v2.0.7` 已推（对象 `4643a22e…`）。GitHub main + tag（`./scripts/kb_gh_push.sh` rc=0，远端 main = `b87b685f…`）。
- 远端引用核对：Gitee `ls-remote` main=`b87b685f…`、`refs/tags/v2.0.7^{}`=`b87b685f…`；GitHub API `git/ref/heads/main`=`b87b685f…`、`git/ref/tags/v2.0.7`=`4643a22e…`（注释 tag）。
- 发行版（`python3 scripts/kb_release.py`，最终一次成功；[release-upload.txt](release-upload.txt)）：
  - GitHub release **497848388**：`KnowledgeHub-2.0.7-macOS.dmg` 58,578,500 B（state=uploaded）、`kb-agent_2.0.7_all.fpk` 87,582,771 B（uploaded）；清理旧 v2.0.6 两个（497839636、497841386）；列表只剩 v2.0.7。
  - Gitee release **1516420**：`知识中枢-2.0.7-macOS.dmg` 58,578,500 B、`kb-agent_2.0.7_all.fpk` 87,582,771 B；清理旧 v2.0.6（1516382）；列表只剩 v2.0.7。
  - `docs/下载.md` 已由脚本更新为 2.0.7，`kb_download_page.py --check` ✓。

### 发布过程中的网络重试（如实记录）

- 第 1 次 `kb_release.py`（07:58 起，前台 600s 后转后台）：GitHub 建了 release v2.0.7（id 497848388），DMG 上传 900s 超时（HTTP 000），FPK 上传 900s 超时；服务端留下 DMG 附件 `state=starter`（size 58578500，未完成）；Gitee 创建失败（空响应）。
- 第 2、3 次用后台任务重跑：快速失败（GitHub GET HTTP 0、Gitee 空响应）——同一时段前台 curl 探测两站 API 均为 200，属瞬时通道问题。
- 处理：删除 `starter` 状态附件（id 943431268）与一个 13B 上传探针附件（探针 201 OK 后即删）；没有删任何 `state=uploaded` 的附件；未改远端分支/标签。
- 第 4 次前台重跑：**一次全部成功**（GitHub 两附件 uploaded、Gitee 两附件 ✓、旧版清理、下载页 2.0.7 与发行版核对 ✓）。两站最终列表只有 v2.0.7。
- 另：08:17 首次调用 `git tag` 推 Gitee 时因工作区里有刚写入的推送日志文件，`gitee.sh push` 拒绝（工作区不干净）；随后把日志移到仓库外并重跑 → rc=0。tag 本身第一次已推送成功。

## 3. 本机升级 2.0.6 → 2.0.7（官方自升级一次通过）

- 升级前备份：`~/Library/Application Support/知识中枢-backup-pre-2.0.7-20261226/`（`.kb-release.json` + `config.py` + `data/`，chmod go-rwx，**394M**）。
- `POST /api/update/check`（运行中的 2.0.6，`X-Requested-With: kb-update`）→ 状态 `update_available`：latest 2.0.7 / `remote_commit=b87b685f16467da971e62f9f06c436c9c88b9940`（peeled 提交）/ `local_commit=1badefe0…` / `newer` / `can_apply=true`（[pre-update-check-status.json](pre-update-check-status.json)）。
- `POST /api/update/apply {confirm:true}` → 操作 **`20261226-081708-d35f55`**（[apply-response.json](apply-response.json)）：08:17:08 queued → 08:18:04 **done 2.0.7**（[self-update-status.json](self-update-status.json)）。
- 成功后 `/api/version` & `/api/about` = **2.0.7 / b87b685f…**；`/api/health` 200；`/api/chat/models` 保留 `deepseek-flash`（默认，uuid d6cd4df0…）+ `deepseek-v4-pro`；provider-catalog **40**；`/`、`/?page=settings`、`/?page=agent`、`/agent-settings?embed=1&only=agent` 全 200（[prod-api-check.txt](prod-api-check.txt)）。
- 再 `POST /api/update/check` → **`state=up_to_date, latest 2.0.7, update_available=false, remote_commit=local_commit=b87b685f…`**（[post-update-check-status.json](post-update-check-status.json)）。

## 4. W-72 备份清理首次自动生效

- 升级日志（op `20261226-081708-d35f55` 的 `log_tail`）出现：**「已清理旧程序备份 1 个：20261226-073046-752f0f」**。
- 升级后 `data/update/backups/` 剩：`20261226-074940-2fe141`、`20261226-081708-d35f55`、`install-20261218-140346`，共 **387M**。

## 5. 边界/遗留

- 未动 NAS；未改待用户决定项 S-566 B / S-573 / S-561。
- 旧站说明性注释（`tools/classify/p1_probe.py:77`、`insights.py:765`）与 `kb-next` 历史夹具仍保留 `deepseek-v4-flash`（历史记录，非默认值）。
- 当前生产：**2.0.7 / b87b685f**，`/api/update/check` = **up_to_date**。
