# U2 开工卡

- 任务：UX / U2 访谈与确认减负
- 依据：用户 2026-12-24 15:43 纠偏（“又啰嗦、时间又长、写出来的东西还比较丑”）；U1 基线 T1–T3；`执行计划` §2A；`任务级执行计划` UX/U2；看板 `ad04a07d-4ff9-4222-814a-1cdd1341bd32`。
- 当前门禁：UX（最高优先，先于 P1/T1-2）；U1 已完成。
- 当前批准范围：只改写作访谈/确认减负：提示词、默认轮次策略、确认卡、访谈进度条、对应默认值与测试；不改正式公文/报告 A1–A8 主流程门禁。
- 当前问题（U1 证据）：`DEFAULT_MIN_ROUNDS=2`；访谈提示词要求“至少 2 轮、每轮列全问题并给可选项”；确认卡重复展示任务全文、文种、读者、目的、结构目标、必须写、不能写、证据缺口、待确认，单条可到 2,158 字；确认前 4 条用户输入、助手 5,766 字。
- 本轮目标：
  1. 默认最少 1 轮、最多 3 轮；需求清楚时 1 轮内进入方案；单轮最多 3 个问题，每题一行并给推荐默认。
  2. 用户回“是 / 就按推荐 / 都按推荐”直接推进；用户可一键按推荐。
  3. 确认卡只留关键决策与将写内容；可见回复控制长度。
  4. 必需字段不丢；旧会话/刷新恢复不坏；官方公文疑难仍可追问。
- 允许改动：`kb-next/builtin/prompts/writing_interview.md`、`kb-next/src/langbot/pkg/product/writing_prep.py`、`kb-next/src/langbot/pkg/product/settings/{schema.py,workflow_api.py}`、`kb-next/src/langbot/templates_user/{writing.html,main.html}`、`kb-next/src/langbot/static_user/ui-v2/settings-agent.js`、相关测试、当前施工计划说明、`docs/evidence/kb2/UX/U2/**`、HANDOFF/ISSUES。
- 明确不做：不改 A1–A8 角色链与门禁；不改对外介绍文种/版式（U3）；不改快速通道（U4）；不改数据/表结构、不新增服务/端口；不改正式公文提示词和产物。
- 验证方法：
  1. `kb-next/scripts/check.sh` 全量测试；针对 `writing_prep`、`writing_prompt_contract`、`writing_round2` 的定向测试。
  2. 静态/UI：`node --check`、`tools/ui/audit.py`、写作页 UI 检查脚本（访谈中确认按钮仍隐藏，确认卡只在 awaiting_confirm 出现）。
  3. 生产重启后真实访谈一轮：记录用户输入条数、单条助手字数、确认卡字数、轮次状态；同一产品介绍需求用于 U5 复跑。
  4. 检查生产已有访谈 Agent 的默认提示词按旧 SHA256 指纹迁移，手工改过的提示词不覆盖。
- 计划外事项：无。若发现需改 A1–A8 才能达标，立即停手登记 `ISSUES`。
- 当前回退点：`2a18e63`；本轮改动先提交、再重启，回退可 `git revert` 对应提交并重启 `kb-next`。
- 铁律：只做方案/手册/计划与用户明确纠偏范围内的工作；不新增进程/服务/端口；不改壳；智能体融在知识中枢同一软件内。
