# T4-4 验收卡

**PASS。** 质量抽查用 5 个真实任务、5 个输入文档、3 份原始材料核对路由、A5/A6 审校、A8 终审、事实/数字/引用、修改保留原意与 docx 格式；**路由命中 5/5、A8 通过 5/5、docx 可打开 5/5**。S-494/S-495/S-503 已修复并复验；定向 **35 passed**、写作链 **183 passed**、`check.sh` **EXIT=0**（product/native **1159 passed**、kb_core/legacy **103 passed**）。

## 质量抽查表

| 样本 | 输入文档（原始材料） | 路由 | A5/A6 问题（高） | A8 | 改动条目 | 格式 | 确认→成稿 |
|---|---|---|---:|---|---:|---|---:|
| 安全环保通知（起草） | `2026年冬季安全生产培训安排.md`（同文件） | `gongwen`+`ehs-expert`+`writing-task` 命中 | 4/2（0） | pass | 9 | docx 可打开（19 段） | 58.66s |
| 计算机论文（起草，T4-4 复验） | `RAG-材料.md`（同文件） | `lunwen`+`computer-expert`+`writing-task` 命中 | 15/3（4） | pass | 16 | docx 可打开（37 段） | 180.75s |
| 技术规范（起草，T4-1 已交付样本） | `实时数据接入传输技术规范书-节选.md`（同文件） | `guifan`+`computer-expert`+`writing-task` 命中 | 15/7（2） | pass | 25 | docx 可打开（104 段） | 135.57s |
| 通知修改（T4-4 复验） | `关于开展2026年冬季安全生产培训的通知-原稿.md`（同源材料） | `gongwen`+`ehs-expert`+`revise-task` 命中 | 4/6（2） | pass | 2 | docx 可打开（21 段） | 28.2s |
| 论文润色（T4-2 已交付样本） | T4-1 论文成稿（同源材料） | `lunwen`+`computer-expert`+`polish-task` 命中 | 0/0（0） | pass | 11 | docx 可打开（52 段） | 32.97s |

## 指标（只从既有真实验证统计，不写产品库）

| 指标 | 结果 | 口径 |
|---|---|---|
| 路由命中率 | **5/5 = 100%** | 最终技能组合与预期组合逐项一致；路由置信度最低 0.9 |
| 交付前被改样本率 | **5/5 = 100%** | A7/修改/润色实际产生改动条目；写任务 3 例均有 A7 修订 |
| 交付后人工改率 | **N/A** | 5 例均为测试会话，无真实用户交付后改动，不编造 |
| 低置信问询率 | **0/5 = 0%** | `needs_clarification=true`、关键角色 `missing` 或未解决冲突才计；A1 正常访谈追问不计 |
| A8 通过率 | **5/5 = 100%** | 交付样本 `finals.1.all_pass=true` |
| 平均确认→成稿 | **87.23s** | 5 例 `confirm_elapsed_s` 平均；不含写前访谈 |
| 格式 | **5/5** | 交付 docx 均能被 python-docx 打开并读出正文段落 |

指标与逐例证据：[quality.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-4/quality.json>)、[quality.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-4/quality.md>)、[quality-audit.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-4/quality-audit.txt>)。核对脚本 [quality_audit.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-4/quality_audit.py>) 的 12 项检查全部为 true。

## 缺陷闭环

### S-494 交付物头部体裁

- 修复：[writing.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing.py>) 的 `prepare_case` 在 `spec.genre` 缺省或为“其他”时，用已确认的 `need_brief.genre.name` 回填。
- 复验：T4-4 新论文交付物 `待人工确认疑点清单` 头部为 **`体裁：学术论文`**；对 T4-1 规范书 prep 用当前代码离线重放，头部由 **`体裁：其他`** 变为 **`体裁：技术规范书`**；两次新规范重跑的 `case.spec.genre` 也都为“技术规范书”。
- 证据：`runs/computer_paper/artifact-待人工确认疑点清单.md`、`quality.json` 的 `s494_header`、`test_writing_quality.py` 的头部回填用例。

### S-495 arXiv 编号被当数字冲突

