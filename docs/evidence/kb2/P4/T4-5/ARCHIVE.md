# P4 证据归档与遗留核对

- 阶段：知识中枢 2.0（个人版）P4「最小闭环与整座中枢回归」
- 归档：T4-5（前置 T4-1～T4-4 已验收）
- 结论：T4-1～T4-4 的验收卡、命令、真实用例、汇总 JSON、失败尝试和生产只读快照齐全；P4 新登记的 S-490～S-504 全部闭环；P1–P3 遗留中仅 S-483 等已登记不阻断项仍在，未发现阻断 P4 的未闭环问题。

## 1. 任务证据

| 任务 | 验收结论 | 关键原始记录 | 证据目录 |
|---|---|---|---|
| T4-1 真实材料矩阵（写作） | PASS：安全环保公文、计算机论文、技术规范 3/3 交付；每例 5 件交付物、A1–A8 全 completed；真实模型合计 496.91 秒 | [验收卡](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-1/ACCEPTANCE.md>)、[matrix.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-1/matrix.json>)、[check-full](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-1/check-full.txt>)、`runs/` 与 `materials/` | `docs/evidence/kb2/P4/T4-1/`（151 个文件，6 个失败尝试目录） |
| T4-2 修改/审校/润色实测 | PASS：修改、审校、审校→修订、润色四例全部交付；审校只有 `review_md`；润色 11 处均为语言层，事实/数字/结构未变 | [验收卡](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-2/ACCEPTANCE.md>)、[matrix.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-2/matrix.json>)、[check-full](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-2/check-full.txt>)、`runs/` | `docs/evidence/kb2/P4/T4-2/`（173 个文件，5 个失败尝试目录） |
| T4-3 旧功能与整座中枢页面回归 | PASS：22 个技能、8 套模板、真实检索、重启恢复均通过；UI 巡检 255 项无失败，console error 0 | [验收卡](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/ACCEPTANCE.md>)、[regression.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/regression.json>)、[check-full](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/check-full.txt>)、[ui-audit](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/ui-audit.txt>)、[ui-matrix](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/ui-matrix.txt>) | `docs/evidence/kb2/P4/T4-3/`（42 个文件；截图与 8 套模板生成物在 `shots/`、`artifacts/`） |
| T4-4 质量抽查与指标 | PASS：5 个真实任务、3 份原始材料；路由 5/5、A8 5/5、docx 5/5；平均确认→成稿 87.23 秒；A8 正确拦截未通过的技术规范重跑 | [验收卡](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-4/ACCEPTANCE.md>)、[quality.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-4/quality.json>)、[quality.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-4/quality.md>)、[check-full](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-4/check-full.txt>)、`runs/` | `docs/evidence/kb2/P4/T4-4/`（112 个文件，4 个失败尝试目录） |
| T4-5 证据归档与阶段闭环 | 本归档与[阶段门](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/STAGE-GATE.md>) | [完整性审计](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/evidence-audit.txt>)、[收口全量检查](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/check-full.txt>)、[生产只读快照](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/production/state.txt>) | `docs/evidence/kb2/P4/T4-5/` |

说明：T4-1～T4-4 的 `OPENING-CARD.md`、`ACCEPTANCE.md`、`commands.txt` 均在各自目录；验收卡中引用的原始材料、SSE/历史、`case.json`、汇总 JSON、测试输出、截图、模板生成物与生产快照均可在目录内定位。T4-1 的 `exports/`、`shots/` 与 T4-2 的 `materials/` 保留原始导出和材料。

## 2. 失败尝试与结论

每条保留尝试均不作成功交付样本，只用于说明失败点、根因或环境原因；最终结论以对应验收卡为准。

