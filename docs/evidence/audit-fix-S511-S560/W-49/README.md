# W-49 / S-559 证据说明：访谈历史保留与 max_rounds 对齐
范围：仅 **W-49 / S-559**；未改其他审计项、NAS/配置/版本/发布，未启动服务/真实模型。
- 开工 HEAD `6d6182bb`。根因：`_append_dialogue` 截 `out[-8:]`（4轮问答）、`_dialogue_lines` 默认只渲染最后8条；max_rounds 最高8轮（约16条）导致A1看不到早期已确认约束。
- 修法：`_append_dialogue` 保留最近32条（覆盖8轮用户/访谈官+追问缓冲）；`_dialogue_lines` 默认 limit=32（渲染仍每条≤1500字）；未改 round 策略/brief/need_brief 存储。
- 先红后绿：旧 HEAD 隔离运行新测试 **1 failed/1 passed**（8轮第1轮被截）；定向 **2 passed**（8轮首尾保留、短/旧无对话显示不变），ruff clean，全量 **1401 passed + 173 passed exit 0**。
- 边界：长访谈到8轮仍带早期答案/约束进入 A1；短访谈逐字不变；旧会话只有≤8条/无 dialogue 兼容；未改轮次/确认卡长度；计划外发现：无。
- 改动仅 `writing_prep.py`、`test_writing_prep_dialogue.py` 与本证据目录；diff --check 通过，worktree 已清理。
