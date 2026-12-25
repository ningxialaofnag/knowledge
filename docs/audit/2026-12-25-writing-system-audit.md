# 知识中枢 2.0 系统性审计报告（写作专项 + 全仓）

- 审计日期：2026-12-25 21:05–21:20（Asia/Shanghai）
- 审计基线：`sync-055` / `8336186f` / version **2.0.0**；工作区干净
- 性质：**只读源码审计 + 只读复现探针**。未修改产品代码、配置、服务、数据、端口；未访问 NAS。
- 审计方式：主审计通读写作主链路与发布/迁移相关代码；5 个只读子审计分别覆盖 `kb_core/writing`、写前/路由状态机、A1–A8 执行与工具、技能/迁移/打包、写作 UI/API；对关键结论做了独立探针复核。
- 基线测试：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1185 passed + 103 passed，exit 0**。测试全绿与本报告并不矛盾：多处缺陷位于 mock 没覆盖或测试固化了旧口径的分支。

## 结论摘要

本轮共登记 **50 条待修/待决问题**：高 **17** 条、中 **23** 条、低 **10** 条（原有已知遗留另列，不重复计数）。

最应先处理的是：

1. **换写作包后仍沿用旧包的 profile / plan / evidence**：用户点“按新包重写”或确认前换包，确认卡显示新包，实际仍按旧文种结构运行。
2. **成品质量门禁存在多处失效或误判**：无依据事实大量漏检、合并事实句被数字核查误杀、模型自检不构成门禁、章节检查可被正文关键词骗过、带正确年代的标准被误报、时间窗口悄悄用区间外材料。
3. **长稿编辑会截断 24000 字后继续**；换包/失败/重启会把写前状态卡死或把确认卡误当正文。
4. **所选写作模型对 A5/A6 并发审校不生效**；A5/A6 判失败仍可被 A8 放行。
5. **升级迁移**：v2 写作工作流迁移未补齐最新审校清单输入，会在 `validate_writing_skeleton` 失败。
6. **技能安装安全**：URL 安装存在 DNS rebinding SSRF；旧 zip 上传通道缺少 kbx 元数据和统一安全校验。

---

## 一、高优先级（17 条）

### S-511｜高｜换包后仍沿用旧包的文种 profile、方案与证据

- 证据：`kb-next/src/langbot/pkg/product/writing_prep.py:2366-2404` 的 `_apply_route_plan` / `adjust_route` 只换 `route_plan`；`decide_switch` 仅在 `new_task != old_task` 时重写 `plan/evidence/plan_text`（:2685-2695），`profile_id`、`need_brief.genre`、旧 `brief` 一直保留。运行时 `writing.py:4715-4719`、`:3244-3252` 直接使用旧 `profile_id`，其固定 `sections` 会覆盖新方案。
- 复现：用 `tests/product/test_writing_switch.py` 的夹具从 `gongwen + writing-task` 换到 `lunwen + writing-task`（确认前 `adjust_route` 和写后 `rewrite` 都测）：`skills=['lunwen','writing-task']`，但 `profile_id='notice'`、`plan.sections=[{'title':'事项'}]`、`need_brief.genre={'id':'gongwen','name':'通知'}` 原样保留。
- 影响：用户确认“用论文包写”，实际仍按通知档案四节与旧方案/旧证据撰写；确认卡与实际运行不一致。违反 2.0“确认卡可改可切、按新包重写”的核心语义。
- 方向：换包时使旧 `plan/evidence/plan_text/profile_id/need_brief.genre` 失效，按新路线重跑 A2/A3 或明确提示“沿用旧方案”；`confirm` 校验 `profile/plan/brief` 与 `route_plan` 同源。

### S-512｜高｜确认后在成稿前失败也被标成 `body_written=True`，旧版本正文会退成确认卡

- 证据：`writing_prep.py:2699-2748` 的 `finish` 以 `confirmed_at` 且 `status in ('completed','failed')` 即置 `body_written=True`；`has_written_body`（:962-967）同口径。普通异常（`webchat.py:1657-1685`、`:2104-2113` 的 `writing_not_ready`）没有专门回退，只有 readiness 走 `reopen_after_readiness`。随后 `_body_for_version`（:2540-2566）在无 `last_body/case draft` 时取“最后一条 assistant 文本”，会把确认卡方案当作正文存档。
- 复现：确认后令工作流在产出前抛普通异常，得到 `status=failed, body_written=True, last_body='', case_id=''`；再发新请求时归档版本 `body` 为“【方案已备好，确认后写正文】…方案标题”。
- 影响：未生成任何正文就触发“写后换包先确认”护栏，版本号被推进，历史“旧版本正文”变成确认卡；重试体验和版本历史均被污染。
- 方向：只有拿到非空正文/交付物（或 case 的有效 draft）才设 `body_written`；模型前普通失败回退 `awaiting_confirm`；`_body_for_version` 只接受明确标注的正文来源。

### S-513｜高｜`status='writing'` 无租约/超时恢复，崩溃或重启可让会话永久锁死

