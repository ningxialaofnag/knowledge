# W-26 / S-532 开工卡

- 分支 `sync-055`，开工 HEAD `9caa0a59`（W-25 / S-531），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-26 / S-532：严格解析约定 JSON 根对象与严重度枚举，忽略正文回显 JSON；`critical/P0/严重` 不降 medium；未知/缺失严重度 fail-closed。
- 拟改：`langbot/pkg/product/writing.py`（`_parse_json_object` 优先最后 fenced JSON 根对象/最后顶层对象；`_severity` 归一 blocker/critical/P0/严重等并未知→blocker）；`kb_core/writing/audit.py`（`_json_array_checked` 同样忽略回显数组、优先 fenced/最后顶层数组）；新增核心数组/product JSON+严重度回归。
- 明确不做：不改 W-20 模型行严重度映射、不改 W-25 分块/失败报告、不改 W-21/24；不新增依赖/配置/服务；不改变合法旧格式（high/medium/low、高/中/低、blocker、fenced JSON）。
- 验收：先红后绿；定向测试；写作核心契约回归；ruff；全量 `kb-next/scripts/check.sh`。
