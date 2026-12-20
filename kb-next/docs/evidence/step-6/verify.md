# 第 6 步独立验收（G2 七项 + V4）

- 日期：2026-12-19（Asia/Shanghai）
- 验收人：verifier（独立验收专员；未改实现代码、未 git commit，只写 `docs/evidence/step-6/` 与 `/tmp` 临时根）
- 依据：`docs/开发手册-知识中枢重大改版-v1.2-评审稿.md` 6.6 / 16.1（V4）、施工计划第 6 步；队长派发 t4；依赖结果 t1/t2/t3
- 验收对象：`/vol2/@appdata/trim.knowledgehub/kb-next`
  - HEAD：`bc946f8`（第 5 步通过）
  - 工作区含 t1/t2/t3 未提交的第 6 步实现（`src/langbot/pkg/agent/native/**`、`tests/native_agent/**`、`tests/product/test_native_runner_wiring.py`、9 个已跟踪文件修改），以及本目录证据
  - 本验收未修改任何 `src/`、`tests/`、`pyproject.toml`、`uv.lock`；未提交 git（`verify_git_state.txt`）

---

# 第二轮独立复验（2026-12-19，t8）

- 验收人：verifier（独立验收专员；未改实现代码、未 git commit、未改 `docs/HANDOFF.md`；只写 `docs/evidence/step-6/` 与 `/tmp` 临时根）
- 派发：t8，attempt `ecc8f83a-4b8a-4ebd-9a4f-f720a74dde72`；依赖 t5（F-1）、t6（F-3/F-4/F-5）、t7（F-2）
- 验收对象：`kb-next` 工作区（HEAD `bc946f8` + 第 6 步未提交改动）
- 执行时间：2026-12-19 18:03–18:07（Asia/Shanghai）
- **结论：pass（G2 门禁通过）**。F-1–F-5 全部关闭；真实 boot（`PLUGIN__ENABLE=false`）、V4 固定入口与 G2 七项均在**无 `--deps-shim`、无 `PYTHONPATH`** 条件下通过。仅余 F-6 Box 观察项（非门禁）。

## 1. F-1–F-5 关闭证据

| 发现 | 原级别 | 复核结果 | 二轮证据 |
|---|---|---|---|
| F-1 | blocker | **关闭**。`pyproject.toml` 新增 `litellm>=1.108.3`、`markdown>=3.6`；`uv.lock` 纯新增 177 行；`.venv` 实际导入 markdown 3.11.4 / litellm 1.114.2；`env -u PYTHONPATH -u PYTHONHOME` 下真实 boot 成功（V4 8.33s），`plugin_runtime.is_enable_plugin=false` | `verify_g2_e2e_round2.json`（`meta.deps_shim=null`）、`boot-fix.md`、`v4-smoke-round2.txt` |
| F-2 | high | **关闭**。新增 `tools/smoke_native_agent.py`；`uv run python tools/smoke_native_agent.py --no-plugin-runtime` exit 0、`RESULT PASS`、26/26 CHECK；五项必打印齐全（`PID`、`TOOL_CALL_TRACE`、`PLUGIN_RPC_COUNTERS` total=0、`MODEL deepseek-v4-flash`、`SAME_PROCESS`）；账本 1/4/2 且 `complete=true` | `v4-smoke-round2.txt`、`v4-smoke.md` |
| F-3 | medium | **关闭**。`resource_builder.py:217` 对 `descriptor.source == 'builtin'` 在读取 `allowed_workspace_operations` / 调用 `installation_for_run` 之前直接 `return []`；回归测试 `test_builtin_runner_ignores_legacy_workspace_operations_without_plugin_lookup` 存在并通过（内置 `[]` 且不触达插件，插件绑定仍触达 `_setting_for_plugin`）；复核 `builtin_with_workspace_ops_does_not_touch_plugin_registry=true` | `fixes-f3-f4-f5.md`、`verify_g2_fallback_round2.json`、`tests/product/test_native_runner_wiring.py:514` |
| F-4 | low | **关闭**。`scripts/check.sh:19` ruff 范围已含 `src/langbot/pkg/agent`；`ruff check src/langbot/pkg/agent src/langbot/pkg/provider/tools tests` exit 0、`All checks passed!`（原 52 errors 清零） | `verify_ruff_round2.txt`、`check_round2.txt` |
| F-5 | low | **关闭**。`session_controls.declaration()` 对 builtin 显式返回 `None`；`session_operation` 向 invoker 传 `execution_context=context`；测试 `test_session_controls_declaration_explicitly_rejects_builtin_runner` 与 `test_session_operation_passes_execution_context_to_invoker` 存在并通过；复核 `session_controls_unreachable_for_builtin=true` | `fixes-f3-f4-f5.md`、`verify_g2_fallback_round2.json`、`tests/product/test_native_runner_wiring.py:559,586` |

> 说明：t6 报告称 `check.sh` ruff 范围为 `src/langbot/pkg/agent src/langbot/pkg/product src/langbot/pkg/provider/tools src/kb_core gateway tests tools`；t8 复核时 `tools` 在下一行（`scripts/check.sh:19-20`），实际执行范围一致，不影响结论。

## 2. G2 七项（二轮，无 shim）

