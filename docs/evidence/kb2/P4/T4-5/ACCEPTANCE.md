# T4-5 验收卡

**PASS。** P4 证据归档已完成：T4-1～T4-4 的验收卡、命令、真实用例、汇总 JSON、截图/模板生成物与 15 个失败尝试目录齐全，每条失败均有结论；证据审计 **122/122** 项通过；P1–P3 遗留 ISSUES 已核对，无阻断 P4 项；[P4 阶段门](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/STAGE-GATE.md>) 通过。

## 验收项

| 验收项 | 结果 | 证据 |
|---|---|---|
| P4 证据目录完整 | PASS：T4-1～T4-4 均具备 `OPENING-CARD`、`ACCEPTANCE`、`commands`、真实用例与关键输出；T4-5 本卡、归档、审计、收口检查与生产只读快照齐全 | [ARCHIVE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/ARCHIVE.md>)、`archive_audit.py`、[evidence-audit.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/evidence-audit.txt>) |
| 失败有结论 | PASS：15 个失败尝试目录保留，逐条在归档第 2 节标明失败点与结论；未通过稿未计入成功样本，技术规范新重跑由 A8 正确拦截 | [ARCHIVE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/ARCHIVE.md>) 第 2 节 |
| P1–P3 遗留 ISSUES 核对 | PASS：S-483 等保留项已逐条列出、均不阻断 P4；P4 新登记 S-490～S-504 共 15 项全部已修，S-493 真实交付复验 | [ARCHIVE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/ARCHIVE.md>) 第 3 节、[ISSUES.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/ISSUES.md>) |
| 阶段级回归 | PASS：T4-5 `check.sh` EXIT=0，product/native **1159 passed**、kb_core/legacy **103 passed** | [check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/check-full.txt>) |
| 生产边界 | PASS：四服务 active；`kb-next` MainPID 863785、启动 2026-12-24 21:35:07、版本 1.6.6、`/healthz` ok；dev 18765 无监听；未部署 2.0、未重启、未改数据 | [production/state.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-5/production/state.txt>) |
| 阶段门 | PASS：P4 阶段门已写，条件逐项通过后才能进入 P5 | [P4/STAGE-GATE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/STAGE-GATE.md>) |

## 残余

S-483、P1 许可存量空值、候选搜索必应 RSS 限制、UX 的 S-475 通用口径不阻断 P4，已在归档第 3 节与阶段门保留记录；P5/T5-1 按名字找候选全流程是下一项。
