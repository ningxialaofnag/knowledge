# T1-7 验收卡

- 任务：P1 / T1-7 自动安装、脚本/插件分支与改造器
- 验收时间：2026-12-24 18:56 CST
- 实现提交：`858bda1`
- 实现闭环：☑ 开工卡　☑ 自动安装开关　☑ 许可确认　☑ 脚本/插件分支　☑ 改造器　☑ 测试　☑ 已提交并部署
- 验收闭环：☑ 逐项 PASS　☑ HANDOFF 已更新　☑ 看板/Timeline 已更新

## 结论

**PASS。** 标准纯文本技能在自动安装开启时直接安装并写审计；关闭后不下载、不安装。缺许可先返回 `license_missing`，用户确认本地自用后才安装，不补写许可、不加 LICENSE；含脚本/可执行文件只给 `.lbpkg` 插件安装入口，不自动执行。缺 description 的纯文本包生成改造预览，保留原文件/原正文/原署名、只补 description 并标注“由智能体补写”，改动清单保存后才可确认安装；不安全改造会停下。T1-8 可以开始。

## 逐项结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| 自动安装开关 | PASS：默认开；`write_settings(auto_install=false)` 后自动分支不下载、不安装，返回 `auto_install_disabled`；设置变更写 `skill_settings` 审计 | `verify.json`；`test-t1-7.txt` |
| 标准纯文本自动装 | PASS：开启时自动安装 `verify-standard`，无需重启出现在目录，写 `skill.install.url` 审计 | `verify.json`；`test-t1-7.txt` |
| 缺许可确认 | PASS：先返回 `needs_license_confirmation`，不安装；`confirm_local_use=true` 后安装 `verify-license`，`license_declared=false`、无 LICENSE、无伪造许可，追加 `skill.license.local_use_confirmed` 审计 | `verify.json`；`test-t1-7.txt` |
| 脚本/可执行分支 | PASS：返回 `decision=plugin_required`、`branch=plugin`、`auto_executed=false` 与 `.lbpkg` 插件上传入口；包未安装、脚本未执行（标记文件不存在）；显式安装仍返回 `script_requires_confirm` | `verify.json`；`test-t1-7.txt` |
| 改造器预览 | PASS：缺 description 时只生成预览，不安装；保存 `original.zip`、`transformed.zip`、`manifest.json`；`changes` 明确列出补写 description，值为“由智能体补写：…”，正文原样、`notes.txt` 保留；不补 LICENSE | `verify.json`；`test-t1-7.txt` |
| 改造后确认安装 | PASS：调用改造安装接口后才安装；审计包含 `skill.transform.preview` 与 `skill.transform.install` | `verify.json`；`test-t1-7.txt` |
| 缺许可 + 改造 | PASS：改造预览保留 `license_missing`，无确认安装被 `license_missing` 拒绝；确认本地自用后安装且仍无 LICENSE | `test-t1-7.txt` |
| 无法安全改造 | PASS：缺少合法 name 时 `invalid_package` 停下，不创建改造目录、不安装 | `test-t1-7.txt` |
| 对话自动分支 | PASS：安装路由直接调用自动分支并返回已安装说明，不依赖模型；自动关闭时只提示入口；缺许可/插件/改造分支给出对应可操作说明 | `test-t1-7.txt`（WebChat 集成用例） |
| 接口与旧行为 | PASS：新增技能设置 GET/POST、改造预览、改造确认安装；`install-url` 支持 `confirm_local_use`；旧上传、旧工具、旧安装接口回归通过 | `test-related.txt`；`api/production-readonly-checks.txt` |
| 生产只读 | PASS：只读 API 前后七表计数与行哈希相同：22/22/22/22/0/52/5，`install.license` 非空仍 8，`max audit` 52；设置读取为默认 `auto_install=true`；非法确认类型、空设置体、HTTP 改造链接均 400；生产未安装/未写技能数据 | `production-before.json`、`production-after.json`、`production-compare.txt`、`api/production-readonly-checks.txt` |
| 测试与静态 | PASS：T1-7 定向 **10 passed**；相关 8 文件 **131 passed**；product/native **1002 passed、2 failed**（仅存量 S-474）；kb_core+legacy **102 passed**；ruff/compileall/no_flask/no_cloud/diff-check 通过 | `test-t1-7.txt`、`test-related.txt`、`check-full.txt`、`test-kbcore-legacy.txt`、`static-checks.txt` |
| 界面巡检 | PASS：`tools/ui/audit.py --quick` **FAIL: 0**；本任务无页面模板改动 | `ui-audit.txt` |
| 运行态 | PASS：四服务 active；`/api/version` 1.6.6、commit `858bda1`；`/healthz` ok；`/api/product/settings/extensions/skills/settings` 可用 | `runtime-check.txt` |

## 实现摘要

- [skill_install.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skill_install.py>)：新增设置读写、`auto_install_url`、缺许可确认安装、脚本插件分支、改造预览/确认安装；改造产物保存在 `LANGBOT_DATA_ROOT/product/skill_transforms/<id>/`。
- [extensions_api.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/settings/extensions_api.py>)：新增 `GET/POST .../skills/settings`、`POST .../skills/transform`、`POST .../skills/transforms/<id>/install`，`install-url` 支持 `confirm_local_use`。
- [webchat.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/webchat.py>)：`install` 路由直接走自动分支并给出可操作回复；不会绕过用户确认或把脚本当纯技能。
- [extensions.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/extensions.py>)：本地自用确认时保留缺许可事实，不再凭空添加 LICENSE；标准路径保持原行为。
- [skill_meta.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skill_meta.py>)：新增公共 `record_audit`，记录改造前后、变化清单与确认行为。
- [router.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/router.py>)：用户只发 `zip`/`SKILL.md` 技能包链接也按安装处理；带说明文字的链接仍交给聊天判断。

## 残余 / 后续

- 设置页按钮和确认交互由 T1-9 接入；本任务先提供并验证 API、服务与对话/工具分支。
- 对话自动分支遇到缺许可、改造、插件分支时只给指引，不自动装；确认动作目前由设置 API 或对话工具提供。
- 中文命名、改名、别名和“以后不再问”属 T1-8；P1 兼容阶段门属 T1-10。
- 存量 S-474、S-483 不属本任务，保留。

## 证据

- 开工卡：[OPENING-CARD.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-7/OPENING-CARD.md>)
- 隔离验证：[verify_t1_7.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-7/verify_t1_7.py>)、[verify.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-7/verify.json>)
- 定向/相关/全量：[test-t1-7.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-7/test-t1-7.txt>)、[test-related.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-7/test-related.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-7/check-full.txt>)、[test-kbcore-legacy.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-7/test-kbcore-legacy.txt>)
- 生产只读：[production-before.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-7/production-before.json>)、[production-after.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-7/production-after.json>)、[production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-7/production-compare.txt>)、[production-readonly-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-7/api/production-readonly-checks.txt>)
- 静态/巡检/运行态：[static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-7/static-checks.txt>)、[ui-audit.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-7/ui-audit.txt>)、[runtime-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-7/runtime-check.txt>)
