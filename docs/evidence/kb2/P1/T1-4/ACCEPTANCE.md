# T1-4 验收卡

- 任务：P1 / T1-4 技能目录体检脚本
- 验收时间：2026-12-24 18:16 CST
- 实现提交：`2cf2386`
- 实现闭环：☑ 开工卡　☑ 只读体检脚本　☑ 正常目录运行　☑ 缺陷注入反例　☑ 测试与静态　☑ 已提交
- 验收闭环：☑ 逐项 PASS　☑ 只读复核　☑ HANDOFF/执行计划已更新　☑ 看板/Timeline 已更新

## 结论

**PASS。** `kb-next/tools/skill_catalog_check.py` 已可按技能包或技能仓库只读体检，兼容单层包装目录、旧 `metadata.kb.*`，输出结构化 JSON 与中文摘要；必需字段/路径/硬预算等为错误（退出码 1），无许可/脚本/可执行为待确认（退出码 2），缺可选字段/冲突/质量提示为提示（退出码 0）。真实 19 个内置种子 0 错误、0 待确认、4 个旧 kind 提示；20 个种子合并检查 0 错误、1 个已知待确认（`capital-21c` 许可未知）、4 个旧 kind 提示。缺陷注入逐项命中，未写任何技能文件。T1-5 可以开始。

## 逐项结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| 单包/技能仓库运行 | PASS：支持单包、直接子目录为包的仓库、单层包装目录；忽略仓库级 `.git`/缓存目录；同一包去重 | `test_wrapped_package_is_discovered`、`catalog-report.json` |
| 结构化 JSON + 文本摘要 | PASS：JSON `schema=kb.skill-catalog-check/v1`，含 `status/exit_code/summary/by_code/packages/issues`；文本含目标、包数、错误/待确认/提示计数、错误码计数与逐条路径 | `catalog-report.json`、`catalog-report.txt`、`builtin-report.txt`、测试 |
| 必需字段 | PASS：缺 `name`/`description` 为 `invalid_package`（SK-02，错误，退出 1）；非法 `name`、`description` 类型/超长同样拒绝 | `test_missing_required_field_is_an_error`、`defect-report.json` |
| 必需字段以外的缺项 | PASS：缺 `kind` 按 SK-03/SK-14 为 `missing_optional_field` 提示，不拒绝但不可自动识别类型；`office`/`interview`/`delivery` 等旧值归一并报 `legacy_kind` 提示 | `test_missing_kind_is_a_quality_hint_not_an_error`、`test_legacy_nested_kind_is_normalized_with_hint` |
| 触发词冲突/上限 | PASS：跨包冲突每包报 `trigger_conflict`（SK-05，提示）；同包超过 64 个/单个超过 64 字符报 `invalid_package`（SK-08，错误） | `test_trigger_conflict_is_hint_on_each_package`、`test_trigger_limits_are_errors` |
| 显示名重名 | PASS：两个包同显示名时双方都报 `display_name_conflict`（SK-11，提示），消息带对方包名与改名建议 | `test_display_name_conflict_is_hint_on_each_package`、`defect-summary.txt` |
| 说明过短/正文预算 | PASS：有效字符 <20 报 `description_too_short`；正文 >24,000 报 `body_over_budget` 提示；>100,000 报 `too_large` 错误 | `test_description_short_and_body_over_hint_are_warnings`、`test_body_over_hard_limit_is_an_error` |
| 许可 | PASS：外部/用户包无许可报 `license_missing`（待确认，退出 2，不静默通过）；内置 `source=builtin` 缺许可按项目 `LICENSE` 继承 MIT；非法 SPDX 且无 `LICENSE*` 报 `license_invalid` 错误；有 `LICENSE*` 时接受 | `test_missing_license_is_confirmation_not_silent_pass`、`test_builtin_missing_license_inherits_project_mit`、`test_invalid_license_without_file_is_error_but_file_is_accepted` |
| 脚本/可执行 | PASS：`.py`、`.sh` 等脚本后缀、`#!` shebang、可执行位、ELF/PE/Mach-O 魔数均报 `script_requires_confirm`（待确认，退出 2）；不自动按纯技能放行 | `test_script_and_executable_files_require_confirmation`、`defect-report.json` |
| 包结构/路径/安全边界 | PASS：缺/多 `SKILL.md` 为错误；符号链接、硬链接、非普通文件报 `path_escape`；内嵌归档报 `unsupported_archive`；非允许二进制报 `invalid_package`；超 500 条目报 `too_many_entries`；超 32 MiB/单文件 10 MiB/SKILL.md 512 KiB 出错误路径 | `test_missing_and_multiple_skill_md_are_errors`、`test_symlink_and_hardlink_are_rejected`、`test_unknown_binary_and_archive_are_flagged`、`test_entry_limit_is_error`、`catalog-report.json` |
| 正常目录 0 错误 | PASS：`builtin/skills` 19 包 **0 错误 / 0 待确认 / 4 提示**，退出 0；合并 20 包 **0 错误 / 1 待确认 / 4 提示**，退出 2 | `builtin-report.txt`、`catalog-report.txt`、`catalog-report.json` |
| 缺陷注入反例 | PASS：clean 0 问题；warnings 6 包 8 提示退出 0；confirm 2 包（缺许可+脚本）2 待确认退出 2；errors 6 包 6 错误（含缺字段、非法许可、归档、路径、未知二进制、缺 SKILL）退出 1 | `defect_cases.py`、`defect-report.json`、`defect-summary.txt` |
| 输出路径与规则 | PASS：每条 issue 都有 `level/code/rule/path/message`；路径指向具体 `SKILL.md` 或包内文件，字段级问题带 `field`；缺陷注入与真实目录均验证 | `catalog-report.json`、`defect-report.json`、`test_actual_seed_catalogs_are_read_only_and_report_known_issues` |
| 只读不修改技能 | PASS：`git diff --exit-code -- kb-next/builtin/skills kb-next/builtin/user_skills` 退出 0；单元测试对文件树快照（大小/mtime/sha256）前后一致 | `readonly.txt`、`test_checker_does_not_modify_skill_files` |
| 自动测试 | PASS：T1-4 定向 **23 passed**；技能回归 **46 passed**；product/native **954 passed、2 failed**（仅存量 S-474）；kb_core+legacy **102 passed** | `test-t1-4.txt`、`test-skills-regression.txt`、`check.txt`、`test-kbcore-legacy.txt` |
| 静态检查 | PASS：ruff check/format、compileall、`check_no_flask.py`、`check_no_cloud.py` 全过 | `static-checks.txt` |
| 运行态/范围 | PASS：未改应用代码、服务、端口、数据库或配置，未重启；四服务 active，`/api/version` 1.6.6、commit `4f10cad`；未实现 T1-5/T1-6 的 URL 安装/凭据扫描/数据读写 | `runtime-check.txt`、`git show --stat 2cf2386` |

