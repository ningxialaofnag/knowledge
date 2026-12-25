# T2-3 验收卡

- 任务：P2 / T2-3 组合规则与生效集合
- 验收时间：2026-12-24 20:17 CST
- 实现提交：`2b63218`（`route-v2`，已部署）
- 实现闭环：☑ 开工卡　☑ 组合　☑ 去重　☑ 冲突　☑ 绑定交集　☑ unbound/missing　☑ 测试　☑ 已提交并部署
- 验收闭环：☑ 逐项 PASS　☑ HANDOFF 已更新　☑ 看板/Timeline 已更新

## 结论

**PASS。** `route()` 在原来的候选/规则/模型选择之后增加组合层：生效技能最多 1 文体 + 0~1 领域 + 1 任务；同一包按 id/来源/版本/digest 去重，id 与别名同时点名只留一次，不同包共享别名不合并；同角色多包、别名歧义、`excludes`/`compatible_with` 互斥都不硬拼，返回可澄清的冲突；用户指定优先且保留 `source=user`；未启用项进入 `unbound` 并附现有启停 API 入口；未安装项进入 `missing`；没有可用文体包时返回沿用现有默认写作档案的 `fallback` 说明，不伪造技能包。T2-4 可以开始。

## 逐项结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| 1 文体 + 0~1 领域 + 1 任务，合计 ≤3 | PASS：最多每个角色一个；真实目录带领域样例为 `gongwen + ehs-expert + writing-task`；explicit 三项也仍只输出 3 项 | `test_three_role_effective_set_is_at_most_three`；`real-catalog-route.json` 的 `three-roles` |
| 同源去重、别名不参与去重 | PASS：同一包 `gongwen` 与展示名 `公文写作` 同时点名只留一次；`alpha`/`beta` 两个不同包共享别名 `智能` 时不会合并，按 `role_limit` 冲突；按别名 `智能` 点名且命中两个包时按 `ambiguous_explicit` 澄清 | `test_same_package_by_id_and_alias_is_deduplicated_once`、`test_same_alias_on_two_packages_is_not_used_as_dedupe_identity`、`test_ambiguous_alias_is_reported_not_guessed`；`id-and-display-dedupe` |
| 用户指定优先、自动不覆盖 | PASS：A1 要公文时用户指定 `xiaoshuo`，入选为 `xiaoshuo + writing-task`，`gongwen` 不在结果；`xiaoshuo` 标记 `source=user`，顶层 `source=user` | `test_explicit_wins_over_auto_and_is_marked_user`；`explicit-override` |
| 互斥文体/包不硬拼、冲突澄清 | PASS：公文+小说按 `role_limit` 冲突，两者都不进 `skills`；用户双方互斥按 `excludes` 冲突，双方都不组合；自动双方互斥按时保留一个并说明；均可返回问题与候选 | `test_role_limit_conflict_does_not_hard_combine_two_writing_packages`、`test_excludes_between_two_user_packages_needs_clarification_and_combines_neither`、`test_resolved_excludes_conflict_lets_explicit_package_win_and_explains_drop`、`test_compatible_with_mismatch_is_not_hard_combined`；`role-limit-conflict` |
| 冲突记录可复查 | PASS：冲突含 `kind/roles/ids/names/reason/question/options/source/unresolved/kept/dropped`；顶层 `needs_clarification` | `test_writing_route_compose.py` 全部断言；真实探针 `role-limit-conflict` |
| 生效集合 = 绑定目录 ∩（路由 ∪ 用户指定） | PASS：用户指定只按当次可路由候选解析；不在目录的 `ghost-writing` 不进 `skills`、不编造 id；只保留绑定目录内项目 | `test_explicit_unknown_is_missing_and_blocks_that_claimed_role`；`unknown-user-package` |
| 未启用进 `unbound` + 启用入口 | PASS：用户指定或规则/模型选中的停用包不进入 `skills`、不静默换用别的包；`unbound` 含原因、revision/digest、`enable{label,method,url,body}`；真实目录副本上用户指定与自动选中两条路径都得到 `gongwen` unbound 与 `/api/product/settings/extensions/skills/gongwen/toggle` | `test_disabled_user_package_is_unbound_with_enable_entry_and_not_replaced`、`test_disabled_auto_pick_is_unbound_instead_of_silently_using_other_package`；`disabled-user`、`disabled-auto` |
| 未安装/缺包说明 | PASS：未知包进 `missing` 且写明未静默替换；没有文体候选时 `missing` 给出 `no_candidate`，同时 `fallback.used=true` | `test_explicit_unknown_is_missing_and_blocks_that_claimed_role`、`test_no_writing_candidate_reports_missing_and_uses_generic_fallback` |
| 无候选兜底 | PASS：无可用文体包时返回 `fallback{used,role,kind,profile_id,name,reason}`，指向现有 `default` 写作档案；不伪造“通用写作”技能包，也不把兜底混进 `skills` | `test_no_writing_candidate_reports_missing_and_uses_generic_fallback` |
| 解析信息完整 | PASS：入选项含 id/role/name/revision/digest/enabled/reason/confidence/source；`catalog_snapshot` 覆盖 id/角色/revision/digest/enabled/来源/legacy/别名/excludes/compatible_with；`route_version=route-v2` | [writing_route.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_route.py>)；`real-catalog-route.json` |
| 旧路由与旧写作不回归 | PASS：T2-2 的规则快路径、模型选择、超时/坏 JSON/未知 id 回退仍 10 passed；旧 A1–A8、单选技能、writing_prep 与 webchat 测试通过 | `test-writing-route-compose.txt`；`test-related.txt` |
| 模型不新增角色、旧链路不动 | PASS：未改 A1–A8 角色、未新增技能包/表/端口；组合只作用于路由返回 | [writing_route.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_route.py>) |
| 测试与静态 | PASS：T2-3 定向 **13 passed**；相关 6 文件 **88 passed**；`check.sh` **exit 0**（product/native **1043 passed**、kb_core+legacy **102 passed**）；ruff/compileall/no_flask/no_cloud/diff-check 通过 | `test-writing-route-compose.txt`、`test-related.txt`、`check-full.txt`、`static-checks.txt` |
| 真实目录 | PASS：生产 22 条目录 + kbx，7 个场景全部规则快路径、模型未调用；无编造 id；停用项只在内存副本模拟，未改生产库 | `real_catalog_probe.py`、`real-catalog-route.json` |
| 生产只读 | PASS：部署前后技能七表、28 条 `writing_prep`、A1/方案/证据提示词完全一致；未新增/修改生产数据 | `production/production-before.json`、`production/production-after.json`、`production/production-compare.txt` |
| 运行态 | PASS：四服务 active、`/healthz` ok、`/api/version` 1.6.6、commit `2b63218`；启动日志无 `/writing_route` 相关 traceback | `runtime-check.txt` |