| # | 项 | 判定 | 关键证据（均为二轮重跑） |
|---|---|---|---|
| G2-1 | 同进程 | **passed** | 真实 `make_app()` boot 成功，`PLUGIN__ENABLE=false`；driver/model/tool/invoker/native_runner 的 pid 全为 `4009994`（V4 为 `4009715`）；`invoker_object_matches_orchestrator=true`、`tool_stack_has_call_tool=true`、`model_stack_has_invoke_llm=true`；e2e 18/18、V4 26/26 |
| G2-2 | 无 RPC | **passed** | `connector_run_runner_calls=0`、`connector_list_runners_calls=0`、`connector_wait_runner_plugin_calls=0`、`runner_api_proxy_inits=0`、`websocket_connects=0`、`ws_controller_inits=0`；V4 8 类 RPC 计数全 0；native 源码禁用字样 0 命中 |
| G2-3 | 无 8765-8766 自调用 | **passed** | 8765/8766 尝试 0 次；唯一 socket 连接为策略代理 `127.0.0.1:42347`；`check_no_flask` exit 0（69 文件）、`check_no_cloud` exit 0（78 文件）；`mcp_invoke_calls=0`、`mcp_get_tools_calls=0` |
| G2-4 | 工具 | **passed** | `verify_g2_tools_round2.json`：`kb_search` / `doc_read` / `doc_write` / `doc_check` / `std_check` **5/5** 通过（经 NativeHostAPI → 真实 ToolManager/HostToolLoader）；`boot_ok=true`、`kb_search_has_source=true`、`doc_read_contains_title=true` |
| G2-5 | 模型 | **passed** | 真实 DeepSeek `deepseek-v4-flash`（`https://api.deepseek.com`、`key_loaded=true`），e2e 2 次模型调用、V4 命中 10 条 `kb_search`；`./scripts/check.sh` 552+53 passed |
| G2-6 | 账本 | **passed** | e2e：`agent_run` 1、`agent_run_event` 4（tool.started/completed、message.completed、run.completed）、`transcript` 2；V4 `complete=true`；`verify_g2_ledger_round2.json` 10/10 场景通过（含取消/重试/终态不可回写/事件幂等） |
| G2-7 | 可回退 | **passed** | LocalAgent 插件源码 108 个文件保留、关键文件在位；`plugin:langbot-team/LocalAgent/default` → `builtin:knowledgehub/LocalAgent/default`；`invoker.py` 的插件 `run_runner` 分支保留；`verify_g2_fallback_round2.json` 8/8 checks 为 true，`g2_7_ok=true` |

## 3. 命令与结果（t8 二轮实跑）

| 命令 | exit | 观察结果 |
|---|---|---|
| `./scripts/check.sh` | 0 | compileall、ruff（含 `src/langbot/pkg/agent`）、`check_no_flask`、`check_no_cloud` 通过；**552 passed** + **53 passed**；`All checks passed!` |
| `.venv/bin/ruff check src/langbot/pkg/agent src/langbot/pkg/provider/tools tests` | 0 | `All checks passed!` |
| `uv run python tools/smoke_native_agent.py --no-plugin-runtime` | 0 | `BOOT ok in 8.33s`、`PID 4009715`、`MODEL deepseek-v4-flash`、`TOOL_CALL_TRACE` 1 次 `kb_search`（命中 10 条、含「来源：」）、`PLUGIN_RPC_COUNTERS {... "total": 0}`、`SAME_PROCESS` 全真、`LEDGER complete=true`、26/26 CHECK、`RESULT PASS` |
| `.venv/bin/python docs/evidence/step-6/verify_g2_e2e.py`（合同原命令） | 0 | `PASS True`，18/18 checks，`meta.deps_shim=null`，同进程 pid `4012468`；结果写入 `verify_g2_e2e.json`（一轮 shim 结果已存为 `verify_g2_e2e_round1.json`），同次结果副本 `verify_g2_e2e_round2.json`（pid `4009994`） |
| `.venv/bin/python docs/evidence/step-6/verify_g2_tools.py --out .../verify_g2_tools_round2.json` | 0 | `PASS True`，5/5 Host 工具 |
| `.venv/bin/python docs/evidence/step-6/verify_g2_ledger.py` | 0 | `PASS True`，10/10 |
| `.venv/bin/python docs/evidence/step-6/verify_g2_fallback.py` | 0 | `G2_7_OK True`、`V4_ENTRY_EXISTS True` |

> 执行方式：全部命令在 `env -u PYTHONPATH -u PYTHONHOME` 下运行，未传 `--deps-shim`；`uv` 用仓库检查脚本同款 `/vol2/@appdata/trim.knowledgehub/tools/uv-venv/bin/uv`（0.14.0，经 `PATH` 提供）。合同原命令 `verify_g2_e2e.py`（不带 `--out`）复跑一次，`verify_g2_e2e.json` 已更新为二轮无 shim 结果；一轮的 `verify_g2_e2e.json`、`verify_g2_ledger.json`、`verify_g2_fallback.json` 分别保留为 `verify_g2_e2e_round1.json`、`verify_g2_ledger_round1.json`、`verify_g2_fallback_round1.json`。

## 4. 密钥与数据边界

