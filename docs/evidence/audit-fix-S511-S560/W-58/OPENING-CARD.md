# 开工卡 · W-58 / S-574（正文式凭据规则 + value 级占位豁免）

> 说明：本卡为提交后补记（执行依据为 `PENDING-DECISIONS-20261226/README.md` 待决 5 第 2 项的已备补丁与隔离演练，实际改动与计划一致）。

- ① 当前步骤/门禁：审计批次后续安全修复（扫描器盲区），不是发布、不是历史重写、不是换密码。
- ② 依据条款：根 `AGENTS.md` §2；`docs/ISSUES.md` S-574；隔离演练 `PENDING-DECISIONS-20261226/s574-prose-credential-rehearsal-20261226.txt`（原脚本 4 failed/8 passed → 补丁 12 passed）。
- ③ 本步允许范围：应用 `s574-prose-credential-fix.patch`——`scripts/secret_scan.sh` 新增「正文凭据（账号/值）」BLOCK 规则与 value 级占位豁免、个人微信号规则改 value 级；`docs/交付-同事机-20261212-0.0.46.md` 第 94 行两处微信号改 `your_wechat`；新增 `test_secret_scan_prose_credential.py` 8 条回归；应用后把补丁证据文件第 9 行删除行里的公开微信号改回 `your_wechat`；更新 ISSUES/HANDOFF/待决页与 W-58 证据。
- ④ 明确不做：不换密码、不动本机凭据文件、不重写历史、不发布、不升版、不推送、不改其它规则的整行占位豁免、不对 NAS 做任何操作。
- ⑤ 验收：两个扫描测试文件 12 passed；ruff ✓；全量 `check.sh` 1443+173 passed rc=0；工作区与 `--rev HEAD` 阻断 0/提示 2；新规则全历史 1,396 提交命中 115 行/115 提交/1 路径（= 115 个 S-573 泄漏快照，0 误报）。
- ⑥ 计划外/待确认：S-573 换密码/清旧值（高，仍待用户）、S-566 B 历史重写、发布 2.0.1、S-561 其它部署清洗、S-571/S-572。
