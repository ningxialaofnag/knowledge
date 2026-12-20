# 第 7 步验收证据：意图路由与 Web 对话入口

- 时间：2026-12-19
- 范围：手册 v1.2 第 7 章 / 施工计划第 7 步
- 结论：本步入口、路由、会话、SSE、默认对话助手和路由 Workflow 通过；独立复验最终 `verdict=pass`（见 `review.md`）。

本步按计划在第 8/9/13/14/15/16 步完成的真实写作 Workflow、Skill 注入、DeepSeek 模型、资料/文件下载、微信绑定和用户壳，在文末“边界”逐项列明，不算作本步已交付。

## 交付

| 项 | 结果 |
|---|---|
| 路由 | `product/router.py` + `routing.json`：复用 `kb_core.writing.intent`，写/聊模糊默认 chat；命令先识别；仅对旧规则漏掉的“写一篇/写一段”加保守覆盖，问知识不命中。 |
| 会话 | `product_conversations` 表（Alembic `0074_product_conversations`）+ `ProductConversationStore`；`material_sid` 默认同 uuid；`ensure_external` 用 workspace/source/external_key 的 uuid5 保证渠道幂等；冲突重读/跨 workspace 冲突转 400。 |
| Web 入口 | `ProductWebChatService` 接到 `BuildAppStage` 的 `ap.product_web_chat`，在 LangBot Quart 应用上挂 `/api/chat/session|sessions|history|stream`；chat 走 `AgentService.debug_agent`（AgentRunOrchestrator + 内置 Runner），writing 走注入的 `writing_runner`；异常和 Runner 主动取消都补 `error` + `run_end`。 |
| SSE 映射 | 累计快照用 `append_snapshot()` 只发新增后缀；短快照回退不回发；工具轮前缀/换 turn/final 尾部做重叠对账；`run_end` 延后到文本、文件、usage 之后；`host_tool_files` 映射为 `file`（含 `artifact_id`）。 |
| 默认助手 | 启动时创建/复用 `知识中枢对话助手`：内置 Runner `builtin:knowledgehub/LocalAgent/default`、`chat_assistant.md` 提示词、25 个工具且默认不含 `doc_long_write`、`box-enabled=false`。 |
| 路由 Workflow | 启动时创建/复用 `知识中枢路由（默认）`：`ensure`（`product.conversation.ensure`）→ `route`（`product.intent.classify`）→ chat 分支 `call` 默认助手（`conversation_id={{ ensure.result.uuid }}`）/ writing 分支（第 8 步接入）；描述带 `route=v1`，复用前校验标记和图。 |
| 隐藏主体 | 首次启动创建 `local-service@knowledgehub.invalid` 隐藏 owner 账号（随机密码仅用于哈希后丢弃，不打印/不落配置）；产品请求用 ACCOUNT owner `RequestContext`。 |
| 证据 | `smoke.json`、`check.txt`、`pytest.txt`、`reuse-boot1.json`、`reuse-boot2.json`、`v4-regression.txt`、`review.md`。 |

## 命令与结果

| 命令 | 结果 |
|---|---|
| `./scripts/check.sh` | exit 0；ruff `All checks passed!`；`tests/product + tests/native_agent` **602 passed**；`tests/kb_core + tests/legacy` **53 passed**。 |
| `pytest tests/product/test_intent_routing.py tests/product/test_webchat.py tests/product/test_product_conversations.py tests/native_agent/test_execution_query_conversation_scope.py -q` | **50 passed**（`pytest.txt`）。 |
| `python tools/smoke_webchat.py --json` | `pass=true`、`boot_ok=true`、**27/27 checks**；真实 boot、真实 `product_conversations`/`transcript`，chat/writing 运行器用替身验证协议与 SSE（`smoke.json`）。 |
| 同一临时根连续两次 `smoke_webchat.py` | 两次均 `pass=true`、27/27 checks；第二次复用已存在的默认助手/路由 Workflow，校验 `route=v1` 标记和图（`reuse-boot1.json`、`reuse-boot2.json`）。 |
| `python tools/smoke_native_agent.py --no-plugin-runtime` | 本步改动后复跑 `RESULT PASS`（26/26 断言；Runner/模型/工具真实链路无回归，`v4-regression.txt`）。 |

## 验收对照

- **20 条路由用例**：`tests/product/test_intent_routing.py` 覆盖普通问答 5、资料检索 5、成稿 5、改稿 3、闲聊/命令 2；另加写/聊模糊、问法防误判、附件不触发、配置覆盖与非法配置。
- **chat 流式**：`smoke_webchat` 两次真实 HTTP `/api/chat/stream` 都收到 `text_delta` 和唯一的 `run_end`；累计快照不重复（`chat_joined_text_not_duplicated=true`）；两次对话 transcript 为 `user/assistant/user/assistant`。
- **writing 进度**：`smoke_webchat` 用替身写作运行器验证 `role_progress`、`file`、`text`、`run_end`，并验证 transcript 恰好 `user/assistant` 各一次；真实写作 Workflow 归第 8 步（S-206）。
- **会话可续**：同一 `session_id` 连续两轮，`GET /api/chat/history` 返回两条 user/assistant 对；`sessions` 列表可见。
- **渠道路由**：`product.intent.classify` / `product.conversation.ensure` 已注册并经 `application_api` 实际调用；`ensure` 对同 external_key 顺序幂等，返回 `source=wechat kind=channel`；路由 Workflow 校验通过并绑定 `conversation_id`。真实微信 Bot 绑定/发送归第 15 步（S-206）。
- **默认对话助手**：boot 后实际创建；`allowed_tools` 25 项，`doc_long_write` 不在其中；runner 为内置 LocalAgent；提示词来自文件。

## 独立复验

`step7-verifier` 做了一轮只读复验、一轮修复后复核和一轮 F-1R/F-6R 复核。首轮发现 F-1（累计快照当增量）等 8 项，修复后复核发现 F-1R（过滤最终文本空白导致重复）等 2 项；最终 `verdict=pass`，无新增 findings。详见 `review.md`。

## 边界（不在本步声称完成）

- S-206：真实默认写作 Workflow / 路由 Workflow 写作分支归第 8 步；微信 Bot 绑定和真实频道收发归第 15 步。
- S-207：默认对话助手的真实 DeepSeek 模型注入归第 13 步。
- S-218：自动 Skill 注入接口保留到第 9 步；产品资料区/文件下载归第 14/16 步；真实频道 `call` 节点的执行级 transcript 用例建议第 15 步补。
- `/api/chat/file` 下载 API 本步未挂；`file` 事件已按旧契约发出（含 `artifact_id`），文件登记走 `ProductFileService`。
- 同名但缺 `route=v1` 标记的旧路由 Workflow 会 fail-closed 并报“由产品升级流程重建”；当前开发/临时根无此旧图。
