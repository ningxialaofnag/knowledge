# W-13 / S-518 证据说明：A5/A6 高强度问题经 A7 改稿后逐条闭环，未闭环阻断 A8/交付

范围：仅 **W-13 / S-518**。未做其他审计项；未提交 git、未推送、未重启服务；未改 NAS/配置/版本/发布；未修改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`。开工 HEAD `1438e898`（W-12 / S-517），分支 `sync-055`，开工时工作区干净；完工后工作区仅本步改动（源码 1 个、工作流模板 1 个、提示词 3 个、既有测试 2 个、新增测试 1 个、本证据目录），均未提交。

## 1. 先红后绿

环境：仓库现有 `kb-next/.venv`，统一 `UV_NO_SYNC=1`；未安装新依赖、未真实调用模型（全部替身/离线单测，不访问网络/模型服务）。

- `test-red.txt`：修复前运行新回归 `tests/product/test_writing_review_closure.py`（初始 7 个用例）
  - **7 failed, 10 warnings**（exit 1）
  - 关键红：默认/快速/任务图仍写死 `ignore_reviews: True`；`gate_final_case` 在 A8 pass + 旧 `ignore_reviews=True` 时仍放行 A5 高风险未闭环；新闭环账本/修订 base_text 不存在；旧 `writing=v3` 图未迁移。
  - 修复过程中将该文件补到 10 个用例（增加日期/标准号确定性闭环、旧默认提示词升级、旧 final 无账本打包复核），最终全部通过。
- `targeted-green.txt`：最终定向回归（全部 `tests/product/test_writing*.py` + `test_core_writing_packages.py` + `test_step10_retirement.py` + `test_step13_models.py`）
  - **299 passed, 14 warnings**（exit 0；含新增 10 个用例）
- `writing-regression.txt`：写作核心契约回归（writing、quality、review、prompt_contract、route、route_compose、route_regression、skill_injection、core_writing_packages、writing_tools）
  - **104 passed, 10 warnings**（exit 0，与 W-12 基线一致）
- `ruff.txt`：`ruff check src/langbot/pkg/product/writing.py tests/product/test_writing.py tests/product/test_writing_tasks.py tests/product/test_writing_review_closure.py`
  - **All checks passed!**（exit 0）
- `full-check.txt`：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`
  - **1319 passed, 15 warnings + 103 passed, 7 warnings**，ruff/compileall/no_flask/no_cloud 全过（**EXIT=0**；W-12 基线 1309+103，新增 10 个用例即 1319+103）
  - 该记录产生于最终源码/测试落盘之后。
- 前端/界面未改，未启动/重启服务；未跑浏览器动态巡检。

## 2. 改动文件

源码：

- `kb-next/src/langbot/pkg/product/writing.py`
  - 工作流：`WRITING_WORKFLOW_VERSION = 4`；默认主图 `gate_final`/`gate_final2` 移除 `ignore_reviews: True`；快速通道和任务路径构建时移除该键；`validate_writing_fast_skeleton`、`validate_task_writing_skeleton` 改为拒绝 `ignore_reviews=True`；`validate_writing_skeleton` 的固定骨架比较会拒绝旧参数。
  - 迁移：新增 `_strip_legacy_ignore_reviews`、`_migrate_v3_review_closure_graph`；`ensure_workflow` 识别 `writing=v3` 时先备份 `writing-workflow-v3-backup.json`，清除 `gate_final`/`gate_final2` 的 `ignore_reviews` 并升到 v4 描述；v2 迁移路径也统一清除旧键；`v1`/`v2`/v3 迁移后都走原有骨架校验，不能靠旧图绕过。
  - 提示词升级：`REVIEW_CLOSURE_LEGACY_PROMPT_SHA256` + `_ensure_review_closure_prompts` 仅当 A7/A8 存储的 `instructions` 仍是升级前默认文本（SHA-256 命中）时，才换成新默认提示词；用户改过的提示词保留；升级会写回 workflow。
  - 闭环判定：新增 `_final_false_positives`、`_closure_*`、`_closure_issue_anchors`、`_closure_token_fix_evidence`、`_review_closure_items`、`_final_closure_verified`。`gate_review_case` 给每条 A5/A6 意见分配稳定编号 `{stage}-{round}-{index}` 并在门禁 summary 中显示。
  - 数据留痕：`collect_revision` 在 revision 记录新增 `base_text`（改稿前全文）和 `raw_changes`（A7 本次真实改动，任务路径的 `changes` 仍按原逻辑用原稿→最终稿净差异覆盖用于对照）。
  - 终审门禁：`gate_final_case` 不再用 `ignore_reviews` 改变 `all_pass`；只兼容读取旧 payload 并记录 `legacy_ignore_reviews_ignored`。把 `det-review-closures` 项并入 `items`/`gate`；`all_pass = gate.pass && closure_pass`。结果与 case 顶层保存 `review_closures` 账本、`review_closure_summary` 统计；summary 逐条列出未闭环/已闭环/误报记录；`_pack_fail` 未通过说明也列出闭环账本。
  - 打包复核：`pack_case`/`pack_task_case` 除 `all_pass` 外再查闭环；新 case 直接检查最终账本，旧 case 的 final 没有账本时重新做确定性闭环判定（不把旧 `all_pass=True` 直接当放行）。`_pack_pass` 的 `修订历史.md` 落地 A5/A6 高强度问题闭环记录。
  - 兼容：`task=review` 的 A5/A6 高风险问题是审校交付物，不套用写作闭环；短稿快速通道不跑 A5/A6，保持原独立终审逻辑；第 2 轮 A5/A6 审的是最终稿之后没有 A7，不能用产生该稿的第 2 轮改动来“证明闭环”，仅能由 A8 逐条误报记录放行，否则阻断。
