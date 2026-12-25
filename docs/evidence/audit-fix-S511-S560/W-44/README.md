# W-44 / S-554 证据说明：kbx_audit_log 按 workspace/instance 隔离并迁移旧记录

范围：仅 **W-44 / S-554**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未启动服务；未真实调用模型。

- 开工 HEAD：`122a1468`（W-43 / S-553，`sync-055`），工作区干净。
- 根因：`kbx_audit_log` DDL 无 workspace_uuid/instance_uuid 列；`_audit` 只把 scope 放进 detail JSON；`list_audit` 仅 `id>after_id` + target/action 过滤，不限定 scope，workspace B 可读到 A 的审计行（工具审计同样落在该表）。

## 修法

- DDL 新增 `workspace_uuid VARCHAR(36) NOT NULL DEFAULT ''`、`instance_uuid VARCHAR(255) NOT NULL DEFAULT ''`。
- `ensure_schema`：README 旧表可能已存在，新增迁移——`PRAGMA table_info(kbx_audit_log)` 检查列，缺列则 `ALTER TABLE ADD COLUMN`（幂等、不删表/不降级）；然后用 `json_valid(detail)`+`json_extract(detail,'$.workspace_uuid'/'$.instance_uuid')` 回填旧行归属，旧 detail 原样保留；无作用域/非法 JSON 的旧行保留空列，不被任何 scope 查询命中。
- `_audit` INSERT 同时写 workspace_uuid/instance_uuid（并保留 detail 中既有 scope 字段）；`list_audit` 查询条件改为 `workspace_uuid=? AND instance_uuid=? AND id>?` 再加 target/action/ORDER/LIMIT，跨空间不可见。
- 新增 `tests/product/test_skill_audit_scope.py`：手工建无列旧表+旧 detail scope 行 → ensure_schema 回填列且旧行被 A 读到；B 空；A/B 同 target 各自新写一条，A 读 `[old,A]`、B 只读 `[B]`，列归属各自正确。
- 未改其它技能表结构、summary 表统计、工具审计调用接口/detail 字段、W-43 导出；旧行缺失作用域不猜测归属。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行 `test_skill_audit_scope.py` → **1 failed**，exit 1；旧表无 workspace_uuid 列。
- `targeted-green.txt`：`test_skill_meta.py test_skill_audit_scope.py test_skill_install.py test_skill_auto_install.py` → **71 passed**，exit 0。
- `ruff.txt`：`ruff check src/langbot/pkg/product/skill_meta.py tests/product/test_skill_audit_scope.py` → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1392 passed + 173 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1391+173，本项新增 1 个用例即 1392+173）。

## 行为边界

- A(ws-A, inst-1) 读自己的审计完整（含迁移旧行+新写入）；B(ws-B, inst-1) 同 target 查询不见 A，仅见 B；表行 workspace_uuid/instance_uuid 与 scope 一致；旧 detail JSON 内容保留（含原 workspace/instance 标记）。
- 迁移幂等，二次 ensure_schema 不重复加列/不丢 detail；没有作用域的旧行不会出现在任何 workspace 的 list_audit（需要管理员查询原表历史，不在对外接口中混入）。
- 未改工具授权/拒绝/调用逻辑，未改数据库其它表或 summary 计数；计划外发现：无新增待修。

## 工作区核对

改动仅 `kb-next/src/langbot/pkg/product/skill_meta.py`、新增 `kb-next/tests/product/test_skill_audit_scope.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
