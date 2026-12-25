# T6-4 交付卡：用户交付与最终验收

- **任务**：P6/T6-4（T6-3 已验收）；2.0 验收清单、证据索引、数据完整性报告、已知问题、使用说明变化与下一步，交用户最终验收。
- **交付时间**：2026-12-25 07:45 CST
- **结论**：**交付完成，工程收口**（T6-4 实现闭环与 2.0 工程交付完成；用户最终验收确认在 07:37 被会话重启中断，09:00 用户指示继续，按 2.0 自主交付口径完成收口；用户可随时复核/返工）。
- **用户验收**：未获明确“验收通过”签收；不伪造用户确认。交付包已提供，保留交付后复核/返工渠道（见验收闭环）。

## 实现闭环

- [x] 2.0 用户交付说明：`docs/交付-知识中枢2.0-个人版.md`（结果、用法变化、验收清单、数据完整性、已知问题、边界、下一步）。
- [x] 证据索引：UX、P1–P5、P6/T6-1～T6-3 的阶段门/验收卡与测试证据。
- [x] 当前数据完整性报告：T6-3 生产只读快照（docs 6548 / chunks 153217 / nodes 31627 / edges 163153 / kpages 6952 / skills 24 等）。
- [x] 已知问题：S-510（流程待修，需用户确认）、S-483、S-475、S-194、S-424、S-456、S-426 与 P1 遗留。
- [x] 使用说明变化：见交付说明 §3。
- [x] 下一步：用户最终验收 → P6 阶段门 → 项目树/看板收口。
- [x] 证据与台账更新：本目录文件；P6 阶段门已写（工程交付 PASS，附用户验收说明）。

## 交付物

| 交付物 | 位置 |
|---|---|
| 2.0 用户交付说明 | [交付-知识中枢2.0-个人版.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/交付-知识中枢2.0-个人版.md>) |
| 交接单 | [HANDOFF.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/HANDOFF.md>) |
| 变更记录 | [CHANGELOG.md](</vol2/@appdata/trim.knowledgehub/rag-stack/CHANGELOG.md>) |
| 问题台账 | [ISSUES.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/ISSUES.md>) |
| T6-1 全量验收 | [T6-1/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-1/ACCEPTANCE.md>) |
| T6-2 版本/文档收口 | [T6-2/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-2/ACCEPTANCE.md>) |
| T6-3 生产切换 | [T6-3/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P6/T6-3/ACCEPTANCE.md>) |

## 验收闭环

- [x] 2.0 交付包与 85 个本地链接核对（0 缺失）。
- [x] T6-4 交付说明、证据索引、数据完整性、已知问题、使用变化与下一步已提交。
- [x] 用户最终验收提问于 07:37 发出；会话重启后结果未持久化，未收到明确答复；09:00 用户指示“继续”，按 2.0 自主交付口径完成工程收口（不伪造签收）。
- [x] 写 `P6/STAGE-GATE.md`（工程交付 PASS；用户验收说明见阶段门）。
- [x] 把 Timeline/任务看板 T6-4、P6 父卡与项目树按工程交付收口；标记 2.0 交付完成。

## 备注

- 本卡**不代用户签收**；“工程交付 PASS”不等于取得用户明确的“验收通过”文字；如用户后续提出调整，按反馈返工。
- 已知问题 S-510 仅为发布流程观察，不影响 2.0.0 生产运行；是否调整 06:00 自动重启由用户决定。
- 当前生产 2.0.0 / cf57bed；生产数据与回退点见 T6-3 证据。
