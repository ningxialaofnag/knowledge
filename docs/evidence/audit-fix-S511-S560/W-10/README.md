# W-10 / S-514 证据说明：请求幂等键、锁内去重、并发等待重放、失败可重试与冲突隔离

范围：仅 **W-10 / S-514**。未做其他审计项；未提交 git、未推送、未重启服务；未改 NAS/配置/版本/发布；未修改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`。开工 HEAD `9930198c`（W-09/S-513），分支 `sync-055`，开工时工作区干净；完工后工作区仅本步改动（源码 3 个、新增测试 1 个、本证据目录），均未提交。

## 1. 先红后绿

环境：仓库现有 `kb-next/.venv`，统一 `UV_NO_SYNC=1`，未安装新依赖、未真实调用模型（全部替身，不访问网络/模型服务）。

- `test-red.txt`：修复前在 HEAD `9930198c` 的临时 worktree（原源码 + 最终版新测试）运行最终 18 个用例
  - **17 failed, 1 passed, 10 warnings**（exit 1）
  - 失败形态：`run_message`/`stream_events` 不接受 `client_msg_id`；无已处理消息记录/冲突/重放/并发等待；流入口仍先进入 pipeline/访谈。
  - 唯一通过的是 `test_legacy_no_key_keeps_old_duplicate_semantics`：旧客户端不传键时保持既有行为（并发两次仍各跑一轮，A1 两次、answer_rounds 2、transcript 4 条），与审计 S-514 复现一致，也是旧客户端兼容基线。
  - 临时 worktree 已 `git worktree remove`，未改动主线工作区。
- `test-red-initial.txt`：修复前首次运行（当时 13 个用例，新契约用例均因缺 `client_msg_id` 失败）**12 failed, 1 passed, 10 warnings**（exit 1）。红后补了 5 个用例（空会话首条、方案阶段失败、流入口失败重试、状态 completed 后的旧键重放、新写作周期保留记录），并以最终 18 个用例在 HEAD 复跑得到上面的 `test-red.txt`；未放宽任何既有断言。
- `targeted-green.txt`：修复后定向回归（新回归 + prep/prep_body/prep_rollback/prep_route/lease/route/route_compose/route_regression/switch/switch_contract/pipeline/tasks/readiness/multi_skill/meta_coordination/webchat/need_brief）
  - **240 passed, 14 warnings**（exit 0；含 W-10 新增 18 个用例，W-09 的 20 个租约/取消用例全过）
- `writing-regression.txt`：写作核心契约回归（writing、quality、review、prompt_contract、route、route_compose、route_regression、skill_injection、core_writing_packages、writing_tools）
  - **104 passed, 10 warnings**（exit 0）
- `ruff.txt`：`ruff check src/langbot/pkg/product/writing_prep.py src/langbot/pkg/product/webchat.py tests/product/test_writing_request_idempotency.py`
  - **All checks passed!**（exit 0）
- `ui-static.txt`：写作页 HTML 静态自检（`client_msg_id`/`newClientMsgId`/`clientMsgHash` 标记、3 段内联脚本 `node --check`、`clientMsgHash` 同输入稳定且状态变化换键）
  - **UI static checks passed / EXIT=0**；本地无可用服务，未启动/未另起服务，未跑浏览器动态 UI 巡检。
- `full-check.txt`：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`
  - **1297 passed, 15 warnings + 103 passed, 7 warnings**，compileall/ruff/no_flask/no_cloud 全过（**EXIT=0**；W-09 基线 1279+103，新增 18 个用例即 1297+103）
  - 该记录产生于最终源码/测试落盘之后。

## 2. 改动文件

源码：

- `kb-next/src/langbot/pkg/product/writing_prep.py`
  - 常量/工具：`MAX_CLIENT_MSG_ID_LENGTH=128`、`MAX_PROCESSED_MESSAGES=20`、`CLIENT_MSG_CONFLICT_ERROR`；`clean_client_msg_id()`（缺省/空串→空，非字符串/超长报错）；`client_msg_fingerprint()`（sha256：规范化 text + skills 选择（无该字段为 null）+ skill + 附件语义键 `_attachment_keys`）。
  - `__init__` 新增进程内 `_inflight_requests`（`(conversation_uuid, client_msg_id) → asyncio.Future`）及 `client_message_record` / `remember_client_message` / `inflight_future` / `claim_inflight` / `release_inflight`。
  - `run_message(..., client_msg_id='')`：进入会话锁、完成 S-513 对账后，先按 `client_msg_id` 查 `state['processed_messages']`；命中则校验指纹，一致直接 yield 原 `result`（原文本 + 当前 prep 视图）并返回，不一致抛 `ProductWritingPrepError(CLIENT_MSG_CONFLICT_ERROR)`；之后才走 S-513 writing 守卫、S-511/512 写后换包守卫与 W-06 pending 逻辑。
  - 两个成功落库点（访谈未 ready 的继续提问、ready 后到 `awaiting_confirm` 的方案卡）在 `_persist` 前用 `remember_client_message` 写入 `{fingerprint,text,status,answer_rounds,created_at}`；记录与状态同一次 `update_meta` 落库，最多保留 20 个键（超出丢最旧），不暴露在 `view`，旧会话无该字段按空处理、不批量迁移。
  - 失败/异常（A1 异常、方案/证据异常、持久化异常）不写成功记录；W-06 的 `rollback`/`pending_turn`（回答/附件/transcript_appended）语义不变，同键重试会按 W-06 重新走本轮，成功后只提交一次。
  - `confirm`/`adjust_route`/`request_switch`/`finish`/`cancel`/对账逻辑未改；`processed_messages` 随 `dict(state)` 等既有复制自然保留。
