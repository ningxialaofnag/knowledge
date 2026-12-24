# P5 阶段门：生态发现与扩包

**PASS（2026-12-25 03:55 CST）**

**阶段目标**：按名字找候选并确认安装；外部包按统一规范验收；核心文种/领域包补齐；新包安装后不改路由或主流程代码即可发现、选择、注入和调用，形成生态扩包闭环。

## 任务闭环

| 任务 | 结论 | 验收证据 |
|---|---|---|
| T5-1 按名字找候选全流程 | PASS：对话/设置按名称检索，候选展示来源/许可/更新时间/简介；确认后安装；无结果/断网给 URL/zip；入口不误判写作；S-506 已修。 | [T5-1/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-1/ACCEPTANCE.md>) |
| T5-2 外部包验收流程 | PASS：统一校验/目录体检/样例/许可/脚本/凭据/路径/大小；标准、缺 description、缺许可、脚本转插件、拒绝分支正确；S-505 已修。 | [T5-2/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-2/ACCEPTANCE.md>) |
| T5-3 补充核心文种与领域包 | PASS：新增小说/诗歌/电力能源/工程管理 4 包，8 个写作文种组补样例；目录 23 包 0 错误；S-508 已修；核心包清单 24 条。 | [T5-3/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-3/ACCEPTANCE.md>) |
| T5-4 新包无代码接入与阶段闭环 | PASS：新装外部包同进程进入目录/候选/自动路由/手动选择/确认卡/注入/写作准备；真实 dev 安装 `find-skills` 未重启；产品代码 0 改动；生产未动。 | [T5-4/ACCEPTANCE.md](</vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/P5/T5-4/ACCEPTANCE.md>) |

## 过闸条件逐项

| 过闸条件 | 证据 |
|---|---|
| 真实名称检索到候选并安装 | T5-1 真实对话/设置检索 `find-skills`/`skill-creator`，候选信息可核对；`skill-creator` 和 `find-skills` 均安装成功。 |
| 外部包规范与不可信分支 | T5-2 探针 10/10：标准包、缺 description、缺许可、脚本转插件、凭据/越界/超限拒绝；不执行包内脚本，审计完整。 |
| 核心包补齐、样例与体检 | T5-3：23 个 builtin 包 0 错误；10 个写作文种包 + 5 个领域包各有样例；4 个新包独立发布。 |
| 新包无代码接入 | T5-4 定向 2 passed：安装后同一进程内目录/catalog、options、自动规则路由、手动显式选择、模型候选、预加载注入、`prepare_case` 全通；产品代码 0 改动。 |
| 真实 dev 不重启 | T5-4：`/api/skills` 24→25，路由候选 22→23，`find-skills` 立即出现；`restart_required=false`；dev PID 1228608 与启动时间未变。 |
| 列表/确认卡可见 | T5-4：候选列表含新包；390/1440 真实确认卡显示“星际探险写作”和理由，无溢出、0 控制台错误。 |
| 回归与边界 | T5-4 相关链 138 passed；全量 `check.sh` EXIT=0（1185+103 passed）；生产 22 条、MainPID 863785、版本 1.6.6 未动。 |

## 阶段整合与运行证据

- P5 四个任务均已独立验收；T5-4 新增集成测试 **2 passed**，相关链 **138 passed**；全量 `check.sh` **EXIT=0**：product/native **1185 passed**、kb_core/legacy **103 passed**。
- 真实 dev：T5-3 数据副本，安装 `find-skills` 前后 `/api/skills` 24→25、路由候选 22→23；dev 进程 PID **1228608**、启动 **2026-12-25 03:50:56** 未变；真实安装来自 `vercel-labs/skills` 的公开 `SKILL.md`，缺许可按用户确认本地自用安装，未补写作者许可。
- 证据探针在同一安装/目录/路由/预加载/写作准备服务上跑通 `ext-route-demo`：自动选 `ext-route-demo` + `writing-task`，手动选 `ext-route-demo`，注入两包；确认卡截图两档 PASS。
- 生产只读：22 条技能，无 `find-skills`/`ext-route-demo`；`kb-next` MainPID 863785、启动 2026-12-24 21:35:07、版本 1.6.6；无部署、无重启、无数据变更。
- 现有外部包如未声明 `compatible_with`，路由按 T2-3 规则不与其任务包硬拼；本任务未改该规则，真实 dev 的 `find-skills` 已能进入候选和手动选择，规范接入声明后可与写作任务包组合。

## 阶段门结论与下一步

**P5 PASS。** 候选发现、确认安装、统一验收、核心扩包、新包无代码接入与真实 dev 不重启均已闭环；新包接入不依赖改动 A1–A8 或路由主流程。

**下一步**：进入 **P6/T6-1 整座中枢 2.0 全量验收**。P6 需做全量回归、数据前后对照、多档 UI 巡检、四服务/端口核对和 2.0 收口；S-507 留 T6-1，S-483 仍未处理。
