# U4 验收卡

> **U5 追加更正（2026-12-24 17:30）**：快速通道终审失败后现增加一轮只按终审问题的修订再独立复核（S-479，`bb51afd`）；仍不过才出未通过包。通过路径仍只有 A1–A4+A8，A5/A6 以及未触发修订的 A7 仍 `skipped`。U4 当时“快速通道不设修订轮”的结论保留为历史，以 U5 为准。

- 任务：UX / U4 简单写作快速通道
- 验收时间：2026-12-24 16:57 CST
- 实现闭环：☑ promo 快速图　☑ 正式 A1–A8 隔离　☑ 起草→独立终审　☑ 跳过角色标记　☑ 手机 5 角色显示　☑ 上游产品名清洗　☑ 交付话术不冒充初审详审　☑ 测试/UI/真实复跑　☑ 提交并重启
- 验收闭环：☑ 逐项核对　☑ ACCEPTANCE.md　☑ HANDOFF 已更新　☑ 看板/Timeline 已更新

## 逐项结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| 短稿走精简角色链 | PASS | 真实会话 `79789c8b-bac4-402c-b6e9-3020e3066bb9`：`fast=true`，A5 结构审/A6 事实审/A7 修订均 `skipped`；A4 起草 45.8s、A8 独立终审 15.7s；终审 round 1 `pass/all_pass` |
| 确认→成稿 ≤90 秒 | PASS | 客户端确认到 `run_end` **75.25 秒**，服务端 `run_end.elapsed_ms=75,083`（U3 完整链路 154.2 秒；目标 90 秒） |
| 保留起草与独立终审 | PASS | A4 完成后 A8 独立判定；无 A5/A6/A7 仍按终审门禁决定交付；终审未通过走 `pack_fail`，不冒充成稿（快速通道不设修订轮） |
| 正式公文/报告仍走 A1–A8 | PASS（代码与单测） | `build_writing_graph()`、`builtin/workflows/writing.json` 未改；完整图骨架/两轮/门禁测试继续通过；`_doc_style(通知)=gongwen` 不变。真实正式公文成稿回归按计划由 U5 执行 |
| 快速图不可绕过门禁 | PASS | `validate_writing_fast_skeleton` 校验节点/边/两个角色/终审输入/最终门禁参数；单测篡改缺 selfcheck、关闭 ignore_reviews、塞回 A5 均被拒 |
| 手机/桌面流水线正确显示 | PASS | UI 72 例 `FAIL:0`；fast 态 5 档宽度、独立/嵌入均只显示 A1–A4+A8，标题“写作流水线 · 短稿快速通道”，摘要“全部完成 · 5/5”；320 宽无截断 |
| 手机端全站不回归 | PASS | `tools/ui/audit.py --profiles 390x844,320x568`：8 页×2 档共 16 项 `FAIL:0`，`mobile-audit.json`；手机写作主流程另见 `ui/fast-standalone-320/390.png`、`ui/fast-embed-390.png` |
| 客户稿无内部/上游名称 | PASS | 定稿 1,574 字，LangBot/朗布特/DSH/内部五节/待定/占位等全部 0；`layout-check.txt`；五节 Heading 1、标题 24pt、章节 15pt、正文 1.7 行距 |
| 交付话术与实际链一致 | PASS | 最终回复：“已通过起草与独立终审（短稿快速通道）并完成交付”，不再写“初审、详审、终审”；`_pack_summary` 按 fast 分支 |
| 首跑缺陷当场修复 | PASS | 首跑 `c70ef439…` 79.0 秒通过但 LangBot×5、话术冒充初审详审；保留 `real-run-1-brand-leak.json`、`failed-brand-leak-check.txt`；修复后复跑清零，登记 S-476 |
| 自动化测试 | PASS | 定向 77 passed；`check.sh` product/native **917 passed、2 failed**（仅 S-474 两项）；`kb_core+legacy` 102 passed；ruff 全过 |
| 生产部署 | PASS | 提交 `278a139` → `05b662a`；重启 exit 0；`/api/version` commit `05b662a`；kb-next/kb-next-gw/kb-app-legacy 三服务 active；未新增服务/端口/表 |

## 角色与耗时（最终真实复跑）

| 阶段 | 角色 | 结果 | elapsed_ms |
|---|---|---|---:|
| 写前 | A1 访谈/A2 方案/A3 证据 | completed（确认前） | 10,816 / 12,319 / 12,319 |
| 起草 | A4 | completed | 45,832 |
| 结构审 | A5 | **skipped** | — |
| 事实审 | A6 | **skipped** | — |
| 修订润色 | A7 | **skipped** | — |
| 终审 | A8 | completed | 15,702 |
| 自检/门禁/打包 | prepare/selfcheck/gate/pack/reply | completed | 158 / 12,412 / 229 / 391 / 9 |

确认后总耗时：**75.25 秒**（含 158ms 准备、12.4s 确定性自检与门禁、391ms 打包；桌面/手机同一后端链路）。

## 真实复跑与缺陷链

1. **首跑（缺陷留证）**：会话 `c70ef439…`，79.0 秒，`fast=true` 通过，但定稿 5 处 `LangBot`，最终回复仍称“初审/详审/终审”。已修并登记 S-476。
2. **复跑（最终验收）**：会话 `79789c8b…`，75.25 秒，定稿 1,574 字，五节正确，LangBot/朗布特 0，终审 round 1 通过；最终回复仅称“起草与独立终审（短稿快速通道）”。

## 已知但不属于 U4

- 真实正式公文 A1–A8 回归由 U5 执行；U4 只做完整图未改、骨架/门禁测试与代码级隔离。
- S-475 通用 A7 规则与终审“待确认”口径冲突仍在（U3 promo 路径已闭环），按铁律不越界改 A4–A8 通用提示词。
- 快速通道只对声明 `fast=true` 的 promo 文种生效；正式公文/报告/其他文种仍走完整 A1–A8。
- U5 还要按手机真实操作逐项验收整体体验；U4 只证明写作主流程 320/390 可用、无越界/无截断。

## 结论

U4 通过；UX 阶段门未过，U5（整体真实复跑、正式公文 A1–A8 回归、手机真实操作与阶段门）待完成，之后恢复 P1/T1-2。
