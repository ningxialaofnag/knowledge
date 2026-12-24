# T3-6 验收卡

**PASS。** 缺技能包/缺工具/插件未启用/权限未确认/未授权/运行时不可达时，写作在调用模型前停下，给出可操作提示和“插件与技能 / 流程与角色”入口；A3 写前证据角色缺工具也在调用角色前停下；确认后停住会退回确认卡且不记成已写正文。论文文体 + 计算机领域包 + 宿主工具的确定性最小链路就绪，相关链、全量检查与组件级六档界面探针均通过。

## 实现

- 新增 [writing_readiness.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_readiness.py>)：汇总技能快照的 `missing/disabled/revision_unavailable` 与工具拒绝项；输出 `blocking/warning/ready`、每项原因、修复提示及结构化入口（插件类到 `系统设置#agent_ext`，宿主只读工具到 `系统设置#agent_flow`）；旧版本不可用回退当前版本只告警不拦。
- [writing.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing.py>)：新增 `ProductWritingReadinessError`；运行前技能/工具快照就绪检查，阻断时在 `execute_workflow` 之前抛错，不调用模型、不进入写作；工具准备异常转为未就绪，不再静默继续。
- [writing_prep.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_prep.py>)：A3 证据资料官在调用角色前检查所需工具，阻断时抛 `ProductWritingPrepReadinessError`；确认前记录可回滚状态，运行前停住时 `reopen_after_readiness` 退回 `awaiting_confirm`，保留原先是否已写、旧版本、case 与冻结前路线，并清除 `_confirm_retry`。
- [writing_route.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_route.py>)：用户指定但不在目录中的技能包在 `missing` 行携带 `install` 入口；原 `unbound.enable` 动作保留。
- [webchat.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/webchat.py>)：写作/写前错误事件透传 `readiness`；确认后的就绪失败走回退重开，并同步流水线回 `awaiting_confirm`；不清空旧版本与既有正文状态。
- [writing.html](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/templates_user/writing.html>)：缺工具提示卡展示每项原因、修复说明与去设置按钮（`target="_top"`）；确认卡缺失技能包显示“去安装技能”链接；错误事件带 `readiness` 时不再重复显示普通报错。
- 新增 [test_writing_readiness.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_writing_readiness.py>) 16 个用例；[test_webchat.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_webchat.py>) 新增确认失败重开用例；[test_writing_multi_skill.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_writing_multi_skill.py>) 的快照用例补角色只读工具，避免把新的缺工具阻断误当快照回归。
- **未改** write 的 A1–A8 节点、角色提示词、门禁、两轮上限与打包；未新增表/服务/端口；未改生产角色工具配置；未部署生产、未重启生产、未改生产数据。

## 验收项

| 验收项 | 结果 | 证据 |
|---|---|---|
| 缺技能包有入口且不静默替换 | 用户指定目录外包进入 `missing` 并带 `install`（`/?page=settings#agent_ext`）；运行前快照出现 `missing/disabled` 时阻断，`revision_unavailable` 仅告警；确认卡显示“去安装技能”。 | [test-t3-6.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/test-t3-6.txt>)、[readiness-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/readiness-demo.json>)、[ui-probe.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/ui-probe.json>) |
| 缺工具/缺插件提示与安装/启用/授权入口 | 未安装、未启用、权限待确认、未授权、多插件歧义、运行时不可达、A1/A2/A8 插件阻断均给出原因与入口；宿主只读工具未配置入口到“流程与角色”，插件类入口到“插件与技能”。 | [test-t3-6.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/test-t3-6.txt>)、[readiness-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/readiness-demo.json>) |
| A3 写前角色不静默缺工具 | A3 所需工具被拒绝时在调用 A3 前抛就绪错误；用例断言 A3 调用计数为 0，提示含 `#agent_ext` 入口。 | [test-t3-6.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/test-t3-6.txt>) |
| 运行前停住、不调用模型 | 草稿角色所需插件未启用、或确认时技能包已消失，`run()` 在 `execute_workflow` 前抛 `ProductWritingReadinessError`；测试的假工作流若被调用会抛断言错误。 | [test-t3-6.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/test-t3-6.txt>) |
| 正向最小闭环（论文/领域包/工具） | `lunwen`（文体）+ `computer-expert`（领域，要求 `kb_search`/`web_search`）+ `writing-task`（任务）；A5/A6/A7 只读工具配置齐全时 `readiness=ready`、`denied=[]`，无阻断。 | [readiness-demo.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/readiness-demo.json>) |
| 失败后可重试、不误记已写 | 确认后缺工具：错误事件携带 `readiness`，状态退回 `awaiting_confirm`，`body_written=false`，`_confirm_retry` 清除，流水线回到待确认；页面可用设置入口处理后重新确认。 | [test-t3-6.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/test-t3-6.txt>) |
| 组件级界面多档 | 真实模板 + 内联样式，320/390/768/1024/1440/1920 六档：提示卡两枚动作链接、无横向溢出；390/1440 确认卡缺失包有安装链接；`FAIL: 0`。 | [ui-probe.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/ui-probe.json>)、[390 提示卡](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/shots/390-readiness.png>)、[1440 提示卡](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/shots/1440-readiness.png>)、[390 缺包确认卡](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/shots/390-route-missing.png>) |
| 定向/相关链/全量 | T3-6 定向 **17 passed**；相关链 **222 passed**；`check.sh` **EXIT=0**（product/native **1147 passed**、kb_core/legacy **102 passed**）。 | [test-t3-6.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/test-t3-6.txt>)、[test-p3-chain.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/test-p3-chain.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/check-full.txt>) |
| 静态与前端语法 | compileall、ruff、no_flask、no_cloud 全过；`writing.html` 内联脚本 `node --check` 通过。 | [static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/static-checks.txt>) |
| 生产只读 | 前后 `production-before/after.json` **IDENTICAL**；七表计数 22/22/22/22/0/52/5，许可非空 8，max audit 52；四服务 active、版本 1.6.6、`/api/about` commit `44000a1`、`/healthz` ok；本轮未部署/未重启/未改生产数据。 | [production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/production/production-compare.txt>)、[runtime-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P3/T3-6/runtime-check.txt>) |

## 说明

- `run()` 的就绪检查在 `_prepare_run_tools` 之后、Workflow 执行之前；A3 的就绪检查在证据角色调用之前。两者都基于本次运行冻结的技能快照与当前插件/角色配置，缺能力不进入下一步。
- 只读工具/插件工具仍遵守 T3-4：A1/A2/A8 插件权限阻断，A3–A7 按声明与授权收敛，未声明的工具不授予。就绪提示不改变审计与拒绝记录。
- 确认后失败回滚只恢复确认前状态，不删旧稿/旧版本；旧会话没有本次确认记录时不会凭空打开确认卡。
- 当前生产写作角色只读工具配置为空时，领域/审校包会按设计提示缺工具并给“流程与角色”入口，不代改生产配置；真实材料验证时按 T4 配置。
- 本轮按计划不部署生产，因此整站 `tools/ui/audit.py` 未在本轮运行；组件级真实模板六档探针已通过，部署后的整站 UI 巡检归 T6-3。

## 残余（不属于 T3-6）

- T4 最小闭环/整座中枢回归；P5 扩包。
- S-483（git 私有更新 ref）仍在；真实测试会话 `f1bb43e9…`、`ed26f76c…` 仍待确认。
- 生产切换与整站 UI 巡检按计划留到 T6-3；本轮生产只读，不重启、不改版本。
