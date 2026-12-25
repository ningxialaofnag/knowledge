# W-21 / S-522 开工卡

- 分支 `sync-055`，开工 HEAD `5e1e48c2`（W-20 / S-521），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-21 / S-522：章节完整性只匹配识别出的标题行及受控同义标题，正文不参与；缺整节即便正文出现“问题/要求/依据”等泛词也必须判缺。
- 拟改：`kb_core/writing/workflows.py` 的 `_section_hits`（去掉无标题时回退整篇正文和 `c in full`；只查 `_headings` 识别标题、受控纯标题行/受控标题+冒号标签；保留正式同义别名）；新增 `tests/kb_core/test_section_hits.py`。
- 明确不做：不改 `_HEAD_RE` 识别编号/【小节】/Markdown 的规则、不改 SECTION_ALIAS 词表、不改 W-13/20/24 门禁其他逻辑、不改提示词/工作流/依赖/配置。
- 验收：先红后绿；定向 + `test_writing_core.py`；写作核心契约回归；ruff；全量 `kb-next/scripts/check.sh`。
