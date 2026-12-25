# T4-1 验收卡

**PASS。** 三类真实材料各 1 例（安全环保公文、计算机论文、技术规范）在隔离 dev 上走完 A1 访谈→确认→三技能（文体+领域+任务）→A1–A8→审校→交付；3/3 `delivered`，各 5 个交付物，A1–A8 全 completed，真实模型耗时合计 **496.91 秒**。真实数据副本暴露并修复了 4 个会阻断 2.0 写作的缺陷（S-490～S-493）；生产未部署 2.0、未重启。

## 实现闭环

- 测试环境按执行计划 §0：`kb-next/scripts/kbp.sh` 隔离 dev（18765），数据根 `kb-next-dev/kb-root/data`（生产 data 的副本），产物根 `kb-next-dev/outputs`，插件运行时 debug 端口避让生产 5401 用 5402；不新增产品服务/端口。
- 真实材料、真实模型（`deepseek-v4-flash`）与真实生产数据副本：3 例先写 A1 需求访谈，落 `awaiting_confirm` 后 `prep_action=confirm`，再跑 A1–A8；每例保存 SSE、历史、`case.json`、路由、耗时、交付物。
- 针对真实数据发现的缺陷当场修复并加测试：
  - **S-490**：旧 Workflow 第二轮 `review_initial2`/`review_detailed2` 输入漏迁移，2.0 代码读存量数据时 503 → `_ensure_review_checklist_inputs` 补齐第二轮；`test_writing_review.py` 通过。
  - **S-491**：旧安装仓库与 catalog 缺 `roles` 等扩展 frontmatter，`ehs-expert` 的 `web_search` 被误判为 A3 必用导致误拦 → catalog 补读包内 SKILL.md 并以 2.0 内置种子声明填补空缺；`test_skills.py` 通过。
  - **S-492**：A1 在“按推荐”续答时回空 `domains`，覆盖首轮识别的领域包 → 仅在整体接受的续答轮继承上一轮领域，明确换领域不继承；`test_need_brief.py` 通过。
  - **S-493**：无固定文种档案的论文/规范，A2 方案已按新结构成文但 `spec.sections` 仍是通用四节，终审打回 → `prepare_case` 采用已确认方案章节，固定档案（通知/方案/对外介绍等）保持档案骨架；`test_writing_multi_skill.py` 通过。
- 未改正式公文 A1–A8 节点、角色、门禁、两轮上限与打包骨架；未新增服务/端口/表。
- 生产隔离口径：**本轮没有把 2.0 代码部署到生产，也没有重启生产服务**。开工核对版本时误用现行 1.6.6 做过一次前缀冒烟（未含 P3 多技能），已归档到 `prod-prefix-probe/` 并不列入验收；生产角色工具临时设置已恢复为空，该测试会话/用例保留供核对。详见 `OPENING-CARD.md` 边界说明。

## 真实材料矩阵

| 案例 | 真实材料 | 路由（理由/置信度见 `route.json`） | 领域与工具 | 准备 / 确认 / 总计 | 结果 |
|---|---|---|---|---|---|
| 安全环保公文 | 用户会话资料《2026年冬季安全生产培训安排.md》（原文，601 字） | `gongwen`（1.0）/`ehs-expert`（1.0）/`writing-task`（0.95），`fast_rule`，模型未调用 | `ehs-expert` 角色 A2/A5/A6/A7，声明 `kb_search`+`web_search`；A3 实际检索 4 次，找到 NB/T 10096-2018 隐患排查条文补证 | 29.58s / 58.66s / **90.83s** | `delivered`，5 交付物，A1–A8 全 completed |
| 计算机论文 | `arXiv:2005.11401v4` 原文摘要、方法要点与表 1 的逐字摘录（真实公开论文，非虚构） | `lunwen`（0.9）/`computer-expert`（0.9）/`writing-task`（0.95），`fast_rule` | `computer-expert` 角色 A2/A5/A6/A7，声明 `kb_search`+`web_search`；A3 检索 4 次，知识库无匹配，证据全部来自用户材料，缺口如实留白 | 41.33s / 165.02s / **210.29s** | `delivered`，5 交付物；正文 4.8k 字，摘要/关键词/引言/相关工作/方法/实验/讨论/结论/参考文献 |
| 技术规范 | 《实时数据接入、传输、存储及接口项目技术规范书》逐字节选（4.6k 字，完整 28.7k 字 docx 亦归档） | `guifan`（0.9）/`computer-expert`（0.9）/`writing-task`（0.95），`fast_rule` | `computer-expert` 角色 A2/A5/A6/A7，声明 `kb_search`+`web_search`；A3 发现同项目条款补证和 1 条口径冲突，3 处缺口标待核实 | 56.16s / 135.57s / **195.79s** | `delivered`，5 交付物；范围/引用文件/术语/总体要求/接入/传输存储/接口验收齐全 |

汇总：[matrix.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-1/matrix.json>)，逐例原始证据：`runs/ehs_notice/`、`runs/computer_paper/`、`runs/tech_spec/`。三例三技能均进入 `case.skills` 与 `skill_injection.ids`；A5/A6 审校清单分别来自 `**-SKILL.md` 与领域包 `references/checklist.md`（`review_profile` 分别为 ehs/computer）。

