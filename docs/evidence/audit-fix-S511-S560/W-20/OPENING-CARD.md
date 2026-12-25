# W-20 / S-521 开工卡

- 分支 `sync-055`，开工 HEAD `d2f00cff`（W-19 / S-520），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-20 / S-521：模型自检严重度按契约校验/归一，不再一律记“中”；强制遗漏接入高风险终审阻断/人工闸；未知严重度 fail-closed；合法中/低项不误杀。
- 拟改：`kb_core/writing/audit.py`（AUDIT_SYS 增加严重度/类型契约、`_normalize_model_severity`、`_is_forced_omission`、`_model_row`、`_llm_rows` 用归一结果）；`langbot/pkg/product/writing.py` 的 `_model_audit_rows` 复用统一 `_model_row`；新增核心/产品定向回归。
- 明确不做：不改 W-13 闭环账本、W-21 章节完整性、W-26 JSON 严格解析（本步仍走既有 `_json_array`）、W-24 占比、W-18 依据、W-19 数字；不改门禁/角色链/提示词文件/依赖/配置。
- 验收：先红后绿；定向测试；写作核心契约回归；ruff；全量 `kb-next/scripts/check.sh`。
