# W-22 / S-525 证据说明：真 v2 迁移同轮补齐 prepare 参数与 A5/A6 清单输入后过骨架校验

范围：仅 **W-22 / S-525**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`b053bf77`（W-21 / S-522，`sync-055`），工作区干净。
- 根因：`ensure_workflow` 的 `writing=v2` 分支只调用 `_migrate_v2_review_parallel_graph` 重接并发/清旧门禁，直接进入 `validate_writing_skeleton`；未同轮调用 `_ensure_prepare_skill_param` 与 `_ensure_review_checklist_inputs`。真实 v2 的 prepare 缺 `skill`/`prep`，A5/A6 四节点 input 缺清单引用，骨架校验报告这 5 个节点改动即 503。现有 v2 测试假夹具由当前新图删并发节点而来，已含新清单，所以漏测。

## 修法

- `ensure_workflow` 在版本迁移分支（v1/v2/v3）统一于 `validate_writing_skeleton` 之前补调：
  - `_ensure_prepare_skill_param(graph)`：给旧 prepare 补 `skill`/`prep` 默认参数，保留用户可编辑字段；
  - `_ensure_review_checklist_inputs(graph)`：把 A5/A6 四节点旧 input 从当前内置图回填，已有并发节点则同轮补其 `initial_input`/`detailed_input`；
  - 继续保留 `_strip_legacy_ignore_reviews` 与 `_ensure_review_closure_prompts`。
- 迁移仍保留自定义角色提示词/模型/超时；不改变 v4 版本标记、节点/边/门禁语义。
- 新增真 v2 测试夹具：从当前内置骨架移除 `review_parallel`/`review_parallel2` 并还原旧串行八条边；四节点 input 改为无清单引用的旧文本；prepare params 删除 skill/prep；gate_final/gate_final2 加回旧 ignore_reviews；验证 `ensure_workflow` 不抛 503、description 升 v4、四节点 input 和 prepare 参数补齐、并发节点/边存在、ignore_reviews 清除、v2 备份文件存在。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行真实 v2 迁移测试 → **1 failed**，exit 1；`ProductWritingError: 默认写作 Workflow 节点配置被改动…['prepare','review_detailed','review_detailed2','review_initial','review_initial2']`。
- `targeted-green.txt`：`tests/product/test_writing_v2_migration.py` → **1 passed**，exit 0。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **310 passed, 14 warnings**，exit 0。
- `ruff.txt`：`ruff check src/langbot/pkg/product/writing.py tests/product/test_writing_v2_migration.py` → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1349 passed + 150 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1348+150，本项新增 1 个产品用例即 1349+150）。

## 行为边界

- 只修升级路径；当前 v4 新实例、既有角色提示词/模型/工具/超时保留与并发迁移语义不变（旧回归通过）。
- 未改默认工作流 JSON/版本号/节点/边/门禁参数；未真实启动 LangBot 服务或模型；迁移由内存假 workflow_service 验证，未访问 NAS。
- 计划外发现：无。

## 工作区核对

改动仅 `kb-next/src/langbot/pkg/product/writing.py`、新增 `kb-next/tests/product/test_writing_v2_migration.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
