# 知识中枢 2.0.33（已被 2.0.34 取代）

日期：2026-12-26

- 2.0.33 首次完成 S-627 永久修复：`mac/KBShell` 随源码归档分发、原子替换/备份/回滚、旧更新器启动对账兜底。提交 `929f98e9`、壳构建解耦 `c7e89a60`，tag `v2.0.33`。
- 该版本曾发布到双站（GitHub release 498389556、Gitee 1519909），本机官方自升级操作 `20261226-203149-7efc39` done（2.0.32→2.0.33）。升级后实测发现 S-616 残留：旧 2.0.32 API 写了 `logs/api.pid`、旧 2.0.32 更新器写了 `logs/update.log`；同时 2.0.33 的升级日志仍写程序目录 `logs/update.log`。2.0.34 修复后已清理双站旧发行版（现只保留 v2.0.34），本机最终状态见 `../release-2.0.34-20261226/README.md`。
- 2.0.33 发布物 SHA-256（本机检查删除前记录）：FPK `8dfb964f31185ffbf1d2dc497e617a0bebde2bef75b0f9343283c79ed513d9ac`，DMG `f34374c117dbdb68ebec4772637e34bbc737da13a9c1b37bcc1a11c406f597be`；2.0.33 壳 SHA-256 `f8dc62337f020ae32d6af80c1f035f851db9fcf4625c623d9285a4cc310cbd93`。
- 门禁：`tests/test_archive_update.py` 23/0、`test_update_engine.py` 10/0、`deploy/tests/test_release_integrity.sh` 22/0、`tests/test_storage_root.py` 40/0、`kb-next/scripts/check.sh` 1479+180 passed、`pycheck` 587 OK。
- 最终发布与本机验证、QA 报告见 2.0.34 证据目录；本版本不再作为对外安装入口。
