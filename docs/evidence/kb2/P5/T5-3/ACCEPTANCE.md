# T5-3 验收卡

**PASS。** 新增 4 个核心包：`xiaoshuo`（小说与故事写作）、`shige`（诗歌写作）、`power-expert`（电力能源专家）、`engineering-expert`（工程与项目管理专家）；8 个既有写作文种包补齐样例。10 个写作文种包与 5 个领域包全部有 2 条样例，领域包带审校清单，包内无脚本；23 个 builtin 包目录体检 **0 错误 / 0 待确认**，退出 0。全新仓库发布 24 条种子（23 内置 + 1 迁入用户技能）`failed={}`；隔离 dev 25 条（含 `skill-creator`）中 `power-expert` 改名/停用/启用/改回成功。发现并修复 **S-508**：新增种子缺 `kbx_skill_meta/install/alias`，改名/启停会报“技能尚未安装”；启动补录只补缺失、不覆盖已有行。定向 **74 passed**、相关 **37 passed**、全量 **1183+103 passed**（`UV_NO_SYNC=1` 复用现有 venv）。生产 **未部署、未重启、未改数据**，仍 22 条、`kbx_skill_*` 22/22/22/22、audit 52。

代码提交 `78bf310`；证据与台账为本轮提交。

## 验收项

| 验收项 | 结果 | 证据 |
|---|---|---|
| 核心文种/领域覆盖 | PASS：保留现有 13 个旧种子与 `lunwen`/`guifan`/`jishu-wendang`；新增 `xiaoshuo`、`shige`、`power-expert`、`engineering-expert`；现有 id、显示名、触发词未改。 | [核心包清单](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/docs/技能包清单-2.0核心.md>)、[core-packages.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/core-packages.json>) |
| 样例齐 | PASS：10 个写作文种包、5 个领域包各有 2 条样例；4 个旧任务/办公包（`excel`/`grilling`/`jiancha`/`ppt`）仍无样例，属既有提示，不阻断。 | [test_core_writing_packages.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_core_writing_packages.py>)、[四包样例与清单目录](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/builtin/skills/>) |
| 目录体检 | PASS：23 个 builtin 包，0 错误、0 待确认、8 提示（legacy_kind 4、sample_missing 4），退出 0。 | [catalog-builtin-require-samples.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/catalog-builtin-require-samples.json>) |
| 独立安装（种子） | PASS：全新隔离仓库 `ensure_seeded()` 发布 24 条种子，`failed={}`；定向测试检查 24 个 id/显示名/触发词无冲突。 | [tests-t5-3.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/tests-t5-3.txt>)、`test_core_packages.py` |
| 真实 dev 新增 | PASS：dev 从 23 条到 **25** 条；`power-expert`/`engineering-expert` 自动补入，`kbx_skill_meta/install` 各 25；`xiaoshuo`/`shige` 保留原有行。 | [skills-before.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/dev/skills-before.json>)、[state-after.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/dev/state-after.json>) |
| 改名 | PASS：dev `power-expert` 改名为“电力能源专家（T5-3）”成功（审计 68），再改回“电力能源专家”（审计 71）；`/api/skills` 显示与别名一致。 | [rename-power.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/dev/rename-power.json>)、[rename-back-power.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/dev/rename-back-power.json>) |
| 启停 | PASS：dev `power-expert` 停用成功（审计 69，`/api/skills` 中 `enabled=false`），再启用成功（审计 70），最终恢复 `enabled=true`。 | [toggle-off-power.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/dev/toggle-off-power.json>)、[toggle-on-power.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/dev/toggle-on-power.json>)、[skills-after-rename-toggle.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/dev/skills-after-rename-toggle.json>) |
| 卸载口径 | 按既有 **T1-9“内置技能不可卸载”** 执行：真实 `DELETE power-expert` 返回 `400 extension_builtin`；新核心包随 2.0 种子发布，属于内置扩展。外部包“安装→卸载→重装”生命周期仍由 T5-2 覆盖并 PASS；本轮未改动该规则。 | [uninstall-power.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/dev/uninstall-power.json>)、T5-2 验收卡 |
| S-508 修复 | PASS：`ensure_seeded(sync_meta=True)` 启动补录；`sync_seed_meta()` 只补缺失行、已有行跳过；补录后 25 条 meta/install、改名/启停成功；再次调用返回 `created=[]`。首次启动复现 404 与重启后 200 均留日志。 | [s508-failure-and-fix.log](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/dev/s508-failure-and-fix.log>)、[test_core_packages.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_core_packages.py>) |
| 核心包清单 | PASS：24 条清单写入 [技能包清单-2.0核心.md](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/docs/技能包清单-2.0核心.md>)，并生成结构化 `core-packages.json`；记录文种/领域/任务/办公/用户分组与样例情况。 | [core-packages.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/core-packages.json>)、[技能包清单](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/docs/技能包清单-2.0核心.md>) |
| 不改已有 id/显示名/触发词 | PASS：8 个既有写作文种包只补 `tests` 字段与样例文件；任务包只在 `compatible_with` 追加 `power-expert`/`engineering-expert`；无显示名或触发词变更。 | `git diff` 变更范围、[tests-t5-3.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/tests-t5-3.txt>) |
| 不删现有 22 条 | PASS：生产 `/api/skills` 仍 22 条，id 集合与 T5-2 一致；`kbx_skill_meta/install/version/alias` 各 22、`kbx_audit_log` 52、最大审计 52。 | [production/skills.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/production/skills.json>)、[production/state.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/production/state.json>) |
| 内置技能集计数 | PASS：`builtin/extensions.json` 由 `19+1` 改为 `23+1`；`builtin_skill_specs()` 返回 24 条；wheel `data-files` 补 4 个新包与 8 个样例文件。 | [extensions.json](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/builtin/extensions.json>)、[pyproject.toml](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/pyproject.toml>) |
| 测试与回归 | PASS：T5-3 定向 **74 passed**；相关 **37 passed**；全量 `check.sh`（`UV_NO_SYNC=1`）**EXIT=0**，product/native **1183 passed**、kb_core/legacy **103 passed**。 | [tests-t5-3.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/tests-t5-3.txt>)、[tests-related.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/tests-related.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/check-full.txt>) |
| 生产边界 | PASS：生产 `kb-next` MainPID **863785**、启动 **2026-12-24 21:35:07**、版本 **1.6.6**、`/healthz` ok；dev 18765 已停。 | [production/state.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/production/state.json>)、命令 `kbp.sh down` |

