# W-34 / S-544 证据说明：excludes 经归一/目录层保留并在路由组合生效

范围：仅 **W-34 / S-544**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`ed4d1149`（W-33 / S-542，`sync-055`），工作区干净。
- 根因：`normalize_skill_metadata` 未合并 `excludes` 返回值且 `_META_STANDARD_FIELDS` 不含它；`skills._route_meta_from_spec` 与 `_skill_record` 也不映射，导致真实 SKILL.md/目录记录的 excludes 被丢弃；路由 `_build_candidates`/冲突算法虽已支持，测试直接注入带 excludes candidate 掩盖了链路缺口。

## 修法

- `skill_metadata._META_STANDARD_FIELDS` 增加 `'excludes'`，`normalize_skill_metadata` 返回 `excludes: split_metadata_values(merged.get('excludes'))`（支持顶层/旧嵌套字段，逗号/顿号/分号列表归一，去重去空）。
- `_index_metadata` 自动把 excludes 写进 `kbx_skill_meta.meta_json`（列表 → 逗号字符串），存量索引重建不丢。
- `skills.ProductSkillService._route_meta_from_spec` 新增 `excludes` 传递内置 spec；`_skill_record` 新增 `'excludes': normalized['excludes']`，真实 catalog record（含 external/user 包）带出该字段；`_build_candidates` 原有 `_split(raw.get('excludes'))` 继续接到组合冲突判定。
- 未改 `writing_route` 冲突规则（已有 `excludes` 丢弃/需澄清行为），未改安装解析/包格式，未改无 excludes 的资产回归。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行新增 metadata 与 route 用例 → **2 failed, 2 passed**，exit 1；归一 record 无 excludes、route 经真实 normalized record 后组合未阻断（KeyError）为先红；既有 excludes 注入用例仍通过。
- `targeted-green.txt`：`tests/product/test_skill_metadata.py tests/product/test_writing_route_compose.py` → **21 passed**，exit 0。
- `skill-route-regression.txt`：`tests/product/test_skill_install.py tests/product/test_skill_auto_install.py tests/product/test_skill_metadata.py tests/product/test_writing_route*.py` → **100 passed, 10 warnings**，exit 0。
- `ruff.txt`：变更的 2 个源文件 + 2 个测试文件 → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1384 passed + 168 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1382+168，本项新增 2 个用例即 1384+168）。

## 行为边界

- SKILL.md frontmatter 顶层或嵌套的 excludes 经归一保留，meta_json 可重建；真实 catalog record 直接带 excludes；路由对显式互斥组合保持既有 unresolved/needs_clarification（两者都不组合），无 excludes 的资产行为不变（原测试通过）。
- 未改路由组合算法、未改 builtin 数据/安装重写格式、未增配置/依赖；未改 W-33 许可、W-35 断流等后续项。
- 计划外发现：无新增待修。

## 工作区核对

改动仅 `kb-next/src/langbot/pkg/product/skill_metadata.py`、`kb-next/src/langbot/pkg/product/skills.py`、`kb-next/tests/product/test_skill_metadata.py`、`kb-next/tests/product/test_writing_route_compose.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
