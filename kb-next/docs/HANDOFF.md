# 知识中枢 · kb-next 交接单

> **2026-12-21 合并定版**：本目录已作为 `rag-stack/kb-next/` 同仓子树纳入发布树，发布版本与根仓统一为 **1.0.0**（用户验收通过的标准版；后续在 1.0.0 迭代）；生产四组件已切到合并源码。见根仓 `docs/HANDOFF.md`。本文件下方 1.0.0-rc.1 为历史候选记录。
>
> **2026-12-25 2.0.0 收口/生产切换/交付**：整座个人版知识中枢的源码版本源与文档已在根仓 P6/T6-2 收口为 **2.0.0**；生产已切 2.0.0（T6-3：`kb-next` 06:00 既有每日重启加载，旧站 07:34 对齐）；T6-4 交付完成，P6 阶段门 PASS（工程交付；用户最终验收确认被会话重启中断，保留复核渠道）；详见根仓 `docs/HANDOFF.md`。本文件下方记录为历史，最新状态以根仓为准。

> **铁律（最高优先级，2026-12-20 用户定）**：只做当前项目的技术方案、开发手册、施工计划、用户明确纠偏范围内的工作；各项目以自己当前的文档为准，不写死版本号；计划外一律不做，除非用户点名通知。没有用户明确命令，不改文件/配置/服务/端口，不另起独立进程/端口，不换壳；智能体必须融在知识中枢同一软件内。每次开工、接管、交接、动作前先核对本铁律；交接单和开工卡必须写明当前批准范围。

更新时间：**2026-12-25**（2.0.0 版本/文档收口，生产已切 2.0.0；最新交接以根仓 `docs/HANDOFF.md` 为准）

## 2026-12-21 23:00 文档管理拆分：目录管理与文章管理（开发验证通过）

- **用户要求**：文档管理要分成两部分：目录管理负责文件夹（新建/重命名/移动/删除）；文章管理负责文章（添加/删除/重命名），不提供修改正文；重名用重命名处理。
- **已实现**：文档页两个分区，文章管理默认平铺全部文章（可按名称/目录/状态筛选、搜索、分页、多选），行内改名/删除，保留移动/查重/下架恢复；目录管理保留目录树，右侧只列当前层子目录，可进入、看该目录文章、改名、移动、删除**空目录**（有文章会拒绝并提示去文章管理）。上传目标变成明确的一个文件夹，改名/移动/删除目标目录时自动跟随或回到根目录。新增 `doclist.py`、`GET /api/fs/all`、`POST /api/fs/rmdir`；行内按钮补上统一委托事件（旧 `data-fsact`/`data-act` 之前无处理，见 S-443）；来源面板 `ds*`/`ar*` 内联按钮补挂 `window`（S-444）。
- **验证**：`kb-next/scripts/check.sh` **819 + 73 passed，EXIT=0**；`tools/ui/docs_check.py` **DOCS: OK**；`tools/ui/audit.py --pages docs` 17 档 **FAIL: 0**；开发实例 18765 实测目录新建/改名/移动/删除、文章上传/改名/移动/删除、目录跳转文章筛选、上传目标跟随改名，控制台 0 错误；证据 `docs/evidence/step-24/split.md` 与根仓 `docs/screenshots/docs-split-20261221-*.jpg`。
- **边界**：文章正文不编辑；旧站菜单/页面未改；生产 `kb-next`/网关未重启、版本未改、未打 FPK、未推镜像；远程入口接入（用户 22:31 提出）仍需生产入口接入后实测远程上传。开发实例 18765 已停。

## 2026-12-21 22:45 文档管理远程访问要求（用户 22:31 指出，生产未动）

- **用户要求**：很多用户需要远程访问，从外面往家里的 NAS 传文件；页面/接口不能写死 `127.0.0.1` 或 `192.168.1.18`。在远程实际可用前，不要拿本地截图或开发实例让用户做上线决定。
- **只读核对**：新文档页与文档接口里 `127.0.0.1`/`192.168.`/`localhost`/固定端口出现 0 次；页面用当前同源地址请求，飞牛远程入口的子路径由 `X-Forwarded-Prefix` 改写。用飞牛远程域名真实登录后，新文档页（`/app/trim.knowledgehub/agent-settings?embed=1&page=docs`）能打开并读到生产 **6,120** 篇文档；22 个请求全部同源，指向内网/本机的请求 0 个。
- **尚未接上**：生产仍是旧后端，`/api/agentroots` 返回 404；新文档页的 `docs.css` 仍从旧站取（缺 `.fs-dest` 等新样式），`agent-round2.css` 404；“文档管理”菜单仍打开旧页。因此远程上传**未验证**，不能交用户验收。
- **下一步**：经用户确认后，把新文档页入口、文档新接口和 docs 样式接到飞牛远程入口；在远程域名下真实登录并验证单文件、整个文件夹、目标目录、NAS 目录来源和手机视口，并断言请求不出现内网/本机地址；失败回退旧站。证据 `docs/evidence/step-24/remote-access-probe.md`。生产未重启、未改版本、未推镜像。

## 2026-12-21 22:20 文档管理第三步：来源、对话助手资料文件夹、上传目标（开发验证通过，待用户看效果）

- **用户要求**：文档管理要像文档管理，上传、上传文件夹、上传目录、文件传到哪儿都能清楚指定；先改出来看效果。
- **已实现**：文件操作前置；「上传到」目标常驻（可更改/跟随当前目录/明确选根目录），上传进度与拖拽提示显示落点；上传整个文件夹先确认目标并可选择是否保留文件夹名；`/api/dirsync*` 目录来源与真实入库进度；`/api/agentroots*` 对话助手资料文件夹（与旧 docroots 共用 `知识库位置.txt`，`doc_read` 与旧入库扫描器均覆盖）；移动/新建/改名写明位置。
- **修复**：上传目标与移动目录的中文路径双重编码；页面统一称「对话助手」。
- **验证**：`check.sh` **818+71 EXIT=0**；`docs_check.py` **DOCS: OK**；`audit.py --pages docs` 17 档 **FAIL: 0**；开发实例 18765 实测上传目标、文件夹保留/铺开、目录来源与只读来源收录。证据 `docs/evidence/step-24/`，截图 `docs/screenshots/docs-manage-20261221-*.jpg`。
- **边界**：生产未重启、版本未改、未打 FPK、未推镜像；解析入库 worker 未迁；等用户看效果后再确认生产切换。

