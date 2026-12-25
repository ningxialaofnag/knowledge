# W-38 / S-548 开工卡

- 分支 `sync-055`，开工 HEAD `be48f6fa`（W-37 / S-547），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-38 / S-548：方案/证据准备阶段失败后，Web 流在 error/run_end 前补发失败回滚后真实落库的 `writing_prep` 视图（status=interviewing、plan_ready=false、轮次未增），前端 setPrep 退出 planning 并恢复可重试；错误仍可见、成功路径不变。
- 拟改：`webchat.py` 增 `_fresh_prep_view`，在 prep `ProductWritingPrepError` 与通用 Exception 两个分支的 pipeline 更新后、error 事件前 yield `writing_prep`（回读失败不吞原错误）；`test_writing_prep_rollback.py` 增 stream_events 集成回归。不改前端/协议字段/模型/门禁。
- 明确不做：不改 W-06 回滚逻辑、不改 UI 事件类型/运行协议、不改 confirm 分支、不改 W-37 断流、W-39 等后续项；不新增依赖/服务。
- 验收：先红后绿；定向回归（含原 plan failure）；ruff；全量 `kb-next/scripts/check.sh`。
