# 第 6 步修复证据（t6 / F-3、F-4、F-5）

- 日期：2026-12-19
- 范围：`src/langbot/pkg/agent`、`scripts/check.sh`、`tests/product`、`tests/native_agent`、本文件
- 未改：`pyproject.toml`、`uv.lock`、`tools/smoke_native_agent.py`（工作区里 `pyproject.toml`/`uv.lock` 的改动来自 t5 的依赖补齐，未新增任何 ruff ignore）
- 结论：F-3/F-4/F-5 全部关闭。`ruff check src/langbot/pkg/agent src/langbot/pkg/provider/tools tests` **All checks passed**；`tests/native_agent tests/product/test_native_runner_wiring.py` **484 passed**；`./scripts/check.sh` **exit 0**（552 passed + 53 passed）。

## 1. F-3：内置 Runner 不再触达插件安装查询

| 文件 | 修复 |
|---|---|
| `src/langbot/pkg/agent/runner/resource_builder.py` | `_build_workspace_operations_from_binding` 开头新增 `if descriptor.source == 'builtin': return []`。守卫在读取 `binding.resource_policy.allowed_workspace_operations` 与调用 `self.installation_for_run(...)` 之前，因此旧绑定显式带了 `allowed_workspace_operations` 也不会访问 `ap.plugin_connector`、`require_workspace_context` 或 `_setting_for_plugin`。内置 descriptor 的 `permissions` 本就不含 `workspace_operations`，直接返回 `[]` 等价于与 permissions 求交，与 orchestrator 内置分支跳过 `installation_for_run` 的既有约定一致。 |
| `tests/product/test_native_runner_wiring.py` | 新增回归 `test_builtin_runner_ignores_legacy_workspace_operations_without_plugin_lookup`：通过完整 `AgentResourceBuilder.build_resources_from_binding()` 路径调用，绑定 `allowed_workspace_operations=['bot.list','schedule.create']`，`ap.plugin_connector` 换成任何属性访问都抛 `_PluginLookup` 的替身，断言 `resources['workspace_operations'] == []` 且无异常；同一用例再用同一旧绑定跑插件 Runner，断言仍会访问 `plugin_connector._setting_for_plugin`（证明隔离是按 `descriptor.source`，不是拆掉了插件授权路径）。 |

## 2. F-5：session_controls 与内置 Runner

| 文件 | 修复 |
|---|---|
| `src/langbot/pkg/agent/runner/session_controls.py` | ① `declaration()` 开头显式拒绝内置 Runner：`if getattr(descriptor, 'source', None) == 'builtin': return None`。内置 LocalAgent 即便带 `metadata.session_controls` 也不会被接管为独占会话控制，`session_operation` 会在入口以 `Invalid session control scope` 拒绝，不会走到 invoker。② `session_operation()` 内部调用 `orchestrator.invoker.invoke(descriptor, payload, execution_context=context)`，把命令入口拿到的 `ExecutionContext` 显式传给 invoker；即使以后内置 Runner 有意开放 session controls，也不会因缺 `execution_context` 在 HostAPI/workspace 解析处失败。 |
| `tests/product/test_native_runner_wiring.py` | 新增 `test_session_controls_declaration_explicitly_rejects_builtin_runner`：内置 descriptor 强制写入 `metadata.session_controls` 与 owners 配置后 `declaration()` 仍为 `None`；同内容插件 descriptor 返回 controls（证明拒绝只针对 builtin）。新增 `test_session_operation_passes_execution_context_to_invoker`：构造合法 platform 私聊事件/绑定，走 `session_operation(..., 'describe')`，用记录型 invoker 断言调用参数中 `execution_context is EXECUTION_CONTEXT` 且 `payload['session_control']['operation'] == 'describe'`。 |

## 3. F-4：ruff 门禁

- `scripts/check.sh` 的 ruff 行加入 `src/langbot/pkg/agent`，现为：
  `ruff check src/langbot/pkg/agent src/langbot/pkg/product src/langbot/pkg/provider/tools src/kb_core gateway tests tools`
- 初始 `ruff check src/langbot/pkg/agent src/langbot/pkg/provider/tools tests`：**52 errors**（I001×37、E501×12、E712×1、F821×2）。
- 修复方式（未新增 per-file-ignores，未改 pyproject）：
  - `I001`×37：`ruff check --fix` 重排 import（仅排序/换行）。
  - `E501`×12：手工拆行。原生文件 10 处（`native/box.py`×3、`native/context_pipeline.py`×4、`native/messages.py`×2、`native/workspace_tools.py`×1），另 `runner/context_extensions.py`、`runner/platform_tools.py` 各 1 处。`context_pipeline.py` 三个 summarization prompt 由三引号首行拆为相邻字面量拼接；已用 AST 取常量值与 `native/localagent/pkg/context_pipeline.py` 原版逐字比较，三个 prompt **完全相等**（310/879/1257 字符）。
  - `E712`×1：`runner/default_config.py` 的 `LegacyPipeline.is_default == True` 改为 `LegacyPipeline.is_default`。
  - `F821`×2：`runner/event_log_store.py` 补 `AsyncSession` 导入；`runner/query_entry_adapter.py` 补 `AgentBinding` 导入。
  - 新增 native 文件的 11 项告警（10×E501 + 1×I001 `native/run_assembly.py`）全部关闭。
- 附带修复：import 排序调整 `agent/__init__.py` 后，`import langbot.pkg.agent.native.descriptor` 暴露了 `context_builder → core.app → plugin.connector → handler → session_registry → context_builder` 的循环导入。在 `runner/context_builder.py` 把仅用于类型标注的 `from ...core import app` 移入 `if typing.TYPE_CHECKING:`（文件已有 `from __future__ import annotations`），循环解除，`python -c "import langbot.pkg.agent.native.descriptor"` 输出 `ok`。

## 4. 命令与结果（最终一次运行）

```text
$ cd /vol2/@appdata/trim.knowledgehub/kb-next
$ .venv/bin/ruff check src/langbot/pkg/agent src/langbot/pkg/provider/tools tests
All checks passed!
exit=0

$ .venv/bin/python -m pytest tests/native_agent tests/product/test_native_runner_wiring.py -q
484 passed, 11 warnings in 14.46s

$ ./scripts/check.sh
# compileall、ruff（含 src/langbot/pkg/agent）、check_no_flask、check_no_cloud 全部通过
552 passed, 11 warnings in 18.43s
53 passed, 4 warnings in 3.75s
PIPESTATUS=0（整体 exit 0）
```

## 5. 变更文件

- 功能：`src/langbot/pkg/agent/runner/resource_builder.py`、`src/langbot/pkg/agent/runner/session_controls.py`
- 门禁：`scripts/check.sh`
- ruff 清理：`src/langbot/pkg/agent/__init__.py`、`src/langbot/pkg/agent/schedule_executor.py`、`src/langbot/pkg/agent/runner/{__init__,binding_resolver,config_resolver,config_schema,context_builder,context_extensions,context_reset,default_config,descriptor,event_log_store,events,execution_context,host_models,id,interaction_manager,interaction_store,invoker,orchestrator,output_files,persistent_state_store,platform_tools,query_entry_adapter,registry,reply_stream,resource_builder,result_normalizer,run_ledger_store,run_recovery,session_registry,state_scope,transcript_store}.py`、`src/langbot/pkg/agent/native/{box,context_pipeline,messages,run_assembly,workspace_tools}.py`
- 测试：`tests/product/test_native_runner_wiring.py`（+3 项，13 passed）
- 证据：`docs/evidence/step-6/fixes-f3-f4-f5.md`
