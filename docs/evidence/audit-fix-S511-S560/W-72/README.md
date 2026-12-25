# W-72 / S-583：自升级操作备份只增不减 → 成功后只保留最近 2 个操作备份

- 时间：2026-12-26 07:37–07:46（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `bd5b6285`（2.0.5 发布收尾）；版本 2.0.5（未升版本）。
- 依据：ISSUES **S-583**（低）；开工卡 [OPENING-CARD.md](OPENING-CARD.md)；用户指令「继续按当前任务和既定计划往下做，不要停、不要等用户确认」。
- 只改：`deploy/self_update.py`（新增 `_prune_archive_backups()` 与 `ARCHIVE_BACKUP_KEEP=2`，归档升级成功收尾时调用）、`tests/test_archive_update.py`（2 条回归，先红后绿）、`docs/自动升级-设计.md`（备份保留策略说明）。不改升级/回滚流程、`update_engine.py`、安装期备份、生产数据、版本。

## 1. 根因与修法

- 根因：`_run_archive()` 每次在 `data/update/backups/<op_id>/` 备份旧程序文件；只有同一操作的失败回滚 `_archive_rollback()` 用这份备份。成功或失败后都没有清理入口 → 本机 9 个目录约 600M（8 个操作备份 + `install-20261218-140346`）。
- 修法：新增 `_prune_archive_backups(data_dir, protect=(), keep=ARCHIVE_BACKUP_KEEP)`：
  - 只处理 `data/update/backups/` 下名称匹配 `^\d{8}-\d{6}-[0-9a-f]{6}$`（自升级操作号）的目录；`install-*` 与其它名称目录一律不动；
  - 按名称倒序（操作号含时间戳=时间序）保留最近 `keep=2` 个；`protect`（本次操作备份）永不删除；单个 `rmtree` 失败只跳过；
  - **只在 `_run_archive()` 完全成功、写 `done` 前**调用一次（`protect=(当前 op_id,)`），日志写明删掉的目录；失败/回滚路径不清理任何备份（回滚依据和现场都保留）。
  - 回滚只依赖本次操作的备份：成功后的旧备份仅作人工恢复/取证参考，所以「保留最近 2 个」足够。
- 文档：`docs/自动升级-设计.md` 的 archive 小节补「备份保留（S-583）」一条。

## 2. 证据（本目录）

- [red-before.txt](red-before.txt)：旧 `deploy/self_update.py`（git HEAD 版本）下跑新增两条用例 → **FAILED (failures=1)**，`test_successful_archive_upgrade_prunes_old_operation_backups` 报早于最近 2 份的 `20261220-…` 仍在；失败路径用例先绿（旧代码本就不清理）。
- [archive-tests.txt](archive-tests.txt)：`./venv/bin/python tests/test_archive_update.py -v` → **10 passed, EXIT=0**（原 8 + 新 2）。
- [related-upgrade-tests.txt](related-upgrade-tests.txt)：`tests/test_self_update.py` → **3 passed**；`tests/test_update_engine.py` → **10 passed**。
- [full-check.txt](full-check.txt)：`kb-next/scripts/check.sh` → **1461 passed + 173 passed, EXIT=0**。
- [secret-scan-worktree.txt](secret-scan-worktree.txt) / [secret-scan-revHEAD.txt](secret-scan-revHEAD.txt)：工作区与 `--rev HEAD` 均 `[secret] ✓ 干净`，rc=0。
- `git diff --check` rc=0；`python -m py_compile deploy/self_update.py tests/test_archive_update.py` OK。

## 2b. 2.0.6 真实升级后的实测补记（2026-12-26 07:52）

- 2.0.5→2.0.6 的归档升级由升级前已加载的旧 2.0.5 `self_update.py` 进程执行，所以这次升级收尾**没有**自动清理（`update.log` 无「已清理旧程序备份」行）；2.0.6 的新 `deploy/self_update.py` 在替换后已落盘。
- 升级后用已安装 2.0.6 的 `_prune_archive_backups(data_dir, protect=('20261226-074940-2fe141',))` 对真实 `data/update/backups/` 补执行一次：10 个目录 863M → 删除 7 个更早操作备份 → 保留 `20261226-073046-752f0f`、`20261226-074940-2fe141`、`install-20261218-140346` 共 3 个，**387M**。证据 `docs/evidence/release-2.0.6-20261226/backup-prune-real.txt`。
- 结论：**从 2.0.6 以后的每次成功归档升级起自动执行**；本次是跨版后手工补执行一次；升级前备份保留原 backups 可逆。

## 3. 边界

- 本轮只在主仓改代码/测试/文档并提交，**未升版本、未打包、未发布、未改生产**；2026-12-26 的正式版本仍是 2.0.5。
- 未删任何本机真实备份（策略只在「下一次成功归档升级」后生效）；待随下一版发布并随本机自升级验证。
