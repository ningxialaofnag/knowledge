# W-24 / S-530 开工卡

- 分支 `sync-055`，开工 HEAD `40b8cac8`（W-23 / S-529），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-24 / S-530：无依据句占比统一量纲（句数/句数），35% 阈值实际触发；终审确定性项使用 audit 真实 `ungrounded`，不再固定传 0。
- 拟改：`kb_core/writing/workflows.py`（新增 `_sentence_count`，`draft_gate` ratio 改为 `unsupported / 句数`，上限1，保留非阻断 warn）；`agents._det_items` 从 `audit.ungrounded` 读取真实值并兼容旧行统计；新增 `tests/kb_core/test_grounded_ratio.py`。
- 明确不做：不改 `mark_unsupported` 逐句规则（W-18）、不改模型严重度/强制遗漏（W-20）、不改章节检查（W-21）、不改数字/标准/时间窗；不改门禁阈值 35% 本身/工作流节点/依赖/配置。
- 验收：先红后绿；定向 + `test_writing_core.py`；写作核心契约回归；ruff；全量 `kb-next/scripts/check.sh`。
