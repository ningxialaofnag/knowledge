# 审计修复残余只读评估（S-561 / S-562 / S-564 / S-565）

- 评估时间：2026-12-26 02:35（Asia/Shanghai），基线 `b60cda8a`（`sync-055`，工作区干净），版本 2.0.0。
- 性质：**只读代码复核与方案建议，未改任何代码/测试/配置/数据/服务/版本，未启动或停止服务，未访问 NAS**。
- 背景：W-01～W-50 已闭环；S-561（W-03 残余）、S-562（W-04 残余）、S-564/S-565（W-07 残余）是修复过程中按铁律「计划外只登记」的条目，当前状态均为「待评估」。本文件把待决点写清，是否排入下一批由用户决定。

## 结论速览

| 条目 | 现状核实 | 建议最小修法 | 影响面 / 风险 | 建议顺序 |
|---|---|---|---|---|
| S-565 | 确认：首轮建档用文本启发式选具体档案，未按显式技能的家族对齐 | 首轮路由后复用 `_select_route_profile` 对齐家族 | 写作准备入口，小；只影响冲突输入 | 1（小、体验一致） |
| S-564 | 确认：换包重算传 `materials=[]`，临时 materials 未入 state | 把本次临时 materials 的快照/引用写入 prep state，换包时复用 | prep state 体积/隐私；中 | 2 |
| S-562 | 部分已由 S-513 覆盖（finish/superseded 有守卫），残余见下 | confirm_run_id 固定为 prep.confirm 的 run_id；收尾前复核；助手消息写入加 run 校验 | 会话并发写入边界，中偏大 | 3 |
| S-561 | 确认：历史落库/旧 manifest 原文未清（只脱敏新写入与读取） | 先只读盘点，再决定是否前进清洗；审计行不能静默改写 | 历史数据/审计证据，需用户口径 | 4（先盘点，后决定） |

## S-561（中）历史安装 URL 敏感 query/fragment 仍留在旧数据

**核实**（`kb-next/src/langbot/pkg/product/skill_meta.py:37`、`skill_install.py:1017,1261`）：`sanitize_source_url` 已覆盖新写入（`sync_installed_skill_metadata`、`SkillMetaStore._install_desired`、`SkillMetaStore._audit`）、改造 manifest 新写入（`_save_transform`）、旧 manifest 读取（`_install_transform_impl` 读取时再脱敏）。**修复前已落库的原文不改**：`kbx_skill_version.source_url`、`kbx_skill_install.source_url`、`kbx_audit_log.detail.source_url` 以及旧 `transform/<id>/manifest.json` 的 `source_url`（读时脱敏，磁盘仍为原文）。

**待决点**：
1. 是否要做历史数据清洗？审计记录是证据，**不能静默篡改**；若清洗，建议先备份受影响行（或整库副本）+ 记录一条清洗审计（数量、时间、规则）+ 幂等可重跑。
2. 若不做清洗，则维持现状（新写入/响应已脱敏、旧 manifest 读取已脱敏），只在说明中披露历史数据可能残留。

**建议**：先做只读盘点（统计各表/旧 manifest 中含 query、fragment 或 userinfo 的 `source_url` 行数与占比，只看本机数据），把数字给用户后再决定是否做前进清洗迁移。不在未确认前改任何历史行。

**2026-12-26 02:40 本机只读盘点结果**（[W-03/legacy-url-inventory-20261226.txt](W-03/legacy-url-inventory-20261226.txt)）：本机已安装 2.0.0 数据 `data/product/langbot.db` 中 `kbx_skill_install.source_url` 24 行、`kbx_skill_version.source_url` 24 行、`kbx_audit_log.detail.source_url` 24 行，**含 `?`/`#`/userinfo 的可疑行均为 0**；`skill_transforms` 下 0 个 manifest；仓库内 dev 库无 kbx 表。**结论：本机当前数据没有需要清洗的历史对象**；S-561 仅对其它部署（NAS，未访问）或更早备份存在意义，是否清洗待用户口径。

## S-562（中）旧写作 run 收尾与迟到消息的残余窗口

**核实**：`writing_prep.finish`（`writing_prep.py:3681-3713`）在状态为 `writing` 且 `state.run_id` 非空时要求 `given_run_id == state_run_id`，否则原样返回；`_stream_writing` 收到结果后（`webchat.py:2610-2630` 附近）对带 `prep` 的流程检查 `superseded`（状态已非 `writing` 或 run_id 不同则不写 pipeline/对话/交付物）。

