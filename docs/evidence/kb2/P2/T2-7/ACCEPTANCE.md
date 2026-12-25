# T2-7 验收卡

**PASS。** 8 类路由回归样例全部通过：典型需求自动选对并给出理由/置信度，显式选择不被自动路由覆盖，低置信并列保留 42% 并进入确认卡，无候选走默认写作档案且不伪造技能，模型超时重试一次后按规则回退并标低置信；真实路由结果还能经 A1 后落库、刷新恢复、确认冻结。

## 实现

- 新增 [test_writing_route_regression.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_writing_route_regression.py>)：用生产只读抓取的 22 条合同目录快照覆盖 8 类样例；每个结果校验 id/role/name/来源/理由/置信度，禁止候选外 id。
- 新增 [route_catalog_p2.json](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/fixtures/route_catalog_p2.json>)：22 条真实目录元数据（13 文体、3 领域、6 任务；访谈/质检 `primary=false` 不进任务候选）；由 [capture_catalog.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/capture_catalog.py>) 只读生成。
- 新增 [route_samples.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/route_samples.py>)：保存 8 类输入/结果、检查项与路由模型记录到 [samples.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/samples.json>)。
- 新增 [ui_probe.py](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/ui_probe.py>)：把 4 个关键样例的 `route_plan` 渲染到真实确认卡，390/1440 各截图。
- [test_writing_prep_route.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_writing_prep_route.py>) 增加一个 P2 整合用例：真实 `ProductWritingRouteService` → A1 后 `route_plan` 落库 → 刷新视图 → 确认冻结，不调用模型。
- **未改运行代码、A1–A8 主链路、路由算法、确认卡或生产数据**；本轮只增加测试、目录基线、证据脚本与文档。

## 8 类样例结果

| # | 样例 | 输入要点 | 结果 | 证据 |
|---:|---|---|---|---|
| 1 | 安全环保通知 | 通知 + 安全环保领域；`写一份冬季安全生产培训通知` | `gongwen / ehs-expert / writing-task`；`rule / fast_rule`；模型未调用；三包理由与 100/100/95% | [samples.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/samples.json>)、[1440 截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/ui/1440x900-safety_environment_notice.png>) |
| 2 | 计算机论文 | 论文 + 计算机领域；`写一篇关于知识图谱检索的计算机论文` | `lunwen / computer-expert / writing-task`；`rule / fast_rule`；模型未调用 | [samples.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/samples.json>) |
| 3 | 技术规范 | 文体技术规范；`编制一份设备技术规范` | `guifan / writing-task`；不因正文出现“设备”而加领域；`rule / fast_rule` | [samples.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/samples.json>) |
| 4 | 先改后审 | 第一回合任务=修改并说“再审校”；第二回合任务=审校 | 第一回合 `gongwen / revise-task`，第二回合 `gongwen / review-task`；每回合只选当前任务，不硬拼两个任务 | [samples.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/samples.json>) |
| 5 | 显式单技能 | 需求是公文通知，用户显式指定小说 | `xiaoshuo` 保持 `source=user / 用户指定 / 100%`，`gongwen` 未被自动选；自动任务仍补为 `writing-task`；无冲突 | [samples.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/samples.json>) |
| 6 | 低置信并列 | 需求单未定体裁；正文同时命中通知/论文 | 规则并列（各 1 分），模型只在候选内选 `gongwen`，置信 **42%**；`model / mixed`；确认卡显示 42% 和理由，不冒充确定命中 | [samples.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/samples.json>)、[390 截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/ui/390x844-low_confidence_tie.png>) |
| 7 | 无候选 | 目录仅剩领域包（无可用的文体/任务包） | 不选任何技能；`writing / task` 均为 `no_candidate`；`fallback.used=true` 指向现有默认写作档案；模型未调用、无虚拟技能 | [samples.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/samples.json>)、[1440 截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/ui/1440x900-no_candidate.png>) |
| 8 | 模型超时 | 并列场景；模型超时 | 重试 2 次仍超时，`source=fallback / path=fallback`；`gongwen` 由规则回退、置信 37.5%，确认卡显示 **38%**；`fallback_reason` 记录超时，未编造 id | [samples.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/samples.json>)、[1440 截图](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/ui/1440x900-model_timeout.png>) |

