---
name: writing-task
display_name: 写作
description: 用于新写一篇/一份内容：按 A1–A8 全链路做需求访谈、方案、取证、起草、审校、修订与终审，并在门禁通过后交付。用户要从零起草新稿时使用；触发词：写一篇、写一份、起草、新写、从头写。
kind: task
summary: 从需求访谈走到终审交付的完整写作任务
triggers:
- 写一篇
- 写一份
- 起草
- 新写
- 从头写
task: write
domain: 写作,任务
roles:
- A1
- A2
- A3
- A4
- A5
- A6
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
deliverable: docx
version: 1.0.0
source: builtin
license: MIT
tests: tests
---

# 写作任务

## 用途

从零完成新稿：需求访谈 → 方案 → 取证 → 起草 → 审校 → 修订 → 终审 → 交付。适用于用户要求“写一篇/写一份/起草/新写”的场景，配合 1 个文体包和 0–1 个领域包使用。

## 角色子集

A1 需求访谈官 → A2 方案架构师 → A3 证据资料官 → A4 主笔 → A5 结构审 → A6 事实审 → A7 修订润色 → A8 终审。

- A1 输出 `need_brief`（目标、读者、文种、范围、证据、交付），用户确认前不写正文。
- A2 出提纲/方案；A3 列证据与待核实项，缺证据不得编造。
- A4 按文体包规范起草；A5/A6 盲审，最多两轮；A7 按意见修订；A8 签终审。
- 领域包只补充专业要点与检查清单，不新增角色、不替代主流程。

## 门禁

1. A1 未完成或需求单未确认，不得进入 A2/A4；用户可用“先按默认”授权，但需在需求单记录。
2. 数字、引文、法规条款必须有出处；查不到标“待核实”，不得造数据或假引用。
3. A5/A6 问题未关闭不得交付；两轮仍未过，停在审校阶段并列出未通过项。
4. A8 签字对象是最终稿：前序问题已关闭、事实有依据、格式按文体包与知识中枢规则、交付物齐全。
5. 缺工具/插件时明确报缺，给出安装/启用入口，不静默跳过。

## 输出

- 最终稿（`deliverable`，默认 `docx`）、提纲/方案、证据与待核实清单、两轮审校记录、A8 终审记录。
- 交付前保留原稿、修改稿与改动说明，便于用户复核。

## 禁止与失败处理

- 不越过 A8 直接交付；不伪造证据；不替用户改需求单中的硬约束。
- 模型/工具失败：最多重试一次并记录；仍失败则停在当前角色、说明原因与已保存的中间产物。
- 技能包缺失或未绑定：按 P2 的 `unbound` 规则提示启用，不静默选替代包。

## 样例

见 `tests/samples.json`。
