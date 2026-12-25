# W-47 / S-557 证据说明：confirm 带 skills 时校验一致，不静默忽略
范围：仅 **W-47 / S-557**；未改其他审计项、NAS/生产/配置/版本/发布，未启动服务/真实模型。
- 开工 HEAD `53fc580d`。根因：`stream_events` 对 confirm 的 payload.skills 先校验合法性，但 `prep.confirm(conversation)` 不传 skills、也不比较当前 route，确认仍按旧确认方案冻结，前端以为新选择已生效。
- 修法：confirm 分支在调用 confirm 前，若 `provided_skills is not None`（显式 skills，包含 []），用集合比较当前 `prep.requested_ids(prep_state)`；不一致抛 ProductWritingPrepError（明确错误事件，状态留 awaiting_confirm）；一致则按既有 route_plan 冻结。未带 skills 的旧请求完全兼容；空 [] 与当前自动 [] 一致才过，当前手选时拒绝。未改 prep.confirm/route/切换逻辑。
- 先红后绿：旧 HEAD 隔离运行新用例 **1 failed**（失败也进入 confirm/旧状态）；`test_writing_prep_rollback.py -k 'confirm_with_different_skills or stream_events_emits'` **2 passed**，`test_writing_prep_route.py` **11 passed**，ruff clean，全量 **1399 passed + 173 passed exit 0**。
- 行为边界：带新 skills 不一致明确报错不静默旧方案；相同集合（与顺序无关）和旧确认请求兼容；未授权/非法技能仍由原校验拒绝；状态不变可调整；计划外发现：无。
- 改动仅 `webchat.py`、`test_writing_prep_rollback.py` 与本证据目录；diff --check 通过，worktree 已清理。
