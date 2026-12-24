# T1-3 验收卡

- 任务：P1 / T1-3 核心任务包与样板领域包
- 验收时间：2026-12-24 18:03 CST
- 实现闭环：☑ 现有 7 包核对　☑ 顶层字段/领域角色门禁/样例　☑ 纳入 2.0 种子　☑ 隔离安装/手动选择/路由　☑ 测试　☑ 已提交
- 验收闭环：☑ 逐项 PASS　☑ 部署复验　☑ HANDOFF/执行计划已更新　☑ 看板/Timeline 已更新

## 结论

**PASS。** 4 个任务包与 3 个领域包已按规范整理并进入 `kb-next/builtin/skills`，原 id、显示名、触发词保留；每个包有正文、角色子集/门禁说明和 2 条样例。隔离仓库发布 20 个种子后，7 包可安装、可按 id 与中文名手动选择、触发词可被路由读取。生产 22 条元数据与安装仓库未改动。T1-4 可以开始。

## 逐项结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| 7 包字段齐 | PASS：7/7 有 `name/display_name/description/kind/summary/triggers/license/source/version/tests`；4 任务包有 `task/roles/primary/deliverable`；3 领域包有 `task/roles/review_profile/requires_tools/compatible_with`；统一顶层字段，无旧 `metadata` 壳 | `audit.txt`、`body-diff.txt` |
| 角色子集/门禁说明 | PASS：4 任务包原有“角色子集/门禁/样例”原样保留；3 领域包补“角色子集与门禁”，角色统一 A2/A5/A6/A7、不新增角色、不替代 A1–A8 主链路 | `audit.txt`、`test-core.txt` |
| 样例/测试齐 | PASS：7 包各有 `tests/samples.json`，每包 2 条；4 任务包样例原样复制，3 领域包样例新增并可解析；7 包 `tests=tests` | `audit.txt`、`test-core.txt`、`test_core_packages.py` |
| 保留原 id/显示名/触发词/正文 | PASS：7 个 id 与生产现有 7 个逐一对应；显示名、触发词、任务/领域值保留；正文 diff 仅字段名对齐与新增章节，无改写 | `api-before.json`、`body-diff.txt`、`git show 500b51a --stat` |
| 可安装 | PASS：隔离 SkillStore 发布 20 个种子，7 包 `failed=0`，目录里有 `SKILL.md`、样例与 `references/checklist.md` | `test-core.txt` |
| 可手动选择 | PASS：测试用 `explicit=<id>` 与 `explicit=<中文显示名>` 两种方式选择每个包，均返回对应 id，`reason=explicit` | `test-core.txt` |
| 可被路由读取 | PASS：测试在冻结 catalog 中 `kb_skills.match(触发词)` 对 7 包均命中；`kbx_skill_meta`/API 中 7 包均在 22 条列表 | `test-core.txt`、`api-before.json` |
| 与现有技能不冲突 | PASS：20 个种子 id/显示名/触发词均无重复；生产 22 个技能 id/显示名无重复、157 个触发词 0 冲突；13 个旧种子全部保留 | `audit.txt`、`live-conflicts.txt` |
| 预算/包安全 | PASS：7 包正文 551–1,123 字符、单包 2.7–6.1 KB；无脚本/可执行/符号链接；均低于规范预算 | `audit.txt`、`test_core_packages.py` |
| 现有 22 条元数据不丢不重 | PASS：`kbx_skill_meta/install/version/alias` 各 22、`kbx_audit_log` 52、`kbx_writing_state` 5；`db-before/after` 逐字节相同；API 22 条 JSON 完全一致 | `db-before.json`、`db-after.json`、`api-before.json`、`api-after.json` |
| 自动测试 | PASS：定向 5 passed；product/native **931 passed、2 failed（仅存量 S-474）**；kb_core+legacy **102 passed**；ruff/compileall/no_flask/no_cloud 全过 | `test-core.txt`、`test-full.txt`、`test-kbcore-legacy.txt`、`static-checks.txt` |
| 界面文本与巡检 | PASS：扩展卡显示“内置技能集（19+1）”；`tools/ui/audit.py --quick` 6 档×8 页末行 `FAIL: 0` | `ui-audit.txt`、`deploy-check.txt` |
| 部署/运行态 | PASS：提交 `500b51a` 后 `kb-next` 重启 exit 0；四服务 active；`/api/version` commit=500b51a、version=1.6.6；`/healthz` ok；无“发布内置 Skill 失败” | `deploy-check.txt` |
| 生产数据只读 | PASS：重启前后数据快照完全一致；未创建 `data/agent/skills`；未写旧目录、未新增表/列/服务/端口 | `deploy-check.txt`、`BEFORE-AFTER.md` |

## 实现摘要

- 新增 7 个版本化种子目录：`writing-task`/`revise-task`/`review-task`/`polish-task`/`ehs-expert`/`computer-expert`/`legal-finance-expert`。种子从 `kbx_skill_meta` 指向的当前生产快照只读生成，保留原 id/显示名/触发词/正文。
- 任务包已有角色子集、门禁、样例保留原样；领域包补角色子集、门禁、`roles`、`review_profile`、`tests` 和每包 2 条样例；旧 `metadata.kb.*` 改为顶层字段。
- 新增 `test_core_packages.py`（字段、角色/门禁、样例、冲突/预算、隔离安装/选择/路由），既有 `test_skills.py` 的种子计数由 13 改成 20。
- 新增 `docs/evidence/kb2/P1/T1-3/` 全部证据；生产快照/API 保持只读。
- 修复 S-482：补 7 包 17 个文件的 wheel `data-files`，扩展卡计数改为 19+1。

## 残余 / 后续

- 存量安装仓库的 7 个旧 revision 未升级（仍为旧嵌套；3 个领域包无 `tests`）；本任务只建设随 2.0 发布的种子，不写现网。当前 22 条仍可手动选择/可被路由索引；后续数据/安装链路（T1-5 起）再决定存量升级发布方式。
- `review_profile`/`primary` 已写入种子并能被归一化层读出，但当前 `ProductSkillService._skill_record` 尚未把它们放进 catalog；等 P2 路由/P3 执行层消费时扩展，不在本任务改主链路。
- 3 个领域包样例中的 `roles` 是 A2/A5/A6/A7；`primary` 仅任务包为 true。
- 已知存量 S-474 的两项版本漂移未动，留 P6/T6-2。
- 本机离线，`check.sh` 因 `pyproject.toml` 变更触发 uv 重建失败；以 `UV_NO_SYNC=1` 复用现有 venv 执行，未改依赖版本。

## 证据

- 核对：`audit.txt`、`verify_core_packages.py`、`body-diff.txt`、`live-conflicts.txt`、`BEFORE-AFTER.md`
- 数据：`db-before.json`、`db-after.json`、`api-before.json`、`api-after.json`、`snapshot.py`
- 测试/静态：`test-core.txt`、`test-full.txt`、`test-kbcore-legacy.txt`、`static-checks.txt`
- 部署/界面：`deploy-check.txt`、`ui-audit.txt`
- 生成与开工：`build_core_packages.py`、`commands.txt`、`OPENING-CARD.md`
