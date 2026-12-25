# W-27 / S-535 开工卡

- 分支 `sync-055`，开工 HEAD `6e6ae6f1`（W-26 / S-532），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-27 / S-535（并按已登记 S-563 要求评估、关闭）：`skills=None` 保持会话原手工多选；显式 `[]` 才清空回自动；旧 `skill` 映射单个手选；新 routed 结果只有成功才提交，失败回滚保留之前 `route_plan/skills/requested_skills/route_version` 与旧 skill。
- 拟改：`langbot/pkg/product/writing_prep.py` run_message（在读取/对账 state 后解析请求选择；分离失败 rollback 与本轮 work；active work 才清旧路由/应用新选择；状态 skill 使用 selected_skill）；`tests/product/test_writing_prep_route.py` 增 3 个回归（省略保持、旧 skill、失败保留旧路由）。
- 明确不做：不改 webchat 已正确的 None/[] 透传与前端的显式传参；不改路由算法/技能校验/冻结/确认卡；不改 W-07 switch、W-21/24/25/26；不新增依赖/配置/服务。
- 验收：先红后绿；定向测试；写作核心契约回归；ruff；全量 `kb-next/scripts/check.sh`。
