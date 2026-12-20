# 第 6 步接线证据（t3 / integration）

- 日期：2026-12-19
- 依赖：t1 `kernel`（`NativeAgentRunner`）、t2 `host-api`（`NativeHostAPI`/`build_host_api`）；证据 `kernel.md`、`host-api.md`
- 结论：内置 LocalAgent Runner 已接入产品。默认对话 Agent、默认 Pipeline、新 Chat 的 `configure_local_agent` 均使用 `builtin:knowledgehub/LocalAgent/default`；Plugin Runtime 禁用（或已退出/重连中）时默认 Agent 仍可用；`RunnerInvoker` 对内置 Runner 直接调用 `NativeAgentRunner`，不经过 `plugin_connector.run_runner`，插件 Runner 路径保持不变。定向测试 **11 passed**；`tests/native_agent` **471 passed**；`./scripts/check.sh` **exit 0**（549 + 53 passed）。

## 1. 改动点

| 文件 | 说明 |
|---|---|
| `src/langbot/pkg/agent/native/descriptor.py`（新增） | 内置 Runner descriptor：`id=builtin:knowledgehub/LocalAgent/default`，`source='builtin'`，`plugin_author='knowledgehub'`、`plugin_name='LocalAgent'`、`runner_name='default'`；`label`/`description`/`config`/`capabilities` 从 `localagent/components/runner/default.yaml` 复制（中英 label：Local Agent / 本地 Agent；21 项 config）；`permissions` 只保留 Host 资源最小集（models `count_tokens/invoke/stream/rerank`、tools `detail/call`、knowledge_bases `list/retrieve`、history `page`、interactions `request`），显式清空 `events`/`storage`，不包含 `workspace_operations`/MCP；每次返回深拷贝，避免调用方修改共享 schema。 |
| `src/langbot/pkg/agent/runner/id.py` | `parse_runner_id`/`format_runner_id` 支持 `builtin:`；新增 `BUILTIN_LOCAL_AGENT_RUNNER_ID`、`LEGACY_LOCAL_AGENT_RUNNER_ID`、`BUILTIN_RUNNER_ALIASES`、`canonical_runner_id`、`is_builtin_runner_id`。 |
| `src/langbot/pkg/agent/runner/descriptor.py` | `RunnerDescriptor.source` 扩展为 `Literal['plugin','builtin']`；新增 `is_builtin()`；`is_local_agent()` 识别内置 id 与 `knowledgehub/LocalAgent`。 |
| `src/langbot/pkg/agent/runner/registry.py` | `list_runners()`/`refresh()` 始终合并内置 descriptor（置顶），插件运行时禁用时仍返回；`get()` 命中内置 id 直接返回，不解析 Workspace、不调用插件运行时、不等待插件；旧 `plugin:langbot-team/LocalAgent/default` 经 `canonical_runner_id` 映射为内置 id 返回；插件发现到的旧 id descriptor 不再作为第二个 Runner 列出；`bound_plugins` 过滤不会过滤掉内置 Runner；Plugin Runtime 已启用但未连接（`PluginRuntimeNotConnectedError`）时列表退化为内置 Runner 且不写入缓存，重连后恢复插件 Runner。 |
| `src/langbot/pkg/agent/runner/invoker.py` | `invoke(descriptor, context, *, execution_context=None)`：`descriptor.source == 'builtin'` 时构造 `NativeAgentRunner(ap, host_api_factory=...)` 并调用 `invoke(context)`；有 `execution_context` 时通过工厂传给 `build_host_api(ap, ctx, execution_context=...)`。内置路径不检查插件开关、不访问 `plugin_connector`；插件路径（`plugin_connector.run_runner`、插件禁用报错）保持原样。 |
| `src/langbot/pkg/agent/runner/orchestrator.py` | 内置 Runner 跳过 `resource_builder.installation_for_run()`（无插件安装授权可收窄资源）；主调用链把 `execution_context` 传给 `RunnerInvoker.invoke`；`_invoke_runner` 兼容委托同步支持该参数。 |
| `src/langbot/pkg/agent/runner/config_resolver.py` | 旧 `local-agent` 预 4.11 名称的迁移目标指向内置 id；Runner ID 校验错误提示支持 `builtin:` 与 `plugin:` 两种格式。 |
| `src/langbot/pkg/api/http/service/agent.py` | `_get_default_agent_config` 优先内置 Runner；列表中没有内置 Runner（含无插件 Runner、registry 为空）时追加内置 descriptor，不返回空配置。 |
| `src/langbot/pkg/api/http/service/pipeline.py` | `get_default_pipeline_config` 优先/回退内置 Runner；`configure_local_agent` 写入内置 id；若旧配置只有 `plugin:langbot-team/LocalAgent/default` 的值，则沿用其 `runner_config` 设置（模型 fallback、reasoning、remove-think、box-enabled 等）再覆盖 model/prompt/knowledge-bases。 |
| `src/langbot/pkg/api/http/service/workflow_builder.py` | `LOCAL_AGENT` 改为内置 id；`default_agent` 找不到内置 Runner 时直接使用内置 descriptor，不再要求安装 `langbot-team/LocalAgent`。 |
| `tests/product/test_native_runner_wiring.py`（新增） | 10 项：descriptor 与 YAML 一致性/权限裁剪；id 解析与别名；插件禁用时列表与查询（0 插件调用）；插件启用时内置合并与旧 id 去重；运行时未连接时退化与重连恢复；Invoker 内置分流与 execution_context 传递；插件路径不变；默认 Agent 配置；默认 Pipeline/Workflow Agent；`configure_local_agent` 写入内置 id 并继承旧设置。 |
| `tests/native_agent/test_g2_smoke.py`（新增） | 1 项端到端冒烟：插件运行时禁用 + 脚本模型 + `kb_search`，见第 3 节。 |

