# W-07 / S-511 证据说明：换包后旧 profile/plan/evidence 失效并按新路线重建，确认与运行同源

范围：仅 W-07 / S-511。未做其他审计项；未改服务/NAS/配置/版本/发布，未提交。改动前 HEAD `bb70ba47`，唯一开发分支 `sync-055`，工作区干净。

## 1. 先红后绿结果

- `test-red.txt`：修复前先运行新增回归（首版 11 个用例实例）
  - **9 failed, 2 passed**（exit 1）
  - 失败形态：确认前/写后换到 `lunwen + writing-task` 后 `profile_id` 仍为 `notice`、`need_brief.genre` 仍为 `gongwen/通知`、`brief.doc_type` 仍为 `通知`，旧 `plan.sections=[{title:'事项'}]` 与旧 `plan_text` / 旧 `evidence` 原样保留；A2/A3 未按新包重算；webchat confirm payload 仍带旧 profile/plan。
  - 通过的 2 个是旧任务 guard：未改选时 gongwen 不重算、无 `route_plan` 旧会话仍可确认。
  - 红后补充了「确认时拒绝修复前已落库的 profile/route 错配，同选择重新调整可修复」用例；最终新增文件共 10 个测试函数（2 个参数化，共 12 个用例实例）。
- `targeted-green.txt`：修复后定向运行（9 个文件，含 12 个 W-07 用例实例与既有 switch/prep/tasks/readiness/webchat/need_brief）
  - **128 passed, 10 warnings**（exit 0）
- `writing-regression.txt`：写作核心契约回归（writing、quality、review、prompt_contract、multi_skill、readiness、route、switch、switch_contract）
  - **102 passed, 14 warnings**（exit 0）
- `ruff.txt`：`ruff check src/langbot/pkg/product/writing_prep.py tests/product/test_writing_switch_contract.py tests/product/test_writing_switch.py tests/product/test_writing_prep_route.py tests/product/test_webchat.py`
  - **All checks passed!**（exit 0）
