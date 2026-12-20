# 第 6 步修复 F-2：V4 `tools/smoke_native_agent.py` 与真实链路证据

- 日期：2026-12-19
- 执行：kernel（t7，attempt `8a3ce4d3-fe81-42ba-8171-e790dd86b52d`）
- 依据：`docs/开发手册-知识中枢重大改版-v1.2-评审稿.md` 16.1（V4 固定入口）、6.6（G2 验收）
- 结论：**F-2 已修复**。新增独立固定入口 `tools/smoke_native_agent.py`（支持 `--no-plugin-runtime`），真实 boot + 内置 `builtin:knowledgehub/LocalAgent/default` Runner + 真实 DeepSeek（`deepseek-v4-flash`）+ 真实 `kb_search` 跑通，命令 **exit 0 / RESULT PASS**，26 项断言全过，账本 `agent_run`/`agent_run_event`/`transcript` 完整。
- 原始输出（已脱敏）：`docs/evidence/step-6/v4-smoke.txt`（41 行）

## 1. 入口与行为

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next
uv run python tools/smoke_native_agent.py --no-plugin-runtime
```

- `--no-plugin-runtime`：设置 `PLUGIN__ENABLE=false`，并断言 `ap.plugin_connector.is_enable_plugin is False`；同时统计 `run_runner` / `list_runners` / `wait_for_runner_plugin` / `RunnerAPIProxy.__init__` / WebSocket / MCP 计数。
- 不带该开关时按模板默认（Plugin Runtime 开启）启动，只记录其状态，不用于 V4 门禁。
- 其他可选参数：`--root DIR`（指定临时数据根）、`--keep-root`（保留临时根，默认清理）、`--transcript FILE`（把脱敏后的完整输出写入文件）。
- 链路复用 `docs/evidence/step-6/verify_g2_e2e.py` 的真实 boot/Provider/模型/工具/账本断言，但入口独立在 `tools/`，不 import 该验收脚本。
- 真实模型密钥只在进程内从旧 `models.json` / `.models_secret` 解密，不打印、不落盘；输出统一经 `sanitize()`（替换密钥原文、`sk-*` 与 `api_key=...` 模式）。

## 2. 复跑结果

机器名 / 环境：Linux，Python 3.12.16，仓库 `.venv`。执行 shell 的 `PATH` 未包含 `uv`，因此用临时安装的 uv 0.14.0 提供命令（`PATH=/tmp/uv-install/bin:$PATH`），`uv run python` 解析到本仓库 `.venv/bin/python`；uv 不进入仓库，`uv.lock`/`pyproject.toml` 未改。

```text
$ cd /vol2/@appdata/trim.knowledgehub/kb-next
$ PATH=/tmp/uv-install/bin:$PATH uv run python tools/smoke_native_agent.py --no-plugin-runtime
EXIT:0
PID 4008779
MODEL deepseek-v4-flash
PLUGIN_RPC_COUNTERS {"plugin_connector.run_runner": 0, "plugin_connector.list_runners": 0,
  "plugin_connector.wait_for_runner_plugin": 0, "RunnerAPIProxy.__init__": 0,
  "websocket.connect": 0, "WebSocketClientController.__init__": 0,
  "mcp.invoke_tool": 0, "mcp.get_tools": 0, "total": 0}
SAME_PROCESS {"driver_pid": 4008779, "model_call_pids": [4008779], "tool_call_pids": [4008779],
  "invoker_call_pids": [4008779], "native_runner_pids": [4008779], "tool_threads": ["MainThread"],
  "invoker_object_id": 140492549440672, "orchestrator_invoker_object_id": 140492549440672,
  "invoker_object_matches_orchestrator": true,
  "native_runner_object_ids": [140492547098096],
  "tool_stack_has_call_tool": true, "model_stack_has_invoke_llm": true}
