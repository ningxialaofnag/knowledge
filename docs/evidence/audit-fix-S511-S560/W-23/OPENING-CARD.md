# W-23 / S-529 开工卡

- 分支 `sync-055`，开工 HEAD `eabb3570`（W-22 / S-525），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-23 / S-529：内部库/外部库/对话定向检索异常汇总为结构化 `retrieval_errors`，区分正常无命中与后端失败，日志可追溯，产品准备结果与素材清单可见并可处理。
- 拟改：`kb_core/writing/router.py`（`_internal`/`_external` 接收 errors 收集器、对话定向异常记录、所有 route 返回带 `retrieval_errors`/`retrieval_error`）；`pack.py` 素材索引清单与运行记录展示异常；`langbot/pkg/product/writing.py` prepare_case 保存/返回 `retrieval_errors`、`retrieval_error`、`has_retrieval_errors`，summary 标注“后端失败，不等同于无命中”；新增核心与产品回归。
- 明确不做：不改检索后端/查询算法/评分/时间窗；不把检索异常自动升级为全流程阻断（保留用户提供资料和其他可用素材）；不改 W-04 meta、W-24 占比等；不新增服务/依赖/配置。
- 验收：先红后绿；定向测试；写作核心契约回归；ruff；全量 `kb-next/scripts/check.sh`。
