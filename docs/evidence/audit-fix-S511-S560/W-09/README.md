# W-09 / S-513 证据说明：writing 租约、启动/请求对账恢复、finish 幂等可重试、取消/放弃

范围：仅 **W-09 / S-513**。未做其他审计项；未提交 git、未推送、未重启服务；未改 NAS/配置/版本/发布；未修改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`。开工 HEAD `a6df8fee`（W-08/S-512），分支 `sync-055`，开工时工作区干净；完工后工作区仅本步改动（源码 2 个、写作页 1 个、新增测试 1 个、本证据目录），均未提交。

## 1. 先红后绿

环境：仓库现有 `kb-next/.venv`，统一 `UV_NO_SYNC=1`，未安装新依赖、未真实调用模型（全部替身）。

- `test-red.txt`：修复前新增 `tests/product/test_writing_lease.py`（首版 15 个测试函数）
  - **15 failed, 10 warnings**（exit 1）
  - 失败形态与审计一致：`confirm` 未持久化 `run_id/started_at/lease_*`；状态与 pipeline 不共享本次 run_id；无 `reconcile_expired*` 与 `cancel*`；`history`/`initialize` 不恢复超时 writing；旧 run 无法被 `finish` 隔离；无 `/api/chat/prep/cancel`（404）；`view` 无租约/取消字段。
  - 红后为最终契约补充了 3 个用例（直接下一次请求恢复、调整/换包入口先对账、旧 run 结果在新 run 运行中迟到不写回），未放宽任何既有断言。
- `test-red-pipeline-sync.txt`：复核补修（pipeline 同步首次失败后的可重试对账）修复前运行新增 2 个用例
  - **2 failed, 18 deselected, 10 warnings**（exit 1）
  - 复现：`prep.reconcile_expired`/`prep.cancel` 已把 prep 落成 `awaiting_confirm`，但 `_sync_pipeline_after_reopen` 首次抛错仅 warning 吞掉；再次对账/读取因 prep 已非 writing 直接返回，pipeline 永远停在旧 run 的 `writing`（旧事件仍可能被接受）。`cancel` 同类失败同样复现。
- `test-green-pipeline-sync.txt`：同一 2 个用例补修后
  - **2 passed, 18 deselected, 10 warnings**（exit 0）
  - 最终共 **20 个测试函数**，全部通过。
- `targeted-green.txt`：修复后定向回归（新回归 + prep/route/rollback/switch/switch_contract/pipeline/tasks/readiness/multi_skill/meta_coordination/webchat/need_brief）
  - **185 passed, 14 warnings**（exit 0；含 W-09 新增 20 个用例）
- `writing-regression.txt`：写作核心契约回归（writing、quality、review、prompt_contract、route、route_compose、route_regression、skill_injection、core_writing_packages、writing_tools）
  - **104 passed, 10 warnings**（exit 0）
- `ruff.txt`：`ruff check src/langbot/pkg/product/writing_prep.py src/langbot/pkg/product/webchat.py tests/product/test_writing_lease.py`
  - **All checks passed!**（exit 0）
- `ui-static.txt`：写作页 HTML 静态自检（取消按钮 `#prepCancel`、`/api/chat/prep/cancel` 调用、`writing` 态渲染、3 段内联脚本 `node --check`）
  - **UI static checks passed / EXIT=0**（未启动服务；Playwright 动态巡检未运行）
