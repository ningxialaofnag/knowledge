# 待决定事项的预置施工卡（S-566 A / W-51～W-54）

- 时间：2026-12-26；分支 `sync-055`；HEAD `65ea0fa9`；版本 2.0.0；工作区干净。
- 性质：**只读准备**。在既有 [RESIDUALS-ASSESSMENT.md](RESIDUALS-ASSESSMENT.md) 与 [S-566 评估](D-GATE/S-566-assessment.md) 之上，把「你点头后要怎么做」写成可执行的最小步骤与验收口径；**本文件没有改任何代码、测试、配置、数据、服务、版本，也没改 S-566 证据文件**。
- 所有行号对 HEAD `65ea0fa9` 的当前源码；实施前需复核。每条仍按既定流程：先写失败回归 → 最小修 → 定向/相关回归 → 全量 `check.sh` → 一条一提交。

## 0. S-566 方案 A（最小脱敏，待你选 A/B/C）

选 **A** 后要做的事（仅当用户明确选 A 才执行）：

1. `docs/evidence/docs-embed-all-tabs-1.6.6/measure-gateway.txt` 第 1/7/13/19 行：**只替换主机名**为文档保留地址 `192.0.2.18`，端口 `:8765` 与后面的路径保持不变；其余内容、行数不动。
   - 预览命令（未执行）：
     `perl -0pi -e 's#http://192\.168\.\d+\.\d+(:8765/agent-settings)#http://192.0.2.18$1#g' docs/evidence/docs-embed-all-tabs-1.6.6/measure-gateway.txt`
   - 复核：该文件 `192.0.2.18` 出现 4 次；旧内网地址模式命中 0。
   - 本文件故意不写出真实内网地址原文。
2. 在同目录加一份 `README.md` 脱敏记录：日期、原因（`secret_scan` 阻断）、规则（仅主机名→`192.0.2.18`，其余不变）、原提交 `fc44f8f3`。
3. 重跑 `./scripts/secret_scan.sh --rev HEAD`，期望 **阻断项=0**（提示项 2 不变）；提交（只改这 1 个文件 + 说明）。
4. **不做**历史重写（B）。公开历史里的旧地址仍在（内网地址非凭据），文档如实说明。
5. 这只会解除**推送闸门**；是否发布（推送/打包/升级已安装生产）仍是另一个待决点。

## W-51 / S-565 首轮显式技能与文本关键词冲突 → 档案自动对齐

- **落点**：`kb-next/src/langbot/pkg/product/writing_prep.py` `run_message` 中，A1 访谈完成后约 2445 行 `route_plan = await self._build_route_plan(state)`，2447 行 `self._store_route_plan(state, route_plan)`，之后 `if route_plan is not None:` 的块里给 `state['skill']` 赋值；块结束（约 2459 行）之后、2461 行 `route_task, route_task_row = task_from_route_plan(...)` 之前。
- **最小修法**（预估 2 行）：在 `if route_plan is not None:` 块之后、取任务包之前加
  `state = self._apply_route_profile(state, route_plan)`。
  - `_apply_route_profile`（1995 行）已具备：`polish` 原样返回；同家族不换；`_select_route_profile`（1149 行）按新路线家族确定选档案，并同步 `need_brief.genre` 与 `brief.doc_type`。
  - 它不会把「显式论文技能 + 通知关键词」继续留在旧公文档案上；`_route_profile_mismatch`（2039 行）在 confirm 处的拒绝不再会因首轮未对齐而误伤。
- **回归**（建议放 `kb-next/tests/product/test_writing_prep_route.py` 或 `test_writing_switch_contract.py`，这两处已有路由/换包档案测试）：
  1. 显式论文技能 + 文本含「通知」：首轮建档后 `profile_id` 属于论文家族（或 `default`），不是公文通知；
  2. 显式技能与文本不冲突：现状不变；
  3. 无显式技能：保持现状；
  4. `polish` 档案不被改。
- **待你定的口径**：显式技能/手动选择优先于文本关键词（建议）；如选此口径，W-51 可直接按上面最小修做。

## W-52 / S-564 换包重算丢「请求里临时传入、未持久化」的 materials

- **现状**：`writing_prep.py` 2525 行首轮 `_plan_and_evidence(current, state, materials or [], ...)` 用了临时 materials；`_rebuild_route_contract`（2052 行）重算时 2084 行调用 `_plan_and_evidence(conversation, next_state, [], ...)` 传空；state 只存 `material_sid`（§ `_material_block` 1685-1698 行：会话附件块 + 临时块拼接后截到 `MAX_MATERIAL_CHARS = 14000`，133 行）。
- **方案 A（推荐候选）**：在首轮方案成功后、`await self._persist(conversation_uuid, state)`（约 2583 行）之前，把本轮临时 materials 归一化成**有上限的快照**存入 state，例如 `state['plan_materials']`（列表，沿用现有归一：最多 12 条、每条正文最多 2000 字，`_material_text_from_list` 955-967 行）；`_rebuild_route_contract` 重算改传 `state.get('plan_materials') or []`；旧 state 没有该字段按空处理（前进兼容）。
  - 不新增模型调用、不改 `_material_block` 的 14000 字截断、不改会话附件块逻辑。
  - 需要同时确认：快照会随 prep state 落库（与现有 materials 同敏感级别），确认卡/视图/审计不把它原样回显给非预期方；大小影响有界（≤ 约 24k 字符）。
- **方案 B（保守）**：不持久化；换包重算检测到本次用过临时 materials 时，明确提示「请重新附上材料再重算」并保持旧状态可重试。改动最小，但不自动一致。
- **回归**（建议 `test_writing_switch_contract.py`）：① 首轮带临时 materials，确认前换包触发重算，断言重算的 `user_materials` 含同一份材料；② 老 state 无 `plan_materials` 仍可重算（不报错）；③ 不带临时材料时行为不变；④ 超长/超量截断口径一致。
- **待你定的口径**：是否允许把临时材料快照写入 prep state（A）；或采用 B。

