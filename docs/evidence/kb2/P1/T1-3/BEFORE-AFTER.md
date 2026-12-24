# T1-3 前后对照

## 1. 种子集合

| 项 | 之前 | 之后 |
|---|---|---|
| `builtin/skills` 版本化种子 | 12 个（1.6.6 旧种子） | **19 个**（旧 12 + 任务包 4 + 领域包 3） |
| `builtin/user_skills` | 1 个（`capital-21c`） | 1 个，未改 |
| `builtin_skill_specs()` | 13 个 | **20 个** |
| 生产安装仓库技能 | 22 个 | 22 个，未改 |
| 生产 `kbx_skill_meta` | 22 条 | 22 条，未改 |

`xiaoshuo`、`shige` 是 T1-3 范围外的现有扩展，继续保留在生产安装仓库的 22 条中，本次不新增为种子。

## 2. 7 个核心包

| id | 类型 | 原 id/显示名/触发词 | 新种子补入 | 样例 |
|---|---|---|---|---|
| writing-task | task | 保留 | 顶层字段；原角色/门禁/正文保留 | 2 条（原样复制） |
| revise-task | task | 保留 | 顶层字段；原角色/门禁/正文保留 | 2 条（原样复制） |
| review-task | task | 保留 | 顶层字段；原角色/门禁/正文保留 | 2 条（原样复制） |
| polish-task | task | 保留 | 顶层字段；原角色/门禁/正文保留 | 2 条（原样复制） |
| ehs-expert | domain | 保留 | 顶层字段；补角色子集/门禁 | 2 条（新增） |
| computer-expert | domain | 保留 | 顶层字段；补角色子集/门禁 | 2 条（新增） |
| legal-finance-expert | domain | 保留 | 顶层字段；补角色子集/门禁 | 2 条（新增） |

- 7 个新种子去掉旧 `metadata.kb.*` 壳，统一写入顶层字段：`kind/summary/triggers/task/domain/roles/primary/compatible_with/requires_tools/review_profile/deliverable/version/source/license/tests`；3 个领域包另保留 `kb_scope/preferred_sources`。
- 正文只做两类变化：`kb.deliverable`→`deliverable`、`kb.kb_scope`→`kb_scope`、`kb.preferred_sources`→`preferred_sources`、`kb.review_profile`→`review_profile` 的字段名对齐；领域包新增“角色子集与门禁”、样例引用。逐行差异见 `body-diff.txt`。
- 生产安装仓库的 7 个旧 revision 未改写；因此当前库中 7 包仍是旧嵌套快照，3 个领域包没有 `tests/samples.json`。本任务按计划只建设 2.0 版本化种子，不写现网数据；新种子在隔离仓库中已可安装并带样例。

## 3. 冲突与预算

- 20 个种子 id、显示名、触发词均无重复；13 个旧种子全部保留。
- 生产 22 个技能的 id、显示名、触发词均无重复；157 个触发词 0 冲突，7 个核心包均在列表中。
- 7 个新种子正文 551–1,123 字符，单包 2.7–6.1 KB，均低于规范预算。详见 `audit.txt`、`live-conflicts.txt`。

## 4. 生产数据

- `kbx_skill_meta/install/version/alias` 各 22，`kbx_audit_log` 52，`kbx_writing_state` 5；重启前后（17:58→17:59）`db-before.json` 与 `db-after.json` **逐字节相同**。
- `/api/skills` before/after 都是 22 条，JSON 完全一致；`writing 13 / task 6 / domain 3` 未变。
- 未创建 `data/agent/skills`，未写旧技能目录。