- `full-check.txt`：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`
  - **1279 passed, 15 warnings + 103 passed, 7 warnings**，compileall/ruff/no_flask/no_cloud 全过（**EXIT=0**；W-08 基线 1259+103，新增 20 个用例即 1279+103）
  - 该记录产生于复核补修的最终源码/测试落盘之后（补修后重新执行全量并写明 EXIT=0）。

## 2. 改动文件

源码：

- `kb-next/src/langbot/pkg/product/writing_prep.py`
  - 租约常量/工具：`WRITING_LEASE_GRACE_SECONDS = 300`、`writing_lease_seconds()`（沿用既有 `run_timeout_seconds()`，默认 3600、最大 7200，加 300 秒清理缓冲；不是固定 5 分钟）、`_writing_lease_expired()`、时间格式化/解析。
  - `confirm`：进入前先对账；仍写 `status='writing'`，同时持久化本次 `run_id`、`started_at`（= `confirmed_at`）、`lease_seconds`、`lease_until`；清 `notice/cancelled_*`；保留 W-04/W-08 的冻结/快照语义。
  - `view`：增加 `run_id/started_at/lease_until/can_cancel/notice`，旧会话缺省为空/False。
  - 对账恢复：`reconcile_expired(conversation_uuid)`、`reconcile_expired_writes(limit=200)`、`_reconcile_locked`、`_apply_reconciled_state`、`_retry_pipeline_after_reopen`、`_sync_pipeline_after_reopen`。超时 writing → `_reopen_confirm_state` 回 `awaiting_confirm`（恢复 `_confirm_retry` 中的旧正文/交付物/case/任务上下文/确认时间，解冻路线，清租约，设置 `notice`/`recovered_*`）；pipeline 同步回 `awaiting_confirm` 并轮换 `run_id`，旧 run 事件被 W-04 的 `run_id` 守卫拒绝。
  - 失败补对账：`_reconcile_locked` 遇到 `awaiting_confirm` 且带 `recovered_run_id`/`cancelled_run_id` 的会话，会核对当前 pipeline；只有 pipeline 仍停留在该旧 run（`pipeline.run_id` 命中旧 run id）时才重试同步（回 `awaiting_confirm` 并轮换 `run_id`），成功后因 run_id 已轮换自然幂等跳过；若 pipeline 已属于其他新 run 则绝不覆盖。旧会话 state 无 run_id 时以 pipeline 原 run_id 作为回退依据；新 confirm 清 `recovered_*`。
  - 入口对账：`run_message`、`confirm`、`adjust_route`、`request_switch` 进入后、守卫前调用 `_reconcile_locked`；仍有效租约的 writing 维持原拒绝语义。
  - `finish`：加会话锁；仅允许当前 `status='writing'` 的本次 `run_id` 推进（状态已带 `run_id` 时，缺 `run_id` 或旧 `run_id` 直接原样返回；旧会话无 `run_id` 且未传参仍兼容）；同 run 重复/迟到、旧 run、已完成/已取消/已恢复状态全部幂等返回，不改正文/输出/finished_at/状态；成功或真正产出的失败清租约保留 `run_id`；成稿前无产出失败沿用 W-08 回确认卡并清租约；持久化失败时调用方看到异常、库中仍为带租约的 writing，可同 run 重试。
  - `cancel`：仅 writing 可取消；恢复确认前快照（保留旧正文/交付物/版本/方案）、清租约、解冻路线、记 `cancelled_at/cancelled_run_id/notice`；同步 pipeline 回确认态并轮换 `run_id`；对其他状态幂等返回。
- `kb-next/src/langbot/pkg/product/webchat.py`
  - `initialize` 最前独立 try 调 `prep.reconcile_expired_writes()`（失败不阻断启动）；`history` 与 `stream_events` 在读取/路由守卫前调 `prep.reconcile_expired` 并重读会话。
  - 确认流程：`confirm` 返回的 `state.run_id` 作为本轮 run_id 传入 `_stream_writing`（pipeline 同 id）；`finish` 与 readiness 回填都带 run_id；`_prep_run_is_current` 防止旧 run 的 readiness 回填打回新 run；`finish` 返回已被新 run 取代的状态时不向旧流推新状态。
  - `_stream_writing` 新增 `run_id` 入参（直接写作路径仍自生成）；结果落库前读取最新 prep 状态：非 writing 或 run_id 已变时视为 superseded，不写 pipeline/正文消息/输出，只发 `run_end cancelled`；显式取消时任务被取消也发 `run_end cancelled`。
  - 运行中任务登记表 `_active_writing`（conversation_uuid → (run_id, task)）；新增 `cancel_writing(session_id)`：取消同进程当前 run 任务后调用 `prep.cancel`。
  - 新增 `POST /api/chat/prep/cancel`（`session_id` 必填；已结束/无 writing 状态幂等 200 返回当前 prep；缺 session_id 400）。
- `kb-next/src/langbot/templates_user/writing.html`
  - 写作中在 `prepBar` 显示“正在写作 · 可取消本次写作，方案和旧版本会保留”与“取消写作”按钮；确认卡状态展示 `notice`（超时恢复/取消提示）；新增 `cancelWriting()` 调 `/api/chat/prep/cancel` 并刷新 prep；未新增页面/框架/依赖。

测试与证据：

- 新增 `kb-next/tests/product/test_writing_lease.py`（20 个函数，真实 `ProductWebChatService`/`ProductWritingPrepService` + 内存会话库，不调模型）。
- **未修改任何既有测试文件/断言**。
- 本目录：`OPENING-CARD.md`、`test-red.txt`、`test-red-pipeline-sync.txt`、`test-green-pipeline-sync.txt`、`targeted-green.txt`、`writing-regression.txt`、`ruff.txt`、`ui-static.txt`、`full-check.txt`、`README.md`。

## 3. 核心契约

### 3.1 租约依据

- `status='writing'` 时写入：`run_id`（confirm 生成，贯通 prep state / pipeline / finish）、`started_at`（= confirmed_at）、`lease_seconds`、`lease_until`。
- `lease_seconds = clamp(run_timeout_seconds(), 1, 7200) + 300`。`run_timeout_seconds()` 仍是既有产品设置 `run_timeout_seconds`（默认 3600）→ 环境变量 `KB_WORKFLOW_RUN_TIMEOUT_SECONDS` 回退。租约因此覆盖本次工作流允许的最长运行时间再留清理缓冲，不新增配置项。
- 过期判断：优先 `lease_until`；缺失时用 `started_at`（或旧会话 `confirmed_at`）+ 当前租约长度；连时间戳都没有的旧 writing 视为已过期，避免永久锁死。

### 3.2 恢复

- 触发点：启动 `initialize` 批量清扫（最近 200 个会话）；`history` 读取；`stream_events` 下一次请求；`run_message/confirm/adjust_route/request_switch` 入口。
- 只有“仍在 writing 且租约已过期”才恢复；租约内仍拒绝确认/调整/换包/非 chat 写作请求。
- 恢复结果：state 回 `awaiting_confirm`、恢复确认前快照（旧 `last_body/outputs/case_id/task_context/versions/version_no` 不丢）、解冻 `route_plan`、清租约、写 `notice` 与 `recovered_at/recovered_run_id`；pipeline 回 `awaiting_confirm` 且轮换 `run_id`。随后可直接确认重试或发消息继续访谈。
- 如果 state 已落成确认卡而 pipeline 同步失败（只读/状态落库成功但 pipeline 写失败），之后每次请求/读取（`reconcile_expired`/history/stream）都会继续补对账：只要 pipeline 仍停留在 `recovered_run_id`/`cancelled_run_id` 对应的旧 run，就重试同步并轮换 `run_id`；成功后不再重复改写；pipeline 已属于其他新 run 时保持不动。

### 3.3 finish 幂等/可重试

- 非 writing、同 run 重复、旧 run、已取消/已恢复状态：原样返回，不写库、不重复推进、不降级、不串新版本。
- 当前 writing 的本次 run：只计算并持久化一次；成功后清租约保留 run_id，重复调用无副作用。
- finish 持久化异常：原状态仍在库中（writing + 租约）；持久化恢复后同 run_id 重试成功。

### 3.4 并发与旧 run 隔离

- prep 状态转换在 `self._lock(conversation_uuid)` 内执行（confirm/adjust/switch/run_message/reconcile/cancel/finish），meta 仍走 W-04 的 `conversations.update_meta` 单写者入口。
- 旧 run 保护多层：pipeline 的 `run_id` 守卫（W-04）；`_stream_writing` 落库前核对最新 prep 状态/run_id（superseded 不写回）；finish 核对当前 run_id；readiness 回填前 `_prep_run_is_current` 核对；恢复/取消后轮换 pipeline run_id 拒绝后续旧事件。
- 旧 run 不能覆盖新 run、不能把新 run 打回确认卡、不能把迟到正文/输出/版本归档写进当前会话。

### 3.5 取消/放弃

- `prep.cancel` + `webchat.cancel_writing` + `POST /api/chat/prep/cancel` + 写作页“取消写作”按钮。
- 取消后回 `awaiting_confirm`（保留方案与旧正文/版本，可继续或重新确认），清租约，记 `cancelled_at/cancelled_run_id/notice`；同进程运行任务被 cancel，流收到 `run_end cancelled`，迟到结果不会写回；再次取消或对已完成状态取消幂等。

### 3.6 兼容性

- 旧会话无 `run_id/started_at/lease_*`：`view` 默认空；对账按 `confirmed_at` 或直接释放；finish 在无 run_id 的旧 writing 状态上保持原调用兼容。
- W-04：`update_meta` 单写者、pipeline run_id 隔离未改弱；W-08：`body_written` 只认明确正文、成稿前失败回确认卡、版本只取明确正文、旧 case draft 不算本轮产出，全部保留。

## 4. 测试覆盖（`test_writing_lease.py`，20 个函数）

1. `test_confirm_persists_lease_and_run_id_before_running`：确认即落 run_id/started_at/lease；租约≥运行超时；缺 run_id 的 finish 不能冒充当前 run。
2. `test_normal_completion_writes_once_and_same_run_finish_is_idempotent`：运行中 prep 与 pipeline 同 run_id+租约；正常完成后只落一次正文/一条 assistant 消息；同 run 重复 finish 不改正文/finished_at/outputs。
3. `test_active_lease_is_not_reclaimed_and_writing_still_blocks`：租约内对账不回收；confirm/adjust/switch/非 chat 请求仍拒绝；批量清扫不碰有效租约。
4. `test_expired_lease_reconcile_restores_confirm_card_and_keeps_versions`：超时恢复回确认卡，旧正文/交付物/case/版本全保留，路线解冻，pipeline 回确认态且轮换 run_id；旧 run 迟到 finish 不覆盖；再确认重试成功且版本不重复归档。
5. `test_legacy_writing_without_lease_recovers_only_after_timeout`：无新字段旧 writing 按 confirmed_at+时长恢复；刚确认的旧格式不误回收；无任何时间戳的旧 writing 可释放。
6. `test_history_and_stream_next_request_recover_expired_writing`：下一次 history 读取恢复并返回 notice；随后确认可完成。
7. `test_expired_writing_recovers_on_direct_next_request_before_guard`：不先读 history，直接下一次确认流先对账再运行，不报“正在写作中”。
8. `test_expired_writing_reconciles_before_adjust_and_switch_guards`：adjust_route/request_switch 入口先对账，不再被旧 writing 拦截。
9. `test_initialize_runs_startup_reconcile_for_expired_writes`：启动 initialize 批量恢复过期会话、保留有效会话。
10. `test_finish_persist_failure_keeps_writing_and_can_retry`：finish 持久化失败后状态仍 writing 带租约；持久化恢复后同 run 重试成功。
11. `test_old_run_finish_cannot_overwrite_new_run_or_downgrade_completed`：旧 run 迟到完成不能改新 run；已完成不被旧 run 失败降级或清 outputs。
12. `test_cancel_releases_writing_is_idempotent_and_allows_retry`：取消释放 writing、保留旧正文/版本、pipeline 回确认态并轮换 run_id；重复取消/已完成取消幂等；旧 run 迟到不写回；重试成功。
13. `test_cancel_aborts_active_run_without_late_writeback`：运行中取消中止任务、流收到 `run_end cancelled`、迟到正文不落库/不写对话；取消后可重试完成。
14. `test_stale_run_result_after_new_confirm_cannot_overwrite_or_archive`：旧 run 实际返回时新 run 正在 writing：旧结果不写 pipeline/对话/输出/版本，新 run 正常完成。
15. `test_cancel_http_route_releases_writing_and_is_idempotent`：`POST /api/chat/prep/cancel` 缺 session_id 400；取消 200 返回确认卡/notice/旧正文保留；重复取消 200 幂等。
16. `test_view_exposes_lease_and_cancel_affordance_for_old_and_new_state`：旧/新 state 的 view 租约字段、`can_cancel`、`notice`。
17. `test_lease_seconds_follows_configured_run_timeout`：租约随既有运行超时设置变化并加缓冲。
18. `test_new_confirm_leases_fresh_run_time_basis`：新确认的 `lease_until` 与当前时间+租约一致。
19. `test_reconcile_retries_pipeline_sync_after_failure_and_keeps_foreign_pipeline`：过期恢复时模拟 `_update_pipeline` 首次抛错：state 已回 `awaiting_confirm`、pipeline 仍停在旧 run writing；再次 `reconcile_expired` 重试成功使 pipeline 回 `awaiting_confirm` 且轮换 run_id，prep 不被重写；旧 run 事件被拒绝；再次对账幂等；pipeline 已属于 `run-other` 时重试不改它。
20. `test_cancel_retries_pipeline_sync_after_failure_and_keeps_foreign_pipeline`：取消时模拟 `_update_pipeline` 首次抛错：state 已回确认卡并保留旧正文/版本、`cancelled_run_id` 记录本次 run；下一次 history 读取重试对账，pipeline 回 `awaiting_confirm` 并轮换 run_id、prep 不被重写；旧 run 事件被拒绝；pipeline 已属于其他新 run 时不被覆盖。

既有回归：prep/prep_body/route/rollback/switch/switch_contract/pipeline/tasks/readiness/multi_skill/meta_coordination/webchat/need_brief 全部通过（定向 185）；writing 核心契约 104；全仓 1279+103；ruff clean。

## 5. 残余风险与计划外发现

- 启动批量清扫调用既有 `conversations.list(limit=200)`（默认排除已归档且只取最近更新 200 个会话）；更早/已归档的写会话在下一次读取/请求时按会话对账恢复，不会被永久锁死，但重启后不会立即全部清扫。
- 时间使用现有本地时间字符串 `%Y-%m-%d %H:%M:%S`（与全仓一致）；系统时钟大幅回拨会延长租约，属于既有时间口径风险。
- `_active_writing` 与 `prep._locks` 为进程内对象（与 W-04 的 meta 锁口径一致）；跨进程取消时只更新库中的 state/pipeline 并轮换 run_id，旧进程依靠落库前核对最新 state 与 finish run_id 守卫拒绝写回，无法从另一进程直接 cancel 其 asyncio 任务。
- 取消后回到 `awaiting_confirm` 而不是清空方案：用户可立即重试或继续修改，也可直接不再继续；“彻底丢弃方案”未新增入口。
- finish 持久化失败时，`_stream_writing` 已追加的 assistant 正文消息与 pipeline 完成态可能先于 prep state 落库；租约恢复后重新确认可能再追加一条新正文消息，但 prep 状态/版本归档/交付物仍只按当前 run 落一次（未新增消息去重，属 W-10/历史消息范围）。
- 计划外新发现：无（未顺手修其他审计项；未改状态文档）。

## 6. 复核补修记录（pipeline 同步失败后的可重试对账）

- 复核探针：confirm 得 run A → pipeline(run A, writing) → 过期 → 临时令 `webchat._update_pipeline` 抛一次错 → `prep.reconcile_expired` 已把 prep 存成 `awaiting_confirm`，但 `_sync_pipeline_after_reopen` 只 warning 吞错；恢复 `_update_pipeline` 后再调 `reconcile_expired`/history，因 prep 已非 writing，`_reconcile_locked` 直接返回，pipeline 永远停在 `status=writing/run_id=A`，旧 run 事件仍可能被它接受（直到新确认重写）。
- 修复前证据：`test-red-pipeline-sync.txt`（2 failed，exit 1）；`cancel` 同类同步失败同时复现。
- 最小修法：`_reconcile_locked` 对 `awaiting_confirm` 且带 `recovered_run_id`/`cancelled_run_id` 的 state 增加 `_retry_pipeline_after_reopen`；仅当当前 pipeline 的 `run_id` 命中旧 run id 时调用原 `_sync_pipeline_after_reopen`（回 `awaiting_confirm` + 轮换 `run_id`）。已轮换（幂等）或属于其他新 run 的 pipeline 不改。state 无 run_id 的旧会话以 pipeline 原 run_id 回退；新 confirm 清 `recovered_*`。
- 修复后证据：`test-green-pipeline-sync.txt`（2 passed，exit 0）；`targeted-green.txt`（185 passed，exit 0）；`writing-regression.txt`（104 passed，exit 0）；`ruff.txt`（All checks passed!，exit 0）；`full-check.txt`（1279 passed + 103 passed，EXIT=0）。
- 仍未提交；工作区仅本步既有改动 + 本次源码/测试/README/证据更新。
