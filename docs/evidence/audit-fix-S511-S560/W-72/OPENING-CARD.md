# W-72 开工卡 / S-583：自升级操作备份只增不减

- 时间：2026-12-26（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `bd5b6285`（2.0.5 发布收尾）；版本 2.0.5；工作区干净。
- 依据：ISSUES **S-583**（低，2.0.4 升级验证后发现，只登记）。用户指令「继续按当前任务和既定计划往下做，不要停、不要等用户确认」。
- 只改：`deploy/self_update.py`（归档升级成功收尾时按保留数清理旧操作备份；新增纯函数便于测试）、`tests/test_archive_update.py`（先红回归）。
- 不改：升级流程/回滚逻辑/`update_engine.py`/安装期备份/生产数据/版本（本条只修代码并提交，发布单独一步）。

## 现状

- `deploy/self_update.py::_run_archive()` 每次升级在 `data/update/backups/<op_id>/` 复制一份旧程序文件（`_backup_program`）；使用它的只有同一操作的失败回滚 `_archive_rollback()`。
- 成功或失败后备份都留在磁盘、没有任何清理入口。本机实测 `~/Library/Application Support/知识中枢/data/update/backups/` 9 个目录共约 600M（其中 8 个为操作备份、1 个 `install-20261218-140346` 安装期备份）。
- 结论：操作备份只在本次操作失败回滚时需要；成功后旧的程序快照被后续版本取代，长期保留无用途但占磁盘。

## 最小修法

1. 新增常量 `ARCHIVE_BACKUP_KEEP = 2` 与 `_prune_archive_backups(data_dir, protect=(), keep=ARCHIVE_BACKUP_KEEP)`：
   - 只看 `data/update/backups/` 下名称匹配操作号格式 `^\d{8}-\d{6}-[0-9a-f]{6}$` 的目录（`install-*` 与其它名称一律不动）；
   - 按名称倒序（操作号含时间戳，天然时间序），保留最新 `keep` 个；其余用 `shutil.rmtree` 删除，单个失败只记日志不抛错；
   - `protect` 里的目录（当前操作）永不参与计数/删除。
2. 只在 `_run_archive()` **验证成功、即将写完成状态前**调用一次（失败/回滚路径不清理，保留回滚与现场备份）；日志写明删了哪些目录。
3. 保留策略写进 `docs/自动升级-设计.md` 对应 archive 小节（回滚依赖说明）。

## 验收

- 先红：新增「成功升级后清理更早操作备份、保留最新 2 个 + 当前操作 + install-* + 非操作号目录」用例在旧代码下失败。
- 先红：新增「失败升级不清理任何备份、保留本次备份」用例在旧代码下失败（旧代码本就不清理，用「失败后当前备份必须在」回归锁定）。
- 修后：`tests/test_archive_update.py` 全过、`tests/test_self_update.py`、`tests/test_update_engine.py` 全过；`kb-next/scripts/check.sh` 全量通过；`git diff --check`；`secret_scan`.