- **无密钥泄漏**：用进程内解密出的 DeepSeek 密钥原文扫描 `docs/evidence/step-6/` 全部 **52** 个文件，命中 **0**；`sk-…` 形态命中 **0**；唯一被 `api_key=…` 正则命中的是 `verify_g2_e2e.py:352` 的代码 `api_key = load_legacy_deepseek(...)`，非密钥。6 个二轮日志（v4/e2e/tools/ledger/fallback/check）同样 0 命中。
- **未改生产数据根**：验证只写 `/tmp`（`kb-next-step6-e2e-*`、`kb-next-step6-tools-*`、`kb-next-v4-smoke-*`）与 `docs/evidence/step-6/`；18:02 以来 `kb-next/data`、`kb-next-dev` 修改文件数为 0。`rag-stack/data` 内变化的 `agent/channel/**`、`kb_sync_state.json`、`task_state.json`、`.bm25_build.lock` 由已在运行的生产服务（`uv run main.py`、微信 channel node，均 12 月 16/19 日启动）自身写入；验收只读 `rag-stack/data/config/models.json` 与 `.models_secret`。
- **未改实现代码**：t8 只写 `docs/evidence/step-6/` 与 `/tmp`；`src/`、`tests/`、`pyproject.toml`、`uv.lock` 的改动均来自 t1–t7；未 git commit、未改 `docs/HANDOFF.md`。

## 5. 二轮证据文件

| 文件 | 内容 |
|---|---|
| `verify_g2_e2e.json` / `verify_g2_e2e_round2.json` / `verify_g2_e2e_round2.log` | 无 shim E2E：18/18、deps_shim=null、同进程、账本（前者为合同原命令输出，pid 4012468；后者为同轮带 `--out` 副本，pid 4009994） |
| `v4-smoke-round2.txt` | V4 二轮脱敏原始输出（113 行，含五项必打印与 26 CHECK） |
| `verify_g2_tools_round2.json` / `.log` | 5 个 Host 工具二轮结果 |
| `verify_g2_ledger_round2.json` / `.log` | 账本 10/10 二轮结果 |
| `verify_g2_fallback_round2.json` / `.log` | G2-7 与 F-3/F-5 边界二轮结果 |
| `verify_ruff_round2.txt` | ruff `All checks passed!` |
| `check_round2.txt` | `./scripts/check.sh` 二轮完整输出（552+53 passed） |
| `fixes-f3-f4-f5.md`、`boot-fix.md`、`v4-smoke.md` | t5/t6/t7 修复方证据（本轮核对） |
| `verify_g2_e2e_round1.json`、`verify_g2_ledger_round1.json`、`verify_g2_fallback_round1.json` | 一轮结果的保留副本 |

---

## 第一轮记录（2026-12-19，t4；以下为原始记录，结论已被二轮取代）

### 第一轮结论

**判定：needs_revision（G2 门禁在当前 HEAD 上未通过；阻塞项为实现/交付缺口，而非 Agent 内核功能本身）。**

- **真实 boot 在 HEAD 上失败**：`ModuleNotFoundError: No module named 'markdown'`，补上后仍 `No module named 'litellm'`。施工计划明确「真实 LangBot boot 复验并入第 6 步 G2」；当前 `pyproject.toml`/`uv.lock` 缺这两个依赖（及 litellm 传递依赖），真实应用无法启动，默认对话 Agent 不可达。
- **V4 固定入口缺失**：手册 16.1 的 V4 命令 `uv run python tools/smoke_native_agent.py --no-plugin-runtime` 无对应脚本（`tools/` 下只有 step-0 的 `smoke_native_core.py`），V4 不能按手册执行。
- **功能面复核结果**：把缺失依赖临时装到 `/tmp` 仅经 PYTHONPATH 提供后，真实 boot 成功；**Plugin Runtime 禁用 + 真实 DeepSeek + 真实 kb_search + 内置 Runner 的对话 18/18 项检查通过**（模型 2 次调用、kb_search 命中 5 条、账本/transcript 完整、同进程 pid/调用栈一致、0 次 8765/8766、0 次 Plugin Runtime RPC/WS/代理实例化）。即：**只要补上依赖并添加 V4 脚本，G2-1/G2-5 的真实链路即可通过**（本轮 shim 证据已预演通过）。
- 另有两项非阻塞遗留：内置 Runner + 旧绑定显式 `allowed_workspace_operations` 仍会触达插件安装查询（medium）；`ruff` 验收命令当前 52 个告警（HEAD 基线 54 个，新 native 文件新增 11 个，low）；`session_controls.py` 的 `execution_context` 缺口对内置 Runner 不可达（low，潜在风险）。

### 七项一览

| # | 项 | 当前 HEAD 判定 | 关键证据 |
|---|---|---|---|
| G2-1 | 同进程 | **failed**（真实 boot 被缺依赖阻塞；补依赖后 18/18 通过） | `verify_g2_boot_baseline.json`、`verify_g2_boot_markdown_only.json`、`verify_g2_e2e.json` |
| G2-2 | 无 RPC | passed | `verify_g2_e2e.json→stats`：`run_runner=0`、`runner_api_proxy_inits=0`、`websocket_connects=0`、`ws_controller_inits=0`；native 源码扫描 0 |
| G2-3 | 无自调用 | passed | 8765/8766 0 次；`check_no_flask`/`check_no_cloud` exit 0；`mcp_invoke_calls=0` |
| G2-4 | 工具回归 | passed | `verify_g2_tools.json`：5/5 工具通过；抽取对比 58/58 字节一致 |
| G2-5 | 模型回归 | **failed**（真实模型经 LangBot provider 在 HEAD 无法导入 litellm；补依赖后真实 DeepSeek 成功；其余子项测试通过） | `verify_g2_e2e.json`、`verify_g2_model_and_wiring_tests.txt`（247 passed） |
| G2-6 | 账本 | passed | 真实 orchestrator 写入 agent_run 1 / agent_run_event 4 / transcript 2；`verify_g2_ledger.json` 10/10 |
| G2-7 | 可回退 | passed | `verify_g2_fallback.json`：LocalAgent 插件 108 个文件保留、旧 id 别名、插件路径仍在 |