- `full-check.txt`：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`
  - **1249 passed, 15 warnings + 103 passed, 7 warnings**（exit 0；W-06 后基线 1237+103，新增本步 12 个用例实例）
- 补充：`pytest tests/product -q` → **799 passed, 14 warnings**（exit 0）。

## 2. 改动文件

源码：

- `kb-next/src/langbot/pkg/product/writing_prep.py`
  - 新增路线技能集合指纹 `_route_skill_signature`（角色/id/revision/digest/task/roles/kb_scope/preferred_sources；排序后比较）与文种解析 `_route_writing_genre`；
  - 新增 `_select_route_profile` / `ProductWritingPrepService._apply_route_profile` / `_apply_route_task_fields` / `_route_profile_mismatch` / `_rebuild_route_contract`；
  - `adjust_route`、`request_switch`（未写正文确认前分支）、`decide_switch`（rewrite/keep 落库前）接入重建；
  - `confirm` 增加同源校验：当前具体文种档案与 `route_plan` 的文体家族冲突时拒绝并提示重新调整（`default`/`promo`/`polish` 为通用档案，不误拒；无 `route_plan` 旧会话跳过）。
  - 未改 API 路径/函数签名/状态名/文件格式/数据库 schema；未改 A1–A8 门禁、技能确认后冻结、版本与历史保留语义。

测试：

- 新增 `kb-next/tests/product/test_writing_switch_contract.py`（10 个测试函数 / 12 个用例实例；真实 `ProductWritingPrepService` + 真实 `ProductWebChatService` confirm 流与真实 `ProductWebChatService._stream_writing` 捕获 runner 请求）。
- 更新既有测试以适配新契约（仅补模型替身，未删断言）：
  - `kb-next/tests/product/test_writing_switch.py`：`_service` 增加 A2/A3 角色替身（旧断言全保留）；
  - `kb-next/tests/product/test_writing_prep_route.py`：`test_manual_adjust_can_add_remove_replace_and_rejects_bad_choices` 增加 `_call_agent` 替身；技能路由 `no_model` 断言仍保留；
  - `kb-next/tests/product/test_webchat.py`：`test_prep_route_api_adjusts_before_confirm_and_lists_options` 增加 `_call_agent` 替身（该夹具新旧路线技能集合确实不同，按新契约需重算）。

证据：

- `docs/evidence/audit-fix-S511-S560/W-07/README.md`
- `docs/evidence/audit-fix-S511-S560/W-07/test-red.txt`
- `docs/evidence/audit-fix-S511-S560/W-07/targeted-green.txt`
- `docs/evidence/audit-fix-S511-S560/W-07/writing-regression.txt`
- `docs/evidence/audit-fix-S511-S560/W-07/ruff.txt`
- `docs/evidence/audit-fix-S511-S560/W-07/full-check.txt`

## 3. 核心设计

### 3.1 什么时候让旧契约失效

`_route_skill_signature` 把 `route_plan.skills` 的生效集合编码为排序后的指纹（角色、id、revision、digest、task、roles、kb_scope、preferred_sources）。**任一文体/领域/任务包增删改**都算换包，而不只是写作技能 id 变化：只增删领域包时 A3 的 `retrieval_scope` 也会变化，不能沿用旧 evidence。技能集合相同（含顺序不同）且不存在 profile/route 错配时不重算，保持原确认卡与普通 gongwen 行为。

### 3.2 profile / need_brief.genre / brief 的重算

- 从新 `route_plan` 的 `writing` 角色技能解析文种家族与文种名（`gongwen`→gongwen/公文，`lunwen`→lunwen/论文，`fangan`→fangan/方案，`guifan`→guifan/标准，等）。
- 当前 profile 与目标文种同家族（如 `notice` 属 gongwen 家族）时保留当前具体子文种；跨家族时按新路线确定性重选：
  - 有专用档案的家族（fangan→`plan`、guifan→`standard`、promo→`promo`）选对应档案；
  - gongwen 家族优先具体文种，否则用原始任务文本关键词匹配（如“通知”→`notice`），无匹配落 `default`；
  - **论文等无专用档案的家族显式落 `default`**。`default` 的 `sections=[]`，运行时 `prepare_case` 会用确认的 `plan.sections`，不再被旧 `notice` 的四节覆盖。这里必须写显式 `profile_id='default'`，不能留空，否则运行时会按旧任务文本重新选出 `notice`。
- `profile_id`、`profile`、`profile_name`、`need_brief.genre`（新家族 id/名称）与 `brief.doc_type`（新文种名；`default` 用新路线文种名如“论文”）同步更新。`brief` 的 task/audience/purpose/长度等用户需求不被抹掉，只替换与旧包绑定的文种字段。
- `polish` 是通用档案，不绑定旧文种，换包时保留（但其 plan/evidence 仍会按新路线重算）。

### 3.3 plan / evidence / plan_text：即时重算或确定性重建

- 同任务（write/revise）且路线变化：调用现有 `_plan_and_evidence` 即时重跑 A2（revise 仅 A2，write 并行 A2+A3），使用更新后的 profile/brief/need_brief 与新 `route_plan`（evidence 的 `retrieval_scope` 来自新路线）；随后重新 `_render_plan_text`。**不是只清空**：重算成功后才一起写入 `plan/evidence/plan_text`。
- 任务包变化（如 write→review、review→revise）：沿用既有口径走确定性 `_task_fallback_plan`，不调 A2/A3 模型，确认卡展示新任务标题/按钮且运行任务类型一致。
- review/polish 不重跑模型，使用确定性空计划；其旧章节同样被替换。
- 确认前失败（`adjust_route`/`request_switch`）：重建异常时不 `_persist`，旧 state（route/profile/plan/evidence/status）原样保留，返回可重试的 `ProductWritingPrepError`；再次调整可成功。
- 写后失败（`decide_switch`）：在内存中算好归档快照、新版本号与新契约，只有重建成功后才 `_persist`；模型失败时**不归档旧版本、不清 pending、不清空旧正文**，状态与 `switch_pending` 原样保留，可对同一 pending 重试 rewrite/keep。
- 写后 `request_switch` 未选择前只登记 `switch_pending`（含校验后的新 `route_plan`），不改当前 state、不调重算模型；`decide_switch('cancel')` 行为不变。
- `rewrite` 与 `keep` 成功后都拥有新 profile/plan/evidence/plan_text/route_plan/skills；`keep` 只额外把旧正文放入 `base_draft`，不沿用旧 plan/evidence。归档进 `versions` 的快照在切换前生成，仍保存旧 `route_plan/plan/evidence/skills/brief/body` 旧契约。

### 3.4 确认与运行同源

- `confirm` 对 `route_plan` 有文种家族且当前 profile 是具体旧文种档案、两者冲突的已落库状态明确拒绝（提示重新调整技能）；调整同一技能集合也会因 profile 错配触发修复重算，不会卡死。
- 确认冻结的仍是同一份 `state.route_plan`；webchat confirm 组装的 `prep_payload`（`brief/plan/evidence/profile_id/skill/need_brief/task_type/route_plan/skills/route_version/base_draft/review_context`）与 `_stream_writing` 的 `profile` 都取自同一 state，不再从旧 `route_plan` 重新推导出旧档案。
- 回归测试直接捕获 `webchat.stream_events(..., prep_action='confirm')` 交给 `writing_runner` 的真实 `request['profile']/['prep']/['skill']`，断言与切换后的 state、冻结后的 `route_plan`（含 `frozen=True`）完全一致。

## 4. 测试覆盖（`test_writing_switch_contract.py`）

- 确认前 `request_switch` / `adjust_route`（参数化）：gongwen+notice+旧节“事项”→ lunwen+writing-task；断言 profile=default、`need_brief.genre=lunwen/论文`、`brief.doc_type=论文`、plan 无“事项”且为新 A2 输出、evidence 新、`plan_text` 新、A2/A3 都被调用且 A2 的上下文已是新 profile/brief；随后 `confirm` 的 profile/plan/evidence/route_plan/skills 与切换结果一致且冻结。
- 写后 `rewrite`/`keep`（参数化）：先 `request_switch` 只登记 pending（未调模型、原 state/route/plan/body/version 均不变），再 `decide_switch`；断言两者均有新 profile/plan/evidence/plan_text，keep 仅有 `base_draft` 为旧正文，归档旧版仍为旧 route/plan/skills/body。
- 写后重建失败：A3 抛错时 `decide_switch` 失败，旧版未归档、`versions=[]`、`version_no=1`、`body_written=True`、旧正文/旧 route/plan/pending 原样保留；重试成功只归档一次并进入新确认。
- 确认前重建失败：A2 抛错时 state 不变、可重试；重试成功后新契约生效。
- 只增删领域包（gongwen 不变）：`adjust_route` 仍触发 A2+A3，旧 evidence/plan 被替换，profile/文种保持 notice/通知。
- 未改选的普通 gongwen：不调 A2/A3、profile/plan/evidence 均不变。
- 确认前改任务包 write→review：不调模型，确定性计划替换旧 write 方案，confirm 任务类型/plan 同源。
- 无 `route_plan` 旧会话：confirm 不重算、不报错，沿用旧状态。
- 修复前已落库的 profile/route 错配状态：confirm 拒绝且不进入 writing；对同一技能集合 `adjust_route` 触发修复重算后 confirm 成功。
- webchat confirm 端到端：真实 `ProductWebChatService` + `ProductWritingPrepService` 调整后 confirm，捕获 runner 请求断言 `request.profile` 与 `prep.profile_id/plan/evidence/route_plan/skills/brief` 同源且无旧“事项”。
- 既有回归：`test_writing_switch.py` 全部保留通过（确认前、写后 pending 刷新、rewrite/keep/cancel guard、历史版本、case draft 等）；`test_writing_prep_route.py`、`test_writing_readiness.py`、`test_writing_tasks.py`（含 review→revise keep）、`test_writing_prep.py`、`test_writing_prep_rollback.py`、`test_webchat.py`、`test_need_brief.py` 全部通过；全仓 `tests/product` 799 passed。

## 5. 遗留风险与待决

- 换包重算 `_plan_and_evidence` 使用 `materials=[]`（会话资料区 `material_sid` 仍会读取）；原请求 body 里临时传入、从未持久化的 `materials` 不会在换包重算时自动带回。若后续需要 100% 复现原 plan 输入，应另行评估把材料引用纳入 prep state（本步未扩 schema）。
- 未改 `run_message` 初次 A1+路由后的 profile 重选逻辑（涉及 promo 对外介绍切换，超出本 W-07 范围）；若用户首条消息显式选择的技能包与首轮文本启发式选出的具体档案（如文本含“通知”却选论文）冲突，当前 `confirm` 会明确拒绝并要求重新调整技能，而不是静默按旧档案运行。建议后续单独评估首轮路由后的档案对齐。
- 换包后 `state.plan_text` 与运行 payload 已更新，但既有聊天记录里上次 assistant plan 消息不会删除/改写（无消息更新接口，前端是否即时刷新不在本步契约测试范围）；若 UI 仍缓存旧 plan 消息，需前端/后续 UI 项处理，不伪改历史。
- 换包重算为进程内同步等待 A2/A3（持会话锁），失败不落盘可重试；没有新增后台任务/队列/接口。未改 W-08（成稿前失败后 body_written）、W-28（writing_pipeline 清理）等其他审计项。
- 确认前调整与写后选择若路线无 `writing` 角色（如手工移除文种包/路由错误兜底），不会凭空改 profile；旧任务无 `route_plan` 保持原路径。