> **2026-12-21 21:05 文档管理（第三步）恢复点核对（进行中）**：20:43 用户回复“继续”后恢复被 17:50 LangBot 全量移植纠偏打断的文档管理。核对 17:20–18:00 已落盘的 `kb_core/knowledge/{fileops,unlisted,ingest_progress,graph_tools,docadmin,docupload}.py`、`product/web_user/routes_docs.py` 与新壳 `main.html` 文档管理页：`check.sh` 813+62 EXIT=0；`audit.py --pages docs` 17 档 FAIL:0；`docs_check.py` DOCS: OK；开发实例 18765 写链路 mkdir/upload/list/rename/delete/unlisted/restore 全通过。证据与开工卡 `docs/evidence/step-24/`；Timeline 树 `tree-fdc54f641366f7d7` 的 docs-core/docs-api/docs-ui 已标 done；下一步 docs-dirsync、docs-agent、docs-verify、docs-production。解析/OCR/向量入库/知识编译仍由旧 worker，未迁 worker、未改生产/版本/镜像。

> **2026-12-21 12:26 用户验收并定为 1.0.0（文档管理为下一项）**：用户确认合并后的生产版是真正完整的版本，定为标准 **1.0.0**，不再用 0.0.x，后续在 1.0.0 基础上迭代；并明确下一项最重要工作是**文档管理**，要求 1.0 定版完成后通知再开始。旧站/API/智能体/网关所有版本源统一 1.0.0；`scripts/kb_ver.sh` 升级为同时更新/校验旧站、kb-next 全部版本源和 CHANGELOG，`src/knowledgehub.egg-info` 生产启动元数据同步 1.0.0；`check.sh` 781+62、发版完整性 18/18、pycheck 201 文件全过。本条之前的 0.0.111/0.0.112 仅为历史记录。
> **2026-12-21 12:16 22C 生产 5/5 完成（待用户验收）**：通知 `726cc36a…`、请示 `04dae354…`、报告 `334307c7…`、工作方案 `01427371…`、会议纪要 `63beed5b…` 全部 `final_all_pass=true`、各 5 个交付物；4 份公文 `format_audit.pass=true`，工作方案普通版式 A8 通过；A5/A6 真实耗时 13–22s，确认后 80–130s。首轮工作方案因 S-428 两轮失败（表格/替换技术路线/内部批注），修 `6cefdb5`（A1/A2 提示词硬约束、`_brief` 剔除开放问题、`PREP_AGENT_VERSION=20261221-3`）后复跑通过。生产 11:40 已切到合并源码、App Center running；版本仍 0.0.111，待用户验收后再按口径升 0.0.112。证据 `docs/evidence/step-22/production-22c/README.md`。

> **2026-12-21 11:42 22E 生产切路径完成**：用户 11:37 确认；11:40 备份后把生产 `kb-next`/`kb-next-gw` 切到 `rag-stack/kb-next` 合并源码并重启（原 venv，新增 `PYTHONPATH=rag-stack/kb-next/src`，WorkingDirectory/ExecStart 指向合并树），两份 `deploy/systemd` 模板同步。核心 `/api/about`=**0.0.111/85d9e34**、`/healthz` 插件已连接；LAN 五个入口 200；App Center `trim.knowledgehub` running；生产写作 Workflow 已由 v2 迁到 v3。备份 `/vol2/@appdata/trim.knowledgehub/rag-stack/backups/kb-next-code-switch-20261221-1138/`；证据 `docs/evidence/step-22/production-switch-20261221-1140/`。22C 5 稿在刚切好的生产直连补跑。

> **2026-12-21 11:16 第二轮进度**：22D/22F 已实施并验证（`check.sh` **779+62 EXIT=0**，`writing-ui` **62 项 pass**，`audit --quick` FAIL 0）；真实通知样张 1 份（5 个交付物、终审通过）；S-421 确认按钮、S-422 并发双审运行时、S-423 失败误报完成、S-425 数据根冒烟夹具已修；真实 A5/A6 耗时 19.544s/19.248s（失败终审案，证据在 `docs/evidence/step-22/real-run/`）。22C 其余 4 份受隔离 dev 实例模型请求间歇 500 阻断（S-426）；22E 生产切路径/重启需用户确认，本轮未动生产。详见根仓 `docs/HANDOFF.md` 与 `docs/ISSUES.md` S-421–S-427。

> **2026-12-21 08:56 第二轮 22B：A5/A6 并发盲审已实施（`writing=v3`）**：用户 08:26 明确“安装包不需要你弄”，安装包不由本 agent 负责；继续 22B。新增 `product.writing.review.parallel` 操作与 `review_parallel`/`review_parallel2` 节点；A5/A6 agent 节点保留为角色配置，经 Execution API `run_agent` 用 `asyncio.gather` 并发，输入互不引用对方结论，门禁与两轮不变；手动发角色进度；旧 v2 Workflow 先备份再原地迁移，保留角色提示词/模型/工具/超时；同步 `builtin/workflows/writing.json`。提交 `ba72ba5`。验证：`tests/product/test_writing.py` **21 passed**；全量等价回归 **767 passed + 62 passed**（EXIT=0）；受控 2×0.25s 实测 **0.256s**；v2 迁移保留自定义配置。真实模型 A5+A6 耗时、22C/22D/22F、生产重启未做。证据 `docs/evidence/step-22/parallel-review.md`。本交接点 tag `handoff-lead-20261221-0855`。

> **2026-12-21 08:18 第二轮 22A：S-415 标题/文件名兜底已修**：用户 07:51 回复“继续”，按上一轮建议先修 0.0.111 发版阻断；本轮只恢复 22A，22B/22C/22D/22F 继续暂停。打包标题按“已确认方案 `plan.title` > 正文正式标题 > 任务原话兜底”，A4 提示词要求正文首行写正式标题；`_settle_title` 清除正文开头任务原话、发文字号占位和重复标题；`_safe` 过滤全角冒号，`_output_path` 支持文件名全角冒号；产品层把 `case.prep` 传入 `pack`。提交 `cbcbfa0`（22A）与 `4d1a51c`（补回被 `.gitignore` 漏掉的验收样张 S-417）。验证：`test_writing_gongwen_pack.py` **8 passed**、写作定向 **35 passed**、0.0.111 干净运行环境全量等价回归 **763 passed + 62 passed**；真实 S-415 案卷 `661ce0c…` 与 S-412 旧案卷 `33c954f…` 复验标题/文件名正确、首段无任务原话/文号、`format_audit` pass。证据 `docs/evidence/step-22/title-fallback.md`。`check.sh` 的 `uv sync` 因当前环境取不到 PyPI 未完成，已用同一锁依赖的 0.0.111 干净 venv 逐条执行脚本内命令；安装包由发布环节负责、不在本 agent 范围，真实模型 3–5 稿未做、生产未重启。本交接点 tag `handoff-lead-20261221-0825`。

