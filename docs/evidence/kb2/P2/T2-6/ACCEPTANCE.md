# T2-6 验收卡

**PASS。** 写前确认卡/输入条可直接改技能；写后换技能先弹出“按新包重写 / 保留已写继续 / 取消”，确认前不改当前 route_plan、不启动写作；重写/保留均把旧版本（旧 route_plan、brief/plan/evidence、正文、case_id、产物）留痕，保留继续时把旧稿正文作为 `base_draft` 交给写手；刷新恢复、取消恢复、新会话清理、写前直接改均有真实/拦截证据。

## 实现

- [writing_prep.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing_prep.py>)：新增 `requested_ids`、`has_written_body`、`switch_guard`、`request_switch`、`decide_switch`、`_archive_version`、`_body_for_version`；`request_switch` 写前直接改、写后只登记 `switch_pending`（不覆盖当前路线）；`decide_switch` 支持 `rewrite/keep/cancel`，重写/保留前先归档旧版本；`keep` 写 `base_draft` 与 `base_draft_version`；`finish` 记录正文/`case_id`/产物/`body_written`；旧版本正文优先取 `WritingCaseStore` 的 `draft.text`，不取“已交付”摘要（**S-488**）。写后冻结的 route_plan 仍可通过换技能确认（**S-489**）。
- [webchat.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/webchat.py>)：新增 `POST /api/chat/prep/switch`、`POST /api/chat/prep/switch/decide`；`/api/chat/stream` 对写后换包 409 拦截，`stream_events` 内部同样护栏；确认写作时把 `base_draft` 带入 prep 载荷；写完后先推最终 `writing_prep` 再发 `run_end`，保证运行结束仍是最后一个事件。
- [writing.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/pkg/product/writing.py>)：仅当 prep 带 `base_draft` 时在写手 brief 增加“用户选择保留的已写内容（继续修改，不从头重写）”段；不改 A1–A8 角色、节点、顺序或门禁。
- [writing.html](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/src/langbot/templates_user/writing.html>)：完成态显示“第 N 版已生成”、历史版本、换技能；写后换包显示三选卡；刷新后待确认切换恢复；取消回原选择；选择重写/保留后按用户选择自动进入确认写作；新会话/切会话清理临时状态；写前确认态换技能直接改路线、不弹重写/保留卡。
- 测试：[test_writing_switch.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_writing_switch.py>)、[test_webchat.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_webchat.py>) 增加状态机、旧版本、frozen route、409 护栏、最终 prep 事件和 `base_draft` 传递用例。

## 验收结果

