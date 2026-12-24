# T2-4 验收卡

**PASS。** A1 访谈完成后、进入 A2/A3 之前调用路由一次，`route_plan` 落 `writing_prep` 并推 SSE；现有确认卡展示将用技能、理由、置信、缺失、未启用及启用入口、兜底与冲突；确认前可按角色增删改，确认时冻结快照并拒绝后续调整；刷新/历史可恢复；旧会话没有 `route_plan` 时仍走旧流程，不自动补包。真实链路另发现并修复 **S-486**（领域包与任务包被兼容性误判互斥）。

## 实现

- [writing_prep.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_prep.py>)：A1 完成且轮数门过后 `_build_route_plan()`；持久化 `route_plan/skills/route_version`；`view()` 返回；`confirm()` 写入 `frozen/frozen_at`；`adjust_route()` 只在 `awaiting_confirm` 接受按角色列表重建（`allow_auto=False`，不调模型），未知/停用/冲突拒绝；路由异常降级为默认写作档案兜底，不阻断旧流程；继续修改需求时清掉过期路由。
- [writing_route.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_route.py>)：新增 `allow_auto=False`（确认前手动调整，不跑规则、不调模型）、`options()`（候选，含已停用项）、`tools_needed`；`_pair_incompatibility` 改为任一方 `compatible_with` 明确列出另一方即可组合（仍保留双方都不含对方的冲突与 `excludes`）。
- [webchat.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/webchat.py>)：转发 SSE `route_plan`/中间 `writing_prep`；新增 `GET /api/chat/prep/route/options`、`POST /api/chat/prep/route`；确认后的运行准备载荷带 `route_plan/skills/route_version`；T2-5 的请求 `skills` 未动。
- [writing.html](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/templates_user/writing.html>)：确认条内展示技能全部选中项（角色/名称/置信/理由）、缺失、未启用+启用按钮、冲突、兜底；新增“调整技能”内联编辑（按角色下拉，可移除/替换/添加），保存/启用后即时渲染；旧会话无 `route_plan` 不显示调整入口。

## 验收结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| A1 后调用、不另调解释模型 | 真实会话 `f1bb43e9…` 第 1 轮 9.68s 停在访谈；第 2 轮 16.92s 到 `awaiting_confirm`，`route_plan` 事件恰 1 次（初次返回缺领域，按下一行 S-486 修复后“继续修改”19.35s 重算）；最终 `path=fast_rule`、`model.status=not_called`、`route_ms=314`。解释来自路由字段，无额外模型调用。 | [real-e2e.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/real/real-e2e.json>)、[real-continue.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/real/real-continue.json>) |
| 确认卡字段 | 390/1440 真实页显示：公文写作 100% / 安全环保专家 100% / 写作 95% 与各自理由；模拟状态还覆盖缺失任务、未启用领域+启用按钮、默认档案兜底；集成/刷新前后名称一致。 | [真实 1440 截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/real/ui/1440x900-real-route.png>)、[真实 390 截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/real/ui/390x844-real-route.png>)、[UI probe](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/ui-probe.txt>) |
| `route_plan` 落库/刷新恢复 | 真实 history 的 `prep.route_plan` 与内存一致；真实页刷新后卡继续显示 3 个技能；旧 28 条写作准备行逐字不变，新增 1 条测试会话 `with_route_plan`。 | [ui-probe.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/real/ui-probe.json>)、[production compare](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/production-compare.txt>) |
| 确认前可增删改 | 真实 API：删除领域→仅文体+任务；替换文体为论文并加回领域→三包；恢复原三包；未知与停用包返回 400，状态不变，全程未确认、未调模型。页面：启用未启用项→打开编辑→替换/添加→保存→再次打开删除→保存，390/1440 均命中预期请求与卡面。 | [real-adjust.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/real/real-adjust.json>)、[编辑态截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/ui/390x844-route-editor.png>)、[调整后截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/ui/390x844-route-adjusted.png>) |
| 确认后冻结、不重算 | `confirm()` 写 `frozen=true/frozen_at`，确认后 `adjust_route()` 拒绝；确认前后路由调用次数不变；旧会话无 `route_plan` 不自动补。真实生产未执行确认，避免启动写作生成额外成稿；冻结路径由定向用例覆盖。 | [test-t2-4.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/test-t2-4.txt>) |
| 手机/桌面可见与布局 | 确认卡 6 档（320/390/768/1024/1440/1920）全 PASS、0 横向溢出、0 控制台错误；编辑态 390/1440 可操作；整站 UI 巡检 **136 项 ok / `FAIL: 0`**。 | [ui-probe.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/ui-probe.json>)、[ui-audit.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/ui-audit.txt>) |
| S-486 真实目录回归 | 修复后真实 22 条目录 + 该会话真实 `need_brief`：`gongwen/ehs-expert/writing-task` 三包、`missing=[]`、`conflicts=[]`、`fast_rule`、模型未调用；修前该会话丢领域包（S-486 已登记）。 | [real-catalog-probe.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/real/real-catalog-probe.json>) |
| 测试/静态 | T2-4 定向 **4 passed**；相关 6 文件 **84 passed**；`check.sh` **exit 0**（product/native **1054 passed**、kb_core+legacy **102 passed**）；ruff/compileall/no_flask/no_cloud/node --check 全过；种子目录无改动。 | [check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/check-full.txt>)、[static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/static-checks.txt>)、[test-related.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/test-related.txt>) |
| 生产只读/运行态 | 技能七表计数与行哈希前后完全一致（meta/install/version/alias 各 22、settings 0、audit 52、writing_state 5）；许可非空 8、max audit 52 不变；三条写前角色提示词版本/SHA 不变；未写 `kbx_*`。四服务 active、`/api/version` 1.6.6、commit `27ed71e`、`/healthz` ok；无 `writing_route`/`writing_prep` traceback。 | [production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/production-compare.txt>)、[runtime-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/runtime-check.txt>) |

## 数据与运行变化

- 生产只新增 1 条测试会话：`f1bb43e9-42c8-445b-b495-5b17f5048c24`（标题“T2-4 真实确认卡”），当前 `awaiting_confirm`、`route_plan` 三包；未确认、未启动成稿。
- 技能七表、`kbx_writing_state`、已有 28 条写作准备会话均未改；三条写前提示词与修复前相同。
- 未新增服务、端口、表或 schema；未交付新镜像/安装包（按既定边界）。

## 提交

- 实现：`48e43ea`（T2-4：确认卡与 route_plan 持久化）。
- 真实链路缺陷修复：`27ed71e`（S-486：修复领域包与任务包的兼容性误判；`Issue: ISSUES#S-486`）。
- 证据/交接：见本目录与当前 HANDOFF；`git tag` 收工点见 HANDOFF。
- 说明：实现提交正文曾把定向用例数写成 5，实际该提交新增定向用例 4 个，以本卡 4/84/1054 为准；功能与证据不受影响。

## 残余（不属于 T2-4）

- T2-5：请求 `skills`、输入条自动/手动多选；T2-6：已写正文后的切换确认与旧版本保留。当前 `route_plan` 只展示/持久化，A4–A8 的实际多技能注入与工具授权仍留 T3-1/T3-4。
- S-483（git 私有更新 ref 损坏）仍在，未在 T2-4 范围内修。
- 真实测试会话保留在“最近对话”供复查；用户可自行删除/忽略。
