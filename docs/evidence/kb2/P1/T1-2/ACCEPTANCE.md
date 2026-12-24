# T1-2 验收卡

- 任务：P1 / T1-2 存量技能元数据补全
- 验收时间：2026-12-24 17:52 CST
- 实现闭环：☑ 22 条存量元数据审计　☑ 旧嵌套归一层　☑ 13 个种子补齐　☑ 索引重建核对　☑ 测试　☑ 已提交
- 验收闭环：☑ 逐项 PASS　☑ 部署复验　☑ HANDOFF 已更新　☑ 看板/Timeline 已更新

## 结论

**PASS。** 22 条存量技能均可按规范读出 `display_name/description/kind/domain/task/triggers/requires_tools/doctype/license` 等有效字段；id、显示名、触发词、别名、legacy_id 均未改；`kbx_skill_meta` 22 条可重建且与当前数据 0 差异；无漏、无重、无误删。旧嵌套 `metadata.kb.*` 兼容保留。T1-3 可以开始。

## 逐项结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| 22 条目标技能有可校验字段 | PASS：22/22 有必需字段；13 个种子补顶层 `task/domain/license/deliverable/version` 等，旧嵌套字段保留 | `audit.txt`；`git show --stat 7020194` |
| 原 id/显示名/触发词/别名未变 | PASS：22 条 id 集合不变；显示名、22 条触发词、`kbx_skill_alias` 22 条均保留 | `audit.txt` §3、`db-meta-before.json`/`db-meta-after.json` 完全相同 |
| 不漏/不重/不误删 | PASS：`kbx_skill_meta/install/version/alias` 各 22，`kbx_audit_log` 52，`kbx_writing_state` 5 均未变；显示名、触发词无重复 | `deploy-check.txt`、`audit.txt` §2 |
| `kbx_skill_meta` 可重建核对 | PASS：用 `build_skill_meta_row` 从当前仓库重建 22 行，与库中 22 行逐列比较 **0 差异** | `audit.txt` §4；`verify_metadata.py` |
| 旧嵌套兼容与旧 kind 归一 | PASS：`office→writing`、`interview→task`、`delivery→task`；`grilling`/`jiancha` 保持原 kind 原值（interview/delivery）但读成 task，不改 id、不改名；`top-level > metadata.kb.*` 覆盖顺序有测试 | `test_skill_metadata.py`、`test_skills.py` |
| 实际 `/api/skills` 生效 | PASS：22 条由 before 全部 `kind=writing`、`legacy_id` 全空、22 个触发词带“。”，变为 after `writing 13 / task 6 / domain 3`、`legacy_id` 13 条、带“。”触发词 0；summary 22 条全部变为短摘要 | `api-before.json`、`api-after.json`、`deploy-check.txt` |
| 多端/主链路不回归 | PASS：未改写作页、流程、图形、提示词、UI 与正式公文链路；未改服务/端口/表结构 | `git show --stat 7020194`、`healthz` |
| 自动化测试 | PASS：定向 22 passed；product/native **926 passed、2 failed（仅存量 S-474）**；kb_core+legacy **102 passed**；ruff/compileall/no_flask/no_cloud 全过 | `test-product-native.txt`、`test-kbcore-legacy.txt`、`static-checks.txt` |
| 部署/运行态 | PASS：提交 `7020194` 后重启；`/api/version` commit=7020194、version=1.6.6；`kb-next/kb-next-gw/kb-app-legacy/kb-api` 全 active；`healthz` ok | `deploy-check.txt` |
| 生产数据只读 | PASS：本任务没有写技能仓库与 `kbx_*`；`db-meta-before.json` 与 `db-meta-after.json` 逐字节相同，22 条记录保留 | `deploy-check.txt` |

## 实现摘要

- 新增 `kb-next/src/langbot/pkg/product/skill_metadata.py`：统一归一层（顶层 > `metadata.kb.*` 与 `metadata.kb` 两种旧写法 > 缺省）；支持 `workspace`/旧 kind 归一、分隔符拆分、`requires_tools`、`license`；内置自有种子缺许可按项目 MIT，用户/外部不编造；`build_skill_meta_row` 提供索引重建口径。
- `skills.py` 的种子读取和仓库快照共用归一层，修复 `/api/skills` 的 22 条默认值问题；不修改正文、不写仓库。
- 13 个种子 `SKILL.md` 仅补顶层元数据：`license`、`task`、`domain`、`deliverable`、`version`，任务包/领域兼容字段按存量值补齐；不改已有 id/显示名/触发词/别名/kind/正文。
- 新增 `test_skill_metadata.py` 与 `test_skills.py` 旧嵌套/种子归一用例。

## 残余 / 后续

- `kbx_skill_install.license` 仍保留存量 14 条空值，本任务未写库；有效许可由归一层给出（21 个内置为 MIT，`capital-21c` 为 user、许可仍未知，不编造）。T1-5 提供读写/同步层时再落库并保留审计。
- `kbx_skill_meta` 存量 22 条未改（原本就是规范值），T1-5 的同步/重建入口直接复用 `build_skill_meta_row`。
- 存量安装仓库 22 包仍是旧嵌套；按 T1-1 SK-04 兼容读取、不要求改写，种子已补顶层供后续发布。
- 已知存量 S-474 两项未动，留 P6/T6-2。

## 证据

- 审计与重建：`audit.txt`、`verify_metadata.py`、`db-meta-before.json`、`db-meta-after.json`
- 修复前后：`api-before.json`、`api-after.json`、`deploy-check.txt`
- 种子更新：`update_seed_metadata.py`（只补缺项，可重复运行）
- 测试/静态：`test-product-native.txt`、`test-kbcore-legacy.txt`、`static-checks.txt`
- 开工卡：`OPENING-CARD.md`
