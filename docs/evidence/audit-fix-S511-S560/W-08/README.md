# W-08 / S-512 证据说明：成稿前失败不置 `body_written`，版本只取明确正文

范围：仅 W-08 / S-512。未做其他审计项；未改服务/NAS/配置/版本/发布，未提交。开工前 HEAD `c1cba97f`（W-07 + 残余登记），唯一开发分支 `sync-055`，工作区干净。完工后工作区仅本步改动，未创建提交。

## 1. 先红后绿

环境：仓库现有 `kb-next/.venv`，统一 `UV_NO_SYNC=1`，未安装任何新依赖、未真实调用模型（测试全部用替身）。

- `test-red.txt`：修复前新增 `tests/product/test_writing_prep_body.py`（首版 9 个测试函数）
  - **9 failed, 10 warnings**（exit 1）
  - 失败形态与审计一致：确认后成稿前抛异常得到 `status='failed'` 而非 `awaiting_confirm`；`body_written=True`；`has_written_body` 仍凭 `completed/failed + confirmed_at` 或旧 flag 判已写；`_body_for_version` 返回“【方案已备好，确认后写正文】…”确认卡；`writing_not_ready` 同样置失败；纯空白正文被当成功；`finish` 重复失败把 `completed` 退回 `failed`。
  - 说明：第一次捕获红时测试替身自身把 `messages` 初始化成了 list（TypeError），修正测试替身后重新捕获并覆盖保存了 `test-red.txt`；该 typo 与产品行为无关。
  - 红后为最终契约补充/收紧了断言（未放宽任何产品要求，见第 4 节）：风险只断言 `last_body/versions`，不把合法的 `plan_text` 误判成版本正文；新请求用例让访谈真正走到 `awaiting_confirm` 再重试确认；旧失败态用例增加“已有 `versions/version_no` 必须保留”的断言（同时修复了 `run_message` 在非已写旧状态上重置版本历史的问题）。
- `test-red-followup.txt`：主代理复核补测（修复前）：`test_repeated_confirm_failure_does_not_treat_old_case_draft_as_new_output`
  - **1 failed, 9 deselected, 10 warnings**（exit 1）
  - 复现：旧会话 `awaiting_confirm` 保留真实 `last_body='旧版真正正文。'` 与 `case_id='case-old'`，且旧 case draft 可读；确认后成稿前普通异常（webchat 传 `pipeline={}`）→ 第一轮 `status='failed'`，未回 `awaiting_confirm`。根因：`finish` 把 `pipe.case_id or state.case_id` 得到的旧 case draft 当成本轮新产出（`produced=True`）。
  - 补修后同一用例：两轮成稿前失败均回 `awaiting_confirm`，保留真实旧 `last_body/case_id/outputs/versions/version_no` 且 `body_written=True` 可重试；第三轮确认正常交付新正文，旧版本历史保留。
- `targeted-green.txt`：修复后定向运行 11 个文件（新回归 + prep/route/rollback/switch/switch_contract/tasks/meta_coordination/readiness/webchat/need_brief）
  - **147 passed, 10 warnings**（exit 0；含 10 个 W-08 新增用例）
- `writing-regression.txt`：写作核心契约回归（writing、quality、review、prompt_contract、multi_skill、readiness、route、switch、switch_contract）
  - **102 passed, 14 warnings**（exit 0）
- `ruff.txt`：`ruff check src/langbot/pkg/product/writing_prep.py src/langbot/pkg/product/webchat.py tests/product/test_writing_prep_body.py`
  - **All checks passed!**（exit 0）
