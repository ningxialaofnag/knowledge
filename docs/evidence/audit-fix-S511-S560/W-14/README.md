# W-14 / S-516 证据说明：长原稿全文入 case、分段处理、全文校验与覆盖记录

范围：仅 **W-14 / S-516**。未做其他审计项；未提交 git、未推送、未重启服务；未改 NAS/配置/版本/发布；未修改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`。开工 HEAD `befe68ad`（W-13 / S-518），分支 `sync-055`，开工时工作区干净；完工后工作区仅本步改动（源码 3 改 1 新增、测试 1 新增、本证据目录），均未提交。未改提示词、未改 `builtin/workflows/writing.json`、未改工作流版本号/角色链/门禁阈值。

## 1. 先红后绿

环境：仓库现有 `kb-next/.venv`，统一 `UV_NO_SYNC=1`；未安装新依赖、未真实调用模型（全部替身/离线单测，不访问网络/模型服务）。

- `test-red.txt`：修复前运行初始失败回归 `tests/product/test_writing_long_draft.py`（初始 8 个用例）
  - **8 failed, 10 warnings**（exit 1）
  - 关键红：`prepare_case` 返回/落盘 `original_draft` 只有 24000 字（尾部丢失）；30k 原稿尾部仅语言变化的润色因拿 24000 截断原稿与完整润色稿比结构而被判“改章”回退且回退到 24000 截断稿；润色尾部数字变化路径失败；`_brief` 与 `_case_task_context` 静默截 16000 无预览标注；任务图节点输入仍直接嵌 `prepare.result.original_draft`、无长稿分段标记。
  - 修复过程中把该文件补到 **26 个用例**（新增：30k/精确 100k 全文持久化与返回、无损分段、A4/A7/A8 分段调用含尾部与合并、审校 A5/A6 分段与合并、短稿单次调用/短稿 brief 不变、分段失败闭环（不拼接不完整稿且记录截断）、gate/collect 从 case 读全文、旧 case 无覆盖字段兼容、100k API 输入上限、单行超长稿分段上下文上限、workflow agent 长稿钩子），最终全部通过。
- `targeted-green.txt`：`tests/product/test_writing_long_draft.py tests/product/test_writing_tasks.py tests/product/test_writing_parallel_review_model.py tests/product/test_writing_review_closure.py tests/product/test_writing_constraints_contract.py`
  - **61 passed, 10 warnings**（exit 0；含新增 26 个用例）
- `writing-regression.txt`：写作核心契约回归 `tests/product/test_writing*.py tests/product/test_core_writing_packages.py`
  - **306 passed, 14 warnings**（exit 0；含 W-14 新增 26 个用例，其余既有 `test_writing*.py` 与 core writing packages 全过）
- `ruff.txt`：`ruff check src/langbot/pkg/product/writing.py src/langbot/pkg/product/writing_long_draft.py src/langbot/pkg/product/writing_prep.py src/langbot/pkg/workflow/agents.py tests/product/test_writing_long_draft.py tests/product/test_writing_tasks.py`
  - **All checks passed!**（exit 0）
- `full-check.txt`：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`
  - **1345 passed, 15 warnings + 103 passed, 7 warnings**，ruff/compileall/no_flask/no_cloud 全过（**EXIT=0**；W-13 基线 1319+103，新增 26 个用例即 1345+103）
  - 该记录产生于最终源码/测试落盘之后。
- 未改模板/提示词：无需重新生成 `builtin/workflows/writing.json`；现有 prompt 契约测试（`test_writing_prompt_contract.py` 在 writing-regression 内）通过。
- 未改前端/界面，未启动/重启服务；未跑浏览器动态巡检。

## 2. 改动文件

源码：

