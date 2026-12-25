# T1-9 验收卡

- 任务：P1 / T1-9 技能管理接口与设置页
- 验收时间：2026-12-24 19:37 CST
- 实现提交：`b1a49f8`（管理接口与设置页）、`1e41d41`（列表精简/候选链接）
- 实现闭环：☑ 开工卡　☑ 设置接口　☑ 设置页　☑ 候选搜索　☑ 改名/启停　☑ 测试　☑ 已提交并部署
- 验收闭环：☑ 逐项 PASS　☑ HANDOFF 已更新　☑ 看板/Timeline 已更新

## 结论

**PASS。** 系统设置“插件与技能”的既有技能卡已增强：显示中文名、用途、来源、许可、版本、启停、适用/不适用与命名字段；支持 URL 安装、候选搜索、采纳建议名、改名、启停、卸载，内置不可卸载，旧插件/zip 上传与许可证入口保留。六档页面巡检 0 报错/0 横向溢出；URL 安装、缺许可本地自用确认、格式改造确认通过 Playwright 拦截 API 实测。T1-10 可以开始。

## 逐项结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| 扩展中心快照字段 | PASS：生产快照 22 条技能含 `purpose/license/version/enabled/name_confirmed/suggested_name`，并返回 `skill_settings={auto_install:true,ask_name:true}` | `api/extensions-after.json`；`test-t1-9.txt` |
| 技能列表展示 | PASS：中文名、来源/类型/许可/版本、用途、适用/不适用、启停状态与操作；22 条在 320/390/768/1024/1440/1920 六档正常显示 | `ui-probe.txt`；`ui/*-agent-ext*.png` |
| URL 安装与确认 | PASS：缺许可时弹确认，确认后带 `confirm_local_use=true` 重试；缺 description 时走改造预览、确认改动后调用改造安装；两段流程状态均显示已安装与建议名 | `ui/install-flow.json`；`install_ui_probe.py` |
| 候选搜索 | PASS：复用现有必应检索，生产实测返回 8 条；只列结果，不自动安装；直链提供安装按钮，非直链提供安全外链“打开链接” | `api/search-candidates.json`、`ui/search-live.json` |
| 采纳/改名 | PASS：确认建议名与手工改名走 T1-8 API，只改展示名/别名；冲突返回备选；底层 id/正文/revision 不变 | `test-t1-9.txt`；T1-8 证据 |
| 启停 | PASS：`set_enabled` 改目录 enabled 并写 `skill_toggle` 审计；停用后目录/路由选择不再选中，启用后恢复 | `test-t1-9.txt` |
| 内置不可卸载 | PASS：内置技能行无卸载按钮并显示“内置不可卸载”；外部可卸载入口保留 | `ui-probe.txt`；`test-t1-9.txt` |
| 旧入口保留 | PASS：插件 `.lbpkg` 上传、技能 `.zip` 上传、许可证与第三方清单入口仍可用 | `ui/old-entry.json` |
| 旧接口/字段 | PASS：`/api/skills` 仍 22 条，id/名称与 T1-8 部署后逐条一致，旧字段保留；新增命名/别名/适用字段 | `api/skills-compare.txt`；`test-related.txt` |
| 生产只读 | PASS：T1-9 部署前后七表计数与行哈希不变（22/22/22/22/0/52/5，许可非空 8，max audit 52）；未在生产执行安装/改名/启停 | `production-compare.txt`、`api/extensions-after.json`、`api/production-readonly-checks.txt` |
| 测试与静态 | PASS：T1-9 定向 **4 passed**；相关 12 文件 **160 passed**；product/native **1012 passed、2 failed**（仅存量 S-474）；kb_core+legacy **102 passed**；ruff/compileall/node --check/no_flask/no_cloud/diff-check 通过 | `test-t1-9.txt`、`test-related.txt`、`check-full.txt`、`test-kbcore-legacy.txt`、`static-checks.txt` |
| UI 巡检 | PASS：`tools/ui/audit.py --quick` **FAIL:0**；自定义六档巡检 0 横向溢出/0 控制台错误/22 行/关键控件齐全 | `ui-audit.txt`、`ui-probe.txt` |
| 运行态 | PASS：四服务 active、`/healthz` ok；运行接口 HEAD 为当时仓库 HEAD（自动快照 `64327ba`），T1-9 代码提交为 `b1a49f8`/`1e41d41` | `runtime-check.txt` |

## 实现摘要

- [skill_search.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skill_search.py>)：复用 `kb_core` 必应检索，返回标题/链接/摘要与直链标记；网络失败返回 `network_unavailable`，不编造候选。
- [extensions_api.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/settings/extensions_api.py>)：新增候选搜索与技能启停 API；命名/改名接口沿用 T1-8。
- [skill_naming.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skill_naming.py>)：目录覆盖加入 `enabled`；`set_enabled` 写审计后刷新目录。
- [extensions.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/extensions.py>)：快照补许可/版本/用途/适用/命名字段与 `skill_settings`。
- [main.html](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/templates_user/main.html>)、[settings-agent.js](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/static_user/ui-v2/settings-agent.js>)：既有“技能”卡片内增加自动安装/不再询问、URL 安装、候选搜索、确认建议名、改名、启停；保留旧入口，不新增页面。

## 残余 / 后续

- 候选搜索复用现有必应 RSS，检索质量受引擎结果影响；很多查询返回非直链网页，界面明确标“打开链接”或“非直链”，只有 `https` 的 zip/SKILL.md 才可点“用此链接安装”。
- 生产未执行真实安装/改名/启停，避免污染现有 22 条；这些动作由隔离服务测试、API 测试与 Playwright 拦截 API 的 UI 流程覆盖。
- 自动安装/不再询问设置在本页可切换；`ask_name` 与自动安装行为由 T1-7/T1-8 的服务层保证。
- 存量 S-474、S-483 不属本任务，保留。

## 证据

- 开工卡：[OPENING-CARD.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/OPENING-CARD.md>)
- 测试/静态：[test-t1-9.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/test-t1-9.txt>)、[test-related.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/test-related.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/check-full.txt>)、[test-kbcore-legacy.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/test-kbcore-legacy.txt>)、[static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/static-checks.txt>)
- 页面实测：[ui-audit.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/ui-audit.txt>)、[ui-probe.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/ui-probe.txt>)、[ui-probe.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/ui_probe.py>)、[install-flow.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/ui/install-flow.json>)、[search-live.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/ui/search-live.json>)、[old-entry.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/ui/old-entry.json>)
- 生产只读：[extensions-after.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/api/extensions-after.json>)、[search-candidates.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/api/search-candidates.json>)、[skills-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/api/skills-compare.txt>)、[production-after.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/production-after.json>)、[production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/production-compare.txt>)
- 运行态：[runtime-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-9/runtime-check.txt>)