- 修复：A6/A8 提示词增加“arXiv 编号、标准号、文号、版本号、年份是标识或时间口径，不能直接与数值指标比较”；[draft.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/kb_core/writing/draft.py>) 的 `REF_RE` 同时摘掉 `arXiv:2005.11401v4`，避免数字审核再次误报。
- 复验：T4-4 新论文的数字审核 0 行、A6 不再提 arXiv、A8 通过；T4-1 旧稿的 1 条冲突行留档对照。`test_writing_core.py` 正例不报 arXiv、反例仍能报真实年份不一致。
- 证据：`quality.json` 的 `s495_identifier_numbers`、[tests-focused.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-4/tests-focused.txt>)。

### S-503 直接贴稿修改的干净原稿与未变化对照

- 修复：贴稿路径按“原稿如下/原文如下”等标记提取干净原稿；任务修改/润色的对照按**原稿→成稿**真实逐行差异生成，保留对得上的 A7 理由，自动排除未变化项与 A4 引入又被 A7 清掉的中间标记；对照“任务”行只留要求段。
- 复验：T4-4 直接贴稿修改的原稿 **693 字**、不含“请修改…/原稿如下”；对照仅列 **2 条真实改动**（培训内容补急救演练、工作要求新增请假报备）；对照任务行仍保留两条修改要求，但不含原稿全文；A8 通过。
- 证据：`runs/revise/summary.json`、`runs/revise/artifact-原稿.md`、`runs/revise/artifact-修改对照.md`、[tests-focused.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-4/tests-focused.txt>)。

## 事实、原意与格式核对

- 5 个成功样本的 A8 全部 `all_pass=true`；A5/A6 的高风险问题均在流程内处理或由 A8 判定闭环，未把未闭环高风险稿并入样本。
- 修改样本的 2 条改动均来自用户明确要求；未改动的事实、数字、日期、联系方式、章节与序号保留，A8 7 项通过（1 条排版空行 warn）。润色样本数字集合与结构标题逐项一致。
- 论文复验的 A6 仍有 low 级提示（表述边界、摘要篇幅等），但无 fail；规范书样本 A8 通过，保留其原有的缩略语、指标测试条件等 warn 供后续文种包完善。
- 5 个 docx 均可被 python-docx 打开；EHS 通知仍走现有公文版式，不新增模板或角色。

## 验证与边界

- **定向**：`tests-focused.txt` **35 passed**；**写作链**：`writing-tests.txt` **183 passed**；**全量**：`check-full.txt` `EXIT=0`，product/native **1159 passed**、kb_core/legacy **103 passed**，静态检查通过。
- **失败尝试**：修改复验第一轮 A8 虽通过，但改动对照仍混入 5 条“未改/未补”说明，已修提示词与过滤；第二轮 A8 因对照漏掉 A4 已落地的两项真实修改而打回，改为原稿→成稿净差异后第三轮通过。三轮分别保留在 `runs/attempt-revise-unchanged-notes/`、`runs/attempt-revise-netdiff-missing/`、`runs/revise/`。技术规范两次新重跑因 A4 把“原件/本轮取证”等内部过程写进正文、或 A8 未闭环 1 条高风险而失败，保留在 `runs/attempt-tech-spec-a4-process-leak/`、`runs/attempt-tech-spec-a8-open-loop/`；A8 正确拒绝，未冒充交付，技术规范抽查仍用 T4-1 已交付样本。
- **边界**：只在隔离 dev（18765）运行真实模型；**生产未部署 2.0、未重启**，MainPID `863785`、启动时间 `2026-12-24 21:35:07`、版本 1.6.6；未新增服务/端口/角色/数据表；dev 已停止。
- **数据**：质量指标只写入 `docs/evidence/`，未写入产品数据库或界面；未改 A1–A8 节点、角色、门禁、两轮上限与打包骨架，只改审校/修订提示词与质量修复。
- **残余**：T4-5 证据归档与 P4 阶段门；S-483（git 私有更新 ref 坏对象）仍在；科技规范新重跑的内容质量问题由 A8 拦截，后续 P5 扩包/质量提升再处理。

## 下一步

T4-5 整理 P4 证据、检查 P1–P3 遗留 ISSUES、写 P4 阶段门；通过后才进 P5。
