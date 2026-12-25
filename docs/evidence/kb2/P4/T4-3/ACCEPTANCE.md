# T4-3 验收卡

**PASS。** 隔离 dev 上 22 个技能（13 个 1.6.6 种子 + 9 个扩展包）全部启用、8 套模板全部生成且章节齐全、知识检索命中真实材料、写前状态跨进程重启恢复、Word/公文版式正确；多端 UI 共 255 项巡检无失败，1440/390 最近对话与刷新恢复通过且 console error 为 0。

## 1. 技能资产（22 = 13 + 9）

- 13 个 1.6.6 种子：`biaoshu`、`capital-21c`、`excel`、`fangan`、`gongwen`、`grilling`、`guifan`、`jiancha`、`jishu-wendang`、`lunwen`、`ppt`、`zhaobiao`、`zhidu`。
- 9 个扩展包：任务 `writing-task`/`revise-task`/`review-task`/`polish-task`，领域 `ehs-expert`/`computer-expert`/`legal-finance-expert`，文体 `xiaoshuo`/`shige`。
- `/api/skills` 共 **22** 条，全部 `enabled=true`；13 个种子均保留 `legacy_id`（`capital-21c` 保留 `21世纪资本论`）；名称/用途/摘要无空项。证据：[regression.json](/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/regression.json) 的 `skills`。

## 2. 8 套模板与 Word/公文版式

- 8 套：`baogao`、`biaoshu`、`biaozhun`、`fangan`、`gongwen`、`guifan`、`zhaobiao`、`zhidu`；逐套 `doc_from_template` 生成 docx，**8/8 存在、章节缺失 0**，可被 python-docx 重新打开。
- `gongwen` 版式实测：标题 `方正小标宋简体` **22pt**、非加粗、居中；正文 `仿宋_GB2312` **16pt**；固定行距 **28pt**、首行缩进 **32pt**；页边距（上/下/左/右）**3.7 / 3.5 / 2.8 / 2.6 cm**。
- 已有的 `tests/kb_core/test_writing_gongwen_pack.py` 仍通过，覆盖“安全环保通知”整包公文版式与格式审计。生成物在 [artifacts/templates](/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/artifacts/templates)；明细见 [regression.json](/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/regression.json) 的 `templates`。

## 3. 检索、文档与图谱数据

- `/api/search?q=冬季安全生产培训&k=5`：`mode=hybrid`，命中 **5** 条，含真实材料《2026年冬季安全生产培训安排》，结果均有来源与正文。
- `/api/stats`：docs **6548**、chunks **153123**、nodes **31627**、edges **163153**、kpages **6945**；`/api/docs` 返回 6548 条中的前 10 条，路径/名称/状态齐全。
- 只读，未写入知识库。证据：[regression.json](/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/regression.json) 的 `search`、`knowledge`。

## 4. 写前状态与重启恢复

- 复用两个真实会话：修改 `d3b89b75…`（6 条消息/4 个输出）、审校→修订→润色 `20321c53…`（16 条消息/4 个输出）。
- dev 进程重启后 `/api/chat/history` 仍恢复：`prep.status=completed`、`body_written=true`、`need_brief`、`route_plan.frozen`、`route_plan.skills`、`task_roles`；`pipeline.outputs` 均存在，且两个会话都在“最近对话”列表中。
- 证据：[regression.json](/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/regression.json) 的 `prewrite`。

## 5. 多端 UI 与刷新恢复

| 检查 | 范围 | 结果 |
|---|---|---|
| `tools/ui/audit.py` | 17 个设备档 × 8 个主菜单（含智能写作 iframe、设置分页实际由 matrix 覆盖） | **136 项 ok**，末行 `FAIL: 0` |
| `tools/ui/matrix.py` | 5 个宽度 × 8 页 + 智能写作 iframe + 14 个设置页签 | **119 项 ok**，末行“有问题的页面/视口: 0” |
| 最近对话/刷新（Playwright） | 1440×900、390×844；打开“继续上次”并刷新同会话 | **两条全过**：同一会话 16 条消息、8 用户/8 智能写作、4 个输出；console error **0**；横向溢出 0 |

- audit 覆盖知识概览、智能写作、语义检索、文档库、知识页、知识图谱、评估优化、系统设置；matrix 额外覆盖各设置页签（general/gen/graph/task/dirsync/wps/classify/agent_model/agent_chat/agent_channels/agent_flow/agent_ext/agent_policy/about）。
- 证据：[ui-audit.txt](/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/ui-audit.txt)、[ui-matrix.txt](/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/ui-matrix.txt)、[ui-probe.json](/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/ui-probe.json)、[ui-probe.txt](/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/ui-probe.txt)。抽检截图在 [shots](/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/shots)。

## 6. 测试与工具修复

- 定向旧功能回归（技能/模板工具/知识服务/写前/会话/Word/公文/检索）**83 passed**；证据 [tests-focused.txt](/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/tests-focused.txt)。
- `check.sh` 全量：product/native **1154 passed**、kb_core/legacy **102 passed**，`EXIT=0`；证据 [check-full.txt](/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P4/T4-3/check-full.txt)。
- **S-504 已修**：`tools/ui/matrix.py` 原本三处写死生产 `8765`，2.0 未部署时无法对隔离 dev 做多档回归；按 `audit.py` 的 `KB_WEB_BASE` 口径增加环境入口（默认仍 8765），巡检项不变。修复后 dev 119 项 0 问题。见 [ISSUES](/vol2/@appdata/trim.knowledgehub/rag-stack/docs/ISSUES.md)。

## 7. 边界与残余

- 只使用隔离 dev（18765，数据副本）；**生产未部署 2.0、未重启**：`kb-next` MainPID `863785`、启动时间仍为 2026-12-24 21:35:07，四服务 active，版本 1.6.6；`/api/version` 的 commit 随工作树 HEAD 变化，不代表生产已加载。
- 未新增服务/端口；本轮启动的 18765 是既有 dev 入口，验收后停止。
- T4-3 未调用新模型、未产生新会话；复用 T4-2 真实会话。S-483（git 私有更新 ref 坏对象）仍在；S-503（贴稿修改原文带要求段）按计划转 T4-4。
- 后续：**T4-4 质量抽查与指标**（含 S-494/S-495/S-503），再做 T4-5 证据归档与 P4 阶段门。真实生产 2.0 切换按 T6-3 等确认。
