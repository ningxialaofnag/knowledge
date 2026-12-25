# T3-3 验收卡

**PASS。** 任务包已能决定角色子集：write 继续走原 A1–A8 主图；revise / review / polish 各走独立任务路径，A5/A6 盲审与 A8 终审均保留，审校只出《审校意见》且不改稿，修改/润色保留原稿、新稿与对照，审校后必须经确认才进入修订。

## 实现

- [writing.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing.py>)：新增任务类型/角色子集常量、任务图构造与独立校验；`_graph_for_run` 按已确认任务选图；`prepare_case` 记录 `task_type/task_package/task_roles/original_draft`；`gate_review_case` 对 review 只校验意见可解析、有定位/问题/建议，不因高风险问题而判审校失败；`gate_final_case` 对非 write 跳过 200 字与文种章节硬拦，并增加任务确定性门禁（润色数字/章节不变、修订结果已应用、审校问题定位完整）；`collect_revision` 对非 write 使用 40% 长度底线、不套 write 章节清单，润色额外校验章节未变；新增 `capture_task_draft`、`pack_task_case` 及任务交付（审校意见/修改稿+对照/润色稿+对照）。
- [writing_prep.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_prep.py>)：A1 后按已选任务包分支写前角色；write 跑 A2+A3，revise 只跑 A2，review/polish 跳过 A2/A3；任务确认卡改为任务动词；审校/润色不再强制“不够最少轮数”的二次确认；确认时按 route_plan 冻结任务类型；保存 `task_context` 供“审校→确认→修订→复签”，A1 对非 write 只做轻量确认并拒绝把请求本身当原稿。
- [writing_route.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_route.py>)、[skills.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skills.py>)：路由计划与冻结快照携带任务包的 `task/roles/deliverable`。
- [writing_pipeline.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_pipeline.py>)：流水线记录任务并跳过不属于该任务的阶段；write/fast 的原有角色进度不变。
- [writing_operations.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/api/application/writing_operations.py>)、[operation_docs.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/api/application/operation_docs.py>)：注册 `product.writing.task.capture`、`task.pack`、`task.pack.fail`，并给任务门禁传入 task/allow_revise。
- [test_writing_tasks.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_writing_tasks.py>)：9 个任务路径用例；[task_demo.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/task_demo.py>) 在临时目录复现四类任务与交付物。
- **未改** write 的 A1–A8 节点/角色/提示词/两轮上限/打包；未改确认卡 DOM/UI；未新增角色、表、服务或端口。

## 角色与路径

| 任务 | 角色子集 | 独立路径 |
|---|---|---|
| write | A1–A8 | 原主图不变，独立校验仍通过 |
| revise | A1、A2、A4、A5、A6、A7、A8 | A4 修改 → A5/A6 并发盲审 → A7 修订 → A8 复签 |
| review | A1、A5、A6、A8 | A5/A6 并发盲审 → A8 签意见完整性；无 A4/A7 |
| polish | A1、A7、A8 | A7 只改表达 → A8 复签；无 A4/A5/A6 |

A5/A6 继续从主图角色节点经 `product.writing.review.parallel` 并发执行，两路输入互不读取对方结论；A8 始终在场且任务路径不自动回环改稿。

## 验收项