- 证据：`writing_prep.py:2271-2273` 先持久化 `status='writing'`；`run_message`（:1640-1641）、`adjust_route`（:2394-2397）、`request_switch`（:2416-2417）都拒绝 writing；`webchat.py:1418-1419` 对非 chat 路由拒绝；唯一回写是 `webchat.py:1672-1687` 的 `finally`，其异常只记日志。全仓无超时/租约/启动清扫/“取消写作”入口。
- 触发：写作期间服务崩溃、被杀、宿主重启、SSE 异常退出或 `finish` 持久化失败。当前 Mac 还有每日 06:00 自动重启（已知 S-510）。
- 影响：该会话此后一直报“这篇稿正在写作中，等当前流程结束再发”，历史也停在 writing，只能改库；没有用户可操作恢复路径。
- 方向：确认时写 `started_at`/租约与 run_id；启动或下一次请求时对账超时 state/pipeline/case 并回退；`finish` 幂等且失败可重试；提供显式取消/放弃。

### S-514｜高｜同一请求并发/重试无幂等，重复提交会跑两轮访谈

- 证据：`webchat.py:2666-2734` 先读状态再开 SSE；`writing_prep.py:1625-1660` 用 `asyncio.Lock` 串行但不识别重复消息；无 `client_msg_id`/请求去重/版本 CAS。第二个请求拿到锁时把第一个已完成的轮次当作“新一轮回答”。
- 复现：初始 `answer_rounds=0`，并发两次相同 `run_message(... skills=[...])` → A1 被调用 2 次、`answer_rounds=2`、transcript 4 条（2 user + 2 assistant），状态退回 `interviewing`；若第一个已到 `awaiting_confirm`，第二个会清掉 `route_plan/skills` 并重新提问。
- 触发：双击发送、两个标签页、网络重试、客户端超时重发。
- 影响：重复消耗模型调用、轮次翻倍、确认卡被清、手工选择丢失。
- 方向：客户端幂等键 + 锁内检查已处理消息/状态版本；重复请求返回原结果，禁止重复推进。

### S-515｜高｜A1 产出的 `need_brief.constraints` 未进入 `brief` / 方案 / 写手提示

- 证据：`writing_prep.py:2050-2057` 只把 `genre/audience/format` 同步回 `brief`，不处理 `constraints`；`_plan_and_evidence` 的 `plan_context` / `evidence_context`（:2126-2145）只有 `brief/profile/user_materials`；`_brief`（`writing.py:1116-1131`）只渲染 `brief/plan/evidence`。`need_brief.constraints` 在 `_need_parts` 也不参与路由。
- 影响：A1 在访谈中确认的硬约束（字数、口径、禁止项、报送时限等）可能既不在确认卡“必须写”，也不进 A2/A3/A4 提示；直到终审才发现缺漏。与 T2-1“把 need_brief 固化供后续使用”的目的不符。
- 方向：把 `need_brief.constraints` 合并进 `brief.must_include` 或单独渲染进正确性/约束提示；确认卡显示；旧状态迁移时提示缺失。

### S-516｜高｜修改/审校/润色原稿被硬截 24000 字，丢尾且可把润色回退成截断稿

- 证据：`writing.py:3392-3401` 取原稿后 `original_draft = original_draft[:24000]`；任务图直接使用 `{{ prepare.result.original_draft }}`（`:2179/2199/2243`）；`writing.py:3985-3989` 的润色结构比对拿截断 `original_draft` 与完整 `revised` 比较。接口允许输入到 100000 字（`writing_operations.py:30,68-71`）。
- 影响：>24000 字的原稿尾部不进入模型；润色结构比对几乎必然失配，回退到被截断的 `current`，用户拿到丢尾稿且无截断提示。
- 方向：case 存全文并分段处理；仅在日志/提示中截预览；结构/数字/差异校验基于全文，记录覆盖范围。

### S-517｜高｜写作页当次选择的模型不会应用到 A5/A6 并发审校

- 证据：`_graph_for_run` 只在本次局部 graph 上 `_set_role_models(override=True)`（`writing.py:3115-3123`）；`parallel_review_case` 另从 `_stored_workflow()` 取持久化图（`:3764-3775`），再用其中 `node.config.agent` 调 `run_agent`（`:3848-3860`）。case 的 `model_uuid` 只用于自检/返回。
- 影响：选非默认写作模型时，A4/A7/A8 用新模型，A5/A6 仍用旧角色模型；返回 `model_uuid` 又显示统一的当次模型，结果不可复现、模型对比失真。
- 方向：把本次运行解析后的 graph/角色模型传给并发审校 operation，并在 payload 层断言实际模型。

### S-518｜高｜A5/A6 审校失败不阻断最终交付，只剩 A8 一道信任门

- 证据：默认工作流两个终审门禁都写死 `ignore_reviews: True`（`writing.py:1484,1659`）；`gate_final_case` 在 `ignore_reviews` 时 `all_pass = bool(gate.pass)`（`:4352-4354`）；测试 `test_final_gate_can_sign_the_revised_draft_after_old_review_flags`（`test_writing.py:1055-1090`）明确固化“A5 fail、A6 pass、A8 pass → all_pass=True”。
- 影响：A5 结构审/A6 事实审判失败后，只要 A8 模型回 pass 且确定性项通过就能打包“已通过交付物”；与文档“正式公文 A1–A8 完整门禁”的口径有冲突。虽可解释为 A7 改稿后旧审校结论失效，但系统没有确定性校验确认被指出的高强度问题确实已修复。
- 方向：确认产品口径。若 A5/A6 仍为门禁，应由 A7 改稿后的文本逐条闭环并阻断未关闭项；若 A8 为唯一权威，应改文档与命名，不把 A5/A6 的结果标成“未通过门禁”。

