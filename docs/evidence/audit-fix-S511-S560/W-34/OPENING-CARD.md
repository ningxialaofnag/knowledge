# W-34 / S-544 开工卡

- 分支 `sync-055`，开工 HEAD `ed4d1149`（W-33 / S-542），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-34 / S-544：`excludes` 经元数据归一 → meta_json 索引 → 技能目录 record → 路由 `_build_candidates` → 组合冲突生效，互斥技能不能同选；无 excludes 资产回归不变。
- 拟改：`skill_metadata.py` `_META_STANDARD_FIELDS` 与 normalize 返回加 excludes；`skills.py` `_route_meta_from_spec` 与 `_skill_record` 映射 excludes；新增 metadata 归一/索引与真实 normalized record→route 组合回归。
- 明确不做：不改路由冲突算法（已能读 excludes）、不改包格式/安装流程/已有 builtin 无 excludes 数据、不改 UI/数据库 schema；不新增依赖/配置/服务。
- 验收：先红后绿；metadata/route 定向回归；ruff；全量 `kb-next/scripts/check.sh`。
