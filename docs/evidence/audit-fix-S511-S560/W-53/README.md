# W-53 / S-562 证据说明：旧 run 收尾/迟到助手消息绑定当前 run

> 2026-12-26 补：**第 3 条（conversations 写入层校验）已完成**，见 [README-step3.md](README-step3.md)；下方原说明中的「第 3 条未做/待用户口径」为 1+2 提交时的历史状态。


范围：仅 W-53 / S-562，按 [NEXT-BATCH-PREP.md](../NEXT-BATCH-PREP.md) 只做 1+2；未改其它审计项、NAS/配置/版本/发布，未启动服务、未真实调模型。开工 HEAD `1c078219`（W-52 后 `sync-055`，工作区干净，版本 2.0.0）。**第 3 条（conversations 写入层校验）未做**，留待用户口径。

## 1. 先红后绿结果

- `test-red.txt`：仅把修复前 `webchat.py` 暂存后运行 `test_webchat.py` → **3 failed, 44 passed**（exit 1）。
  - `test_confirm_finish_is_bound_to_own_confirmed_run_not_first_pipeline_event`：旧确认流把首条 pipeline 事件的（新 run）run_id 当自己的，`prep.finish` 把新 run 的 writing 打回 awaiting_confirm（断言 `writing` 实际 `awaiting_confirm`）。
  - `test_stale_direct_writing_result_does_not_append_late_assistant_message`：直接写作旧流迟到结果仍追加了助手消息，断言期望 `['完成 B']` 实际 `['完成 A','完成 B']`。
  - `test_concurrent_writing_sse_rejects_stale_run_progress`（既有用例，按新契约更新断言）：旧流 A 原来还收到 `run_end completed`，新契约要求只收 `cancelled/superseded` 且不追加助手消息。
- `targeted-green.txt`：修复后定向运行 `test_webchat.py`、`test_writing_meta_coordination.py`、`test_writing_lease.py`、`test_writing_prep_route.py`、`test_writing_switch_contract.py`、`test_writing_prep_rollback.py`、`test_writing_prep_body.py`、`test_writing_request_idempotency.py`、`test_writing_pipeline.py` → **156 passed, 10 warnings**（exit 0）。
- `ruff.txt`：`ruff check src/langbot/pkg/product/webchat.py tests/product/test_webchat.py` → **All checks passed!**（exit 0）。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1414 passed + 173 passed，exit 0**（W-52 后基线 1412+173，新增本条 2 个用例）。

## 2. 改动文件与修法

- `kb-next/src/langbot/pkg/product/webchat.py`
  1. confirm 分支：`confirm_run_id` 改为直接取 `state['run_id']`（即 `prep.confirm` 落库的本轮 run），删除“从首条 `pipeline` 事件反推 confirm_run_id”的逻辑（`latest_pipeline` 仍记录事件 pipeline 供 finish 用，但 run_id 归属不再受它影响）。
  2. confirm 分支 `finally`：非 readiness 分支在调用 `prep.finish(...)` 前读取 fresh 会话状态，用 `_prep_run_is_current(fresh_state, confirm_run_id or state_run_id)` 复核；不是当前 run 就跳过 `finish`（`final_prep=None`），不再写回。
  3. `_stream_writing` result 分支新增 `_result_run_is_current()` 存储复核：读取 fresh 会话，要求当前 pipeline 的 `run_id == pipeline_run_id`；`prep is not None` 时还要求 prep 状态为 `writing` 且（若有）`run_id == pipeline_run_id`。任何一项不满足即视为 superseded：发 `run_end cancelled/superseded`，不写 pipeline、不追加助手消息/交付物。直接写作（`prep is None`）同样受 pipeline run_id 守卫，旧流不再迟到落消息或声明 completed。
  4. `_update_pipeline(_finish_writing, run_id=pipeline_run_id)` 的返回值若 `run_id != pipeline_run_id`（被守卫拒绝，返回的是新 run 的 pipeline），不发该 pipeline 事件、不追加助手消息，直接 `run_end cancelled/superseded`。
  5. 追加助手消息前再调用一次 `_result_run_is_current()` 复核（仍非原子，见残余）。
  - 未改 `conversations.append_message` / 会话写入层；未改 API、状态名、数据库 schema、版本。
- `kb-next/tests/product/test_webchat.py`
  - 追加 2 个回归：`test_confirm_finish_is_bound_to_own_confirmed_run_not_first_pipeline_event`（旧确认流不能把新 run 的 pipeline 事件当自己的 run_id；新 run 的 writing/正文/pipeline 保持不变）；`test_stale_direct_writing_result_does_not_append_late_assistant_message`（直接写作 A/B 并发，只有当前 run B 追加助手消息与交付物，A 只收 cancelled/superseded）。
  - 更新既有 `test_concurrent_writing_sse_rejects_stale_run_progress` 的断言：旧流 A 改收 `run_end cancelled/superseded`（不再声明 completed），并断言只有 B 的助手消息落库；其余断言（B 的 run_id、pipeline 状态/交付物）保留。

## 3. 残余与待决

- **仍未原子**：`_result_run_is_current()` 复核通过 → `append_message` 追加之间若恰好有新 run 启动，旧流仍可能追加迟到助手消息/写 pipeline（窗口比修复前大幅缩小，但检查与追加不是同一事务）。彻底消除需改 `conversations` 写入层（`append_message` 期望 run_id 校验、与读改写同锁）——即预置施工卡第 3 条，**待用户明确是否接受改会话写入边界**。
- 直接写作的“用户消息”追加发生在流启动时（begin_writing 之后），不在本条范围；本条只保护结果/助手消息/pipeline。
- 未改 `finish` 自身的状态机、未改 `conversations` 存储、未改 `data/`；未推送、未打包、未重启服务、未动 NAS。
