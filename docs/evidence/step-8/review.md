# 第 8 步独立复核记录

复核人：`step8-verifier`（只读，独立于实现者）
复核基准：开发手册 v1.2 第 8 章、施工计划第 8 步、HANDOFF 第 7 步边界。
最终 verdict：**pass（无阻塞 findings）**。

## 首轮复核（19:34:58 工作树）

**verdict: needs_revision**。首轮 F-1–F-10：

| id | 级别 | 问题 | 处理 |
|---|---|---|---|
| F-1 | high | 路由 Workflow 写作分支只传 text；子流程 prepare 无 model_uuid/conversation_id，case/产物不绑会话且自检模型补检跳过。 | 见 S-232：call 透传 conversation_id；prepare 用 `trigger.payload.conversation_id or trigger.chat_id` 并回退默认/存储图模型；新增 `tools/smoke_writing_route.py` 真跑路由写作分支。 |
| F-2 | high | review/final 对合法 JSON 但缺 `issues`/`items` 或类型错 fail-open。 | 见 S-233：严格校验 `issues`/`items` 数组、项对象、终审逐项 name/verdict、总 verdict；缺字段记 `parse_error` 并 blocking fail；补负例测试。 |
| F-3 | high | `pack.pass` 把运行记录写入旧知识数据根 `KB_DATA_ROOT/writing_v2/runs`。 | 见 S-234：`pack()` 增加 `run_root`，产品写 `LANGBOT_DATA_ROOT/writing/runs`；清理 dev KB 根本轮 6 个测试记录；V5 断言旧 KB 根无新增文件。 |
| F-4 | medium | `pack_fail` 固定声称「终审未通过」，失败阶段不真实。 | 见 S-235：按 case.finals/reviews/gates 判起草<200/初审详审/终审/流程，摘要、未通过说明/未通过稿头同步；补 stage 单测。 |
| F-5 | medium | 起草门禁 warns 丢失，修订后旧 gate_failed/missing_sections 残留。 | 见 S-236：持久化 `gate_warns` 并进待确认清单；修订清旧门禁状态；第二轮 `gate_draft2` 重算；补 warns 清理测试。 |
| F-6 | medium | 第二轮初审仍用第一轮 `gate_draft` 摘要。 | 见 S-237：新增 `gate_draft2`，第二轮初审改用它和 selfcheck2 正文。 |
| F-7 | medium | 交付缺历史版本/修订留痕。 | 见 S-238：case 保存每轮正文，`pack.pass` 生成 `修订历史.md` 并作为第 5 个文件随 reply 发出。 |
| F-8 | medium | 运行/Agent 超时未接 `product.workspace.*` 设置。 | 见 S-239：默认值/上限/范围已实现，暂以 env + 角色 API 生效；在 HANDOFF/证据 README 登记第 12B/17B 前偏差。 |
| F-9 | medium | 默认写作 Workflow 复用只校验 marker/语法，删 selfcheck/门禁改边仍可复用。 | 见 S-240：固定节点/边/角色/operation 校验，ensure/运行/角色更新前 fail-closed；补删 selfcheck 负例。 |
| F-10 | low | review.md 缺失、证据早于修复、缺路由写作/超时/取消测试。 | 见 S-241：补路由写作冒烟、CancelledError/run_seconds 测试；刷新 V5/check/step7 证据；本文件落盘。 |

## 第二轮复核与 F-11

第二轮在修复后工作树上复核，提出 F-9 残余 **F-11**：固定骨架仍未冻结 operation params、condition rules、agent input 与 allowed_tools，改 `gate_final2.params.round=1` 或 `draft.agent.allowed_tools=['doc_write']` 仍能通过。

处理见 S-242：在固定节点/边/角色/operation 校验之外，归一化后与 `build_writing_graph()` 对比，只放行角色 instructions/runner prompt/model/只读 allowed_tools/timeout；同时校验工具 ⊆ ROLE_ALLOWED_TOOLS、平台/写操作工具为空、内置 Runner、timeout 范围。复核人实测两种改法均被 `ProductWritingError` 拒绝，合法角色改动通过。

## 最终复核结论

**verdict: pass，无阻塞 findings。** 复核人确认：

- F-1–F-11 全部关闭；
- `tests/product/test_writing.py` 独立复跑 **12 passed**；
- `./scripts/check.sh` exit 0：**616 passed + 53 passed**，ruff All checks passed；
- V5 pass：5 次真实调用、1 轮、delivered、5 交付物；V5 fail：10 次、2 轮、not_passed；V5 route：10 次、2 轮、case/产物绑同一产品会话（当前输出「终审未通过（第 2 轮）」与实际阶段一致）；
- 三份 V5 均 `kb_data_root_new_files=[]`，旧 dev KB 根已无 writing 运行记录；
- 第 7 步回归 **29/29** 全真；
- 证据均对应当前工作树，无测试替身冒充真实模型链路。