- `kb-next/src/langbot/pkg/product/webchat.py`
  - `stream_events(..., client_msg_id='')`：入口规范化键并计算指纹（与 route 同源）。在 `prep_state` 读取、prep_mode 判断后、任何 `begin_prep`/pipeline 写之前先查已处理消息：命中则校验指纹并走重放（只发 session/route/text/writing_prep/run_end completed；不改 state、不写 transcript、不重写 pipeline/run_id）。未命中且同会话同键正在执行时，等待在途 Future 的首个结果（成功重放；失败返回同一失败提示，可同键重试）；不进入 `begin_prep`/访谈，避免第二个请求覆盖首个 run 的 pipeline run_id。
  - 首个请求在 `claim_inflight` 后进入原有 prep 流；成功结束时用已落库记录唤醒等待者；失败/取消/关闭生成器时在 `finally` 释放并唤醒等待者（失败结果不写成功记录）。
  - 重放对任何非 `confirm` 请求都按 `client_msg_id` 生效（即使状态已推进到 `completed` 等非 active 状态，避免旧键重试落到普通聊天分支）；`prep_action=confirm` 不使用该键，确认/写作/取消/租约语义保持 W-09 原样。
  - `/api/chat/stream` 接受可选 `client_msg_id`（缺省/空串旧行为；非字符串/超 128 字符 400）；预检阶段发现同会话同键但文本/技能/附件指纹不一致时返回 HTTP 409 `{ok:false, code:'client_msg_conflict', error:CLIENT_MSG_CONFLICT_ERROR}`；回放/等待在 SSE 生成器内完成。
- `kb-next/src/langbot/templates_user/writing.html`
  - `send()` 构造的 payload 增加 `client_msg_id = newClientMsgId(payload)`；新增 `clientMsgHash()`（双 32 位 FNV 风格 hash + 长度）与 `newClientMsgId()`，键基准 = 当前 `SID` + `PREP.prep_id/status/round` + 文本 + `skills/skill` + 附件稳定标识（`artifact_id/id/sha256/path/name`）。同一会话、同一 prep 状态视图、同内容的发送得到稳定同键（两标签页/双击共享）；状态或内容变化后自然换新键。纯前端内联函数，无新依赖/页面/框架；`confirmPrep` 未改。

测试与证据：

- 新增 `kb-next/tests/product/test_writing_request_idempotency.py`（18 个测试函数，真实 `ProductWebChatService`/`ProductWritingPrepService` + 内存会话库，不调模型）。
- **未修改任何既有测试文件/断言**。
- 本目录：`OPENING-CARD.md`、`test-red.txt`、`test-red-initial.txt`、`targeted-green.txt`、`writing-regression.txt`、`ruff.txt`、`ui-static.txt`、`full-check.txt`、`README.md`。

## 3. 核心契约

### 3.1 字段与作用域

- 字段名：`client_msg_id`（可选字符串，去首尾空白后最长 128 字符；缺省/空串等价于旧客户端）。
- 入口：`POST /api/chat/stream` body 字段；`ProductWebChatService.stream_events(client_msg_id=...)`；`ProductWritingPrepService.run_message(..., client_msg_id=...)`。
- 作用域：会话内（记录存在该会话 `meta.writing_prep.processed_messages`）。不同会话可复用同键、互不干扰、各自执行一次；同会话不同键正常推进。
- 旧客户端不传键：`processed_messages` 不写、不查，行为与既有回归完全一致（包括并发重复仍各跑一轮，这是兼容契约而非回归）。

### 3.2 成功、重放与“原结果”