> **2026-12-21 00:15 S-410/S-411 智能写作访谈 + 8 角色流程（已完成，待用户验收）**：用户 22:32 批准“Grill Me 写前访谈 + 4 阶段 8 角色”（3 写前 + 5 执行），并要求解决多智能体耗时。已实施：新增 `grilling` MIT 技能（内置 Skill 13 个）；`ProductWritingPrepService` 保存 `writing_prep` 状态、最少 2 轮/默认最多 3 轮、A2/A3 并行、用户确认后才起稿、刷新恢复；新增 3 个写前 Agent（提示词/工具/模型可设）；执行流程改为主笔→结构审→事实审→修订润色→终审（A5/A6 盲审，A7 在 A8 前，A8 只签最终稿，最多两轮），v2 图 34 节点，旧 v1 图留档 `writing/writing-workflow-v1-backup.json`；设置页 8 角色卡与轮数；写作页确认条/阶段条。修复：`get_agents` 不含 config 导致设置空白；状态缺块修复未带上下文；`event_reply` 抢走写前正文；证据官检索无预算；生产既有写前 Agent 未升级提示词（按旧默认 SHA256 指纹迁移，改过的保留）。**生产真实链路**：最终会话 `49f0a995-6e0d-4ff8-8e17-9e8d764b0987`；A1 三轮 17.2s/9.3s/16.8s，A2/A3 并发 11.6s，确认卡 43.3s；确认后成稿 97.1s（A7 19.0s），终审通过，5 个交付文件；首条请求到成稿约 140.4s；新样张首段/文件名为正式标题（旧样张 S-412 未复现）。自动化：`check.sh` **761 + 57**，UI audit **100 项 FAIL:0**，composer **10/10**，sidebar **11/11**，`node --check` 通过。生产应用代码 `8d4e236`，`kb-next` active，App Center running；开发进程已停，避免与生产争用插件运行时端口 5401。**未做/边界**：A5/A6 仍单链串行（当前非主瓶颈）；两个自检仍各约 12s；S-377 质量细抠/3–5 稿验收未做；旧测试会话保留在“最近对话”；未打 fpk、未推镜像。证据 `docs/evidence/step-21/README.md`。


> **2026-12-20 22:05 侧栏与输入框观感反馈（S-408/S-409，已上线）**：用户确认“历史对话”竖条方案可用，要求保持。收起按钮改为深蓝底白字“收起 ‹”；收起态为全高 32px 左侧竖条（历史时钟图标、竖排“历史对话”、最近对话条数徽标、展开箭头）；收起时正文默认 920px。文字输入框 `#box` 改为 1.5px 金色描边 + 柔和外环 + 更深阴影，聚焦时切深蓝，与上方对话区明显区分。生产 `check_writing_sidebar.py` **11/11 PASS**、`check_writing_composer.py` **10/10 PASS**，`check.sh` **753+57**，`audit.py --quick` FAIL 0，`smoke_step16.py` RESULT PASS；`kb-next`、`kb-next-gw`、`kb-app-legacy`、`kb-api` active，App Center running。截图与结果见 `docs/evidence/step-20/writing-sidebar/`、`writing-composer/`；提交 `ed98033`、`3694f96`。用户另问计划进度条仍显示 0%：我这边可查的 3 个任务树均 **done / 100%**，没有活跃任务；若客户端仍显示，需要刷新或请用户截图定位是哪一条进度条。

> **2026-12-20 21:44 第一版收口后的用户补充（S-406/S-407，已完成）**：①“最近对话”侧栏加收起按钮，收起后主区左上角保留“最近对话”门把手，再点恢复；桌面收起时正文默认放宽到 920px，嵌入态单独记忆状态。生产 `check_writing_sidebar.py` **11/11 PASS**（1440/1024/768/390/320，独立/嵌入及旧壳 iframe）。②模型选择等控件移入输入条发送按钮之前，素材按钮后新增“技能”按钮与技能列表，发送携带 `skill`；后端对话/写作路径按 `explicit` 注入，旧写作 Workflow 自动补 `skill` 参数；网关把 `/api/skills*` 转发到新核心。生产输入条巡检 **10/10 PASS**，`/api/skills` 返回 12 项。`check.sh` **753 passed + 57 passed**，`audit.py --quick` FAIL 0，`smoke_step16.py` RESULT PASS；`kb-next`、`kb-next-gw`、`kb-app-legacy`、`kb-api` active，App Center running。证据 `docs/evidence/step-20/writing-sidebar/`、`writing-composer/`；提交 `78f3a43`、`10211ee`、`bcacfe1`。小屏（≤560）隐藏模型文字标签/管理链接，≤380 素材/技能按钮收为图标；手机仍用原抽屉。待用户验收这两项后再说下一件事。

> **2026-12-20 20:50 第一版任务收口（用户要求终止计划任务）**：第二步智能体改版第一版已完成并交付，Timeline 任务树已终止为 **done / 100%**。原未完成的 `s21 写作质量细抠（S-377）` 与 `s15-d 真实微信 Word 文件用户复验` 已从本次计划**退役**，不写成本次已完成；两项及用户最终确认、另机入口保留在下一版后置清单，详见本文与 `docs/ISSUES.md`。

> **2026-12-20 20:38 S-405 恢复 8765 局域网直连入口（用户 20:28 报障）**：用户打开 `http://192.168.1.18:8765` 无法连接。根因：第 20 步把新核心限制在 `127.0.0.1:8765`、网关只留 Unix socket，旧 LAN 入口没有保留。修法：复用现有 `kb-next-gw` 进程，在 `gateway/kb_gateway.py` 增加可选 TCP 直连监听；生产单元 `KB_GATEWAY_TCP_HOST=192.168.1.18`、`KB_GATEWAY_TCP_PORT=8765`。核心仍只占 `127.0.0.1:8765`，局域网 `192.168.1.18:8765` 由网关接听，按根路径走“旧站页面 + 智能写作”混合路由且不带 `/app/trim.knowledgehub` 前缀；飞牛 Unix socket 入口保持原样。没有新增进程、服务或端口。验证：`http://192.168.1.18:8765/`、`/writing`、`/agent-settings?embed=1&only=agent`、`/api/version`、`/api/conversations`、`/api/chat/models` 全部 200；根页保留旧站 `conv`/`env` 菜单，写作页标题“知识中枢 · 智能写作”，设置页 iframe 可见；Chromium `console_errors=[]`、`page_errors=[]`；飞牛 socket 仍 200；`kb-next`/`kb-next-gw`/`kb-app-legacy`/`kb-api` active、App Center running；`tests/product/test_gateway.py` 1 passed，`check.sh` **747 passed + 57 passed**，EXIT=0。提交 `0e779b4`；证据 `docs/evidence/step-20/s405/`。约束：TCP 监听绑定当前 NAS 局域网 IP，若 IP 变化需同步调整 systemd 的 `KB_GATEWAY_TCP_HOST`；这不影响飞牛入口。