## 发现（findings）

| ID | 级别 | 问题 | 修复要求 |
|---|---|---|---|
| **F-1** | **blocker** | 真实 LangBot boot 在 HEAD 失败：`BuildAppStage` 构造 `ApplicationAPI` 时 `langbot/pkg/render/templates.py` 导入 `markdown` 失败；临时补上 markdown 后，`modelmgr.initialize()` 加载 `requester/litellmchat.py` 导入 `litellm` 失败。`pyproject.toml`/`uv.lock` 没有这两个包；临时补齐所需的缺失顶层包为 `markdown`、`litellm`（及 litellm 传递依赖 `boto3/botocore/cachetools/fastuuid/importlib_metadata/jmespath/litellm_cli/s3transfer/zipp`）。施工计划要求真实 LangBot boot 复验并入第 6 步 G2；当前默认对话 Agent 在真实应用里不可达。 | 将 `markdown`、`litellm`（及其依赖）加入 `pyproject.toml` 并更新 `uv.lock`（或把非主链路 import 改为延迟/可选），使 `PLUGIN__ENABLE=false` 下真实 boot 成功；然后不加 `--deps-shim` 重跑 `verify_g2_e2e.py`，重出 G2-1/G2-5 证据。 |
| **F-2** | **high** | V4 固定入口 `tools/smoke_native_agent.py` 不存在。手册 16.1 规定 V4 命令与通过标准（同进程、0 plugin RPC、知识工具+模型调用成功、账本完整），6.6 还要求打印 pid、工具 trace、plugin RPC 计数、模型名、同进程断言。当前只能由本验收的 `docs/evidence/step-6/verify_g2_e2e.py` 代跑。 | 新增 `tools/smoke_native_agent.py --no-plugin-runtime`（可复用本验收脚本的链路与断言），按手册输出五项信息，并在 `check.sh`/证据中给出运行结果。 |
| **F-3** | **medium** | 内置 Runner 若搭配旧绑定里显式保留的 `allowed_workspace_operations`，`AgentResourceBuilder._build_workspace_operations_from_binding` 仍会调用 `installation_for_run` → `plugin_connector.require_workspace_context` / `_setting_for_plugin`；Plugin Runtime 禁用时直接抛错（探针：`verify_g2_fallback.json→workspace_operations_edge`）。内置 descriptor 已去除 `workspace_operations` 权限，默认 LocalAgent 配置也不设置该项，故主链路不受影响，但「旧绑定显式选择 + 切内置 Runner」会踩中。 | 对 `descriptor.source == 'builtin'` 直接返回 `[]`（或与 descriptor.permissions 求交），不再触达插件安装查询；补一条「内置 Runner + 旧 workspace_operations 绑定」回归测试。 |
| **F-4** | **low** | 合同 Verify 的 `ruff check src/langbot/pkg/agent src/langbot/pkg/provider/tools tests` exit 1：当前 52 个错误（HEAD 基线 54 个）；新增 native 文件贡献 11 个（`E501`×10、`I001`×1，见 `verify_ruff_new_files.txt`）；`check.sh` 的 ruff 范围不含 `src/langbot/pkg/agent`，所以门禁未拦。 | 把 `src/langbot/pkg/agent` 纳入 `check.sh` ruff 范围，修掉新增 11 个告警（或加精确 per-file-ignores）；既有 41 个跟踪文件告警可另行清理。 |
| **F-5** | **low** | `session_controls.py` 调 `orchestrator.invoker.invoke(descriptor, payload)` 未传 `execution_context`。当前对内置 Runner 不可达：内置 descriptor 的 `raw_manifest.metadata` 只有 `supports_resume`，`session_controls.declaration()` 返回 `None`（`verify_g2_fallback.json→session_controls`）。若将来给内置 Runner 声明 session_controls，该路径会因 run session 解析不到 Workspace 而失败。 | 在调用点传 `execution_context`，或在声明处显式拒绝 builtin；并加测试固定该约束。 |
| **F-6** | **low（观察项）** | Box：`BOX__ENABLED=true` 时真实 boot 与 Box runtime（stdio、docker 后端）初始化成功，同一 G2 对话 18/18 通过（`verify_g2_e2e_box.json`）；但该对话未授予 sandbox 工具/附件，未执行真实的 Box 会话创建、exec、文件导出。HostAPI 的 Box 方法仅由 `test_host_api.py` 的替身服务覆盖。G2 七项不要求 Box。 | 如后续步骤要主 Agent 使用 Box，补一个真实 Box 会话/导出冒烟；否则在 G2 结论中明确 Box sandbox 执行不在本门范围。 |

其余交接项：
- 旧配置 `plugin:langbot-team/LocalAgent/default` 只在读取/配置解析时映射为内置 id，未对数据库行做批量改写；`configure_local_agent` 会继承旧 `runner_config`（`test_native_runner_wiring.py` 覆盖）。可接受，记为已知边界。
- `/mcp` 在 boot 日志中仍以 API-key 认证挂载（上游行为，第 11 步清退）；本步主 Agent 对话期间 0 次 MCP 工具调用、0 次 8765/8766/云接口自调用。

