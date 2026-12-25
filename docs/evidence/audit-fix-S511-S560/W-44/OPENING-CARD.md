# W-44 / S-554 开工卡

- 分支 `sync-055`，开工 HEAD `122a1468`（W-43 / S-553），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-44 / S-554：`kbx_audit_log` 增 workspace_uuid/instance_uuid 作用域列；`record_audit/_audit` 写入作用域；`list_audit` 强制按当前 SkillScope 过滤，workspace/instance B 读不到 A；ensure_schema 对存量表增列并按 detail JSON 无损回填旧记录归属，缺失作用域旧行保留为空且不被误读。
- 拟改：`langbot/pkg/product/skill_meta.py` DDL、ensure_schema 迁移、list_audit、_audit；新增 `test_skill_audit_scope.py` 测旧表迁移/回填、A/B 隔离与同 target 查询。不改其它表/业务授权、不改工具审计接口与 detail 内容、不改 W-45 等后续项。
- 明确不做：不改数据库其它 schema/旧 kbx_writing_state、不改 summary 统计或全局表清理；不启动服务、不新增依赖/迁移框架。
- 验收：先红后绿；skill_meta/install/auto_install 回归；ruff；全量 `kb-next/scripts/check.sh`。
