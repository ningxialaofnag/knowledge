# 2.0.6 发布与本机升级记录（2026-12-26 07:40–07:56）

> 2.0.6 交付两项修复：W-72 / S-583（归档自升级成功后只保留最近 2 个操作备份）；W-73 / S-580（旧站 DeepSeek 预设/默认模型改当前 `deepseek-flash` / `deepseek-v4-pro`）。本文件不含密钥。

## 1. 版本与两包

- `kb_ver.sh` 2.0.5 → **2.0.6**（版本源 + 5 个内置扩展 + UPSTREAM + CHANGELOG 空条）；CHANGELOG 2.0.6 写 W-72/S-583、W-73/S-580 + 已知 S-586；README/README.en/docs/README/安装文档 → 2.0.6，全量测试计数仍 **1461+173**（W-72/W-73 在根 `tests/`，不在 kb-next check 计数内）。
- 门禁：`kb_ver --check` ✓；`kb_release.py --check-docs` ✓；`check_release_integrity.sh source` OK；`kb-next/scripts/check.sh` **1461+173 passed, EXIT=0**（[full-check.txt](full-check.txt)）；`secret_scan` 工作区/`--rev HEAD` 干净（[secret-scan-worktree.txt](secret-scan-worktree.txt)、[secret-scan-revHEAD.txt](secret-scan-revHEAD.txt)）；`git diff --check` OK。
- 发布提交 **1badefe06d04814f234a5e8d7d919577c9188e8a**；注释 tag **v2.0.6**（tag 对象 `57e44d44e81ae20625cb902039ceff5237bbb6c5`）。

| 包 | 字节数 | SHA-256 |
|---|---|---|
| `dist/kb-agent_2.0.6_all.fpk` | 87,577,695 | `3e3d887230d9ab6226b28648959680d9b9c253fd72f7a1e4b97b5ddbc44a8d2f` |
| `dist/知识中枢-2.0.6-macOS.dmg` | 57,817,425 | `dad9ca1be6a677f6eade677c8fcf2ae9dd8959e5fce979c12538f018a936abd6` |

- `deploy/build_fpk.sh` rc=0（载荷 3275 文件，[build-fpk.txt](build-fpk.txt)）；`mac/installer/build.sh` rc=0（签名自检通过，[build-dmg.txt](build-dmg.txt)）。

## 2. 推送 / 发行版

- 推送：Gitee main `bd5b6285..1badefe0`（快进）；GitHub main `bd5b6285..1badefe0`（kbghssh/SSH over 443）。本地 `sync-055` = 两站 main = `1badefe0`。
- 标签修正（见下「操作事故与纠正」）：两站 `refs/tags/v2.0.6` 最终都是本地注释 tag 对象 `57e44d44…`。

### 操作事故与纠正（如实记录）

- 07:44 左右误执行 `python3 scripts/kb_release.py --help`：该脚本不支持 `--help`，把 `--help` 当普通参数，按「两个站都发」直接跑了起来（当时版本号已升 2.0.6、两包已构建，但发布提交尚未提交、tag 未打、main 未推）。它在 GitHub 建了 release v2.0.6（GitHub 自动在旧 main `bd5b6285` 上建了轻量 tag v2.0.6）并上传两个附件、删了 GitHub 旧发行版；Gitee 建了 release id=1516382 并上传了 DMG；进程被终止于 fpk 上传前。
- 纠正：完成发布提交 + 注释 tag v2.0.6 → 先推两站 main 到 `1badefe0`；Gitee 用 `git push gitee +refs/tags/v2.0.6` 把标签改为 `57e44d44`；GitHub 删掉错误 tag ref 后重推注释 tag（GitHub 同时移除了关联旧 release，为 id 497841386）；随后正常执行 `scripts/kb_release.py`：GitHub 重建 release 497841386 并重传两附件 ✓，Gitee 在 1516382 补传 `kb-agent_2.0.6_all.fpk` ✓ 并清理旧发行版 v2.0.5（1516363）；两站当前版本附件均按大小核对通过（[release-upload.txt](release-upload.txt)）。
- 第一次 `kb_release.py` 末尾重生成下载页时 API 暂时取不到两站 releases（下载页=✗）；重新运行 `scripts/kb_download_page.py` 后生成 2.0.6（`docs/下载.md`）且 `--check` ✓。最终状态：两站发行版只有 v2.0.6、附件齐全、下载页 2.0.6。
- 未改写任何提交历史；仅修正了本次误建的一个 tag 引用（轻量 tag → 正确发布提交上的注释 tag）。旧发行版清理是本次发布本来就要做的收尾。