## 验收环境与方法

| 项 | 值 |
|---|---|
| 仓库 / HEAD | `/vol2/@appdata/trim.knowledgehub/kb-next`，`bc946f8`（第 5 步通过；第 6 步为未提交工作区） |
| Python / venv | `.venv/bin/python`（Python 3.12.16） |
| 真实 boot 方式 | 临时根内生成 `data/config.yaml`（模板）+ 环境覆盖 `PLUGIN__ENABLE=false`、`BOX__ENABLED=false`（Box 专项另开 true）、`KB_*` 指向独立根；`langbot.pkg.core.boot.make_app()` 真实装配 |
| 临时根（全部在 `/tmp`） | `kb-next-step6-e2e-*`（E2E）、`kb-next-step6-ledger-*`、`kb-next-step6-tools-*`、`kb-next-step6-extract-*`；不写 `kb-next/data`、不写 `rag-stack/data`、不启生产服务、不动 `kb-next-dev` 数据 |
| 只读复用 | 知识测试根 `kb-next-dev/step-4-kb-root`（107122 块）；旧模型文件 `rag-stack/models/...`（只读，供 kb_search 向量检索；不写） |
| 密钥 | 旧 `rag-stack/data/config/models.json` + `.models_secret` 仅在进程内解密；证据只写模型名/base_url/`key_loaded`；已用脚本确认密钥字符串不在 `verify_g2_e2e.json`/`.log` 中 |
| 缺失依赖 shim | 把 `markdown`、`litellm` 及其传递依赖装到 `/tmp/g2-minshim`（`uv pip install --target`），仅经 `--deps-shim` 加 PYTHONPATH；**未改 `.venv`、`pyproject.toml`、`uv.lock`** |
| 真实模型 | DeepSeek `deepseek-v4-flash`，base `https://api.deepseek.com`，经 LangBot 真实 `deepseek-chat-completions` provider/requester（litellm）调用；出站只走环境策略代理 `127.0.0.1:42347` |

## G2 逐项复核

### G2-1 同进程（真实 boot + Plugin Runtime 禁用）

**HEAD 现状（失败）**

```text
$ .venv/bin/python docs/evidence/step-6/verify_g2_e2e.py --out docs/evidence/step-6/verify_g2_boot_baseline.json
boot_ok=false, boot_error="ModuleNotFoundError: No module named 'markdown'"   # exit 1
$ # 仅补 markdown 到临时 shim
boot_ok=false, boot_error="ModuleNotFoundError: No module named 'litellm'"   # exit 1
```
证据：`verify_g2_boot_baseline.{json,log}`、`verify_g2_boot_markdown_only.{json,log}`。

**补依赖后的真实链路（通过）**

```text
$ .venv/bin/python docs/evidence/step-6/verify_g2_e2e.py --deps-shim /tmp/g2-minshim
PASS True   # checks 18/18
```
- boot：`make_app()` 成功，`plugin_runtime.is_enable_plugin=false`，`PluginRuntimeConnector`。
- Runner：`AgentRunOrchestrator.run()` → `RunnerInvoker`（descriptor `builtin:knowledgehub/LocalAgent/default`，`source='builtin'`）→ `NativeAgentRunner.invoke` → `NativeHostAPI` → 真实 `ToolManager`/`HostToolLoader`/`kb_core` 工具与真实 DeepSeek provider。
- 对话：用户消息要求先调用 `kb_search`；模型第 1 轮发工具调用，第 2 轮给出最终答复；共 2 次模型调用、1 次 `kb_search`，工具结果含 5 条命中与「来源：」。
- 同进程断言：driver pid = 模型调用 pid = 工具调用 pid = `3991339`；工具线程 `MainThread`；工具/模型调用栈含 `invoke_llm`/`call_tool`/`execute_func_call` 等 HostAPI 帧（`verify_g2_e2e.json→same_process`）。
- 账本：`agent_run` 1 条 completed；`agent_run_event` 4 条（`tool.call.started/completed`、`message.completed`、`run.completed`）；`transcript` 2 条（user/assistant）（同上 `ledger`）。
- 证据：`verify_g2_e2e.json/.log`；Box 开启变体 `verify_g2_e2e_box.json/.log` 同样 18/18。

**结论：** 功能链路在同进程真实组件下成立；但 HEAD 原样无法 boot，按计划中的「真实 LangBot boot 并入 G2」判定本项在 HEAD 上不通过，修复 F-1 后预期转通过。

### G2-2 无 RPC / 无代理实例化

同一真实 E2E 中，在 boot 前对以下目标打桩计数（`verify_g2_e2e.py`）：

| 观测点 | 结果 |
|---|---|
| `PluginRuntimeConnector.run_runner` | 0 |
| `PluginRuntimeConnector.list_runners` | 0 |
| `PluginRuntimeConnector.wait_for_runner_plugin` | 0 |
| `RunnerAPIProxy.__init__` | 0 |
| `websockets.connect` | 0 |
| SDK `WebSocketClientController.__init__` | 0 |
| 日志中 `run_runner`/`plugin runtime`/`RPC`/`ws://` 关键字 | 仅本验收自己打印的 CHECK/RPC_COUNTERS 行；无 Plugin Runtime RPC 日志 |
| native 源码禁用字样（`RunnerAPIProxy\|plugin_connector\|PluginRuntimeConnector\|proxies.runner\|run_runner`，排除 `localagent/`） | 0 命中（`verify_scans.txt`、`test_native_boundary.py`） |