### S-519｜高｜无依据断言检测只覆盖窄规则，普通编造事实直接漏标

- 证据：`kb_core/writing/draft.py:96-140` 的 `mark_unsupported` 只在有数字/标准号/`CLAIM_RE` 词或命中覆盖阈值时打标；普通陈述不检查。`REF_RE` 的 `/[^\s，。；、（）()【】]{2,}` 会把斜杠后整段（含数字）一并摘掉。产品 `writing.py:3505-3512` 的 `selfcheck_case` 只调 `audit.audit`（只检查已有 MARK），没有调用 `mark_unsupported`。
- 复现：`mark_unsupported('系统采用国密算法加密存储，由信息中心负责日常运维。', materials=[{'text':'本单位采用自主架构。'}])` → `unsupported=[]`；`_strip_refs('系统 A/BC架构承载1000台设备。')` → `'系统 A 。'`。
- 影响：无数字、无断言关键词的人员、选型、流程、结论可无标记进入定稿；违反“无素材依据必须打标”的硬契约。
- 方向：改为逐句依据/蕴含判定并输出结构化疑点；引用/路径正则只去掉已识别引用，不吞正文数字；自检必须重新计算无依据集合。

### S-520｜高｜数字核查拿“最相似单条素材句”当全集，误杀合并多个事实的正确句子

- 证据：`kb_core/writing/audit.py:185-223`（尤其 `:204-214`）先找最相似单句 `best`，再要求草稿所有数字都出现在 `best` 中，而不是在该指标的所有素材句里找；高级别行会进 `_det_items` 的 `det-high` 阻断终审（`agents.py:217-228`）。
- 复现：素材“项目A的经费预算为500万元。项目B的工期为30天。”，草稿合并写“项目A的经费预算为500万元，项目B的工期为30天。” → 产出高风险行：`草稿数值（30）与素材原文（500）不一致，同一指标「经费」口径需核对`。
- 影响：正确的多事实合并句被误判，终审可被错误打回、用户被要求改不存在的问题。
- 方向：按指标词/数字逐项对全部相关素材句核对，不做“单句全数字集合”比较。

### S-521｜高｜模型强制自检发现的问题一律记为“中”，永远不会触发高风险硬门禁

- 证据：`kb_core/writing/audit.py:255-290` 的 `_llm_rows` 与 `writing.py:3612-3620` 的 `_model_audit_rows` 都将严重度固定为 `'中'`；`_det_items`（`agents.py:217-228`）只把 `'高'` 纳入 `det-high` fail。
- 影响：模型发现“应写未写/漏强制性要求”等只能增加评分扣分和待确认清单，不会阻止 A8 判定 pass；模型自检核心产品价值未接入门禁。
- 方向：模型行按契约校验严重度或单列强制项；至少对“强制性要求未写”接入硬门禁/人工确认。

### S-522｜高｜章节完整性用正文子串搜索，整节缺失可被“问题/要求/依据”等字样骗过

- 证据：`kb_core/writing/workflows.py:299-313` 的 `_section_hits` 在标题解析失败时用整篇正文 `joined/full`，`SECTION_ALIAS` 含“问题、要求、依据、范围、结论、措施”等泛词（`:283-296`）；起草门禁 `:331-336` 和 `audit._check_sections`（`audit.py:226-236`）共用它。
- 复现：`_section_hits('本次会议对问题进行了研究，要求限期整改。', ['存在问题'])` → `(1, [])`；无任何正式章节标题也判章节齐全。
- 影响：起草漏写整个章节不被门禁/自检拦截，终审确定性检查也放行。
- 方向：只对识别出的标题行（及受控同义标题）做精确匹配，正文不得参与。

### S-523｜高｜时间窗口会悄悄补区间外材料，提示词不显示标记，素材清单还写“未使用区间外素材”

- 证据：`kb_core/writing/router.py:146-179` 的 `_apply_time_window` 在区间内不足 `min_keep` 时用区间外材料填补，只写 `out_of_window=True`；`:259-267` 对话无命中时直接返回 `cf.nearest()` 的区间外材料。`draft.py:158-165` 的 `_materials_block` 不显示 `out_of_window`；`pack.py:621-625` 对 `mode=conv` 固定写“未使用区间外素材”，随后 :632-634 又可能写“退回最近日期（区间外）”。
- 影响：用户要求“最近三天/两天”时，旧材料仍被写进正文而模型不知道，素材清单声明与事实相反；外部标准日期还依赖路径/标题而非结构化 `impl_date`。
- 方向：默认严格窗口，补料需显著标注到模型提示；删除错误声明；日期优先使用结构化日期。

### S-524｜高｜已正确写年代号的现行标准仍被判“未标注年代号”高风险

- 证据：`kb_core/writing/audit.py:62-80` 用完整 `std_no`（含年代）做 `current` 的 key，又用 `re.escape(key) + '[—-]\d{4}'` 判断是否带年代号，等于要求 `GB/T 22239—2019—年份`；建议还把 `impl_date` 当版本号。
- 复现：素材 `std_no='GB/T 22239—2019'`、正文“按 GB/T 22239—2019 执行。” → 返回严重度“高”的“标准号未标注年代号”行，并建议“改用现行有效版本 2019-12-01”。
- 影响：正确引用标准被终审阻断/改坏，属最常见的错误指导。
- 方向：统一解析基础号+年代号，只在缺年代或年份更旧时提示；建议取规范标准编号，不取 `impl_date`。

