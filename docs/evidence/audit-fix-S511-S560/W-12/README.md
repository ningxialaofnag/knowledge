# W-12 / S-517 证据说明：本次运行解析的模型贯通 A5/A6 并发审校并断言实际 payload

范围：仅 **W-12 / S-517**。未做其他审计项；未提交 git、未推送、未重启服务；未改 NAS/配置/版本/发布；未修改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`。开工 HEAD `e19508b6`（W-11 / S-515），分支 `sync-055`，开工时工作区干净；完工后工作区仅本步改动（源码 2 个、新增测试 1 个、本证据目录），均未提交。

## 1. 先红后绿

环境：仓库现有 `kb-next/.venv`，统一 `UV_NO_SYNC=1`；未安装新依赖、未真实调用模型（全部替身，不访问网络/模型服务）。

- `test-red.txt`：修复前运行新回归 `tests/product/test_writing_parallel_review_model.py`
  - **4 failed, 1 passed, 10 warnings**（exit 1）
  - 关键红：显式选择 `selected-nondefault-model` 时，`run_agent` payload 的模型仍是持久化旧图 `old-persisted-model`（主写入路径与任务审校路径均如此）；另 2 个默认/旧 runtime 回归因尚无 `models` 记录字段失败。
- `targeted-green.txt`：修复后定向回归（新回归 + `test_writing.py`、constraints_contract、lease、meta_coordination、multi_skill、pipeline、prep/prep_body/prep_rollback/prep_route、prompt_contract、quality、readiness、request_idempotency、review、route/route_compose/route_regression、skill_injection、switch/switch_contract、tasks、tools、webchat、core_writing_packages）
  - **314 passed, 14 warnings**（exit 0）
- `writing-regression.txt`：写作核心契约回归（writing、quality、review、prompt_contract、route、route_compose、route_regression、skill_injection、core_writing_packages、writing_tools）
  - **104 passed, 10 warnings**（exit 0，与 W-11 基线一致）
- `ruff.txt`：`ruff check src/langbot/pkg/product/writing.py src/langbot/pkg/workflow/runtime.py tests/product/test_writing_parallel_review_model.py`
  - **All checks passed!**（exit 0）
- `full-check.txt`：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`
  - **1309 passed, 15 warnings + 103 passed, 7 warnings**，compileall/ruff/no_flask/no_cloud 全过（**EXIT=0**；W-11 基线 1304+103，新增 5 个用例即 1309+103）
  - 该记录产生于最终源码/测试落盘之后。
- 前端/模板未改：未跑浏览器动态巡检（未启动/未另起服务）。

## 2. 改动文件

源码：

- `kb-next/src/langbot/pkg/product/writing.py`
  - 新增 `_agent_model_uuid(agent)`（复用给 `_node_model_uuid`）、`_run_role_models(graph, fill_review_model=...)`、`_review_role_nodes(graph, round_no)`。
  - `run()`：在 `_graph_for_run` 解析完本次 graph（含显式 `_set_role_models(override=True)` / 默认补空 / 每角色独立模型 / task/fast 子图）后、工具准备前，冻结 `writing_run_graph` 与 `writing_role_models`（键 `<round>:<role>`）到本次 `WorkflowRuntime`。显式选模型时，任务路径/快速通道图中缺失的 A5/A6 角色节点由所选模型补齐（`_graph_for_run` 已在基础图覆盖全部角色，但任务图不复制 A5/A6 角色节点）。
  - `parallel_review_case`：
    - 若本次 runtime 携带含第 N 轮 A5/A6 两个角色节点的本次运行图，且通过 `validate_writing_skeleton`，直接使用本次运行图（不再读持久化图）；否则（任务审校/修改图不含 A5/A6 角色节点、或旧 runtime）沿用持久化主图骨架并校验。
    - 用本次 `writing_role_models` 覆盖第 N 轮 initial/detailed 节点模型（若节点模型不同），并校验节点实际模型。
    - 在构造 `run_agent` payload 前，对将送入的 `agent` 配置断言 primary 模型等于本次解析模型；失败即抛 `ProductWritingError`（两路 gather 收尾后统一抛出，不写 case 记录）。
    - 两路成功后，把 `models: {initial, detailed}` 写入 `case.parallel_reviews[round]`（保留既有字段，`setdefault` 更新）并随 operation 返回（执行记录 step output 同步带 `models`）。
- `kb-next/src/langbot/pkg/workflow/runtime.py`
  - 仅新增两个 run 级可选字段：`writing_run_graph: dict | None`、`writing_role_models: dict[str, str] | None`（默认 None，旧调用/旧工作流构造不受影响）。

测试与证据：

