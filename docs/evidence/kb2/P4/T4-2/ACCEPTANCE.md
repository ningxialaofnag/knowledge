# T4-2 验收卡

**PASS。** 修改、审校、润色三类任务在隔离 dev（18765）用真实模型跑通四例：① 新会话贴原稿+修改要求，A2 出修改方案，交付修改稿/改动对照/原稿/修订历史；② 已写论文会话换成审校任务包，只出《审校意见》，只有 `review_md`，原稿 0 改动；③ 审校完成后经显式“保留已写继续”换修改任务包，25 条审校意见进入修订并由 A8 复签；④ 修订后的论文再换润色任务包，11 处语言层改动，数字、章节结构、规范性用语均未变。四例全部 `delivered`、A8 通过；定向 **36**、写作 **171**、全量 **1154+102** passed；生产未部署、未重启。

## 实现闭环

- **任务组包输入补齐（S-496）**：[writing_operations.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/api/application/writing_operations.py>) 为 `product.writing.task.pack` / `task.pack.fail` 新增 `WritingTaskPackInput`，接受 `task`；此前真实任务在打包节点报 `Invalid fields: task`，审校/修改/润色都无法交付。
- **任务专用 A7/A8 提示词（S-497/S-498/S-499）**：[writing.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing.py>) 按任务挂专用提示词，不改变 `write` 的 A1–A8 主图、角色、门禁、两轮上限与打包骨架：
  - [task_review_final.md](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/builtin/prompts/task_review_final.md>)：审校 A8 只签《审校意见》完整性，不再把原稿当定稿验收；原稿的问题正是审校产出。
  - [task_revise_final.md](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/builtin/prompts/task_revise_final.md>)：修改 A8 只复签修改是否应用、应改项是否落实、原意/事实/结构是否保留，不要求重写原稿既有问题。
  - [task_polish.md](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/builtin/prompts/task_polish.md>) / [task_polish_final.md](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/builtin/prompts/task_polish_final.md>)：润色 A7 只改语言，不增删标题/编号/段落，不补引用/术语/定义，不改事实、数字、结论与规范性用语（应/必须/不得/宜/可）；润色 A8 只复签润色是否越界。
  - `_set_agent_system_prompt` 只替换系统提示词，保留节点原模型、工具、超时；`prepare` 结果增加 `skill_block` 供润色任务只用技能与任务包规则，不把原写作需求的 `must_include` 当润色清单。
- **A8 复签拿到逐条改动（S-500）**：[writing.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing.py>) 的 `collect_revision` 返回 `changes_text`，修改/润色 A8 输入同时带 `task_collect.result.summary` 与 `changes_text`，不再只看到“改动 N 处”。
- **失败任务保留上一版正文（S-501）**：[writing_prep.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_prep.py>) 的 `finish` 在非 write 任务未拿到 case_id 时不再用交付摘要覆盖 `last_body`，避免后续“审校后修订/润色”把摘要当原稿。
- **润色结构门禁口径（S-502）**：[writing.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing.py>) 的 `_structure_headings` 只比较编号与短标题（如 `3.1 实时数据库`、`一、培训时间地点`），不把“3.1 实时数据库 指……”或“一、培训时间地点。……”里的正文当结构；实际结构增删、标题改名仍能被拦截。
- **回归保护**：`test_writing_tasks.py` 新增任务组包字段、审校/修改/润色 A8 提示词、结构标题口径用例；`test_writing_switch.py` 新增失败任务保留旧正文用例。全量 `check.sh` 通过。

## 真实实测矩阵