## 验收项

| 验收项 | 结果 | 证据 |
|---|---|---|
| 3 类真实材料各至少 1 例 | PASS：安全环保公文、计算机论文、技术规范三例；材料原件/摘录在 `materials/`，每例会话上传记录在 `summary.json` | `materials/`、`runs/*/summary.json` |
| 走完需求→路由→确认→多技能→A1–A8→交付 | PASS：3/3 `awaiting_confirm`→`confirm`→`delivered`；每例 A1–A8 全部 completed；`skill_injection.ids` 恰为三包 | `runs/*/summary.json`、`runs/*/case.json`、`matrix.json` |
| 路由/理由/技能组合可见 | PASS：fast_rule，三包均有 `reason`+`confidence`；置信度 0.9/0.95/1.0；`catalog_snapshot`、`route_ms` 留档 | `runs/*/route.json`、`runs/*/prep-before-confirm.json` |
| 领域与工具使用符合预期 | PASS：领域包均解析出 A2/A5/A6/A7；A5/A6/A7 `allowed/satisfied` 含 `kb_search`+`web_search` 且 `denied=[]`；A3 均执行 4 次检索并如实记录命中/缺口；无缺工具阻断 | `runs/*/case.json` 的 `tool_snapshot`、`prep.evidence.summary`、`route`；`matrix.json` |
| 完整交付物 | PASS：每例 docx、合规差异核查表 xlsx、待人工确认清单 md、素材索引 md、修订历史 md，共 5 件；docx 可被 python-docx 打开（段数 19/43/104） | `runs/*/artifact-*`、`matrix.json` 的 `docx` 检查 |
| 记录耗时与失败点 | PASS：三个最终成功例的 prep/confirm/total 秒数已入表（总 496.91s）；失败尝试与模型/环境失败点单列并归档 | `runs/*/summary.json`、`runs/attempt-*/`、`commands.txt` |
| 定向测试 | PASS：`test_writing_review.py` 9、`test_skills.py` 15、`test_need_brief.py` 5、`test_writing_multi_skill.py` 9，共 **38 passed** | `tests-focused.txt` |
| 全量检查 | PASS：`check.sh` **EXIT=0**；product/native **1149 passed**；kb_core/legacy **102 passed**；compileall、ruff、no_flask、no_cloud 全过 | `check-full.txt` |
| 汇总核对 | PASS：`verify_matrix.py` 三例全部 `passed=true`，`ok=true`；真实模型耗时合计 496.91s | `matrix.json`、`verify_matrix.py` |

## 失败点与处理

- **缺陷（已修）**：S-490 旧 Workflow 第二轮迁移、S-491 旧包 `roles` 丢失误拦 A3、S-492 按推荐续答清空领域、S-493 论文/规范章节门禁仍用通用四节。根因、修法、测试见上节与 `docs/ISSUES.md`。
- **隔离环境**：dev 启动时与生产的插件运行时争用 5401，dev 用 `PLUGIN__DISPLAY_PLUGIN_DEBUG_URL=ws://localhost:5402/plugin/debug/ws` 后正常；不新增产品服务/端口。开发数据副本的 `data/product/config.yaml` 里该值仅用于 dev。
- **模型服务偶发**：`RequesterError` 在若干次首轮 A1 和一次第二轮 A6 出现；冷却后重新发起，B 用同一材料与提示重试成功，C 改用逐字节选后成功；失败尝试保存在 `runs/attempt-model-error/`、`runs/attempt-a6-model-error/`、`runs/attempt-requester-docx/`。其中技术规范首次用完整 28.7k 字 docx 作材料未成功，改用逐字 4.6k 节选后完成；完整文件保留在 `materials/`。**不将模型服务波动推断为产品逻辑缺陷，不据此编造稳定性结论。**
- **领域数据现状**：旧安装仓库的领域包仍是 1.6.6 旧版本，T3-6 已约定的升级/发布方式不在 T4-1 范围；本次只在路由/就绪层用 2.0 种子声明补齐，不写回生产安装仓库。

## 质量观察（转 T4-4，不阻塞 T4-1 流程）

- 论文/技术规范的 `pending_md` 头部“体裁”仍显示旧 `spec` 的“其他”（A1 `need_brief` 已是“学术论文/技术规范书”）；正文结构与路由已正确。登记 **S-494**，在 T4-4 质量抽查中修复并复验。
- 论文 A6 的 1 条差异为把 arXiv 编号 `2005.11401` 与会议年份 `2020` 误当数字冲突（终审仍交付，待人工确认清单已列出）；待 T4-4 核对是否应纠正审校提示/策略。
- T4-1 起始时为核对版本，现行生产 1.6.6 上留下的前缀冒烟会话 `43489143-…` 与用例 `38e002bd…` 是测试记录，不参与验收；正式矩阵全部在 dev 副本。

## 残余（不属于 T4-1）

- T4-2 修改/审校/润色实测；T4-3 旧功能与整中枢页面回归；T4-4 质量指标与 S-494 等质量项；T4-5 证据归档与 P4 阶段门。
- 真实生产 2.0 切换仍按 T6-3 执行，需用户确认；本轮未部署。