- 新增 `kb-next/tests/product/test_writing_parallel_review_model.py`（5 个测试函数，真实 `ProductWritingService`/`WritingCaseStore`/`build_writing_graph` + 假 `WorkflowRuntime.api` 与假 `workflow_service`，不调模型）：
  1. 显式非默认模型：经 `run()` 走到并发审校，A5/A6 `run_agent` payload 与 A4/A7/A8 本次运行图均为所选模型；return/case 记录与 payload 一致；持久化旧图未被写回；第 2 轮 A5/A6（review_initial2/detailed2）同样为所选模型。
  2. 任务审校（`task_type=review`）显式选模型：任务图不含 A5/A6 角色节点，但并发审校仍用所选模型，不退回持久化旧图；持久化旧图未改。
  3. 默认路径每角色不同模型：`draft / initial / detailed / revise / final` 各自模型被尊重，A5/A6 payload 与 case 记录为各自角色模型，不退化为第一模型。
  4. 默认模型回归（全角色默认模型）+ 旧 runtime（无新增字段）直接调用并发审校：仍按持久化角色模型执行并如实记录 `models`。
  5. 并发审校一路失败：抛 `ProductWritingError`，case 不写入 `parallel_reviews`/错误模型记录。
- **未修改任何既有测试文件/断言**。
- 本目录：`OPENING-CARD.md`、`test-red.txt`、`targeted-green.txt`、`writing-regression.txt`、`ruff.txt`、`full-check.txt`、`README.md`。

## 3. 核心契约

### 3.1 模型来源

- 本次 run 的模型解析仍唯一由 `_graph_for_run` / `_set_role_models` 决定：
  - 显式 `writing_model_uuid`：`_set_role_models(override=True)` 只改本次局部 graph（不写回持久化），所有角色（含 A5/A6）用所选模型。
  - 无显式：工作区默认模型只补空角色；已单独配置的角色模型保留（A5/A6 也可以各自不同）。
- `run()` 把解析结果快照到本次 `WorkflowRuntime`；`parallel_review_case` 优先使用本次运行图/角色模型，**不再从持久化旧图取 A5/A6 模型**。
- 任务路径（review/revise）与快速通道图不复制 A5/A6 角色节点：结构仍取持久化主图骨架，但模型叠加本次解析结果；显式选模型时缺失的 A5/A6 角色键由所选模型补齐，默认路径则继续使用持久化主图中各角色自己的模型。

### 3.2 Payload 层断言与记录

- 在 `run_agent` 调用前，对将送入的 `agent` 配置读取 primary 模型并与本次解析模型比对；不一致即失败，不调用模型。
- 只有两路并发都成功后才写记录：`case.parallel_reviews[round].models = {'initial': ..., 'detailed': ...}`；operation 返回也带 `models`，因此执行记录 step output 同样带实际模型。
- 任一路失败/异常：沿用原 `asyncio.gather(return_exceptions=True)` 收尾后在 `failures` 处抛出，不进入 case 写入分支。

### 3.3 兼容性

- `WorkflowRuntime` 新增字段默认 None；未经过 `run()` 的旧 runtime/旧测试直接调用 `parallel_review_case` 时沿用原持久化图路径并记录实际模型。
- 旧持久化图、旧 case 缺 `parallel_reviews`/`models`：`setdefault` 补齐，不要求预置字段；`parallel_review_case` 原有 `initial_input`/`detailed_input` 校验、并发 gather、工具快照与 `_writing_audit`（W-04 run_id）未改。
- W-11 constraints（brief/prep）、W-08 正文/版本、W-09 租约/取消、W-10 请求幂等语义未触碰。
- A1–A8 角色/节点/边/门禁/流程/提示词/正文语义均未改；`_graph_for_run` 返回契约与持久化行为未改。

## 4. 残余风险 / 计划外发现

- 本步仅覆盖 `parallel_review_case` 的 A5/A6；A1–A3（`writing_prep.py`）与 `_model_audit_rows` 的自检模型属其他路径，未在本步审计范围内。
- `parallel_review_case` 在任务路径仍读取持久化主图骨架（因为任务图本身不含 A5/A6 角色节点），但角色模型由本次解析结果覆盖；若持久化主图骨架被外部破坏，仍按原逻辑 `validate_writing_skeleton` 拦截。
- 若旧持久化图的 A5/A6 角色节点本身缺少 `round` 配置，原有按轮次选取逻辑本来就会报缺少角色；本步未改变该错误路径，也未为旧数据做额外猜测。
- 所有验证均为替身/离线单测，未真实调用模型；运行时模型回退列表（fallbacks）仍按原 `_set_role_models` 语义保留，实际由 Runner 选择 primary。
- 未发现需要顺手修复的计划外问题。
