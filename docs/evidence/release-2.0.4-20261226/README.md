# 2.0.4 发布与本机自升级闭环记录（2026-12-26 07:05–07:14）

> 2.0.4 只修 S-582（重启前 pycheck 跳过安装版 `runtime`）。发布后从 2.0.2 走**官方系统更新**连升两趟：第一趟验证 W-67/W-69（替换/重启/校验全过），第二趟用 2.0.4 自己的 W-68 把旧引擎写入的 tag 对象 marker 校正为 peeled 提交；最终 `/api/update/check` = **up_to_date**。本文件不含密钥。

## 1. 版本、正文与文档

- `kb_ver.sh` 2.0.3 → **2.0.4**（11 版本源 + 内置扩展/UPSTREAM）。
- CHANGELOG 2.0.4：W-69 / S-582（重启前静态检查跳过安装版 runtime，不再把第三方 py2 兼容文件误判为语法错误）+ 已知问题 S-580。
- README.md / README.en.md / docs/README.md / docs/安装-macOS.md / docs/安装-飞牛NAS.md → 2.0.4；README 计数保持 1458+173。
- 门禁：`kb_ver.sh --check` ✓ 2.0.4；`kb_release.py --check-docs` ✓；integrity OK；`check.sh` **1458+173 passed，EXIT=0**；secret_scan 阻断 0/提示 2；`git diff --check` OK；`uv sync --frozen --offline` 元数据 2.0.4。
- 发布提交 **cbcd177fb5c300c0fa8dbf30b7f96ed1f7cf9e8f**；注释 tag **v2.0.4**（tag 对象 `9ab24326f6ac48ff602163e86d3bf1db609f5f56` → 提交 `cbcd177f…`）。

## 2. 两包

| 包 | 字节数 | SHA-256 |
|---|---|---|
| `dist/kb-agent_2.0.4_all.fpk` | 87,564,003 | `6d48c67e865ad8c9fa61b941ea95c5226dc3472d7e701529eb416c501fa10726` |
| `dist/知识中枢-2.0.4-macOS.dmg` | 55,205,725 | `5ae6e8ddf22c57fc8518fae6c3aaa368ff240f3481687400b82a53c3592824c9` |

- `deploy/build_fpk.sh` rc=0（载荷 3274）；`mac/installer/build.sh` rc=0（[build-fpk.txt](build-fpk.txt)、[build-dmg.txt](build-dmg.txt)）。

## 3. 推送/发行版

- Gitee：main `8bc8f6d4..cbcd177f`（快进）+ tag v2.0.4。
- GitHub：`kb_gh_push.sh` main cbcd177f + tags（[gh-push.txt](gh-push.txt)）。
- `scripts/kb_release.py`：GitHub 发行版 v2.0.4 id=497807539（两附件 ✓，清旧 v2.0.3 497802568）；Gitee 发行版 v2.0.4 id=1516330（两附件 ✓，清旧 v2.0.3 1516321）；`docs/下载.md` 重生成 2.0.4；`GitHub=✓，Gitee=✓，下载页=✓`（[release-upload.txt](release-upload.txt)）。

## 4. 本机升级：2.0.2 → 2.0.4 首次自升级（真实闭环）

- 升级前备份：`~/Library/Application Support/知识中枢-backup-pre-2.0.4-20261226/`（`data/` + config.py + marker，0700）。
- `POST /api/update/check`（运行中的 2.0.2 用旧引擎 `--refs`）：`latest 2.0.4, remote_commit=9ab24326…（v2.0.4 tag 对象）, local=af7914dd…, newer, can_apply`。
- `POST /api/update/apply {confirm:true}` → 操作 **`20261226-070835-218108`**（[apply-1-response.json](apply-1-response.json)）
- 状态推进（[self-update-1-status.json](self-update-1-status.json)）：
  `fetching` → `checking`（预检）→ **`updating` 成功**（`_program_files` 已跳过悬空链接——W-67 在 2.0.2 生效）→ `restarting`（服务重启）→ **`done`，已升级到 2.0.4**。
- 成功后 `/api/about` = **2.0.4 / 9ab24326f6ac48ff602163e86d3bf1db609f5f56**。**注意**：commit 是 v2.0.4 的 tag 对象 SHA，因为执行升级的 2.0.2 旧 `update_engine` 把注释 tag 的 tag 对象当 `target_commit` 写入 `.kb-release.json`（W-68 在 2.0.3 才修）。
- 验证 W-69：替换后 pycheck（来自新版本 2.0.4 的 `tools/pycheck.py`，`SKIP_DIRS` 含 `runtime`）通过——S-582 不再拦路；`checking`→`restarting`→`done` 全通。**这证明 S-578 悬空链接修复与 S-582 pycheck 修复都在真实升级链路生效。**

## 5. 2.0.4 自身第二次自升级（校正 marker → up_to_date）

- 2.0.4 装好后 `POST /api/update/check`（2.0.4 的 W-68 会剥 peeled 提交）：`latest 2.0.4, remote_commit=cbcd177f…, local=9ab24326…（tag 对象）, version_relation=same, update_available=true` —— 这是旧引擎写下 tag 对象导致的**一次性**「同版本补发」，不是新的产品缺陷。
- `POST /api/update/apply {confirm:true}` → 操作 **`20261226-070940-78702f`** → fetching → updating → restarting → **done**（[self-update-2-status.json](self-update-2-status.json)）；此次由 2.0.4 自己的 self_update/update_engine 执行，target_commit 已是 peeled 提交 `cbcd177f…`，写入 marker 后 `/api/about` = **2.0.4 / cbcd177fb5c300c0fa8dbf30b7f96ed1f7cf9e8f**。
- 再次 `POST /api/update/check`（[post-update-check-status.json](post-update-check-status.json)）：`state=up_to_date, latest 2.0.4, update_available=false, remote_commit=local_commit=cbcd177fb5c3…, version_relation=same`。**同版本误报消失，系统更新链路闭环。**
- 生产验证：`/api/health` 200；`/api/about` & `/api/version` = 2.0.4 / cbcd177f；DeepSeek 配置保留（`deepseek-flash` 默认、`deepseek-v4-pro`）；真实 `scan-models` 返回两模型已添加 ✓；网关 `/agent-settings?embed=1&page=settings` 与新 `settings-agent.js` 在 2.0.4 上仍生效（`agentProvPreset`/`agentScanResult`/`agentImportScanned`）。

## 6. 新观察（登记 S-583，低，未修）

- 多次升级/失败回滚后，`data/update/backups/` 累积了 5 个目录（1 个安装期 + 4 次操作），本机 `data` 从 185M 涨到 **534M**（几乎全是 update backups）；`deploy/self_update.py` 没有清理旧备份的逻辑（每次 `backup_dir=data/update/backups/<op_id>` 只写不删）。升级功能不受影响，但磁盘占用会随每次更新增长。**本轮不越界删除任何备份**；登记 S-583，待后续按保留策略处理。
- 本机现有备份：`...-backup-pre-2.0.1-20261226`、`...-backup-pre-2.0.2-20261226`、`...-backup-pre-2.0.3-20261226`、`...-backup-pre-2.0.4-20261226` 仍保留，供回退与核查。

## 7. 边界

- 只发布 2.0.4 并在本机升级；未动 NAS；未改待决项 S-566 B / S-573 / S-561 / S-580。
- 生产现为 **2.0.4 / cbcd177f**，`/api/update/check` = up_to_date；系统更新链路（2.0.2→2.0.4 与 2.0.4→2.0.4 校正）均已实测通过。
