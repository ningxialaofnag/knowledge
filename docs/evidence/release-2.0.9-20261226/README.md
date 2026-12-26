# 2.0.9 发布与本机升级记录（2026-12-26 10:50–10:57）

> 不含密钥。发布线：Mac 主线 `sync-055` → Gitee main + GitHub main；NAS 未动。
> 发布提交 `26cd981c4436943b2035d4321a214ecb9194593c`，注释 tag `v2.0.9`（tag 对象 `d375a1ed3db60e2c9e7dad896cdccca66f4155db`）。

## 1. 版本与两包

- `./scripts/kb_ver.sh 2.0.8 → 2.0.9`，同步全部版本源/内置扩展/UPSTREAM/uv.lock；CHANGELOG 2.0.9 写入 S-589~S-596、已知问题与待决；README/README.en/安装文档/用户手册与审计手册同步。
- `kb_ver.sh --check` ✓ 2.0.9；`kb_release.py --check-docs` ✓；`deploy/check_release_integrity.sh . source` OK；`secret_scan` 工作区与 `--rev HEAD` 阻断 0/提示 2；`git diff --check` rc=0。
- 全量门禁：`kb-next/scripts/check.sh` **1462 passed + 180 passed，rc=0**（73s，峰值内存 0.90G，CPU 99%）— [full-check.txt](full-check.txt)。
- 两包（主仓构建）：

| 包 | 字节数 | SHA-256 |
|---|---|---|
| `dist/kb-agent_2.0.9_all.fpk` | 87,974,166 | `9aa08e53bd33c0e44b3bed99cc0dc61902e48ccae77bf01700f77ab93b153350` |
| `dist/知识中枢-2.0.9-macOS.dmg` | 57,891,887 | `9fbde8d5b0f26e7d4eb5963378d88df7bc2790c899d29788a681f2b825ac3cc4` |

  - FPK：`deploy/build_fpk.sh` rc=0，manifest `version=2.0.9`，载荷 3280 文件，[build-fpk.txt](build-fpk.txt)。
  - DMG：`VERSION=2.0.9 ./mac/installer/build.sh` rc=0，通用二进制、签名自检通过，只读挂载 Info.plist 2.0.9，[build-dmg.txt](build-dmg.txt)。
  - 包内抽查：FPK 与 DMG payload 的 `templates/main.html` 均含 `workdirBanner`（2 处）与 `data-sec="classify"`（3 处）；FPK 包内 pyproject 版本 2.0.9。

## 2. 推送 / 发行版

- Gitee `main`、`v2.0.9`（peeled 26cd981c）已推送；GitHub `main`、`v2.0.9` 已同步。
- `kb_release.py` 第一次（10:53:13）两站 API 均失败（GitHub 建 release HTTP 0、Gitee 空响应），3s 退出，未上传任何包；立即重试一次（10:53:26）**成功**，94s，日志 [release-upload.txt](release-upload.txt)，首次失败见 [release-upload-first-fail.txt](release-upload-first-fail.txt)。
- GitHub release **497975235**：`KnowledgeHub-2.0.9-macOS.dmg` 57,891,887、`kb-agent_2.0.9_all.fpk` 87,974,166，两个附件均 `state=uploaded`；清理旧版 v2.0.8、v2.0.7。
- Gitee release **1516931**：两个附件已上传；跟随下载链接实测 Content-Length 与本地一致（[gitee-download-sizes.txt](gitee-download-sizes.txt)），清理旧版 v2.0.7。
- 两站最终发行版清单均只剩 v2.0.9（[release-remote-check.txt](release-remote-check.txt)）；`docs/下载.md` 自动更新为 2.0.9 并通过 `kb_download_page.py --check`。

## 3. 本机生产升级 2.0.7 → 2.0.9

- 升级前备份：`~/Library/Application Support/知识中枢-backup-pre-2.0.9-20261226`（`.kb-release.json` + `config.py` + `data/`，394M，0700）。
- `POST /api/update/check`（`X-Requested-With: kb-update`）→ latest **2.0.9**、remote_commit `26cd981c…`、state `update_available`、can_apply true（[pre-update-check-status.json](pre-update-check-status.json)）。
- `POST /api/update/apply {confirm:true}` → 操作 **`20261226-105523-d24a36`**（[apply-response.json](apply-response.json)）：10:55:26 fetching → 10:55:51 updating → 10:56:11 **done 2.0.9**（[self-update-status.json](self-update-status.json)）。
- 升级后 `/api/about` = **2.0.9 / 26cd981c**；`/api/health`、`/api/version`、`/api/workdir`、`/api/classify/status`、`/?page=settings`、`/agent-settings?embed=1&only=classify` 全部 200，首页 HTML 含 `workdirBanner` 与分类入口（[prod-api-check.txt](prod-api-check.txt)）。
- 再查更新状态 → **`up_to_date` / latest 2.0.9 / remote_commit=local_commit=26cd981c**（[post-update-check-status.json](post-update-check-status.json)）。
- 升级日志显示新启动路径并行拉起 app/api/agent 后再起网关，并自动清理旧程序备份 1 个。

## 4. 边界/遗留

- 未动 NAS；未配置真实 WPS、未做真实模型成稿、真实外部渠道入站/回复验收。
- A-01 主壳统一、A-03 旧文件上传去留、A-06 旧采集/对话入口去留仍需用户拍板；决定前不删入口/数据。
- A-10 Windows 安装包与验证未做；A-13 真实外部能力未验收。
- `tools/ui/settings_check.py` 的 17 节期望已更新，但本轮在隔离实例上因就绪条件 `#kbStats .kb-stat` 等待超时未作为通过证据，且该脚本未做三层降载；后续需治理后在完整实例重跑。
