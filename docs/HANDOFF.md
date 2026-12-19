# 知识中枢 · kb-next 交接单

更新时间：**2026-12-19 18:45**（产品版本 0.1.0-dev.1；第 7 步通过，标签 `handoff-lead-20261219-1845`）

## 当前状态

- **第 7 步通过（意图路由与 Web 对话入口）**：`ProductRouter`、`ProductWebChatService`、`product_conversations`（Alembic `0074_product_conversations`）、默认对话助手 `知识中枢对话助手`、隐藏本地 owner、产品路由 Workflow `知识中枢路由（默认）` 和 `product.intent.classify` / `product.conversation.ensure` 产品 operation 已接入 LangBot boot。
- 独立复验最终 `verdict=pass`：F-1–F-8 与后续 F-1R/F-6R 全部关闭，无新增 findings；完整记录见 `docs/evidence/step-7/review.md`。
- `./scripts/check.sh` exit 0：**602 passed** + **53 passed**；ruff All checks passed。定向 `pytest`（product + execution query scope）**50 passed**；`tools/smoke_webchat.py --json` **27/27 checks** 全真；同一临时根二次 boot 仍 27/27（路由 Workflow 标记/图校验复用通过）；第 6 步 V4 入口 `tools/smoke_native_agent.py --no-plugin-runtime` 复跑 `RESULT PASS`（26/26）。
- 旧 `rag-stack` 0.0.109 仍在生产运行；本步未改旧业务代码/数据/服务/入口，未打 fpk，未推镜像。
- 本步边界：真实默认写作 Workflow 归第 8 步；默认对话助手真实 DeepSeek 模型注入归第 13 步；自动 Skill 注入/资料绑定分别归第 9/14 步；微信 Bot 绑定与真实频道收发归第 15 步（S-206/S-207/S-218）。

## 本步交付（第 7 步）

| 项 | 结果 |
|---|---|
| 路由 | `src/langbot/pkg/product/router.py` + `routing.json`：复用 `kb_core.writing.intent`，写/聊模糊默认 chat；命令先识别；仅对旧规则漏掉的「写一篇/写一段」加保守覆盖，问知识不误判。 |
| 会话 | `ProductConversationStore` + `product_conversations` 表；`material_sid` 默认同 uuid；渠道 `ensure_external` 用 workspace/source/external_key 的 uuid5 顺序幂等；并发主键冲突重读并转明确 400。 |
| Web 入口 | `POST /api/chat/session`、`GET /api/chat/sessions`、`GET /api/chat/history`、`POST /api/chat/stream` 挂到 LangBot Quart 应用；chat 通过 `AgentService.debug_agent` 调 `AgentRunOrchestrator`，writing 调注入的 `writing_runner`。 |
| SSE | 累计快照经 `append_snapshot()` 转增量；回退/工具轮前缀/最终尾部对账；异常、Runner 主动取消和命令都补 `error`/`run_end`；`file` 事件带 `path/name/kind/artifact_id`，在 `run_end` 前发。 |
| 对话助手 | 启动创建/复用 `知识中枢对话助手`：内置 Runner `builtin:knowledgehub/LocalAgent/default`、`chat_assistant.md` 提示词、25 个工具且默认不含 `doc_long_write`、`box-enabled=false`。 |
| 隐藏主体 | 首次启动创建 `local-service@knowledgehub.invalid` 隐藏 owner（随机密码只用于哈希后丢弃，不打印/不落配置）；产品请求使用 ACCOUNT+owner 的 `RequestContext`。 |
| 渠道路由 | `product.intent.classify`、`product.conversation.ensure` 注册到 ApplicationAPI；默认路由 Workflow `ensure → route → chat/writing/else`，chat 的 `call` 传 `conversation_id={{ ensure.result.uuid }}`；描述带 `route=v1`，复用前校验标记与 `validate_graph`。 |
| 测试/证据 | `tests/product/test_intent_routing.py`（20 条路由用例）、`tests/product/test_webchat.py`、`tests/product/test_product_conversations.py`、`tests/native_agent/test_execution_query_conversation_scope.py`、`tools/smoke_webchat.py`；证据 `docs/evidence/step-7/`。 |