### S-525｜高｜v2 写作工作流升级在骨架校验处失败（升级即 503）

- 证据：`writing.py:2969-2988` 对 `writing=v2` 先 `_migrate_v2_review_parallel_graph`、置 `migrated=True`，不再执行 `_ensure_review_checklist_inputs`；`_migrate_v2_review_parallel_graph`（:2917-2951）只重接边/补并发节点，保留旧 A5/A6 节点旧输入；随后 `validate_writing_skeleton`（:2988）要求节点配置与当前内置骨架完全一致。
- 复现：用当前骨架构造缺失清单引用的真实 v2 图（无 `review_parallel`/旧四节点 `input`），执行迁移后 `validate_writing_skeleton` 抛 `ProductWritingError: 默认写作 Workflow 节点配置被改动…['review_detailed','review_detailed2','review_initial','review_initial2']`；对结果调用 `_ensure_review_checklist_inputs` 返回 `True` 说明漏调该函数。
- 影响：从 v2（1.6.x 旧库/旧安装）升级到当前代码的首次 `ensure_workflow` 失败，写作设置/写作运行 503。当前本地干净实例已是 v3，不触发；这是升级路径问题。现有 `test_ensure_workflow_migrates_v2...` 的 fixture 是从当前图删节点而来，已含新清单，未覆盖真 v2。
- 方向：v2 迁移后同轮执行两个 `_ensure_*` 迁移并在 `validate` 前断言；增加真 v2 fixture。

### S-526｜高｜技能 URL 安装存在 DNS rebinding SSRF

- 证据：`kb-next/src/langbot/pkg/product/skill_install.py:131-185` 在 `validate_public_https` 里先 `socket.getaddrinfo` 校验公网地址；`:905-921` 的 `_download` 之后让 httpx 对同一 hostname 重新解析并连接，未固定到已验证的 IP；每跳重定向同样“先校验、再重新解析”。入口只靠 `X-KB-Shell: 1` 自定义头，不是身份认证；聊天中解析出的 URL 还能触发 `auto_install_url`（`webchat.py:1817`）。
- 影响：攻击者可让域名校验时解析公网、实际连接时解析 127.0.0.1/内网，借服务端访问本机管理接口或内网 HTTP 服务。
- 方向：解析一次后固定连接 IP（保持 Host/SNI），或连接后校验对端 IP；考虑对重定向目标同处理。

### S-527｜高｜旧 zip 上传入口安装的技能无 kbx 元数据，无法改名/启停；且绕过统一安全校验

- 证据：`extensions.py:885-926` 的 `install_skill_zip` 直接 `repository.import_skill_zip`，不写 `kbx_skill_meta/install/alias`；`skill_meta.py:933-938` 在 `install is None` 时抛 `skill_not_found`；`skill_naming.py:379-500` 改名/启停依赖它；设置页却对全部显示启停/改名。`extensions.py:928-970`/`:331-363` 只检查 zip 路径、条目数/大小与许可，缺 URL 通道的脚本/凭据/正文预算校验（`skill_install.py:390-548`）。
- 触发：设置页“上传 zip”装包后点启停/改名，或上传含 `.py/.sh`/密钥的 zip。
- 影响：软件包安装成功但改名/启停 404；不安全技能包可绕过自动安装同款校验。
- 方向：上传与 URL 共用 `analyze_skill_package` 与 `sync_skill`；安装成功后补录元数据并加“上传→改名/启停”回归。

---

## 二、中优先级（23 条）

### S-528｜中｜显式跨年日期区间被解析成同一天
- `timefocus.py:54-65` 的 `_RANGE_ISO` 只捕获起始年份，第二段 `2027-01-02` 仍按起始年构造；`until < since` 时直接置 `until=since`。
- 复现：`detect('2026-12-30 至 2027-01-02')` → `since=until=2026-12-30`。
- 影响：区间被压成一天，其余日期材料被剔除；修复：解析第二段显式年份，校验顺序。

### S-529｜中｜检索后端异常被吞成“没有素材”
- `router.py:57-62` 内部库每个查询 `except Exception: continue`；`:100-104` 外部库异常返回 `([], False)`。`writing.py:3280-3294` 只有 `route()` 整体抛异常才写 `retrieval_error`。
- 影响：向量库/外部库故障时报告说“无召回”，用户被要求补资料，实际错误被掩盖；修复：汇总 `retrieval_errors` 并区分“正常无命中”和“检索失败”。

### S-530｜中｜“无依据句占比”拿句数除字符数，阈值基本永不触发
- `workflows.py:350-355`：`ratio = unsupported / max(len(re.sub(r'\s','',text)),1)`，分子句数、分母字符数；`agents.py:211` 终审又固定传 `0`。
- 影响：400 字、5 个无依据句显示 1%；阈值 35% 失效；修复：句/句或字符/字符统一计量，并传真实 `audit.ungrounded`。

