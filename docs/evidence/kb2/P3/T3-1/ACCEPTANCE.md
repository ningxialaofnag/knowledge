# T3-1 验收卡

**PASS。** 写作运行已能按 `route_plan` 一次注入文体、领域、任务多个技能包；运行开始冻结目录与每包 revision/digest，已确认计划中的旧版本可钉住读取，运行中改目录不影响本稿；旧单技能/无 route_plan 调用保持原行为，空 route_plan 不偷偷回退。

## 实现

- [skills.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skills.py>)：`ProductSkillPreloader` 新增 `route_plan`/`skills` 入参与 `snapshot()`；按计划逐包解析（支持别名），优先按计划 revision 读取旧发布；返回注入正文、每包 revision/digest、运行目录快照 `catalog_snapshot`、计划目录快照与 `missing` 原因。`ProductSkillService` 为每个目录记录补稳定 `digest`，并提供 `record_at_revision()` 钉住旧版本。
- [writing.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing.py>)：`run()` 在运行开始只读一次目录并冻结，设置 `runtime.skill_catalog`，把冻结正文/每包版本随 `prep.skill_snapshot` 交给 `prepare` 节点；`prepare_case()` 直接消费冻结快照，不再二次读目录，并在 case 里记录 `skills` 列表、`skill_snapshot` 与 `skill_injection`（ids/names/roles/source/missing）。
- [skills.py（kb_core）](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/kb_core/skills.py>)：注入头新增“由技能路由选中”，区分用户点名与路由选择；旧显式/自动文案不变。
- 新增 [test_writing_multi_skill.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_writing_multi_skill.py>) 8 个用例；新增 [snapshot_demo.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-1/snapshot_demo.py>) 在临时技能仓库留 JSON 证据。
- **未改** A1–A8 节点/角色/门禁/打包主链路、确认卡、UI、路由算法、生产数据；本轮未重启生产、未改版本。

## 验收项

| 验收项 | 结果 | 证据 |
|---|---|---|
| 多技能注入 | 真实路由计划 `gongwen / ehs-expert / writing-task` 三包全部进入注入正文（3 个技能块）与 case；领域包不再因旧“单技能”路径被漏掉 | [test-t3-1.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-1/test-t3-1.txt>)、[snapshot-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-1/snapshot-demo.json>) |
| 快照冻结 | 运行开始冻结目录；同一 plan 在技能被更新后仍注入旧 revision 与旧正文；`run()` 冻结后工作流内再改目录，case 仍用旧版本；新 plan 才用新版本 | [test-t3-1.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-1/test-t3-1.txt>)、[snapshot-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-1/snapshot-demo.json>) |
| 旧单技能兼容 | 无 `route_plan` 的显式/触发词路径仍只注入 1 包，文案与原行为一致；原有技能测试全过 | [test-t3-1.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-1/test-t3-1.txt>)、[test-p3-chain.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-1/test-p3-chain.txt>) |
| 空计划与缺包 | `route_plan.skills=[]` 不注入；旧 revision 不可用/包缺失/未启用均记 `missing`，不静默换包；旧版本不可用时明确 `revision_matched=false` 后使用当前版本 | [test-t3-1.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-1/test-t3-1.txt>) |
| 定向与链回归 | T3-1 定向 **8 passed**；技能/写作/P2 链 **137 passed** | [test-t3-1.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-1/test-t3-1.txt>)、[test-p3-chain.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-1/test-p3-chain.txt>) |
| 静态与全量 | compileall/ruff/no_flask/no_cloud 全过；`check.sh` **EXIT=0**（product/native **1091 passed**、kb_core/legacy **102 passed**） | [static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-1/static-checks.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-1/check-full.txt>) |
| 生产只读 | 前后 `production-before/after.json` **IDENTICAL**；七表 count 22/22/22/22/0/52/5；四服务 active、版本 1.6.6、`/api/about` commit `b3bf7de`、`/healthz` ok；生产未部署本轮代码 | [production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-1/production/production-compare.txt>) |

## 说明

- 运行快照口径：`route_plan` 是确认时冻结的计划；运行开始读取目录时，对计划中带 `revision` 的包按旧发布读取，并在快照里记录 `revision`、`digest`、`revision_matched`、`catalog_snapshot` 与 `route_catalog_snapshot`。目录中每包记录新增稳定 `digest`，便于确认同一内容。
- 空 `route_plan` 被当作明确结果尊重；只有**没有 route_plan** 的旧调用才走原来的触发词/显式单技能选择。
- T3-1 只保证多包正文注入与版本冻结；注入顺序、预算、XML 数据边界由 T3-2 实现，角色子集与门禁由 T3-3 实现。

## 残余（不属于 T3-1）

- T3-2 注入顺序/预算/安全边界；T3-3 任务包→角色子集；T3-4 插件工具；T3-5 审校清单与领域包检索；T3-6 缺工具提示；T4 实测与回归。
- S-483 仍在；真实测试会话 `f1bb43e9…`、`ed26f76c…` 仍待确认。
- 生产切换按计划留到 T6-3；本轮生产只读，不重启、不改版本。
