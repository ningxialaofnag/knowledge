# W-48 / S-558 证据说明：switch_guard 技能集合忽略顺序
范围：仅 **W-48 / S-558**；未改其他审计项、NAS/配置/版本/发布，未启动服务/真实模型。
- 开工 HEAD `d29d29bf`。根因：`switch_guard` 用有序列表 `incoming != current` 判断换包，而 `request_switch` 与前端 `sameSkillSet` 按集合；同一集合顺序不同会 409 要求无意义切换确认。
- 修法：`if set(incoming) != set(current)`；仍保留无正文/写后 pending 优先级、None 与空集含义（[] 对当前非空仍 switch_required）；新增测试断言乱序 `['writing-task','gongwen']` 通过、真实增加/清空仍拒绝，原换技能/ pending 用例保持。
- 先红后绿：旧 HEAD 隔离运行 guard 用例 **1 failed**；定向 guard **1 passed**，ruff clean，全量 **1399 passed + 173 passed exit 0**。
- 边界：同集合不同顺序不要求切换；换/删/加技能照常要求确认；未改 route/confirm/前端；计划外发现：无。
- 改动仅 `writing_prep.py`、`test_writing_switch.py` 与本证据目录；diff --check 通过，worktree 已清理。