- `kb-next/src/langbot/pkg/product/writing_long_draft.py`（新增）
  - 常量：`LONG_DRAFT_THRESHOLD=24000`、`LONG_DRAFT_CHUNK_CHARS=12000`、提示预览 600 字、上下文预览 16000 字。
  - `preview_for_prompt` / `bounded_preview`：长稿提示/日志预览明确标注“预览 + 仅前 N 字 + 共 M 字 + 完整内容由系统按分段输入并合并处理”；短稿原样返回全文。
  - `split_spans`：按字符区间无损分段（首尾相接、可拼回原文、每段 ≤12000，优先段/行/句边界，超长无边界时硬切），不丢尾不重复。
  - `coverage_entry` / `draft_scope` / `record_stage_coverage`：统一记录总长、已覆盖区间、段数、截断情况；`prepare` 只记录“全文已存 + 长稿分段计划”（`stored_full`/`chunked_plan`），模型实际处理覆盖记录在后续 stage。
  - `review_chunk_prompts` / `merge_issue_answers`：A5/A6 长稿逐段审校提示构建与 issues 合并；任一段非有效 JSON 返回不可解析文本，让门禁 parse_error 失败。
  - `pair_segments`：A8 长稿按最终稿分段并用行级对齐映射原稿对应段（行过粗/单行超长时改用有界比例字符区间）；覆盖原稿/最终稿全文。
  - `merge_verify_answers`：A8 逐段 items/verdict/false_positives 合并（同名项取最严 verdict、note 合并；任一段 fail → needs_revision；false_positives 去重保留）。
  - `run_writing_long_draft`：仅任务路径 `_writing_long_draft` 标记触发；短稿记录 mode=full 单段覆盖后返回 None（走原单次调用）；长稿按策略分段调用并合并正文 / JSON revised+changes / A8 判定；任一段空/无效 JSON/缺正文则记录 `truncated=true`（仅已完成分段区间）并抛 `LongDraftError`，拒绝拼接不完整结果；分段合并沿原稿每段尾部空白，避免额外换行干扰结构比对。
- `kb-next/src/langbot/pkg/product/writing.py`
  - `prepare_case` 去除 `original_draft[:24000]` 硬截；case 持久化 `original_draft` 全文、`draft.text` 全文，新增 `original_draft_chars`、`original_draft_coverage`、`coverage.original_draft`、`coverage.stages`；返回新增 `original_draft_preview`（短稿=全文，长稿=明确标注预览）、`original_draft_chars`、`original_draft_coverage`，`original_draft` 为全文。
  - `_brief`：`base_draft` 用 `bounded_preview(..., 16000, label='已写内容')`；prep 元数据 JSON/findings 超过 16000/12000 时标注预览与总字数；短稿文本不变。
  - 任务图（`build_task_writing_graph`/`_task_final_node`）：原稿类 agent 输入改用 `original_draft_preview` / `task_capture.result.text_preview` / `task_collect.result.text_preview`；任务图 gate 参数移除 `draft` 模板搬运（由 operation 按 case_id 读 case 全文）；review/revise/polish 的 A4/A7/A8 任务角色节点加 `agent._writing_long_draft` 运行期标记（不改节点类型/角色集合/边/门禁阈值）。
  - `parallel_review_case`：任务 review/revise 且 case 全文 >24000 时，A5/A6 各自按 12000 分段顺序调用（角色间仍并发），每段 step_id 加 `:segN`，合并 issues；短稿保持原单次调用与 step_id；在 `parallel_reviews[round].coverage` 与 `coverage.stages.parallel_review.roundN.initial/detailed` 记录全文覆盖。
  - `gate_review_case` / `gate_final_case`：任务路径若 draft 为空或为标注预览则按 case_id 从 case 读取全文（审校=原稿，修改/润色=当前稿）；兼容旧调用显式传入全文；记录 gate/final 全文校验覆盖（`original_total_chars`、`original_ranges`、`structure_checked`、`numbers_checked`、`ranges`、`segments`、`truncated`）。
  - `collect_revision`：长度守卫、润色结构比对、原稿→最终稿净差异全部基于全文 `original_draft`/`current`/`revised`；回退目标 `current` 为全文原稿（不是截断稿）；记录 `*.collect.roundN` 全文比对覆盖与 `changes_capped`；返回 `text_preview`/`text_chars`。
  - `capture_task_draft`：返回 `text_preview`/`text_chars`（全文仍保存于 case，diff 与审校基于全文）。
  - `_task_coverage_lines` 与 `_pack_task_review`/`_pack_task_changed`：审校意见、修改/润色对照与修订历史文档展示覆盖记录；逐行差异超过 400 行时明确标注“仅展示前 400 行，共 N 行”；原稿.md 写入全文原稿。
- `kb-next/src/langbot/pkg/product/writing_prep.py`
  - `_plan_and_evidence`：`base_draft` 用 `bounded_preview(..., 16000, label='原稿')`，超过 16000 时追加 `base_draft_chars` 与 `base_draft_is_preview=true`（明确标注预览，不静默截断）。
  - `_case_task_context`：`original_draft`/`draft` 预览用 `bounded_preview`（label 原稿/当前稿）并附 `original_draft_chars`/`draft_chars`。