### S-531｜中｜模型强制自检只审前 7000 字，失败静默降级
- `writing.py:3578-3580` 将素材块和草稿都 `[:7000]`；`:3602-3604` 任意异常 warning 后返回 `[]`；`audit._json_array` 解析失败也返回 `[]`；只有 `model_rows` 非空才写 `model_checked=True`（`:3512-3529`）。
- 影响：长稿后半从未被模型自检；模型超时/坏 JSON 与“检查通过”无法区分；修复：分块覆盖并记录尝试/失败/覆盖区间。

### S-532｜中｜JSON 解析与严重度 fail-open
- `writing.py:889-905` 的 `_parse_json_object` 返回第一个可解析 `{...}`，正文里回显的 JSON 可能先被取到；`_severity`（:916-927,945）把未知/缺失严重度降为 `medium`；review gate 只看 `high/blocker`。
- 影响：严重度 `critical/P0/严重` 等被降级放行，或拿到错误 JSON；修复：严格解析 JSON 结构，拒绝未知严重度，不静默降级。

### S-533｜中｜`writing_prep` 与 `writing_pipeline` 各用一把锁对同一 `meta_json` 整份读改写；pipeline 无 run_id
- `writing_prep.py:1328-1334` `_persist` 只 get→改 `writing_prep`→`conversations.update(meta=...)`；`webchat.py:382-418` 的 `_persist_pipeline/_update_pipeline` 只持 `_pipeline_lock`；`conversations.py:214-254` 整份覆盖 `meta_json`。`writing_pipeline.py:95-107` 无 run_id，`apply_writing_event` 只按 role/round 合并。
- 触发：同会话双流、pipeline 进度与 prep 状态回写交错。影响：丢失手工选择/进度或状态倒退、旧事件改当前状态；修复：统一 per-conversation 锁或 CAS/JSON patch，事件带 run_id。

### S-534｜中｜访谈/方案失败仍消耗轮次并丢掉本轮回答
- `writing_prep.py:1651-1660` 在调模型前 `answer_rounds += 1` 并持久化（:1729），失败无回滚；`_interview_turn` 的 `dialogue/brief` 更新在模型成功后；`_plan_and_evidence` 失败只恢复 `status/ready`（:1875-1891）。
- 复现：`_call_agent` 抛 `provider timeout` → `answer_rounds=1`、状态 interviewing、transcript 有 user 行但 dialogue 无该回答。
- 影响：每次模型抖动少一轮，near max 强制收尾，重试重复提问；修复：成功后再提交轮次，或异常回滚并保留本轮答案。

### S-535｜中｜请求省略 `skills` 会清空手工多选，`None` 与 `[]` 语义未区分
- `webchat.py:1426-1431` 未传 `skills/skill` 时为 `None`；`writing_prep.py:1630-1634` 却转为 `requested=[]`，`:1651-1659` 写入空列表，`:1717-1719` 清 `skill`；只有显式 `[]` 才应表示“改回自动”。
- 复现：`requested_skills=['gongwen','ehs-expert','writing-task']` 后发 `skills=None` 的续答 → 列表清空且下轮重新自动路由。内置页面每次带 `skills` 不触发，旧 API/客户端会。
- 修复：None 保持原值，[] 才清空；统一旧 `skill` 与新 `skills`。

### S-536｜中｜`meta_json` 损坏或非对象时静默变 `None`，下一次写入连带清掉整份状态
- `conversations.py:67-73` 只捕 `JSONDecodeError` 后置 `meta=None`，不告警/备份；`writing_prep.py:1331-1334` 与 `webchat.py:390-395` 把非 dict 当 `{}` 写回。
- 影响：一处坏 JSON 会让 prep、route_plan、versions、pipeline 在下一轮全部消失；修复：读取失败显式告警/隔离保存原值，拒绝自动重建覆盖。

### S-537｜中｜写后换包清 state.outputs/case_id，但不清 `meta.writing_pipeline`，刷新仍显示旧版产物为当前
- `writing_prep.py:2649-2696` 只清 state；`webchat.py:944-969` 的 history `outputs` 取 pipeline，pipeline 只在 `_stream_writing`/`begin_writing` 清（:2119-2124）。
- 复现：`decide_switch` 后 `prep.outputs=[]/case_id=''`，但 `meta.writing_pipeline` 仍是 `case-old / 旧稿.docx / completed`。
- 影响：旧下载入口被当作新版结果，历史与确认卡不一致；修复：decide 时同步重置 pipeline 或让 history 以 prep 版本为准。

### S-538｜中｜写后改用审校/修订/润色且选“按新包重写”时，原稿用旧写作请求句，不是旧稿正文
- `writing_prep.py:2666-2667` rewrite 置 `base_draft=''`；`confirm`（:2258-2264）在无 base_draft 且 task≠write 时取 `extract_pasted_draft(state.original_text)`，而 `original_text` 是原首条写作指令（如“写一份…通知”）。
- 影响：A4/A7 拿到的是请求句而非文档正文，产生错误审校/修订；修复：换任务类型 rewrite 需要新原稿/新来源或拒绝该组合；旧正文只作 keep 的 base_draft。

### S-539｜中｜合规核查 XLSX 可写入不可信公式（公式注入）
- `kb_core/tools/xlsx_write.py:81-92` 直接 `ws.append(cells)`，字符串以 `=` 保留为公式；`pack.py:535-546` 把 audit rows 的原文/问题原文传给 xlsx_write。
- 影响：恶意/被注入材料或模型输出若以 `=HYPERLINK(...)` 开头，用户打开核查表可执行公式/外链；修复：展示型字符串强制文本（如先导单引号或 `data_type='s'`），不让内容转公式。