## 实现摘要

- 新增 `kb-next/tools/skill_catalog_check.py`（可执行，只读）：扫描目标目录，识别单包、直接子目录包和单层包装包；按规范读取顶层与旧 `metadata.kb.*`；检查必需字段、`kind`、触发词冲突/上限、显示名重名、说明过短、正文提示/硬预算、许可、脚本/可执行、符号/硬链接、归档、文件类型、单包/单文件/条目大小；输出 JSON 与中文摘要。
- 结果分级按 SK-14：`error`（退出 1）、`confirm`（退出 2）、`warning`（退出 0）；整体 `status` 为 `failed/needs_confirmation/warnings/clean`。待确认项明确标记“未自动放行”，不被静默视为通过。
- 新增 `kb-next/tests/product/test_skill_catalog_check.py` 23 个测试与 `docs/evidence/kb2/P1/T1-4/defect_cases.py` 缺陷夹具：覆盖干净包、真实种子、缺字段、缺/旧 kind、显示名/触发词冲突、说明/正文预算、许可分支、脚本/可执行、链接/归档/未知二进制、重复 id、触发词上限、包装目录、只读与 CLI 退出码。
- 真实目录结果：`builtin/skills` 19 包 0 错误、0 待确认、4 个 `legacy_kind` 提示（`excel`/`ppt` 的 `office`、`grilling` 的 `interview`、`jiancha` 的 `delivery` 按规范归一），退出 0；合并 `builtin/user_skills` 后 20 包 0 错误、1 个已知待确认（`capital-21c` 无许可，按 T1-2 结论不编造），退出 2。未改这些已知项，留后续数据/安装任务处理。

## 边界、残余与后续

- T1-4 只实现目录体检器；未实现 T1-5 六表读写/审计，未实现 T1-6 URL 下载安全（HTTPS/私网/重定向/凭据扫描），未实现 T1-7 自动安装/改造器；不新增服务、端口、表、依赖或运行配置，不接 UI。
- `capital-21c` 许可未知与 4 个旧 kind 是 T1-2/T1-3 已知现状；本任务只检测并报告，不顺手修改技能文件。
- 全量 `check.sh` 的 2 个失败为存量 S-474（`test_version_records.py` 版本漂移），未动，留 P6/T6-2；`kb_core+legacy` 单独执行 102 passed。
- 本机离线，检查/测试使用 `UV_NO_SYNC=1` 复用现有 venv；未改依赖。
- 下一步：**P1/T1-5 技能扩展数据与审计读写**（复用现有六张 `kbx_*` 表，补作用域读写、revision/digest、审计与迁移；不迁移/不删除 `kbx_writing_state`）。

## 证据

- 脚本与测试：`kb-next/tools/skill_catalog_check.py`、`kb-next/tests/product/test_skill_catalog_check.py`
- 真实运行：`catalog-report.txt`、`catalog-report.json`、`builtin-report.txt`、`user-report.json`、`exit-codes.txt`
- 缺陷注入：`defect_cases.py`、`defect-report.json`、`defect-summary.txt`
- 测试/静态：`test-t1-4.txt`、`test-skills-regression.txt`、`test-kbcore-legacy.txt`、`static-checks.txt`、`check.txt`
- 只读/运行态：`readonly.txt`、`runtime-check.txt`
- 开工/命令：`OPENING-CARD.md`、`commands.txt`
