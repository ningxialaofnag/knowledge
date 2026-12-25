# W-06 / S-534 证据说明：访谈/方案模型失败回滚本轮，不增有效轮次、不丢回答、可同轮重试

范围：仅 W-06 / S-534。未做 W-07 或其他审计项；未改服务/NAS/配置/版本/发布；主代理已复核（全量 1237+103 通过）。前置 W-04 的 `ProductConversationStore.update_meta` 单写者/`run_id` 语义与 W-05 的损坏 `meta_json` 告警/原文保留/拒写保护语义均未改动。本步改动前 HEAD `2cba9672`，工作区干净。

## 1. 先红后绿结果

- `test-red.txt`：修复前运行新增 W-06 回归（7 个用例实例）
  - **6 failed, 1 passed**（exit 1）
  - 失败形态：访谈/方案模型异常后 `answer_rounds` 已增加（`2 == 1`、`3 == 2`）；失败态没有任何 prep 可重试回答记录（仅 transcript 有 user 行）；首条请求失败重试后轮次被错误加 1。通过的 1 个是正常成功 + 旧会话兼容 guard。
- `targeted-green.txt`：修复后定向运行（7 个文件，含 9 个 W-06 用例实例；复核补修后）
  - **99 passed, 10 warnings**（exit 0；首轮 7 个 W-06 用例实例时为 97 passed）
- `writing-regression.txt`：写作核心契约回归（writing、quality、review、prompt_contract、multi_skill、readiness、route）
  - **80 passed, 14 warnings**（exit 0）
- `ruff.txt`：`ruff check src/langbot/pkg/product/writing_prep.py tests/product/test_writing_prep_rollback.py`
  - **All checks passed!**（exit 0）