- `kb-next/src/langbot/pkg/workflow/agents.py`
  - `run_agent` 开头识别 `config._writing_long_draft` 标记，调用 `run_writing_long_draft`；传 `plain_config`（去掉标记）避免递归；无 case/非任务路径返回 None 后继续原逻辑。
- 未改 `builtin/prompts/*`、`builtin/workflows/writing.json`、API Input 字段、数据库/表/设置 schema、依赖。

测试：

- 新增 `kb-next/tests/product/test_writing_long_draft.py`（26 个用例）：先红 8 个的最终版覆盖
  - 30k 与精确 100000 字原稿：`prepare_case` 返回/落盘全文、字数字符、标注预览、coverage 总长/覆盖区间/段数/`truncated=false`、100k 输入仍被 API 接受（100001 拒绝）。
  - 无损分段：拼回原文、连续区间、长度上限、尾部在最后一段。
  - 润色：尾部仅语言变化必须 `applied=True` 且保留尾部；尾部新增章节必须拒绝且回退到全文原稿（非 24000 截断）；尾部数字变化被全文 gate 拒绝。
  - 分段模型替身：A4 text 策略（prompt 含尾部/系统分段/不含未渲染模板）、A7 json_revised（尾部与 changes 合并）、A8 verify_pair（原稿/最终稿分段、尾部、items/verdict 合并与 coverage）；任一段无效 JSON 抛错并记录 `truncated=true`、覆盖区间不完整。
  - 并发审校：长稿 A5/A6 各按段调用、两路均覆盖尾部、issues 合并、case 覆盖记录；短稿保持 2 次调用与原名 step_id；短稿 coverage mode=full。
  - gate/collect 对 preview 或缺失 draft 从 case 读全文并用全文校验；交付文档保留全文原稿且展示覆盖范围；旧 case 无 coverage 字段仍可正常 collect/gate；`_brief` 长稿标明预览、短稿无预览标记；task context 长稿标明预览与总字数；任务图节点标记/预览字段与骨架校验不变。

## 3. 全文 / 分段 / 校验 / 覆盖 / 旧会话契约

1. **全文入 case**：`original_draft` 不再有 24000 切片；case JSON（原子写）与 `draft.text` 均存全文；`prepare` 返回 `original_draft` 全文与 `original_draft_chars`；100000 字用例通过 prepare 并回读落盘 JSON，尾部标记与数字保留。API 输入上限仍为 100000（未放宽/收紧）。
2. **仅预览可截且明确标注**：长稿模板只放 `original_draft_preview`（600 字 + “【原稿预览】仅展示前 600 字，共 N 字；完整原稿由系统按分段输入并合并处理”）；brief/plan/任务上下文的 16000 截断改为 `bounded_preview` 并写明总字数与完整内容由后续分段处理；prep JSON/findings 超限也加预览标注；`original_draft` 全文不再进入任务图模板（避免 100k 渲染预算与单次提示超限）。
3. **分段覆盖全文**：任务 review/revise/polish 的原文处理角色（A4 修改起草、A5/A6 审校、A7 修改/润色、A8 复签）在输入 >24000 字时按无损字符区间分段（每段 ≤12000）逐段调用；每段提示明确标注 `【系统分段 i/n】… 字符区间 [start,end)` 与“只处理/输出本段、由系统合并”；短稿（≤24000，含恰好 24000）保持原单次调用与原提示词（预览字段等于全文）。
4. **合并且保留尾**：A4 正文段合并沿用原稿每段尾部空白；A7 解析每段 JSON 的 `revised`/`changes` 并合并为单个 JSON（缺/坏一段直接失败，不输出缺尾稿）；A8 按最终稿分段并配对原稿对应段，逐段 items/verdict/false_positives 合并，任一段 fail 即 needs_revision，任一段解析失败返回不可解析文本触发门禁 parse_error。分段失败时记录 `truncated=true` 且 `covered_chars/ranges` 只计已完成分段，不伪称覆盖全文。
5. **全文确定性校验**：`collect_revision` 的润色结构比对（`_structure_headings`）、长度守卫、原稿→最终稿净差异全部读取全文 `original_draft`/`current`/`revised`；`gate_final_case` 的润色数字集合/结构比对读取全文 `original_draft` 与全文 final；`gate_review_case`/`gate_final_case` 对任务路径从 case 读取全文，预览/空 draft 不再参与校验；回退时 `revised=current` 为全文原稿（测试断言 29480 字尾部仍在）。
6. **覆盖记录**：`case.original_draft_coverage`（存储全文与分段计划：总长/区间/段数/`truncated=false`/`stored_full`/`chunked_plan`/阈值/分段大小）与 `case.coverage.stages`（每阶段 `total_chars`/`covered_chars`/`ranges`/`segments`/`truncated`；pair 另含 `original_total_chars`/`original_ranges`/`original_covered_chars`/`original_truncated`；全文比对另含 `structure_checked`/`numbers_checked`/`structure_ranges`/`numbers_ranges`/`diff_ranges`）。交付的审校意见/修改对照/修订历史展示覆盖记录；对照逐行差异截 400 行时明确注明总行数。
7. **旧会话兼容**：新增字段全部用 `.get`/默认值读取；旧 case 无 `coverage`/`original_draft_coverage` 仍可 collect/gate 并在后续补写覆盖台账（用例验证）；短稿提示词与操作 payload 语义不变（任务 gate 参数移除 `draft` 后由 operation 从 case 读取同一全文；旧调用显式传入全文仍优先使用）；主写作图与持久化 workflow（v4）未改、无需迁移；W-08 正文/版本、W-11 constraints、W-12 角色模型贯通、W-13 闭环门禁相关既有测试全部通过（含 `test_writing_constraints_contract.py`、`test_writing_parallel_review_model.py`、`test_writing_review_closure.py`、`test_writing_tasks.py`、`test_writing_prep*.py`、`test_writing_lease.py` 等）。
8. **无新增 schema/服务/依赖/模型调用重复**：未新增 API 输入字段、表、配置、服务、端口、依赖；短稿模型调用次数不变；长稿每角色调用数 = 分段数（上限约 ceil(字数/12000)，100k 为 9 段），仅在 >24000 时增加且每段覆盖不重叠原文区间；A5/A6 两路仍并发。

