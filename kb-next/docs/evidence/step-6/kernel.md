# 第 6 步内核移植证据（t1 / kernel）

- 日期：2026-12-19
- 上游：LangBot v4.12.3（`df40f3d9e209f8bd3f2ad08bc26d296103fa6da8`），LocalAgent 0.2.22
- 依据：`docs/开发手册-知识中枢重大改版-v1.2-评审稿.md` 第 6.2/6.5/2.2 节；`docs/evidence/step-0/HOST-API-MAP.md`
- 结论：LocalAgent 核心循环与适配器已迁入 `src/langbot/pkg/agent/native/`，`NativeAgentRunner.invoke(context)` 可直接被 `RunnerInvoker` 调用并输出协议帧；`tests/native_agent` **469 passed**（含 host-api 的 `test_host_api.py` 11 项）；`./scripts/check.sh` **exit 0**（537 + 53 passed）；`native/*.py`（不含 `localagent/`）无 `RunnerAPIProxy`/`plugin_connector`/`PluginRuntimeConnector`/`proxies.runner`/`run_runner` 字样；运行探针实测 `RunnerAPIProxy` 构造 0 次。

## 1. 文件映射

| 上游（`plugins/Runner/LocalAgent` 0.2.22） | 新位置 | 说明 |
|---|---|---|
| `pkg/agent_core/loop.py` | `src/langbot/pkg/agent/native/loop.py` | import 改为包内相对导入；循环逻辑保持 |
| `pkg/agent_core/langbot.py` | `src/langbot/pkg/agent/native/model_adapter.py` + `tool_adapter.py` | 拆分：model_adapter 放 `LangBotModelAdapter`、assistant 消息与流式前缀辅助；tool_adapter 放 `LangBotToolExecutor`、`LangBotContextHooks`、`LangBotSteeringPuller`。`__init__.py` 统一导出，类名不变 |
| `pkg/agent_core/types.py` | `types.py` | 新增 `is_permission_denied_error()`（PermissionError / 类名识别） |
| `pkg/config.py` | `config.py` | 原样迁入 |
| `pkg/context_pipeline.py` | `context_pipeline.py` | 原样迁入；上游 `pkg/rag.py` 的检索/去重/记忆裁剪/格式化函数与 `RagChunk` 内联到本文件（任务文件范围不含 `rag.py`，不新建越界文件） |
| `pkg/messages.py` | `messages.py` | 原样迁入（docstring 去掉代理名） |
| `pkg/model_calling.py` | `model_calling.py` | 迁移；`api` 注解改 `typing.Any`，移除代理类 import |
| `pkg/run_assembly.py` | `run_assembly.py` | 迁移；`AgentRunExternalTools` 换成同进程 `_RunReaderTools`（两个 reader 工具） |
| `pkg/workspace_tools.py` | `workspace_tools.py` | 原样迁入 |
| `pkg/box.py` | `box.py` | 原样迁入（经 `ctx` 方法/`ctx._api` 调 Host API） |
| `pkg/perf.py` | `perf.py` | 原样迁入（SDK perf 不可用时退回空实现） |
| `components/runner/default.py` | `runner.py`（`NativeAgentRunner`） | 去掉插件 `Runner` 基类与 `run_runner` 协议；新增 `invoke()` 返回协议 dict 流，保留 `run()` 返回 `RunnerResult` 供同进程调用/迁移单测 |
| `pkg/agent_core/__init__.py` | `__init__.py` | 导出内核类型与 `NativeAgentRunner`；不 eager import `host_api`（保持懒加载） |

新增测试：`tests/native_agent/**`（21 个上游功能测试迁移 + `test_native_runner_invoke.py` + `test_native_boundary.py`；同目录的 `test_host_api.py` 由 host-api 专员提供）。

## 2. 移除的 Runtime RPC / Plugin Runtime 依赖

1. **插件 Runner 基类**：`from langbot_plugin.api.definition.components.runner.runner import Runner` 已移除；`NativeAgentRunner` 是普通类，构造 `(ap, host_api_factory=None, *, host_api=None)`。
2. **结果队列直写**：`LangBotToolExecutor.execute` 原先通过 `api._results` / `api._run_id` 向 Plugin Runtime 结果队列 `RunnerResult.tool_call_started/completed`；native 版整段移除，工具事件只由 `AgentLoop` 的 `TOOL_EXECUTION_START/END` 事件经 `NativeAgentRunner._loop_event_to_result` 输出。单测 `test_tool_executor_does_not_write_plugin_runtime_result_queue` 断言遗留 `_results` 队列保持 0 条。
3. **权限异常 import**：`from langbot_plugin.api.proxies.runner[.common] import ...` 全部移除。统一用 `types.is_permission_denied_error(exc)`：`isinstance(exc, PermissionError)` 或类名 `HostAPIPermissionDenied`/`PermissionDeniedError`。与 host-api 的 `HostAPIPermissionDenied(PermissionError)` 对齐。
4. **外部工具适配**：`langbot_plugin.api.agent_tools.external_tools.AgentRunExternalTools`（其模块 import 代理）移除；`run_assembly._RunReaderTools` 仅暴露 `langbot_read_input_attachment` / `langbot_read_run_file`，直接调 `api.read_input_attachment_content(**args)` / `api.read_run_file(**args)`，参数默认值与上游一致（`mode=auto, offset=0, max_chars=8192, page_start=1, page_end=None`）。
5. **代理类型标注**：`RunnerAPIProxy` 不再出现在任何 native 源文件（包括 TYPE_CHECKING 与注释/docstring），避免手册 2.2 的可执行 grep 误报；`api` 参数用 `typing.Any`。
6. **保留的 SDK 纯数据类型**：`Message`/`MessageChunk`/`ContentElement`/`LLMTool`/`RunnerContext`/`RunnerResult`/`RunnerResultType`/`Box*`/`InputAttachment*`/`AgentAPIException` 等继续使用。