- `full-check.txt`：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`
  - **1237 passed, 15 warnings + 103 passed, 7 warnings**（exit 0；W-05 后基线 1228+103，新增 9 个 W-06 用例实例；首轮为 1235+103，复跑两次一致，最终以复核补修后为准）。

## 2. 改动文件

源码：

- `kb-next/src/langbot/pkg/product/writing_prep.py`（`run_message`，约 1599-1993）
  - 有效轮次 `answer_rounds` 从“调模型前预增并持久化”改为“访谈/方案/证据整轮成功后才提交”；
  - 调模型前只持久化可重试失败前状态（`rollback`）；失败时落盘回滚并重新抛出原始异常；
  - 方案/证据阶段失败不再提交 `planning` 状态与轮次；
  - 新增 prep 状态内的前进兼容字段 `pending_turn`（仅失败/进行中的轮次存在，成功后移除）。
  - 未改任何 API、函数签名、SSE 事件类型/字段、状态名（`interviewing` / `planning` / `awaiting_confirm`）、文件路径或数据库 schema。

测试：

- 新增 `kb-next/tests/product/test_writing_prep_rollback.py`（真实 `ProductConversationStore` + SQLite；失败后释放引擎并新建 store/service 以模拟进程重启/重读会话）。

证据：

- `docs/evidence/audit-fix-S511-S560/W-06/OPENING-CARD.md`
- `docs/evidence/audit-fix-S511-S560/W-06/test-red.txt`
- `docs/evidence/audit-fix-S511-S560/W-06/targeted-green.txt`
- `docs/evidence/audit-fix-S511-S560/W-06/writing-regression.txt`
- `docs/evidence/audit-fix-S511-S560/W-06/ruff.txt`
- `docs/evidence/audit-fix-S511-S560/W-06/full-check.txt`
- `docs/evidence/audit-fix-S511-S560/W-06/README.md`

## 3. 核心设计

### 3.1 成功才提交（commit-on-success）

`run_message` 现在在一开始计算两个状态：

- `rollback`：失败前状态，`answer_rounds` 保持进入本轮前的值，`status='interviewing'`、`ready=False`（旧路由 `route_plan/skills/route_version` 清空以匹配“用户改需求后旧路由过期”的既有语义），并附本轮 `pending_turn`；
- `work`：深拷贝 `rollback` 的工作副本，`answer_rounds = 原值 + (本轮是否为续答 ? 1 : 0)`，用于访谈提示与成功路径（因此成功后的轮次、`min_rounds`/`max_rounds` 判定与原逻辑完全一致）。

模型调用顺序与提交点：

1. 追加用户 transcript（同一失败轮重试且文本相同时不重复追加）；
2. 调模型前先 `_persist(rollback)`（进程中断/重启后数据库仍是轮次未增、回答可重试的状态）；
3. `_interview_turn` 成功 → 从 `work` 的结果中移除 `pending_turn`；
   - 访谈未就绪：提交 `state`（`answer_rounds` 生效、`brief/dialogue` 更新、`status='interviewing'`），追加 assistant 问题并持久化；
   - 访谈就绪：仅在内存中进入 `planning` 并继续 `route_plan` / `_plan_and_evidence`，**不提前持久化 `planning` 或轮次**；
4. `_plan_and_evidence` 成功 → 写入 `plan/evidence/plan_text`、`status='awaiting_confirm'` 后持久化（此时轮次才提交一次）；
5. 任意访谈/方案/证据异常 → `_persist(rollback)` 后原样 `raise`，错误仍显式返回调用方（webchat 现有 error/run_end 事件链不变）；回滚写失败只记录日志，不掩盖原始模型错误。

### 3.2 失败后本轮回答保存位置与恢复路径

- 位置：`product_conversations.meta_json.writing_prep.pending_turn`：
  - `text`：本轮用户回答（原样保留）；
  - `attachments`：本轮附件引用（重试未重新上传时沿用；文本相同但附件变化时更新为最新附件并重新记录 transcript，失败回滚后保留的仍是这份最新附件）；
  - `round_increment`：本轮成功后是否应递增 `answer_rounds`（续答为 `true`；首条请求为 `false`，保证失败重试不改变“首条消息 `answer_rounds` 保持 0”的既有语义）；
  - `created_at`、`transcript_appended`：用于重试幂等（避免重复写用户 transcript）；
- 同时用户原话已在 transcript 中保留一次；`brief/dialogue` 在失败轮不写入未成功的访谈结果（`dialogue` 仍保留失败前的已完成问答）；
- 恢复路径（不依赖内存 catch）：进程重启或重读会话后，`state.status='interviewing'` 为 active，`run_message` 读取 `pending_turn`：
  - 同一回答重试：文本相同且（本次无新附件沿用 pending，或附件与 pending 语义一致）才算 `same_pending`；复用 `round_increment` 与 pending 附件，不重复写 transcript；`_interview_turn` 中“本轮用户输入”为同一回答，成功后 `brief/dialogue` 只包含该回答一次，`answer_rounds` 只提交一次；
  - 用户改发不同回答或文本相同但附件变化：视为同一未提交轮次的新回答，替换 `pending_turn.text/attachments`、追加新的 user transcript 并重置 `transcript_appended`，仍不额外消耗轮次；附件语义指纹优先取 `artifact_id`/`id`，其次 `sha256+name`、`path/url/name`，忽略 `material_added` 等瞬态字段；
  - 正常成功后 `pending_turn` 被移除；没有 `pending_turn` 的旧会话按原路径工作（已加回归断言）。

### 3.3 接近 max_rounds 的行为

- 失败时落盘的 `rollback.answer_rounds` 是进入本轮前的值，`ready=False`，不会触发 `answer_rounds >= max_rounds` 的强制收尾，也不会尝试 `_plan_and_evidence`；
- 成功时 `work.answer_rounds` 才达到门槛：访谈未 ready 时仍按原规则强制收尾并进入方案/证据，方案/证据成功后才 `awaiting_confirm`；
- 测试覆盖 `answer_rounds=max_rounds-1` 时访谈失败与方案失败两条路径，均只在重试成功后进入 `awaiting_confirm`，最终 `answer_rounds == max_rounds`。

## 4. 测试覆盖（`test_writing_prep_rollback.py`）

- A `test_interview_failure_rolls_back_round_persists_answer_and_retry_commits_once`：访谈超时 → 轮次不变、状态 interviewing/ready 假、展示轮次不退、prep 内保存答案、transcript user 行一次；重启新 service 重试成功 → 只增 1 轮、brief/dialogue 含答案一次、transcript 不重复、assistant 问题一次。
- B `test_plan_failure_after_interview_rolls_back_round_and_retry_commits_once[plan|evidence]`：访谈成功但方案或证据超时 → 轮次不变、无 plan 提交、状态 interviewing/可继续、答案保留；重启重试 → 轮次只加 1、plan/evidence/plan_text 只提交一次、awaiting_confirm、transcript user/plan_text 各一次。
- C `test_near_max_interview_failure_does_not_force_close_before_success`：`answer_rounds=max_rounds-1` 访谈失败不强制 ready；重启重试成功（模型 ready=false）才按原规则强制收尾并确认，最终轮次等于 max。
- C `test_near_max_plan_failure_waits_for_success_before_force_close`：达到门槛触发强制收尾后方案失败，状态仍回到 interviewing、轮次未增、未 ready；重试成功才 awaiting_confirm。
- A/首条请求 `test_initial_request_failure_retry_keeps_normal_round_semantics`：无旧状态时首条消息失败也会持久化可重试状态；重启重试成功后 `answer_rounds` 仍为 0（与正常首条成功一致），transcript/dialogue 不重复。
- A/附件 `test_same_text_new_attachments_replaces_pending_and_survives_failure`：失败带附件 A → 同文本换附件 B 再失败 → pending 更新为 B、user transcript 依次保留 A 与 B（各一次）→ 重启后无附件重试自动复用 B、不再追加 transcript、成功只提交一次（`answer_rounds` 1→2，`pending_turn` 清除）。
- A/附件 `test_same_text_retry_without_new_attachments_reuses_pending_and_no_duplicate_transcript`：失败带 A → 语义相同的附件重试再失败（多带瞬态字段仍算同一轮、不重复 transcript）→ 重启后无附件重试复用 A、transcript 仅一行带 A、成功只提交一次。
- D `test_successful_turn_commits_without_pending_and_legacy_session_still_works`：无 `pending_turn` 的旧会话正常成功、成功不留 pending、后续每轮正常 +1、plan/evidence 正常提交。
- 既有回归 `test_writing_prep.py`、`test_writing_prep_route.py`、`test_need_brief.py`、`test_writing_tasks.py`、`test_writing_meta_coordination.py`、`test_webchat.py` 与写作核心回归全部通过（见 `targeted-green.txt` / `writing-regression.txt`）。

## 5. 风险与未决

- 未做 W-07 及任何其他审计项；S-535（请求省略 `skills` 清空手工多选）按原样保留，未顺手改。
- 前端“方案失败后 loading/按钮恢复/错误可见”属于 W-38 / S-548，本步只保证后端状态与错误返回正确（失败后 `status='interviewing'`、`ready=False`、`pending_turn` 可重试）。
- 未新增表/列/服务/端口；`pending_turn` 仅存于现有 `meta_json.writing_prep`，旧会话缺该字段时走原路径，成功后在下次提交时自然写入/不写该字段，无强制迁移。
- 重试入口仍复用现有消息入口（当前仓库无独立 retry API/按钮，W-38 后续实现）；同一失败轮以“文本相同 + 附件语义一致（或本次未带附件沿用 pending）”命中 transcript 去重与 `round_increment` 复用；文本相同但附件变化会更新 `pending_turn.attachments` 并追加一条带新附件的 user transcript（此前附件的 transcript 保留），再次失败后重启无附件重试仍恢复最新附件；若用户改发新文本则按同一未提交轮次替换 `pending_turn`。
- 复核补修说明：首轮仅在 `same_pending` 比较文本，导致同文本换附件重试失败后 pending 仍为旧附件、新附件未进 transcript；已按上述语义修正并新增 2 个回归（9 个 W-06 用例实例），未改动其余已通过行为。
