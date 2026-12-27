# S-715 同步脚本发布主线闸门（2026-12-28）

- 改动：`scripts/kb_sync_all.sh` `sync_repo()` 入口加发布主线闸门；默认允许 `sync-055`/`main`/`master`，可用 `KB_SYNC_PUBLISH_BRANCHES` 覆盖；临时分支与 detached HEAD 整仓跳过并写日志，不推任何远端。
- 回归：`kb-next/tests/product/test_sync_all_git_channel.py` 新增 2 条（`test_temporary_branch_is_skipped_and_remote_main_untouched`、`test_publish_branch_allowlist_can_be_configured`），定向 **8 passed**（4.66 s）。
- 完整门禁：`hv kb-check-s715-fix bash kb-next/scripts/check.sh` → **1662 + 182 passed**，87 s、峰值 1.05 GB、rc=0；日志 `final-gate.log`。
- 背景事故：2026-12-28 00:51 `kbsync` 周期触发时仓库在临时分支 `a10-win11-arm-gui-2072`，把只含 4 个临时 CI 文件的 `76e7ca3e6` 推到两端 `main`；已用 `--force-with-lease` 纠正到 `71900b675`，两端临时分支已删。