## W-53 / S-562 旧写作 run 收尾 / 迟到助手消息的残余窗口

- **核实**（HEAD 现状）：
  - `webchat.py:1920` `confirm_run_id = ''`，1950 行取「本次流第一条 pipeline 事件」的 `run_id`。`_stream_writing`（2440 起）以 `spec.run_id=state_run_id` 调 `begin_writing`；若该 run 已被拒，`_update_pipeline`（424 行，`run_id` 守卫）返回的是当前新 run 的 pipeline → 第一条事件的 run_id 可能不是本次 run 的。
  - `finally` 里 `prep.finish(..., run_id=confirm_run_id or state_run_id)`（1990 行）；readiness 分支已有 `_prep_run_is_current` 复核（400 行）；`finish`（writing_prep.py:3681 附近）只在 `status=='writing'` 且 `state.run_id` 非空时校验 `given_run_id == state_run_id`。
  - `_stream_writing` 的 result 分支：2603-2620 行 superseded 检查（仅 `prep is not None` 时做）→ 2630-2710 行写 pipeline → **2698 行 `append_message(role='assistant')` 前没有再次校验，也不是原子操作**；`conversations.append_message`（conversations.py:557）只追加 transcript，不看当前 run。直接写作（`prep is None`）没有 superseded 守卫。
- **最小修法（建议，按风险从低到高拆）**：
  1. `confirm` 流程 **`confirm_run_id` 直接取 `prep.confirm` 返回的 `state_run_id`**（不取自事件）；`finish`/`reopen` 调用前再走 `_prep_run_is_current(fresh_state, run_id)`；这样旧流不会凭「别人 run 的 pipeline 事件」通过 finish 守卫。
  2. `result` 分支在写 pipeline 前后复核当前 run；把 `_update_pipeline` 返回的 pipeline 的 `run_id` 是否仍等于本次 `pipeline_run_id` 作为追加助手消息前的判定。
  3. **会话写入边界（需你点头）**：要彻底消除「检查通过 → 追加前新 run 启动」的窗口，需在 `conversations` 写入层加「当前 run」校验或等价的事务/唯一约束（`append_message` 可选 `expected_run_id`，在读+校验+追加的同一次会话锁内完成），直接写作（`prep is None`）也要有对应 run 标识与守卫。这会触及 `conversations` / transcript 写入层，影响面比前两条大。
- **回归**（建议新测试文件或 `test_writing_lease.py` 旁）：① 双确认并发：旧流事件/结果不能改新 run 的 prep、pipeline；② 旧流迟到助手消息不出现；③ 取消后旧流不写；④ 重启恢复后旧 run 被拒；⑤ 直接写作旧流同样不落消息；⑥ 正常单 run 不受影响。
- **待你定的口径**：是否接受第 3 条改会话写入边界；若只批 1+2，则「检查与追加之间的窗口」如实保留为已知残余（需在 ISSUES 写明）。

## W-54 / S-561 历史已落库安装 URL 的清洗

- **现状**：新写入/新响应已脱敏（W-03）；旧数据原文未改。本机已安装 2.0.0 `data/product/langbot.db` 只读盘点：`kbx_skill_install.source_url` / `kbx_skill_version.source_url` / `kbx_audit_log.detail.source_url` 各 24 行，**含 `?`/`#`/userinfo 的可疑行均 0**；`skill_transforms` manifest 0（见 [W-03/legacy-url-inventory-20261226.txt](W-03/legacy-url-inventory-20261226.txt)）。**本机当前数据无对象可清。**
- **若你要求做通用前进迁移（面向其它部署/旧备份）**，建议的最小设计（尚未实施）：
  1. 先备份受影响行/整库副本；dry-run 只统计不改；
  2. 只对 `source_url` 类字段做「去 query/fragment/userinfo」的规范化（与 `sanitize_source_url` 同规则），不静默改写审计证据：清洗前把原始行保存到备份表/文件，并追加一条清洗审计（时间、规则、行数、备份位置）；
  3. 幂等、可重跑、前进兼容旧库；不动其它字段；
  4. 回归：dry-run 计数、清洗后敏感残留 0、幂等重跑 0 行、旧库无该列也能走、备份可回滚。
- **待你定的口径**：其它部署（NAS，本轮未访问）是否需要清洗；审计行如何保留原文证据（备份表/导出文件）；未点头前维持现状（不静默改历史数据）。

## 决策速览（对应 [FINAL-GATE-SUMMARY 第 5 节](FINAL-GATE-SUMMARY.md)）

| 编号 | 你要回的 | 我的建议 |
|---|---|---|
| S-566 | A / B / C | A（1 文件 4 行 + 脱敏说明；不动历史） |
| 发布 | 是 / 否 | 先选 S-566 A，再谈发布 |
| 下一批 | 是否开 W-51～W-54 | 按 S-565 → S-564 → S-562 → S-561 顺序，一条一提交 |
| S-561 | 其它部署清洗口径 | 本机 0 行；其它部署要清再做前进迁移 + 备份 + 审计记录 |
| S-562 | 是否接受改会话写入边界 | 先做 1+2（run_id 固定 + 复核）；第 3 条若要彻底，才动 conversations 层 |

## 边界声明

本文件只读准备：未改任何产品代码/测试/配置/数据/服务/端口/版本；未启停服务；未推送、未打包、未访问 NAS；未修改 S-566 相关证据文件。以上全部仍是**待你决定**的事项。
