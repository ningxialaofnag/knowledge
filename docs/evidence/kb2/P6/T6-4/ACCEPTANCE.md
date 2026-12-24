# T6-4 交付卡：用户交付与最终验收

- **任务**：P6/T6-4（T6-3 已验收）；2.0 验收清单、证据索引、数据完整性报告、已知问题、使用说明变化与下一步，交用户最终验收。
- **交付时间**：2026-12-25 07:45 CST
- **结论**：**交付包已就绪，等待用户最终验收**（T6-4 的实现闭环已完成；验收闭环待用户确认）。
- **用户验收**：待用户确认（见验收闭环）

## 实现闭环

- [x] 2.0 用户交付说明：`docs/交付-知识中枢2.0-个人版.md`（结果、用法变化、验收清单、数据完整性、已知问题、边界、下一步）。
- [x] 证据索引：UX、P1–P5、P6/T6-1～T6-3 的阶段门/验收卡与测试证据。
- [x] 当前数据完整性报告：T6-3 生产只读快照（docs 6548 / chunks 153217 / nodes 31627 / edges 163153 / kpages 6952 / skills 24 等）。
- [x] 已知问题：S-510（流程待修，需用户确认）、S-483、S-475、S-194、S-424、S-456、S-426 与 P1 遗留。
- [x] 使用说明变化：见交付说明 §3。
- [x] 下一步：用户最终验收 → P6 阶段门 → 项目树/看板收口。
- [x] 证据与台账更新：本目录文件；P6 阶段门待用户确认后写。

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

## 验收闭环（待补）

- [ ] 用户确认 2.0 最终验收（待用户回复）。
- [ ] 用户确认后写 `P6/STAGE-GATE.md`，确认 P6 PASS。
- [ ] 用户确认后把 Timeline/任务看板 T6-4、P6 父卡与项目树收口；标记 2.0 交付完成。

## 备注

- 本卡**不代用户签收**；用户确认前不把 T6-4 标为 done、不把 P6 阶段门写为 PASS。
- 已知问题 S-510 仅为发布流程观察，不影响 2.0.0 生产运行；是否调整 06:00 自动重启由用户决定。
- 当前生产 2.0.0 / cf57bed；生产数据与回退点见 T6-3 证据。
