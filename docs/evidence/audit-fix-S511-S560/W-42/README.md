# W-42 / S-552 证据说明：工具授权/调用审计传播 case_id

范围：仅 **W-42 / S-552**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未启动服务；未真实调用模型。

- 开工 HEAD：`be552372`（W-41 / S-551，`sync-055`），工作区干净。
- 根因：`run()` 在 prepare 工作流节点创建 case 之前调用 `_prepare_run_tools`，节点 `_writing_audit['case_id']` 写空，`record_tool_plan` 未传 case_id；之后 `prepare_case` 自己新生成 `uuid.uuid4()`，同一运行的两个 id 不关联，A4/A7/A8 的工具授权/调用日志无法按案例查。

## 修法

- `run()` 的 T3-4 工具准备块在 `_prepare_run_tools` 前给本轮 prep 预分配 `case_id = uuid.uuid4().hex`（写入传给 workflow 的 prep）。
- `_prepare_run_tools`：读取 `prep['case_id']`，写进每个 agent 的 `_writing_audit['case_id']`（后续 `workflow/agents.py` 写 `writing.tool.call` 时从上下文带出），并作为 `case_id` 传给 `record_tool_plan`，使 `writing.tool.granted`/`writing.tool.denied` 日志也具案例 id。
- `prepare_case`：在建 case 前读取 `payload/prep` 的预分配 id（无预分配时仍生成 uuid），case 与授权/调用日志共用同一 `case_id`；不改工具授权/拒绝逻辑或 readiness，未授权仍 denied 并阻断。
- 新增/扩充 `test_writing_tools.py`：既有 `_prepare_run_tools` 用例断言节点/计划审计 case_id=case-1；新增两案例 A/B 连续准备，断言节点和两次 record_tool_plan 的 case_id 各自正确、不串。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行更新后的两个工具审计用例 → **2 failed, 14 deselected**，exit 1；旧 `_writing_audit` 仍为空、record_tool_plan 无 case_id。
- `targeted-green.txt`：`tests/product/test_writing_tools.py tests/product/test_writing_readiness.py` → **32 passed**，exit 0。
- `ruff.txt`：`ruff check src/langbot/pkg/product/writing.py tests/product/test_writing_tools.py` → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1391 passed + 171 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1390+171，本项新增 1 个用例即 1391+171）。

## 行为边界

- 同一运行的 prepare 授权计划、各 Agent `_writing_audit`、后续 A4/A7/A8 `writing.tool.call` 使用同一 case_id；两个不同案例连续/并发准备时各用各的 id，不串。
- 未授权工具仍在 role plan denied/readiness 中拒绝并写 denied 日志；未放宽授权白名单/工具边界；未改 workflow 骨架/接口 schema/存储表结构。
- 现有 `record_tool_plan`/`writing_tool_context` 接口未变（只是传入正确 case_id）；prep case_id 缺失的旧直接调用路径仍可为空，但正常 run 路径已预分配；实际服务/真实模型未跑。
- 计划外发现：无新增待修。

## 工作区核对

改动仅 `kb-next/src/langbot/pkg/product/writing.py`、`kb-next/tests/product/test_writing_tools.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
