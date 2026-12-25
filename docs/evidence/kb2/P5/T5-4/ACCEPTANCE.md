# T5-4 验收卡

**PASS。** 新技能包安装后在同一进程内进入技能目录、路由候选、自动/手动选择和写作调用，无需改路由或主流程代码，也无需重启；真实 dev 安装 `find-skills` 时进程未重启，`find-skills` 立即出现在技能列表和路由候选；新包的 `route_plan` 可在 390/1440 两档真实确认卡中显示。定向 **2 passed**、相关链 **138 passed**、全量 `check.sh` **EXIT=0（1185 passed + 103 passed）**；产品代码 0 改动，生产 22 条技能未动。

## 验收项

| 验收项 | 结果 | 证据 |
|---|---|---|
| 安装后不重启即进入目录 | PASS：URL 安装 `ext-route-demo` 后，同一 `ProductSkillService` 立即读到该技能（source=external、kind=writing、display_name=星际探险写作）；`restart_required=false`，SkillManager reload 已完成，未重建服务或进程。 | [集成测试](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_skill_route_install_chain.py>)、[测试结果](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/tests-t5-4.txt>)、[链路探针输出](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/route-options.json>) |
| 安装后不重启即被自动路由 | PASS：`route()` 直接命中 `ext-route-demo`，`writing-task` 同时入选，`source=rule`、`path=fast_rule`、`missing=[]`；package 的 `compatible_with` 让新包与既有任务包组合。模糊文体时新包进入模型候选并由模型选中（`source=model`、`path=mixed`）。 | [自动 route_plan](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/route-plan.json>)、[测试结果](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/tests-t5-4.txt>) |
| 手动选择不被覆盖 | PASS：`explicit=['ext-route-demo']`、`allow_auto=False` 得到仅该包的计划，`source=user`、`path=manual`；`validate_explicit` 无问题；确认前候选含该包。 | [手动 route_plan](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/manual-plan.json>)、[测试结果](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/tests-t5-4.txt>) |
| 列表/确认卡可见 | PASS：`options()` 含 `ext-route-demo`；真实静态页面渲染新包 route_plan，390x844 / 1440x900 均显示“星际探险写作”、任务包“写作”和“文体 id 命中”理由，候选列表含新包，无横向溢出、0 控制台错误。 | [UI 探针](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/ui-probe.json>)、[390 截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/shots/390x844-new-package-confirm.png>)、[1440 截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/shots/1440x900-new-package-confirm.png>) |
| 调用链生效 | PASS：`ProductSkillPreloader.prepare` 按 route_plan 注入新包正文；`ProductWritingService.prepare_case` 记录 `skill_injection.source=route_plan`、冻结目录快照和 `ext-route-demo`；输入快照含新包 revision/digest。 | [注入结果](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/prepared-injection.json>)、[测试结果](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/tests-t5-4.txt>) |
| 真实 dev：新包不重启接入 | PASS：安装前 `/api/skills` 24 条、路由候选 22 条且无 `find-skills`；真实 URL 安装后 `/api/skills` 25 条、候选 23 条且 `find-skills` 在列表中；`restart_required=false`；dev PID 仍为 **1228608**、启动时间仍为 **2026-12-25 03:50:56**。 | [安装前技能](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/dev-skills-before.json>)、[安装前候选](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/dev/route-options-before.json>)、[安装结果](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/dev/install-find-skills.json>)、[安装后技能](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/dev/skills-after.json>)、[安装后候选](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/dev/route-options-after.json>) |
| 搜索/安装/选择/调用全链路 | PASS：检索与确认安装沿用 T5-1/T5-2 已验收链路；本任务新增真实安装→目录→自动/手动路由→确认卡→注入→prepare_case 集成用例 2 个，均在同进程完成。 | [T5-4 测试](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/tests-t5-4.txt>) |
| 回归与边界 | PASS：定向 **2 passed**、相关链 **138 passed**；全量 `check.sh` **EXIT=0**（product/native **1185 passed**、kb_core/legacy **103 passed**）。本轮产品代码 0 改动；未改 A1–A8 主链路、未新增服务/端口/表。 | [相关链](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/tests-related.txt>)、[全量](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/check-full.txt>) |
| 生产未动 | PASS：生产技能仍 **22** 条，无 `find-skills`/`ext-route-demo`；`kb-next` MainPID **863785**、启动 **2026-12-24 21:35:07**、版本 **1.6.6**；本轮未部署、未重启、未改生产数据。 | [生产状态](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/production/state.json>)、[生产技能](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/production/skills.json>) |

## 接入契约

- 新包按《通用技能包兼容规范》在 `SKILL.md` 声明 `kind`（`writing`/`domain`/`task`）、名称、描述、触发词、任务和版本；要与既有任务包组合时声明 `compatible_with`（如 `writing-task` 及各任务包）。
- 路由与写作用数据驱动：安装/确认后读取同一技能仓库；不需要为新包修改 `writing_route.py`、`writing_prep.py`、A1–A8 或 Web 壳。
- 现有 `excludes`/`compatible_with` 规则未改；不通过 `compatible_with` 的新包仍可被目录和手动选择，但不会与任务包硬拼（按既有冲突规则记录，便于用户确认）。

## 边界

- 真实安装/卸载只在隔离 dev（18765，T5-3 数据副本）执行；收尾后 dev 保留 `find-skills` 安装态，生产不受影响，dev 服务随后停止。
- 生产只读、未部署、未重启、未改数据；未新增服务/端口/角色/表；未推镜像、未打正式包。
- S-507 留 P6/T6-1；S-483 仍在。

## 下一步

P5 阶段门已过。下一步进入 **P6/T6-1 整座中枢 2.0 全量验收**；先写 T6-1 开工卡，再按执行计划做全量回归、数据前后对照、多档 UI 巡检和四服务/端口核对。
