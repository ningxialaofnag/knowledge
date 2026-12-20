# 第 6 步 NativeHostAPI 证据（t2 / host-api）

- 日期：2026-12-19
- 上游：LangBot v4.12.3（`df40f3d9e209f8bd3f2ad08bc26d296103fa6da8`），LocalAgent 0.2.22
- 依据：`docs/开发手册-知识中枢重大改版-v1.2-评审稿.md` 6.4；`docs/evidence/step-0/HOST-API-MAP.md`；上游 LocalAgent `pkg/agent_core/langbot.py`、`model_calling.py`、`context_pipeline.py`、`box.py`、`components/runner/default.py`
- 结论：`NativeHostAPI` 已按 run 冻结 grants 直连核心服务，覆盖 LocalAgent 实际调用的 Host API 子集；不构造 Plugin Runtime 代理、不调用 Runner RPC。`tests/native_agent/test_host_api.py` **12 passed**；`./scripts/check.sh` **exit 0**（538 + 53 passed）。

## 1. 交付文件

| 文件 | 说明 |
|---|---|
| `src/langbot/pkg/agent/native/host_api.py` | 主实现：`NativeHostAPI(ap, ctx, *, execution_context=None)`、`build_host_api(ap, ctx, *, execution_context=None)`、异常类 |
| `src/langbot/pkg/agent/runner/host_services.py` | 原生与插件 action 共用的无 RPC 适配层：模型调用、token 计数、run Query 构造、历史后缀计数、入站附件读取、异常类 |
| `tests/native_agent/test_host_api.py` | 12 项定向测试（临时 SQLite/临时数据根、fake 模型/工具/Box/Artifact、0 RPC 与 0 8765/8766 断言） |
| `src/langbot/pkg/plugin/handler.py` | 仅两处共享逻辑：`count_history_suffix`/`MAX_TOKEN_HISTORY_MESSAGES` 改为从 `host_services` 导入；冻结工具来源校验接受源 `host`（Host 工具实际目录来源） |
| `docs/evidence/step-6/host-api.md` | 本文件 |

## 2. 构造与接口（已与 kernel 对齐）

```python
from langbot.pkg.agent.native.host_api import NativeHostAPI, build_host_api

api = NativeHostAPI(ap, ctx, execution_context=execution_context)
api = build_host_api(ap, ctx)          # kernel 的 NativeAgentRunner 默认工厂
```

- `ctx` 接受 SDK `RunnerContext` 或可直接校验的 payload dict；`RunnerContext._api` 绑定到同一实例后，`ctx.bind_box/export_box_files/import_box_attachments/reply_files/read_input_attachment*` 自动走本实现，没有第二套上下文。
- 每 run 新建实例；`execution_context` 缺省时从 run session 的 `execution_query._execution_context` 解析（orchestrator 在注册 session 前已写入）。脱离 Host session 的单元测试可显式传入。
- 异常：`HostAPIPermissionDenied(PermissionError)`、`HostAPIUnavailableError(HostAPIError)`、`HostAPIDeadlineExceeded(HostAPIError)`（`code="deadline_exceeded"`）、`HostAPIError`；kernel 以类名/PermissionError 识别权限拒绝。
- 返回类型对齐 SDK 纯数据类型：模型返回 `Message`/`MessageChunk`；`invoke_llm_with_usage` 返回 `{"message": Message, "usage": dict|None}`；Box 方法返回 `BoxStatus/BoxSession/BoxBinding/BoxFile`；附件返回 `InputAttachmentData/InputAttachmentChunk`；历史/账本/状态/steering 返回协议字段 dict（steering 读取 `items`/`acknowledged`）。

## 3. 能力覆盖与核心服务映射

### 3.1 资源与权限

