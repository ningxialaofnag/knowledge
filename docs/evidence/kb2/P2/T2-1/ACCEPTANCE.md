# T2-1 验收卡

- 任务：P2 / T2-1 `need_brief` 固化
- 验收时间：2026-12-24 19:57 CST
- 实现提交：`945dd9c`（代码/测试/ISSUES；部署时 `378f6a6`）
- 实现闭环：☑ 开工卡　☑ A1 协议　☑ 状态固化　☑ 旧 brief 兼容　☑ 刷新恢复　☑ 测试　☑ 已提交并部署
- 验收闭环：☑ 逐项 PASS　☑ HANDOFF 已更新　☑ 看板/Timeline 已更新

## 结论

**PASS。** `writing_prep` 已固定 `need_brief`（genre/domains/task/audience/format/constraints）与 `task_type`（write/revise/review/polish）；A1 新提示词在生产迁移并真实产出两字段；旧 brief 字段、旧会话流程和已有 27 条状态不改；刷新可从 `history.prep` 恢复。T2-2 可以开始。

## 逐项结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| A1 提示词输出 | PASS：`writing_interview.md` 固定输出 `task_type` 与 `need_brief`，说明字段边界/已知 id/不得编造；提示词版本升 `20261224-2`，保留旧默认指纹 `a28214b0…` 供生产迁移 | `test-need-brief.txt`；`prompt-migration.txt`；`api/workflow-prep-after.json` |
| A1 真实输出 | PASS：生产真实访谈会话 `4351c6c0…` 首轮 13.7 秒、可见 365 字；`writing_prep` 事件带 `task_type=write` 和完整 `need_brief`；第二轮 20.1 秒、停在 `awaiting_confirm` | `real/real-a1.json`、`real/interview-turn1.sse`、`real/interview-turn2.sse` |
| 新字段归一 | PASS：genre/domains/task/audience/format/constraints 归一；已知档案/文体包与领域别名映射；非法 id/非对象字段/坏 confidence 不崩、不原样落库 | `test_need_brief.py` 5 passed；`test-need-brief.txt` |
| task_type 四类 | PASS：`write/revise/review/polish` 归一；A1 最终值覆盖入口初值；`task_type` 与 `need_brief.task` 一致并落 `writing_prep` | `test_need_brief.py::test_a1_task_type_overrides_entry_seed_and_bad_values_do_not_crash`、`test_four_task_types_are_canonicalized` |
| 旧 brief 兼容 | PASS：`_normalize_brief` 原字段与语义不变（task/doc_type/audience/must_include/must_avoid/open_questions 等）；A1 只回旧 brief 时 `need_brief` 由旧 brief+档案补出，制稿仍读旧 `brief` | `test_old_brief_and_old_session_flow_without_new_fields`；`test-need-brief.txt` |
| 旧会话不迁移 | PASS：生产既有 27 条 `writing_prep` 的 `with_need_brief=0/with_task_type=0`，行哈希前后不变；新会话真实运行后才新增 1 条 | `production/production-after.json`、`production-after-real.json`、`production-compare.txt` |
| 刷新恢复 | PASS：会话刷新后 `history.prep` 返回 `need_brief` 与 `task_type`；新服务实例只读持久化 meta 也能恢复并确认；公开会话不暴露整份 `writing_prep` | `test_a1_need_brief_is_persisted_and_restored_after_refresh`；`test_webchat.py::test_history_restores_need_brief_and_task_type_for_refresh` |
| 非法/缺字段不崩 | PASS：genre 坏 id、domain 对象、audience 列表、format 对象、constraints 对象、未知 task 均回退，状态仍为合法结构 | `test_a1_task_type_overrides_entry_seed_and_bad_values_do_not_crash` |
| 领域展示名 | PASS：A1 只回 `["ehs-expert"]` 时归一为“安全环保”；第二轮真实会话已复验（S-484 已修） | `real/real-a1.json`；`docs/ISSUES.md` S-484 |
| 测试与静态 | PASS：定向 **18 passed**；相关 6 文件 **106 passed**；`check.sh` **exit 0**（product/native **1020 passed**、kb_core+legacy **102 passed**）；ruff/compileall/node/no_flask/no_cloud/diff-check 通过 | `test-need-brief.txt`、`test-related.txt`、`check-full.txt`、`test-kbcore-legacy.txt`、`static-checks.txt` |
| 生产只读 | PASS：七张技能表计数/行哈希与 P1/T1-10 基线完全一致（22/22/22/22/0/52/5，许可非空 8，max audit 52）；A1 提示词迁移只改旧默认提示词，方案/证据提示词正文不变 | `production-compare.txt`、`production-after-real.json`、`prompt-migration.txt` |
| 运行态 | PASS：四服务 active；`/healthz` ok；`/api/version` 1.6.6；运行加载 T2-1 代码 | `runtime-check.txt` |

## 实现摘要

- [writing_prep.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_prep.py>)：新增 `TASK_TYPE_LABELS`、`_normalize_brief` 配套的 `_normalize_need_brief`/`_normalize_genre`/`_normalize_domains` 等；新会话由 spec+档案播种，旧会话按旧 brief+档案补齐；A1 输出覆盖；`view` 返回 `need_brief/task_type`。
- [writing_interview.md](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/builtin/prompts/writing_interview.md>)：状态块固定 `task_type` 与 `need_brief`；说明已知文体包/领域包、约束边界和不确定不编造。提示词指纹更新，旧指纹保留迁移。
- [webchat.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/webchat.py>)：确认交接的 `prep_payload` 增传 `need_brief`/`task_type`；旧 `brief/plan/evidence/profile_id/skill` 不变。
- 测试：[test_need_brief.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_need_brief.py>)、[test_webchat.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_webchat.py>)、[test_writing_prompt_contract.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_writing_prompt_contract.py>)。

## 残余 / 后续

- 真实测试会话 `4351c6c0-e2f9-49ac-ba3e-d0dafd84bdc5` 停在 `awaiting_confirm`，未确认写作；用户可继续或忽略。它是生产新增的 1 条 `writing_prep` 记录。
- A1 模型仍可能在访谈中把章节骨架/待确认提示同时写进 `constraints`；T2-1 只固化字段，不改模型行为或旧 brief。确认前以 `brief.open_questions` 为准。
- 路由候选、模型选择、组合、确认卡、`route_plan`、手动多选分别留 T2-2～T2-6；T2-1 不生成 `route_plan`。
- 存量 S-474、S-483 不属本任务，保留。

## 证据

- 开工卡：[OPENING-CARD.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/OPENING-CARD.md>)、[commands.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/commands.txt>)
- 测试/静态：[test-need-brief.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/test-need-brief.txt>)、[test-related.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/test-related.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/check-full.txt>)、[test-kbcore-legacy.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/test-kbcore-legacy.txt>)、[static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/static-checks.txt>)
- 真实访谈：[real-a1.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/real/real-a1.json>)、[turn1.sse](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/real/interview-turn1.sse>)、[turn2.sse](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/real/interview-turn2.sse>)
- 生产只读：[production-after.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/production/production-after.json>)、[production-after-real.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/production/production-after-real.json>)、[production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/production/production-compare.txt>)、[prompt-migration.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/production/prompt-migration.txt>)
- 运行态/接口：[runtime-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/runtime-check.txt>)、[workflow-prep-after.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/api/workflow-prep-after.json>)
