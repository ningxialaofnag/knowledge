# W-52 / S-564 开工卡

- 分支 `sync-055`，开工 HEAD `4a98974b`（W-51 后），工作区干净；版本 2.0.0。
- 铁律：只做当前项目方案/手册/计划及用户明确批准范围；范围外只登记；不动 NAS/生产/配置/版本/发布，不重启服务。
- 范围仅 W-52：把本轮方案/证据已用的临时 `materials` 归一成有上限的纯文本快照存入 prep state，换包重算时复用同一份；旧 state 无字段按空；不改 `_material_block` 的 14000 字截断、会话附件块逻辑、路由/确认语义；不碰 W-53/W-54/S-566。
- 拟改：`writing_prep.py` 新增 `_snapshot_plan_materials`（最多 12 条、每条 2000 字、无效行空占位以保持编号一致）；方案/证据成功后写 `state['plan_materials']`；`_rebuild_route_contract` 传 `next_state.get('plan_materials') or []`；`view()`/confirm payload 不暴露该字段。
- 验收：先红后绿；路由/换包/准备/幂等/租约定向回归；ruff；全量 `check.sh`。
