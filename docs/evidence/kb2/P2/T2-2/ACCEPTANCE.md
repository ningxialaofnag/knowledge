# T2-2 验收卡

- 任务：P2 / T2-2 路由服务
- 验收时间：2026-12-24 20:07 CST
- 实现提交：`c7fef45`（代码/测试/ISSUES；部署时 `c2a5431`）
- 实现闭环：☑ 开工卡　☑ 候选　☑ 规则/快路径　☑ 受限模型　☑ 重试/回退　☑ 记录　☑ 测试　☑ 已提交并部署
- 验收闭环：☑ 逐项 PASS　☑ HANDOFF 已更新　☑ 看板/Timeline 已更新

## 结论

**PASS。** 路由服务已能从当前技能目录+kbx 覆盖形成候选，按 `need_brief` 做规则/触发词快路径；必要时只在候选内调用现有模型栈输出严格 JSON；超时、坏 JSON、未知 id 最多重试 1 次后按规则回退；模型、耗时、原因、失败与目录快照都有记录。未新增写作角色，未改旧写作流程。T2-3 可以开始。

## 逐项结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| 当前技能目录+kbx | PASS：`ProductSkillService` 目录 + `SkillNamingService.load()` 读 `kbx_skill_meta/install/alias` 后路由；真实 22 条目录探针 4 个样例全部命中；`_skill_record` 现暴露 `primary` | `test_rule_and_kbx_cover_are_read_via_naming_then_catalog`；`real-catalog-route.json`；`real_catalog_probe.py` |
| 规则/触发词/快路径 | PASS：id/名称/别名/触发词/任务/领域打分；候选唯一且分够高或领先 ≥3 直接快路径；真实目录通知/安全环保通知/论文/修改均 `source=rule,path=fast_rule,model=not_called` | `test_rule_fast_path_selects_known_writing_and_task_without_model`；`test_rule_fast_path_selects_requested_domain_without_model`；`real-catalog-route.json` |
| 非任务包排除 | PASS：`kind=task` 且 `primary=false` 的 `grilling`/`jiancha` 不进入任务候选；S-485 已修 | `test_non_primary_task_helpers_are_not_task_candidates`；`docs/ISSUES.md` S-485 |
| 模型成功 | PASS：候选歧义时注入模型返回严格 JSON，选中 `beta`/`task-b`；模型调用只发候选 id；默认模型路径用现有 `capabilities.llm_model/invoke_llm`，记录模型 uuid/name | `test_model_success_selects_only_from_candidates_and_records_timing`；`test_default_model_call_resolves_default_model_and_records_name` |
| 超时 | PASS：模型超时每次 0.02s，2 次尝试后 `source=fallback,path=fallback`，规则回退 `alpha`/`task-a`；`model.status=timeout`、attempts=2、失败 2 条 | `test_model_timeout_retries_once_then_falls_back_to_rule` |
| 坏 JSON | PASS：模型两次返回解释文字，重试 1 次后回退；`model.status=bad_json`，不落任何模型 id | `test_bad_json_retries_once_then_falls_back_without_inventing_ids` |
| 未知 id | PASS：第一次未知 id 被拒、第二次改正成功；两次未知 id 则回退且 `ghost` 不出现在结果；状态 `unknown_id`、attempts=2 | `test_unknown_id_is_rejected_then_second_attempt_can_succeed`；`test_unknown_id_twice_falls_back_and_never_emits_fabricated_id` |
| 无编造 id | PASS：模型选择、回退与真实目录结果的所有 id 都在当次候选集内；结果带 `catalog_snapshot` 与 `catalog_size` | `test_writing_route.py` 全部断言；`real-catalog-route.json` |
| 模型/耗时/原因 | PASS：结果含 `model{uuid,name,elapsed_ms,attempts,status,reason,failures}`、`route_ms`、逐项 `reason/confidence/source`、`fallback_reason` | `test-writing-route.txt`；示例 JSON 在 `real-catalog-route.json` |
| 不新增第九角色 | PASS：路由直接复用 `capabilities.invoke_llm`/工作区默认模型，不创建 Agent；不注入写作角色；webchat 只装配服务 | [writing_route.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_route.py>) |
| 旧流程不回归 | PASS：webchat 仅新增 `self.route` 与 `ap.product_writing_route`；A1/确认/写作主链路未改；webchat 34 passed、T2-1 相关仍过 | `test-related.txt`；`test_webchat.py` |
| 测试与静态 | PASS：路由定向 **10 passed**；相关 7 文件 **84 passed**；`check.sh` **exit 0**（product/native **1030 passed**、kb_core+legacy **102 passed**）；ruff/compileall/node/no_flask/no_cloud/diff-check 通过 | `test-writing-route.txt`、`test-related.txt`、`check-full.txt`、`test-kbcore-legacy.txt`、`static-checks.txt` |
| 生产只读 | PASS：T2-1 after-real → T2-2 部署后，七张技能表计数/行哈希、28 条 writing_prep 与 A1/方案/证据提示词全部一致；无新增数据 | `production/production-compare.txt`、`production-after.json` |
| 运行态 | PASS：四服务 active、`/healthz` ok、`/api/version` 1.6.6；启动日志无路由服务异常 | `runtime-check.txt` |

## 实现摘要

- [writing_route.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_route.py>)：`ProductWritingRouteService.route()`；角色仅 writing/domain/task；候选读目录+kbx；规则快路径；模型严格 JSON；最多 2 次尝试；超时/坏 JSON/未知 id 回退；`model`/`model.failures`/`fallback_reason`/`route_ms`/`catalog_snapshot`。
- [webchat.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/webchat.py>)：装配 `self.route` 与 `ap.product_writing_route`；T2-2 不改 A1 后流程，待 T2-4 接线。
- [skills.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skills.py>)：目录记录补 `primary`，供路由排除非任务包助手。
- 测试：[test_writing_route.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_writing_route.py>)。

## 残余 / 后续

- T2-2 服务已装配但尚未接入 A1 后流程；真正的 `route_plan` 生成/落库/推送/确认卡留 T2-4，组合规则/生效集合/unbound 留 T2-3。
- 模型成功路径以注入模型和 mock 默认模型能力验证；真实生产模型的路由调用将在 T2-4 接线后做端到端验收。
- 领域包只按 A1 `need_brief.domains` 进入，正文触发词不自动加选；多领域/冲突/别名去重留 T2-3。
- 存量 S-474、S-483 不属本任务，保留。

## 证据

- 开工卡/命令：[OPENING-CARD.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-2/OPENING-CARD.md>)、[commands.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-2/commands.txt>)
- 测试/静态：[test-writing-route.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-2/test-writing-route.txt>)、[test-related.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-2/test-related.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-2/check-full.txt>)、[test-kbcore-legacy.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-2/test-kbcore-legacy.txt>)、[static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-2/static-checks.txt>)
- 真实目录：[real-catalog-route.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-2/real-catalog-route.json>)、[real_catalog_probe.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-2/real_catalog_probe.py>)
- 生产只读：[production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-2/production/production-compare.txt>)、[production-after.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-2/production/production-after.json>)
- 运行态：[runtime-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-2/runtime-check.txt>)
