# W-11 / S-515 证据说明：A1 硬约束进入 brief、方案/证据/写手提示与确认卡，并兼容旧会话

范围：仅 **W-11 / S-515**。未做其他审计项；未提交 git、未推送、未重启服务；未改 NAS/配置/版本/发布；未修改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`。开工 HEAD `92748be3`（W-10 / S-514），分支 `sync-055`，开工时工作区干净；完工后工作区仅本步改动（源码 2 个、新增测试 1 个、本证据目录），均未提交。

## 1. 先红后绿

环境：仓库现有 `kb-next/.venv`，统一 `UV_NO_SYNC=1`；未安装新依赖、未真实调用模型（全部替身，不访问网络/模型服务）。

- `test-red.txt`：最终 7 个新用例在**修复前**的 HEAD `92748be3` 的临时 worktree 上运行（原源码 + 最终版新测试；未改主线工作区）
  - **7 failed, 10 warnings**（exit 1）
  - 失败形态：确认卡无「硬约束/字数」、`brief` 未同步 constraints、`need_brief.constraints` 未进入 A2/A3 context、写手 `brief`/prepared case 无 constraints、`view` 无 constraints/旧 brief 未推回、脏数据被收成 `123`/`True`、换包重建后新 brief/card/payload 无 constraints、修改/审校/润色路径无 constraints。
  - 临时 worktree 已 `git worktree remove`，未改动主线工作区。
- `targeted-green.txt`：修复后定向回归（新回归 + need_brief + prep/prep_body/prep_rollback/prep_route + lease + route/route_compose/route_regression + switch/switch_contract + pipeline/tasks/readiness/multi_skill/meta_coordination/webchat/request_idempotency）
  - **247 passed, 14 warnings**（exit 0；含 W-11 新增 7 个用例，W-07～W-10 既有回归全过）
- `writing-regression.txt`：写作核心契约回归（writing、quality、review、prompt_contract、route、route_compose、route_regression、skill_injection、core_writing_packages、writing_tools）
  - **104 passed, 10 warnings**（exit 0）
- `ruff.txt`：`ruff check src/langbot/pkg/product/writing.py src/langbot/pkg/product/writing_prep.py tests/product/test_writing_constraints_contract.py`
  - **All checks passed!**（exit 0）
- `full-check.txt`：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`
  - **1304 passed, 15 warnings + 103 passed, 7 warnings**，compileall/ruff/no_flask/no_cloud 全过（**EXIT=0**；W-10 基线 1297+103，新增 7 个用例即 1304+103）
  - 该记录产生于最终源码/测试落盘之后。
- 前端/模板未改：未新增 `ui-static.txt`，未跑浏览器动态巡检（本地无可用服务，未启动/未另起服务）。

## 2. 改动文件

源码：

- `kb-next/src/langbot/pkg/product/writing.py`
  - 新增约束归一/合并工具：`_constraint_key`、`_constraint_text`、`clean_hard_constraints`、`brief_length_text`、`hard_constraints_for`、`brief_with_hard_constraints`。`unicodedata` NFKC + 空白/标点归一；去重键为 `(正负极性, 正文)`；识别“必须/应当/需要/要求/硬约束…”等中性和否定前后缀，使 `must_include` 与 `constraints`、`must_avoid` 与“禁止…”同一约束只留一条，正负极性不同不误合并；非字符串/空值/未知 dict 忽略，字符串/列表/单 dict 均稳健处理；每项 ≤500 字、最多 20 条；`length` 脏值（dict/list/bool）忽略。
  - `hard_constraints_for(brief, need_brief)` 合并顺序：`need_brief.constraints` → `brief.constraints` → `brief.must_include` → `brief.must_avoid`（转“不要：/保留否定词”）→ `brief.length`（“字数：…”）。`brief_with_hard_constraints` 写入 canonical `brief.constraints`；无约束时不添加该键并移除陈旧空键。
  - `_brief`（A4 及所有后续角色 prompt 的 `prepare.result.brief` 来源）：渲染前新增【硬约束（必须逐条遵守，不得遗漏或违背）】清单（每项 ≤300 字），并把 `prep.brief` 归一为带 canonical `constraints` 的 JSON；原 `_writer_prep_view` 仍丢弃 `open_questions/risks/evidence_queries/evidence_needs`。
  - `prepare_case`：运行前仅在本内存 payload 中把 `prep.brief` 归一（旧会话只有 `need_brief.constraints` 或只有旧 `brief.must_*` 也能进 A4/A5/A6/A7/A8 实际 `prepare.result.brief` 与 case 的 `prep.brief`）；不写历史库。