- `kb-next/builtin/workflows/writing.json`：按 `build_writing_graph()` 同步重新生成（移除两个 `ignore_reviews`，内嵌 A7/A8 新提示词）。
- `kb-next/builtin/prompts/revise.md`：A7 修复 A5/A6 blocker/high 时 `changes.why` 写问题编号；明确改前/改后必须能在原文/修订稿核对；不得伪造改动或假称已修。
- `kb-next/builtin/prompts/review_final.md`：A8 输出新增可选 `false_positives`（`issue_id` + `reason` + `evidence`）；无原因/证据按未闭环阻断，不得只在总 verdict 写 pass 绕过。
- `kb-next/builtin/prompts/task_revise_final.md`：修改任务复签同样要求逐条闭环 + 误报留证。

测试与证据：

- `kb-next/tests/product/test_writing.py`：更新图结构断言（无 `ignore_reviews`）、快速通道篡改断言（置 True 必须拒绝）；将固化旧 bug 的终审测试替换为 `test_final_gate_blocks_old_review_flags_without_closure_and_signs_after_closure`：保留“A5 fail、A6 pass、A8 pass、ignore_reviews=True → 阻断且不能打包”的失败样例，再以 A7 真实改动记录验证 `all_pass=True` 与已闭环账本。
- `kb-next/tests/product/test_writing_tasks.py`：任务路径断言无 `ignore_reviews`；修订任务测试在 A7 前补走 A5/A6 门禁记录（空问题），符合真实任务链路。
- 新增 `kb-next/tests/product/test_writing_review_closure.py`（10 个用例，真实 `ProductWritingService`/`WritingCaseStore`/图构建，替身不调模型）：
  1. 默认/快速/任务图都不再忽略审校；篡改回 `True` 被骨架校验拒绝。
  2. A8 pass + 旧 `ignore_reviews=True` + 高风险未闭环 → `all_pass=False`、`should_revise=True`、打包被拒、账本 open。
  3. A5 高风险 → A7 真实改动（`base_text` + `changes`）→ A8 pass → `all_pass=True`、账本 `change-verified`、真实打包成功且 `修订历史.md` 留下闭环记录。
  4. 原问题片段已消除 → `loc-removed` 闭环。
  5. 日期/数值/标准号旧值消除或目标值写入且 `changes=[]` → `token-fixed` 闭环。
  6. 误报缺 evidence 仍阻断；A8 按 issue id 给出 reason + evidence 后放行并落 `false_positive` 账本。
  7. 第 2 轮 A5 高风险 + A8 pass + 旧 ignore + 第 2 轮改动 → 仍阻断、不能打包。
  8. 旧 `writing=v3` 持久化图升级：生成 v3 备份、清除 `ignore_reviews`、v4 描述、骨架通过。
  9. 旧默认 A7 提示词按 SHA 升级，用户自定义 A8 提示词不被覆盖。
  10. 旧 case 只有 `all_pass=True` 无闭环账本、仍存在未闭环高风险 → 打包时复核阻断。
- 本目录：`OPENING-CARD.md`、`test-red.txt`、`targeted-green.txt`、`writing-regression.txt`、`ruff.txt`、`full-check.txt`、`README.md`。

## 3. 核心契约

### 3.1 待闭环清单与逐条判定