未改动：`src/langbot/pkg/core/app.py`、`src/langbot/pkg/core/stages/build_app.py`（注册表在 `RunnerRegistry` 内无条件合并内置 descriptor，无需启动期注册）；未删除 LocalAgent 源码/配置，未启用 Plugin Runtime，未改第三方面板/React，未改 `default_config.py`（其通过 `registry.get()` 已可读取内置 descriptor）。

## 2. 默认切换与兼容说明

- **新默认**：新 Agent / 默认对话 Agent / 默认 Pipeline / 新 Chat 的 `configure_local_agent` 均写 `builtin:knowledgehub/LocalAgent/default`；`pipeline` 与 `agent` 的 `runner_config` 使用同一内置 id 作为 key。
- **旧 id 别名**：`plugin:langbot-team/LocalAgent/default` 仅作迁移兼容别名：`RunnerRegistry.get()` 返回内置 descriptor（`descriptor.id` 为内置 id）；`RunnerConfigResolver` 将 pre-4.11 的 `local-agent` 迁移目标指向内置 id。插件侧 LocalAgent 源码与配置保留，插件运行时启用且安装了 LocalAgent 时，其旧 id descriptor 不会重复出现在 `list_runners()` 中。
- **旧配置兼容**：已持久化的 `runner.id = plugin:langbot-team/LocalAgent/default` 仍可通过别名加载，`runner_config` 中旧 key 的值由 `binding.runner_config` 按旧 runner_id 读取；`configure_local_agent` 会把这些设置迁移到内置 id 下。存储行不会自动改写为内置 id（读取时映射，避免隐式批量迁移）。
- **插件回退**：非内置 descriptor（`source='plugin'`）的 `RunnerInvoker` 路径、插件禁用报错、`plugin_connector.run_runner` 调用完全未变；`ResourceBuilder.installation_for_run` 仅对插件 Runner 调用。
- **运行时不依赖**：`get()` 内置 id 不触发 `require_workspace_context`/`wait_for_runner_plugin`；`list_runners()` 在 `is_enable_plugin=false` 时只返回内置 Runner，在插件运行时未连接时也返回内置 Runner（不缓存降级快照）。

## 3. 端到端命令与结果

### 3.1 定向测试

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next
.venv/bin/python -m pytest tests/product/test_native_runner_wiring.py tests/native_agent/test_g2_smoke.py -q
# 11 passed, 10 warnings in 3.58s

.venv/bin/ruff check tests/product/test_native_runner_wiring.py tests/native_agent/test_g2_smoke.py \
  src/langbot/pkg/agent/native/descriptor.py
