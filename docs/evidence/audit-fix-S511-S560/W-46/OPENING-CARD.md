# W-46 / S-556 开工卡

- 分支 `sync-055`，开工 HEAD `b0be64f7`（W-45 / S-555），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-46 / S-556：多任务包 `task` 列表不取第一个值覆盖 A1 任务类型；多值时优先保留 A1/已有 preferred（review/revise/polish/write），单任务包与无偏好兼容首项；各 prep 调用点传当前状态 task_type，task_from_prep 同样优先 prep.task_type。
- 拟改：`writing.py` `_canonical_task_options` + `task_from_route_plan(..., preferred)` + `task_from_prep`；`writing_prep.py` `_apply_route_task_fields`/访谈路由/confirm/decide_switch 调用传 preferred；新增三任务/单任务/字段保留测试。不改任务包路由/alias/其它任务推断、不改 W-47+。
- 明确不做：不改 UI/数据库/工具、不启动服务。
- 验收：先红后绿；多任务/route/route_compose 回归；ruff；全量 `kb-next/scripts/check.sh`。