## 3. 本机升级 2.0.5 → 2.0.6（官方自升级一次通过）

- 升级前备份：`~/Library/Application Support/知识中枢-backup-pre-2.0.6-20261226/`（`.kb-release.json` + `config.py` + `data/`，chmod go-rwx，702M，含升级前全部 update backups）。
- `POST /api/update/check`（运行中的 2.0.5）：`current 2.0.5, latest 2.0.6, remote_commit=1badefe06d04814f234a5e8d7d919577c9188e8a, local=6f4e371f…, newer, can_apply`（[pre-update-check-status.json](pre-update-check-status.json)）。
- `POST /api/update/apply {confirm:true}` → 操作 **`20261226-074940-2fe141`**（[apply-response.json](apply-response.json)）：`queued → fetching → updating → checking → restarting（期间 curl 502 属重启窗口）→ done 已升级到 2.0.6`（[self-update-status.json](self-update-status.json)）。
- 成功后 `/api/version` = **2.0.6 / 1badefe06d04814f234a5e8d7d919577c9188e8a**；`/api/health` 200；`/api/about` version 2.0.6。
- 再 `POST /api/update/check` → **`state=up_to_date, latest 2.0.6, update_available=false, remote_commit=local_commit=1badefe0…`**（[post-update-check-status.json](post-update-check-status.json)）。
- 数据/模型保留：`/api/chat/models` = `deepseek-flash`（默认，uuid d6cd4df0…）+ `deepseek-v4-pro`；provider-catalog **40** 个；主页面 `/`、`?page=settings`、`?page=agent`、`/agent-settings?embed=1&only=agent`、`/api/about` 全 200（[prod-api-check.txt](prod-api-check.txt)、[prod-pages-check.txt](prod-pages-check.txt)）。

## 4. W-72 清理策略在真实环境的生效说明

- 2.0.5→2.0.6 的归档升级进程是**升级前加载的 2.0.5 版 `self_update.py`**，它没有清理逻辑（升级日志 `update.log` 无「已清理旧程序备份」行，符合预期）；2.0.6 的新 `deploy/self_update.py` 已随替换落盘（含 `_prune_archive_backups`）。
- 升级后用**已安装 2.0.6 的 `deploy/self_update._prune_archive_backups(data_dir, protect=('20261226-074940-2fe141',))`** 对真实 `data/update/backups/` 执行一次（[backup-prune-real.txt](backup-prune-real.txt)）：
  - 之前 10 个目录 863M；删除 7 个更早操作备份（`20261226-070940-78702f`、`20261226-070835-218108`、`20261226-065353-1afcb5`、`20261226-064518-f335a4`、`20261226-061821-8b722a`、`20261219-164734-069436`、`20261218-140653-24c7ff`）；
  - 之后仅剩 **`20261226-073046-752f0f`、`20261226-074940-2fe141`、`install-20261218-140346`**，**863M → 387M**。
- 结论：保留策略在真实数据上按预期执行；**从 2.0.6 之后的每一次成功归档升级起自动执行**（本次为从旧版跨入后的手工补执行一次）。升级前备份仍保留全部旧备份，可逆。

## 5. 边界/遗留

- 未动 NAS；未改待用户决定项 S-566 B / S-573 / S-561。
- 新登记 S-586（低，未修）：旧站其它模块 `config_manager/llm_client/conv_graph/fast_compile/night_worker/insights/knot` 默认模型仍写 `deepseek-v4-flash`；S-580 范围只覆盖预设与 `model_manager`/旧壳模板。
- 当前生产：**2.0.6 / 1badefe0**，`/api/update/check` = **up_to_date**。
