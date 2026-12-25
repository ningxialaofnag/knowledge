# W-41 / S-551 证据说明：旧六步流水线归档且建议不再当正文替换

范围：仅 **W-41 / S-551**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未启动服务；未真实调用模型。

- 开工 HEAD：`c7fe7301`（W-40 / S-550，`sync-055`），工作区干净。
- 根因：`kb-next/src/kb_core/writing/pipeline.py` 是旧 writing_v2 六步，当前 `kb-next/src` 已无调用，但保留 `_step` fail-open 后继续 `pack`/`_report(ok=True)` 和 `revise.revise` 用“修改建议”直接替换正文的危险；`docs/WRITING_V2_CONTRACT.md` 仍自称唯一接口约定，误导维护者。

## 修法

- `pipeline.py` 改为 tombstone：只保留 `LegacyWritingPipelineError` 与 `run_task(*_args, **_kwargs)`，调用即抛错“旧 writing_v2 六步流水线已归档，不再接入生产；当前唯一写作流程是 A1–A8…短稿走快速通道”。删除全部旧六步/fail-open `_step`/`pack`/`_report` 实现，误调用明确不可达。
- `revise.revise` 加 fail-closed：在原有“补检索/删除/待确认”标记分支后，对修改建议含“建议/请/应当/需要/需将/修改为/改为/补充/核对/核实/标注/调整”等操作指令的，不替换正文，只记 skipped（reason=修改建议是操作指令，不能直接当作正文替换）；字面正文替换（如“经费预算500万元。”）保持原测试通过。
- `docs/WRITING_V2_CONTRACT.md` 顶部改“【已归档】…仅历史参考”，明确当前唯一流程是 `langbot.pkg.product.writing` A1–A8 + 快速通道，旧 `pipeline.run_task` 已 tombstone；保留历史章节供追溯。
- 未改现行产品仍引用的 `kb_core.writing.workflows` 门禁与 `agents._det_items` 纯函数；未改 A1–A8/快速通道/路由；未删除共享包模块。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行旧 revise 安全用例与契约归档用例 → **2 failed, 1 deselected**，exit 1；旧 revise 把建议句替换进正文、旧契约仍称唯一接口（未直接运行旧 LLM pipeline 以避免真实调用）。
- `targeted-green.txt`：`test_legacy_writing_pipeline_archived.py test_writing_core.py test_writing.py test_writing_route_compose.py` → **52 passed**，exit 0（含新 tombstone 调用抛错、建议不替换、旧字面替换仍工作、现行 A1–A8/路由回归）。
- `ruff.txt`：变更的 `pipeline.py`/`revise.py`/新测试 → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1390 passed + 171 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1390+168，本项新增 3 个用例即 1390+171）。

## 行为边界

- 旧 `pipeline.run_task` 明确不可达并抛 `LegacyWritingPipelineError`，不再 fail-open/不再打包；旧 `revise.revise` 不把操作建议当正文替换，字面替换旧用例保持。历史旧模块仅供追溯，不再接生产。
- 现行唯一 A1–A8 主流程/快速通道/产品门禁与 `kb_core.writing.workflows` 正常使用不受影响；未删产品仍依赖的纯函数；未改 W-42 工具审计等后续项。
- 计划外发现：无新增待修。

## 工作区核对

改动仅 `kb-next/src/kb_core/writing/pipeline.py`、`revise.py`、`docs/WRITING_V2_CONTRACT.md`、新增测试与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
