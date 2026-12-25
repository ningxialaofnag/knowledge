# W-46 / S-556 证据说明：多任务包保留 A1 任务判断

范围：仅 **W-46 / S-556**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未启动服务；未真实调用模型。

- 开工 HEAD：`b0be64f7`（W-45 / S-555，`sync-055`），工作区干净。
- 根因：`canonical_task(list)` 对 list 返回首个可识别任务；`task_from_route_plan` 直接对多值 task 行调用它，把 `['write','review']` 等包固定成 `write`，随后覆盖 A1 的 review/revise 判断；prep 各调用点也没有把当前任务作为 preferred 传入。

## 修法

- 新增 `_canonical_task_options` 把 task 字段（字符串或 list/tuple/set）归一为全部去重可选任务。
- `task_from_route_plan(route_plan, preferred='')`：task 行有多个选项且 preferred 非空时保留 preferred（A1/旧任务判断）；单任务或没有 preferred 时保持首项兼容。`task_from_prep` 以 prep.task_type 为 preferred，并在 skills 回退分支同样按多值选项处理。
- `writing_prep` 的 `_apply_route_task_fields`、访谈路由后任务字段、confirm、decide_switch 均把当前/原任务作为 preferred 传入，避免多任务包把 A1 的 review/revise 改成 write。
- 新增 3 用例：多任务包按 preferred review/revise/polish 保留；单任务包/无偏好首项兼容 + task_from_prep；`_apply_route_task_fields` 保留 A1 review 及 task_package/need_brief。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 运行新测试 → **3 failed**，exit 1；旧实现无 preferred 参数/多任务取首项 write 覆盖 review/revise。
- `targeted-green.txt`：`test_writing_multitask_task.py test_writing_tasks.py test_writing_prep_route.py test_writing_route_compose.py` → **43 passed**，exit 0。
- `ruff.txt`：变更的 2 个源文件 + 新测试 → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1398 passed + 173 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1395+173，本项新增 3 个用例即 1398+173）。

## 行为边界

- 多任务包 `task` 多值时：A1/preferred 为 review/revise/polish 就保留，不再被列表首项 write 覆盖；preferred 不在列表时仍保留 preferred（保留 A1 判断）。
- 单任务包仍以包声明任务为准；无 preferred 时取首项兼容；task_from_prep/字段应用/确认/换包路径一致；未改路由候选、技能校验、W-47 confirm skills 等后续项；计划外发现：无新增待修。

## 工作区核对

改动仅 `kb-next/src/langbot/pkg/product/writing.py`、`writing_prep.py`、新增测试与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