- `kb-next/src/langbot/pkg/product/writing_prep.py`
  - `_constraints_from_brief` / `_clean_constraints` 委托给 `writing.py` 的统一工具（口径一致）。
  - 新增 `_sync_state_constraints(state)`：仅在内存中补齐旧状态（need_brief 缺 constraints 时从 brief 推回；brief 缺 constraints 时从 need_brief/brief 合并补进），不改写既有 genre/domains 等字段；没有约束来源时不伪造。
  - `view(state)`：读取时用 `_sync_state_constraints` 的视图，返回规范化的 `need_brief` 与新增 `constraints` 字段（WS/API 可见）；不落库。
  - `_interview_turn`：A1 成功时把 `need_brief.constraints` 同步进 `brief.constraints`（在 promo 名称清洗之前；promo 仍走原清洗）；A1 每轮（含 interviewing 中间轮）成功状态都带同一组约束。
  - `run_message`：每轮开始（含 W-06 失败重试/恢复）同步 brief 约束；进入方案前的任务字段更新后再次同步。
  - `_plan_and_evidence`：`plan_context` / `evidence_context` 的 `brief` 带 canonical `constraints`，非空时另加 `hard_constraints` 字段（same list）；不改原 `请基于以下输入完成方案：\n` / `然后立即输出 JSON：\n` 分隔文本，避免破坏既有契约解析。
  - `_render_plan_text(..., need_brief=None)`：确认卡新增 `字数：<brief.length>`（有才显示）与 `硬约束：…`（列出来自 need_brief/brief 且尚未在“字数/必须写/不写”展示过的硬约束，每项 ≤36 字、最多 6 条）；无约束时两行都不出现，不误报。
  - `confirm`：确认前 `_sync_state_constraints(state)`，旧会话确认时随确认状态落库补齐（前进迁移，不批量清库/改写历史）。
  - `_apply_route_task_fields` / `_apply_route_profile` / `_rebuild_route_contract`：换包/改任务路径保持并补齐 brief 约束；重建方案/证据与确认卡都带同一组约束。
  - `_render_plan_text` 两个调用点（确认卡生成、换包重建）传入 `need_brief`。

测试与证据：

- 新增 `kb-next/tests/product/test_writing_constraints_contract.py`（7 个测试函数，真实 `ProductWritingPrepService`/`ProductWritingService`/`WritingCaseStore` + 内存会话库替身，不调模型）：
  1. A1 输出 constraints（含重复/空白/字典脏项）→ 落库、去重、同步 `brief.constraints`、确认卡字数/口径/禁止项/时限、A2/A3 实际 payload、A4 `_brief` 与 `prepare_case` case、W-10 同键重放仍含约束且 A1 只调用 2 次。
  2. constraints 类型/空值/字典/列表脏数据归一与去重；`brief_with_hard_constraints` 跨来源合并去重、正负极性区分。
  3. 旧 state 只有 `need_brief.constraints`、brief 未同步：`view` 可见、`confirm` 落库补齐、确认卡与写手 prepared payload 可见。
  4. 旧 brief 只有 `must_include/must_avoid/length`、无 `need_brief`：读取/确认派生 constraints，确认卡字数/硬约束与写手 prompt 可见。
  5. 旧会话完全无 constraints：不伪造，`view`/确认状态为空、确认卡无“硬约束/字数”行、写手 brief 无 `constraints` 字段。
  6. W-07 换包重建：旧 brief 未同步、need_brief 有约束 → 新 A2/A3 payload、新 `plan_text`、新 brief constraints 均保留。
  7. 修改/审校/润色：`prepare_case`（revise）与 `_brief`/确认卡三路径均带同一组约束。
- **未修改任何既有测试文件/断言**。
- 本目录：`OPENING-CARD.md`、`test-red.txt`、`targeted-green.txt`、`writing-regression.txt`、`ruff.txt`、`full-check.txt`、`README.md`。