| 验收项 | 结果 | 证据 |
|---|---|---|
| 写前直接改 | 真实会话 `f1bb43e9…` 写前把 route 由旧两包直接改为 `gongwen/ehs-expert/writing-task`；`status=awaiting_confirm`、`body_written=false`、`version_no=1`、`versions=0`、无 `switch`，没有多一步确认。 | [prewrite-direct.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/real/prewrite-direct.json>) |
| 写后先确认 | 真实完成态会话 `5f4053e5…` 在页面选新技能并应用：后端只登记待确认，页面显示“按新包重写 / 保留已写继续 / 取消”；刷新后仍显示；取消后回到完成态、技能回到自动；全程无 `/api/chat/stream` 请求。 | [real-ui.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/real-ui.json>)、[真实 390 截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/real/390x844-switch-prompt.png>)、[真实 1440 截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/real/1440x900-switch-prompt.png>) |
| 旧版本留痕 | 真实 `keep`：`f1bb43e9…` 由第 1 版（旧 route 三包、正文 933 字、case `b4f177e8…`）进入第 2 版，`versions=1`、`base_draft` 933 字、旧路线三段保留；真实 `rewrite`：`ed26f76c…` 旧成功稿 1391 字、5 个旧产物保留，进入第 2 版待确认。 | [real-switch.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/real-switch.json>)、[keep-after-history.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/real/keep-after-history.json>)、[rewrite-after-history.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/real/rewrite-after-history.json>) |
| 不静默覆盖 / 409 护栏 | `test_writing_switch.py` 覆盖写后同选择放行、不同选择、待确认未决、frozen route；`/api/chat/stream` 写后换包返回 409 `switch_required`；服务层 `run_message` 双重护栏。 | [test-t2-6.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/test-t2-6.txt>)、[test-related.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/test-related.txt>) |
| 重存/刷新不丢 | 真实页待确认切换刷新后仍在；真实 API `keep/rewrite` 归档后 history 仍返回旧版本；`test_writing_switch` 覆盖刷新视图、取消、重写/保留状态；写后新请求也会先归档旧版本（`new_request`）。 | [real-ui.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/real-ui.json>)、[test-t2-6.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/test-t2-6.txt>) |
| 重置/切会话 | 390 拦截探针点“新对话”后 `PREP` 清空、`switchBox` 不显示；`openSession`/新会话均清理临时历史/切换视图；会话各自从落库状态恢复。 | [ui-probe.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/ui-probe.json>)、[ui-probe.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/ui-probe.txt>) |
| 6 档 UI 探针 | 拦截探针 320/390/768/1024/1440/1920 **6/6 PASS**：初始完成态、历史版本（旧正文/旧产物）、换技能提示、刷新恢复、取消、写前直接改、390 新会话清理、390 重写自动确认、1440 保留自动确认；**换技能提示卡 0 横向溢出、0 控制台错误**。 | [ui-probe.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/ui-probe.json>)、[ui-probe.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/ui-probe.txt>)、[手机提示](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/ui/390x844-switch-prompt.png>)、[手机历史](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/ui/390x844-history.png>)、[手机写前直改](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/ui/390x844-prewrite-direct.png>) |
| 真实页 | 真实 390/1440 页 **2/2 PASS**：真实 POST `/api/chat/prep/switch` 待确认、刷新恢复、取消；提示卡 0 溢出、0 console error、0 `/api/chat/stream`。 | [real-ui.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/real-ui.json>)、[real_ui_probe.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/real_ui_probe.py>) |
| 测试/静态 | T2-6 定向 **9 passed**；相关 9 文件 **114 passed**；`check.sh` **exit 0**（product/native **1073 passed**、kb_core+legacy **102 passed**）；ruff/compileall/no_flask/no_cloud/node `--check` 全过。 | [test-t2-6.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/test-t2-6.txt>)、[test-related.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/test-related.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/check-full.txt>)、[static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/static-checks.txt>) |
| 整站 UI | `tools/ui/audit.py` **136 项 ok / `FAIL: 0`**。 | [ui-audit.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/ui-audit.txt>) |
| 生产只读 | 技能七表计数/哈希不变（22/22/22/22/0/52/5）；提示词与 29 条准备会话数不变；快照可见变化仅 `ed26f76c…`（completed→awaiting_confirm，新增三包 route）；f1 的变化（versions/base_draft）见定向链路；未新建会话；四服务 active、版本 1.6.6、commit `fb630d8`、`/healthz` ok；无相关 traceback。 | [production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/production/production-compare.txt>)、[runtime-check.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/runtime-check.txt>) |

## 真实链路说明

- 写前直切 `f1bb43e9…` 三包后做了一次真实确认写作：A4–A8 按既有门禁执行，终审第 2 轮未通过（4 项 fail），产出未通过说明/未通过稿/核查表；正文 933 字、`body_written=true`，随后被用于 T2-6 的“保留已写继续”与旧 route_plan 留痕验证。该失败发生在写作质量门禁，T2-6 未改 A1–A8 结构；未通过稿没有作为定稿。
- 真实 `rewrite` 使用 `ed26f76c…` 的既有成功稿（1391 字、5 个产物）；旧会话没有 route_plan，所以该旧版本 route 为空，旧正文/产物按新逻辑保留。真实 `keep` 使用带有三包 route_plan 的 `f1bb43e9…`，旧 route_plan 完整留在 `versions[0]`。
- 真实 `5f4053e5…` 的写后 UI 切换全程未触发写作；真实切换的“重写/保留”选择在 `real/keep-after.json`、`real/rewrite-after.json` 返回 `start=true`，前端会自动进入既有确认写作流程。

## 数据与运行变化

- 未新增表、服务、端口或写作角色；未推镜像/安装包。四服务 active、版本 1.6.6。
- 代码提交：`4d0d812`（T2-6 主体）、`fb630d8`（S-489 冻结 route 修复）；S-488/S-489 已记入 [ISSUES.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/ISSUES.md>)。
- 真实测试会话：`f1bb43e9…` 当前第 2 版 `awaiting_confirm`（`keep`，base draft 933 字）；`ed26f76c…` 当前第 2 版 `awaiting_confirm`（`rewrite`，旧稿 1391 字保留）；`5f4053e5…` 仍为 completed（真实 UI 待确认/取消后恢复）。

## 残余（不属于 T2-6）

- T2-7：路由回归样例与 P2 阶段门，下一步。
- T3-1 才做多技能实际注入与运行前目录/版本快照；当前写后重写/保留已使用新 route_plan 与新写作包，并传递 `base_draft`，但 A4–A8 的多包注入仍按 T3-1 交付。
- T4-2 再做修改/审校/润色的完整实测与质量指标。
- `f1bb43e9…` 的真实确认写作终审未通过（见上），保留未通过稿供复查；可忽略/重新生成。
- S-483（git 私有更新 ref 损坏）仍在，未在 T2-6 范围内动 `.git`。
