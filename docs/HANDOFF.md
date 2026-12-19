# 知识中枢 · kb-next 交接单

更新时间：**2026-12-19 20:16**（产品版本 0.1.0-dev.1；第 8 步通过，标签 `handoff-lead-20261219-2016`）

## 当前状态

- **第 8 步通过（默认写作 Workflow）**：`builtin/workflows/writing.json`、`builtin/prompts/*.md`、`builtin/writing_profiles/*.json`、`src/langbot/pkg/product/writing.py`、`src/langbot/pkg/api/application/writing_operations.py` 已接入；Web 写作分支使用真实 `writing_runner`，路由 Workflow 写作分支 `call` 默认写作 Workflow。
- 真实模型 V5 通过：`v5-pass.json`（5 次真实调用、1 轮直通、5 个交付物含修订历史、`all_pass=true`）、`v5-fail.json`（10 次真实调用、2 轮、`all_pass=false`、未通过报告）与 `v5-route.json`（路由 Workflow 写作分支，case/产物绑同一产品会话，10 次真实调用）。证据见 `docs/evidence/step-8/`。
- `./scripts/check.sh` exit 0：**616 passed** + **53 passed**；ruff All checks passed。第 7 步冒烟 `tools/smoke_webchat.py --json` 29/29 回归通过（路由 marker 现为 `route=v2`）。
- 第 8 步独立复核见 `docs/evidence/step-8/review.md`。
- 旧 `rag-stack` 0.0.109 仍在生产运行；本步未改旧业务代码/数据/服务/入口，未打 fpk，未推镜像。
- 本步边界：真实 ArtifactService 字节/文件下载归第 14/16 步；微信文件实发归第 15 步；Skill 自动注入归第 9 步；模型体系与默认对话助手真实 DeepSeek 归第 13 步；用户壳 `/writing` 与系统设置页面归第 16/17 步。

## 本步交付（第 8 步）

| 项 | 结果 |
|---|---|
| 默认流程 | `prepare → draft → selfcheck → gate.draft → 初审 → 详审 → 终审 → gate → pack → reply`；第一轮不全通过才进入第二轮（第二轮重新 selfcheck + gate.draft）；第二轮仍不通过走 `pack_fail`；无回环。`【小节】` 内部标记由 pack 清理。 |
| 5 角色 | 起草/初审/详审/终审/修订独立 Agent 节点；统一 `deliver=collect`、`use_history=false`；角色不写用户 transcript。初审/详审/终审只读，修订是唯一改正文的角色。 |
| 提示词 | 5 个角色提示词落在 `builtin/prompts/`；创建时种子到 Workflow 节点 `instructions` 和 Agent runner prompt。 |
| profile | 10 个 `builtin/writing_profiles/*.json`（minutes/notice/request/report/plan/summary/standard/review/polish/default）；保留 sections/min_chars/must/max_marked_ratio/draft_extra/review_focus/final_checks；`max_rounds` 硬上限 2，且支持 profile 设 1。 |
| 强制自检 | 确定性 `audit()` + 当前工作区模型补「应写而未写」判据；结果写入 case 并进入后续角色；模型失败只退回确定性结果。 |
| 门禁 | `product.writing.prepare/selfcheck/gate.draft/gate.review/revise.collect/gate.final/pack.pass/pack.fail` 已注册；<200 字硬拦（`draft_short` 直接到 `pack_fail`）；初审/详审的状态由产品计算、丢弃模型自报 status；终审 `needs_revision` 不得包装通过；`all_pass` 同时要求初审/详审/终审；初审/终审必须带合法 `issues`/`items` 数组，缺字段不 fail-open；固定骨架校验拒绝删改 selfcheck/门禁/角色/连接。 |
| 预算 | `workflow/flow.py` 运行预算默认 3600 秒、硬上限 7200，支持 `KB_WORKFLOW_RUN_TIMEOUT_SECONDS`/runtime 覆盖；Agent 节点超时默认 1800 秒、支持单角色配置；等待人工不计入预算的既有语义保留。 |
| 文件交付 | `reply`/`send` 支持 `{type:file, artifact_id}`；`pack.pass` 生成定稿 docx、核查表 xlsx、待确认清单 md、素材索引 md、修订历史 md 并登记；`pack.fail` 生成未通过说明、未通过稿、核查表，按真实失败阶段（起草/初审详审/终审）写明；文件名/摘要明确不带「定稿」。Web 发 `file` SSE。 |
| Web 分支 | `ProductWebChatService._stream_writing` 默认接 `ProductWritingService.run`；发 `role_progress`（含角色/轮次/开始结束/耗时）、`file`、`text`、`run_end`；transcript 恰好 user/assistant。长 SSE 不再被 Quart 60 秒整响超时截断。 |
| 路由 | `ROUTE_WORKFLOW_VERSION=2`；写作分支改为 `call` 默认写作 Workflow（`deliver=reply`，同时传 `conversation_id={{ ensure.result.uuid }}`）；子流程 case/产物绑产品会话，自检模型补检默认走工作区模型；已保存 `route=v1` 做受控原位升级，无标记/未知版本仍 fail-closed。 |
| 角色配置 | `GET /api/writing/roles`、`PATCH /api/writing/roles/<role>` 可读写提示词/模型/工具/超时；默认运行只补缺失模型，不覆盖已配置的逐角色模型；请求的 `writing_model_uuid` 仅本次覆盖。 |
| 执行记录 | V5 执行记录含节点 input/output/起止时间；pass 16 步、fail 27 步；`draft` 有正文输出。 |
| 测试/证据 | `tests/product/test_writing.py`（12 项）、`tools/smoke_writing.py`、`tools/smoke_writing_route.py`；证据 `docs/evidence/step-8/`（pass/fail/route 三份真实模型结果）。 |

