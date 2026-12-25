# W-22 / S-525 开工卡

- 分支 `sync-055`，开工 HEAD `b053bf77`（W-21 / S-522），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-22 / S-525：v2 写作工作流升级在同轮补齐 prepare 新参数、A5/A6 审校清单输入并保留并发重接，再通过固定骨架校验，不能升级即 503。
- 拟改：`kbnext/src/langbot/pkg/product/writing.py` 的 `ensure_workflow` 迁移分支，在 `validate_writing_skeleton` 前补调 `_ensure_prepare_skill_param`/`_ensure_review_checklist_inputs`；新增 `tests/product/test_writing_v2_migration.py` 真 v2 fixture（旧四节点输入无清单引用、prepare 缺 skill/prep、无并发节点、旧 gate ignore_reviews）。
- 明确不做：不改工作流版本号、节点/边/门禁语义、提示词内容、v1/v3 迁移策略；不新增服务/依赖/配置；不改 W-20/21/23 等其他项。
- 验收：先红后绿；定向测试；写作核心契约回归；ruff；全量 `kb-next/scripts/check.sh`。
