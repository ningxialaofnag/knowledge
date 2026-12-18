# 文档中心

**先装起来、再用起来**看前三行；想了解它怎么做的、怎么维护，往下找。这里列的都是仓库里真实存在的文件，点开就是原文。

| 你最想干什么 | 看这一份 |
|---|---|
| 下载最新版 / 回退旧版 | [下载与安装](下载.md) —— 最新版自动置顶，历史版本保留 |
| 在飞牛 NAS 上装 | [安装-飞牛NAS.md](安装-飞牛NAS.md) |
| 在 Mac 上装 | [安装-macOS.md](安装-macOS.md) |
| 学会用它 | [用户手册](用户手册.md)（也有 [PDF 版](知识中枢-用户手册.pdf)） |
| 遇到问题 | [常见问题](faq.md) |

## 它现在是什么样

- **仓库首页**：[README](../README.md) —— 一页说清它解决什么问题、做到什么程度、走什么技术路线，带 10 张真实界面截图。
- **界面截图**：[docs/screenshots/](screenshots/)（0.0.100–0.0.104 本机演示库 5 篇测试文档现跑，0.0.102 重截 Wiki 总览，0.0.104 重截系统设置与知识图谱，含知识星图总览 / 图谱 / 文档视图，不是效果图）与 [docs/mac/](mac/)（安装器实拍）。
- **更新日志**：[CHANGELOG.md](../CHANGELOG.md) —— 每个公开版本改了什么。
- **当前状态与下一步**：[HANDOFF.md](HANDOFF.md) —— 最后更新时间、已验收的证据、还没解决的问题。
- **问题台账**：[ISSUES.md](ISSUES.md)。

## 开始用

| 文档 | 里面有什么 |
|---|---|
| [下载与安装](下载.md) | 飞牛 fnOS / macOS / Linux / Windows 的包与安装方式；下载表由脚本从发行版自动生成，不会过期 |
| [安装-飞牛NAS.md](安装-飞牛NAS.md) | 应用中心装 fpk、首次配置、备份与回退 |
| [安装-macOS.md](安装-macOS.md) | DMG 安装器六项清单、Gatekeeper 放行、首次配置 |
| [用户手册](用户手册.md) · [PDF](知识中枢-用户手册.pdf) | 每个页面怎么用：概览、检索、文档管理、Wiki、知识图谱、智能写作、系统设置 |
| [faq.md](faq.md) | 模型 Key、数据在哪、端口、换机、升级与回退等常见问题 |
| [说明书-知识中枢.md](说明书-知识中枢.md) | 产品说明书（另有 [docx](说明书-知识中枢.docx)） |
| [deploy/README.md](../deploy/README.md) | Linux / Docker / 源码部署、配额、诊断、systemd |

## 它是怎么做的

| 文档 | 回答什么问题 |
|---|---|
| [知识中枢技术架构说明文档.md](知识中枢技术架构说明文档.md) · [docx](知识中枢技术架构说明文档.docx) | 分层架构、入库流水线、RAG + LLM Wiki、MCP / REST 接口 |
| [知识中枢系统方案.md](知识中枢系统方案.md) · [PDF](知识中枢系统方案.pdf) · [docx](知识中枢系统方案.docx) | 完整方案：要解决的问题、功能边界、演进路线 |
| [设计文档-知识中枢.md](设计文档-知识中枢.md) · [docx](设计文档-知识中枢.docx) | 设计决策与数据模型 |
| [设计文档-界面改版.md](设计文档-界面改版.md)（V1.0 定稿） · [docx](设计文档-界面改版.docx) | 界面改版的**总纲 + UI**：产品定位、信息架构、视觉语言、逐页蓝图；执行计划见 [PLAN-界面改版.md](PLAN-界面改版.md) |
| [architecture.png](architecture.png) | 架构图 |
| [INTEGRATION.md](INTEGRATION.md) · [WORKBUDDY.md](WORKBUDDY.md) | 与外部工具的集成；WorkBuddy / 巴比等来源的接入 |
| [渠道接入-企业微信.md](渠道接入-企业微信.md) · [渠道接入-飞书.md](渠道接入-飞书.md) | 企业微信、飞书渠道的接入 |
| [WRITING_V2_CONTRACT.md](WRITING_V2_CONTRACT.md) · [WRITING_V2_REPORT.md](WRITING_V2_REPORT.md) | 智能写作 V2 的契约与验收报告 |
| [迁移方案_评审与修订_v5.md](迁移方案_评审与修订_v5.md) | 数据迁移方案与评审结论 |
| [UI-RESPONSIVE.md](UI-RESPONSIVE.md) | 响应式与移动端适配约定 |
| [docs/mock/nexus.html](mock/nexus.html) | 知识图谱（星云 / 层级 / 关系）的前端原型页面 |