### S-540｜中｜docx/xlsx 生成失败回退 md/csv，却仍按 Word/Excel 成功交付
- `pack.py:439-450` 异常返回 `.md`；`writing.py:4470-4485` 仍登记 `deliverables['docx']` 并 `status='delivered'`；pipeline 标签写“定稿（Word）”；xlsx 回退 CSV 同样挂 `audit_xlsx`；任务修改/润色 docx 失败也挂 `revised_docx/polished_docx`（`writing.py:4160-4163,4215-4220`）。
- 影响：用户以为拿到 Word/Excel，实际是 md/csv 且摘要称完成；修复：格式回退用独立键和显著提示，或不标成功。

### S-541｜中｜“待人工确认疑点清单”漏终审 warning/中低风险项；版式校验失败也不阻止正常交付
- `pack.py:560-607` 的 `_pending_md` 不收终审 `items`/`warns` 或全部 audit rows；`writing.py:4435` 固定 `skipped: []`。`pack.py:694-699` 只记录 `format_audit`，`all_pass` 允许 final warn、`_format_audit.pass=False` 仍照常交付。
- 影响：页尾说“已通过”但待确认清单可能写“未发现疑点”，或 Word 版式坏仍作为正常定稿；修复：把全部未闭环 warning/audit rows 汇入清单，版式失败单独阻断或显著警示。

### S-542｜中｜只有 LICENSE 文件的包，许可未落库/未展示
- `skill_install.py:348-374` 无 frontmatter license 但包内有 LICENSE 时返回 `license=''`、`license_declared=True`；`:1361-1363` 仍以空许可 `sync_skill`；`skill_meta.py:482-486` 保存空串；UI/安装响应（`:1438`）为空。
- 影响：合法带 LICENSE 的包来源/许可审计不完整；修复：尝试识别 SPDX，或至少记录“包内 LICENSE（未识别 SPDX）”。

### S-543｜中｜安装 URL 的 query（可能含 token）原样入库/审计，绕过已有脱敏函数
- `skill_install.py:961-978` 的 `_audit_url` 明确去 query/fragment，但主流程 `:1352-1360` 把 `original_url` 传 `sync_skill`，写入 `kbx_skill_install.source_url`、`kbx_skill_version.source_url`、`kbx_audit_log.detail.source_url`（`skill_meta.py:509,724,776`），响应 `:1436` 也返回原 URL。
- 影响：安装签名字符串的 token 被持久化并随页面/审计暴露；修复：落库/审计统一脱敏，仅保留 host+path。

### S-544｜中｜`excludes` 元数据在归一/目录层被丢弃，互斥声明永不生效
- `skill_metadata.py:145-173` 的归一结果没有 `excludes`，`_META_STANDARD_FIELDS` 也没有；`skills.py:102-131`/`:405-449` 也不映射 `excludes`；路由 `writing_route.py:224,478-495` 虽会读，但来自构造候选的测试绕过了丢失点（`test_writing_route_compose.py:311,344` 直接注入 candidate）。
- 影响：外部/未来包声明 `excludes: [x]` 经真实目录加载后失效，冲突包被组合；修复：全链路补字段并加 SKILL.md→catalog→route 回归。

### S-545｜中｜换包后流中断恢复固定按“确认并开始写作”找消息，换包文案永远匹配不到，按钮禁用 5 分钟
- `writing.html:2709` 的 `confirmPrep` 异常分支固定 `handleStreamFailure(e,'确认并开始写作')`；换包实际发送 `按新包重写`/`保留已写继续`（`:2756`），服务端存客户端原文；`recoverStream`（:2377-2417）要求最后一条 user 内容等于传入文案，300 秒后才失败。
- 影响：写后换包确认阶段手机切后台/网络断，后台可能已写完，但前端等 5 分钟后报错，期间 `busy=true` 禁用发送；修复：传实际 label，并改为按 `run_id`/最新消息判定。

### S-546｜中｜写作页两处新入口用 `target="_top"`，会冲出飞牛应用窗口（S-399 回归）
- `writing.html:1079`（readiness 动作链接）、`:1360`（确认卡“去安装技能”）写死 `target="_top"`；服务端 `writing_readiness.py:35-42`、`writing_route.py:532-538` 也返回 `_top`。既有 `4241b52` 已说明 `_top` 会替换 fnOS 桌面；`test_step16_user_shell.py:144` 只查已有 `_parent`。
- 影响：点“去安装/启用技能”整页变成设置，离开知识中枢；修复：统一 `_parent` 并补回归。

### S-547｜中｜“新对话”不清输入区附件；流式生成中点“新对话”会串写旧会话
- `writing.html:885` 全局 `attachments`；`:2810-2828` 的 `newBtn.onclick` 清除了消息/prep/skills/model，但没有 `attachments=[]/renderAttachments()`、`curBubble/_raw/_tools` 重置，也没有 `busy` 检查或 AbortController；`:2611-2612` 发送时用全局 attachments。旧 SSE 事件仍可触发 `session` 改回旧 SID（约 :2840 起）并写到已清空 DOM。
- 影响：上一会话附件被发到新会话（跨会话材料串用）；生成中点“新对话”后界面/实际会话错位，甚至继续把旧流写到新页。修复：新对话做完整状态重置并中止/忽略旧流。