`plugin_connector` 在 boot 时处于禁用态，E2E 期间未初始化控制通道；`RunnerInvoker` 对内置 descriptor 直接走 `NativeAgentRunner`，插件 `run_runner` 分支保留但未执行。**通过。**

### G2-3 无 8765/8766/MCP 自调用

| 观测点 | 结果 |
|---|---|
| socket `connect`/`connect_ex` 对 `127.0.0.1/localhost/::1` 的 8765/8766 | 0 次（命中即抛错拦截）；全部连接只有 `127.0.0.1:42347`（环境策略代理，DeepSeek 出站） |
| `tools/check_no_flask.py` | exit 0：`OK: 69 个 kb_core 文件，无 Flask/Quart/LangBot/旧模型管理器/自调用` |
| `tools/check_no_cloud.py` | exit 0：`OK: 扫描 78 个产品面文件，无 LangBot 云/市场域名；首屏无上游品牌` |
| `MCPLoader.invoke_tool` | 0 次（`verify_g2_e2e.json→stats.mcp_invoke_calls`）；MCP 服务器库内 0 个 |
| 工具验收脚本（5 工具） | 8765/8766 0 次；唯一外部连接 `111.203.12.45:443`（`std_check` 访问国家标准全文公开系统，属工具自身外网检索） |

注：boot 日志仍显示 `/mcp` 上游服务端挂载（第 11 步才清退），本步未产生任何 MCP 客户端请求。**通过。**

### G2-4 工具回归

`verify_g2_tools.py` 使用真实 boot 的 core、真实 `NativeHostAPI.call_tool` → 真实 `ToolManager.execute_func_call`（`source_ref={'source':'host','source_id':None}`）→ 真实 `HostToolLoader` → 真实 `kb_core.tools`：

| 工具 | 结果 | 关键输出 |
|---|---|---|
| `kb_search` | ok | 检索「网络安全等级保护」命中 3 条（真实知识测试根），含「来源：…相关度：58%」 |
| `doc_write` | ok | 生成 `/tmp/kb-next-step6-tools-.../outputs/G2 验收测试文档_20261219_174729.docx`（38 KB） |
| `doc_read` | ok | 读回标题/作者/日期/正文，含「G2 验收测试文档」 |
| `doc_check` | ok | 100 分，无阻塞/严重/一般/提示问题 |
| `std_check` | ok | `GB/T 22239-2019` → 现行（国家标准全文公开系统），`all_current=true` |

- 5 个工具 `get_tool_detail` 均返回正确名称；`checks 10/10`（`verify_g2_tools.json`）。
- 口径与旧一致：`scripts/extract_kb_core.py --source ../rag-stack --target <临时目录>` 抽出的 58 个文件与 `src/kb_core` 对应文件 **58/58 字节一致**（`verify_g2_extract_diff.txt`；其余 11 个为产品手写文件，不在抽取映射内）。HostToolLoader 成功返回 `ToolResult.content`、失败返回 `ERROR:` 的口径未变（第 5 步验收与 `test_host_tools.py` 覆盖）。
- 证据：`verify_g2_tools.json/.log`、`verify_g2_extract_diff.txt`。**通过**（需按 F-1 补齐 boot 依赖）。

### G2-5 模型回归

**真实模型冒烟（补依赖后通过，HEAD 上被 F-1 阻塞）**

- 经 LangBot 真实 `ModelProviderService.create_provider` / `LLMModelsService.create_llm_model` 建立 `knowledgehub-deepseek-g2` provider（`deepseek-chat-completions`）与 `deepseek-v4-flash` 模型，真实调用 2 次（工具前/工具后），模型返回最终答复并引用 kb_search 结果（`verify_g2_e2e.json→model`、`run.assistant_text`）。
- 结论口径：模型名 `deepseek-v4-flash`、base `https://api.deepseek.com`；key 仅进程内解密（`key_loaded=true`，不打印/不落盘；已确认证据文件不含密钥）。
- HEAD 上 `litellm` 缺失，LangBot 的 DeepSeek requester 无法导入 → 真实 provider 路径不可用（F-1）。

**子项（上游 LocalAgent 迁移测试 + 本仓库定向测试，247 passed）**