> 说明：`from langbot_plugin.api.entities... import ...` 会经 SDK 包 `__init__` 传递加载 `langbot_plugin.api.proxies.*` 模块（第 0 步已记录，不是 RPC）。native 运行路径不实例化、不调用任何代理；探针在 `RunnerAPIProxy.__init__` 打桩抛错后完整执行 `invoke`，仍得到 `['message.delta','message.completed','run.completed']`，`proxy_init_attempts: 0`。

可执行扫描结果：

```text
$ grep -RInE 'RunnerAPIProxy|plugin_connector|PluginRuntimeConnector|proxies\.runner|run_runner' \
    src/langbot/pkg/agent/native --include='*.py' | grep -v '/localagent/'
（无输出）
```

## 3. 接口约定（与 host-api 对齐）

### 3.1 `NativeAgentRunner`

```python
NativeAgentRunner(ap, host_api_factory=None, *, host_api=None)

async def invoke(context: RunnerContextPayload | RunnerContext | dict)
    -> AsyncGenerator[dict[str, Any], None]      # RunnerInvoker 入口

async def run(ctx: RunnerContext) -> AsyncGenerator[RunnerResult, None]  # 同进程/LocalAgent 语义
def get_run_api(ctx) -> Any                      # 可在集成/单测中覆盖
```

- `invoke` 先把 payload `dict` 用 `RunnerContext.model_validate` 校验成 SDK `RunnerContext`；`run` 兼容 `RunnerContext` 直接传入。
- 每个 run 通过 `get_run_api(ctx)` 取 Host API：优先已绑定的 `ctx._api`；否则若给了 `host_api` 实例则用之；否则调 `host_api_factory(ap, ctx)`（默认懒加载 `langbot.pkg.agent.native.host_api.build_host_api(ap, ctx)`）。取得后写回 `ctx._api`，因此 `ctx.bind_box/export_box_files/import_box_attachments/reply_files/read_input_attachment*` 等 SDK 方法自动走同一个 NativeHostAPI，不存在第二套上下文实现。
- `invoke` 帧：`result.model_dump(mode="json")`，补递增 `sequence`；`ctx.runtime.idle_timeout` 存在时加 `renewed_deadline_at`（与 SDK 插件运行时的帧格式一致）。帧类型：`message.delta`、`message.completed`、`tool.call.started`、`tool.call.completed`、`run.completed`、`run.failed`（取消为 `run.failed` + `code="cancelled"`，超时为 `run.failed` + `code="runner.timeout", retryable=true`，无模型为 `code="runner.no_model"`）。
- **不输出 `run.started`**：LocalAgent 0.2.22 本身不发该帧，`result_normalizer.py` 也不接受它；run 生命周期由 Host 账本产生。`run.progress`/`processor.log` 上游 runner 未产出，保持“如有”语义。
- 取消：`RunInterruptChecker` 轮询 `api.run_get(ctx.run_id)`（位置参数），`cancel_requested_at` 非空或 `status=="cancelled"` 即取消；超时：`RunDeadline`（`timeout=0/null` 关闭本地截止时间）；Box：`message.completed.data["file_ids"] = assembler.box.file_ids` 回填保留。

### 3.2 Host API 需提供的方法（LocalAgent 实际调用点）