- 只在整轮成功后记录：访谈未 ready 的可见问题（或兜底文案）或 ready 后 `awaiting_confirm` 的 `plan_text`；记录与最终状态同一次 `update_meta` 写库；从 `completed` 等非 active 状态开始新写作周期时，既有 `processed_messages` 会带入新状态（有界），旧键重试仍能重放。
- 命中成功记录时（无论锁内直查还是 `stream_events` 预查）：校验指纹后只重放原 `text`，`prep` 用当前状态视图（紧随其后的重复请求与首请求视图一致；若之后状态已推进，重放仍返回原结果文本，但 prep 视图是最新状态，不把 UI 倒退）；不调用 A1/A2/A3、不写 transcript、不改 `answer_rounds`、不清 `route_plan/skills`、不把 `awaiting_confirm` 打回 `interviewing`、不 `begin_prep`、不改 pipeline `run_id`。
- 同一次请求的“成功后网络重试”（`pending_turn` 已清、已到确认卡）也命中同一记录，状态与 transcript 字节级不变（测试用深拷贝相等断言）。

### 3.3 并发/在途重复

- `stream_events` 在 pipeline/访谈之前抢占同键在途 Future；重复请求若在该请求执行中到达，等待其结束：成功则按记录重放同一结果；失败则得到明确失败（不重复调 A1），之后可同键重试。
- 若重复请求在 `reconcile_expired` 处被会话锁挡住（首个请求正持有该锁），首个成功后它会在锁释放后读到已落库记录并重放；首个失败时它会按 W-06 作为同轮重试执行（`pending_turn` 复用，不重复追加 user、不重复提交成功轮次）。
- `run_message` 自身在会话锁内做最终权威去重：直接并发两次 `run_message(... client_msg_id=同键)`，第二个在锁释放后看到记录并重放（测试覆盖），不会当成新一轮回答。
- 进程内 Future 只协调同进程请求；跨进程并发仍依赖持久化状态读取与各自的进程内锁，见残余风险。

### 3.4 失败/异常后同键重试

- A1 异常/方案证据异常 → 不写 `processed_messages`，沿用 W-06 `rollback` 与 `pending_turn`（回答 text、附件、`transcript_appended` 均保留；`answer_rounds` 不增）。
- 持久化异常同样不产出可重放的“成功记录”。
- 同键重试会真正再次调用 A1/方案（测试断言调用次数增加），成功后只追加一条 assistant、不重复追加 user、`answer_rounds` 只增一次；之后再同键才进入重放。失败不会被永久缓存成成功，也未丢 pending 回答/附件。

### 3.5 冲突与隔离

- 同会话同键但文本、`skills`/`skill` 选择、附件语义任一不同：`run_message` 抛 `ProductWritingPrepError`、`stream_events` 抛 `ProductChatError`、HTTP 在预检可判定时返回 409 `client_msg_conflict`；错误文案含“同一幂等键已用于不同的消息内容（文本、技能或附件），请使用新的 client_msg_id 重新发送”。拒绝发生在任何 state/transcript/pipeline 改动之前。
- 同键跨会话隔离；不同键正常推进；同会话记录最多 20 条，超出仅丢最旧记录（旧键重试退化为无记录行为，不再冲突）。

### 3.6 兼容性

- 旧会话 state 无 `processed_messages`：`client_message_record` 返回 None，所有旧回归不变；不需要迁移。
- 旧客户端不传 `client_msg_id`：`clean_client_msg_id` 返回空串，不写不查记录，原有 `switch_guard`、writing 守卫、W-06/W-08/W-09 语义不变。
- `view`/`_public_session` 不增加/不暴露 `processed_messages`；state 只新增一个可选键与既有字段完全前进兼容。
- `prep_action=confirm`、`/api/chat/prep/*`、取消、租约对账、finish 逻辑未改。

## 4. 测试覆盖（`test_writing_request_idempotency.py`，18 个函数）

