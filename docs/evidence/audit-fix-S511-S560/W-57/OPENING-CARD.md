# 开工卡 · W-57 / S-569 + S-570（发布脚本仓库根硬编码）

> 说明：本卡为提交后补记（执行依据为 `PENDING-DECISIONS-20261226/README.md` 待决 4 的已备补丁与隔离演练，实际改动与计划一致）。

- ① 当前步骤/门禁：审计批次后续小修（发布前工具修复），不是发布、不是历史重写。
- ② 依据条款：根 `AGENTS.md` §1/§2；`docs/ISSUES.md` S-569、S-570；隔离演练 `PENDING-DECISIONS-20261226/s569-s570-rehearsal-20261226.txt`（未打补丁 2 failed → 打补丁 2 passed）。
- ③ 本步允许范围：应用 `s569-s570-fix.patch`——`scripts/kb_release.py`、`scripts/kb_download_page.py` 的 `REPO` 改为跟随脚本位置；新增 `kb-next/tests/product/test_release_repo.py` 2 条回归；更新 ISSUES/HANDOFF/待决页与 W-57 证据。
- ④ 明确不做：不升版本（仍 2.0.0）、不发布、不打包/推送、不重写历史、不改 README/下载页内容、不动数据/服务/NAS。
- ⑤ 验收：定向 `test_release_repo.py` 2 passed；`ruff check` ✓；`kb-next/scripts/check.sh` 全量 1435+173 passed rc=0；`secret_scan` 阻断 0/提示 2。
- ⑥ 计划外/待确认：发布 2.0.1、S-566 B 历史重写（含 S-571 强推/S-572 修复）、S-561 其它部署清洗、S-573 换密码、S-574 扫描补丁仍待用户。