## 4. 残余风险 / 计划外发现（仅报告，不顺手改）

- 旧版已落盘的 case（W-14 前创建）当时已在 24000 处截断，丢失的尾部无法从现有数据恢复；本步仅保证新 case 全文落盘与任务路径不再截断，未做历史数据回填（计划外）。
- `task=write` 主写作图与快速通道未改为分段（本步范围是原稿任务路径）；主写作生成稿若超长仍为原单次调用，属既有行为。
- A2 方案角色与“审校→修订”接续上下文只拿到**明确标注的 16000 字原稿预览 + 总字数 + preview 标记**；完整原稿由 A4/A7/A5/A6/A8 分段处理，A2 本身不声称看过全文。
- 素材文本仍有既有限制（`materials.text[:20000]`、brief 内素材正文 1400 字预览），不属于 original_draft 范围，未改。
- 长稿分段为不重叠字符区间（全程覆盖、记录区间）；跨分段的语义问题依赖各段意见汇总与 A8 逐段复核，不保证跨段关联发现；A8 合并按同名项取最严判定。实际模型输出质量仍需真实模型验证（本步全部替身，不调用真实模型）。
- 模板整节点渲染预算仍为 100000 字符：长稿正文/审校/终稿已改为预览+分段，不再搬运全文；但若 prep brief/plan/evidence 或大量审校 issue/改动对照本身异常巨大，仍可能逼近既有模板预算（非本步新引入）。
- A4 修改稿（text 策略）分段合并后除“非空 + 区间覆盖记录”外无额外逐段事实校验，依赖既有 A5/A6/A8 门禁；修改/润色事实与结构错误仍由全文确定性检查（润色结构/数字）与既有 A8 阻断。

## 5. 工作区核对

- `git status --short`（完工）：仅
  - `M kb-next/src/langbot/pkg/product/writing.py`
  - `M kb-next/src/langbot/pkg/product/writing_prep.py`
  - `M kb-next/src/langbot/pkg/workflow/agents.py`
  - `?? kb-next/src/langbot/pkg/product/writing_long_draft.py`
  - `?? kb-next/tests/product/test_writing_long_draft.py`
  - `?? docs/evidence/audit-fix-S511-S560/W-14/`
- `git diff --check`：exit 0（无空白错误）。
- 未提交、未推送、未重启服务；未改 NAS/配置/版本/发布/台账/HANDOFF/ISSUES/修复任务清单；未真实调用模型。