> **2026-12-20 20:10 S-404 完成（用户要求融合收口）**：旧站系统设置新增“智能写作”六节——模型、对话助手、渠道、流程与角色、插件与 Skill、权限与出站；旧模型服务/技能库/手机与配对可见入口移除，旧知识设置保留。六节以 iframe 懒加载 `/agent-settings?embed=1&only=agent#<节>`；新壳导航/顶栏/设置标签在嵌入态隐藏；旧站“保存全部”不再回写 `ai.model`。验证：`kb-next/scripts/check.sh` **747 passed + 57 passed**；旧站 `settings_check.py` 5 档全 ok、`audit.py --pages settings --quick` **FAIL: 0**；六节 iframe 6/6 加载且 console 0 error；网关 `/agent-settings`、设置 JS、产品设置 API 与旧 `/api/conversations` 全 200；`kb-next`/`kb-next-gw`/`kb-app-legacy`/`kb-api` active，App Center running，微信渠道 running。证据：`docs/evidence/step-20/s404/`。当前仍按 S-403 混合入口（旧站 8770 + 新智能体 8765），本步未新增/改动进程或端口。旧站版本已升至 **0.0.110**（`kb_ver.sh --check` 一致，`/api/about` 返回 0.0.110）。

> **2026-12-20 19:31 用户范围纠偏与混合入口（S-403，已实施）**：用户明确“知识中枢只做智能体替换”，要求恢复到 2026-12-20 01:00 之前的旧知识中枢（v0.0.109），同时保留新智能体代码/数据并继续融合。现已恢复旧知识中枢 UI 与页面（旧 `kb-app` 代码+旧数据，独立端口 127.0.0.1:8770，单元 `kb-app-legacy`；旧 `kb-api` 8766），旧 `/`、`/api/conversations`、`/api/stats`、`/api/models` 全部走旧站；新智能体核心仍为 127.0.0.1:8765（PID 637667 未变、微信登录态未动），`kb-next-gw` 只把 `/agent`（旧“智能写作”iframe）、`/writing`、`/api/chat/*`、`/api/agent/materials*`、`/api/model/status`、`/api/product/*`、`/api/writing/*` 和 `agent-premium.css` 路由到新产品，其余走旧站。App Center 生命周期与健康守护已改为同时管理 kb-api/kb-app-legacy/kb-next/kb-next-gw。旧知识库数据未用旧快照覆盖；新智能体数据保留并已备份（`kb-backups/agent-restore-20261220-1915`），旧工作保留标签 `agent-preserve-20261220-1915`。**19:31 当时待办（20:10 已由 S-404 完成）**：旧站系统设置里旧智能体的模型服务/技能库/手机配对尚未替换为新智能体设置；新智能体设置页还需接回；浏览器可视复核待做（Playwright Chromium 缺失）。证据：`docs/evidence/step-20/HYBRID-RESTORE.md`。

> **用户纠偏（2026-12-20 17:40，17:55 已实施，S-399）**：用户明确：①产品/入口/页面叫“智能写作”，不是“智能体”（智能体只是俗称）；②不得擅自做浅色大改版，旧页结构/配色或 LangBot 样式，不要在上面堆字；③模型选择放在输入框下方、可选，默认继承系统设置，可在系统设置里再添加其他模型，用于对话和写作。已按此恢复 `5b2f8c1` 前的原智能写作页和三份旧 CSS（文件名仍 `writing.html`）；导航/页面标题/设置分组/消息角色统一“智能写作”；移除旧更新按钮和陈旧提示，就绪时隐藏 readiness；模型栏加在输入框下方（默认继承系统设置、系统设置已有模型、管理模型入口 `_parent`，留在飞牛应用窗口内），对话会话级保存、写作仅本次；流式请求同时传 `model_uuid`/`writing_model_uuid`，显式空值清空会话模型。生产已重启到 `4241f52`（`73e40f4` 主体 + `4241f52` 链接修复）；appcenter running；FnOS 全新登录打开“智能写作”页，桌面/页面无“智能体”，图标和设置入口正常。**当前待用户验收恢复后的“智能写作”页；`5b2f8c1` 的浅色“智能体”页仅作历史。** 证据：`docs/evidence/step-20/WRITING-REWORK.md`、`writing-rework/`。

> **用户 18:12 后续指令与 S-377 第一轮（18:43 已上线）**：用户看恢复后的“智能写作”页后反馈“太丑、问题比较大”，但要求“先继续做，把闭环做完，界面后面再详细商量”。已登记 S-400（界面观感待详细商量，暂不改 UI），并启动第 20 步后 S-377 写作质量专项；开工卡 `docs/evidence/step-20/S377-OPENING-CARD.md`。第一轮已修：`pack` 对正式公文选 `gongwen` 版式（仿宋_GB2312 三号、固定 28 磅、公文版心、2 号小标宋标题）；标题取正文首行“发文机关+事由+文种”并去重；主送机关顶格、落款/成文日期右对齐；打包后 `format_audit` 自动核对；真实 pass/fail 写作冒烟通过。生产已重启到应用代码 `d06a87d`，`/healthz` 200、`/api/about` commit=`d06a87d`、App Center running。**18:48 生产检索首稿**：通过生产 API `retrieval=true` 跑出第 1 稿，`libs_used=用户提供资料+内部私有库`、素材 17 条（1+16）、`retrieval_error` 空；`format_audit` pass；会话“S-377 知识库检索验收（2026-12-20，可删）”保留供查看。终审 pass 但仍有 4 条 warn，内容尚未达到可宣布达标。**S-377 仍未闭环**：内容细抠与知识库检索质量、模板/五角色门禁进一步强化、3–5 稿真实用户验收待做；不得把 G5/S-377 写成全部通过。证据：`docs/evidence/step-20/s377/`、`s377/prod-kb/`、`S377-smoke-pass.log`、`S377-smoke-fail.log`、`S377-prod-kb.log`。

> **入口状态修复（2026-12-20 17:23–17:35，S-398）**：17:21 直接 `systemctl restart kb-next` 上线界面时，App Center 的探活撞到瞬时 `S 3`，状态从 `running` 落到 `start`；应用中心显示“启用”，**新登录的飞牛桌面没有“知识中枢”图标**。17:26 已执行 `appcenter-cli start trim.knowledgehub` 恢复 `running`，从 LAN 地址 `https://192.168.1.18:5667` 登录后桌面图标重新出现，双击打开写作页（内层 `agentFrame` = `/writing?embed=1`，console/pageerror 0）；当时页面名称/视觉已于 17:40 按用户纠偏调整，图标与 App Center 修复继续有效。`458d6d5` 在 `restart_app.sh` / `health_guard.sh` 重启成功后恢复 App Center，`3dcc38f` 增加每两分钟巡检兜底；`doctor.py` 增加“飞牛应用入口”检查。证据 `docs/evidence/step-20/ENTRY-APPCENTER.md`。**真正另一台电脑实机与用户最终确认仍待做。**

> **开工必读（2026-12-20 纠偏）**：严格按当前项目技术方案、开发手册和施工计划逐步执行；每步先过 `docs/施工计划-第二步智能体改版.md` §0 与 `AGENTS.md` 的开工硬闸门（开工卡六项）。范围只认文档，不认记忆和临场讨论；计划外只登记 `docs/ISSUES.md`。本轮口径：S-386（第 15 步微信入站文件修复）为计划内必需项；S-387（本地 Whisper/语音转写）为计划外、已清理（`27bb599`）；G6 的 R2 误判按手册纠正。G6 复核恢复后，第 2 轮独立复核结论为 **pass**（`docs/evidence/step-20/review-g6-round2.md`）。