## 本步实测修掉的缺陷

- **S-204**：旧 `writing_v2.intent` 漏「写一篇」；在 `routing.json` 加保守 writing 覆盖规则，问法防误判，补 20 条用例。
- **S-205**：产品请求最初用 SYSTEM 主体，创建路由 Workflow 时无法授权；新增隐藏本地 ACCOUNT owner 主体。
- **S-208（F-1）**：累计流式快照被当增量，重复文本；`append_snapshot()` 差分 + 回退/尾部对账 + `run_end` 延后。
- **S-209（F-2）**：路由 Workflow 的 `ensure` uuid 未传给 chat Agent，transcript 写到平台 id；`call` 增加 `conversation_id` 并在 `run_agent` 覆盖。
- **S-210（F-3）**：chat 缺 `file` 事件；Query 携带 conversation_id、`debug_agent` 返回 `host_tool_files`、Web 发 `file`。
- **S-211（F-4）**：并发 `ensure` 主键冲突；处理 IntegrityError 重读并加启动锁。
- **S-212（F-5）**：20k/100k 长度上限不一致；统一 20k 且 HTTP 先 400。
- **S-213（F-6）**：`create_session` 忽略客户端显式 id；安全长度校验后传入 ensure。
- **S-214（F-7）**：同名旧路由 Workflow 被静默复用；`route=v1` 标记 + 图校验，不一致 fail-closed。
- **S-215（F-8）**：Runner 主动 `CancelledError` 无终止帧；区分消费端取消并补 `error + run_end`。
- **S-216（F-1R）**：最终文本 `.strip()` 与未 strip 的流式文本比对，工具前缀+尾随换行时会重复最终回答；改为原始文本比对，仅 strip 判空。
- **S-217（F-6R）**：显式 id 跨 workspace 主键冲突返回 500；转为 `ProductConversationError` 并按 400 处理。
- 逐条见 `docs/ISSUES.md`（S-204–S-218）。

## 当前已知 / 偏差

- **S-206**：真实默认写作 Workflow 与路由 Workflow 写作分支归第 8 步；微信 Bot 绑定/真实频道收发归第 15 步。
- **S-207**：默认对话助手真实 DeepSeek 模型注入归第 13 步；第 7 步 chat SSE 用替身验证，第 6 步已用真实模型验证 Runner/工具链路。
- **S-218**：自动 Skill 注入目前只有 `skill_provider` 接口（Skill 资产第 9 步迁入）；产品资料区/`/api/chat/file` 下载归第 14/16 步；真实频道 `call` 节点执行级 transcript 用例建议第 15 步补。
- `/api/chat/file` 本步未挂；`file` 事件和 `ProductFileService` 登记已就绪。
- 同名但缺 `route=v1` 标记的旧路由 Workflow 会 fail-closed，不静默沿用；需按产品升级流程重建。
- **S-194**：`doc_read` 图片 OCR 仍缺 `ocr_engine`；待后续资料/知识入口迁移或降级文案。
- `kb_core.model_port` 仍为空：`/api/ask` 为抽取式降级；`doc_revise`/`doc_long_write` 需模型，第 13 步恢复。
- 旧后台解析/向量化 worker 未迁入；`kb_ingest` 只落收件箱。
- 第 9 步 Skill/模板/规则/profile 原文件未迁；第 10/11 步前 `/api/v1/*`、`/mcp` 仍未清退。
- F-6 Box：HostAPI Box 方法仍由测试替身覆盖；真实 Box 会话/导出待后续步骤补。
- 第 4 步边界仍有效：产品核心同进程初始化 `kb_core`、停 8766 可用、无 8765/8766 自调用。

## 下一步

**第 8 步：默认写作 Workflow** —— 5 角色（起草/初审/详审/终审/修订）+ 强制自检 + 有界两轮 + 产品 gate/deliver operation + 文件交付；把真实 `writing_runner` 注入 `ProductWebChatService`，并更新路由 Workflow 的写作分支。验收以 `docs/施工计划-第二步智能体改版.md` 与手册 v1.2 第 8 章为准。
