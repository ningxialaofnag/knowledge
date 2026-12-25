# W-53 / S-562 开工卡

- 分支 `sync-055`，开工 HEAD `1c078219`（W-52 后），工作区干净；版本 2.0.0。
- 铁律：只做当前项目方案/手册/计划及用户明确批准范围；范围外只登记；不动 NAS/生产/配置/版本/发布，不重启服务。
- 范围仅 W-53（按预置施工卡只做 1+2）：
  1. confirm 的 `confirm_run_id` 只取 `prep.confirm` 自己落库的 `run_id`（不从流首条 pipeline 事件反推）；`finish` 调用前用 `_prep_run_is_current(fresh_state, run_id)` 再复核；
  2. `_stream_writing` result 分支在写 pipeline 前以存储复核当前 run（pipeline `run_id` 必须是本次；prep 流程仍校验 prep 状态/run_id），`_update_pipeline` 返回的 pipeline `run_id` 不是本次时不发 pipeline、不追加助手消息；追加前再复核一次；直接写作同样适用，旧流只收到 `cancelled/superseded`。
- **不做**第 3 条：不改 `conversations.append_message` 写入边界（“检查→追加”极小窗口仍非原子，彻底消除需用户点头的会话写入层改动，留待用户口径）。
- 不改 API/状态机/数据库/版本；同步更新既有并发写作测试的新契约断言（旧流不再声明 completed）。
- 验收：先红后绿；webchat/租约/元数据协调/准备/换包定向回归；ruff；全量 `check.sh`。