## 当前状态

- **当前线上（2026-12-21 00:15，S-410/S-411 已实施）**：生产应用代码 `8d4e236`；内置 Skill 13 个；写前 3 角色 + 执行 5 角色；v2 Workflow 34 节点；旧 v1 已备份；写作页支持访谈阶段、方案确认条、刷新恢复；设置页可配置 8 角色与访谈轮数。真实小样会话 `49f0a995-6e0d-4ff8-8e17-9e8d764b0987`（测试，可删）已跑通 43.3s 确认卡 + 97.1s 成稿的具体记录见 `docs/evidence/step-21/`。`kb-next` active，App Center running；旧站 8770 混合入口不变。
- **当前线上（2026-12-20 22:05，S-403 + S-404 + S-405 + S-406 + S-407 + S-408 + S-409）**：入口是旧知识中枢 v0.0.110（旧站 8770）+ 新智能体核心（127.0.0.1:8765）混合；旧页面/旧数据恢复，新智能体只接“智能写作”入口；旧站“对话记录”已恢复。旧站系统设置已接入“智能写作”六节（模型/对话助手/渠道/流程与角色/插件与 Skill/权限与出站），旧模型服务/技能库/手机与配对入口移除。局域网直连 `http://192.168.1.18:8765` 由 `kb-next-gw` 接听并走同一混合路由；飞牛 socket/5667 入口不变。写作页“最近对话”可收起为全高“历史对话”竖条、深蓝“收起”按钮；模型栏在输入条发送按钮之前，素材按钮后有技能选择；输入框以金色描边/阴影与对话区分开。未新增进程或端口。
- **用户变更（优先）**：旧智能体整体停用；**不做旧微信 `token.json` 登录态迁移**，新版重新扫码；文件管理（第三步）按用户要求暂缓；知识图谱保持深色、只迁移数据接入，不做样式改版。
- **用户 18:12 后续指令（优先）**：当前“智能写作”界面观感太丑、问题较大，后面再详细商量（S-400；暂不改 UI）；先继续做、把闭环做完。写作质量 S-377 第一轮已上线（生产应用代码 `d06a87d`）。
- **命名口径（用户 17:40 定）**：用户可见的入口、页面标题、设置分组、消息角色统一叫“智能写作”；“智能体”只作口语/内部技术称呼，不得再改 UI 名称。
- **环境（2026-12-20）**：原六块 8T 盘组成的 `/vol1` 因 sdd/ata5 ICRC/Scsi parity 报错与整机挂死，已由用户关机拔除；现系统、`/vol2`、开发与生产 `8765` 都在 sdb 单盘上，`/vol1` 不存在。开发不要引用 `/vol1`，重载测试一次只开一类。
- **第 16 步用户壳落地**：Quart 产品壳提供智能写作、知识概览、语义检索、只读文档库、知识页读数、深色知识星图、评估优化（基础口径）、系统设置六个知识节；旧 `/agent` 302 到 `/writing`；`/admin/`、`/api/v1`、`/mcp`、`/api/im/*`、`/api/update/*` 继续 404。
- **用户壳包**：新增 `src/langbot/pkg/product/web_user/`（shell/knowledge/graph/materials 路由 + prefix/template 工具）。模板与静态资源在 `src/langbot/templates_user/`、`src/langbot/static_user/`；星图复用旧 `universe` 深色页；写作页按 17:40 用户纠偏恢复为原页与三份旧 CSS（文件仍为 `writing.html`），S-399 的模型选择已由 S-407 移入输入条发送按钮之前，素材后有技能选择。
- **产品入口（手册 3.3）**：`main.py` 先装配 `KB_*`/`LANGBOT_DATA_ROOT`/`API__HOST/PORT`，再调用 `langbot.__main__.main()`；完整 boot 在 `BuildAppStage` 注册同一套用户壳。开发启动门禁只检查核心运行时依赖（可选渠道依赖不拖垮主站）。
- **知识能力**：`KnowledgeService` 新增 `overview()`/`inventory()`/`kpages()`/`graph()`，用户壳检索/问答/文档/知识页/主题/图谱统计走同一线程池；不启 8766、不调用 MCP、无 HTTP 自调用。
- **第 17 步设置六节（已复核 pass）**：系统设置新增“智能写作”六节——模型、对话助手、渠道、流程与角色、插件与 Skill、权限与出站；模型/渠道复用第 13/15 步产品 API，对话助手新增固定 chat Agent 读写/测试，流程角色复用固定五步骨架，权限复用 policy；设置写操作加 local-service 审计。
- **第 20 步生产切换（2026-12-20，用户已指示继续）**：`kb-next.service`（prod, 127.0.0.1:8765）与 `kb-next-gw.service`（同一飞牛 socket/entry）已 active；旧 `kb-app/kb-api/kb-gw` inactive 且 disabled；旧 Node 微信桥与孤儿 api_server 已清；旧 worker 的 18 条 rag-stack cron 行保持、`.conv_sync.heartbeat` 持续；产品数据迁移 247 会话/1577 消息/6 附件、7 资料；appcenter status=running。**G6 纠偏（16:36 起）**：S-387 本地 Whisper 已清理（`27bb599`），`KB_ASR_*`/依赖/代码已移除，生产重启后 active；S-386 保留并按 M11 核对；F2/F3/F6 已修、F4/F5/F7 已收尾（见 `docs/evidence/step-20/`）。**G6 第 2 轮独立复核 pass（0 blocker/0 high/0 medium/0 low）**：`review-g6-round2.md`；独立 check 746+54、UI 60 项 FAIL:0。**待办**：用户最终确认、Word 实测与另机入口；正式回退演练已完成（23 秒往返）。**切换时点的“当前第一优先”是用户验收智能写作页；该项及设置接回已由 S-403/S-404 处理，后续待办以顶部 20:10 状态为准。**
- **第 18 步扩展中心（复核第 2 轮 pass）**：`builtin/extensions.json` 静态目录（5 个内置 + GoogleSearch GitHub Release / HelloPlugin GitHub 仓库示例）；支持本地 `.lbpkg`、GitHub/Gitee Release/仓库、Skill `.zip`；安装前拒绝缺许可/不兼容/`mcp`/`knowledge.*` 权限与 Page/Parser/KnowledgeEngine 组件；启停/卸载/挂接对话助手；关于页可读许可证与第三方清单。开发/生产默认启用 Plugin Runtime，Box 开发仍默认关闭。
- **复核修复（已复验）**：独立复核 `needs_revision` 的 B1/B2/H1/H2 与 M1–M7、L1–L5 已修：写作页消费 `text`/`role_progress`；前缀只留服务端改写；写作分支读会话资料；移除聊天页技能选择/导入；`/api/config` 读也白名单；docx 无 mammoth 降级；上传上限 30MB；完整 boot 补 product/status/about/404/安全头/关 CORS；未知 `?page=` 显式暂缓页；设置补“采集与同步”说明。证据 `docs/evidence/step-16-rework/`，台账 S-322–S-337。
- **设置知识节**：`product/knowledge_settings.py` 读写 `data/config/system.json` 里的知识侧白名单字段；拒绝 `ai.model`、模型密钥等智能体字段；模型/渠道/流程/扩展六节留到第 17/18 步。
- **路由地图**：`docs/ROUTE-MAP.md` 覆盖旧站 197 个路径+方法行，逐条写明保留/替换/删除/迁入设置/暂缓；`docs/legacy-routes.json` 是机器清单，`scripts/map_routes.py` 可重建。**71 条暂缓**（文件管理第三步、目录同步、外部采集、旧对话同步、运行环境、旧知识管理页等），不是隐藏 404。
- **旧系统**：`kb-next.service`/`kb-next-gw.service` active；旧 `kb-app/kb-api/kb-gw` inactive/disabled，旧 Node 微信桥与孤儿 api_server 已清；旧 worker 的 18 条 rag-stack cron 行保持（切换前 21 条动作行，现值 22 条动作行）；旧数据/回退点保留；未打 fpk，未推镜像。

