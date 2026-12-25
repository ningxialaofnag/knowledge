# T1-5 验收卡

- 任务：P1 / T1-5 技能扩展数据与审计读写
- 验收时间：2026-12-24 18:25 CST
- 实现提交：`a94ed2e`
- 实现闭环：☑ 开工卡　☑ 数据层　☑ 测试　☑ 生产副本/全新库验证　☑ 静态与回归　☑ 已提交
- 验收闭环：☑ 逐项 PASS　☑ HANDOFF 已更新　☑ 看板/Timeline 已更新

## 结论

**PASS。** 新增 `skill_meta.py` 按 `(workspace_uuid, instance_uuid)` 读写现有六张 `kbx_*` 表：当前 revision/digest 校验拒绝旧版本回写，`kbx_skill_version` 只增不删，`kbx_audit_log` 记录写操作；`kbx_writing_state` 不迁移、不删除。生产库一致性副本上 22 条技能与旧 52 条 audit 全部保留，`kbx_writing_state` 5 行原样；幂等建表、全新库建六表、副本重建与冲突用例均通过。T1-6 可以开始。

## 逐项结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| 六张现有表作用域读写 | PASS：meta/install/version/alias/settings/audit 均可读；meta/install/version/alias/settings 按 scope 隔离，audit 追加并带 scope | `test-skill.txt`（12 passed）；`verify.json` `copy` |
| revision/digest 校验与旧版本拒绝 | PASS：两读一写时后写返回 `revision_conflict`；旧 revision/digest 不匹配拒绝；历史 revision 不能写回当前；缺失当前 revision 也拒绝 | `test-skill.txt` 的 stale/old 用例；`verify.json` `conflict` 三码均 `revision_conflict` |
| 历史保留 | PASS：REV1→REV2 后 `kbx_skill_version` 2 行，旧行保留；当前 meta/install 只有 REV2；旧 revision 写回被拒 | `test-skill.txt`；`verify.json` `versions` |
| 同步/重建入口 | PASS：`sync_skill` 首写落六表状态且二次同步 0 变更；`rebuild` 只增改、不删快照外行；副本 22 条重建第二次 `changed=false` | `test-skill.txt`；`verify.json` `copy.rebuild` / `second_rebuild` |
| 审计 | PASS：同步/重建/启停/别名/设置写均追加 audit（含 actor、target、变更字段、前后 revision/digest）；无变化不重复审计；旧 52 条逐 id 保留 | `test-skill.txt`；`verify.json` `old_audit_rows_preserved=true` |
| 全新库建表 | PASS：只建六张 `kbx_*` 表，二次 `ensure_schema` created=[]，不创建 `kbx_writing_state` | `verify.json` `fresh`；`test-skill.txt` |
| 当前 22 条与既有 audit 保留 | PASS：一致性副本 22/22/22/22/22 + audit 52→65 + writing_state 5；meta 22 行逐行不变，旧 audit 逐 id 不变，writing_state 逐行不变 | `verify.json` `copy`；`production-readonly.txt` |
| 生产数据只读 | PASS：生产库仅 `mode=ro` 读取；生产七张表计数/行哈希前后一致；`kbx_skill_install` 许可仍 8 条非空（未落库） | `verify.json` `production_rows_unchanged=true`；`production-readonly.txt` |
| 测试与静态 | PASS：T1-5 定向 **12 passed**；相关技能 **53 passed**；product/native **966 passed、2 failed**（仅存量 S-474）；kb_core+legacy **102 passed**；ruff/compileall/no_flask/no_cloud 通过 | `test-skill.txt`、`check-full.txt`、`test-kbcore-legacy.txt`、`static-checks.txt` |
| 边界/运行态 | PASS：未新增列/表/服务/端口/依赖；未接 UI/API、未改技能种子和正文；未重启，四服务 active，`/api/version` 1.6.6（`f47de2e`） | `runtime-check.txt`；`git diff --stat` |

## 实现摘要

- 新增 [skill_meta.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skill_meta.py>)：
  - `SkillScope` + `SkillMetaStore`；SQLite 写事务用 `BEGIN IMMEDIATE`，读改写在同一写锁内比较 revision/digest。
  - `ensure_schema` 幂等创建六张表，绝不创建/修改 `kbx_writing_state`。
  - `sync_skill` 写入当前 meta/install、历史 version、显示名 alias、审计；复用 `build_skill_meta_row`，meta 仍保持 revision=digest 的存量口径，install/version 记录包 digest 与 package_sha256。
  - `rebuild` 从技能仓库快照批量重建，只增改、不删除快照外旧行；缺失 license 的新库/副本可补写并留审计。
  - `set_enabled`、`set_alias`、`write_settings` 提供后续生命周期用的作用域写入口。
  - 错误码 `revision_conflict` 与规范 §13 对齐；`kbx_skill_version` 只插入、不改写、不删除。
- 新增 [test_skill_meta.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_skill_meta.py>)：12 个用例覆盖建表幂等、全新库、读写、两读者冲突、旧版本回写、作用域隔离、启停、别名、settings、重建与许可补写。

## 验收事实

- 生产库只读：`kbx_skill_meta/install/version/alias` 各 22，`kbx_skill_settings=0`，`kbx_audit_log=52`，`kbx_writing_state=5`；`kbx_skill_install.license` 8 条非空。
- 一次性一致性副本：
  - 幂等建表无新增；六表齐全。
  - 22 条 `rebuild`：13 条仅补装/许可字段，9 条不变；**meta 22 条逐行不变**；版本/别名/元数据 22 条均保留；`untouched=[]`。
  - 第二次 `rebuild`：`changed=false`，audit 不再增长。
  - 旧 audit 52 条逐 id 保留；新增 13 条 `skill_rebuild`（补 license 的 13 条）；audit 52→65。
  - `kbx_writing_state` 5 行逐行不变；七张表行哈希与生产库前后一致。
  - 许可由 8 条非空补到 21 条；`capital-21c` 许可仍空，不编造。
- 全新库：六张 `kbx_*` 表 + 二次幂等；`kbx_writing_state` 不创建。

## 残余 / 后续

- **生产库未写**：本任务按计划不落生产数据；`kbx_skill_install.license` 仍为 8 条非空。副本已验证同步层能把 13 条已知内置许可补为有效值，`capital-21c` 保持未知；接入安装/管理链路（T1-6 起）时再写生产并留审计。
- **运行时未接线**：T1-5 只提供数据层，未接入 `ProductSkillService` / API / UI；因此未重启服务，运行 commit 仍为 `f47de2e`。T1-6 使用 `sync_skill` 时再完成运行态验证。
- **不修存量**：S-474 两项版本漂移按 T1-4 口径留 P6/T6-2；S-483 git 私有 ref 损坏不属本任务。
- 下一步：**P1/T1-6 URL 安装通道、入口分流与安全校验**；复用本层 `sync_skill`/`ensure_schema`，不迁 `kbx_writing_state`。

## 证据

- 开工卡：[OPENING-CARD.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-5/OPENING-CARD.md>)
- 生产副本/全新库/冲突验证：[verify_t1_5.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-5/verify_t1_5.py>)、[verify.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-5/verify.json>)
- 只读生产快照：[production-readonly.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-5/production-readonly.txt>)
- 定向/相关/全量回归：[test-skill.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-5/test-skill.txt>)、[test-kbcore-legacy.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-5/test-kbcore-legacy.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-5/check-full.txt>)
- 静态/运行态：[static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-5/static-checks.txt>)、[runtime-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-5/runtime-check.txt>)
