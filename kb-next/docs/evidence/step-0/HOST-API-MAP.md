# 第 0 步 Host API 映射（原型实测）

- 上游：LangBot v4.12.3（`df40f3d9e209f8bd3f2ad08bc26d296103fa6da8`）
- 内核：`plugins/Runner/LocalAgent` 0.2.22
- 日期：2026-12-19
- 用途：给第 6 步（原生 Runner 收编）一份按真实调用点整理的清单；不是最终接口设计。

## 1. 主循环实际用到的 Host 能力

| 能力 | LocalAgent 调用点 | 第 0 步实现 | 第 6 步目标 |
|---|---|---|---|
| 模型（非流式） | `LangBotModelAdapter.invoke_turn` → `api.invoke_llm` / `invoke_llm_with_usage` | `NativeHostAPI` 调 `ScriptedModel` 或 `DeepSeekModel` | LangBot 模型服务 + 备用模型/推理档位/token 计数 |
| 模型（流式） | `LangBotModelAdapter.stream_turn` → `api.invoke_llm_stream` | 返回进程内异步生成器；真实模型仅测非流式，流式由确定性桩验证 | `invoke_llm_stream` 接到 LangBot 模型服务 |
| 工具执行 | `LangBotToolExecutor.execute` → `api.call_tool` | 进程内 `kb_search` 函数（查 `kb-next-dev/step-0/data/kb.json`） | ToolManager + Host 工具源；26 工具 |
| 工具 schema | `AgentLoop` 的 `tools: list[LLMTool]`，走 `api.invoke_llm*` 的 `funcs` | 直接构造 `LLMTool` + JSON Schema | ToolManager 目录解析与授权 |
| 上下文/历史 | `AgentLoop` 的消息集合 + `LangBotContextHooks` + `ContextCompactor` | 真实 `ContextCompactor` + `CharTokenCounter`；见第 3 节 | TranscriptStore 历史分页 + LangBot 配置的分词器/压缩 |
| 运行取消 | 第 0 步用 asyncio task cancel；上游 `DefaultRunner` 用 `RunInterruptChecker` → `api.run_get` | `task.cancel()` | `RunLedgerStore` + `AgentRunOrchestrator` 的取消/租约 |
| 并发 | 每个会话独立 `AgentLoop` / `NativeHostAPI` | 两个 loop `asyncio.gather` 实测 | 宿主按 run/session 隔离，共享服务线程安全 |
| 流式输出 | `AgentLoop` 的 `model_update` 事件（上游 `LangBotModelAdapter` 产出的跨 turn 累积快照） | 记录快照并断言 | 产品 SSE 转换到旧事件语义（见第 2 节） |

## 2. 第 0 步发现、第 6/7 步必须处理的点

1. **SDK 类型的导入副作用不是 RPC。**
   - `from pkg.agent_core import ...` 会加载 `langbot_plugin.api.proxies.runner`，从而传递加载 `langbot_plugin.runtime.*` 模块。
   - 这不等于启动 Plugin Runtime。第 0 步 guard 实测：`RunnerAPIProxy` 实例化 0、`WebSocketConnection` 初始化 0、子进程 0、本地 8765/8766/8767 连接 0。
   - 第 6 步复制源码时，可把只用于类型标注的 `RunnerAPIProxy` import 改成 `TYPE_CHECKING`，减少 runtime 传递加载；但这不是第 0 步通过的前提，不能把“模块被加载”偷换成“发生了 RPC”。

2. **主循环的流式更新是跨 turn 累积快照，不是可直接下发的 delta。**
   - 实测：先发工具调用前文本“我先查一下知识库。”，工具后的最终 assistant 文本只有答案；但 `message_update`（最终 turn）的末次快照是“我先查一下知识库。”+答案。
   - 来源是 `AgentLoop` 的 `visible_prefix` 累积，再由 `LangBotModelAdapter` 前缀到 chunk。
   - 第 7 步映射旧 SSE（`text_delta`）时必须在产品胶水层转换为“本 turn/本消息的增量”，不能把整个快照当 `text_delta` 直接发给旧前端。

3. **非流式真实模型需要 `invoke_llm_with_usage` 或可归一化的返回。**
   - `LangBotModelAdapter.invoke_turn` 优先用 `api.invoke_llm_with_usage`，否则用 `invoke_llm`。
   - 我们的 Host API 两个都实现：前者返回 `{"message": ..., "usage": ...}`，后者直接返回 `Message`；已验证真实 DeepSeek 两轮（工具前/工具后）走通。

4. **工具结果以 `Message(role="tool")` 进入历史。**
   - `LangBotToolExecutor.finalize` 负责把工具返回值变成 tool message；`tool_call_id` 必须与 assistant 的 `ToolCall.id` 对齐。
   - 实测第二轮实际送给模型的消息角色为 `system,user,assistant,user,assistant,tool`；工具结果在压缩场景下仍保留在第二轮。

5. **`DefaultRunner` 的取消/账本/Box/历史能力第 0 步没有搬。**
   - 第 0 步只证明核心 `AgentLoop` 可在进程内运行、取消、并发和调用工具；完整 Host API、账本、历史页、附件、Box、steering 是第 6 步/G2 的必验项。

## 3. 上下文预算实测口径

- 使用上游 `ContextCompactor` + `ContextBudget(800/50/400/100)`，自定义 `CharTokenCounter`（不是产品 tokenizer）。
- 首轮原始历史含 400 字旧 user + 400 字旧 assistant；压缩后送给模型的是 `system, assistant(summary), user`，旧历史被替换成 summary，当前用户消息保留；tool result 在第二轮保留。
- `ContextCompactor` 的 `ContextTokenCounterRequiredError` 说明第 6 步必须接上 LangBot 的真实 token counter；不能用字符估算冒充生产配置。

## 4. 上游调用点索引

| 内容 | 文件 |
|---|---|
| 主循环、事件、Hook | `plugins/Runner/LocalAgent/pkg/agent_core/loop.py` |
| 模型/工具适配与 Host API 调用 | `plugins/Runner/LocalAgent/pkg/agent_core/langbot.py` |
| 模型调用/流式归一 | `plugins/Runner/LocalAgent/pkg/model_calling.py` |
| 上下文预算与压缩 | `plugins/Runner/LocalAgent/pkg/context_pipeline.py` |
| 真实 Runner 的取消/超时/结果协议 | `plugins/Runner/LocalAgent/components/runner/default.py` |
| 事件/结果类型 | `plugins/Runner/LocalAgent/pkg/agent_core/types.py` |

## 5. 第 6 步工作假设（尚未实现）

- `NativeHostAPI` 应实现或复用 `RunnerAPIProxy` 的语义子集，但**不构造 RPC 代理**。
- 模型/工具/历史/账本/Box 的权限与校验逻辑尽量复用现有 `agent_pull_actions.py`、`agent_state_actions.py`、`plugin/handler.py` 中的共享实现，避免原生 Runner 另造一套。
- 第 0 步的 `NativeHostAPI` 仅是 duck-typed 原型，不是第 6 步的接口承诺。
