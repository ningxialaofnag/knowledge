---
name: review-task
display_name: 审校
description: 用于审校已有稿件：只出《审校意见》，不自动改稿；A5 结构审、A6 事实审与 A8 终审签审校意见完整、问题有依据，用户确认后才可进入修订与复签。用户要审校、审阅、校对或复审时使用；触发词：审校、审阅、校对、复审。
kind: task
summary: 只出审校意见；A7 不自动改稿，确认后才修订复签
triggers:
- 审校
- 审阅
- 校对
- 复审
task: review
domain: 写作,任务
roles:
- A1
- A5
- A6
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
deliverable: 审校意见
version: 1.0.0
source: builtin
license: MIT
tests: tests
---

# 审校任务

## 用途

只对已有稿件出《审校意见》，不自动改稿。适用于“审校/审阅/校对/复审”等请求。交付物不是 Word 正文；需要修改时走“审校完成 → 用户确认是否修订 → A7 修订 → A8 复签”。

## 角色子集

A1（轻量澄清）→ A5 结构审 → A6 事实审 → A8 终审。

- A1 明确审校范围、文体/领域要求与不可改项；不从零重问需求。
- A5 查结构、逻辑、文体合规；A6 查事实、数字、引文、法规与前后矛盾。
- 领域包补充专业检查清单，不新增角色。
- A8 的签字对象是《审校意见》：问题清单完整、每条有依据、待核实项明确，而不是“正文可交付”。

## 门禁

1. A7 不得在审校任务中自动改稿；任何修改必须用户显式确认。
2. 每条问题必须有位置（章节/段落/引文）、问题描述、依据、严重度与建议；没有依据的只列为“待核实”，不得冒充结论。
3. 审校最多两轮；未关闭问题在意见中保留，不得隐藏或假通过。
4. 用户确认修订后，A7 修改，A8 按“问题是否关闭”复签；原稿与修改稿都保留。
5. 只有审校意见、没有可读原稿时，说明缺稿并停在 A1。

## 输出

- 《审校意见》（默认 `deliverable`）：问题清单（位置/问题/依据/严重度/建议）、待核实项、总体判断。
- 如任务含“复核”：逐条标注上一轮问题为“已关闭/未关闭/部分关闭”，并说明理由。

## 禁止与失败处理

- 不自动改稿、不伪造依据、不把未核实项写成事实。
- 原稿过长或格式不可读：说明可读范围并请用户确认是否分段处理。
- 领域包/工具缺失：明确报缺与影响，不静默降级为通用审校。

## 样例

见 `tests/samples.json`。
