# P4 阶段门：最小闭环与整座中枢回归

**PASS（2026-12-25 02:12 CST）**

**阶段目标**：在隔离 dev 上用真实模型与真实材料跑通 2.0 最小写作闭环，回归旧技能、模板、检索、Word/公文版式与整座个人知识中枢页面，并完成质量抽查、指标记录和证据归档；正式公文 A1–A8 主链路的节点、角色、门禁、两轮上限与打包骨架保持不动。

## 任务闭环

| 任务 | 结论 | 验收证据 |
|---|---|---|
| T4-1 真实材料矩阵（写作） | PASS：安全环保公文、计算机论文、技术规范 3/3 走完 A1 访谈→确认→三技能→A1–A8→交付；每例 5 件交付物，真实模型合计 496.91 秒；S-490～S-493 已修 | [T4-1/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-1/ACCEPTANCE.md>)、[matrix.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-1/matrix.json>) |
| T4-2 修改/审校/润色实测 | PASS：修改、审校（只出意见）、审校→修订/复签、润色四例全部交付；润色 11 处仅语言层，数字/结构/规范性用语未变；S-496～S-502 已修 | [T4-2/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-2/ACCEPTANCE.md>)、[matrix.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-2/matrix.json>) |
| T4-3 旧功能与整座中枢页面回归 | PASS：22 个技能（13 种子+9 扩展）、8 套模板、混合检索、写前状态重启恢复、Word/公文版式通过；UI 巡检 255 项无失败；S-504 已修 | [T4-3/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/ACCEPTANCE.md>)、[regression.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/regression.json>)、[ui-audit.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/ui-audit.txt>)、[ui-matrix.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/ui-matrix.txt>) |
| T4-4 质量抽查与指标 | PASS：5 个真实任务/3 份原始材料，路由 5/5、A8 5/5、docx 5/5、低置信问询 0%；平均确认→成稿 87.23 秒；S-494/S-495/S-503 已修并复验 | [T4-4/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-4/ACCEPTANCE.md>)、[quality.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-4/quality.json>)、[quality.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-4/quality.md>) |
| T4-5 证据归档与阶段闭环 | PASS：T4-1～T4-4 证据与失败尝试齐全；P1–P3 遗留核对无新增阻断；本阶段门通过 | [ARCHIVE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/ARCHIVE.md>)、[evidence-audit.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/evidence-audit.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/check-full.txt>) |

## 过闸条件逐项

| 过闸条件 | 结果与证据 |
|---|---|
| 真实材料与完整交付物 | 安全环保通知/论文/技术规范 3 例均为真实材料、真实模型与生产数据副本；每例 5 件交付物、A1–A8 全 completed，见 T4-1 验收卡与 `runs/*/artifact-*`。 |
| 路由、理由与技能组合可见 | 三例均 `fast_rule` 命中 `gongwen/lunwen/guifan + ehs-expert/computer-expert + writing-task`，每包带中文理由与置信度；T4-4 的 5 个样本路由全部命中（最低置信度 0.9）。 |
| 修改、审校、润色不越权 | T4-2 四例：审校只有 `review_md`、原稿 0 改动；修改/润色保留原稿、对照和修订历史；A8 全部 `all_pass=true`、0 fail；`review_revise` 链原稿 4,848→修订 5,730→润色 5,740 字连续。 |
| 旧功能与整座中枢页面回归 | T4-3：22 条技能全部启用且元数据齐全；8 套模板逐套生成、章节缺失 0；`/api/search` 混合检索 5 命中真实材料；`audit.py` 136 项 ok、末行 `FAIL: 0`；`matrix.py` 119 项 ok、末行“有问题的页面/视口: 0”；1440/390 刷新恢复同一会话、console error 0。 |
| 质量抽查与指标真实 | T4-4：5 个成功样本均来自测试会话；路由 100%、交付前被改 100%、低置信问询 0%、A8 100%、docx 5/5、平均确认→成稿 87.23 秒。用户交付后人工改率如实记 `N/A`，指标只写证据目录，未写产品库。 |
| 无编造/无依据不冒充事实 | 真实材料矩阵与质量抽查均记录原始来源；A8 对未通过的技术规范新重跑正确拒绝（2 次失败尝试留档），未将未闭环高风险稿并入成功样本；真实数字冲突仍会被 A6/A8 报出。 |
| 主链路与边界 | P4 未改正式 `write` 的 A1–A8 节点、角色、门禁、两轮上限与打包骨架；仅改审校/修订/任务提示词、质量修复与证据工具。未新增角色、数据表、产品服务或端口；T4-1～T4-4 均只在隔离 dev（18765，数据副本）运行，生产未部署 2.0、未重启。 |
| 证据完整、失败有结论 | T4-1～T4-4 的 `OPENING-CARD/ACCEPTANCE/commands`、命令输出、真实用例、汇总 JSON、截图/模板生成物和 15 个失败尝试目录齐全；每条失败在 [ARCHIVE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/ARCHIVE.md>) 第 2 节有结论，不计入成功样本。 |
| 阶段级回归与证据审计 | T4-5 `check.sh` **EXIT=0**：product/native **1159 passed**、kb_core/legacy **103 passed**；信号静态检查通过。[archive_audit.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/archive_audit.py>) 对 T4-1～T4-5 及阶段门逐项核对，最终见 `evidence-audit.txt`。 |