## 本步验证（复核修复后，2026-12-20 11:15）

- `tools/smoke_step16.py`：真实 LangBot boot + Quart test client，**44/44 checks pass**（`docs/evidence/step-16-rework/smoke_step16.json`）。
- 定向（test_step16_user_shell + test_dev_core + test_webchat）**36 passed**；覆盖写作事件、前缀、写作资料区、配置白名单、docx 降级、上传上限、安全头/404/产品契约。
- `./scripts/check.sh` EXIT=0：**715 passed + 54 passed**（`docs/evidence/step-16-rework/check.log`）。
- UI 巡检：`matrix.py` 与 `audit.py` 覆盖 320/390/768/1024/1440 × 14 个页面，**各 70 项 `FAIL: 0`**；审计注入 `text`/`role_progress` 事件并断言可见，含 `settings-dirsync` 与“入口暂缓”页；证据在 `docs/evidence/step-16-rework/`。
- 真实网关：临时 unix socket 网关（prefix `/app/trim.knowledgehub`，上游 dev 18765）下 `/writing` 返回 `/app/trim.knowledgehub/api/chat/stream`、`/api/chat/session` 200、`universe.js` 返回同前缀 API，无双重前缀。
- 产品入口真实启动：`main.py --profile dev --port 18766`、`kbp.sh up` 均健康；`/admin/`、`/api/v1` 404。生产 `8765` 仍是旧 `rag-stack 0.0.109`，本步未切换。
- 独立复核：首轮 `docs/evidence/step-16/review.md` 为 needs_revision；第 2 轮 `docs/evidence/step-16/review-2.md` 为 **pass**（4 low 已收尾或记录）。

## 第 17 步验证（设置六节，独立复核 pass + 收尾）

- `tools/smoke_settings.py`：真实 boot 临时根，**28/28 checks pass**（`docs/evidence/step-17b/smoke.json`）：schema/策略/模型 provider（密钥不回显）/模型/默认模型/对话助手读写与校验/渠道与入站/流程角色读写与还原/扩展只读清单/`/admin/` 与 `/api/v1` 404。
- 定向回归：`test_step13_models.py`、`test_step15_channels.py`、`test_step12b_settings.py` 共 **39 passed**。
- `./scripts/check.sh` EXIT=0：**715 passed + 54 passed**（`docs/evidence/step-17b/check.log`）。
- UI：`matrix.py` 与 `audit.py` 覆盖 320/390/768/1024/1440 × 20 页（含六个智能体节），**各 100 项 `FAIL: 0`**（`docs/evidence/step-17b/`）。
- 浏览器交互：dev 根临时创建 Provider/模型后能保存/清理；保存/还原对话助手提示词；5 个写作角色可读写；12 个已装 Skill 可见；权限与出站保存成功；console error 0。
- 独立复核 **pass**（`docs/evidence/step-17b/review.md`：blocker 0 / high 0 / medium 2 / low 5）；7 项收尾已修（M1 补 8 项单测进 check.sh、M2 扩展 schema 改只读、L1–L5），台账 S-344–S-350。收尾复验：smoke 28/28、check **723+54** EXIT=0、UI 各 100 项 FAIL:0、`/runs` 200、未知字段 PUT 400、hashchange 通过。
- 第 18 步扩展中心已在下节交付；真实微信扫码与生产切换仍归第 20 步。

## 第 18 步验证（扩展中心，复核第 2 轮 pass）

- `tools/smoke_step18.py`：真实 boot + Plugin Runtime + Quart test client，**53/53 checks pass**（`docs/evidence/step-18/smoke.json`）：默认目录 7 项、本地 `.lbpkg` 安装/停用/启用/挂接/取消/重挂/停用后卸载清理对话助手工具、GitHub tag Release / 直接 Release / Gitee Release fixture 安装、4 类坏包被拒、启动失败回滚、31MB 上传 400、Skill zip 安装/缺许可拒绝/内置不可卸载/卸载、许可清单与路径拒绝、无市场/旧后台路由。
- `tools/smoke_settings.py`：第 17 步设置冒烟 **28/28** 仍通过。
- `./scripts/check.sh` EXIT=0：**733 passed + 54 passed**（`docs/evidence/step-18/check.log`；新增第 18 步单测 10 项）。
- UI：20 页 × 5 档 = **100 项 `FAIL:0`**，matrix 同 100 项 FAIL:0（`docs/evidence/step-18/`）。
- 浏览器交互：静态目录 7 项、上传 `.lbpkg`、工具显示 `ui_ping`、挂接对话助手后 chat-agent `tools` 含 `ui_ping`、取消挂接、卸载、关于页许可证按钮与全文；`page_errors=[]`、`console_errors=[]`（`ui-interactions.json`）。
- 生产保护：`GET http://127.0.0.1:8765/api/about` 200；`rag-stack` 未改业务代码/数据/服务；未打 fpk、未推镜像。
- 第 1 轮独立复核 needs_revision（0 blocker/1 high/3 medium/5 low，`docs/evidence/step-18/review.md`）；H1/M1–M3/L1–L5 已修（S-360–S-368）。
- 第 2 轮独立复核 **pass**（0 blocker/0 high/0 medium/1 low，`docs/evidence/step-18/review-2.md`）；新增 low 为构建临时目录残留（S-369，已修）；独立复跑 smoke 53/53、settings 28/28、check 733+54、UI 各 100 项 FAIL:0；真实外网安装默认 `google-search`、`hello-plugin` 成功。
- 缺陷台账 S-351–S-385（local 部署模式、兼容版本、启停入口、插件工具挂接、启用等待、Skill zip 导入、卸载清理、第 17 步契约更新、stdio 非 JSON 观察项、第 18 步两轮复核、第 19 步回归修复、第 20 步切换准备/切换）。