| 方法 | 实现 | 校验 |
|---|---|---|
| `get_allowed_models/tools/knowledge_bases` | 返回 `ctx.resources` 的深拷贝 | run 冻结 grants；调用方修改返回值不影响授权 |
| `get_llm_models/list_tools/list_knowledge_bases` | 从冻结 grants 投影 | 只列 `call`/`list` 操作被授予的项 |
| 模型/工具/KB 每次调用 | 校验 `ctx.resources` 的 id 与 operations；若 run session 存在，再用 `AgentRunSessionRegistry.is_resource_allowed` 校验 `authorization.authorized_ids/authorized_operations` | 任一拒绝即 `HostAPIPermissionDenied`；不复制一套权限规则 |
| 会话能力 | `get_prompt/history_*/run_get/state_*/steering_*/box/输出/入站附件` 通过 `plugin.agent_run_support._validate_agent_run_session` 校验 run 会话与 `available_apis` 能力 | 与插件 action 共用；session 缺失为 `HostAPIUnavailableError`，能力未开为 `HostAPIPermissionDenied` |

### 3.2 模型

- `invoke_llm` / `invoke_llm_with_usage`：`capabilities.llm_model`（Workspace 归属校验）→ `model_with_reasoning_level`（推理档位，不改共享实体）→ `capabilities.invoke_llm`（内部 `merge_model_extra_args(llm_policy=True)`）→ 从 Query 读取 provider 写入的 `_llm_usage`。`funcs` 仅在模型具备 `func_call` 能力时下发，与插件 `INVOKE_LLM` 一致；是否剥离思考内容由 `remove_think` 参数控制。
- `invoke_llm_stream` / `invoke_llm_stream_events`：直连 `model.provider.invoke_llm_stream`，事件形状与插件 `INVOKE_LLM_STREAM` 相同（`{"chunk": chunk_dump}`，结束后 `{"usage": ...}`）；`invoke_llm_stream` 只产出 `MessageChunk`，流式消耗与 LocalAgent 的 `StreamingModelCaller` 兼容。
- `count_tokens` / `count_tokens_with_suffix` / `find_history_suffix`：使用模型 `provider.requester.count_tokens`（真实 tokenizer），复用 `refresh_model_images`；后缀/历史预算语义对齐插件 `COUNT_TOKENS`。provider 不支持计数时显式 `HostAPIUnavailableError`，不静默估算。
- 备用模型顺序：`get_allowed_models()` 保持资源原始顺序；LocalAgent 的 `parse_model_config` + 首响应前 fallback 逻辑继续使用它。每个候选仍单独经过 Host 的模型授权校验。

### 3.3 工具

- `get_tool_detail`：`ToolManager.get_tool_detail(ToolExecutionContext(execution_context=..., run_session=session), name, source_ref=...)`。
- `call_tool`：按 run session 冻结的 `source`/`source_id` 取 `source_ref`，再 `ToolManager.execute_func_call(...)`。Host 工具直接执行，平台工具经 `execute_platform_tool`，第三方插件工具仅在其工具被授权时走既有插件路径（测试不启用）。
- **共享校验修复**：`_validate_frozen_tool_source_identity` 原先只接受 `builtin/native/skill/plugin/mcp/platform`，但 Host 工具目录来源是 `host`（`toolmgr.get_tool_catalog`），会导致 Host 工具被误判为非法来源。已在 `handler.py` 增加 `source == "host" and source_id is None`；该改动同时修复插件 action 与原生路径，测试用 `kb_search` 验证 `source_ref == {"source": "host", "source_id": None}`。

### 3.4 历史 / 运行 / 状态 / steering / prompt