| 任务/目录 | 失败点 | 结论 |
|---|---|---|
| T4-1 `runs/attempt-role-missing/`、`runs/attempt-a3-blocked/` | 真实目录中领域包角色/工具声明缺失，A3 被误拦 | S-491 已修；最终三例均识别 `roles`、`A3` 正常检索；失败日志保留，不计入交付。 |
| T4-1 `runs/attempt-plugin-port/` | 隔离 dev 启动时插件调试端口与生产 5401 争用 | 仅 dev 运行配置改用 5402（既有无需新增产品服务）；不属产品缺陷，最终 T4-1 正常运行。 |
| T4-1 `runs/attempt-model-error/`、`runs/attempt-a6-model-error/`、`runs/attempt-requester-docx/` | 模型服务 `RequesterError` / `Internal server error`；技术规范首试使用完整 28.7k 字 docx 未成 | 冷却后重试；技术规范改用逐字节选 4.6k 字完成；未将模型服务波动推断为产品逻辑缺陷；失败尝试保留。 |
| T4-2 `runs/attempt-review-pack-error/` | 审校打包报 `Invalid fields: task` | S-496 已修；失败归档，最终审校 `review_md` 正常。 |
| T4-2 `runs/attempt-a8-prompt-error/` | 审校 A8 误用写作终审口径 | S-497（及任务专用 A8 口径）已修；最终审校 7 项 0 fail。 |
| T4-2 `runs/attempt-polish-a7-structure/` | 润色 A7 重构结构、补引用、改标题 | S-499 已修；最终润色 11 处全部为语言层。 |
| T4-2 `runs/attempt-polish-structure-gate/` | 结构门禁把正文行当标题，误拦语言层润色 | S-502 已修；最终结构项 pass；真实增删/改标题仍会拦截。 |
| T4-2 `runs/attempt-polish-summary-source/` | 失败审校把 76 字交付摘要写回 `last_body`，切换润色后拿摘要当原稿 | S-501 已修；最终润色原稿为 5,730 字修订稿。 |
| T4-4 `runs/attempt-revise-unchanged-notes/` | 修改对照混入 5 条“未改/未补”说明 | 第一轮不交付；S-503 对照过滤/提示修复后复跑；最终修订对照只列 2 条真实改动。 |
| T4-4 `runs/attempt-revise-netdiff-missing/` | 第二轮对照漏掉 A4 已落地的两项真实修改 | 不交付；改为原稿到成稿净差异后第三轮通过；最终修订样本 A8 通过。 |
| T4-4 `runs/attempt-tech-spec-a4-process-leak/` | 技术规范新重跑，A4 把“原件/本轮取证”等内部过程写进正文 | A8/交付门禁拦截；未冒充交付；T4-4 规范抽查改用 T4-1 已交付规范样本。 |
| T4-4 `runs/attempt-tech-spec-a8-open-loop/` | 技术规范新重跑遗留 1 条未闭环高风险 | A8 正确拒绝；未并入成功样本；后续 P5 扩包/质量提升再处理。 |

补充：T4-3 未调用新模型、未产生新会话，因此没有新失败尝试；复用 T4-2 真实会话时无 console error。

## 3. P1–P3 遗留 ISSUES 核对

| 范围 | 条目 | 当前状态 | 对 P4 的结论 |
|---|---|---|---|
| P1 | S-474 版本记录停在 1.6.5 | 已修（T1-10 前置，2026-12-24） | 不阻断。 |
| P1 | S-481 元数据归一、S-482 打包清单 | 已修（T1-2/T1-3） | 不阻断。 |
| P1 | S-483 git 私有 `refs/kb-update/tag` 坏对象导致 auto-gc 失败 | 未修（按铁律不擅改 `.git`，仅登记） | 不属 P4 代码路径，不阻断 P4；自动快照/提交仍正常。 |
| P1 | 生产 `kbx_skill_install.license` 14 条空值 | 未原地回填；读取层给出有效许可，新装链路写库 | 计划内保留，不阻断 P4。 |
| P1 | 候选搜索复用必应 RSS，可能返回非直链网页 | 已知限制；只对直链给安装入口、不自动装 | 不编造，不阻断 P4；P5 按名字找候选时继续受此限制。 |
| P2 | S-484～S-489（领域名、任务候选、组合、浮层、旧版正文、写后切换） | 全部已修（P2 各任务） | 不阻断。 |
| P3 | 多技能注入/预算/任务子集/插件授权/审校清单/缺能力提示 | 全部验收（T3-1～T3-6）；见 [P3 阶段门](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/STAGE-GATE.md>) | 不阻断。 |
| UX（转 P4 的质量观察） | S-475 通用 A7“不得删待确认”与终审口径 | promo 路径已闭环；通用规则未改，按铁律留待后续确认 | 不属 P4 范围，不阻断 P4；对外介绍路径已真实通过。 |
| P4 | S-490～S-504（15 项） | 全部已修；S-493 在 T4-1 论文/技术规范真实交付中复验 | 全部闭环；失败尝试均已留档。 |

既有测试会话 `f1bb43e9…`、`ed26f76c…`（P2/P3 的真实测试数据）不是 P4 验收样本，也不属新缺陷；本阶段未清理生产数据，未将其并入交付。生产 2.0 切换仍按 T6-3 等确认。

## 4. 归档完整性

`archive_audit.py` 只读检查 T4-1～T4-4 的验收卡、命令、关键 JSON/测试/截图/模板生成物、失败尝试目录与汇总一致性，并检查 T4-5 本卡、归档、收口检查、生产只读快照和 P4 阶段门；不调用模型、不写产品库。本次 **122/122 项通过**，最后输出以 `evidence-audit.txt` 的 `RESULT: PASS` 为准，明细另存 `evidence-audit.json`。

复跑：

```bash
cd /vol2/@appdata/trim.knowledgehub/rag-stack
python3 docs/evidence/kb2/P4/T4-5/archive_audit.py
cd kb-next && ./scripts/check.sh > ../docs/evidence/kb2/P4/T4-5/check-full.txt 2>&1
```

T4-5 只做归档与只读核对；未部署 2.0、未重启生产、未改生产数据，未新增服务/端口/角色/表。