- 只统计 A5/A6 的 `blocker`/`high`（沿用 `_severity`：`blocker/阻断` → blocker，`high/高` → high）；medium/low 不阻断。
- 第 1 轮（及任务修订的第 1 轮）A5/A6 之后存在 A7 改稿，A8 门禁对本轮全部高风险逐条验证；第 2 轮 A5/A6 针对最终稿本身且其后没有 A7，不能拿产生该稿的第 2 轮改动当闭环证据。
- 允许的闭环方式（均写入账本 `status/method/evidence`，可追溯）：
  1. `loc-removed`：A7 修订已应用，原问题 `loc` 片段（规范化空白后）不再出现在修订稿。
  2. `token-fixed`：问题文本中的日期/数值（带单位、百分比）/标准号等硬标识，旧值已从修订稿消除，或问题 `fix` 要求的目标值已写入修订稿且原稿没有。
  3. `change-verified`：A7 `changes` 中本次真实改动（优先用 `raw_changes`）的 `after` 出现在修订稿、`after != before` 且不是原稿已有的未变内容；能通过问题编号（`why` 中 `initial-1-1` 等）、问题/改动文本 4 字以上重叠或数字/标准号标识关联到该问题。
- 不能判定闭环的高风险项保持 `open`：`det-review-closures` 项判 `fail`、`all_pass=False`、`should_revise=True`（第 1 轮）或 `pack_fail`；未通过说明、summary、case/final 账本都列出 issue_id、严重度、loc、problem。
- 缺少 A5/A6 审校记录、审校结果解析失败也作为 open 的 blocker 项阻断（快速通道和 `task=review` 除外），避免删除审校记录绕过。

### 3.2 误报留证

- 仅接受 A8 本次 `items` JSON 内的 `false_positives` 数组；每条必须同时有非空 `issue_id`（匹配 A5/A6 稳定编号）、`reason`、`evidence`，否则不生效。
- `confirmed_by` 默认 `final`，不接受 `initial/detailed/revise/a5/a6/a7` 自确认；账本记录 `status=false_positive`、原因、证据、确认方。
- 未列入或依据不完整的高风险项继续阻断；A8 总 verdict 写 pass 不能绕过。误报记录同样进入 summary、未通过说明和 `修订历史.md`。

### 3.3 门禁、打包与兼容

- 默认/快速/任务图不再带 `ignore_reviews: True`；旧 payload 的 `ignore_reviews=True` 被忽略（结果标记 `legacy_ignore_reviews_ignored=true`），不再改变 `all_pass`。
- `gate.pass` 由确定性项 + `det-review-closures` + A8 模型项共同决定；`all_pass = gate.pass && closure_pass`。`round1_pass`/`round2_pass` 仍只看 `all_pass`。
- `pack_case`/`pack_task_case` 成功打包前再校验闭环；旧持久化 final 无账本时重新做确定性判定，旧 `all_pass=True` 不能独立绕过。
- `task=review` 保持原语义：A5/A6 高风险是审校产出，不作为审校失败；短稿快速通道无 A5/A6，保持独立终审；两轮上限、A5/A6 并发、A7/A8 角色、工具快照、run_id/meta、W-11 constraints、W-12 模型贯通均未改。
- 工作流 marker 升为 `writing=v4`；旧 v3/v2/v1 图前进迁移不重建历史；仅哈希命中旧默认的 A7/A8 提示词被升级，自定义提示词/模型/工具/超时保留。

## 4. 残余风险 / 计划外发现

- 闭环的确定性部分是文本/标识核对（loc 消除、日期/数值/标准号锚点、改前改后片段验证）加 A8 逐条误报证据，不是语义证明；模型性质的问题若既未改变原文片段、无日期/数值/标准号锚点、A7 又未给出可核对 changes，会按未闭环阻断（fail-closed），需要重跑改稿/复核，不会被静默放行。
- 误报由 A8 逐条给出原因+证据并写入账本；本步没有新增人工确认 UI/接口（避免扩范围），误报依据的可信度仍取决于 A8 输出，但不存在“总 verdict pass 直接放行”的路径。
- 旧 case 的 final 若无新账本，打包复核时无法使用当时 A8 的 `false_positives` 原文，只能按确定性证据重算；旧误报个案可能被重新阻断，需要重新走门禁。旧 `pack_pass` 已交付记录不会被改写。
- 旧持久化 v2/v3 工作流中用户自定义的 A7/A8 提示词不会被覆盖；若未同步到新契约，A8 可能不输出 `false_positives`，此时任何高风险只能靠确定性闭环，未闭环会被阻断（fail-closed）。
- 本次未真实调用模型，闭环端到端行为由替身 operation 测试覆盖；`deploy/.build` 旧构建产物未改（不属于 W-13 源码主线）。
- 未发现需要顺手修复的计划外问题。
