# 第 6 步收口审查（t9 / review round 1）

- 日期：2026-12-19（Asia/Shanghai）
- 审查人：verifier（独立验收专员；只读审查，未改实现代码、未改既有证据结论、未提交 git）
- 被审任务：t7（V4 冒烟入口），并覆盖 t5（F-1）、t6（F-3/F-4/F-5）、t3 接线与第 6 步最终 G2 结论
- 审查对象：`/vol2/@appdata/trim.knowledgehub/kb-next` 最终工作树（HEAD `bc946f8` + 第 6 步未提交改动）
- 依据：`verify.md`（二轮）、`boot-fix.md`、`fixes-f3-f4-f5.md`、`v4-smoke.md`、`integration.md`、`kernel.md`、`host-api.md` 及 t8 二轮证据 JSON/日志
- **审查结论：pass（无 blocker/high/medium 发现，G2 门禁通过，可交付）**。F-1–F-5 全部关闭；F-6 在 `verify.md` 与 `docs/ISSUES.md` 中明确为观察项且不阻塞 G2；t5/t6/t7 的最终改动与 t8 证据一致。

## 1. 逐条审查

| 项 | 级别 | 实现核对（最终工作树） | 证据核对（t8 / 二轮） | 结论 |
|---|---|---|---|---|
| F-1 依赖修复（t5） | blocker | `pyproject.toml` diff 仅 +3 行：注释 + `litellm>=1.108.3`、`markdown>=3.6`；`uv.lock` diff 为 177 insertions / 0 deletions；本次复跑 `uv lock --check` exit 0 | `verify_g2_e2e_noshim.json` `pass=true`、`meta.deps_shim=null`；二轮 `verify_g2_e2e.json` `pass=true`、18/18、`deps_shim=null`、boot 正常；V4 boot 8.33s、`plugin_runtime=false` | **关闭** |
| F-2 V4 入口（t7） | high | `tools/smoke_native_agent.py` 存在（34,780 字节），`--no-plugin-runtime`；输出段（约 L767–L830）明确打印 `PID`、`MODEL`、`TOOL_CALL_TRACE`、`PLUGIN_RPC_COUNTERS`、`SAME_PROCESS`，另有 `LEDGER`、`SOCKET_CONNECTS`、`CHECK *`、`RESULT`；数据根指向 `/tmp/kb-next-v4-smoke-*`（L268/L316）；输出经 `sanitize()`（L84）；`check.sh` ruff 含 `tools` | `v4-smoke-round2.txt`：`RESULT PASS`，26/26 CHECK 为 True，`PID 4009715`、`MODEL deepseek-v4-flash`、`PLUGIN_RPC_COUNTERS ... "total": 0`、`SAME_PROCESS` 全真、`LEDGER ... "complete": true`、账本 1/4/2 | **关闭** |
| F-3 workspace_operations 隔离（t6） | medium | `resource_builder.py:214-218` 在读取 `allowed_workspace_operations` 与调用 `installation_for_run` 之前 `if descriptor.source == 'builtin': return []`（L217-218）；回归测试 `tests/product/test_native_runner_wiring.py:514` 用抛错的 `_UntouchableConnector` 断言内置返回 `[]`，并用同旧绑定对插件断言仍触达 `_setting_for_plugin` | `verify_g2_fallback_round2.json`：`builtin_with_workspace_ops_does_not_touch_plugin_registry=true`、`other_findings.workspace_operations_edge_touches_plugin=false` | **关闭** |
| F-4 ruff 门禁（t6） | low | `scripts/check.sh:19` ruff 范围已包含 `src/langbot/pkg/agent`；本次复跑 `ruff check src/langbot/pkg/agent src/langbot/pkg/provider/tools tests` → `All checks passed!`（exit 0） | `verify_ruff_round2.txt`：`All checks passed!`；`check_round2.txt`：`All checks passed!`、552 + 53 passed | **关闭** |
| F-5 session_controls（t6） | low | `session_controls.py:24-25` `declaration()` 对 `source == 'builtin'` 返回 `None`；`session_operation` 调 `invoker.invoke(descriptor, payload, execution_context=context)`（L125）；测试 `test_session_controls_declaration_explicitly_rejects_builtin_runner`（L559）与 `test_session_operation_passes_execution_context_to_invoker`（L586）存在且覆盖 builtin 拒绝 / 插件仍返回 / `execution_context is EXECUTION_CONTEXT` | `verify_g2_fallback_round2.json`：`session_controls_unreachable_for_builtin=true`、`invoke_call_site_omits_execution_context=false` | **关闭** |
| F-6 Box | 观察项 | 未改；HostAPI Box 方法仅由测试替身覆盖 | `verify.md` 明示「F-6 Box 观察项（非门禁）」；`docs/ISSUES.md` S-203 记为观察项 | **观察项，不阻塞 G2** |

## 2. t6 附带改动核对