1. `test_legacy_no_key_keeps_old_duplicate_semantics`：旧客户端无键并发两次仍各跑一轮（兼容基线）。
2. `test_concurrent_duplicate_run_message_runs_a1_once_and_replays`：并发同键 `run_message` 只调 A1 一次、answer_rounds 1、transcript 2 条、两次结果一致。
3. `test_duplicate_on_first_message_of_empty_conversation_runs_a1_once`：空会话（无 prep 状态）同键首条并发也只推进一次。
4. `test_concurrent_duplicate_to_confirm_card_keeps_route_plan_and_skills`：并发到确认卡只调 A1/plan/evidence 各一次，`route_plan/skills` 保留、状态为 `awaiting_confirm`、transcript 2 条。
5. `test_retry_after_awaiting_confirm_returns_original_result_without_reset`：完成后同键重试状态/transcript 深拷贝相等，重放原结果。
6. `test_late_retry_returns_original_text_without_rewinding_later_state`：后续不同键轮次推进后，旧键重试返回原文本且不回退新状态/不新增 transcript。
7. `test_retry_after_failure_same_key_runs_again_and_keeps_pending_answer`：A1 失败不写成功记录，`pending_turn` 文本/附件/transcript_appended 保留；同键重试成功只落一次，之后同键重放。
8. `test_retry_after_plan_failure_same_key_runs_again_and_keeps_pending`：A1 成功但方案失败时 W-06 回滚；同键重试重新走本轮并成功一次，之后重放。
9. `test_same_key_with_different_payload_is_rejected_without_mutation`：同键改文本/技能/附件均明确拒绝且状态/transcript/A1 次数不变。
10. `test_same_key_is_scoped_per_conversation_and_different_keys_advance`：同键跨会话各自执行，不同键正常推进。
11. `test_processed_messages_are_bounded_and_not_exposed_in_view`：25 轮后仅保留 20 条记录、`view` 不暴露、之后最新键仍在。
12. `test_stream_events_duplicate_does_not_touch_pipeline_or_state`：`stream_events` 成功后同键重试不改 state/transcript/pipeline，重放相同 text 与 completed `run_end`。
13. `test_stream_events_waits_for_inflight_duplicate_and_replays_same_result`：流入口并发同键等待，A1/plan/evidence 各一次，两个流都拿到相同 text 与 completed `run_end`。
14. `test_stream_events_conflicting_payload_is_rejected_without_mutation`：流入口同键改文本抛 `ProductChatError`，状态/transcript/pipeline 不变。
15. `test_stream_events_failure_is_not_cached_and_same_key_retry_succeeds`：流入口失败不写成功记录，保留 pending；同键重试成功，再同键重放。
16. `test_late_retry_after_state_completed_still_replays_instead_of_chat`：状态推进到 `completed`（非 active）后旧键重试仍走写作重放，不落入普通聊天分支。
17. `test_http_stream_idempotency_contract_and_conflict`：`POST /api/chat/stream` 接受 `client_msg_id`，重复 200 重放；改文本 409 `client_msg_conflict`；非字符串/超长 400。
18. `test_processed_records_survive_new_writing_cycle`：上一轮 completed 后开始新写作周期（不同键），旧键重试仍重放原结果、不变成新一轮、不再调 A1。

既有回归：prep/prep_body/prep_rollback/prep_route/lease/route/route_compose/route_regression/switch/switch_contract/pipeline/tasks/readiness/multi_skill/meta_coordination/webchat/need_brief 全部通过（定向 240）；writing 核心契约 104；全仓 1297+103；ruff clean；UI 静态检查通过。

## 5. 残余风险与计划外发现

- 幂等记录（`processed_messages`）最多保留 20 条/会话；超过后旧键重试按“无记录”处理（旧客户端语义），不再冲突/重放；正常运行双击、短时网络重试窗口远小于 20 条消息。
- 在途 Future 与 `prep._locks` 都是进程内对象：同进程并发已串行/等待；多进程同时处理同一会话同一键时，没有跨进程事务锁（沿用项目现有 W-04/W-09 的进程内锁口径），可能各写一次并由后写者覆盖；部署当前为单进程服务，未新增锁服务/表。
- 失败语义沿用 W-06：首个请求失败时，被会话锁挡住的重复请求会作为“同轮重试”再跑一次 A1（回答/附件不丢、失败轮不提交、transcript 不重复 user）；若首个请求早已失败结束，后续同键请求同样是重试。成功请求绝不重复调用。
- 重放返回原结果文本，但 `prep` 是重放时的当前状态视图；若首个成功后状态又被他轮推进，重放不会把界面/状态回退。
- 前端幂等键是确定性的：两标签页只有在同一 `SID` 且 `PREP.prep_id/status/round`、文本、技能、附件视图一致时才会得到同键；某个标签页状态明显滞后（轮次/状态不同）会生成不同键，退化为旧行为（不会报错）。浏览器/代理对同一请求体的网络重放天然复用同键。
- 本地未启动服务，只做写作页静态检查（`node --check`、标记、hash 稳定性），未跑浏览器动态 UI 巡检；未真实调用模型/外部接口。
- 明确未做（范围外）：`confirm` 请求不参与 `client_msg_id` 去重（`prep_action=confirm` 仍走 W-09 确认/租约/取消语义；写作进行中重复 confirm 仍由既有 writing 守卫拒绝）；其余审计项（W-11 及以后）未动。
- 计划外新发现：无（未顺手修其他审计项；未改状态文档/配置/版本）。
