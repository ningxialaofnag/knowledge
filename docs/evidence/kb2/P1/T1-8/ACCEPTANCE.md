# T1-8 验收卡

- 任务：P1 / T1-8 中文命名、改名与别名
- 验收时间：2026-12-24 19:15 CST
- 实现提交：`1d05af3`（数据层自动快照）、`d134223`（功能）、`081e6f9`（改名展示持久化修正）
- 实现闭环：☑ 开工卡　☑ 中文建议名　☑ 改名/别名　☑ 重名备选　☑ ask_name 开关　☑ 测试　☑ 已提交并部署
- 验收闭环：☑ 逐项 PASS　☑ HANDOFF 已更新　☑ 看板/Timeline 已更新

## 结论

**PASS。** 英文展示名的技能安装后得到中文建议名、用途与适用/不适用，目录按建议名显示但标记未确认；采纳或改名只改展示名/别名，内部 id、正文和 revision 不变，旧名和英文名仍可解析；重名给备选；`ask_name=false` 时安装后直接采用建议名并写改名审计。T1-9 可以开始。

## 逐项结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| 中文建议名 | PASS：英文展示名 `Create Skill` 生成「创建技能」，用途走摘要/正文/中文兜底，适用/不适用按 kind 生成 | `verify.json`；`test-t1-8.txt` |
| 重名备选 | PASS：已有「创建技能」时建议为「创建技能（2）」，并给「创建技能（3）」等备选；改名冲突返回 `display_name_conflict` + 备选 | `verify.json`；`test-t1-8.txt` |
| 安装后目录显示 | PASS：技能 id 不变，目录展示建议名，`name_confirmed=false`；旧展示名保留在别名列表 | `verify.json` |
| 采纳/改名 | PASS：改名 API 只改 `kbx_skill_meta`/`kbx_skill_install`/`kbx_skill_alias` 与审计，`revision` 不变；返回旧名、新名、指定名与别名 | `verify.json`；`test-t1-8.txt` |
| 旧名仍可查 | PASS：改名后按旧英文名和新中文名都能解析到原 id；`/api/skills` 暴露 `aliases`、`name_confirmed`、`suggested_name`、用途与适用字段 | `verify.json` |
| 底层 id 不坏 | PASS：改名后 `create-skill` 仓库记录、目录键、直连 id 均不变；正文未改 | `verify.json`；`test-t1-8.txt` |
| 审计 | PASS：`skill.rename` 含 `old_display_name`/`new_display_name`、操作者与当前 revision/digest | `verify.json`；`test-t1-8.txt` |
| “以后不再问” | PASS：`ask_name=false` 安装后直接采用建议名，`name_confirmed=1`，写改名审计；缺省 `ask_name=true` 仍标记待确认 | `verify.json`；`test-t1-8.txt` |
| 设置/接口 | PASS：建议查询与改名 API 接入；改名接受 `display_name` 或 `accept_suggestion`；空请求 400、冲突 409 | `test-t1-8.txt`；`api/production-readonly-checks.txt` |
| 生产只读 | PASS：部署前后 `/api/skills` 仍 22 条，id/展示名逐条一致；七表计数与行哈希 22/22/22/22/0/52/5、许可非空 8、max audit 52 均不变；未执行改名 | `skills-compare.txt`、`production-before.json`、`production-after.json`、`production-compare.txt` |
| 测试与静态 | PASS：T1-8 定向 **6 passed**；相关 11 文件 **156 passed**；product/native **1008 passed、2 failed**（仅存量 S-474）；kb_core+legacy **102 passed**；ruff/compileall/no_flask/no_cloud/diff-check 通过 | `test-t1-8.txt`、`test-related.txt`、`check-full.txt`、`test-kbcore-legacy.txt`、`static-checks.txt` |
| 界面巡检 | PASS：`tools/ui/audit.py --quick` **FAIL: 0**；T1-8 没有改页面模板 | `ui-audit.txt` |
| 运行态 | PASS：四服务 active；`/api/version` 1.6.6、commit `081e6f9`；`/healthz` ok；生产命名查询返回「公文写作」且已确认 | `runtime-check.txt`、`api/naming-gongwen.json`、`api/production-readonly-checks.txt` |

## 实现摘要

- 新增 [skill_naming.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skill_naming.py>)：中文命名建议、查重/备选、用途/适用字段、命名服务、展示名覆盖、改名与设置接线。
- [skill_meta.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skill_meta.py>)：新增 `set_display_name`，只改 meta/install/alias 与审计，不改技能 id/正文/revision。
- [skills.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skills.py>)：目录应用展示名覆盖；技能 id、触发词、正文不变。
- [skill_install.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skill_install.py>)：安装时写中文建议/用途/适用字段；`ask_name=false` 时自动采纳；目录即时按建议名显示。
- [extensions_api.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/settings/extensions_api.py>)：新增命名查询与改名 API。
- [routes_shell.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/web_user/routes_shell.py>)：`/api/skills` 增加命名/别名/适用字段，`/api/skills/get` 支持旧名查询。
- [webchat.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/webchat.py>)：生产启动时加载展示名覆盖。

## 设计口径

- 改名是“用户展示偏好”，不改 SKILL.md、内部 `name`、正文或内容 revision；`kbx_skill_install.suggested_name` 和 `kbx_skill_alias` 保存用户命名，目录每次应用覆盖。
- 后续索引重建可能刷新 `meta.display_name`，命名加载优先取安装/改名时留下的 `suggested_name`，并用它作为命名与展示的首选来源。
- 重名检测覆盖其他技能的 id、展示名和别名；展示名/别名冲突不会静默覆盖。

## 残余 / 后续

- 设置页的建议名弹窗、采纳/改名按钮、用途/适用字段展示由 T1-9 接入；本任务已完成服务、API 和列表字段。
- 关键词命名是确定性兜底，不调用模型；包内有中文展示名/摘要时优先使用。
- 存量 S-474、S-483 不属本任务，保留。

## 证据

- 开工卡：[OPENING-CARD.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/OPENING-CARD.md>)
- 隔离验证：[verify_t1_8.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/verify_t1_8.py>)、[verify.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/verify.json>)
- 测试/静态/巡检：[test-t1-8.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/test-t1-8.txt>)、[test-related.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/test-related.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/check-full.txt>)、[test-kbcore-legacy.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/test-kbcore-legacy.txt>)、[static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/static-checks.txt>)、[ui-audit.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/ui-audit.txt>)
- 生产只读：[skills-before.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/api/skills-before.json>)、[skills-after.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/api/skills-after.json>)、[skills-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/skills-compare.txt>)、[production-before.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/production-before.json>)、[production-after.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/production-after.json>)、[production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/production-compare.txt>)
- 运行态：[runtime-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/runtime-check.txt>)、[naming-gongwen.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/api/naming-gongwen.json>)、[production-readonly-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-8/api/production-readonly-checks.txt>)
