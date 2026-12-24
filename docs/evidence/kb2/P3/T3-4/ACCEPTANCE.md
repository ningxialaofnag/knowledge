# T3-4 验收卡

**PASS。** 扩展中心已增加与对话挂接分开的写作授权；写作运行时按角色收敛，只把本次 `route_plan` 声明且已安装/启用/已授权/权限已确认/运行时存在的插件工具加入 A3–A7，A1/A2/A8 不开放插件工具。工具与技能版本在运行前冻结并写入 case；插件工具调用与拒绝决策写 `kbx_audit_log`。

## 实现

- 新增 [writing_tools.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_tools.py>)：角色策略（A3–A7 开放，A1/A2/A8 阻断）、`requires_tools` 按技能角色读取、插件运行态快照、逐角色工具收敛、拒绝原因与可操作提示、运行前工具快照。
- 新增 [writing_tool_audit.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_tool_audit.py>)：写作角色 ContextVar；`writing.tool.call`、`writing.tool.granted`、`writing.tool.denied` 写入现有 `kbx_audit_log`（`run_id` 用写前 `prep_id`）。
- [extensions.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/extensions.py>) 与 [extensions_api.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/settings/extensions_api.py>)：`attach` 支持 `role=writing`；只有插件启用且权限已确认才可授权；写作授权存 `product_settings.writing_tool_grants_json`，不读取/修改对话助手的 `allowed_tools`；卸载时撤销写作授权；扩展中心快照带 `writing_authorized`/`writing_effective`。
- [settings-agent.js](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/static_user/ui-v2/settings-agent.js>)：插件行新增“授权写作角色/取消写作授权”按钮与状态。
- [writing.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing.py>)：`_prepare_run_tools` 在 `validate_writing_skeleton` 之后、只对本次 graph 副本注入角色白名单内的插件工具，并写 case 的 `tool_snapshot`；A5/A6 并发审校从 case 工具快照取同一份授权；A3 走写前角色临时工具覆盖。
- [writing_prep.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_prep.py>)：A3 证据资料官按本次 `route_plan` 临时追加插件工具；A1/A2 保持只读；审计上下文只包裹该次调用。
- [toolmgr.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/provider/tools/toolmgr.py>)：插件工具实际调用成功/异常/取消都追加 `writing.tool.call`；非写作上下文不写。
- [writing_route.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_route.py>)：每个已选技能包在 `route_plan` 上携带 `requires_tools`，确认后冻结，运行期据此收敛。
- [schema.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/settings/schema.py>)、[store.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/settings/store.py>)、[FIELD-OWNERSHIP.md](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/docs/FIELD-OWNERSHIP.md>)：新增写作授权键与第 17 行字段归属，写入口唯一为扩展中心写作授权接口。
- 新增 [test_writing_tools.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_writing_tools.py>) 15 个用例；新增 [tool-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/tool-demo.json>) 演示。
- **未改** write 主图 A1–A8 节点/角色/门禁/两轮上限/打包；未改写前提示词；未新增表/服务/端口；未部署生产、未重启生产、未改生产数据。

## 验收项

| 验收项 | 结果 | 证据 |
|---|---|---|
| 写作授权与对话挂接分开 | `attach(role=chat)` 只改对话助手工具；`attach(role=writing)` 只写 `writing_tool_grants_json`；对话工具不会自动变成写作授权，反之亦然 | [test-t3-4.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/test-t3-4.txt>) |
| 角色策略 | A4/A5/A6/A7 可获声明且授权的插件工具；A3 在写前证据角色走同一策略；A1/A2/A8 一律 `role_blocked` | [tool-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/tool-demo.json>)、[test-t3-4.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/test-t3-4.txt>) |
| 只允许 `requires_tools` 声明的工具 | 未声明工具不授予；`route_plan` 逐包携带 `requires_tools`，旧计划退回 `tools_needed` | [test-t3-4.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/test-t3-4.txt>) |
| 未安装/未启用/权限待确认/未授权/运行时未连接 | 分别给出 `plugin_not_installed`、`plugin_disabled`、`permission_pending`、`not_authorized`、`plugin_runtime_unavailable` 拒绝原因与可操作提示 | [tool-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/tool-demo.json>)、[test-t3-4.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/test-t3-4.txt>) |
| 基础只读集 ∩ 插件工具 | 不是替换：节点原有 `allowed_tools` 保留并只追加通过的插件工具；A8 节点无插件工具 | [test-t3-4.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/test-t3-4.txt>) |
| 运行前冻结 | case 记录 `tool_snapshot`（角色工具、插件版本/digest、技能 revision/digest、拒绝项、策略与 runtime）；注入只发生在本次 graph 副本，持久化骨架未写回 | [test-t3-4.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/test-t3-4.txt>) |
| 工具调用审计 | 插件工具成功/异常/取消写 `writing.tool.call`；授权决策写 `writing.tool.granted`/`writing.tool.denied`；非插件工具不写 | [test-t3-4.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/test-t3-4.txt>) |
| 不绕门禁 | 注入在 `validate_writing_skeleton` 之后，只改运行副本；write 主图与 A5/A6 盲审、A8 终审、两轮上限不回归 | [test-t3-4.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/test-t3-4.txt>)、[test-p3-chain.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/test-p3-chain.txt>) |
| 定向/链/全量 | T3-4 定向 **15 passed**；写作/路由/扩展/设置相关链 **148 passed**；`check.sh` **EXIT=0**（product/native **1121 passed**、kb_core/legacy **102 passed**） | [test-t3-4.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/test-t3-4.txt>)、[test-p3-chain.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/test-p3-chain.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/check-full.txt>) |
| 静态与前端语法 | compileall、ruff、no_flask、no_cloud 全过；`node --check` 通过 | [static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/static-checks.txt>) |
| 生产只读 | 前后 `production-before/after.json` **IDENTICAL**；七表计数 22/22/22/22/0/52/5；四服务 active、版本 1.6.6、`/api/about` commit `cfd97ec`、`/healthz` ok；生产未部署本轮代码 | [production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-4/production/production-compare.txt>) |

## 说明

- 写作授权数据结构：`product_settings.writing_tool_grants_json = {插件 id: [授权时的工具名, ...]}`。授权时记录当时插件工具清单；插件升级新增的工具不会自动获得写作授权，需要重新授权。
- 运行期再按 `route_plan` 的 `requires_tools` 与本次实际技能角色声明做一次交集；不在技能声明中的已授权工具也不会注入。
- 插件权限以 `permission_status(...).pending_confirmation` 为准；权限未确认前不能开启写作授权。插件停用后保留授权，但运行期拒绝，UI 显示“已授权但插件停用”。
- 工具调用审计复用 `kbx_audit_log` 现有表，未新增表；`run_id` 为写前 `prep_id`，case 内 `tool_snapshot` 保留完整冻结口径。

## 残余（不属于 T3-4）

- T3-5 审校清单与领域包检索；T3-6 缺工具/缺插件界面提示与阶段闭环；T4 实测矩阵与整座中枢回归。
- S-483（git 私有更新 ref）仍在；真实测试会话 `f1bb43e9…`、`ed26f76c…` 仍待确认。
- 生产切换按计划留到 T6-3；本轮生产只读，不重启、不改版本。
