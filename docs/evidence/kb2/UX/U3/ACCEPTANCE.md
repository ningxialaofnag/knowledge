# U3 验收卡

- 任务：UX / U3 对外介绍文种与成稿版式
- 验收时间：2026-12-24 16:32 CST
- 实现闭环：☑ 新增对外介绍文种　☑ 客户视角五节　☑ 访谈改口切文种　☑ 内部占位/待定清洗　☑ 专属 Word 版式　☑ 打包识别纯文本章节标题　☑ 测试　☑ 提交并重启
- 验收闭环：☑ 逐项核对　☑ ACCEPTANCE.md　☑ HANDOFF 已更新　☑ 看板/Timeline 已更新

## 逐项结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| 新增对外介绍/宣传介绍文种 | PASS | `builtin/writing_profiles/promo.json`：`doc=对外介绍`、`doc_style=promo`、`max_chars=1600`；`intent.GENRES`/`spec.SKELETON` 支持对外介绍/宣传介绍/产品介绍/企业介绍/单位介绍；profile 匹配 `产品介绍` 请求 |
| 客户视角五节 | PASS | 真实会话 `88e9d1db…`：`profile=promo`，计划与定稿均为「是什么、解决什么问题、能带来什么、怎么做到、怎么开始」 |
| 同一需求不误判总结 | PASS | 首轮按“总结”进入 summary；用户改口“给用户做个介绍”后，`_maybe_switch_to_intro` 切 promo，确认卡文种显示“对外介绍”；确认起写改用已确认需求单的新任务，避免旧请求“总结”继续影响起草；单测 `test_interview_direction_change_to_intro_switches_profile` 覆盖 |
| 不出现“工作概况/存在问题/下一年度打算” | PASS | 定稿 Word 实测 `layout-check.txt`：五词计数全 0；真实会话最终审核 round 1 `all_pass` |
| 不把内部待定/占位写给客户 | PASS | promo 增加 `must_avoid`，方案后处理清洗 `must_include`/`key_points` 的占位/待定项；真实会话 6892e9b0 的“联系人与署名单位留占位待补”“（具体部署方式待确认）”失败路径已留证并在后续会话 88e9… 中清零；layout-check 中“待确认/待定/待补/占位/还需要补齐/尚未具备/【”计数全 0 |
| 篇幅 1,200～1,600 字 | PASS | 定稿 Word 去空白字符 **1,234 字**（`layout-check.txt`） |
| 客户可读、终审通过 | PASS | 会话 `88e9d1db…` 确认后 status=completed，case `d00177328303454b8c907611a3460110` status=delivered，`finals['1'].all_pass=true`；正文按客户场景写问题、价值、路线与起步方式，无内部代号/进度话术 |
| Word 版式 | PASS | `layout-check.txt`：标题 24pt 微软雅黑加粗 #1F3A5F；五节标题 Heading 1、15pt 加粗 #1F3A5F；正文 11pt、首行缩进 0、行距 1.7；页边距上下 2.6cm、左右 2.8cm；标题与章节间留白 |
| 版式与 U1 基线对照 | PASS | U1 基线：1,437 字、0 个 Heading、正文 2 字缩进/1.5 行距、页边距上 2.54/左 3.18，含“工作概况/存在问题/下一年度打算”；本次：1,234 字、5 个 Heading、无缩进/1.7 行距、2.6/2.8 留白、无内部五节 |
| 纯文本章节标题进 Word | PASS | 首轮通过但标题仍是普通段落的会话 `81367c11…` 留证；`_parse_sections` 增加已确认章节名白名单后，最终会话五节全部成为 Heading 1 |
| 正式公文/报告不回归 | PASS（代码与单测层面） | 未改 gongwen/default 版式参数；`_doc_style({'genre':'通知'})=='gongwen'`、`方案=='default'` 测试通过；`test_writing_gongwen_pack.py` 通过。真实正式公文成稿回归按计划由 U5 执行，U3 不冒充完成 |
| 自动化测试 | PASS | 定向 43 passed；`check.sh` 中 product/native **912 passed、2 failed**（仅存量 S-474 `test_version_records` 两项）；`kb_core+legacy` **102 passed**；ruff 全过 |
| 生产部署 | PASS | 提交 `9a19f0e` → `42df94d` → `cf6968d`；重启 exit 0；`/api/version` commit `cf6968d`；kb-next/kb-next-gw/kb-app-legacy 三服务 active；未新增服务/端口/表 |
| 证据链 | PASS | `OPENING-CARD.md`、`ACCEPTANCE.md`、`test-results.txt`、`commands.txt`、`real-run/`（失败案与两次通过案、定稿 docx、case/state JSON、layout-check） |

## 真实复跑记录

| 顺序 | 会话 | 结果 | 说明 |
|---|---|---|---|
| 1（失败留证） | `bda4d9d2-a754-4ca6-894d-2ba4ce36e225` | 终审两轮未通过 | 已切 promo；方案把“联系人与署名单位留占位待补”写入 `must_include`，成稿含“（具体部署方式待确认）”；A7 规则与终审口径冲突，见 S-475 |
| 2（修后通过，标题未套样式） | `81367c11-6448-4cc3-b206-5c93b52b511d` | completed / delivered | 1,503 字、五节正确、无占位/待定；标题仍是普通段落，留作对照 |
| 3（最终验收） | `88e9d1db-a220-439b-898f-4334fe786cd6` | completed / delivered | 1,234 字；标题与五节均套样式；确认卡 332 字；确认→成稿 154.2 秒（U4 提速目标另验） |

## 已知但不属于 U3

- 确认→成稿本轮实测 **154.2 秒**，仍高于 U1 的 ≤90 秒目标；U4 建短稿快速通道，U5 复跑判定。
- **S-475** 已登记：通用修订规则第 5 条（不得删除已打标“待确认”）与终审“客户稿不得有待确认”方向冲突；U3 只在 promo 路径从源头禁止占位/待定，未越界改 A4–A8 通用规则。需用户确认后再统一，或纳入后续版本收口。
- 本机没有可用 dsh/LibreOffice 渲染器，未生成 PDF/截图；版式以 python-docx 对定稿 Word 的结构参数、字体、字号、颜色、缩进、行距、页边距和标题样式核对，定稿 docx 已随证据保存，可直接在 Word/WPS 打开复核。
- 页面结构未改，无新增 UI；U3 未跑 Playwright，U2 的 62 例写作页巡检结果保持有效。

## 结论

U3 通过；U4（简单写作快速通道，确认到成稿 ≤90 秒）与 U5（真实复跑、正式公文 A1–A8 回归、阶段门）尚未完成。完成后按计划恢复 P1/T1-2。