## 阶段整合与运行证据

- **全量检查**：T4-5 [check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/check-full.txt>) `EXIT=0`，product/native **1159 passed**、kb_core/legacy **103 passed**；T4-1～T4-4 也各自保留当轮全量检查。
- **定向链**：T4-1 38 passed；T4-2 36 passed（写作全量 171）；T4-3 83 passed；T4-4 35 passed（写作全量 183）。
- **证据审计**：[evidence-audit.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/evidence-audit.txt>) 与 [evidence-audit.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/evidence-audit.json>)：**122/122 项通过**，`RESULT: PASS`；检查覆盖任务文件、验收卡 PASS、关键 JSON、失败尝试、UI 输出、模板数量和阶段门。
- **生产只读**：[production/state.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/production/state.txt>)：四服务（kb-api、kb-app-legacy、kb-next、kb-next-gw）active；`kb-next` MainPID **863785**、启动 **2026-12-24 21:35:07**、版本 **1.6.6**、`/healthz` ok；dev 18765 无监听。`/api/version` 的 commit 随工作树 HEAD，不代表生产已加载 2.0 代码。本轮未部署、未重启、未改生产数据。
- **台账与缺陷**：P4 新登记 S-490～S-504 共 15 项全部已修；S-493 已由 T4-1 论文/技术规范真实交付复验。P1–P3 遗留见 [ARCHIVE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/ARCHIVE.md>) 第 3 节。

## 已知不阻断项

- **S-483**：git 私有 `refs/kb-update/tag` 坏对象导致 auto-gc repack 失败；按铁律不改 `.git`，仅登记。不影响 P4；提交、tag 与快照仍正常。
- **S-475（通用口径）**：对外介绍（promo）路径已在 UX 阶段闭环并真实通过；通用 A7“不得删待确认”与终审口径未在 P4 越界修改，留待后续确认。
- **P1 许可存量空值与候选搜索限制**：`kbx_skill_install.license` 14 条空值未原地回填；候选搜索复用必应 RSS，可能返回非直链网页，界面不自动安装。均已在 P1 阶段门登记，不阻断 P4；P5 按名字找候选时继续按既有边界验证。
- **测试会话**：`f1bb43e9…`、`ed26f76c…` 仍是既有测试数据，未清理、未纳入 P4 成功样本。

## 阶段门结论与下一步

**P4 PASS。** 2.0 写作最小闭环在真实材料上跑通；修改/审校/润色行为正确；旧 22 技能、8 套模板、检索、Word/公文版式与整座中枢页面回归通过；质量指标和失败结论可复查；正式公文主链路未改，生产 2.0 切换仍未执行。

**下一步**：进入 **P5/T5-1 按名字找候选全流程**。P5 继续按「对话/设置按名称搜索→候选信息可核对→确认后安装/直接给 URL/zip」推进；不得新造市场后台，不得编造来源/许可；S-483 等已知项仍按原边界保留。生产切 2.0 仍按 T6-3 等用户确认。
