# T3-5 验收卡

**PASS。** 文体包的基线审校项与领域包的专业项已合成 A5/A6 审校清单，一条只归一个审校官；A3 证据资料官拿到领域包的 `kb_scope`/`preferred_sources`，按“用户材料 > 内部知识库 > 外部补证”检索与给来源；无领域包或缺少技能包时退回现有基线；A1–A8 主链路节点、角色、门禁、两轮上限与打包未改。

## 实现

- 新增 [writing_review.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_review.py>)：从文体包 `自检清单/检查清单/审校清单` 提取基线；优先读取领域包 `references/checklist.md`，没有附件时退回领域包正文的检查清单；按结构/逻辑/文风与事实/数字/引用关键词拆分 A5/A6，显式 `A5`/`A6` 章节标记优先；一条只分派一次；无领域包退回文体基线，无文体包或文体包没有清单时退回内置基线；提供 A3 的 `domain_retrieval_scope`（`kb_scope`、`preferred_sources`、来源优先级、内部库优先、缺依据标 `待核实`）。
- [writing.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing.py>)：运行开始时随技能快照冻结 `review_checklist`；`prepare_case` 写入 case 并在 prepare 结果返回；主写作 Workflow 的 A5/A6 输入分别引用 `review_checklist.a5`/`a6`；review/revise 任务路径同样注入；旧写作 Workflow 通过 `_ensure_review_checklist_inputs` 回填固定输入/参数后再过骨架校验。
- [writing_prep.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_prep.py>)：`_plan_and_evidence` 把 `retrieval_scope` 放进 A3 输入和证据台账；A3 用户输入明确要求按 `kb_scope/preferred_sources` 检索、内部知识库优先、外部只补证。
- [writing_route.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_route.py>)：候选与 `route_plan` 逐包携带 `kb_scope`、`preferred_sources`、`review_profile`，用户手工调整路线同样保留。
- [skills.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skills.py>) 与 [skill_metadata.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skill_metadata.py>)：技能目录记录/索引保留领域字段与 `review_profile`。
- [writing.json](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/builtin/workflows/writing.json>)：用新构建器重生，A5/A6 四个输入位（两轮）加入各自清单引用。
- 新增 [test_writing_review.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_writing_review.py>) 9 个用例；新增 [review-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/review-demo.json>) 演示。
- **未改** A1–A8 节点、角色、门禁、两轮上限、打包；未改 A1/A2/A3 提示词文件与角色工具权限；未新增表/服务/端口；未部署生产、未重启生产、未改生产数据。

## 验收项

| 验收项 | 结果 | 证据 |
|---|---|---|
| 文体包基线 + 领域专业项 | `gongwen:SKILL.md` 基线 **9** 项，`ehs-expert:references/checklist.md` 专业项 **11** 项；演示全部通过 | [review-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/review-demo.json>)、[test-t3-5.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/test-t3-5.txt>) |
| A5/A6 分工不重叠 | A5 结构项与 A6 事实项文本集合交集为空；A5 含“文种选对/章节顺序”，A6 含“排放量/监测数据/法规标准名称”；Workflow 实际渲染后 A5 输入不含 A6 项、A6 输入不含 A5 项 | [test-t3-5.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/test-t3-5.txt>)、[review-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/review-demo.json>) |
| A3 检索范围/来源优先 | `route_plan` 携带 `kb_scope=安全环保类知识库;法规标准库`、`preferred_sources=知识中枢知识库;公开法规与标准`；A3 输入含 `retrieval_scope`；来源优先级固定为用户材料 > 内部知识库 > 公开法规与标准 > 其他公开来源 | [test-t3-5.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/test-t3-5.txt>) |
| 缺依据标待核实 | A3 规则含缺失写 `gaps` 并标 `待核实`；A6 规则要求无依据内容标 `待核实`、不得补造来源 | [test-t3-5.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/test-t3-5.txt>)、[review-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/review-demo.json>) |
| 无领域包退回基线 | 只有文体包时 `professional=[]`，A5/A6 只来自文体基线；缺文体包/领域包时使用内置 6 项基线并记录 `fallback` | [test-t3-5.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/test-t3-5.txt>)、[review-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/review-demo.json>) |
| 旧写作 Workflow 升级 | 去掉清单引用的旧图经 `_ensure_review_checklist_inputs` 回填后通过 `validate_writing_skeleton`，再次执行不重复改动 | [test-t3-5.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/test-t3-5.txt>) |
| prepare 结果与 case 留痕 | `prepare_case` 返回 `review_checklist`，case 保存同一份；运行快照冻结在 `skill_snapshot.review_checklist` | [test-t3-5.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/test-t3-5.txt>) |
| 定向/相关链/全量 | T3-5 定向 **9 passed**；相关链 **162 passed**；`check.sh` **EXIT=0**（product/native **1130 passed**、kb_core/legacy **102 passed**） | [test-t3-5.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/test-t3-5.txt>)、[test-p3-chain.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/test-p3-chain.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/check-full.txt>) |
| 静态与边界 | compileall、ruff、no_flask、no_cloud 全过 | [static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/static-checks.txt>) |
| 生产只读 | 前后 `production-before/after.json` **IDENTICAL**；七表计数 22/22/22/22/0/52/5，许可非空 8，max audit 52；四服务 active、版本 1.6.6、`/api/about` commit `5077f0e`、`/healthz` ok；本轮未部署/未重启/未改生产数据 | [production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-5/production/production-compare.txt>) |

## 说明

- 分类口径：清单项先看显式 `A5`/`A6` 章节标记；其余按“结构/逻辑/文种/标题/摘要/段落/受众/语体/格式/落款/印章”等结构词与“事实/数字/日期/名称/法规/标准/引用/金额/参数/实验/监测/来源”等事实词计数，事实词多才归 A6，同分归 A5；同一条文本全局去重，只进入一个角色。
- 领域专业项优先取 `references/checklist.md`，因为它包含完整的分节检查项；领域包正文的“检查清单（基线）”只在没有附件时兜底，避免同一领域注入两份重复清单。
- A3 的检索范围来自已确认并冻结的 `route_plan`；旧路线没有这两个字段时退回内部知识库优先的默认范围，不阻断写作。
- `review_checklist` 随运行快照冻结，不随运行期间技能目录变化；它只进入 A5/A6 输入，不改变门禁判定逻辑。

## 残余（不属于 T3-5）

- T3-6 缺工具/缺插件提示与阶段闭环；T4 实测矩阵与整座中枢回归；P5 扩包。
- S-483（git 私有更新 ref）仍在；真实测试会话 `f1bb43e9…`、`ed26f76c…` 仍待确认。
- 生产切换按计划留到 T6-3；本轮生产只读，不重启、不改版本。