| 子项 | 证据（`verify_g2_model_and_wiring_tests.txt` / 源码） |
|---|---|
| 备用模型切换 | `tests/native_agent/test_runner.py`：`test_primary_success_no_fallback`、`test_non_streaming_fallback`、`test_streaming_fallback_before_first_chunk`、`test_streaming_failure_after_first_chunk_no_fallback`、`test_invoke_with_fallback_logs_failed_primary_model`；`test_master_parity.py` 推理配置跨 fallback |
| 推理档位 | `tests/native_agent/test_host_api.py::test_model_invoke_usage_stream_and_token_counting`（`reasoning_level="high"` → override `{'level':'high'}`）；`test_master_parity.py::test_reasoning_config_preserved_through_fallback_and_committed_tool_round` |
| 最大工具轮数 | `tests/native_agent/test_runner.py::test_max_tool_iterations`、`test_streaming_tool_loop_stops_at_iteration_limit`（配置 2 轮，工具调用 2 次后停止并提示上限） |
| 超时 | `test_runner.py::test_run_timeout_returns_failed_result`、`test_timeout_zero_disables_local_runner_deadline`、`test_host_deadline_exceeded_maps_to_runner_timeout`、`test_invoke_maps_local_timeout_to_run_failed_frame` |
| 取消 | `test_runner.py::test_streaming_run_cancel_e2e_emits_cancelled_failure`、`test_non_streaming_cancel_before_agent_end_does_not_complete`、`test_native_runner_invoke.py::test_invoke_maps_cancellation_to_run_failed_frame`、`test_run_controls.py` 5 项 |
| 历史分页 | `tests/native_agent/test_host_api.py::test_history_page_search_and_prompt`（分页、搜索、越权/能力关闭）；`test_runner.py::test_history_is_pulled_from_host_api` |
| 附件读取 | `tests/native_agent/test_host_api.py::test_input_attachment_reads_and_render`（bytes/chunk/render/能力关闭）；`test_agent_core.py::test_attachment_tokens_participate_in_budget_and_cannot_be_silently_dropped` |
| 输出文件登记 | `tests/native_agent/test_host_api.py::test_box_status_acquire_bind_import_export_and_outputs`（`register_run_output`/`read_run_file`/`commit_run_files`，含重复登记幂等）；`tests/product/test_host_tools.py` 产物登记 |

定向测试命令：`.venv/bin/pytest tests/native_agent/test_model_calling.py tests/native_agent/test_master_parity.py tests/native_agent/test_runner.py tests/native_agent/test_run_controls.py tests/native_agent/test_turn_contracts.py tests/native_agent/test_host_api.py tests/native_agent/test_native_runner_invoke.py tests/native_agent/test_native_boundary.py tests/product/test_native_runner_wiring.py -q` → **247 passed**。

**结论：** 真实 DeepSeek 与全部子项在补齐 F-1 依赖后通过；HEAD 上因 litellm 缺失，真实模型 provider 路径不可用，本项在 HEAD 判定不通过。

### G2-6 账本

真实 orchestrator 运行（补依赖后的 E2E）写库：

| 表 | 写入 |
|---|---|
| `agent_run` | 1 条：`run_id=11cbc941-…`，`runner_id=builtin:knowledgehub/LocalAgent/default`，`status=completed`，`status_reason=stop`，workspace/conversation 正确 |
| `agent_run_event` | 4 条：`tool.call.started`(1)、`tool.call.completed`(2)、`message.completed`(3)、`run.completed`(4)，`source=runner`，sequence 连续 |
| `transcript` | 2 条：`user`（run_id NULL）与 `assistant`（run_id=本次 run），会话/内容正确 |

取消/重试/终态不变量（`verify_g2_ledger.py`，真实 `RunLedgerStore` + 真实 SQLite 表，10/10）：

| 场景 | 结果 |
|---|---|
| 创建 running → `request_cancel` → `finalize(cancelled)` | `cancel_requested_at`/`finished_at` 已写，终态 cancelled |
| cancelled 后再 `finalize(completed)` | 抛 `TerminalRunTransitionError`，状态仍 cancelled（无假成功） |
| 重复 `append_event` 同 `(run_id, sequence)` | 幂等返回既有行，事件数不增（2 行） |
| cancelled → `retry_run` | 状态 queued，`metadata.retry_count=1`，事件历史保留（2 行） |
| retry 后 `finalize(completed)` + 重复 append seq=2 | completed；事件仍 2 行（不重复） |
| completed 后再 `finalize(cancelled)` | 抛错，状态仍 completed |
| 非终态 run 的 `retry_run` | 抛 `ValueError`（拒绝重放运行中的任务） |
| 终态 run 的 `request_cancel` | no-op 返回 None |
| Runner 取消/超时协议帧 | `test_native_runner_invoke.py::test_invoke_maps_cancellation_to_run_failed_frame`、`test_invoke_maps_local_timeout_to_run_failed_frame`；`test_runner.py` 取消/超时用例通过 |

说明：本轮真实 E2E 未在运行中触发一次真实取消（避免对真实模型会话做时序竞态）；取消/重试不变量在账本层用真实 store 验证，Runner 层的取消/超时帧由迁移单测覆盖。**通过。**

### G2-7 可回退

| 检查 | 结果 |
|---|---|
| LocalAgent 插件源码/配置保留 | `src/langbot/pkg/agent/native/localagent/` 存在，**108 个文件**；`components/runner/default.yaml`、`pkg/agent_core/loop.py`、`pkg/agent_core/langbot.py`、`pkg/box.py`、`main.py` 均在（`verify_g2_fallback.json→localagent_plugin`） |
| 旧 id 仍可识别 | `canonical_runner_id('plugin:langbot-team/LocalAgent/default') == 'builtin:knowledgehub/LocalAgent/default'`；旧 id 仍按 plugin id 解析 |
| 插件 Runner 路径保留 | `RunnerInvoker` 仍含 `run_runner` 分支（`invoker.py`）；`test_native_runner_wiring.py` 验证「插件路径不变 / 插件禁用报错」 |
| 内置 Runner 不要求安装插件 | `RunnerRegistry` 无条件并入内置 descriptor；`get()` 内置 id 不触达插件；旧 id 仅作别名 |

证据：`verify_g2_fallback.json/.log`、`tests/product/test_native_runner_wiring.py`（11 项）。**通过；G2 通过前未删除 LocalAgent 源码/配置。**