## 第 19 步验证（自动化回归与 1.0.0-rc.1 候选；G5 用户侧有条件通过，自动化复核 pass）

- 自动化回归全部通过：`smoke_step4`（检索 3.62s，基线 3.32s）、`step10` 10 项、`step11` 13 项、`step12` 38 项、`step12_data_root` 10 项、`step13` 37 项、`step14` 42 项、`step16` 44 项、`step18` 53 项、`settings` 28 项、`skills` 23 项、`channel` 31 项、`webchat`、`native_core`、`native_agent` 26 项 CHECK全true、`writing` pass/fail、`writing_route`；`./scripts/check.sh` EXIT=0（733+54）。证据 `docs/evidence/step-19/`。
- 写作真实模型：pass 42.57s（基线 45.59s）、fail 91.77s（基线 95.91s）；首次 pass 终审 JSON parse_error 后 fail-closed，已加固 `_parse_json_object` 并重跑 pass；fail 冒烟仍如实未通过。
- 备份/恢复：新增 `scripts/backup.sh`、`scripts/restore.sh`；真实数据根 71 文件/11.34MB 演练，归档 sha256、清单逐文件、SQLite integrity 全通过；副本恢复 `diff -r` 0 行（`docs/evidence/step-19/backup-restore/`）。
- 产品版本候选：`1.0.0-rc.1`（pyproject/version.py/`__init__`/测试同步；正式 1.0.0 待 G5 最终确认与 G6 收尾）。发布内容清单、回退点、Open Issues 见 `docs/REGRESSION-1.0.0-rc.1.md`；用户验收记录模板 `docs/evidence/step-19/USER-ACCEPTANCE.md`（待填）。
- 旧系统保护：旧 `kb-app`/`kb-gw` active，旧 cron 完整，旧 `/api/about` 200；`kb-api.service` 重启循环（S-378），8766 由孤儿 `api_server.py` PID 2016 服务；新 `kb-next-gw` inactive；未打 fpk、未切换生产。切换时需停 kb-api 并清孤儿。
- **验收记录**：用户 2026-12-20 验收真实通知样张“总体还行”，但排版/内容/知识库/模板/流程校核不足，并指示“暂时先这样，继续下一步，等干完了我们来抠这个细节”；G5 用户侧按有条件通过记录，自动化部分独立复核 pass（`docs/evidence/step-19/review-g5-automated.md`），写作细抠列为 S-377 后置。未完成项：真实 3–5 稿细抠、终审失败稿验收（已记录 fail 冒烟）、渠道窗口复验；不得写成 G5 全部通过。

## 本步交付

| 项 | 结果 |
|---|---|
| 用户壳 | `web_user/routes_shell.py`、`routes_knowledge.py`、`routes_graph.py`、`routes_materials.py`；`templates_user/main.html`、`writing.html`；`static_user/**` |
| 产品入口 | `product/entry.py` 调完整 LangBot boot；`core/stages/build_app.py` 注册用户壳；`core/bootutils/deps.py` 只门禁核心依赖 |
| 知识设置 | `product/knowledge_settings.py`；`/api/config` GET/POST；`/api/settings/status` |
| 设置六节 | `product/settings/{chat_agent,workflow,extensions}_api.py`、`audit.py`、`templates_user/main.html`、`static_user/ui-v2/settings-agent.js`；智能写作六节与写审计 |
| 知识服务 | `KnowledgeService.overview()/inventory()/kpages()/graph()`；`routes_knowledge.py` 检索/问答/文档/知识页/主题/评估 |
| 星图 | 旧 `universe` 静态页 + `nebula_data`/`nebula_tree`/`nebula_layout` 适配 `kb_core`；`/api/nebula*` |
| 写作页 | `/writing`（旧 `/agent` 302）；按 S-399 恢复原智能写作页与三份旧 CSS（文件仍 `writing.html`）；输入条发送按钮前模型选择、素材后技能选择；资料区兼容 `/api/agent/materials*` |
| 路由地图 | `docs/ROUTE-MAP.md`（197 行）、`docs/legacy-routes.json`、`scripts/map_routes.py` |
| 测试/巡检 | `tests/product/test_step16_user_shell.py`、`tools/smoke_step16.py`、`tools/ui/{matrix,audit}.py`、`docs/evidence/step-16/` |
| 扩展中心 | `builtin/extensions.json`、`product/extensions.py`、`product/settings/extensions_api.py`、`templates_user/main.html`/`settings-agent.js`、`docs/evidence/step-18/` |
| 测试/巡检（第 18 步） | `tools/smoke_step18.py`、`tests/product/test_step18_extensions.py`、UI audit/matrix、浏览器交互 |
| 缺陷台账 | S-313–S-399（第 16–20 步复核、回归与切换修复） |

## 已知 / 偏差（不藏）

- **文件管理第三步**：按用户要求暂缓；文档库只读，上传/目录树/新建改名移动删除/查重/入库触发未迁入（见 `ROUTE-MAP` 中“暂缓”逐条）。
- **其他暂缓**：目录同步、外部采集、旧对话记录同步、运行环境页、完整评估器与图谱节点详情未迁入；本步只做用户壳核心与基础评估口径，不冒充完整知识管理后台。
- **飞牛入口**：第 20 步已切换生产单元并关闭 8765 局域网直连；本机以 LAN 地址 `https://192.168.1.18:5667` 全新登录桌面点图标验证智能写作页（S-398/S-399）；实际另一台电脑实机仍待做。
- **第 17 步**：智能写作六节（模型/对话助手/渠道/流程与角色/插件与 Skill/权限与出站）已接入并通过独立复核；旧模型/技能写/手机配对入口已移除。
- **第 19 步候选边界**：版本候选 `1.0.0-rc.1` 已获用户有条件验收并继续到第 20 步；写作质量细抠 S-377 后置；正式 1.0.0 仍待 G6/G5 的最终确认。
- **真实微信扫码与收发**：已扫码；文字/图片通过；Word 文件待用户复验；G6 独立复核第 2 轮 **pass**。
- **检索模型路径**：本步不会复制/生成向量模型；真实检索需要 `KB_ONNX_MODEL` / `KB_MODEL_PATH` 指向只读模型文件（当前在旧仓库 `rag-stack/models/` 下）。未设置时 `/api/search` 会诚实返回 503（UI 巡检会报 console error），设置后 200；生产切换时在部署配置里补齐。
- **独立复核**：第 16 步第 2 轮 **pass**（0 blocker/0 high/0 medium/4 low，见 `docs/evidence/step-16/review-2.md`）。第 17A/17B **pass**（0 blocker/0 high/2 medium/5 low，见 `docs/evidence/step-17b/review.md`）；2 medium/5 low 已收尾，见 S-344–S-350。第 18 步复核第 2 轮 **pass**（0 blocker/0 high/0 medium/1 low，S-369 已修）。
- **第 18 步已知边界**：扩展中心已完成本地 `.lbpkg`、GitHub/Gitee Release/仓库、Skill zip；第 2 轮独立复核已实际外网安装默认 `google-search` 与 `hello-plugin`（sha 与目录一致）。插件 Tool 只挂接对话助手，写作角色仍只允许内置只读工具；Box 开发仍默认关闭。stdin/stdout 控制通道偶发非 JSON 输出被上游跳过，作为低风险观察项（S-359）。
- **硬件**：sdd/ata5 已随六块 8T 盘拔除；当前无 `/vol1`。若后续要恢复大容量数据盘，另起维护窗口，不与开发验收混跑。

