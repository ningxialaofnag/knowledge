# W-32 / S-541 开工卡

- 分支 `sync-055`，开工 HEAD `3df2796c`（W-31 / S-540），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-32 / S-541：待人工确认疑点清单收齐终审 warning/中低风险项、全部核查差异行、未能自动修改项；无问题时清单不乱报；公文版式校验失败时不得标“正常定稿已交付”，明确不可交付并保持文件供核对。
- 拟改：`kb_core/writing/pack.py` `_pending_md` 新增 final_res（非 pass/warn/中低风险 items + warns）、全部 audit rows、skipped；`pack(...,final_res)` 记录 `delivery_blocked`；`writing.py` `_pack_pass` 传最终轮 final_res 与真实 skipped，版式失败 summary 改为“不可交付…”且 case.status=not_passed、delivery_blocked=True。
- 明确不做：不改终审门禁/复签算法、不改 W-31 回退键逻辑、不改 W-13 闭环判定；不改 UI/新增状态枚举/不改真实验收或重启服务。
- 验收：先红后绿；定向测试；写作核心契约回归；ruff；全量 `kb-next/scripts/check.sh`。