## 交接边界复核（队长指定）

1. **真实 boot + 真实 DeepSeek + 真实 kb_search + Box**：真实 boot/DeepSeek/kb_search 已按上文跑通（需临时补 F-1 依赖）；Box 开启时 Box runtime 初始化成功且对话 18/18 通过，但未做真实 sandbox 会话/exec（见 F-6）。
2. **`session_controls.py` 未传 `execution_context`**：对内置 Runner 不可达（`declaration()` 为 None，`raw_manifest` 无 `session_controls`），不影响 G2；列为 F-5 潜在风险。
3. **`resource_builder` 的 workspace_operations 分支**：已复现触达插件安装查询（`verify_g2_fallback.json→workspace_operations_edge`）；默认配置不受影响，列为 F-3（medium）。
4. **旧配置只做别名兼容、未行内迁移**：核实为读时映射 + `configure_local_agent` 写入时继承旧 `runner_config`（`test_native_runner_wiring.py`）；无隐式批量改写，接受为已知边界。

## 命令与证据

| 命令 | 结果 | 证据 |
|---|---|---|
| `./scripts/check.sh` | **exit 0**：compileall/ruff（限定范围）/check_no_flask/check_no_cloud 通过；pytest product+native_agent **549 passed**；kb_core+legacy **53 passed** | `check.txt` |
| `.venv/bin/pytest tests/native_agent tests/product -q` | **exit 0，549 passed** | `verify_pytest.txt` |
| `.venv/bin/ruff check src/langbot/pkg/agent src/langbot/pkg/provider/tools tests` | **exit 1，52 errors**（HEAD 同命令基线 54 errors；新 native 文件 11 个） | `verify_ruff.txt`、`verify_ruff_baseline_head.txt`、`verify_ruff_new_files.txt` |
| `python tools/check_no_flask.py` / `tools/check_no_cloud.py` | exit 0 / exit 0 | `verify_scans.txt`、`check.txt` |
| `.venv/bin/pytest <G2-5 定向 9 个文件> -q` | **247 passed** | `verify_g2_model_and_wiring_tests.txt` |
| `.venv/bin/python docs/evidence/step-6/verify_g2_e2e.py --out docs/evidence/step-6/verify_g2_boot_baseline.json` | exit 1：`markdown` 缺失（HEAD 原样） | `verify_g2_boot_baseline.{json,log}` |
| `.venv/bin/python docs/evidence/step-6/verify_g2_e2e.py --deps-shim /tmp/g2-shim-markdown-only ...` | exit 1：`litellm` 缺失 | `verify_g2_boot_markdown_only.{json,log}` |
| `.venv/bin/python docs/evidence/step-6/verify_g2_e2e.py --deps-shim /tmp/g2-minshim` | **exit 0，PASS，18/18 checks** | `verify_g2_e2e.{json,log}` |
| 同上 `--box-enabled` | **exit 0，PASS，18/18** | `verify_g2_e2e_box.{json,log}` |
| `.venv/bin/python docs/evidence/step-6/verify_g2_tools.py --deps-shim /tmp/g2-minshim` | **exit 0，5/5 工具** | `verify_g2_tools.{json,log}` |
| `.venv/bin/python docs/evidence/step-6/verify_g2_ledger.py` | **exit 0，10/10** | `verify_g2_ledger.{json,log}` |
| `.venv/bin/python docs/evidence/step-6/verify_g2_fallback.py` | exit 0（G2-7 三项 true；V4/workspace_ops 两项 false 已记入发现） | `verify_g2_fallback.{json,log}` |
| `.venv/bin/python scripts/extract_kb_core.py --source ../rag-stack --target /tmp/...` + 逐文件对比 | exit 0；58/58 字节一致 | `verify_g2_extract.log`、`verify_g2_extract_diff.txt` |

## 只写范围与复跑

- 验收新增/修改仅位于 `docs/evidence/step-6/`；其余写入在 `/tmp/kb-next-step6-*`、`/tmp/g2-deps`、`/tmp/g2-minshim` 等临时根。`git status` 中 `src/`、`tests/` 的改动均为 t1/t2/t3 既有未提交实现（`verify_git_state.txt`）；未提交 git。
- 复跑（修复 F-1 后应去掉 `--deps-shim`）：

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next
.venv/bin/python docs/evidence/step-6/verify_g2_e2e.py            # 真实 boot + DeepSeek + kb_search + 账本
.venv/bin/python docs/evidence/step-6/verify_g2_tools.py         # 5 个 Host 工具
.venv/bin/python docs/evidence/step-6/verify_g2_ledger.py        # 取消/重试/终态
.venv/bin/python docs/evidence/step-6/verify_g2_fallback.py      # 可回退与边界
./scripts/check.sh
.venv/bin/pytest tests/native_agent tests/product -q
.venv/bin/ruff check src/langbot/pkg/agent src/langbot/pkg/provider/tools tests
```

- 下一轮（`verify_round2`）应复核：① F-1 依赖入 `pyproject/uv.lock` 后无 shim 真实 boot；② F-2 `tools/smoke_native_agent.py --no-plugin-runtime` 按手册输出；③ F-3 内置 Runner + workspace_operations 绑定不再触插件；④ F-4 ruff 与 check.sh 范围；⑤ F-5 调用点或约束；⑥ 若主 Agent 需要 Box，补 F-6 真实 sandbox 冒烟。