## 本步实测修掉的缺陷

- **S-219**：`ap.product_writing` 未挂，V5 首次真跑 `prepare` 报「产品写作服务尚未初始化」；已挂到 `ProductWebChatService` 构造。
- **S-220**：`pack_case` 的 `success` 是关键字专用，workflow operation 报 `Application operation failed`；已支持从 payload 取 `success`。
- **S-221**：`reply`/`send` 不支持 file 部件；已新增 `{type:file, artifact_id}`，并按 `ProductFileService` 记录构造 `File`。
- **S-222**：Quart 默认 60 秒 `RESPONSE_TIMEOUT` 截断真实写作 SSE；已对 `/api/chat/stream` 设置 `response.timeout=None`。
- **S-223**：writing 分支内部 `CancelledError` 直接静默结束；已按 chat 分支同口径转 `error + run_end`。
- **S-224**：默认路由 Workflow 写作分支仍是第 7 步占位；已升级 `route=v2`，并对 `route=v1` 受控原位升级。
- **S-225**：角色模型在接口里为空且默认模型会覆盖逐角色模型；已改为只补缺失并写回，显式本次覆盖不改存储。
- **S-226**：强制自检的模型调用因 `kb_core.model_port` 为空被静默跳过；已用当前工作区模型直接补检，失败才退回确定性结果。
- **S-227**：审稿角色把 `【小节】` 当正式格式判 fail；三类审稿提示词明确它由打包阶段清理，最多 warn；只以任务/配置/素材为依据。
- **S-228**：V5 `real_model_called` 阈值与轮数不一致；已按 4 角色 + 1 次自检模型补检 = 5 次。
- **S-229**：profile `max_rounds=1` 仍进入修订；已加 `can_revise/should_revise` 和 `round1_pass.fail -> pack_fail`。
- **S-230**：写作 case 目录多拼一层 `product`；已改为 `<LANGBOT_DATA_ROOT>/writing/cases`。
- **S-231**：file 部件导入写成 `...product.files`，V5 失败路径报 `No module named 'langbot.product'`；已改为 `..product.files`。
- **S-232（F-1）**：路由 Workflow 写作分支只传 text，子流程无模型/会话；已扩展 `call` 透传 `conversation_id` 到 workflow 子流程，prepare 用 `trigger.chat_id`/默认模型兜底，case 与产物绑产品会话。
- **S-233（F-2）**：审查/终审 JSON 缺 `issues`/`items` 时 fail-open；已改为严格数组校验，缺字段/类型错记 `parse_error` 并 blocking fail。
- **S-234（F-3）**：`pack.pass` 把运行记录写进旧知识数据根 `KB_DATA_ROOT`；已给 `pack()` 增加 `run_root`，产品写 `LANGBOT_DATA_ROOT/writing/runs`，并清理本轮在 dev KB 根产生的记录；V5 断言旧 KB 根无新增文件。
- **S-235（F-4）**：`pack_fail` 一律写「终审未通过」；已按实际阶段（起草<200/初审详审/终审/流程）写结论与摘要。
- **S-236（F-5）**：起草门禁的 warns 被丢弃、修订后旧 gate_failed/missing_sections 残留；已持久化 `gate_warns`、第二轮重新 `gate_draft2`、修订时先清旧门禁状态，warns 进待确认清单。
- **S-237（F-6）**：第二轮初审仍用第一轮 `gate_draft` 摘要；已新增 `gate_draft2` 并改为引用第二轮门禁/自检结果。
- **S-238（F-7）**：交付缺历史版本；已生成 `修订历史.md`（两轮正文 + changes）并随 `reply_pass` 交付，共 5 件。
- **S-240（F-9）**：默认写作 Workflow 复用只校验 marker/语法，删 gate 仍可复用；已加固定骨架节点/边/角色/operation 校验，并补负例。
- 逐条见 `docs/ISSUES.md`（S-219–S-241）。