- `history_page` / `history_search`：`TranscriptStore(ap.persistence_mgr.get_db_engine())`；会话归属用 `_resolve_run_conversation`，范围过滤用 `_run_scope_filters`，图片引用刷新用 `refresh_history_items`，与 `agent_pull_actions.py` 同一实现。
- `run_get`：`RunLedgerStore.get_run`；同 run 自读带 Workspace 过滤，目标 run 用 `_authorize_target_run` 校验；返回字段含 `cancel_requested_at/status`，LocalAgent `RunInterruptChecker` 可据此取消。
- `state_get/state_set/state_delete/state_list`：`PersistentStateStore`；scope 策略与 scope key 复用 `_resolve_state_scope`；value JSON/大小校验仍在 store。
- `steering_pull/steering_ack`：`AgentRunSessionRegistry.pull_steering/ack_steering` + `EventLogStore` 的 claim/ack 持久化与审计事件，逻辑与 `agent_state_actions.py` 一致；`claim=True` 时逐个落库，失败显式报错。
- `get_prompt`：复用 session 的 `execution_query.prompt`、`PREPROCESSED_SYSTEM_CONTEXT` 与 `prompt_extensions`，不另写 Agent 提示词配置。

### 3.5 Box / 附件 / 输出

- `get_box_status/list_boxes/acquire_box/bind_box/import_box_attachments/export_box_files`：`RunnerBoxService(ap.box_service)`，`query` 即 run session 的 `execution_query`（`_box_binding`、`_managed_box_turn`、`_agent_box_turn` 等 run 状态与插件路径共用）。未配置 Box 服务时抛 `HostAPIUnavailableError`，不返回假成功。
- `register_run_output/read_run_file/commit_run_files`：`output_files` 的同一组函数（`ArtifactService` + 运行输出句柄/锁/预算）；`run_outputs`、`box` 能力按插件 `box_actions.py` 的规则校验（`read_run_file/commit_run_files` 允许二者任一）。
- `reply_files`：`exported_message` + `resolve_platform_api_call` + `execute_platform_tool` + `authorize_output_delivery`/`mark_exported_files`，持 run 输出锁，与插件 `call_run_platform_api` 的 `file_ids` 路径一致。
- `read_input_attachment/read_input_attachment_chunk/read_input_attachment_content`：`input_spool`、`input_media`、`artifact_service`（上传 Artifact 读取/首次渲染物化）、`storage.artifact_reader.read_artifact_content`；内容预算与 chunk 校验对齐 `input_attachment_actions.py`。

### 3.6 其他

- `retrieve_knowledge`：`rag_mgr.get_knowledge_base_by_uuid` + KB `retrieve`，settings 带会话/机器人/发送者；与 `RETRIEVE_KNOWLEDGE_BASE` 权重校验共用 `_validate_resource` 与 session 能力。
- `invoke_rerank`：`capabilities.rerank_model` + `capabilities.invoke_rerank`（`rerank` 操作授权）。
- `workspace`：`call/call_selected/list` 直接用 run session 冻结的 `workspace_operations` 构造 `RequestContext`，调用 `api.application.granted_operations.call/list_granted`，不依赖插件安装上下文；未授予的操作返回 `permission_denied`。
- `request_interaction`：按 session 的 interactions 授权、平台 bot 与 orchestrator `interaction_manager` 执行；`call_tool("request_interaction", ...)` 仍经 ToolManager 的平台工具路径。

## 4. 未能复用的点与原因

1. **插件 action 闭包**（`agent_pull_actions.py`、`agent_state_actions.py`、`runner_actions.py`、`box_actions.py`、`handler.py`）：action 函数绑定 `RuntimeConnectionHandler`、`ActionContext`、`caller_plugin_identity` 并返回 `ActionResponse`；原生路径没有 RPC 连接/插件身份。可独立的部分已抽到 `host_services.py` 或被直接复用（校验、取范围、transcript/ledger/state/event store、`RunnerBoxService`、`output_files`、`platform_tools`、`capabilities`）。其余方法在本文件中以同样的 store/helper 组合实现，未复制权限判定（权限仍走 `AgentRunSessionRegistry`/`_validate_agent_run_session`）。
2. **`count_history_suffix`**：原为 `handler.py` 顶层私有函数，已移到 `host_services.py`，插件 `COUNT_TOKENS` 与原生 `find_history_suffix` 共用同一实现。
3. **`input_attachment_actions.py`**：该文件不在本任务允许修改范围，无法把闭包主体抽出；其附件读取主体在 `host_services.read_input_attachment_for_run` 中按同一流程实现（spool、Artifact、渲染、预算），并复用同一批底层函数。
4. **插件工具 RPC 路径**：`call_tool` 经 `ToolManager` 执行；第三方插件工具由 `ToolManager` 的既有 loader 处理，本实现不直接调用插件 RPC。测试只授予 Host 工具，验证主链路不触达插件运行时。