## 实现摘要

- [writing_route.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_route.py>)：`route_version=route-v2`；`route()` 增内部 `explicit`；新增 `_compose()`、`_explicit_index()`、`_dedupe_items()`、`_pair_incompatibility()`、`_fallback_record()`、`_unbound_row()`/`_enable_action()`；输出新增 `unbound/conflicts/needs_clarification/fallback`，既有字段含义不变。
- [test_writing_route_compose.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_writing_route_compose.py>)：13 个新用例。
- 生产部署：`kb-next/scripts/restart_app.sh T2-3`；提交 `2b63218`。

## 残余 / 后续

- **T2-4**：组合结果尚未接入 A1 后流程，也未生成/落库/推送 `route_plan` 或接入确认卡；`unbound.enable` 与 `conflicts.options` 已为确认卡准备好数据，但界面/确认行为留 T2-4。
- **T2-5**：未改 `/api/chat/stream` 与输入条；`explicit` 只是服务内部入口，尚未接收请求里的 `skills`。
- `fallback` 只描述沿用现有 `default` 写作档案；当前没有名为“通用写作”的技能包，未伪造虚拟包。T2-4 需要在确认卡上明确呈现“缺文体包、按默认档案继续”，不能静默处理。
- T2-2 已实现的模型选择仍可能为某些角色调用模型；用户指定结果在组合层优先且不会被覆盖。尚未接入真实生产模型路由调用，T2-4 接线后补端到端验收。
- 存量 S-483 仍未修（git 私有 ref 问题，与本任务无关）；S-474 已在 T1-10 关闭。
- 本任务未新增 `docs/ISSUES.md` 条目；组合规则属计划内功能，不是缺陷修复。

## 证据

- 开工卡/命令：[OPENING-CARD.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-3/OPENING-CARD.md>)、[commands.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-3/commands.txt>)
- 测试/静态：[test-writing-route-compose.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-3/test-writing-route-compose.txt>)、[test-related.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-3/test-related.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-3/check-full.txt>)、[static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-3/static-checks.txt>)
- 真实目录：[real_catalog_probe.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-3/real_catalog_probe.py>)、[real-catalog-route.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-3/real-catalog-route.json>)
- 生产只读：[production-before.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-3/production/production-before.json>)、[production-after.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-3/production/production-after.json>)、[production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-3/production/production-compare.txt>)
- 运行态：[runtime-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-3/runtime-check.txt>)