### S-548｜中｜方案/证据生成失败后后端已回 interviewing，但前端仍永久显示“正在准备方案”且隐藏按钮
- `writing_prep.py:1875-1891` 失败后持久化 `status='interviewing'` 并 raise；`webchat.py:1564-1578` 只发 `error/pipeline/run_end`，不发更新后的 `writing_prep`；客户端只在 `session/writing_prep/route_plan` 更新 PREP，`error/run_end` 不重取，`renderPrepBar` 对规划中隐藏全部按钮（`writing.html:1530-1533`）。
- 影响：一次模型失败后用户看不到重试入口，误以为卡死，只有刷新/再发消息恢复；修复：异常时发最新 prep 视图或前端回读 history 同步。

### S-549｜中｜切换历史会话失败被吞，SID 已先指向新会话
- `writing.html:2352-2360` 先 `SID=sid`，再 fetch history；`if (!d.ok) return;` 无提示、不恢复旧 SID/旧消息；网络异常无 catch。
- 影响：界面仍显示上一会话，后续发送却落到不存在的 SID，服务端可能另建 UUID 会话；修复：先读取成功再切换并保留原 SID，错误提示。

### S-550｜中｜写作 UI 巡检脚本停留在旧 DOM，且不在日常门禁
- `kb-next/tools/ui/check_writing_composer.py:117-130` 仍查 `#skList .sk-row[data-id]` 且未先切“手动多选”，当前为 `data-pick`（`writing.html:2124-2194`）；根 `tools/ui/office_audit.py:72,174-183` 查 `[data-id]` 并点击已不存在的 `#skillPanel [data-act="help"]`/`#helpSheet .help-item`。S-507 只修了 `kb-next/tools/ui/audit.py`，`check.sh` 不运行这些旧脚本。
- 影响：2.0 的手动多选/确认卡没有可靠自动 UI 回归，脚本一旦运行误报；修复：更新选择器并纳入门禁，或删除过时脚本。

---

## 三、低优先级（10 条）

### S-551｜低｜旧六步 `kb_core.writing.pipeline` 已无生产调用，却保留 fail-open 与危险修订逻辑；契约文档仍称其为唯一流程
- `pipeline.run_task` 在当前 `kb-next/src` 无调用；`revise.revise` 把“修改建议”当正文替换（`revise.py:85`）；`review_agent` 不核对改动就标 fixed（`agents.py:196-200`）、`review_gate` 允许 high skipped（`workflows.py:376`）；`final_agent` 接受 `{"garbage":1}` 记 `llm_used=True` 并 pass（`agents.py:285-316`）；`pipeline.py:280-335` 失败后仍 `pack` 且 `_report` 固定 `ok=True`。`docs/WRITING_V2_CONTRACT.md` 仍以旧六步为唯一契约。
- 影响：当前产品不调用故无现网影响，但死代码若被重新接入会交付未审过稿；文档误导维护者/测试。修复：移除或隔离旧路径并归档契约，或按现行 A1–A8 重写文档。

### S-552｜低｜工具授权审计缺 case_id，A4/A7/A8 的调用无法按案例追溯
- `_prepare_run_tools` 在 prepare 建 case 前运行，给节点写 `_writing_audit` 时 `case_id=''`（`writing.py:3208-3214`），`record_tool_plan` 未传 case_id（`:3224-3230`）；只有 `parallel_review_case` 才补（`:3799-3805`）。影响：授权/调用只能靠 prep_id/conversation_id 反查。

### S-553｜低｜打包先写共享导出目录再 move，文件名按秒级时间戳，可能同秒碰撞（机制确认，未证实生产触发）
- `pack.py:423-436` 的 docx、`:535-548` 的 xlsx 调全局 `EXPORT_DIR`，`doc_write.py:178` / `xlsx_write.py:170-171` 按秒级时间生成文件名；`_into` 再 move。多 worker/线程同秒同标题任务可互相覆盖或串包。当前单事件循环内 pack 无 await，风险主要在以后并发化或多进程；建议直接写 run 独立目录并加 UUID。

### S-554｜低｜`kbx_audit_log` 未按 workspace/instance 隔离
- `skill_meta.py:12-18` 声明所有技能表按 `(workspace_uuid, instance_uuid)` 隔离，但审计 DDL（`:144-154`）无作用域列，`list_audit`（`:320-340`）只按 id/target/action 过滤；`record_audit`（`:443-446`）把作用域塞 detail JSON。多 workspace 同库时审计可跨域读。

### S-555｜低｜`/api/skills` 在缓存为空时回退为只含内置种子，丢失已装外部技能
- `routes_shell.py:58-104` 只读 `cached_catalog()`，为空退回 `builtin_skill_specs()`；`skills.py:695-696,713-714` 的 `update_skill/write_skill_file` 清空 `_catalog` 后不重建；启动预热失败被吞（`skills.py:273-276`、`webchat.py:456-460`）。
- 影响：启动失败或编辑技能后，页面/旧选择器看不到外部包且不报错；修复：回退前 force 刷新，失败保留错误状态。

