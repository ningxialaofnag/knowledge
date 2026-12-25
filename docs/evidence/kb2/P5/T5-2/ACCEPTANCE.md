# T5-2 验收卡

**PASS。** 外部包统一验收已覆盖规范/目录体检、样例、许可、脚本、凭据、路径与大小，标准包、缺 description 改造、缺许可、脚本转插件、凭据/越界/超限拒绝、样例提示和卸载重装分支全部符合预期；包内脚本未执行、不可信包未安装、凭据值不进审计。T5-1 遗留的 **S-505 已修**：卸载清理当前索引、保留版本历史，旧残留可自动清理，真实 dev 已走通安装→卸载→重装。临时探针 **10/10 PASS**，定向 **70 passed**、相关 **133 passed**、全量 **1178+103 passed**；生产未部署、未重启、未改数据。

## 验收项

| 验收项 | 结果 | 证据 |
|---|---|---|
| 统一规范校验 | PASS：安装前按同一套 `SKILL.md`/frontmatter、下载/解包、路径、条目/单文件/正文、许可、脚本、凭据规则处理；目录体检与安装分析都补了凭据扫描和 `tests` 样例定位。 | [探针报告](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/acceptance-report.json>)、[目录体检结果](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/catalog-builtin-require-samples.json>) |
| 目录体检/样例 | PASS：真实 `builtin/skills` 19 包，**0 错误 / 0 待确认 / 16 提示**（`legacy_kind` 4、`sample_missing` 12），退出 0；缺样例只提示不拒绝外部包。 | [catalog-builtin-require-samples.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/catalog-builtin-require-samples.json>) |
| 标准包 | PASS：标准纯文本包自动分支安装成功，`tests` 样例可定位（`tests/case.md`，1 份），写 `skill.install.acceptance`。 | [探针报告 case 1](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/acceptance-report.json>) |
| 非标准包（缺 description） | PASS：自动分支只返回 `needs_transform` 与改造预览，确认改造后才安装；原正文与许可保留，改动仅补 description。 | [探针报告 case 2](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/acceptance-report.json>) |
| 有脚本包 | PASS：自动分支返回 `plugin_required`、`auto_executed=false`，未安装；探针中的脚本标记文件不存在，确认没有执行包内脚本。 | [探针报告 case 3](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/acceptance-report.json>) |
| 缺许可包 | PASS：自动分支先返回 `needs_license_confirmation` 且不安装；用户确认本地自用后才安装，许可保持未声明，不补写。 | [探针报告 case 4](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/acceptance-report.json>) |
| 不可信包不自动装 | PASS：凭据命中 `credential_detected`、越界路径 `path_escape`、条目超限 `too_many_entries`、单文件超限 `too_large`，均在自动分支拒绝且未写入技能；审计不记录密钥和 URL query。 | [探针报告 case 5–8](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/acceptance-report.json>) |
| 审计完整 | PASS：成功有 `skill.install.url` + `skill.install.acceptance`；拒绝有 `skill.install.rejected`；待确认/转插件有 `skill.install.branch`；改造成 `skill.transform.preview/install`；卸载有 `skill.uninstall.cleanup`。成功详情包含字段、许可、凭据/路径/大小/脚本检查、样例状态与安装审计 id。 | [探针报告](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/acceptance-report.json>)、[T5-1 dev 状态](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/dev/state-after-first-install.json>)、[真实卸载状态](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/dev/state-after-final-uninstall.json>) |
| S-505 生命周期 | PASS：`SkillMetaStore.forget_installed` 清理 `kbx_skill_meta`/`install`/`alias`，保留 `kbx_skill_version` 历史；安装时清理目录外遗留索引；`ExtensionCenter.uninstall_skill` 接入。探针安装→卸载→重装 `PASS`。 | [探针报告 case 10](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/acceptance-report.json>)、[卸载响应](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/dev/uninstall-first.json>) |
| 真实 dev 生命周期 | PASS：T5-1 数据副本初始 **23** 条、`find-skills` 有陈旧元数据；重装触发 `stale_metadata_cleanup` 成功（审计 57），目录 24 条；卸载后 23 条、meta/install/alias 各 0、版本历史 1 条（审计 61）；再次安装成功（审计 62–64）；收尾卸载恢复 23 条（审计 65）。 | [初始状态](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/dev/state-before.json>)、[首次安装](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/dev/install-first.json>)、[卸载后](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/dev/state-after-uninstall.json>)、[重装后](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/dev/state-after-reinstall.json>)、[收尾卸载](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/dev/state-after-final-uninstall.json>) |
| 测试与回归 | PASS：T5-2 定向 **70 passed**；相关链 **133 passed**；全量 `check.sh` **EXIT=0**（product/native **1178 passed**、kb_core/legacy **103 passed**）。 | [tests-t5-2.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/tests-t5-2.txt>)、[tests-related.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/tests-related.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/check-full.txt>) |
| 生产边界 | PASS：生产仍 **22** 条技能、无 `find-skills`；`kbx_skill_meta/install/version/alias` 各 22、`kbx_audit_log` 52，与 T5-1 基线一致；四服务 active，`kb-next` MainPID **863785**、启动 **2026-12-24 21:35:07**、版本 **1.6.6**、`/healthz` ok；dev 18765 未监听。 | [production/state.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/production/state.json>)、[production/state.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/production/state.txt>)、[production/skills.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/production/skills.json>) |

