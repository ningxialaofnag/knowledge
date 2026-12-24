# T1-6 验收卡

- 任务：P1 / T1-6 URL 安装通道、入口分流与安全校验
- 验收时间：2026-12-24 18:41 CST
- 实现提交：`d4a5a87`
- 实现闭环：☑ 开工卡　☑ 安装/校验服务　☑ 入口分流　☑ 对话工具　☑ 测试　☑ 真实公网包　☑ 已提交
- 验收闭环：☑ 逐项 PASS　☑ HANDOFF 已更新　☑ 看板/Timeline 已更新

## 结论

**PASS。** 公网 HTTPS 链接可安装标准纯文本技能，下载/重定向/内网/体积/归档/凭据/许可与脚本分支均有具体错误码；安装复用产品技能仓库并写来源、许可、版本、sha256 与审计，成功后不重启即出现在目录。带安装意图的请求分流为 `install`，默认对话助手获得 `skill_install_url` 工具；旧 zip 上传仍以 `user` 来源工作。T1-7 可以开始。

## 逐项结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| 公网 HTTPS 标准包安装 | PASS：隔离数据目录用真实 GitHub 公开技能包安装；`source=external`、`source_kind=url`、MIT 许可、完整 URL、version、sha256/revision 与审计记录入副本；`installed_files=[create-skill]` | `verify.json`；`verify_t1_6.py` |
| 安装后无需重启 | PASS：`catalog(force=True)` 立即包含 `create-skill`，`manager_reloaded=true` | `verify.json` |
| 安全拒绝 | PASS：只接受公网 HTTPS；逐跳校验重定向；拒绝内网/回环；限制下载、解包、单文件、条目数与压缩比；拒绝越界路径/符号链接；拒绝未知归档/二进制；凭据扫描命中即拒绝 | `test_skill_install.py` 26 passed |
| 许可与脚本分支 | PASS：合法 SPDX/项目许可可装；缺许可与含脚本在 T1-6 返回待确认错误码，不按纯文本自动放行、不自动执行；脚本插件路径留 T1-7 | `test_skill_install.py`；`verify.json` |
| 错误体具体 | PASS：统一 `ok=false`、`error`、`code`，并给可操作说明 | `api/rejects.txt`；测试用例 |
| 入口分流 | PASS：技能安装 URL 识别为 `install`，不误判写作；普通写作请求仍走写作流程 | `test_skill_install.py`；`router.py` |
| 对话工具 | PASS：默认对话助手允许 `skill_install_url`；旧助手仅在默认工具未自定义时补入；生产助手工具数 27 且包含该工具 | `verify.json`；`production-after-tests.json` |
| 旧 zip 上传 | PASS：保留原上传入口与 `source=user` 语义；旧接口/字段回归通过 | 相关产品测试 84 passed；`test_skill_install.py` |
| 未写旧目录 | PASS：安装只走 `ProductSkillService`/`SkillRepository` 与 `kbx_*`，未创建/写入 `data/agent/skills` | `verify_t1_6.py`；`git status` |
| 生产端点拒绝与数据只读 | PASS：生产端点对 HTTP、`127.0.0.1`、空请求分别返回 400 及 `unsupported_scheme`/`private_network`/`invalid_url`；测试前后七表计数与行哈希一致，技能仍 22 条 | `api/rejects.txt`；`production-after-tests.json`；`production-skills.txt` |
| 测试与静态 | PASS：T1-6 定向 **26 passed**；相关技能 **84 passed**；product/native **992 passed、2 failed**（仅存量 S-474）；kb_core+legacy **102 passed**；ruff/compileall/no_flask/no_cloud/diff-check 通过 | `test-skill-install.txt`、`test-related.txt`、`check-full.txt`、`test-kbcore-legacy.txt`、`static-checks.txt` |
| 运行态 | PASS：四服务 active；`/api/version` 1.6.6、commit `d4a5a87`；`/healthz` ok；未新增服务/端口/表/schema | `runtime-check.txt`、`post-restart.json` |

## 实现摘要

- [skill_install.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skill_install.py>)：公网 HTTPS 下载与逐跳校验、大小/条目/压缩比限制、路径与符号链接防护、归档/正文解析、必需字段与许可校验、凭据扫描；安装复用 `ProductSkillService`/`SkillRepository`，写 `kbx_skill_*` 与 `kbx_audit_log`，成功后刷新目录与运行时，失败回滚。
- [extensions_api.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/settings/extensions_api.py>)：新增 `POST /api/product/settings/extensions/skills/install-url`，统一 JSON 错误体。
- [router.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/router.py>)：新增 `install` 路由类型，避免把带安装链接的请求当普通写作。
- [skill_tools.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/skill_tools.py>)：新增 `skill_install_url` 工具；默认助手加入工具清单。
- [test_skill_install.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_skill_install.py>)：覆盖标准包、内网/重定向/超限/越界/符号链接/凭据/缺许可/脚本/非法包、入口分流、旧上传、工具与无重启生效。

## 残余 / 后续

- 自动安装开关与纯文本自动装属 T1-7；本任务安装需要显式调用安装 API/工具。
- 脚本/可执行包在 T1-6 只做安全拒绝，插件安装/授权路径与改造器留 T1-7。
- 中文命名/别名、设置页、P1 阶段门依次留 T1-8/T1-9/T1-10。
- 存量 S-474、S-483 不属本任务，保留。

## 证据

- 开工卡：[OPENING-CARD.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-6/OPENING-CARD.md>)
- 真实公网包验证：[verify_t1_6.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-6/verify_t1_6.py>)、[verify.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-6/verify.json>)
- 生产端点/只读核对：[rejects.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-6/api/rejects.txt>)、[production-after-tests.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-6/production-after-tests.json>)、[production-skills.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-6/production-skills.txt>)
- 测试/静态/运行态：[test-skill-install.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-6/test-skill-install.txt>)、[test-related.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-6/test-related.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-6/check-full.txt>)、[test-kbcore-legacy.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-6/test-kbcore-legacy.txt>)、[static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-6/static-checks.txt>)、[runtime-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P1/T1-6/runtime-check.txt>)
