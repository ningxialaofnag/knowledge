# W-12 / S-517 开工卡

> **铁律（最高优先级）**：只做当前项目技术方案、开发手册、施工计划、用户明确纠偏范围内的工作；范围外问题只报告/登记，不顺手修、不扩范围、不换架构；不改配置/服务/端口/版本/发布，不新增依赖或存储。
> **本步批准范围**：仅 W-12 / S-517；主线 `/Users/kevin/知识中枢`（`sync-055`，开工 HEAD `e19508b6`，工作区干净）。不提交 git、不推送、不重启服务、不改 NAS/配置/版本/发布，不改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`（由主代理复核后统一更新）。

## ① 当前步骤 / 门禁

- 步骤：W-12 / S-517（高），前置 W-04 已完成；W-01～W-11 语义不得回退（尤其 W-04 meta 单写者/run_id、W-11 constraints）。
- 门禁：先红后绿；定向测试 + 写作核心契约回归 + `ruff check` 变更文件 + `UV_NO_SYNC=1 bash kb-next/scripts/check.sh`（W-11 后基线 1304+103，exit 0）。不真实调用模型、不装依赖。

## ② 依据条款与审计定位

- `docs/修复任务清单-审计S511-S560.md` W-12 行：`本次运行的模型覆盖/解析结果传入 A5/A6 并发审校，断言实际使用的模型`；前置 W-04；完成判据「选择非默认模型时 A5/A6 payload 与运行记录均为同一模型，不再取持久化旧图；默认模型回归不变」。
- `docs/audit/2026-12-25-writing-system-audit.md` S-517 段：`_graph_for_run` 只在本次局部 graph 上 `_set_role_models(override=True)`；`parallel_review_case` 另从 `_stored_workflow()` 取持久化图，再用其中 `node.config.agent` 调 `run_agent`；case 的 `model_uuid` 只用于自检/返回。方向：把本次运行解析后的 graph/角色模型传给并发审校 operation，并在 payload 层断言实际模型。
- `docs/ISSUES.md` S-517 行：当次所选写作模型不作用于 A5/A6 并发审校，二者用持久化旧模型。
- `kb-next/AGENTS.md` 开工硬闸门与根 `AGENTS.md` §0；`docs/修复任务清单-审计S511-S560.md` §0 不可改乱的系统语义（A1–A8 角色/门禁/流程不得改、不新增存储/框架）。
- 不得回退：W-04 幂等/meta 单写者/run_id、W-07 换包重建、W-08 正文/版本、W-09 租约/取消、W-10 请求幂等/并发去重、W-11 constraints 进入 brief/方案/证据/写手与确认卡。

## ③ 批准范围（拟改文件）

- 源码：`kb-next/src/langbot/pkg/product/writing.py`（`run()` 把本次解析后的 graph/角色模型快照放入本次 run 上下文；`parallel_review_case` 优先使用本次 run 的图/角色模型，不再从持久化图取 A5/A6 模型；在 `run_agent` payload 层断言模型；成功后在 case/返回/运行记录写入实际审校模型）。
- 源码：`kb-next/src/langbot/pkg/workflow/runtime.py`（仅新增 run 级可选字段承载本次 graph/角色模型快照）。
- 测试：新增 `kb-next/tests/product/test_writing_parallel_review_model.py`（先红后绿）。
- 证据：`docs/evidence/audit-fix-S511-S560/W-12/`（OPENING-CARD、test-red、targeted-green、writing-regression、ruff、full-check、README）。
- 预计不改：`writing_operations.py`（operation input schema 不变，runtime 已传入）、前端模板、prompt 原文、`writing_prep.py`。

## ④ 明确不做

- 不修其他审计项（W-13 及以后 / S-517 之外）。
- 不新增服务、端口、表、迁移脚本、框架、依赖；不改生产/NAS/配置；不真实调用模型。
- 不改 A1–A8 角色、节点、顺序、门禁、流程、正文/版本/路由语义；不改 `_graph_for_run` 的返回契约与持久化模型覆盖语义。
- 不改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`；不提交 git、不推送、不重启、不打包、不发布。

## ⑤ 验收命令

环境：`kb-next/.venv`，统一 `UV_NO_SYNC=1`。

1. 修复前红：`UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_writing_parallel_review_model.py -q`（保存 `test-red.txt`，须明确失败）。
2. 定向绿：新回归 + `test_writing.py`、`test_writing_tasks.py`、`test_writing_pipeline.py`、`test_writing_review.py`、`test_writing_quality.py`、`test_writing_constraints_contract.py`、`test_writing_prep.py`、`test_writing_prep_body.py`、`test_writing_prep_rollback.py`、`test_writing_prep_route.py`、`test_writing_route.py`、`test_writing_route_compose.py`、`test_writing_route_regression.py`、`test_writing_multi_skill.py`、`test_writing_readiness.py`、`test_writing_meta_coordination.py`、`test_writing_request_idempotency.py`、`test_writing_lease.py`、`test_webchat.py` 等（保存 `targeted-green.txt`）。
3. 写作核心契约回归：`writing`、`quality`、`review`、`prompt_contract`、`route*`、`skill_injection`、`core_writing_packages`、`writing_tools`（保存 `writing-regression.txt`）。
4. `ruff check` 变更文件（保存 `ruff.txt`）。
5. `cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`（保存 `full-check.txt`，基线 1304+103，exit 0）。

## ⑥ 计划外 / 待确认事项

- 无（仅 W-12 / S-517）。实现中若发现计划外问题只报告，不顺手修。