## 3. 核心契约

### 3.1 字段与来源

- `need_brief.constraints`：A1 原始输出，规范化为去重字符串数组（≤20 条，每项 ≤500 字）；仍是路由/写前状态的 A1 约束源。
- `brief.constraints`：canonical 硬约束投影，来源顺序 `need_brief.constraints` → 旧 `brief.constraints` → `brief.must_include` → `brief.must_avoid`（否定）→ `brief.length`（“字数：…”），语义去重后写入；无约束时 **不创建** 该字段。
- `brief.must_include` / `brief.must_avoid` 原语义不变（A1 的“事实/必须写”“不能写”清单保持原样，不把约束硬塞进 `must_include` 而破坏其“只写事实/要素”的既有提示契约）；它们在确认卡仍照旧显示，且在硬约束合并时提供去重来源。
- `view` 返回 `need_brief`（规范化，含 constraints，旧会话从 brief 派生）与顶层 `constraints`（canonical list），供 WS/API 读取；不落库。

### 3.2 确认卡

- 新增 `字数：…` 行（仅 `brief.length` 非空时）与 `硬约束：…` 行（列出未在“必须写/不写/字数”展示的约束；来自 need_brief 的口径、禁止项、时限、字数等）。
- 同一条约束若已由“字数/必须写/不写”显示，不在“硬约束”重复；无任何约束时两行均不出现，不伪造。

### 3.3 提示与 payload

- A2：`plan_user` 的 JSON 含 `brief`（带 `constraints`）与非空 `hard_constraints`。
- A3：`evidence_user` 的 JSON 含 `brief`（带 `constraints`）与非空 `hard_constraints`。
- A4/A5/A6/A7/A8（凡引用 `{{ prepare.result.brief }}` 的节点）：`_brief` 输出在素材之前增加【硬约束（必须逐条遵守…）】清单，并在「已确认的需求单」JSON 中带 `constraints`；`prepare_case` 与 `_brief` 均对旧 prep 做同一归一，修改/审校/润色复用同一路径。
- prompt 原文（`builtin/prompts/*.md`）与 `PREP_AGENT_VERSION` 未改；分隔文本保持原格式，约束通过 JSON 字段进入模型输入。

### 3.4 旧会话 / 重试 / 重放 / 换包

- 读取：`view` 内存补齐并暴露 constraints；`brief` 不改写历史库。
- 确认：`confirm` 前 `_sync_state_constraints`，随本次确认落库；旧会话只有 need_brief 约束或只有 brief 约束都能补齐；两者皆无则为空数组/无字段。
- 重建：`_apply_route_*` / `_rebuild_route_contract` 同步并保留；新方案/证据 payload 与新确认卡带约束。
- 运行：`run_message` 每轮与 `prepare_case` 写手 payload 均从 need_brief/brief 同源归一，即使未经确认/重建的旧 prep 也生效。
- 重试/重放：W-06 pending rollback 在重试时重新从 need_brief/brief 归一；W-10 成功记录/重放返回的 `plan_text` 已包含约束，重放不重复推进。
- 无 constraints 旧会话：不添加字段、不显示硬约束行、不往 prompt 注入伪造项；既有行为不变。

## 4. 残余风险 / 计划外发现

- 去重是确定性归一（NFKC、空白/标点、常见“必须/要求/禁止”前后缀与正负极性），不是语义模型等价判断；换述表达（如“3000字以内” vs “全文不超过3000字”）可能同时保留（不丢信息，非错误）。
- 旧会话若已处于 `awaiting_confirm`，其历史 transcript 中旧 `plan_text` 不重写（遵守不批量改写历史）；`view`、下一次换包重建/新确认卡及写手实际 payload 会带约束。为不破坏既有契约，未强制重算旧 transcript。
- 确认卡为紧凑排版：必须写/不写分别最多展示 4/2 条，硬约束额外最多 6 条（每项截 36 字）；完整去重列表（≤20 条）仍在 `need_brief.constraints`/`brief.constraints`/A2/A3/A4 payload 中。
- 计划外发现：无新增；未顺手修任何其他审计项。
