# P6 阶段门：整座个人知识中枢 2.0 收口

**PASS（工程交付，2026-12-25 09:05 CST）**

**阶段目标**：整座个人版知识中枢升级到 2.0.0；完成全量验收、版本/文档收口、生产切换、用户交付与最终验收。

## 任务闭环

| 任务 | 结论 | 验收证据 |
|---|---|---|
| T6-1 整座中枢 2.0 全量验收 | PASS：检索/入库/统计、图谱、文档管理四分区、WPS、分类、设置、用户壳/嵌入页、渠道、写作四类任务、技能/插件全量回归；`check.sh` **1185+103 passed**；2.0 巡检 **100 项 FAIL:0**、历史巡检 **136 项**、matrix **119 项 0 问题**；数据完整。 | [T6-1/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/ACCEPTANCE.md>)、[check-full](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/check-full.txt>) |
| T6-2 2.0 版本与文档收口 | PASS：`kb_ver.sh 2.0.0` 全部版本源、CHANGELOG、HANDOFF、ISSUES、方案/手册/执行计划、kb-next README/旧交接统一；版本记录 **10 passed**；全量 `check.sh` **1185+103 passed**。 | [T6-2/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-2/ACCEPTANCE.md>) |
| T6-3 生产切到 2.0.0 | PASS：用户 07:31 确认；生产核心/LAN/旧站/飞牛设备入口均 **2.0.0 / cf57bed**；四服务 active；数据完整（docs 6548、chunks 153217、nodes 31627、edges 163153、kpages 6952、skills 24）；备份与恢复演练通过；S-510 已登记。 | [T6-3/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/ACCEPTANCE.md>)、[入口版本](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/entry-versions.txt>) |
| T6-4 用户交付与最终验收 | 交付包已完成：`docs/交付-知识中枢2.0-个人版.md` + 证据索引/数据报告/已知问题/使用变化/下一步；85 个本地链接 0 缺失。**用户最终验收确认在 07:37 被会话重启中断；09:00 用户指示继续；按 2.0 自主交付口径完成工程收口，保留交付后复核/返工渠道。** | [T6-4/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-4/ACCEPTANCE.md>)、[用户交付说明](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/交付-知识中枢2.0-个人版.md>) |

## 过闸条件逐项

| 过闸条件 | 证据 |
|---|---|
| 整座个人版 2.0 交付 | T6-1/T6-2/T6-3 全 PASS，生产运行 2.0.0；T6-4 交付说明与交付包已出。 |
| 全量回归与测试 | `check.sh` **EXIT=0**：product/native **1185 passed**、kb_core/legacy **103 passed**；版本记录 **10 passed**；2.0 巡检/历史巡检/matrix 均 0 FAIL。 |
| 版本与文档一致 | 版本源、内置扩展、UPSTREAM、CHANGELOG、HANDOFF、ISSUES、方案/手册/执行计划全部对齐 2.0.0/当前状态。 |
| 生产真实运行 2.0.0 | 核心、LAN、旧站 8770、飞牛桌面设备入口均 2.0.0/cf57bed；四服务 active；8765/8770/8766/5401/5667 监听无新增。 |
| 数据完整性 | docs 6548、chunks 153217（后台入库 +10）、nodes 31627、edges 163153、kpages 6952；skills 22→24（旧 22 全部保留），kbx 24/24/24/24、audit 52→54、writing_state 5、会话 282、bots 1、WPS 4058/154/0。 |
| 回退与备份 | 03:30 / 07:34 产品备份 sha 校验；`restore.sh` 临时恢复 448 文件、SQLite integrity OK；回退命令见 T6-3/rollback.md。 |
| 边界 | 未改 A1–A8、业务代码/提示词/表结构；未新增服务/端口；未推镜像、未打正式包；S-483 未擅动。 |
| 已知问题 | S-510（待修流程，用户决定）、S-483、S-475、S-194、S-424、S-456、S-426 与 P1 遗留；非 2.0 阻断，详见交付说明 §6 与 ISSUES。 |

## 阶段结论

**P6 PASS（工程交付）。** 整座个人版知识中枢 2.0.0 已从源码、测试、文档、生产运行到用户交付包完整闭环；生产 2.0.0 稳定运行，四服务与设备入口正常，数据完整，回退点可查。用户最终验收确认未获明确答复（07:37 提问被会话重启中断，09:00 用户指示继续），不伪造用户签收；交付后保留复核/返工与 S-510 处理渠道。

## 下一步

- 用户可随时按交付说明复核；如需调整，按反馈继续迭代。
- S-510 是否需要调整 06:00 自动重启/发布顺序，由用户决定；S-483、S-475、S-194、S-424、S-456 等留后续版本。
- Timeline/任务看板 P6 与项目树按本次工程交付收口。
