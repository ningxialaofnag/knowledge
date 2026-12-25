# W-04 / S-533 证据说明：会话 meta 单写者与 writing_pipeline run_id

范围：仅 W-04 / S-533。未做 W-05/W-06，未改服务、NAS、配置、版本、发布；主代理已复核（全量 1209+103 通过）。

## 1. 先红后绿结果

首轮（原 W-04）：

- `test-red.txt`：修复前运行新增 W-04 回归 + 现有 pipeline/webchat 测试
  - **8 failed, 52 passed**（exit 1）
  - 失败为新增第 1 条并发 meta 探针（真实 ProductConversationStore，SELECT 后让出事件循环以暴露 read-modify-write 交错）、新增 run_id/单写者探针，以及把旧跨 run 合并测试按 S-533 契约改写后的并发探针。
- `targeted-green.txt`：首轮修复后曾为 155 passed；补充复核后的最新运行已覆盖为 **157 passed, 10 warnings**
- `writing-regression.txt`：写作核心契约回归（writing、quality、review、prompt_contract、multi_skill、readiness、route）
  - **80 passed, 14 warnings**
- `ruff.txt`：修改源码 + 测试的 ruff 检查
  - **All checks passed!**
- `full-check.txt`：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`
  - 补充复核后最新：**1209 passed + 103 passed**（exit 0；首轮修复后为 1207+103，补充新增 2 条 readiness 回归）

补充复核（confirm / readiness 回填 run_id 守卫）：

- `readiness-red.txt`：修复前运行新增 2 条 readiness 回归
  - **1 failed, 1 passed**（exit 1）
  - `test_readiness_backfill_cannot_overwrite_pipeline_of_newer_run` 在 A 的 readiness 回填收尾后读到 B 的 pipeline 变成 `awaiting_confirm`（断言 `'awaiting_confirm' == 'writing'`），复现了复核指出的缺口；正常回填用例在修复前后均为绿色。
- `readiness-green.txt`：修复后运行这 2 条 readiness 回归
  - **2 passed, 7 deselected**（exit 0）
- 最新 `targeted-green.txt`：**157 passed, 10 warnings**（exit 0）
- 最新 `full-check.txt`：**1209 passed + 103 passed**（exit 0）

## 2. 核心修复

### 2.1 统一 per-conversation meta 单写者

`kb-next/src/langbot/pkg/product/conversations.py`：

- `ProductConversationStore` 增加 `self._meta_locks`，按 `(workspace_uuid, conversation_uuid)` 取同一把 `asyncio.Lock`。
- 新增 `update_meta(workspace_uuid, conversation_uuid, updater)`：在锁内完成 **读 meta_json → updater(当前 meta) → 只写回 meta_json**；updater 返回 `None` 表示不修改；返回 dict 才落库。整个读改写序列不可被同一会话的其他写者插入。
- 原有 `update()` 也套同一把 per-conversation 锁，避免旧的全量 meta 写入接口与 `update_meta` 交错；但生产代码已不再调用 `update(meta=...)`。
- 锁是 store 实例级的进程内 `asyncio.Lock`。生产装配中 `build_app.py` 只创建一个 `ap.product_conversations = ProductConversationStore(ap)` 并传给 `ProductWebChatService`；`writing_prep` 通过 `self.webchat.conversations` 复用同一个 store 实例。因此当前单进程部署下 prep 与 pipeline 使用同一把会话锁。**不提供跨进程/多 worker/其他进程直接写库的保证**，也不改变数据库 schema。

所有相关生产 meta 写路径（`grep` 核对：

- `writing_prep.py:_persist`：改为 `conversations.update_meta(..., _write_prep)`，只改 `meta['writing_prep']`，不再 `get` 旧 meta 后整份 `update(meta=...)`。
- `webchat.py:_persist_pipeline`：改为 `update_meta`，只改 `meta['writing_pipeline']`。
- `webchat.py:_update_pipeline`：改为在同一 `update_meta` 回调内读当前 pipeline → 应用增量 → 写回；去掉原来的 `_pipeline_lock`（跨会话全局锁）。`history()` 只读 `get`，不改写，行为不变。
- 其他生产代码无 `conversations.update(meta=...)` 或直接写 `meta_json` 的路径。

测试 `test_prep_and_pipeline_meta_writes_go_through_store_single_writer` 用 spy store 拦截 `update(meta=...)` 并断言 prep `_persist`、`_persist_pipeline`、`_update_pipeline` 三次写入全部经 `update_meta`；并发测试 `test_prep_and_pipeline_updates_do_not_lose_each_other_fields` 用真实 SQLite store，在 SELECT 后插入 0.05s 让出，确认 `route_plan`、`requested_skills`（手工选择）、`skills`（选中集合）、`versions`、`custom_keep` 与 pipeline 的 `draft=running` 全部保留。`test_single_writer_meta_updates_are_serialized_per_conversation` 验证同一会话回调串行、不同会话不互锁。

### 2.2 pipeline run_id 传播与旧 run 拒绝

`kb-next/src/langbot/pkg/product/writing_pipeline.py`：

- pipeline 状态增加 `run_id`（仍在既有 `meta_json.writing_pipeline` 内，无新表/新 schema/新字段库）。`normalize_pipeline` 保留/补齐 `run_id`。
- `begin_writing(..., run_id=...)` 为每个新 run 写入 `run_id`；`begin_prep(..., run_id=...)` 也接受新的流水线运行标识。
- `apply_writing_event`：当前 pipeline 已有 `run_id` 时，事件 `run_id` 不同或缺失（旧格式）→ 原样返回、`changed=False`；当前 `run_id` 为空时，对无 `run_id` 的旧事件继续兼容合并，收到带 `run_id` 的事件则采纳。
- `apply_run_end` / `set_outputs` 增加可选 `run_id` 守卫（默认 None 保持旧调用语义）：与当前 run 不匹配时拒绝改状态/输出物/case_id。

`kb-next/src/langbot/pkg/product/webchat.py`：

- `_stream_writing` 每次运行生成一个 UUID `pipeline_run_id`：`begin_writing` 时写入；给每个 `role_progress` 事件补上 `run_id`；所有进度更新、完成 `_finish_writing`（set_outputs/apply_run_end）、异常失败回写均经 `_update_pipeline(..., run_id=pipeline_run_id)`，只有当前 pipeline 的 `run_id` 完全相同才允许改。
- `_update_pipeline` 的 run_id 守卫在 store 的 `update_meta` 回调内执行：旧 run 事件返回 None，既不写 meta 也不改状态。
- prep 阶段（`prep_mode='prep'`）的流水线同样生成一次运行标识并贯穿 `begin_prep`、prep 角色进度和失败回写；旧 prep 流迟到事件被忽略。
- SSE `role_progress` 事件携带 `run_id`，`pipeline` 对象内含 `run_id`；`run_end` 既有字段保持原契约（写作仍用运行结果自带的 run_id）。

测试覆盖：

- `test_pipeline_run_id_rejects_stale_events_and_keeps_current_merge`：旧 run 事件、缺失 run_id 事件被拒绝（不改角色/轮次）；当前 run 事件正常合并。
- `test_pipeline_completion_and_outputs_are_scoped_to_the_current_run`：旧 run 的 finish/输出被拒绝，当前 run 正常落库。
- `test_legacy_pipeline_without_run_id_reads_and_upgrades_on_next_run`：旧数据无 `run_id` 可读可继续旧格式合并；新 run 开始后旧格式事件不再能改当前 run。
- `test_begin_prep_accepts_run_scope_for_pipeline_progress`：prep 运行标识可传递。
- `test_concurrent_writing_sse_rejects_stale_run_progress`：两条并发 SSE 启动两次 run，后者（B）成为当前 run 后，前者（A）迟到的角色进度与输出物被拒绝；最终 pipeline 为 B 的 run_id / initial / outputs，A 的 draft 保持 pending。旧测试 `test_concurrent_writing_sse_merges_pipeline_progress` 固化了“两个并发不同 run 的进度互相合并”的旧行为，S-533 明确要求禁止，已改写为当前契约并保留并发场景；**同一 run 内的多角色顺序合并仍由现有单 run pipeline 测试与 `_update_pipeline` 保证**，不属于回退。

### 2.3 旧数据兼容

- 旧 `writing_pipeline` 无 `run_id`：`normalize_pipeline` 得 `''`，读取/history 正常；在尚未有 run_id 时旧格式（无 run_id）事件仍可合并。下一次 `begin_writing` 写入新 run_id 后，无 run_id 或不同 run_id 的事件被拒绝。
- 旧 meta 中的其他顶层键（例如 `external_key`、历史业务字段）由 `update_meta` 的 dict 合并保留，不会被 prep/pipeline 写回覆盖。
- 未新增任何迁移；不清空、不重建既有会话。
- W-05 的“损坏/非对象 meta_json 告警、隔离原值、拒绝覆盖”不在本步；当前对损坏/非对象 meta 的处理保持原行为（读为 `{}` 后由 update_meta 写回新对象），这是下一步 W-05 的范围。

### 2.4 复核补充：confirm / readiness 回填绑定到本次 run

复核指出的缺口已确认并修复：

- 路径：`stream_events` 的 `prep_mode == 'confirm'` 分支调用 `_stream_writing`。A 的写作 runner 抛 `ProductWritingReadinessError` 时，`_stream_writing` 已生成 A 的 `pipeline_run_id` 并写入 pipeline；随后 confirm 分支的 `finally` 调用 `prep.reopen_after_readiness` 把 prep 状态退回 `awaiting_confirm`，返回后再执行外层 `_update_pipeline(conversation['uuid'], lambda cur: apply_prep_result(cur, view))`。
- 竞态：`reopen_after_readiness` 持久化 `awaiting_confirm` 之后、外层 `_update_pipeline` 之前存在事件循环调度窗口；此时新 run B 可以 `confirm` 并 `begin_writing`。修复前外层 `_update_pipeline` 没带 `run_id`，会用 `apply_prep_result` 把 B 的 pipeline 改回 `awaiting_confirm` 并重排角色/状态，直接违反“旧 run 事件被拒绝”。
- 修复（`webchat.py` confirm 分支）：
  - 新增 `confirm_run_id`，只从本次 `_stream_writing` 的**第一条** `pipeline` 事件捕获。该事件由本次 `begin_writing` 直接生成，`pipeline['run_id']` 就是 A 自己的运行标识；旧 run 被拒绝后 `_update_pipeline` 可能返回当前 B 的 pipeline，因此不能取最后一条事件的 `run_id`。
  - readiness 回填的 `_update_pipeline(..., run_id=confirm_run_id)` 在 store 的统一 `update_meta` 回调内校验当前 pipeline 的 `run_id`；不匹配时忽略写回并保留 B 的 pipeline。若无法确定本次 `confirm_run_id`，则不写 pipeline，避免无守卫回填。
- 回归：
  - `test_readiness_backfill_cannot_overwrite_pipeline_of_newer_run`：真实 ProductConversationStore + 真实 prep 服务；A readiness 回填的 `reopen_after_readiness` 持久化后暂时停住，B 经 `stream_events` 正常 confirm + `begin_writing` 并阻塞在 runner；放行 A 后断言 B 的 `run_id`/`status=writing`/角色状态完全不变，再放行 B 断言 B 正常完成且 prep 为 `completed`。修复前失败，修复后通过。
  - `test_readiness_backfill_still_reopens_its_own_run`：单 run 正常 readiness 失败仍把本次 run 的 pipeline 退回 `awaiting_confirm`，`run_id` 保持 A 自身、prep 清理 `_confirm_retry`，并发出 `writing_prep` 事件；修复前后均通过。

### 2.5 与 S-533 的边界：旧 run 的 run_end / 助手消息

- S-533 的验收口径是会话 meta 单写者、pipeline 事件/状态带 `run_id`、**旧 run 的事件不能覆盖当前 pipeline**。本次修复的 readiness 外层 `apply_prep_result` 正是会覆盖当前 pipeline 的旧 run 回填，因此属于本步。
- 旧 run 的 `run_end` 是它自己 SSE 流末尾的事件，不写入共享 pipeline/meta；助手消息通过 `append_message` 追加到 transcript（带写入时结果自带的 `run_id`），也不会修改当前 pipeline。两者不构成“覆盖当前 pipeline”，因此**不在本次改动范围**，未改其语义。若后续要禁止迟到的旧 run 追加助手消息、或取消/隔离旧 run，需要另立条目。
- 另记未改的相邻边界：confirm 非 readiness 分支的 `prep.finish(..., pipeline=latest_pipeline)` 仍可能拿到被拒绝后返回的当前 B pipeline，属于 prep 状态回填（非 pipeline 状态写入）的 run 隔离问题；本步按复核范围未改，留待后续条目评估。

## 3. 改动文件

源码：

- `kb-next/src/langbot/pkg/product/conversations.py`
- `kb-next/src/langbot/pkg/product/writing_prep.py`
- `kb-next/src/langbot/pkg/product/writing_pipeline.py`
- `kb-next/src/langbot/pkg/product/webchat.py`

测试：

- 新增 `kb-next/tests/product/test_writing_meta_coordination.py`
- 更新 `kb-next/tests/product/test_webchat.py`（并发测试按 S-533 新契约改写；fake `_Conversations` 补 `update_meta`）
- 为既有 fake store 补 `update_meta`（测试替身兼容新单一入口）：`test_writing_prep.py`、`test_writing_prep_route.py`、`test_writing_switch.py`、`test_writing_tasks.py`、`test_need_brief.py`、`test_skill_auto_install.py`、`test_step13_models.py`

证据：

- `docs/evidence/audit-fix-S511-S560/W-04/OPENING-CARD.md`
- `test-red.txt`、`readiness-red.txt`、`readiness-green.txt`、`targeted-green.txt`、`writing-regression.txt`、`ruff.txt`、`full-check.txt`、`README.md`

主代理复核后已统一更新状态并本地提交；未推送、未重启服务、未改配置/NAS/版本/发布。

## 4. 风险 / 未决

1. 单写者锁仅在 store 实例内、单进程 asyncio 事件循环有效；多个进程/worker 或外部直接写 `product_conversations.meta_json` 不在保证范围。若未来改为多 worker/多进程写同一数据库，需要数据库级 CAS/版本列或进程外锁，超出 W-04 边界。
2. `ProductConversationStore.update(meta=...)` 仍保留为兼容 API，并已套同一会话锁；它仍可能被调用方以旧的整个 meta 快照覆盖，因此生产写入约定是只通过 `update_meta`。测试已用 spy 断言 W-04 相关写路径全部走 `update_meta`；后续新增 meta 写者必须使用同一入口。
3. `apply_writing_event` 在当前 `run_id` 为空时仍接受旧格式（无 run_id）事件以兼容旧数据/旧测试；新 run 一旦开始即强制校验。若旧版本客户端长期不升级且绕过 webchat 的新 token 直接向 pipeline 写入，需另立兼容/下线任务。
4. prep 自身的跨次访谈状态仍沿用其 `_locks` 串行化；本步只修 meta 键级互不覆盖与 run 隔离，不改 prep 访谈轮次/失败回滚（W-06）。
5. 旧测试 `test_concurrent_writing_sse_merges_pipeline_progress` 的旧跨 run 合并语义被 S-533 有意改变；证据已保留并发场景和失败样例（旧断言要求 A 的 draft 与 B 的 initial 同时 completed，新断言要求 A 被拒绝）。若主代理认为该旧测试属于“必须保留的历史契约”，需确认 S-533 与 A-46 的取舍后再调整，本步按审计条目和验收判据“旧 run 事件被拒绝”执行。
