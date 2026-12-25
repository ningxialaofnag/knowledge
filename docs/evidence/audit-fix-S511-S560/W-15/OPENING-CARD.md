# W-15 / S-528 开工卡

- 分支 `sync-055`，开工 HEAD `694a6c94`（W-14 / S-516），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-15 / S-528：正确解析跨年显式 ISO 日期区间，反序区间拒绝而非静默压成一天。
- 拟改：`kb-next/src/kb_core/writing/timefocus.py`（`_RANGE_ISO` 捕获第二段显式年份；反序或非法日期返回 `None`）；新增 `kb-next/tests/kb_core/test_timefocus.py`。
- 明确不做：不改 W-16 时间窗严格性/补料标注，不改其他日期表达规则，不改检索/写手/提示词，不新增依赖或配置。
- 验收：先红后绿；定向测试 + `tests/kb_core/test_writing_core.py`；写作核心契约回归；ruff；全量 `kb-next/scripts/check.sh`。