## 实现要点

- 新增种子包：`builtin/skills/xiaoshuo`、`builtin/skills/shige`（顶层字段、2 条样例）、`builtin/skills/power-expert`、`builtin/skills/engineering-expert`（领域包 + `references/checklist.md` + 2 条样例）。正文与元数据均无脚本、无嵌套旧 `metadata` 壳；`xiaoshuo`/`shige` 的正文沿用生产已安装包的同一内容，只改成新版顶层字段。
- 既有 8 个写作文种包各补 `tests: tests` 与 `tests/samples.json`（2 条）；4 个任务包 `compatible_with` 追加 `power-expert`、`engineering-expert`。
- [skills.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skills.py>)：`ensure_seeded(sync_meta=True)` 与 `sync_seed_meta()`；启动时按当前 revision 补缺失 `kbx_skill_meta/install/alias` 并写 `skill.seed` 审计，已有行跳过；[webchat.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/webchat.py>) 启动调用 `ensure_seeded(sync_meta=True)`。
- `builtin/extensions.json` 更新 `23+1`；`pyproject.toml` 补 4 个新包与 8 个新样例的 `data-files`。
- 新增测试 [test_core_writing_packages.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_core_writing_packages.py>)；更新 `test_core_packages.py`、`test_skills.py`、`test_skill_catalog_check.py`、`test_writing_multi_skill.py` 的 20→24 计数与样例断言。

## 缺陷与边界

- **S-508 已修（T5-3）**：新增种子缺 kbx 索引导致改名/启停报未安装；修法与真实 dev 证据见上，已写入 [ISSUES.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/ISSUES.md>)。
- **卸载口径**：核心包为内置种子，按 T1-9 不可卸载；T5-3 计划验收中的“可卸载”与此既有规则冲突，本轮按既定规则执行并在验收卡明示，不改变内置保护；外部包的卸载生命周期由 T5-2 覆盖。
- **既有提示未清**：`excel`/`grilling`/`jiancha`/`ppt` 仍缺样例，`legacy_kind` 4 项为旧 kind 值归一提示；T5-3 只补写作文种与领域包，未顺手动旧任务/办公包。
- **S-507 未修**：UI 巡检选择器与 2.0 页面既有不一致，留 P6/T6-1；T5-3 未改模板/样式/前端脚本。
- **S-483 仍在**：不属本轮范围。
- **生产部署**：未部署、未重启，生产 22 条与审计 52 未变；后续 T6-3 部署时 `xiaoshuo`/`shige` 会按内置种子识别（现有数据行不覆盖）。
- 未改 A1–A8 主链路；未新增服务/端口/角色/表；未推镜像、未打正式包。

## 下一步

**P5/T5-4 新包无代码接入与阶段闭环**：安装新包后不改代码、不重启即可被路由/手动选择；列表/确认卡可见；写 P5 阶段门。S-507 留 T6-1，S-483 仍在。