- 循环导入：`runner/context_builder.py` 将仅用于类型标注的 `from ...core import app` 移入 `if typing.TYPE_CHECKING:`（文件已有 `from __future__ import annotations`）；当前 `ruff` 与 `check.sh` 全过，`import langbot.pkg.agent.native.descriptor` 可用。
- ruff 清理性质：抽查 `runner/{binding_resolver,config_resolver,config_schema,context_extensions,default_config,event_log_store,query_entry_adapter,platform_tools}.py` 的 diff，非 import 改动仅见既有 t1/t2 语义所需与 `E501` 拆行、`E712`（`is_default == True` → `is_default`）、`F821` 导入；未见 t6 夹带功能改动。`resource_builder.py` / `session_controls.py` 的 t6 功能改动与 F-3/F-5 描述一致。
- `t6` 报告称 `check.sh` 的 ruff 范围含 `tools`：实际 `tools` 位于续行（`scripts/check.sh:19-20`），执行范围一致，不构成发现。

## 3. t3 接线最终工作树核对

- 接线文件与 `integration.md` 一致：`runner/{id,descriptor,registry,invoker,orchestrator,config_resolver}.py`、`api/http/service/{agent,pipeline,workflow_builder}.py`、`plugin/handler.py`（`host` 来源冻结校验 + 复用抽取的 `host_services`）；旧 id 别名、内置优先、插件路径保留均有对应代码与测试。
- `tests/product/test_native_runner_wiring.py` 由 t3 的 10 项扩展为 13 项（t6 新增 F-3/F-5 三项），证据与文件一致。
- `integration.md` 第 4 节遗留 #2（`session_controls` 未传 `execution_context`）与 #4（`workspace_operations` 触达插件）已分别由 t6 的 F-5、F-3 修复关闭；#1 真实 G2 由 t4/t8 完成；#3（旧配置行只在读取时别名映射、不批量改写）与 #5（其它产品 UI 文案）为已记录的低风险边界，不属于 blocker/high/medium；`kernel.md` §5 的 SDK 传递加载（无实例化/无 RPC）与 `host-api.md` §6 的 Box/平台适配器真实回传属观察/后续范围，均未发现新的 blocker/high/medium。

## 4. 证据一致性（程序化核对）

- 实现路径自 t8 运行以来无变更：`src/langbot/pkg/agent`、`src/langbot/pkg/api`、`src/langbot/pkg/plugin`、`tools`、`tests`、`pyproject.toml`、`uv.lock`、`scripts/check.sh` 中，18:03 之后修改文件数 **0**，故 t8（18:03–18:06）证据适用于当前工作树。
- 二轮 JSON/日志核对结果：E2E `pass=True`、18/18、`deps_shim=null`、`plugin_runtime.is_enable_plugin=false`、账本 1/4/2、模型调用 2、RPC 计数 0/0/0、MCP 0/0；工具 5/5；账本 10/10；可回退 8/8 且 `g2_7_ok=true`；V4 `RESULT PASS`、26 项 CHECK、五项必打印齐全。
- 本次审查复跑（2026-12-19，`env -u PYTHONPATH -u PYTHONHOME`，无 shim）：`ruff check src/langbot/pkg/agent src/langbot/pkg/provider/tools tests` → exit 0 `All checks passed!`；`./scripts/check.sh` → exit 0，`552 passed` + `53 passed`、`All checks passed!`。
- `verify.md` 二轮章节记录了 F-1–F-5 关闭表、G2 七项表、命令结果、密钥/数据边界与证据清单；`boot-fix.md`、`fixes-f3-f4-f5.md`、`v4-smoke.md` 与上述结果无矛盾。

## 5. 非阻塞观察项（不要求返工）

1. **F-6 Box**：真实 Box 会话创建 / exec / 文件导出未执行，属后续范围；G2 七项不要求 Box。
2. **`verify_g2_e2e.py` 头部说明**仍描述 F-1 修复前的基线（缺 markdown/litellm、`--deps-shim` 用途）；脚本未被修改，属基线说明的历史措辞，不影响二轮结果。
3. **`integration.md` 遗留 #2/#4** 是 t3 时点的记录，现已被 t6 关闭；为保持证据只读，本审查未改写该文件，关闭关系记录在 `verify.md` 二轮章节与本报告。
4. **SDK 传递加载**（`kernel.md` §5）：`langbot_plugin` 包初始化仍会加载代理模块（无实例化/无 RPC），属已知低风险。
5. 清理：`docs/evidence/step-6/__pycache__`（t8 扫描证据时 importlib 生成的 `.pyc`）已删除，非证据文件。

## 6. 审查判定

- **Verdict：pass**。
- F-1–F-5 全部关闭；无 blocker/high/medium 遗留；F-6 明确为观察项且不阻塞 G2；t5/t6/t7 改动与 t8 证据、`check.sh`（552+53 passed）与 ruff 0 的结果一致。第 6 步满足 G2 门禁，可进入提交与交接（由队长执行）。
- 本审查未修改实现代码或既有证据结论，仅新增本 `review.md` 并删除上述 `__pycache__`。