| 任务 | 会话/来源 | 路由与任务包 | 原稿 → 结果 | 交付物 | 耗时 | A8 |
|---|---|---|---|---|---|---|
| 修改（贴稿+修改要求） | 新会话 `d3b89b75…`；原稿《关于开展2026年冬季安全生产培训的通知》693 字 + 修改要求；素材《2026年冬季安全生产培训安排》 | `gongwen + ehs-expert + revise-task`，A1 轻量 2 轮 → A2 修改方案（4 节）→ A4/A5/A6/A7/A8 | 输入 843 字 → 修改稿 740 字；两处要求均落地（培训内容补“急救常识与应急疏散演练”；工作要求新增请假报备条款） | `revised_docx`、`diff_md`、`original_md`、`task_history_md` | 访谈 21.68s + 确认 37.82s | 7 项，0 fail，1 warn；`all_pass=true` |
| 审校（只出意见） | 已写论文会话 `20321c53…`；原稿为 T4-1 真稿 4,848 字 | `lunwen + computer-expert + review-task`，写后显式切换并 `keep` | 原稿 4,848 字 → 原稿 4,848 字（0 改动）；A5 结构审 + A6 事实审 + A8 签意见 | 仅 `review_md`；无 docx | 68.17s | 7 项，0 fail，0 warn；`all_pass=true` |
| 审校 → 修订/复签 | 同上会话；审校完成后再次显式切换 `revise-task` 并 `keep` | `lunwen + computer-expert + revise-task`；25 条审校意见进入 `review_context`；A4/A5/A6/A7/A8 | 原稿 4,848 字 → 修改稿 5,730 字 | `revised_docx`、`diff_md`、`original_md`、`task_history_md` | 185.44s | 9 项，0 fail，2 warn；`all_pass=true` |
| 润色（不改事实/结构） | 同上会话；修订稿 5,730 字 | `lunwen + computer-expert + polish-task`，写后显式切换并 `keep`；A7 专用润色 → A8 复签 | 原稿 5,730 字 → 润色稿 5,740 字；11 处语言层改动 | `polished_docx`、`diff_md`、`original_md`、`task_history_md` | 32.97s | 8 项，0 fail，1 warn；`all_pass=true` |

链路核对：审校原稿 4,848 = 审校→修订原稿 4,848；修订结果 5,730 = 润色原稿 5,730。逐例证据在 `runs/revise/`、`runs/review/`、`runs/review_revise/`、`runs/polish/`；失败尝试在 `runs/attempt-*/`；补充成功尝试在 `runs/supplement-*`。汇总 [matrix.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-2/matrix.json>)，核对脚本 [verify_matrix.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-2/verify_matrix.py>)。

## 验收项

| 验收项 | 结果 | 证据 |
|---|---|---|
| 修改至少 1 例；有原稿、修改方案、修订稿、对照 | PASS：A2 修改方案标题“关于开展2026年冬季安全生产培训的通知（修改方案）”，4 节；交付修改稿/对照/原稿/修订历史 | `runs/revise/case.json`、`runs/revise/summary.json`、`runs/revise/artifact-*` |
| 修改保留版本与对照 | PASS：`original_md`、`diff_md`、`revised_docx` 均在；原稿 843 字保留，修改稿 740 字；两处修改落地 | `runs/revise/summary.json` 的 `checks` |
| 审校只出意见、不伪装定稿 | PASS：`review` 仅 `review_md`，无 docx；case 的 `draft.text` 与原稿逐字一致；`review_md` 写明“不改动原稿，也不作为定稿交付” | `runs/review/summary.json`、`runs/review/artifact-审校意见.md` |
| 审校确认后才修订/复签 | PASS：review 完成后通过 `prep/switch`（keep）进入 `revise-task`，`review_context` 25 条保留；修订后 A8 复签通过 | `runs/review_revise/summary.json`、`runs/review_revise/switch-request.json`、`runs/review_revise/prep-before-confirm.json` |
| 润色不改事实/结构，保留对照 | PASS：数字集合逐项一致；结构标题逐项一致；规范性用语与强度项 pass；11 处改动逐条对照；原稿保留 | `runs/polish/summary.json`、`runs/polish/artifact-润色对照.md`、`runs/polish/artifact-原稿.md` |
| A8 门禁正确 | PASS：四例 A8 全部 `all_pass=true`、0 fail；review 只签意见完整性；revise/polish 只复签改动与保留项 | 四例 `summary.json` 的 `final`、`checks` |
| 定向测试 | PASS：`test_writing_tasks.py`、`test_writing_switch.py`、`test_writing_review.py`、`test_writing_prompt_contract.py`、`test_packaging_resources.py` 共 **36 passed** | [tests-focused.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-2/tests-focused.txt>) |
| 写作全量回归 | PASS：`tests/product/test_writing*.py` **171 passed** | [writing-tests.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-2/writing-tests.txt>) |
| 全量检查 | PASS：`check.sh` **EXIT=0**；product/native **1154 passed**；kb_core/legacy **102 passed**；compileall、ruff、no_flask、no_cloud 全过 | [check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-2/check-full.txt>) |
| 汇总核对 | PASS：`verify_matrix.py` 六项检查全 true，退出 0 | [matrix.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-2/matrix.json>) |

## 失败点与处理