| 验收项 | 结果 | 证据 |
|---|---|---|
| 四类任务行为 | write 主图前后 JSON 逐字一致；revise 生成修改稿/对照/原稿；review 只生成 `review_md`，无 `docx`；polish 拦截数字/事实变化并能让合法润色通过 | [task-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/task-demo.json>)、[test-t3-3.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/test-t3-3.txt>) |
| A5/A6 盲审 | review/revise 任务图的并发双审输入互相不含对方结论；`gate_review_case` 对 review 的高风险问题不判失败，只校验意见定位/问题/建议；write 原规则未改 | [test-t3-3.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/test-t3-3.txt>)、[task-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/task-demo.json>) |
| A8 终审与两轮上限 | write 的 A8 终审、两轮条件与 `can_revise` 未改；任务图 `allow_revise=false`，不回环；review A8 签意见完整性；revise/polish 必须 A8 通过才打包 | [test-t3-3.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/test-t3-3.txt>)、[test-p3-chain.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/test-p3-chain.txt>) |
| 审校不自动改稿 | review 图没有 draft/revise 节点；打包只登记 `review_md`，说明“不改动原稿、不作为定稿”；case 的 draft 仍是原稿 | [test-t3-3.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/test-t3-3.txt>)、[task-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/task-demo.json>) |
| 审校→确认→修订→复签 | review 完成写回 `task_context`；写后换到 revise 必须 `decide_switch(..., keep)` 确认，保留原稿、审校问题与旧版 route，再生成下一版确认卡；直接进入修订不自动发生 | [test-t3-3.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/test-t3-3.txt>) |
| 交付物类型 | review：`review_md`；revise：`revised_docx/diff_md/original_md/task_history_md`；polish：`polished_docx/diff_md/original_md/task_history_md`；未通过：`task_notice_md/draft_md` 且明确不是最终交付 | [test-t3-3.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/test-t3-3.txt>)、[task-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/task-demo.json>) |
| 写前角色子集 | review 只调用 interview，不调用 plan/evidence；确认卡显示“确认并开始审校”；pipeline 把不适用阶段标为 skipped | [test-t3-3.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/test-t3-3.txt>) |
| 定向/链/全量 | T3-3 定向 **9 passed**；T3-3 与写作/P2/P3 链 **189 passed**；`check.sh` **EXIT=0**（product/native **1106 passed**、kb_core/legacy **102 passed**） | [test-t3-3.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/test-t3-3.txt>)、[test-p3-chain.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/test-p3-chain.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/check-full.txt>) |
| 静态与边界 | compileall、ruff（与 check.sh 同范围）、no_flask、no_cloud 全过；改动文件语法通过 | [static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/static-checks.txt>) |
| 生产只读 | 前后快照 **IDENTICAL**；七表计数 22/22/22/22/0/52/5，许可非空 8，max audit 52；四服务 active、版本 1.6.6、`/api/about` commit `c58c124`、`/healthz` ok；本轮未部署/未重启/未改生产数据 | [production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-3/production/production-compare.txt>) |

## 口径说明

- **write 不回归**：write 仍通过原 `build_writing_graph`、`validate_writing_skeleton`、`build_fast_writing_graph`、`validate_writing_fast_skeleton`；任务图只在任务类型非 write 时生成，主图 JSON 在构造任务图前后逐字一致。
- **A5/A6**：任务图不复制 A5/A6 节点，而是通过 `product.writing.review.parallel` 复用主图里已配置的 A5/A6 角色；这样任务路径与主图的审稿模型/提示词只有一份来源。
- **任务类型来源**：确认后的 `route_plan` 任务包 `task` 字段为准，旧计划无该字段时退回 `prep.task_type`；确认时冻结，运行中不换包。
- **润色确定性门禁**：只比较数字集合与章节标题，模型仍由 A8 终审；数字集合不同即不通过，避免“润色改事实”。
- **审校意见**：只出 Markdown 意见，不生成 Word；A8 的结论栏明确写“审校意见完整性”，不写成“原稿通过”。

## 残余（不属于 T3-3）

- T3-4 插件工具挂写作角色；T3-5 审校清单与领域包检索；T3-6 缺工具提示与阶段闭环；T4 实测与整座中枢回归。
- T3-3 只在任务路径与操作层验证；真实模型质量、长稿、缺工具/缺包的真实交互留 T4。
- S-483 仍在；真实测试会话 `f1bb43e9…`、`ed26f76c…` 仍待确认。
- 生产切换按计划留到 T6-3；本轮生产只读，不重启、不改版本。
