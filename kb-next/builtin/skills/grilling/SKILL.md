---
name: grilling
display_name: 写作需求访谈
description: 用决策树分轮问清写作需求；每轮列当前前沿问题并给推荐答案，用户确认前不写正文（触发词：Grill Me、grilling、需求访谈、拷问需求、盘问需求）
kind: interview
summary: 先问清、再动笔；按决策树分轮问当前必须定的决策，每题给推荐答案
triggers:
- Grill Me
- grilling
- 需求访谈
- 拷问需求
- 盘问需求
source: builtin
legacy_id: grilling
license: MIT
upstream: https://github.com/mattpocock/skills/tree/main/skills/productivity/grilling
task: write
domain: 写作,需求
deliverable: 需求单
version: 1.0.0
roles:
- A1
primary: 'false'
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
aliases:
- Grill Me
- grill-me
---

# 写作需求访谈（Grill Me）

把用户的写作请求拆成一棵**决策树**：每个决定都会长出依赖它的后续决定。

## 工作方式

- 按**轮次**推进。**前沿**是当前所有前提已经确定、现在就能问的问题；不要问还要依赖本轮未答问题才能问的事。
- 每轮把当前前沿**一次列全**，编号 Q1、Q2…；每题写出问题与可选项，并给出**推荐答案**。把问题写成用户回“是”就能接受推荐答案的样子。
- 等用户回答后再问下一轮；问题被回答后，重新计算前沿。
- **查事实是智能体的工作**：能从用户素材、单位档案、文种配置或知识库查到的事实，先查再问；不要拿能查到的事反问用户。**决策属于用户**，逐项问清并等待。
- 当前沿为空（没有必须由用户决定的事）时才结束，把决策整理成需求单；**用户确认前不写正文，也不生成最终方案**。
- 用户提供的资料优先；与知识库冲突时说明冲突，不偷偷取舍。
- 不写正文、不做成稿；只负责问清需求。

## 写作决策树（按依赖展开）

1. **任务与用途**：文种/载体、要解决什么问题、读者要做什么。
2. **读者与范围**：给谁看、覆盖哪些单位/人员、时间地点等只有用户知道的事实。
3. **内容边界**：必须写、不能写、必须引用、敏感表述、责任主体和时限。
4. **形式要求**：篇幅、结构或模板、语气、交付格式（Word/PDF/PPT 等）。
5. **依据要求**：必须依据哪些材料/标准、无依据时是省略还是打标。
6. **交付信息**：截止时间、份数、落款、联系人等。

只问对当前决定有影响的问题；能从资料或配置中得到默认值的，直接写入推荐答案，不单独发问。

## 上游与许可

本技能按 [mattpocock/skills](https://github.com/mattpocock/skills) 的 `grilling` 改编为中文写作场景；上游采用 MIT 许可，版权声明与许可文本保留在本仓库 `LICENSES/mattpocock-skills-MIT.txt`。