### S-556｜低｜多任务任务包被 `canonical_task(list)` 取第一个任务，可覆盖 A1 的 task_type
- `writing.py:1987-1992` list 返回首个可识别项；`task_from_route_plan`（:2015-2026）拿 `item['task']` 列表；`writing_prep.py:1810-1812`/`:2646-2648` 用它覆盖 task_type。多值 task 包（路由 `_build_candidates` 支持）做 review/revise 时会被改成 write。需真实自定义多值包验证。

### S-557｜低｜`prep_action=confirm` 请求仍校验 `skills` 却忽略它，确认按旧 route_plan 冻结
- `webchat.py:2665-2692` 先校验 manual_skills，`:1581-1584` 确认分支调 `prep.confirm(conversation)`（无 skills），`:2694` 跳过 `switch_guard`；前端 confirm 也仍带 `skills`（`writing.html:2674-2676`）。调用方以为选择已生效，实际可能按旧路线写。修复：confirm 前先 apply 或与 route_plan 不一致时 400。

### S-558｜低｜写后同一技能集合顺序不同被误判需要切换
- `writing_prep.py:983-995` 的 `switch_guard` 用有序列表 `incoming != current`；`request_switch`（:2439-2446）与前端 `sameSkillSet` 是集合语义。旧会话/API 顺序与前端排序不同时收到 `switch_required` 409，被迫无意义切换确认。

### S-559｜低｜访谈历史只留最近 8 条（4 轮问答），但 `max_rounds` 可到 8
- `writing_prep.py:1917-1921` 的 `_append_dialogue` 取 `out[-8:]`；`:670-680` 只渲染最后 8 条；默认最大 3，设置/轮次策略允许到 8（:1345-1348；`settings/schema.py:62-77`）。长访谈后 A1 看不到早期已确认约束。

---

## 四、其他已确认的文档/界面一致性项（并入问题清单，不单独占编号）

- **S-560 合并项｜低**：`docs/界面一览-2.0.0.md:24` / `docs/用户手册.md:74` 说检索结果可“发给智能写作”，但 2.0 `main.html:1180-1186` 无此按钮，`writing.html:2952-2958` 对应读取逻辑永远为空；确认卡不渲染后端已有的技能 `source`（规则/模型/手动）；写作页只在初始化加载技能目录，新装/启停后不刷新；前端处理 3 类服务端已不发出的 SSE（`skill/materials/writing_readiness`）；`docs/交付-知识中枢2.0-个人版.md` 等 6200+ 处 `/vol2/@appdata/...` 绝对链接在本机/安装版失效。
- **已知问题状态过期**：`docs/交付-知识中枢2.0-个人版.md` §6 仍把 S-424（spec 同步桥 warning）列为未修，但当前 `spec.parse_async` 已被两个产品调用点使用（`writing.py:3245`、`writing_prep.py:1674`），旧 `pipeline` 又不被调用；该条至少应从产品已知项改列为“旧路径/已规避”。原文其余 S-510/S-483/S-475/S-194/S-456/S-426 仍按原状态保留。

## 五、覆盖与盲区

- 已完整或重点通读：
  - `kb-next/src/kb_core/writing/*` 全部非空模块（约 3,739 行）；
  - `knowledgehub` 产品层 `writing*.py`（约 21,710 行）及 `webchat.py` 写作/准备/历史/流、`conversations.py`、`writing_tools*`、`writing_review.py`、`writing_readiness.py`；
  - 技能体系 `skills.py`、`skill_*.py`、`extensions.py`、相关 API/数据归一/打包脚本；
  - 写作页 `templates_user/writing.html`（约 2,964 行）及主壳检索嵌入、相关 UI 巡检脚本；
  - 2.0 计划/交付/验收证据与 `docs/WRITING_V2_CONTRACT.md`。
- 复现探针：纯内存只读 Python 探针（`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=kb-next/src:.`），未产生文件；全量 `check.sh` 通过；另运行了相关 `pytest` 定向文件（子审计：67 passed），无失败记录。
- 未覆盖/待验证：
  - 未调用真实模型、未连 NAS（已关机）、未启动/重启本机或生产服务、未修改数据；NAS 生产库真实数据/旧会话内容未读。
  - 未做并发注入压测（S-514/S-533/S-553 的时序风险来自代码结构；S-514、S-533 有子审计脚本复现/证据，S-553 仅机制确认）。
  - 其余 1.x/导入插件、LangBot 原生适配器/渠道、WPS、文档管理、知识图谱仅受本轮整体测试/共享基础设施影响，不在此报告的写作专项覆盖内。
  - 未逐一验证所有历史证据中的绝对 `/vol2` 链接（仅确认本机路径失效与核心交付文档受影响）。

## 六、建议处理顺序（供排期，不代表本轮已修改）

1. **P0（先修）**：S-511、S-512、S-513、S-514、S-516、S-517、S-519、S-520、S-521、S-522、S-523、S-524、S-525、S-526、S-527。
2. **P1（质量与一致性）**：S-515、S-518 先确认产品口径；S-528～S-544 按用户可见影响排序；补真实链路与升级回归测试。
3. **P2**：S-545～S-560 前端恢复/嵌入/旧脚本/文档清理。
4. 修复前不要将本报告或问题细节推送至公开 Gitee/GitHub；其中包含未修复的安全问题（S-526、S-539、S-543）。

---

**本轮状态：只审计、只登记，未修复；等待用户确认清单与优先级后再进入修复。**