RESULT PASS
```

带 `--transcript` 的首跑同样 **EXIT:0 / RESULT PASS**（PID 4008468，boot 8.46s，run 4.99s，`boot_ok=true`，`plugin_runtime.is_enable_plugin=false`），脱敏原始输出即 `v4-smoke.txt`。

### 2.1 五项必打印内容（首跑摘录，完整见 `v4-smoke.txt`）

| 必打印项 | 输出（脱敏） |
|---|---|
| 运行进程 pid | `PID 4008468`；boot 日志 `[4008468][MainThread/Task-1]` |
| 工具调用 trace | `TOOL_CALL_TRACE [{"name": "kb_search", "pid": 4008468, "thread": "MainThread", "parameters": {"query": "网络安全等级保护", "top_k": 5}, "error": null, "result_is_error": false, "preview": "检索「网络安全等级保护」，命中 5 条：…来源：2022山西新能源等保测评项目审批及备案申请表.docx…", "stack": ["counted_execute_func_call", "call_tool", "execute", …, "run_forever"]}]` |
| plugin RPC 计数（预期 0） | `PLUGIN_RPC_COUNTERS {…, "total": 0}`，8 类计数全 0 |
| 模型名称 | `MODEL deepseek-v4-flash` |
| 同进程（调用栈/对象 id 断言） | `SAME_PROCESS {… "invoker_object_id": 1404925… == "orchestrator_invoker_object_id", "tool_stack_has_call_tool": true, "model_stack_has_invoke_llm": true}`；driver/model/tool/invoker/native_runner 的 pid 全等于进程 pid |

### 2.2 断言清单（26 项全 True）

- boot / 内置 Runner：`boot_ok`、`runner_registry_builtin`、`plugin_runtime_disabled`、`guards_installed`、`no_fatal_error`
- 模型 / 工具：`model_call_ok`、`kb_search_called`、`kb_search_returned_hits`（`来源：` 命中 5 条）、`tool_result_ok`、`run_completed_without_error`
- 无 RPC / 无自调用：`plugin_rpc_zero`（run_runner/list_runners/wait_runner_plugin/RunnerAPIProxy/WebSocket/ws_controller 全 0）、`no_8765_8766_self_call`（socket 守卫仅放行 1 次 `127.0.0.1:42347` 非 8765/8766 连接，禁连记录 0）、`no_mcp_self_call`（invoke/get_tools 均 0）
- 同进程：`same_process_model`、`same_process_tool`、`same_process_invoker`、`same_process_native_runner`、`same_process_main_thread`、`invoker_object_matches_orchestrator`、`tool_stack_has_call_tool`、`model_stack_has_invoke_llm`、`builtin_invoker_path`、`native_runner_invoked`
- 账本：`ledger_agent_run_written`、`ledger_agent_run_event_written`、`ledger_transcript_written`

### 2.3 账本证据（首跑）

```json
{
  "agent_run": [{"run_id": "a742d1dd-20a0-46cf-89bf-2cf0fee3b6a0",
                 "runner_id": "builtin:knowledgehub/LocalAgent/default",
                 "status": "completed", "conversation_id": "v4-conv-4008468"}],
  "agent_run_event": [
    {"sequence": 1, "type": "tool.call.started", "run_id": "a742d1dd-..."},
    {"sequence": 2, "type": "tool.call.completed", "run_id": "a742d1dd-..."},
    {"sequence": 3, "type": "message.completed", "run_id": "a742d1dd-..."},
    {"sequence": 4, "type": "run.completed", "run_id": "a742d1dd-..."}
  ],
  "transcript": [
    {"role": "user", "event_id": "v4-evt-4008468", "run_id": null, "preview": "请先调用 kb_search 工具检索…"},
    {"role": "assistant", "event_id": "2ffc84c4-…", "run_id": "a742d1dd-...", "preview": "网络安全等级保护测评通过检测、评估…"}
  ],
  "complete": true
}
```

`agent_run_event` 4 条同属该 run 且覆盖工具开始/完成、消息完成、运行完成；`transcript` 为 user + assistant 两条，user 的 `event_id` 与提交事件一致，assistant 的 `run_id` 指向该 run。

## 3. 静态检查

```text
$ cd /vol2/@appdata/trim.knowledgehub/kb-next && .venv/bin/ruff check tools/smoke_native_agent.py
All checks passed!
EXIT:0
```

## 4. 数据根与密钥边界

- **不写生产数据根**：`LANGBOT_DATA_ROOT` 指向每次新建的 `/tmp/kb-next-v4-smoke-*`（结束即清理），配置文件由 `langbot.templates/config.yaml` 复制；`KB_OUTPUT_DIR`/`KB_AGENT_HOME` 也在临时根下。仅系统临时目录与终端输出。
- **知识根只读复用**：`KB_ROOT=/vol2/@appdata/trim.knowledgehub/kb-next-dev/step-4-kb-root`（step-4 dev 根），仅查询；`BOX__ENABLED=false`；未访问 `/vol2/@appdata/trim.knowledgehub/rag-stack/data`（除只读旧模型配置与密钥文件）。
- **密钥**：密钥只在进程内解密；输出经脱敏；`v4-smoke.txt` / `v4-smoke.md` 用解密后的密钥原文做全文扫描，命中 **0**；并扫描 `sk-*`/`api_key=` 模式无命中（仅 `NOTE` 行含 "secrets are redacted" 字样）。模型输出中只出现模型名和检索到的文档内容。
- 未修改 `pyproject.toml`、`uv.lock`、`scripts/check.sh`、`src/langbot/pkg/agent/**`、`tests/**`；未执行 git 提交、未改 `docs/HANDOFF.md`。

## 5. 交付文件

| 文件 | 说明 |
|---|---|
| `tools/smoke_native_agent.py` | V4 固定入口（新增，ruff 通过） |
| `docs/evidence/step-6/v4-smoke.md` | 本证据 |
| `docs/evidence/step-6/v4-smoke.txt` | 首跑脱敏原始输出（41 行，由 `--transcript` 生成） |

## 6. 备注 / 限制

- 该入口依赖本机两处只读输入：`kb-next-dev/step-4-kb-root`（真实 `kb_search` 语料/索引）与旧 `rag-stack/data/config/models.json` + `.models_secret`（真实 DeepSeek 配置）；缺任一时以明确 `RuntimeError` 失败，不会回退到假模型或假工具。
- 真实模型输出每次略有差异，断言只检查 `kb_search` 被调用且返回 `来源：` 命中、回答非空，不比对固定文本。
- `--no-plugin-runtime` 与 `verify_g2_e2e.py` 同样在 boot 前安装 socket 守卫、RPC/代理/WebSocket/MCP 计数与 Invoker/NativeAgentRunner 包装；任何 patch 失败会记录在 `guards_installed=false`，不会静默通过。