# All checks passed!
```

### 3.2 禁用 Plugin Runtime 的脚本模型端到端对话

测试：`tests/native_agent/test_g2_smoke.py::test_default_agent_runs_native_runner_and_kb_search_with_plugin_runtime_disabled`

链路与断言（无真实 HTTP 服务、无 8765/8766、无插件 RPC）：

1. `_DisabledPluginRuntime`（`is_enable_plugin=False`，仅允许 `require_workspace_context`，其他属性一律抛错并记录）→ `RunnerRegistry.list_runners()` 仅返回 `builtin:knowledgehub/LocalAgent/default`；`get(内置 id)` 与 `get(旧 plugin id 别名)` 返回内置 descriptor。
2. `AgentService._get_default_agent_config()` → `runner.id` 为内置 id，`runner_config` 含内置 key 及 schema 默认值（`model/prompt/...`）。
3. `RunnerInvoker.invoke(descriptor, payload, execution_context=EXECUTION_CONTEXT)` → `NativeAgentRunner` → `NativeHostAPI`（`build_host_api(..., execution_context=...)`）→ 脚本模型。
4. 脚本模型第 1 次返回 `kb_search` 工具调用；`NativeHostAPI.call_tool` 经 `ToolManager.execute_func_call` 以 `source_ref={"source":"host","source_id":None}` 执行；第 2 次模型返回 `final answer`。
5. 输出帧包含 `tool.call.started`、`tool.call.completed`，末帧 `run.completed`，无 `run.started`；`message.completed.content == "final answer"`；模型调用 2 次。
6. 断言 `app.plugin_connector.calls` 仅含 `require_workspace_context`（列表查询的本地 Workspace 校验），无 `list_runners`/`run_runner`/`wait_for_runner_plugin`；`socket.socket.connect` 对 `127.0.0.1/localhost/::1` 的 `8765/8766` 断言 0 次。
7. 注意：该冒烟在 `ToolManager` 边界使用替身（与 `tests/native_agent/test_host_api.py` 相同口径），验证模型与工具都经原生 `NativeHostAPI` 链路；真实模型、真实 `kb_search` 工具实现、真实应用启动与 8765/8766 抓包由 t4 的 G2 独立复核。

结果：

```text
$ .venv/bin/python -m pytest tests/native_agent/test_g2_smoke.py -q
1 passed
```

### 3.3 回归与总检查

```bash
.venv/bin/python -m pytest tests/native_agent -q
# 471 passed, 11 warnings in 14.46s

./scripts/check.sh
# exit 0；pytest product+native_agent: 549 passed；pytest kb_core+legacy: 53 passed；
# compileall / ruff（product、provider/tools、kb_core、gateway、tests、tools）/ check_no_flask / check_no_cloud 全过
```

## 4. 未解决项 / 交接

1. **真实应用 G2 冒烟（t4）**：真实启动、`plugin.enable=false` 或运行时退出、真实 DeepSeek/备用模型/推理档位、真实 `kb_search`/`doc_*` 工具、Box/附件/输出文件、账本持久化与取消，需由独立验收专员按 6.6 复核；本证据只覆盖接线与同进程替身冒烟。
2. **`session_controls.py` 调用点**：其 `orchestrator.invoker.invoke(descriptor, payload)` 未传 `execution_context`（该文件不在本任务允许范围内）；内置 Runner 走 run session 解析 Workspace，但托管会话路径没有注册 run session，若后续启用需在调用点补传 `execution_context` 或调整托管会话流程。默认对话主链路已由 orchestrator 传入。
3. **旧配置行内迁移**：未对数据库中的 `plugin:langbot-team/LocalAgent/default` 做批量改写；读取/执行通过别名兼容，`configure_local_agent` 写入时切到内置 id并继承旧设置。如需统一清理，建议单独做一次性迁移并配数据校验。
4. **`resource_builder` 的 workspace operations**：内置 descriptor 不声明 `workspace_operations`，默认绑定不会走该分支；若旧绑定显式选择 workspace operations 且使用内置 Runner，`AgentResourceBuilder._build_workspace_operations_from_binding` 仍会调用 `installation_for_run(descriptor)` 并触达插件安装（该文件不在本任务范围）。建议第 10 步前按内置 Runner 语义收口。
5. **组件发现 UI 文案**：`workflow_builder` 已改为内置 Runner 不可用提示；其他产品面板/React 文案不在本任务范围，未改。