## 验收项

| 验收项 | 结果 | 证据 |
|---|---|---|
| 8 类样例可复查 | `samples.json` 中 8/8 `pass=true`；每项保存输入、技能明细、理由、置信度、缺失、回退、模型状态与检查项 | [samples.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/samples.json>) |
| 命中/覆盖/回退 | 规则快路径、显式覆盖、低置信模型选择、无候选兜底、模型超时回退分别有断言与 JSON；显式指定不被自动路由覆盖 | [test-t2-7.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/test-t2-7.txt>)、[samples.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/samples.json>) |
| 22 条目录基线 | 目录快照 13 文体 + 3 领域 + 6 任务 = 22；访谈/质检两个 `primary=false` 不进任务候选，路由候选 20 条；生产快照与测试基线 sha256 一致 | [catalog-p2-22.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/catalog-p2-22.json>)、[route_catalog_p2.json](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/fixtures/route_catalog_p2.json>) |
| P2 整合测试 | 新增“真实路由 → A1 后落库 → 刷新恢复 → 确认冻结”用例；P2 定向链 **115 passed** | [test-p2-chain.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/test-p2-chain.txt>)、[test_writing_prep_route.py](</vol2/@appdata/trim.knowledgehub/rag-stack/kb-next/tests/product/test_writing_prep_route.py>) |
| 测试与静态 | T2-7 定向 **9 passed**；`check.sh` **exit 0**（product/native **1083 passed**、kb_core+legacy **102 passed**）；ruff/compileall/no_flask/no_cloud/node `--check` 全过 | [test-t2-7.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/test-t2-7.txt>)、[check-full.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/check-full.txt>)、[static-checks.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/static-checks.txt>) |
| 确认卡样例截图 | 390/1440 × 4 场景 **8/8 PASS**：安全环保三包、低置信 42%、无候选兜底、模型超时 38%；0 横向溢出、0 控制台错误 | [ui-probe.json](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/ui-probe.json>)、[ui-probe.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/ui-probe.txt>) |
| 整站 UI | `tools/ui/audit.py` **136 项 ok / `FAIL: 0`** | [ui-audit.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/ui-audit.txt>) |
| 生产只读 | 与 T2-6 验收后快照逐项一致：技能七表 22/22/22/22/0/52/5、许可非空 8、max audit 52、29 条准备会话、提示词均不变；未新建/修改测试会话；四服务 active、版本 1.6.6、`/healthz` ok | [production-compare.txt](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/T2-7/production/production-compare.txt>) |

## 说明

- 低置信并列与模型超时都保留“必须确认”的确认卡：前者的 42% 由模型给出并显示；后者不冒充模型命中，`source=fallback`、`model.status=timeout`、两次失败记录和 `fallback_reason` 都在 `route_plan` 中，确认卡显示规则理由与低置信百分比。
- 显式单技能样例只显式指定了 1 个文体包；按 P2/T2-5 已定的“生效集合=绑定目录∩（路由∪用户指定）”语义，任务包仍由自动路由补全，未替换用户选择。
- P2 阶段门见 [P2/STAGE-GATE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P2/STAGE-GATE.md>)。

## 残余（不属于 T2-7）

- T3-1 才做多技能实际注入与运行前目录/revision 快照；当前 P2 只保证路由、组合、确认、切换与留痕。
- T4-2 再做修改/审校/润色实测；S-483 仍在，未动 `.git`。
- 真实测试会话 `f1bb43e9…`、`ed26f76c…` 仍为待确认；`f1bb43e9…` 的确认稿终审未通过（933 字未通过稿按 T2-6 保留）；本轮未新建/改动会话。
