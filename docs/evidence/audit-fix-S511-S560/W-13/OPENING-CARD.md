# W-13 / S-518 开工卡

- 时间：2026-12-26（Asia/Shanghai）
- 分支：`sync-055`；开工 HEAD `1438e898`（W-12 / S-517）；开工时工作区干净。
- 铁律（重复）：只做当前项目技术方案、开发手册、施工计划、用户明确纠偏范围内的工作；方案/手册/计划没写的一律不做，看到问题只登记 `docs/ISSUES.md`，不顺手修、不扩范围、不换架构；不改 NAS/生产配置/版本/发布，不重启服务，不提交 git、不推送。本步批准范围仅限下列 W-13 必需文件。

## 1. 当前步骤 / 门禁

- 步骤：**W-13 / S-518（高）**——A5/A6 高强度项经 A7 改稿后逐条闭环，未闭环阻断 A8/交付；误报须留证。
- 前置：W-12 / S-517 已完成（HEAD `1438e898`，模型贯通 A5/A6）；W-04 run_id/meta、W-11 constraints 不得回退。
- 门禁：先写失败回归 `test-red.txt`（修复前运行，明确红）→ 最小修复 → `targeted-green.txt`、`writing-regression.txt`、`ruff.txt`、`full-check.txt`（`UV_NO_SYNC=1 bash kb-next/scripts/check.sh`，W-12 基线 1309+103、exit 0）→ `README.md`，交主代理复核。
- 不提交、不更新台账/HANDOFF/ISSUES/修复任务清单（由主代理统一更新）。

## 2. 依据条款与审计定位

- `docs/修复任务清单-审计S511-S560.md`：W-13 行（任务与最小修法、前置 W-12、完成判据）。
- 同文件 **§0「S-518 的产品口径」**：正式公文/报告 A1–A8 完整门禁保留；A5/A6 指出的高强度问题经 A7 改稿后必须逐条闭环（确定性比对/复核），未闭环不得由 A8 单独放行并交付；不采用改文档降格门禁；只有确认误报的条目才允许带明确记录放行。
- 同文件 §1：先红后绿；不得用改测试掩盖缺陷；旧测试固化错误行为（`ignore_reviews` 放行用例）须改为符合产品契约的新断言并保留失败样例。
- `docs/audit/2026-12-25-writing-system-audit.md` S-518：默认图两个终审门禁写死 `ignore_reviews: True`；`gate_final_case` 在 `ignore_reviews` 时 `all_pass = bool(gate.pass)`；测试 `test_final_gate_can_sign_the_revised_draft_after_old_review_flags` 固化“A5 fail、A6 pass、A8 pass → all_pass=True”。
- `docs/ISSUES.md` S-518 行：A5/A6 fail 后 A8 pass 仍可交付；需确定性闭环校验。
- `kb-next/AGENTS.md`「开工硬闸门」：开工卡六项、计划外只登记、范围只改开工卡所列文件、一项门没过不写完成。

## 3. 批准范围（拟改文件）

- `kb-next/src/langbot/pkg/product/writing.py`：去除默认/快速/任务图的 `ignore_reviews: True`；终审门禁按 A5/A6 blocker/high 问题逐条闭环判定（确定性证据 + A8 误报显式留证），未闭环阻断 `all_pass`/打包；工作流版本前进迁移（旧 `writing=v3` 等不再带 `ignore_reviews` 绕过）；保留 A5/A6/A7/A8 角色、并发、工具快照、run_id、约束与 W-12 模型贯通。
- `kb-next/builtin/workflows/writing.json`：与 `build_writing_graph()` 同步（移除 `ignore_reviews: True`）。
- `kb-next/builtin/prompts/revise.md` / `review_final.md`（及任务复签提示如必要）：说明高风险问题按 issue id 留痕、误报须给 issue id + 原因 + 证据。
- `kb-next/tests/product/test_writing.py`、`test_writing_tasks.py`：更新固化错误行为的断言，保留旧 bug 阻断样例；同步骨架/迁移断言。
- 新增 `kb-next/tests/product/test_writing_review_closure.py`：先红回归，覆盖未闭环阻断、经 A7 闭环可交付、误报需证据、旧图迁移、任务审校不误杀。
- `docs/evidence/audit-fix-S511-S560/W-13/`：`OPENING-CARD.md`、`test-red.txt`、`targeted-green.txt`、`writing-regression.txt`、`ruff.txt`、`full-check.txt`、`README.md`。

## 4. 明确不做

- 不改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`、其他审计项（W-14+）。
- 不改 A1–A8 角色/节点/边/链路，不新增 agent 角色、服务、端口、表、框架、依赖，不新增模型调用。
- 不降格/删除门禁，不把 A5/A6 标成非门禁，不采用改文档口径放行；不提供无条件 `ignore_reviews` 开关或无条件误报绕过。
- 不重启服务、不真实调用模型、不改 NAS/配置/版本/发布、不提交 git、不推送、不动 W-04 run_id/meta、W-11 constraints、W-12 模型贯通、A5/A6 并发、工具快照、租约/幂等。
- 不跑 UI 动态巡检（不改前端/界面；若只改 JSON/提示词/后端则跑现有静态/契约测试）。

## 5. 验收命令

1. 先红：`cd /Users/kevin/知识中枢/kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_writing_review_closure.py -q`（保存 `test-red.txt`，须明确失败）。
2. 定向绿：上述 + `tests/product/test_writing.py tests/product/test_writing_tasks.py tests/product/test_writing_parallel_review_model.py`（保存 `targeted-green.txt`）。
3. 写作核心契约回归：`tests/product/test_writing.py tests/product/test_writing_quality.py tests/product/test_writing_review.py tests/product/test_writing_prompt_contract.py tests/product/test_writing_route.py tests/product/test_writing_route_compose.py tests/product/test_writing_route_regression.py tests/product/test_writing_constraints_contract.py tests/product/test_writing_parallel_review_model.py tests/product/test_writing_review_closure.py tests/product/test_writing_tasks.py tests/product/test_writing_switch.py tests/product/test_writing_switch_contract.py tests/product/test_writing_lease.py tests/product/test_writing_meta_coordination.py tests/product/test_writing_request_idempotency.py tests/product/test_writing_multi_skill.py tests/product/test_writing_pipeline.py tests/product/test_writing_prep.py tests/product/test_writing_prep_body.py tests/product/test_writing_prep_rollback.py tests/product/test_writing_prep_route.py tests/product/test_writing_tools.py`（保存 `writing-regression.txt`）。
4. ruff 变更 Python 文件：`cd /Users/kevin/知识中枢/kb-next && UV_NO_SYNC=1 .venv/bin/ruff check src/langbot/pkg/product/writing.py tests/product/test_writing.py tests/product/test_writing_tasks.py tests/product/test_writing_review_closure.py`（保存 `ruff.txt`）。
5. 全量门：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`（保存 `full-check.txt`，期望 exit 0，基线 1309+103）。

## 6. 计划外 / 待确认

- 无。范围外问题只报告、不顺手修改。
- 关键实现口径（本步内）：仅 blocker/high 计入待闭环；`task=review` 的 A5/A6 高风险是交付物，不按写作闭环阻断；第 1 轮闭环由 A7 真实改动（base_text→修订稿、changes 可核对）或 A8 对具体 issue id 的显式误报记录（必须含原因+证据）判定；第 2 轮 A5/A6 针对最终稿，无后续 A7，高风险仍存者阻断，只有显式误报记录可放行；旧 `ignore_reviews=True` 无论来自旧图还是旧 payload 都不再绕过。