| 编号 | 现象 | 根因/修法 | 状态 |
|---|---|---|---|
| S-496 | 真实审校在打包节点报 `Invalid fields: task`，`pack_task_case` 走不到，交付为空 | 组包 operation 输入类型只有 `case_id`；`WritingTaskPackInput` 补 `task`，`task.pack` / `task.pack.fail` 均改用它 | **已修**；失败归档 `runs/attempt-review-pack-error/` |
| S-497 | 审校任务 A8 用写作终审提示词，因原稿自己的高风险问题判本次审校 fail（审校本应只签意见） | 新增 `task_review_final.md`，审校 A8 只查《审校意见》完整性；`test_writing_tasks.py` 覆盖 | **已修**；失败归档 `runs/attempt-a8-prompt-error/` |
| S-498 | 修改/润色 A8 仍按写作终审验收原稿，润色因原稿既有问题失败 | 新增 `task_revise_final.md` / `task_polish_final.md`，只复签修改/润色是否应用、是否越界、保留项是否齐全 | **已修**；`runs/review_revise/`、`runs/polish/` |
| S-499 | 通用修订提示词把“润色”做成重构：加 4.1/5.1 小节、补引用、改标题 | 新增 `task_polish.md`，润色只用语言层改动；禁止增删标题/编号/段落、补引用/术语/定义、改规范性用语；最终论文润色 11 处均语言层，规范性用语项 pass | **已修**；失败归档 `runs/attempt-polish-a7-structure/` |
| S-500 | 润色 A8 只看到“改动 N 处”，看不到逐条改动，无法核对对照 | `collect_revision` 返回 `changes_text`，A8 输入并入逐条改前→改后→理由 | **已修**；`test_revise_task_keeps_original_modified_and_diff` 断言 |
| S-501 | 失败的审校任务把交付摘要写进 `last_body`（76 字），再切润色就拿摘要当原稿 | `finish` 对非 write 任务在 case_id 缺失时保留上一版 `last_body`；补 `test_failed_task_keeps_previous_body_instead_of_delivery_summary` | **已修**；失败归档 `runs/attempt-polish-summary-source/` |
| S-502 | 润色结构门禁把 `3.1 实时数据库 指……`、`一、培训时间地点。……` 这类正文当标题，语言层润色被误判结构改动 | `_structure_headings` 只提取编号+短标题，正文可润色；实际增删标题/改标题仍拦截；补 `test_structure_headings_ignore_body_changes_but_catch_structure_edits` | **已修**；失败归档 `runs/attempt-polish-structure-gate/` |

**补充**：S-494/S-495 按 T4-1 约定仍属 T4-4；本轮未改。

## 质量观察（转 T4-4，不阻塞 T4-2）

- **S-503**：直接贴稿修改时，`original_draft` 是本轮用户消息全文，因此 `原稿.md` 和修改对照的“任务”区带上了“请修改下面这份通知原稿……原稿如下：”的要求段；A4 产出的修改稿本身已清理，两处修改与保留项正确。A8 因此对“对照中改前=改后”的未变化条目给出 1 条 warn。T4-4 质量抽查时再定是否从贴稿中提取干净原稿，并清理未变化对照。
- `review_revise` 的 2 条 warn 为参考文献出版项、内部措辞/待核实写法统一，属于修订内容质量，不属任务路径失败。
- `polish` 的 1 条 warn 为“访问精确操作”等可选的进一步统一，A8 明示非复签要件，不阻塞。

## 残余与边界

- 本轮只在隔离 dev（18765，数据副本 `kb-next-dev/kb-root/data`）运行；**生产未部署 2.0、未重启**（MainPID `863785`，ActiveEnterTimestamp `2026-12-24 21:35:07`）。`/api/version` 读取工作树 HEAD 显示 `24bce31`，不代表生产已加载本轮代码；生产 2.0 切换仍按 T6-3 等用户确认。
- 本轮复用了 T4-1 的论文/技术规范 dev 会话做写后任务切换；T4-1 的归档证据未改。失败尝试与补充成功尝试均保留在 `runs/`，不混入最终四例。
- 未改正式公文 `write` 的 A1–A8 节点/角色/门禁/两轮上限/打包骨架；未新增角色、表、服务、端口。
- 后续：T4-3 旧功能与整中枢页面回归、T4-4 质量抽查与指标（含 S-494/S-495/S-503）、T4-5 证据归档与 P4 阶段门。S-483 仍在。
