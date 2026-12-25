# U2 验收卡

- 任务：UX / U2 访谈与确认减负
- 验收时间：2026-12-24 16:05 CST
- 实现闭环：☑ 访谈提示词　☑ 默认轮次策略　☑ 确认卡压缩　☑ 写作页“按推荐”　☑ 生产旧默认提示词迁移　☑ 测试与 UI 巡检　☑ 已提交并重启
- 验收闭环：☑ 逐项核对　☑ ACCEPTANCE.md　☑ HANDOFF 已更新　☑ 看板/Timeline 已更新

## 逐项结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| 默认轮次改为 1/3 | PASS | `schema.py`/`writing_prep.py`/`workflow_api.py`/`settings-agent.js`/`main.html`；生产 API `policy.prep_min_rounds=1, prep_max_rounds=3`；设置页显示“默认 1 / 3” |
| 需求清楚时 1 轮收尾 | PASS | 真实会话 `3a405749-…`：初始 250 字 3 问 → 用户“是，就按推荐” → `awaiting_confirm`；`answer_rounds=1` |
| 单轮最多 3 问、每题一行带推荐 | PASS | 真实回复 3 问：内部数据是否入稿、能否点名客户、行动入口怎么写；每题一行且含“建议：”；提示词锁死“最多 3 个关键问题” |
| 用户一键按推荐 | PASS | 写作页新增 `#prepAccept`“按推荐”，发送“是，就按推荐”；真实接口已按同文本推进到确认；UI 62 例 `FAIL: 0` 验证 prep 态可见、confirm 态隐藏 |
| 确认卡只留关键决策 | PASS | 真实卡 358 字；含写什么/文种读者/目标/标题/结构/必须写/不写/证据数/待确认；不含每节 goal、central_message、逐条 gap；单测 `_render_plan_text` 有长输入上限断言 |
| 写前助手文字量 | PASS | 真实 250 + 358 = **608 字**（基线 5,766）；最长单条 358 字（基线 2,158） |
| 必需字段不丢 | PASS | `state-evidence.json`：brief 12 个字段齐全；`length=1200～1600字`、`format=Word`、`must_avoid`、`open_questions` 保留 |
| 旧会话/刷新恢复 | PASS | `test_minimum_two_answer_rounds...` 仍覆盖旧 min=2 会话；`/api/chat/history` 返回同一 `prep` 状态；旧 `writing_prep` 结构未改 |
| 公文疑难仍可追问 | PASS | 新增单测 `test_blocking_question_can_still_ask_more_than_one_round`：`ready=false` 时第 2、3 轮继续问，达到 ready 才进方案；提示词允许复杂公文在阻断问题上继续问，受最多轮数约束 |
| 正式公文/报告主链路不动 | PASS | 未改 `writing.py` 图形、A4–A8 提示词、门禁、产物；只改 A1 访谈提示词/写前状态渲染；U5 再做真实正式公文回归 |
| 自动化测试 | PASS | 定向 11 passed；kb_core+legacy 99 passed；ruff 全过；`node --check` 通过 |
| 生产部署 | PASS | 提交 `db5e156`；`restart_app.sh` exit 0；`healthz ok`、`/api/version` commit `db5e156`；三服务 active |
| 生产旧默认提示词迁移 | PASS | 访谈 Agent `prep_version 20261221-3 → 20261224-1`，新提示词 hash `a28214b0…`；旧默认 `a2f3f11e…` 已列入 legacy 指纹，手工改过的提示词不命中 |
| UI 多档巡检 | PASS | `check_writing_round2.py` 生产 8765：62 例、0 失败；5 档宽度、独立/嵌入；截图 `ui/` |
| 新服务/端口 | PASS | 未新增服务、端口、进程；仅重启 `kb-next`；网关/旧站未改 |
| 数据 | 说明 | 无 schema/数据迁移；新增一条测试会话 `3a405749-…`，停在 `awaiting_confirm`，未写正文；其余生产数据未动 |

## 已知但不属于 U2

- 全量 `check.sh` 909 passed、2 failed：`test_version_records.py` 内置扩展/UPSTREAM 仍停 1.6.5，存量问题 S-474，已登记，按铁律不顺手改，纳入 P6/T6-2。
- 本任务未做真实正式公文成稿回归；按计划由 U5 执行，U2 只保证不动 A4–A8 主链路。
- U3 才新增对外介绍专属文种/版式；U2 真实验收路由为 `default`，模型已给出客户视角五段，但 U3 仍须把“对外介绍”建为正式文种并消除误路由。

## 结论

U2 通过，可以进入 U3。UX 阶段门未过；U3–U5 尚未完成。