**残余**（代码阅读结论，未写复现用例）：
1. confirm 分支把**本次流第一条 pipeline 事件**的 `run_id` 记为 `confirm_run_id`（`webchat.py:1947-1950`）。若旧流启动时 `begin_writing` 因 run_id 过期被 `_update_pipeline` 拒绝并返回**当前新 run 的 pipeline**，旧流可能把新 run 的 id 当成自己的，`finally` 中 `prep.finish(run_id=…)` 就能通过守卫写入新 run 的状态。注释（S-533）称第一条 pipeline 必由本次 `begin_writing` 生成，这一点需要并发回归证明或改为不依赖事件。
2. `superseded` 检查与 `append_message(role='assistant')`（`webchat.py:2698`）不是原子操作：检查通过后、追加前若新 run 启动，旧流仍可能追加迟到助手消息（`conversations.append_message` 只存 `run_id`，不做当前 run 校验）。
3. 直接写作（`prep is None`）没有 superseded 守卫。

**待决点/建议**：
- 建议把 `confirm_run_id` 固定为 `prep.confirm` 返回的 `state_run_id`（不取自事件），`finish`/`reopen` 前用 `_prep_run_is_current` 复核。
- 助手消息写入需要在会话层加「当前 run」校验（或等价事务/唯一约束）；直接写作同样记录并校验 run_id。这会触及 `conversations` 写入边界，影响面比普通条目大，需要单独一条 W 与完整并发回归（双确认、旧流迟到、取消后旧流、重启恢复）。
- 决定点：是否现在排入下一批，以及是否接受改会话写入边界。

## S-564（中）换包重算丢临时 materials

**核实**（`writing_prep.py:2052-2113`）：`_rebuild_route_contract` 调 `_plan_and_evidence(conversation, next_state, [], …)` 传空 `materials`；prep state 只保留会话 `material_sid`（`_material_block` 读 `kb_materials.context_block(material_sid)`），请求 body 中临时传入、未持久化的 `materials` 无引用可恢复，重算的 plan/evidence 输入可能与首次 A2/A3 不一致（`_plan_and_evidence` 同时用 `material_block` 与 `user_materials`，见 `writing_prep.py:2772,2811,2835`）。

**待决点/建议**：
- 方案 A（推荐候选）：把本次使用的临时 materials 以有上限的快照（或可重取的引用+摘要+哈希）存入 prep state，换包重算时复用；旧 state 无该字段时按空处理（前进兼容）。需要注意 state 体积、资料保留期与隐私。
- 方案 B（保守）：不持久化材料，换包时明确提示用户重新附上材料再重算；改动小但不自动一致。
- 决定点：是否允许把临时材料快照写入 prep state。

## S-565（中）首轮显式技能与文本关键词冲突时档案未对齐

**核实**（`writing_prep.py:2247-2251`）：`run_message` 首次建档用 `select_profile(load_profiles(), {**spec, **route}, text, '')` 按文本启发式选具体档案；随后 A1+路由得到 `route_plan`（显式技能），但首轮没有调用 `_apply_route_profile`（换包路径才调用，`writing_prep.py:2001`），于是显式选论文技能 + 文本含「通知」时会得到公文通知类具体档案。W-07 的 confirm 校验（`_route_profile_mismatch`）会拒绝并要求重新调整，首轮未自动对齐。

**待决点/建议**：
- 在首轮 A1+路由后，若路由给出写作 genre 且 `_route_profile_mismatch` 为真，用 `_select_route_profile(profiles, family, name, original_text)` 重选档案并同步 `need_brief.genre`/`brief.doc_type`（保留 `polish` 与用户手动选择优先的口径）。
- 新增回归：显式论文技能 + 文本含「通知」、显式技能 + 文本冲突、无显式技能保持现状。
- 决定点：是否排入下一批；手动选择的档案与显式技能冲突时以谁为准（建议显式技能/手动选择优先于文本关键词）。

## 建议的下一批（仅建议，未批准）

若用户同意，可按 **S-565 → S-564 → S-562 → S-561（先只读盘点）** 排为 W-51～W-54，一次一条、先写失败回归再最小修复、一条一个提交；S-561 的清洗迁移单独等用户口径确认后再做。当前 W-01～W-50、D 门与最终门只读预检仍保持完成状态，本评估未改动任何产品行为。
