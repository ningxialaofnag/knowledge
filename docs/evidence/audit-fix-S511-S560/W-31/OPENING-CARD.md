# W-31 / S-540 开工卡

- 分支 `sync-055`，开工 HEAD `808477c7`（W-30 / S-539），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-31 / S-540：docx/xlsx 生成失败回退 md/csv 时，交付物使用真实格式键（不挂 docx/audit_xlsx），标签明确“Markdown/CSV 回退，Word/Excel 生成失败”，summary 醒目提示；正常 docx/xlsx 与修改/润色路径同样校验。
- 拟改：`kb_core/writing/pack.py` 动态输出键与 `fallback_warnings`；`langbot/pkg/product/writing.py` `_pack_pass`/`_pack_fail`/`_pack_task_changed` 动态注册真实回退键与 summary 提示、保存 warnings；`labels.py`/`writing_pipeline.py` 回退标签；新增核心 pack 和产品主/任务路径回归。
- 明确不做：不改 `_docx`/`_xlsx` 的回退生成策略与内容，不改正常 docx/xlsx 成功键；不改版本/格式/发布；其他审计项不顺手修。
- 验收：先红后绿；定向测试；写作核心契约回归；ruff；全量 `kb-next/scripts/check.sh`。