## 第 20 步切换与 G6 纠偏

- 证据：`docs/evidence/step-20/SWITCH.md`（切换动作、迁移数字、发现与验证、未完成项）；`OPENING-CARD.md`（G6 纠偏开工卡）、`M11-S386.md`、`REVIEW-CORRECTION.md`、`ROLLBACK.md`（含 F7 runbook）、`G6-CLOSURE.md`、`check-g6-cleanup.log`、`systemd-sync-g6.txt`、`g6-cleanup-health.txt`、`ui-g6-cleanup.log`、`ui-provider-key-check.json`。
- 备份：`kb-backups/product-switch-20261220/`（旧 data 1.08GB、旧 sources 9.6GB、新 product 16.9MB、旧 unit/cron/app center 生命周期脚本）；旧 nightly `20261219_033002` 仍在。
- 切换核心：新 `kb-next`/`kb-next-gw` active；旧 `kb-app/kb-api/kb-gw` inactive/disabled；`trim-app-ctl` 与 app `cmd/main` 改指新单元；cron 主站健康/重启/doctor 改指新脚本，旧 worker 的 18 条 rag-stack 行保持；旧 `kb_entry_health` 保留。
- 验证：`/healthz` 200、`/api/version` 1.0.0-rc.1 prod、`/api/search` hybrid、`/api/ask` mode=llm、`/api/knowledge/overview` docs=5818/chunks=107716、gateway unix socket `/writing` 200、appcenter running、UI Playwright 无错误、`product_conversations=247`/`transcript=1577`。
- 切换中处理：旧 kevin crontab 的 managed block 仍在 15:36 拉起旧 api/Node 桥，已清掉并杀进程；新 `/healthz` 是 `code:0` 口径，新 guard 已改判；旧 doctor 已替换为新 `scripts/doctor.py`（保留旧 worker 检查）。
- 未完成：用户最终确认、Word 端到端复验、另一台电脑入口实测。真实微信已扫码登录（15:45），文字/图片通过；S-386 文件正文（计划内）保留待复验；S-387 本地 Whisper（计划外）已于 `27bb599` 清理。正式回退演练已完成（15:42:51–15:43:23，23 秒往返，worker 心跳连续）。
- **G6 纠偏执行（16:36 起）**：开工卡已写入 `docs/evidence/step-20/OPENING-CARD.md`；S-387 代码/依赖/`KB_ASR_*` 清理并生产重启后 active；`deploy/systemd/kb-next.service` 与线上 unit diff=0；F3 设置页 Provider Key 字段已对齐、F6 Office 损坏文件统一报 `ArtifactError`；F4/F5/F7 文档与 runbook 已收尾，F1 随语音清理失效。`./scripts/check.sh` = **746 passed + 54 passed**，EXIT=0；UI 巡检 100 项 **`FAIL: 0`**，真实浏览器 Provider 显示“Key 已设置”（`ui-provider-key-check.json`）。**本地语音模型目录 464M 仍在 `models/asr/faster-whisper-small`，未接入任何进程/配置（删除需用户授权）**。**G6 第 2 轮独立复核 pass**：`docs/evidence/step-20/review-g6-round2.md`（R1/R2 已关闭，F1–F7 0 阻塞；独立 check 746+54、UI 60 项 FAIL:0）。
- **用户 17:40 界面纠偏（S-399，17:55 上线 `4241f52`）**：恢复原智能写作页，导航/页面/设置分组统一“智能写作”；模型选择放在输入框下方，默认继承系统设置，选项来自系统设置，管理模型入口在飞牛应用窗口内打开设置（`_parent`）；对话会话级保存、写作仅本次；显式空值可以清空会话模型。验证：check **747+54 EXIT=0**、smoke **RESULT PASS**、UI audit **100 项 FAIL:0**、matrix **5 档×20 页 FAIL:0**、stub/浏览器拦截与 FnOS 全新登录实测通过（`docs/evidence/step-20/writing-rework/`）。**当前页待用户验收。**
- **历史：浅色“智能体”页（17:00–17:22，`5b2f8c1`）**：曾按“替换旧窗口”把 `/writing` 改为浅色新页、导航/标题改“智能体”；用户 17:40 否决该改版与改名，已由 S-399 撤回。历史证据 `docs/evidence/step-20/NEW-AGENT-UI.md`、`agent-ui/` 保留，不再代表当前界面。

## 下一步

**2026-12-20 20:50：第一版任务树已终止**。20 个施工步骤、G6 独立复核、生产切换、S-404 设置接回、S-405 的 8765 入口恢复均已完成；任务树显示 done / 100%。S-377 内容细抠、知识库召回质量、模板/五角色门禁强化、3–5 稿真实用户验收，以及微信 Word 文件复验、用户最终确认、另机入口，已从本次计划退役，转到下一版后置清单，不计入本次完成。前者不要写成已闭环。

第 20 步 G6 独立复核第 2 轮已 **pass**；用户 17:40 纠偏已落地（S-399），应用代码其后更新为 `d06a87d`（S-377 第一轮）；生产当前 `/healthz` 200、`/api/about` commit 显示仓库 HEAD（随文档提交变化属正常），appcenter running。用户 18:12 表示界面后面再详细商量（S-400），先继续做把闭环做完。S-377 第一轮已上线并按实交付：正式公文 DOCX 使用 gongwen 版式、正式标题去重、主送顶格、落款/日期右对齐，打包后自动版式校验；真实 pass/fail 写作冒烟通过（`docs/evidence/step-20/s377/`）。18:48 生产 API 真实检索首稿已跑通：命中用户资料 + 内部私有库 16 条、`retrieval_error` 空；但终审仍有 4 条 warn，知识库召回质量与内容细抠未完成。**S-377 剩余：内容细抠/知识库召回质量评价、模板/五角色门禁强化、3–5 稿真实用户验收；当前不得把 S-377 写成闭环。** 工作规则：界面设计（S-400）暂不动；文件管理第三步、图谱样式仍缓；不提前打 fpk、不推镜像；G6 的人工项（用户最终确认、Word 复验、另机入口）继续保留。
