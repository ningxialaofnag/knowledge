# T2-5 验收卡

**PASS。** 输入条已支持“自动（推荐）/手动多选”；`/api/chat/stream` 新增 `skills` 且优先于旧 `skill`，旧 `skill` 仍映射为单个手选；不传 `skills` 默认自动；已停用/不存在/同角色多个/互斥给出明确错误；手选结果（`requested_skills`）落库、刷新后回显；6 档 UI、真实生产页与真实 API 均通过。浏览器实测发现并修复 **S-487**（点选手势导致浮层关闭）。

## 实现

- [writing_route.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_route.py>)：`options()` 增补 `summary/triggers/aliases/legacy_id`；新增只读 `validate_explicit()`，对用户指定包检查不存在、停用、同角色超限与未解决冲突，不跑自动路由、不调模型。
- [writing_prep.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_prep.py>)：`run_message()` 新增 `skills`；`skills` 优先、旧 `skill` 兼容映射；新字段在跑 A1 前校验，失败不推进轮次、不清旧路由；`requested_skills` 落状态并回显；空 `skills=[]` 按自动处理并清空手选；手选写作包同步旧单技能字段；确认前调整接口同步 `requested_skills` 与写作包。
- [webchat.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/webchat.py>)：`/api/chat/prep/route/options` 会话参数可选（输入条开面板不再要求已有会话）；`stream_events()` 接 `skills`（数组、去重、≤8、优先于旧 `skill`）；`/api/chat/stream` 解析并预校验，非法包/类型直接 400；旧 `skill` 不跑新校验；普通对话仍只注入单个旧技能。
- [writing.html](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/templates_user/writing.html>)：输入条常显“自动（推荐）/手动多选”；面板按文体/领域/任务分组复选，同角色最多 1 个；停用与目录外已选项给出提示；应用/取消分离；手选条回显名称并可一键回自动；发送同时带 `skills` 与兼容 `skill`；面板重绘时阻止点击冒泡，修复浮层自行关闭。
- [ISSUES S-487](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/ISSUES.md>)：记录并关闭本次 UI 实测缺陷。

## 验收结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| `skills` 优先、旧 `skill` 不坏 | 同时传 `skills=['gongwen','writing-task']` 与 `skill='lunwen'` 时，路由调用 `explicit=['gongwen','writing-task']`，不按 `lunwen`；只传 `skill='ppt'` 时映射为 `explicit=['ppt']`，且不进入新字段校验。 | [test-t2-5.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/test-t2-5.txt>)、[test-related.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/test-related.txt>) |
| 不传默认自动、空数组自动 | 请求不带 `skills` 时 `stream_events` 收 `skills=None`；带 `skills=[]` 时清空手选、`explicit=None`；旧 `skill` 兼容路径独立保留。 | [test-related.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/test-related.txt>) |
| 停用/不存在/冲突明确反馈 | 真实 API `skills=['ghost-skill']` 返回 **400** 且错误点名该包；`skills` 非数组返回 **400**；单测覆盖停用、同角色多个、用户冲突；A1 前校验失败不写状态、不推进轮次。 | [real-manual.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/real-manual.json>)、[test-related.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/test-related.txt>) |
| 刷新/历史恢复 | 真实会话 `f1bb43e9…` 的 `requested_skills=['lunwen','writing-task']`；真实 390/1440 打开后输入条显示“论文与研究报告 · 写作”，确认卡显示同一 `route_plan`；拦截探针同时覆盖含不存在包的旧选择回显与警告。 | [real-ui.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/real-ui.json>)、[真实 390 截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/real/390x844-restored.png>)、[真实 1440 截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/real/1440x900-restored.png>) |
| 手动多选 UI | 6 档（320/390/768/1024/1440/1920）全部 PASS：自动默认、两模式、分组、同角色互斥、停用提示不应用、手动发送 `skills` 与 `skill`、自动发送空数组、刷新恢复、目录外包提示；**0 横向溢出、0 控制台错误**。 | [ui-probe.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/ui-probe.txt>)、[ui-probe.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/ui-probe.json>)、[手机面板截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/ui/390x844-manual-panel.png>) |
| 真实 API 链路 | 复用的测试会话先由 `gongwen/ehs-expert/writing-task`，继续一轮后变 `lunwen/writing-task`；`requested_skills` 与有效集合一致，两包 `source=user`，`model.status=not_called`、`route_ms=332`、`frozen=false`、状态仍 `awaiting_confirm`；未确认、未启动成稿；真实 options 返回 20 个候选且排除访谈/质检助手。 | [real-manual.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/real-manual.json>)、[turn-1.sse.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/real/turn-1.sse.json>) |
| 测试/静态 | T2-5 定向 **35 passed**；相关 8 文件 **101 passed**；`check.sh` **exit 0**（product/native **1060 passed**、kb_core+legacy **102 passed**）；ruff/compileall/no_flask/no_cloud/diff-check/node `--check` 全过。 | [check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/check-full.txt>)、[static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/static-checks.txt>) |
| 整站 UI | `tools/ui/audit.py` 共 **136 项** ok，`FAIL: 0`（含写作页 6 档）。 | [ui-audit.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/ui-audit.txt>) |
| 生产只读/运行态 | 技能七表计数与行哈希完全一致（22/22/22/22/0/52/5），许可非空 8、max audit 52 不变；三条写前角色提示词版本/SHA 相同；写作准备工作区仍 29 条、状态计数不变；除复用的 T2-4 测试会话外 28 条逐字相同；未新增会话；该会话路由由三包改为 `lunwen/writing-task`（未确认）。四服务 active、`/api/version` 1.6.6、`/healthz` ok；启动窗口无 `writing_route`/`writing_prep` traceback（有 2 条服务重启时的 stdio 关闭报错，与写作路由无关）。 | [production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/production-compare.txt>)、[runtime-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/runtime-check.txt>) |

## 数据与运行变化

- 未新建测试会话；复用了 T2-4 测试会话 `f1bb43e9-42c8-445b-b495-5b17f5048c24`，额外写入 1 轮用户/助手消息，当前 `awaiting_confirm`、`requested_skills=['lunwen','writing-task']`、有效 `route_plan` 两包、`source=user`、`frozen=false`、未确认。
- 技能七表、`kbx_writing_state`、写前提示词、其余 28 条写作准备会话均未变；未新增服务、端口、表或 schema；未推镜像/安装包。
- 代码提交：`d4b9f5b`（T2-5 实现）、`d23d985`（S-487 UI 修复）；21:00 自动快照 `fe883d7` 只收证据文件，当前运行 commit 随 HEAD 到 `fe883d7`。

## 残余（不属于 T2-5）

- T2-6：已写正文后的切换确认、旧版本保留与重置/切会话状态，下一步。
- T2-7：路由回归样例与 P2 阶段门；随后 T3-1 才做多技能实际注入与运行快照。
- 真实测试会话保留供复查；可忽略或删除。
- S-483（git 私有更新 ref 损坏）仍未修，未在 T2-5 范围内动 `.git`。
