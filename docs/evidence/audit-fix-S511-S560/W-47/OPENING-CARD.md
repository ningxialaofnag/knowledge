# W-47 / S-557 开工卡
- 分支 `sync-055`，开工 HEAD `53fc580d`，工作区干净。
- 铁律：只做当前项目方案/手册/计划及用户明确批准范围；范围外只登记；不动 NAS/生产/配置/版本/发布，不重启服务。
- 范围仅 W-47：confirm 带 `skills` 时与当前 prep 选择比较，不一致明确拒绝（不忽略），一致才确认；无 `skills` 的旧请求保持兼容；不改 route/确认内容、不改 W-48+。
- 拟改：`webchat.py` confirm 分支校验；`test_writing_prep_rollback.py` 增确认技能不一致回归。
- 验收：先红后绿；route 回归；ruff；全量 `check.sh`。
