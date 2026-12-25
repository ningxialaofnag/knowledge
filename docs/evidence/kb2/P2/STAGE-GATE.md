# P2 阶段门：需求理解与路由

**PASS（2026-12-24 22:15 CST）**

**阶段目标**：先理解需求，再选技能组合；可解释、可手动接管、可切换、可回归。

## 任务闭环

| 任务 | 结论 | 验收证据 |
|---|---|---|
| T2-1 need_brief 固化 | PASS：A1 固化/兼容 need_brief、task_type，旧 brief 回退与刷新恢复；真实访谈已验 | [T2-1/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-1/ACCEPTANCE.md>) |
| T2-2 路由服务 | PASS：22 条目录候选、规则快路径、模型内选、超时/坏 JSON/未知 id 重试与回退 | [T2-2/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-2/ACCEPTANCE.md>) |
| T2-3 组合规则 | PASS：1 文体+0~1 领域+1 任务、同源去重、互斥不硬拼、未启用/未安装区分、无候选兜底 | [T2-3/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-3/ACCEPTANCE.md>) |
| T2-4 确认卡与持久化 | PASS：`route_plan` 落库/SSE/刷新；确认前可改，确认后冻结；真实 390/1440 页 | [T2-4/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-4/ACCEPTANCE.md>) |
| T2-5 手动多选与兼容 | PASS：`skills` 优先、旧 `skill` 兼容、停用/不存在明确反馈、刷新恢复 | [T2-5/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-5/ACCEPTANCE.md>) |
| T2-6 切换规则与版本保留 | PASS：写前直改、写后先确认、重写/保留留痕、409 护栏、新会话清理 | [T2-6/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-6/ACCEPTANCE.md>) |
| T2-7 路由回归样例与闭环 | PASS：8 类样例 + 22 条目录基线 + 确认卡截图 + P2 整合用例 | [T2-7/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/ACCEPTANCE.md>)、[samples.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/samples.json>) |

## 过闸条件逐项

| 过闸条件 | 证据 |
|---|---|
| 典型需求自动选对且给理由 | 安全环保通知三包、计算机论文三包、技术规范两包均 `rule / fast_rule`，每包带中文理由与置信度；三方样例 `samples.json` 8/8 pass |
| 手动不被覆盖 | `xiaoshuo` 显式指定保持 `source=user`、自动公文 `gongwen` 不入选；T2-5/T2-6 真实手选与写后切换均按用户选择生效 |
| 低置信/无候选不硬编 | 并列样例由模型在候选内选，真值 42% 明示；模型超时重试 2 次后标记 `source=fallback`、37.5%；无候选不造虚拟技能，走现有默认写作档案 |
| 确认卡可改 | T2-4/T2-6 真实页支持增删改/启用/切换确认，写前可直改，确认后冻结；本阶段 4 个样例截图均过 |
| 路由可解释可回归 | 每个技能保留 `reason/confidence/source`；模型失败保留 `model.status/attempts/failures/fallback_reason`；22 条目录固定基线 + 8 类自动回归 |
| 旧流程不坏 | `check.sh` product/native **1083 passed**、kb_core+legacy **102 passed**；旧 brief、旧 `skill`、旧会话缺 `route_plan`、旧 zip 上传等回归仍在 |

## P2 整合与运行证据

- P2 定向链（8 类回归 + 路由/组合/need_brief/prep/route/switch/webchat/契约）**115 passed**，含新增“真实路由 → A1 后落库 → 刷新 → 确认冻结”整合用例。
- 全量 `check.sh` **exit 0**：product/native **1083 passed**，kb_core+legacy **102 passed**；ruff/compileall/no_flask/no_cloud/node 全过。
- 确认卡样例截图 **8/8 PASS**（390/1440 × 4 场景：三包、42% 低置信、无候选兜底、超时回退），0 横向溢出、0 控制台错误；整站 `tools/ui/audit.py` **FAIL: 0**。
- 生产只读：技能七表 22/22/22/22/0/52/5、许可非空 8、max audit 52、29 条写作准备会话、准备提示词均与 T2-6 后一致；四服务 active、版本 1.6.6、`/healthz` ok。本轮无运行代码变更，不重启、不部署。

## 阶段门结论与下一步

**P2 PASS。** 路由能自动理解典型需求、保留可解释理由和置信度；用户手动选择不被覆盖；低置信/无候选有明确兜底；确认卡可改可冻结；切换与版本留痕成立；旧流程不回归。

**下一步**：进入 **P3/T3-1 多技能注入与运行快照**。P2 尚有执行层事项不由本阶段完成：多包实际注入、注入预算/安全边界、任务包到角色子集、插件工具按角色授权、审校清单与领域包接入（T3-1～T3-6）；T4-2 再做修改/审校/润色质量实测；S-483（git 私有 ref）仍在。
