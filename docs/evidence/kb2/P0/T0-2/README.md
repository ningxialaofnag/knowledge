# T0-2 1.6.6 对当前数据的兼容桥预检

- 时间：2026-12-24
- 目标：让个人 1.6.6 代码在当前数据上安全启动；不降级数据库、不删除数据。

## 实际发现与处理

1. 当前数据 `alembic_version=0080_merge_product_branch`；1.6.6 个人分支头为 `0075_product_settings`。
   - 处理：`0080_merge_product_branch` 空合并迁移，down_revision 为 `0075_product_settings`；提交 `0ae297c`。
   - 结果：1.6.6 识别现有 0080；全新数据根也会迁移到 0080。
2. 真实启动 1.6.6 时产品 Web 初始化报 `no such column: workflows.is_enabled`。
   - 原因：已转交的预览路线执行过上游迁移 `0074_drop_workflow_is_enabled`，当前库无该列；1.6.6 的 workflow ORM 仍在查询。
   - 处理：`0081_restore_workflow_is_enabled`，仅在列缺失时补回 `Boolean is_enabled`（默认 true）；不改其他数据；提交 `d383e4b`。

## 验证

- 使用切换前备份库副本（0080）运行当前 1.6.6 迁移：`before=0080_merge_product_branch` → `after=0081_restore_workflow_is_enabled`。
- `workflows` 仍为 2 行，`is_enabled=True`；`kbx_skill_meta` 仍为 22 行。
- 当前生产库已随 1.6.6 启动升级到 `0081_restore_workflow_is_enabled`；见 T0-3 证据。
- 结果文件：`migration-test.txt`。

> 没有删除任何表、字段数据或技能；只按 1.6.6 模型补回被旧预览路线删掉、但当前个人版仍需的字段。