## 5. 测试与断言

测试文件：`tests/native_agent/test_host_api.py`（12 项）

- 临时根：SQLite 建在 pytest `tmp_path`；未写生产 `data/` 或知识数据根；测试进程由 `tests/conftest.py` 固定 `KB_TEST_ROOT` 到临时目录。
- fake 模型：脚本 provider 返回 `Message`/流式 `MessageChunk`/工具调用；token 计数用 fake requester。
- **0 次插件 RPC**：`_RpcTripwire` 放在 `ap.plugin_connector`，任何属性调用都会记录并抛出 `AssertionError`；相关测试断言 `app.plugin_connector.calls == []`。NativeHostAPI 本身不引用 `plugin_connector`。
- **0 次 8765/8766**：autouse fixture 包裹 `socket.socket.connect`，对 `127.0.0.1/localhost/::1` 的 `8765/8766` 直接 `AssertionError`；另有断言记录列表为空。
- 覆盖项：冻结资源与复制隔离；模型非流式/usage/流式/token 计数/后缀/历史预算/权限拒绝/provider 不支持计数；工具详情/调用/source_ref/未授权/loader 失败；历史分页/搜索/越权会话；run_get；state_set/get/越权 scope；steering claim+ack；prompt；Box status/acquire/bind/import/export；register/read/commit run output 与幂等重试；输入附件 bytes/chunk/render/能力关闭；KB 检索与越权 KB；`build_host_api`；以及 `NativeAgentRunner` 端到端（模型→`kb_search`→工具结果→`final answer`，无插件 RPC）。

命令与结果：

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next
.venv/bin/python -m pytest tests/native_agent/test_host_api.py -q
# 12 passed

.venv/bin/python -m ruff check tests/native_agent/test_host_api.py \
  src/langbot/pkg/agent/native/host_api.py src/langbot/pkg/agent/runner/host_services.py
# All checks passed!

./scripts/check.sh
# exit 0；pytest product+native_agent: 538 passed；pytest kb_core+legacy: 53 passed；
# compileall / ruff / check_no_flask / check_no_cloud 全过

grep -RInE 'RunnerAPIProxy|plugin_connector|PluginRuntimeConnector|proxies\.runner|run_runner' \
  src/langbot/pkg/agent/native --include='*.py' | grep -v '/localagent/'
# 无输出
```

## 6. 未验证 / 交接

1. **真实 Box/Artifact/平台适配器**：单测用 fake BoxService/ArtifactService/平台数据；真实 Box Runtime 与平台发送属 G2 真实冒烟（t4）。`get_box_status` 等直接调用 `RunnerBoxService`，参数与插件 action 相同。
2. **真实模型**：单测用脚本 provider；真实 DeepSeek、备用模型切换、推理档位由 G2 真实冒烟验证（`capabilities`/`model_with_reasoning_level` 为 LangBot 现有路径）。
3. **`reply_files` / `request_interaction`**：已接 `platform_tools`/interaction_manager，但定向测试未覆盖平台适配器真实回传；G2 若有文件回复场景需按 `resolve_platform_api_call` 的冻结授权检查平台工具授权。
4. **`get_prompt`**：依赖 orchestrator 把 `prompt_get` 置为 true；否则 LocalAgent 按既有逻辑回退静态 prompt，本实现不改变该行为。
5. **共享校验扩展**：`handler.py` 接受 `host` 来源的改动影响插件 action 的 Host 工具授权（由“误拒”变“正常授权”），属于第 6 步主链路必需；如队长希望拆分提交，可单独列一条“Host 工具冻结来源校验修复”。