- 模型：`invoke_llm`、`invoke_llm_with_usage`、`invoke_llm_stream`、`invoke_llm_stream_events`（可选）、`count_tokens`、`count_tokens_with_suffix`（可选）。
- 工具/资源：`get_allowed_models`、`get_allowed_tools`、`get_allowed_knowledge_bases`、`get_tool_detail(name)`（位置参数）、`call_tool(tool_name=..., parameters=...)`、`workspace.call`。
- 上下文：`get_prompt`、`history_page`、`history_search`、`state_get(scope, key)`、`state_set(scope, key, value)`、`retrieve_knowledge`、`invoke_rerank`。
- 运行/steering：`run_get(run_id)`（位置参数）、`steering_pull(mode=..., claim=...)`、`steering_ack(delivery_ids)`（位置参数；返回 dict/对象均可，读取 `acknowledged`）。
- Box/附件/输出：`get_box_status`、`acquire_box(reuse_key)`、`bind_box(box_id)`、`import_box_attachments`、`export_box_files(paths)`、`reply_files(file_ids)`、`read_input_attachment_content(**args)`、`read_run_file(**args)`。
- 异常：`HostAPIPermissionDenied`（PermissionError 子类）；其它错误按 tool 结果/失败帧兜底，deadline_exceeded 映射超时。
- 已与 host-api 对齐的实际实现：`src/langbot/pkg/agent/native/host_api.py` 的 `NativeHostAPI(ap, ctx, *, execution_context=None)` 与 `build_host_api(ap, ctx, *, execution_context=None)`；`ctx` 接受 `RunnerContext` 或 dict；其 `.ctx`/`.available_apis` 被 steering 能力探测兼容。

## 4. 测试命令与结果

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next

# 1) 原生内核单测（fake host api，无 Plugin Runtime，临时数据根由 tests/conftest.py 固定）
.venv/bin/python -m pytest tests/native_agent -q
# 469 passed, 11 warnings in 12.99s

# 2) 仓库总检查
./scripts/check.sh
# exit 0；pytest product+native_agent: 537 passed；pytest kb_core+legacy: 53 passed；
# compileall / ruff（product、provider/tools、kb_core、gateway、tests、tools）/ check_no_flask / check_no_cloud 全过

# 3) 迁移测试 lint
.venv/bin/ruff check tests/native_agent
# All checks passed!

# 4) native 禁用字样扫描
grep -RInE 'RunnerAPIProxy|plugin_connector|PluginRuntimeConnector|proxies\.runner|run_runner' \
  src/langbot/pkg/agent/native --include='*.py' | grep -v '/localagent/'
# 无输出
```

迁移的测试（21 个，均使用 fake host API、不启 Plugin Runtime）：

`test_agent_core`、`test_runner`、`test_model_calling`、`test_run_assembly`、`test_behavior_replay`、`test_box`、`test_box_lazy`、`test_box_recovery`、`test_explicit_export_loop`、`test_localagent_state_machine_and_fuzz`、`test_master_parity`、`test_message_roles`、`test_run_controls`、`test_schedule_event`、`test_skills_prompt`、`test_stream_consumption`、`test_token_count_fallback`、`test_token_count_reuse`、`test_tool_batch_close`、`test_turn_contracts`、`test_workspace_tools`。

新增：`test_native_runner_invoke.py`（payload→dict 帧、工具事件帧、Box `file_ids` 回填、取消/超时映射）、`test_native_boundary.py`（禁用依赖扫描 + 导出检查）。

未迁移（SDK/Plugin Runtime 自身契约测试，不属于 native 内核）：`test_sdk_dependency_contract`、`test_sdk_runtime`、`test_shared_release`、`test_shared_runtime`。

测试相对上游的必要修改：
- import 改 `langbot.pkg.agent.native.*`，跨测试改包内相对导入 `from .test_runner import ...`；
- `DefaultRunner` → `NativeAgentRunner`，删除 `bind_runtime(...)`；
- `api._results` 队列断言改为“native 不写插件结果队列”，reader 工具断言改为 native 直接调用 `read_input_attachment_content/read_run_file`；
- `test_no_model_returns_failed` 注入空模型 fake API（原上游依赖插件绑定）。

## 5. 未解决项 / 交接

1. **接线（t3 integrator）**：`RunnerInvoker.invoke` 对 `descriptor.source == 'builtin'` 调 `NativeAgentRunner(ap).invoke(context)`；本包按该签名与协议帧交付。`NativeAgentRunner` 默认懒加载 `build_host_api`，需在 host_api.py 就位后生效（现已就位，接口已对齐）。
2. **真实 LangBot boot / 真实模型冒烟**：属 G2（t4 verifier）；本步单测全部用 fake host api，未连接真实模型/DB/Box。`host_api` 的 `execution_context` 缺省由 run session 解析；直接脱离 Host 会话调用 `invoke` 时若需要权限上下文，由接线方传 `host_api_factory` 注入带 execution_context 的实例。
3. **run.started**：LocalAgent 0.2.22 无此帧、Host `result_normalizer` 不接受；如后续产品协议需要应由 Host 账本/编排层生成，不在内核私自新增。
4. **workspace / reply_files / read_* 等能力**：native 内核保留上游调用路径；最终可用性取决于 `NativeHostAPI` 对产品层的接入（host_api.py 已提供实现/明确错误）。
5. **传递加载**：SDK 实体 import 仍会经 `langbot_plugin` 包初始化加载代理模块（无实例化/无 RPC）；若要彻底消除需改 SDK 包 `__init__`，超出本步文件范围，留待上游/SDK 层评估。