- `full-check.txt`：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`
  - **1259 passed, 15 warnings + 103 passed, 7 warnings**（exit 0；W-07 后基线 1249+103，新增本步 10 个用例）

## 2. 改动文件

源码：

- `kb-next/src/langbot/pkg/product/writing_prep.py`
  - 新增 `_outputs_have_content`（只认含非空 `artifact_id/path/name` 的交付物行）；
  - `has_written_body`：先看真实内容（`last_body` 非空/有效 outputs），再兼容旧 flag；旧版 `failed + body_written=True + 无正文/case/outputs` 的污染态不再算已写；
  - `confirm`：扩展 `_confirm_retry` 快照，额外保存 `last_body/outputs/task_context/last_task`，保留旧键以兼容在途旧快照；
  - 新增 `_reopen_confirm_state`：恢复确认前快照、`status='awaiting_confirm'`、`ready=True`、清 `error`、解冻 `route_plan`，并根据真实内容保持/恢复 `body_written`；`reopen_after_readiness` 复用同一实现；
  - `_body_for_version`：移除“最后一条 assistant 文本”兜底，只取非空 `last_body` 或有效 case draft；空白 draft 返回空串；
  - `finish`：只有非空 `last_body`（本轮 body、**本轮 pipeline 提供的**有效 case draft 或非 write 任务保留的上一版正文）或有效 `outputs` 才置 `body_written=True`，不再用 `confirmed_at + completed/failed`；`failed` 且本轮未产出正文/交付物且原状态为 `writing` 时回退 `awaiting_confirm`；保留非 write 失败时的上一版正文；已完成状态的迟到/重复 `finish(failed)` 原样保留，不降级状态、不清 outputs；
  - `finish` 区分 `run_case_id = pipe.case_id` 与旧 `state.case_id`：只有本轮 pipeline 的 case draft 才是本轮新产出；`state.case_id` 仍用于保留旧 case 引用/任务上下文，但旧 case draft 不参与 `produced` 判定，也不再覆盖旧 `last_body`；
  - `run_message`：非已写旧状态开启新会话状态时也携带既有 `versions/version_no`，避免 S-512 遗留失败态在下一请求中丢版本历史；只有真已有正文才归档 `new_request` 版本。
- `kb-next/src/langbot/pkg/product/webchat.py`
  - 确认后 `finish` 在本次未启动到 pipeline（如 `writing_not_ready`）时显式传 `{}`，不回落到旧 `writing_pipeline` 冒充本轮正文；
  - prep 因 readiness 或成稿前普通失败回退为 `awaiting_confirm` 时，将本次 `confirm_run_id` 的 pipeline 同步回确认态（`apply_prep_result`），避免页面停在 failed 挡住重试；未改事件格式/路由/API。

测试：

- 新增 `kb-next/tests/product/test_writing_prep_body.py`（10 个测试函数，使用真实 `ProductWebChatService` + `ProductWritingPrepService` 与内存会话库、真实 `confirm`/`_stream_writing` 异常分支、真实 `finish`/`has_written_body`/`_body_for_version`）。
- **未修改任何既有测试文件/断言**；既有回归全部通过且无适配。

证据（本目录）：

- `OPENING-CARD.md`
- `test-red.txt`
- `test-red-followup.txt`
- `targeted-green.txt`
- `writing-regression.txt`
- `ruff.txt`
- `full-check.txt`
- `README.md`

## 3. 核心设计

### 3.1 什么才算“已写正文”

- `finish` 只从明确来源取本轮正文：本轮 `body`、本轮 `pipeline.case_id` 下非空 `draft.text`；非 write 任务失败且无新 draft 时保留 `state.last_body`，不拿交付摘要覆盖。旧 `state.case_id` 的 draft 不是本轮产出（readiness 回退/重复确认时它只是上一版正文的旧引用），只由 `_body_for_version` 在归档旧版本时作为明确正文读取。
- `body_written = bool(last_body 非空白) or _outputs_have_content(outputs)`。纯空白正文、空数组、空白/无 `artifact_id/path/name` 的 deliverables 行都不算；`case_id` 单独存在也不再算写成。
- `has_written_body` 与 `finish` 同口径：先看真实内容，再兼容旧 flag；但旧版 `failed` 态若 `last_body/case_id/outputs` 全空（正是 S-512 污染态）则返回 False，让下一请求不再把它当“已有正文”去归档/换包。
- 本轮 pipeline 的有效 case draft 非空时由 `finish` 写入 `last_body`，因此后续 `_body_for_version` 与 `has_written_body` 都能读到；空白 draft 不算，也不回退 assistant 文本。旧 `state.case_id` 的 draft 不会把成稿前失败误判为已产出，重复确认失败因此仍可重试且旧正文不丢。

### 3.2 成稿前失败回退（普通异常与 readiness 共用）

- `confirm` 在写入 `status='writing'` 前快照原状态（正文/交付物/case/任务上下文/确认时间）。`finish` 在 `failed` 且本轮未产出任何正文/交付物、且原状态为 `writing` 时，调用 `_reopen_confirm_state` 恢复快照：`status='awaiting_confirm'`、`ready=True`、`body_written` 恢复（普通新会话为 False，旧会话确有正文则为 True）、`confirmed_at/finished_at` 恢复、`error` 清除、`route_plan.frozen=False` 并去 `frozen_at`，可再次确认重试。
- 真正已有正文/交付物/case draft 的失败保持 `failed` + `body_written=True`，不回退、不清正文；`非 write` 任务失败继续保留上一版正文（既有行为）。
- `finish` 重复/迟到：原状态已 `completed` 且没有新的 `_confirm_retry` 快照时，迟到的 `finish(failed)` 直接原样持久化返回，不把 `completed` 降级、不清 outputs、不覆盖正文；`failed` 有正文时重复空失败也保留正文与 `body_written=True`。
- `reopen_after_readiness` 保留原有入口与 `last_readiness_error` 记录语义，内部复用同一回退实现，因此 readiness 也获得“保留上一版正文/outputs/task_context”的一致性。

### 3.3 版本正文与历史

- `_body_for_version` 只接受：`state.last_body` 非空白，或 state/pipeline 的 `case_id` 对应 case 的非空白 `draft.text`；都没有就返回空串，不再用 assistant 对话兜底（彻底防止确认卡/交付摘要被归档为旧正文）。
- 回退时不改 `versions/version_no`；`decide_switch('keep')` 在无明确正文时仍明确报“找不到上一版正文”，不会把确认卡当正文保留。
- `run_message` 在非已写旧状态（包括旧版 S-512 污染态）开启新状态时原样携带既有 `versions/version_no`：没有新正文就不新增 `new_request` 归档，但旧版本历史不丢、版本号不倒退。

### 3.4 webchat 异常分支

- 普通异常：`_stream_writing` 已产生本次 pipeline（带本次 run_id），`finish` 回退后 webchat 把该 run 的 pipeline 同步为 `awaiting_confirm`，页面/历史与 prep 一致。
- `writing_not_ready`（runner 缺失/未启动到 pipeline）：`latest_pipeline` 为空时显式传 `{}`，`finish` 不再读取旧会话 `writing_pipeline` 的 `case_id/outputs` 当作本轮内容；prep 回到确认卡、body_written=False，旧版本历史保留且不产生新版本。

## 4. 测试覆盖（`test_writing_prep_body.py`，10 个函数）

1. `test_confirm_exception_before_content_reopens_and_retry_succeeds`：连续两次确认后普通异常 → 每次 `awaiting_confirm/body_written=False/confirmed_at=''/last_body=''/case_id=''`、route_plan 解冻、pipeline 回 awaiting_confirm、无 assistant 成稿消息；第三次确认正常交付 → completed/body_written=True/正文正确；随后迟到 `finish(failed)` 不倒退。
2. `test_writing_not_ready_before_content_reopens_without_stale_pipeline`：存在旧 completed pipeline（含 case_id/outputs）时 runner 缺失 → `writing_not_ready`，prep 回 awaiting_confirm 且不挪用旧 case/outputs，旧版本历史保持，状态中无确认卡正文。
3. `test_failed_confirm_keeps_old_version_and_new_request_never_archives_confirm_card`：已有 version 1 真实正文 + version_no=2 的确认前状态；成稿前异常后旧版本正文/version_no 保留；随后新请求走确认中访谈轮，不新增归档、不把确认卡存为版本正文；再确认成功后新正文进 last_body，旧版仍为真实正文。
4. `test_finish_body_written_requires_explicit_content`：纯空白正文不算；仅有效 outputs 算写成；空白/无效 outputs 不算；失败 + 有效 case draft 记写成且正文取 draft；空白 case draft 不算并回退确认卡；无产出失败即使有 `confirmed_at` 也不再置 `body_written`。
5. `test_has_written_body_uses_content_and_heals_legacy_failed_state`：旧 `completed/failed + confirmed_at` 无内容为 False；旧失败污染态（flag=True 但内容全空）为 False；真实正文失败、legacy 无 flag 有正文、有效 outputs 为 True；仅 `base_draft` 的下一版确认卡不算；legacy completed flag-only 保持兼容。
6. `test_body_for_version_never_falls_back_to_assistant_transcript`：仅 assistant 确认卡 → `''`；有 last_body 取 last_body；有效 case draft 取 draft；空白 draft 返回 `''`。
7. `test_finish_repeat_does_not_regress_written_body_or_completed_status`：completed 后重复 `finish(failed, body='')` 保持 completed/body_written/正文/outputs；重复 completed 不丢正文；failed 有正文重复失败不丢正文。
8. `test_legacy_awaiting_confirm_with_real_old_body_is_not_lost_on_prewrite_failure`：旧会话无 `body_written` 字段但 last_body 为真实旧正文，确认后成稿前失败 → 回 awaiting_confirm，旧正文/body_written=True 不丢，不退成确认卡。
9. `test_legacy_bug_failed_state_is_not_written_and_new_request_does_not_archive_card`：旧版 S-512 污染态（failed + body_written=True + last_body/case_id 空）`has_written_body=False`；新请求开启新状态不归档确认卡，同时既有 `versions` 真实正文与 `version_no` 保留。
10. `test_repeated_confirm_failure_does_not_treat_old_case_draft_as_new_output`：旧 `awaiting_confirm` 同时保留真实 `last_body` 与可读旧 `case_id` draft；连续两轮确认后成稿前普通异常均回 `awaiting_confirm`（旧 case draft 不算本轮产出），旧 `last_body/case_id/outputs/versions/version_no` 全部保留且 `body_written=True`、可再次确认；第三轮正常交付新正文，旧版本历史不变。

既有回归：`test_writing_prep.py`、`test_writing_prep_route.py`、`test_writing_prep_rollback.py`、`test_writing_switch.py`、`test_writing_switch_contract.py`、`test_writing_tasks.py`、`test_writing_meta_coordination.py`、`test_writing_readiness.py`、`test_webchat.py`、`test_need_brief.py` 全部通过；写作核心契约回归 102 passed；全仓 1259 + 103 passed。

## 5. 残余风险与说明

- 旧会话兼容边界：`has_written_body` 对 `completed + body_written=True` 但无 `last_body/outputs/case_id` 的历史态仍按兼容口径视为已写（既有 webchat 夹具即此形态）；`failed` 且无内容无 case 的旧污染态已自愈为未写。历史数据不做批量迁移/清库。
- 在途旧 `_confirm_retry` 快照可能缺少本步新增的 `last_body/outputs/task_context/last_task` 键；回退实现只在键存在时恢复，缺失时保留当前字段，前进兼容。
- 旧 `state.case_id` 的 draft 仍被 `_body_for_version` 视为“明确正文”用于归档/保留版本（与本轮是否新产出无关）；本轮 `finish` 的 `produced` 判定只认本轮 `body`、本轮 pipeline 的 `case_id` draft 与 outputs，不再被旧 case draft 抬高。
- `finish` 仍不在会话锁内（既有结构，属 S-513 等范围）；本步未改并发/租约/run 隔离语义，只保证迟到失败不降级已完成状态、旧 run 的 pipeline 不冒充本轮内容（`writing_not_ready` 路径）。
- 非 write 任务失败时若 `body` 带交付摘要且上一版正文存在，`finish` 继续以 `last_body` 为准（原有行为），未改变 `_archive_version` 对 outputs 的兜底。
- 未修改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`；未修改其他审计项。计划外新发现：无（`writing_not_ready` 旧 pipeline 复用属本审计 S-512 的普通失败/正文来源问题，已在本步一并收口）。
