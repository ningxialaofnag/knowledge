# W-42 / S-552 开工卡

- 分支 `sync-055`，开工 HEAD `be552372`（W-41 / S-551），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-42 / S-552：`prepare` 建 case 前预分配同一 `case_id`，`_prepare_run_tools` 把 case_id 写入各写作 Agent `_writing_audit` 与 `record_tool_plan`，`prepare_case` 实际建 case 复用同一 id；A4/A7/A8 工具调用可按案例追溯，不同案例不串，未授权路径仍拒绝。
- 拟改：`writing.py` run 在准备工具前预分配 `prep['case_id']`；`_prepare_run_tools` 传播 case_id 到节点/授权审计；`prepare_case` 使用 prep/payload 的 case_id；扩充 `test_writing_tools.py` 既有授权审计用例并新增双案例隔离用例。
- 明确不做：不改工具授权/拒绝策略与 readiness、不改 workflow 节点骨架、不新增数据库 schema/运行时协议；不改 W-41 归档、W-43 导出路径等后续项；不启动服务。
- 验收：先红后绿；writing_tools/readiness 定向回归；ruff；全量 `kb-next/scripts/check.sh`。
