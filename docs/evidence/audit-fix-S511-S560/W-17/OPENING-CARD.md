# W-17 / S-524 开工卡

- 分支 `sync-055`，开工 HEAD `e0179c8c`（W-16 / S-523），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-17 / S-524：标准号拆成基础号+年代号；正确年代不误报；缺年代/旧版本才提示；建议用素材的规范标准编号，不用 `impl_date`。
- 拟改：`kb-core/writing/audit.py`（`_check_superseded` 按基础号匹配并仅对缺年代提示；`_check_unverifiable_std` 保留 canonical 标准编号作为建议）；新增 `tests/kb_core/test_std_version_audit.py`。
- 明确不做：不改标准号抽取正则/标准平台校验工具，不改 W-16 时间窗、不改其他审校项、不改门禁阈值、不新增依赖/配置。
- 验收：先红后绿；定向 + `test_writing_core.py`；写作核心契约回归；ruff；全量 `kb-next/scripts/check.sh`。