## 当前已知 / 偏差

- **S-206** 的默认写作 Workflow 部分已关闭；微信 Bot 绑定/真实频道收发仍归第 15 步。
- **S-207**：默认对话助手真实 DeepSeek 模型注入归第 13 步；第 8 步只写 workflow 角色使用工作区模型，不改默认对话助手。
- **S-218**：Skill 自动注入归第 9 步；产品资料区/`/api/chat/file` 下载归第 14/16 步。
- 文件 `reply` 现在从 `ProductFileService` 的本地路径读字节；真实 `ArtifactService` 内容寻址与下载 API 归第 14 步。
- 角色配置 API 已可用，但“设置→智能体→流程与角色”页面归第 17B 步；当前只能通过 API 编辑。
- `kb_core.model_port` 仍为空；第 13 步仍要接 LangBot 模型桥，供 `/api/ask`、`doc_revise`、`doc_long_write` 等旧核心能力使用。写作自检的模型调用已在第 8 步直接接 LangBot 模型。
- 运行/Agent 超时暂以 `KB_WORKFLOW_RUN_TIMEOUT_SECONDS` / `KB_WORKFLOW_AGENT_TIMEOUT_SECONDS` 和角色 API 的 `timeout_seconds` 生效；`product.workspace.*` 的 `product_settings` 字段归属与设置页归第 12B/17B 步。
- 旧后台解析/向量化 worker 未迁入；`kb_ingest` 只落收件箱。
- 旧 `rag-stack` 0.0.109 生产未动；未打 fpk、未推镜像。

## 下一步

**第 9 步：内置 Skill、模板、规则、profile 迁入** —— 11 个内置 Skill + 用户 Skill `21世纪资本论`、8 个 doc 模板、10 个 write profile（第 8 步已落盘，待第 9 步统一验收）、提示词/规则迁移；`seed_builtin.py` 发布到产品 Skill 仓库；旧 id 别名可读；`doc_rules`/`skill_*` 通过；G3 门禁。验收以 `docs/施工计划-第二步智能体改版.md` 与手册 v1.2 第 9 章为准。
