# W-54 / S-561 开工卡

- 分支 `sync-055`，开工 HEAD `3a68c24c`（W-53 第 3 条后），工作区干净；版本 2.0.0。
- 铁律：只做当前项目方案/手册/计划及用户明确批准范围；范围外只登记；不动 NAS/生产/配置/版本/发布，不重启服务。
- 范围（按预置施工卡 W-54 / S-561 推荐口径，本机 0 行、其它部署未访问）：
  1. 新增显式维护入口（默认干跑，`--apply` 才写）：仅对修复前已落库的 `source_url` 类字段按 `sanitize_source_url` 同规则规范化——`kbx_skill_install.source_url`、`kbx_skill_version.source_url`、`kbx_audit_log.detail` 顶层 `source_url`、`skill_transforms/<id>/manifest.json` 顶层 `source_url`；
  2. 清洗前把原始值备份到同库表 `kbx_skill_url_cleanup_backup`，清洗后追加一条系统级 `kbx_audit_log`（`action=skill.source_url.cleanup`，含时间、规则、行数、备份位置、run_id）；不静默改写：原值可回滚；
  3. 幂等、可重跑、旧库缺表/缺列跳过、无审计表时拒绝改写；提供按 run_id 回滚；
  4. 只改上述 `source_url` 值，不动其它字段/表/服务/版本；不随启动自动执行。
- **不做**：不访问/不修改 NAS 或其它部署数据；不执行历史重写（S-566 B）；不推送、不打包、不重启/升级生产、不发布。本机已装数据只跑只读干跑（已盘点可疑行 0）。
- 验收：先红后绿；新增 `test_skill_url_cleanup.py` 覆盖干跑不改、清洗/审计/备份、幂等重跑 0、旧库兼容、回滚与冲突保护；ruff；全量 `check.sh`；本机已装库只读干跑输出归档。
