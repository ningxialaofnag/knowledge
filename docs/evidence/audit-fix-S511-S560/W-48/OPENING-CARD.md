# W-48 / S-558 开工卡
- 分支 `sync-055`，开工 HEAD `d29d29bf`，工作区干净。
- 铁律：只做当前项目方案/手册/计划及用户明确批准范围；范围外只登记；不动 NAS/生产/配置/版本/发布，不重启服务。
- 范围仅 W-48：`switch_guard` 技能比较改为集合语义（顺序无关），真实增/删仍触发 switch_required；不改 request_switch/前端/确认语义、不改 W-49+。
- 拟改：`writing_prep.py switch_guard` set 比较；`test_writing_switch.py` 增同集合乱序通过、真增加/清空仍拒绝断言。
- 验收：先红后绿；switch 回归；ruff；全量 check.sh。
