# 开工卡 · W-59 / S-572（kb_gh_push.sh 的 gitc 递归）

- ① 当前步骤/门禁：审计批次后续小修（不涉及发布、不涉及历史重写）。
- ② 依据条款：`docs/ISSUES.md` S-572；证据 `docs/evidence/audit-fix-S511-S560/PENDING-DECISIONS-20261226/s566b-push-preconditions-20261226.txt`（隔离复现 `GIT_CFG=(a b c)` 调 `gitc --version` → 退出码 -11）；根 `AGENTS.md` §2（一件事一次提交，证据指到命令输出）。
- ③ 本步允许范围：`scripts/kb_gh_push.sh` 的 `gitc()` 一行（递归调用 `gitc` → `git "${GIT_CFG[@]}"`）；新增 `kb-next/tests/product/test_gh_push_gitc.py` 1 条回归；更新 `docs/ISSUES.md`、`docs/HANDOFF.md`、待决页与 W-59 证据。
- ④ 明确不做：不加 `--force`/`--force-with-lease`（S-571 仍待用户）；不改推送流程、远端、tag 处理、凭据；不推送任何东西、不访问远端；不发布、不升版、不重写历史、不改数据/服务/NAS。
- ⑤ 验收：先红——旧 `gitc()` 下新回归 1 failed（探针 `rc=139`）；修复后定向 1 passed、`bash -n scripts/kb_gh_push.sh` OK、`kb-next/scripts/check.sh` 全量绿、`./scripts/secret_scan.sh` 阻断 0。
- ⑥ 计划外/待确认：S-571（强推参数，S-566 B 的前置）、S-566 B 历史重写、S-573 换密码与发布 2.0.1 仍待用户；本步只关 S-572 的递归缺陷。