## 维护与流程

| 文档 | 用来干什么 |
|---|---|
| [HANDOFF.md](HANDOFF.md) | 交接单：当前状态、改了什么、验证证据、下一步 |
| [ISSUES.md](ISSUES.md) | 问题台账（提交信息里的 `Issue: ISSUES#S-xxx` 反查） |
| [NAS-更新巡检.md](NAS-更新巡检.md) | NAS 上的 DSH 更新后，怎么定时检查、同步、发版、推两个镜像 |
| [AUDIT-2026-12-15.md](AUDIT-2026-12-15.md) | 2026-12-15 NAS 全面审计（B1–B12）的报告与逐批结果 |
| [GIT-版本管理规范.md](GIT-版本管理规范.md) | 提交信息四行格式、分支、发布、回滚细则 |
| [开源-发布清单.md](开源-发布清单.md) · [开源-Gitee仓库.md](开源-Gitee仓库.md) | 开源前检查清单、仓库与镜像说明 |
| [../scripts/](../scripts/) | 版本、发版、下载页生成、镜像推送脚本 |
| [../deploy/](../deploy/) | 部署脚本与 fpk 打包 |

## 图册

| 目录 | 内容 |
|---|---|
| [screenshots/](screenshots/) | 知识概览、快速跳转、语义检索、文档管理、Wiki、知识星图（总览 / 图谱 / 文档）、智能写作、系统设置，以及 Mac 安装器 4 张 |
| [mac/](mac/) | Mac 安装器与窗口实拍 |

## 历史归档（保留记录，不代表现状）

| 文件 | 时间 |
|---|---|
| [接手说明-2026-12-06.md](接手说明-2026-12-06.md) | 项目早期接手记录 |
| [交接-审计智能体-2026-12-08晚.md](交接-审计智能体-2026-12-08晚.md) | 审计交接 |
| [交付-同事机-20261212-0.0.46.md](交付-同事机-20261212-0.0.46.md) | 同事机交付记录 |
| [ROUND1.md](ROUND1.md) | 第一轮审计 |
| [PLAN-kb-agent.md](PLAN-kb-agent.md) · [PLAN-分类设置.md](PLAN-分类设置.md) · [分类P1-星系清单.md](分类P1-星系清单.md) | 早期计划稿 |
| [GRAPH-视觉参考-XUNZI.md](GRAPH-视觉参考-XUNZI.md) | 图谱视觉参考 |
| [STANDALONE.md](STANDALONE.md) · [WECHAT-SWITCH.md](WECHAT-SWITCH.md) · [IM-VERIFY.md](IM-VERIFY.md) · [联调清单.md](联调清单.md) · [migration-review-v5.md](migration-review-v5.md) | 过程记录 |
| [会话存档/](会话存档/) | 2026-12-06 会话原文与原始日志 |

## 文档的规矩

- **代码与发行版是事实来源**：文档里写的版本、数字、行为，与代码或发行版冲突时以代码 / 发行版为准，并立刻回来改文档。
- **数字要有出处**：不写「大概」「差不多」；容量、数量、耗时写实测值或生成它的脚本。
- **下载表不手写**：由 `scripts/kb_download_page.py` 从 Gitee / GitHub 发行版生成；手写说明放在 `AUTO` 标记之外。
- **收工必更新**：每次交付更新 [HANDOFF.md](HANDOFF.md)；用户可见的改动写进 [CHANGELOG.md](../CHANGELOG.md)。
