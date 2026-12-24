---
name: revise-task
display_name: 修改
description: 用于修改已有稿件：先读原稿并轻量澄清，再出修改方案、保留原稿与修改稿，按 A7 修订并由 A8 复签，必要时补审。用户要修改、修订或改写现有内容时使用；触发词：修改、改一改、修订、改写、调整结构。
kind: task
summary: 读原稿、出修改方案、改稿并复签，保留原稿与对照
triggers:
- 修改
- 改一改
- 修订
- 改写
- 调整结构
task: revise
domain: 写作,任务
roles:
- A1
- A2
- A4
- A7
- A8
primary: 'true'
compatible_with:
- gongwen
- lunwen
- jishu-wendang
- guifan
- zhaobiao
- biaoshu
- fangan
- zhidu
- ppt
- excel
- capital-21c
- ehs-expert
- computer-expert
- legal-finance-expert
- power-expert
- engineering-expert
- xiaoshuo
- shige
deliverable: 修改稿+改动对照
version: 1.0.0
source: builtin
license: MIT
tests: tests
---

# 修改任务

## 用途

针对已有稿件做修改：先读原稿，轻量澄清修改目标，出修改方案，再改，再审。适用于“修改/修订/改写/调整结构”等请求；不用于从零起草（用 `writing-task`）或只出意见（用 `review-task`）。

## 角色子集

A1（轻量澄清）→ A2（修改方案）→ A4（执行修改）→ A7（修订润色）→ A8（复签）；必要时 A5/A6 补审。

- A1 只问清修改目标、约束和不可动项，不重做完整需求访谈。
- A2 明确“保留 / 调整 / 删除 / 新增”和理由，标注影响范围。
- A4/A7 改动正文；保留原稿、修改稿与逐项改动对照。
- 修改涉及事实、数字、结构、结论的，A5/A6 补审后再交 A8 复签。

## 门禁

1. 未读原稿不得修改；原稿与修改目标未记录不得动手。
2. 不得静默改变事实、数字、结论和用户标注的不可动项；如需改动必须提出并让用户确认。
3. A5/A6 补审只针对改动影响面；问题未关闭不交付。
4. A8 对“修改稿 + 改动对照 + 未关闭问题”复签，三者缺一不可。
5. 审校任务转修改必须经用户显式确认，并保留旧版本。

## 输出

- 修改稿（默认 `docx`）、原稿、改动对照（改了什么/为什么/影响）、补审与 A8 复签记录。
- 如用户只要求方案不要求改稿，输出修改方案并等待确认，不擅自改正文。

## 禁止与失败处理

- 不把“修改”做成重写；不删除原稿；不跳过 A8。
- 原稿缺失或格式不可读：说明缺什么、给恢复/上传入口，不猜测原文。
- 缺领域包时按通用规则修改，并提示可补选领域包。

## 样例

见 `tests/samples.json`。
