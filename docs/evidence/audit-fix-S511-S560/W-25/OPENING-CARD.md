# W-25 / S-531 开工卡

- 分支 `sync-055`，开工 HEAD `183f4051`（W-24 / S-530），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-25 / S-531：模型强制自检分块覆盖全文（草稿与完整素材块），失败/坏 JSON 不再写 `model_checked=True`；记录尝试次数、覆盖区间/字数、错误，产品自检摘要可见。
- 拟改：`kb_core/writing/audit.py`（`_selfcheck_plan` 字符分块、`_llm_rows_report`、`_model_report_fields`、`_json_array_checked`、`audit` 返回 model_* 元数据；`_llm_rows` 兼容包装）；`langbot/pkg/product/writing.py`（`_model_audit_rows` 按计划逐块调用、report 回传，`selfcheck_case` 写入 audit/摘要/返回）；新增核心与产品回归。
- 明确不做：不改 W-20 严重度/强制遗漏契约、不改 W-26 JSON 根对象/回显严格解析（仅增加“是否合法 JSON 数组”判定）、不改 W-13/21/24；不新增服务/依赖/配置；模型失败不阻断确定性自检、仍由摘要/字段如实告警。
- 验收：先红后绿；定向测试；写作核心契约回归；ruff；全量 `kb-next/scripts/check.sh`。
