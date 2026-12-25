# W-28 / S-537 开工卡

- 分支 `sync-055`，开工 HEAD `35d60013`（W-27 / S-535），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-28 / S-537：写后换包确认（rewrite/keep）清 prep 的 case/outputs 时，同步在同一 per-conversation meta 更新中重置 `writing_pipeline`，使其回到 awaiting_confirm、清空 case_id/outputs；历史页不再将旧版本文件兜底成当前下载。
- 拟改：`langbot/pkg/product/writing_prep.py` decide_switch；`langbot/pkg/product/webchat.py` history（仅终态 pipeline 允许旧文件兜底）；新增换包 pipeline 重置与历史不回填两项回归。
- 明确不做：不改历史版本归档数据结构（旧 outputs 仍在 `versions`）；不改写后换包确认流程/route/冻结语义；不改 `_legacy_outputs` 源数据/清理文件；不改 W-07/29+、不新增依赖/配置/服务。
- 验收：先红后绿；定向测试；写作核心契约回归；ruff；全量 `kb-next/scripts/check.sh`。
