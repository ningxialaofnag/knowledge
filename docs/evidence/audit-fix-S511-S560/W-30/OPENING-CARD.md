# W-30 / S-539 开工卡

- 分支 `sync-055`，开工 HEAD `88bd7794`（W-29 / S-538），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-30 / S-539：合规核查 XLSX 的不可信展示文本强制文本单元格，不把 `=HYPERLINK/`、`+/-/@` 等内容当公式；内容不丢；正常数值/显式信任公式路径不回归。
- 拟改：`kb_core/tools/xlsx_write.py`（`build_workbook(..., force_text=False)` 可选强制文本：`data_type='s'`、危险前缀 quotePrefix，头/单元格都覆盖；默认保持原公式能力）；`kb_core/writing/pack.py` 的 `_xlsx` 调用 `force_text=True`；新增核心与核查表打包回归。
- 明确不做：不改通用 xlsx_write 工具 schema/默认公式能力（调用方显式信任公式可继续）；不改 docx/xlsx 回退格式（W-31）、不改 CSV 回退方案；不改其他审计项、不新增依赖/配置/服务。
- 验收：先红后绿；定向测试；写作核心契约回归；ruff；全量 `kb-next/scripts/check.sh`。