## 实现要点

- [skill_meta.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skill_meta.py>)：新增 `default_skill_meta_db_path()` 与 `SkillMetaStore.forget_installed()`；只删除当前索引、安装状态和该技能别名，版本历史只增不删，并写 `skill.uninstall.cleanup` 审计。
- [extensions.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/extensions.py>)：卸载在删除 SkillStore 记录后清理 `kbx_skill_*` 当前索引；若目录中已无该技能但存在陈旧元数据，可按名称幂等清理。
- [skill_install.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skill_install.py>)：URL 安装分析增加样例状态/警告；安装前清理目录外陈旧索引；成功写验收审计，自动分支写 branch 审计，拒绝写 rejected 审计（URL 去 query/fragment，不落凭据值）；改造预览也带样例状态与审计。
- [skill_catalog_check.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tools/skill_catalog_check.py>)：新增凭据扫描（`credential_detected`，SK-09）、`tests` 样例定位（`sample_missing`，SK-07）、`--require-samples` 与样例报告字段；不写技能文件。
- 测试：[test_skill_meta.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_skill_meta.py>)、[test_skill_install.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_skill_install.py>)、[test_skill_catalog_check.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_skill_catalog_check.py>) 增补 S-505、陈旧残留、拒绝/分支审计、样例与凭据用例。

## 缺陷

- **S-505 已修（T5-2）**：旧卸载只删 SkillStore，当前索引残留导致同名重装 `revision_conflict`。修法与真实/dev 证据见上；已在 [ISSUES.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/ISSUES.md>) 更新为已修。
- **S-507 未修（仅登记）**：T5-2 未改界面，但按流程运行当前 `tools/ui/audit.py --quick` 时，2.0 页面与巡检选择器存在既有不一致（`writing_skill_options` 查找 `data-id`，当前技能行用 `data-pick`；docs 标题期望“文档库”，当前为“文档管理”；dev 有 2 个设置页超时）。属全量 UI 验收工具同步，留 P6/T6-1 统一处理，不阻断 T5-2；`settings-agent_ext` 页相关巡检 PASS。见 [ISSUES.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/ISSUES.md>) 与 [ui-audit-quick-dev.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/ui-audit-quick-dev.txt>)。

## 边界

- 真实网络安装/卸载只在隔离 dev 18765（T5-1 数据副本 `kb-next-dev/kb-root/data/product`）执行；收尾后 23 条、无 `find-skills`、旧残留索引已清除；dev 已停。
- **生产未部署、未重启、未改数据**；`/api/version` 的 commit 随工作树 HEAD，不代表生产已加载；生产 MainPID/启动时间/技能计数见 production/state.json。
- 未改正式公文 A1–A8 主链路，未新增服务/端口/角色/表，未新造市场/后台；未改已有 22 条技能正文。
- 未补 19 个既有 builtin 包中的 12 个缺样例提示；它们是提示不阻断外部包验收，T5-3 新增核心包按要求必须带样例。

## 下一步

**P5/T5-3 补充核心文种与领域包**：按现有 13 与真实需要补论文/技术规范/技术文档/小说/诗歌等，每个包带样例、独立安装/改名/启停/卸载，目录体检 0 错误；不改已有包 id。S-507 留 P6/T6-1；S-483 仍在。
