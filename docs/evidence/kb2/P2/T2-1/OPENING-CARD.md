# T2-1 开工卡

- 任务：P2 / T2-1 `need_brief` 固化
- 看板：`0e8c34b7-6ef0-4154-b426-accae5571b41`
- 开工时间：2026-12-24 19:40 CST
- 前置：P1 阶段门 PASS（[STAGE-GATE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/STAGE-GATE.md>)）。

## 硬闸门

1. **当前门禁**：P2 门禁内的 T2-1；P1 已过闸，可开工。
2. **依据条款**：
   - `docs/执行计划-知识中枢2.0-个人版.md` §4 P2 第 1 行。
   - `docs/任务级执行计划-知识中枢2.0-个人版.md` §T2-1：A1 访谈输出/固化 `need_brief`（genre/domains/task/audience/format/constraints）；`_normalize_brief` 兼容旧 brief；`task_type` 落 `writing_prep`；旧会话缺字段走旧流程。
   - `docs/开发手册-知识中枢2.0-个人版.md` §5.1 `writing_prep` 字段、§6.3 P2；`docs/PLAN-知识中枢2.0-个人版.md` §2.3 需求理解层。
   - 根 `AGENTS.md` 铁律与 `kb-next/AGENTS.md` 开工硬闸门。
3. **本步允许范围**：`writing_prep` 状态/视图的 `need_brief` 与 `task_type` 字段；A1 访谈提示词协议；旧 brief 兼容与旧会话默认值；确认交接透传；提示词版本/旧指纹；测试与证据。只改既有 `writing_prep` 状态，不新增表、服务、端口或页面。
4. **本步明确不做**：
   - 不做 T2-2 路由服务、候选、模型选择、回退；不生成 `route_plan`。
   - 不做 T2-3 组合规则、T2-4 确认卡/持久化、T2-5 手动多选。
   - 不改旧 `brief` 字段含义，不删旧字段；不迁移历史会话；不为旧会话补写数据。
   - 不改文种档案、技能目录/正文、正式公文 A1–A8 主链路。
   - 不修存量 S-474、S-483。
5. **验收方法**：A1 输出与状态字段测试（含真实生产访谈）；旧 brief/旧会话兼容；刷新恢复；非法/缺字段不崩；`task_type` 四类归一；定向/相关/全量测试与静态；生产只读与真实运行态。
6. **计划外/待确认事项**：无。A1 提示词会在既有默认提示词上迁移（旧指纹保留），手工改过的提示词不覆盖；生产既有 27 条 `writing_prep` 会话不迁移。

## 当前回退点

- 提交前 HEAD：`c07a9f2`（T1-10 阶段门），标签 `handoff-lead-20261224-1940`。
- 实现提交：`945dd9c`（T2-1 代码、测试、S-484 台账）；部署时代码为 `378f6a6`，仅后续 ISSUES 文案变化。
- 生产只做只读核对与一条真实访谈会话（`4351c6c0-e2f9-49ac-ba3e-d0dafd84bdc5`，停在 `awaiting_confirm`，未确认写作）。回退时恢复代码并重启；若需回退 A1 提示词，另恢复 `prep_version=20261224-1` 的旧默认正文。
