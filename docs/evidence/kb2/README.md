# 知识中枢 2.0（个人版）证据索引

> 计划：`docs/执行计划-知识中枢2.0-个人版.md`、`docs/任务级执行计划-知识中枢2.0-个人版.md`
> 规则：每个任务必须有 `OPENING-CARD.md`、`ACCEPTANCE.md`、命令输出/截图；阶段最后一项完成后有 `STAGE-GATE.md`。

## UX 写作体验改版（2026-12-24 15:43 用户纠偏，最高优先）

- [U1 写作体验基线与验收口径](UX/U1/ACCEPTANCE.md)（基线：确认前 4 轮、助手 5,766 字、确认后 160 秒、总结五节）
- [U2 访谈与确认减负](UX/U2/ACCEPTANCE.md)（默认 1/3；真实访谈 3 问、用户 2 条、确认卡 358 字、待确认；UI 62 例 FAIL:0）
- [U3 对外介绍文种与成稿版式](UX/U3/ACCEPTANCE.md)（promo 五节；真实改口切文种；1,234 字；无内部五节/占位；深蓝标题章节、1.7 行距；终审通过）
- [U4 简单写作快速通道](UX/U4/ACCEPTANCE.md)（promo 快速图 起草→独立终审；真实 75.25 秒；手机 5 角色；首跑上游名已修）
- [U5 体验改版验收与回归](UX/U5/ACCEPTANCE.md)（同一需求确认→成稿 69.4 秒；正式公文 A1–A8 真实回归；手机 320/390 真实操作；全站巡检 FAIL:0）

## P0 运行态校准与施工准备

- [T0-1 基线事实与回退点](P0/T0-1/README.md)
- [T0-2 1.6.6 对当前数据的兼容桥预检](P0/T0-2/README.md)
- [T0-3 运行态切回个人 1.6.6](P0/T0-3/README.md)
- [T0-4 个人版范围、测试隔离与验收基线](P0/T0-4/ACCEPTANCE.md)
- [P0 阶段门](P0/STAGE-GATE.md)

## P1 技能资产与自装通道

- [T1-1 通用技能包兼容规范](P1/T1-1/ACCEPTANCE.md)（规范：`docs/规范-通用技能包兼容规范.md`）
- [T1-2 存量技能元数据补全](P1/T1-2/ACCEPTANCE.md)（旧嵌套归一；22 条索引重建 0 差异；13 个种子补齐；`/api/skills` kind/摘要/旧 id 修复）
- [T1-3 核心任务包与样板领域包](P1/T1-3/ACCEPTANCE.md)
- [T1-4 技能目录体检脚本](P1/T1-4/ACCEPTANCE.md)
- [T1-5 技能扩展数据与审计读写](P1/T1-5/ACCEPTANCE.md)
- [T1-6 URL 安装通道、入口分流与安全校验](P1/T1-6/ACCEPTANCE.md)
- [T1-7 自动安装、脚本/插件分支与改造器](P1/T1-7/ACCEPTANCE.md)
- [T1-8 中文命名、改名与别名](P1/T1-8/ACCEPTANCE.md)
- [T1-9 技能管理接口与设置页](P1/T1-9/ACCEPTANCE.md)
- [T1-10 P1 兼容回归与阶段闭环](P1/STAGE-GATE.md)

## P2 需求理解与路由

- [T2-1 need_brief 固化](P2/T2-1/ACCEPTANCE.md)
- [T2-2 路由服务](P2/T2-2/ACCEPTANCE.md)
- [T2-3 组合规则与生效集合](P2/T2-3/ACCEPTANCE.md)
- [T2-4 确认卡与 route_plan 持久化](P2/T2-4/ACCEPTANCE.md)
- [T2-5 手动多选与接口兼容](P2/T2-5/ACCEPTANCE.md)
- [T2-6 切换规则与版本保留](P2/T2-6/ACCEPTANCE.md)
- [T2-7 路由回归样例与阶段闭环](P2/T2-7/ACCEPTANCE.md)
- [P2 阶段门](P2/STAGE-GATE.md)

## P3 执行层耦合

- [T3-1 多技能注入与运行快照](P3/T3-1/ACCEPTANCE.md)
- [T3-2 注入预算与安全边界](P3/T3-2/ACCEPTANCE.md)
- [T3-3 任务包角色子集与门禁分支](P3/T3-3/ACCEPTANCE.md)
- [T3-4 插件工具挂写作角色](P3/T3-4/ACCEPTANCE.md)
- [T3-5 审校清单与领域包接入](P3/T3-5/ACCEPTANCE.md)
- [T3-6 缺工具/缺插件提示与阶段闭环](P3/T3-6/ACCEPTANCE.md)
- [P3 阶段门](P3/STAGE-GATE.md)

## P4 最小闭环与整座中枢回归

- [T4-1 真实材料矩阵（写作）](P4/T4-1/ACCEPTANCE.md)
- [T4-2 修改/审校/润色实测](P4/T4-2/ACCEPTANCE.md)
- [T4-3 旧功能与整座中枢页面回归](P4/T4-3/ACCEPTANCE.md)
- [T4-4 质量抽查与指标](P4/T4-4/ACCEPTANCE.md)
- [T4-5 证据归档与阶段闭环](P4/T4-5/ARCHIVE.md)（证据审计 122/122 PASS；`check.sh` EXIT=0，1159+103 passed）
- [P4 阶段门](P4/STAGE-GATE.md)

## P5 生态发现与扩包

- [T5-1 按名字找候选全流程](P5/T5-1/ACCEPTANCE.md)（对话/设置检索；候选来源/许可/更新时间/简介；确认后安装；S-506 已修，S-505 登记；`check.sh` 1169+103 passed）
- [T5-2 外部包验收流程](P5/T5-2/ACCEPTANCE.md)（统一校验/样例/凭据/路径/大小；10/10 分支探针；S-505 已修；`check.sh` 1178+103 passed）
- [T5-3 补充核心文种与领域包](P5/T5-3/ACCEPTANCE.md)（新增小说/诗歌/电力能源/工程管理；8 个既有写作文种补样例；目录体检 0 错误；S-508 已修；`check.sh` 1183+103 passed）
- [T5-4 新包无代码接入与阶段闭环](P5/T5-4/ACCEPTANCE.md)（安装后同进程进入目录/路由/手动选择/注入/写作准备；真实 dev 安装未重启；确认卡两档 PASS；`check.sh` 1185+103 passed）
- [P5 阶段门](P5/STAGE-GATE.md)

## P6 整座个人知识中枢 2.0 收口

- [T6-1 整座中枢 2.0 全量验收](P6/T6-1/ACCEPTANCE.md)（生产/数据完整性、检索/图谱/文档四分区/WPS/分类/设置/渠道/技能插件、写作四类任务沿用 T4 真实样例；`check.sh` 1185+103 passed；2.0 巡检 100 项、历史巡检 136 项、matrix 119 项；S-507 已修）
- T6-2/T6-3/T6-4 待执行。
