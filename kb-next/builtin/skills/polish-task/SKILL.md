---
name: polish-task
display_name: 润色
description: 用于润色已有稿件：只改语言表达与衔接，不改事实、数字、结构与结论，保留改动记录，由 A8 复签。用户要润色、调整措辞或打磨文字时使用；触发词：润色、措辞、语句通顺、文字打磨、语感。
kind: task
summary: 只改语言表达和衔接；不动事实、数字、结构、结论
triggers:
- 润色
- 措辞
- 语句通顺
- 文字打磨
- 语感
task: polish
domain: 写作,任务
roles:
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
deliverable: 润色稿+改动对照
version: 1.0.0
source: builtin
license: MIT
tests: tests
---

# 润色任务

## 用途

只改语言表达与衔接：去病句、理顺语序、统一术语、改善衔接与语气。不改事实、数字、结构、结论和引文内容。适用于“润色/措辞/语句通顺/文字打磨/语感”等请求。

## 角色子集

A7 修订润色 → A8 复签。必要时 A1 轻量确认，但不展开完整需求访谈。

## 门禁

1. 不改事实、数字、日期、单位、法规/标准号、引文与引用出处；发现错误只列“待确认”，不擅自纠正。
2. 不改章节结构、段落顺序与结论；如结构调整确有必要，另行提出，让用户选择走 `revise-task`。
3. 保留原稿与润色稿，输出逐句/逐段改动对照（原句 → 改后 → 理由）。
4. A8 复签：改动仅限语言层、数字/事实/结构/结论未变、对照完整。
5. 遇到歧义或多义词导致语义可能改变时，停下问清，不自行改义。

## 输出

- 润色稿（默认 `docx`）、原稿、改动对照、A8 复签记录。
- 若用户要求“只给建议不改稿”，输出建议清单并停下。

## 禁止与失败处理

- 不把润色扩成改写、重写或事实核查；不改变作者观点与结论强度。
- 文本中数字/术语识别失败：标出位置并说明未能确认，不做猜测性替换。

## 样例

见 `tests/samples.json`。
