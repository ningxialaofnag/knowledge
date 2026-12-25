# W-14 / S-516 开工卡

- 时间：2026-12-26（Asia/Shanghai）
- 分支：`sync-055`；开工 HEAD `befe68ad`（W-13 / S-518）；开工时工作区干净。
- 铁律（重复）：只做当前项目技术方案、开发手册、施工计划、用户明确纠偏范围内的工作；方案/手册/计划没写的一律不做，看到问题只登记 `docs/ISSUES.md`，不顺手修、不扩范围、不换架构；不改 NAS/生产配置/版本/发布，不重启服务，不提交 git、不推送。本步批准范围仅限下列 W-14 必需文件；台账/HANDOFF/ISSUES/修复任务清单由主代理复核后统一更新，本步不改。

## 1. 当前步骤 / 门禁

- 步骤：**W-14 / S-516（高）**——长原稿全文入 case，分段处理，不做 24000 字硬截；结构/数字/差异校验基于全文并记录覆盖范围。
- 前置：W-08 正文/版本、W-11 constraints、W-12 模型、W-13 审校闭环门禁不得回退；W-13（HEAD `befe68ad`）对 `writing.py`、任务图与 `task_revise` 提示词的改动以当前代码为准。
- 门禁：先写失败回归并保存 `test-red.txt`（修复前明确失败）→ 最小修复 → `targeted-green.txt`、`writing-regression.txt`、`ruff.txt`、`full-check.txt`（`UV_NO_SYNC=1 bash kb-next/scripts/check.sh`，W-13 基线 1319+103、exit 0）→ `README.md`，交主代理复核。
- 不提交、不推送、不重启服务、不改 NAS/配置/版本/发布；不更新 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`。

## 2. 依据条款与审计定位

- `docs/修复任务清单-审计S511-S560.md` W-14 行（第 64 行）：长原稿全文入 case，分段处理，不做 24000 字硬截；结构/数字/差异校验基于全文。前置 W-08；完成判据：>24000 字原稿的尾部保留并可编辑；审校/润色不回退截断稿；覆盖范围有记录；短稿回归不变。
- `docs/audit/2026-12-25-writing-system-audit.md` S-516（第 61–65 行）：`prepare_case` 处 `original_draft[:24000]`；任务图直接用 `{{ prepare.result.original_draft }}`；润色结构比对拿截断 `original_draft` 与完整 `revised` 比较；接口允许输入到 100000 字。影响：>24000 字原稿尾部不进模型；润色结构比对失配并回退到截断的 `current`。方向：case 存全文并分段处理；仅日志/提示中截预览；结构/数字/差异校验基于全文并记录覆盖范围。
- `docs/ISSUES.md` S-516 行（第 4185 行）：同口径，待修（审计）。
- 主代理本次明确补充要求：仅日志/模型提示的预览片段可截且明确标注；模型实际处理必须覆盖全文（分段/分块），结果可核对、合并保留尾部、不能伪称覆盖全文；审校/修改/润色路径记录覆盖范围（总长/已覆盖区间/段数/截断情况）；结构/数字/差异校验基于全文 original_draft/full final；短稿 <24000 行为与既有回归不变；旧会话兼容；不新增 schema/模型调用过度重复。
- `kb-next/AGENTS.md`「开工硬闸门」：开工卡六项、计划外只登记、范围只改开工卡所列文件、一项门没过不写完成。

## 3. 批准范围（拟改文件）

- `kb-next/src/langbot/pkg/product/writing.py`
  - `prepare_case` 去除 `original_draft[:24000]` 硬截，case/`draft.text`/返回 `original_draft` 持久化全文；新增 `original_draft_preview`（长稿为明确标注的预览，短稿等于全文以保持提示词不变）、`original_draft_chars`、`original_draft_coverage`；在 case 记录覆盖台账。
  - 任务图（review/revise/polish）agent 输入改用明确标注的预览字段，并给 A4/A7/A8 任务角色加运行期分段标记（不改节点类型/角色集合/边/门禁阈值）；任务图 gate 参数不再经模板搬运全文，由 gate operation 按 `case_id` 从 case 读取全文做校验。
  - `parallel_review_case`：任务 review/revise 路径长稿按分段对 A5/A6 分别调用、合并 issues 并记录每段覆盖；短稿行为/调用次数不变。
  - `collect_revision`：润色结构比对与修改/润色长度守卫均基于全文 `original_draft`/`current`/`revised`；记录全文比对覆盖结果；回退目标 `current` 为完整原稿。
  - `gate_review_case` / `gate_final_case`：任务路径按 case 全文做结构/数字/差异校验（兼容旧调用显式传入的全文 draft）；写入全文校验覆盖记录；交付文档/审校意见保留全文原稿并显示覆盖范围。
  - `_brief`：`base_draft` 预览截断时明确标注“预览 + 总字数 + 由系统分段处理”，短稿提示词不变。
- `kb-next/src/langbot/pkg/product/writing_long_draft.py`（新增）：无损分段（字符区间连续、可拼回原文）、覆盖记录（总长/已覆盖区间/段数/截断情况）、预览生成、分段执行与合并（正文、JSON revised/changes、A8 逐段核对与 verdict 合并），仅由任务路径标记触发，不改变短稿路径。
- `kb-next/src/langbot/pkg/workflow/agents.py`：`run_agent` 识别任务图 `_writing_long_draft` 标记时调用上述分段 helper；无标记或短稿时走原逻辑不变。
- `kb-next/src/langbot/pkg/product/writing_prep.py`：`_plan_and_evidence` 的 `base_draft` 预览与 `_case_task_context` 的原稿/当前稿预览超过 16000 字时明确标注预览、总字数及全文由后续分段处理（不悄悄截断）。
- `kb-next/tests/product/test_writing_long_draft.py`（新增）：先红回归 + 定向覆盖（30k/接近 100k 全文持久化与 API 返回；分段 prompt 含尾部与合并；润色全文结构/数字校验、尾变化不误判、不回退截断稿；审校/修改/润色覆盖记录；短稿不变；旧 case 兼容）。
- `kb-next/tests/product/test_writing_tasks.py`：仅在既有断言因任务模板预览/分段标记需要同步时最小修改，保留原断言与失败样例。
- `kb-next/builtin/prompts/`：仅当分段处理确需提示词说明时最小修改（预计不改；若改则同步静态检查与 `builtin/workflows/writing.json` 仅在确需时）。
- `docs/evidence/audit-fix-S511-S560/W-14/`：`OPENING-CARD.md`、`test-red.txt`、`targeted-green.txt`、`writing-regression.txt`、`ruff.txt`、`full-check.txt`、`README.md`（补修红绿证据另存）。

## 4. 明确不做

- 不改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`、其他审计项（W-15+）。
- 不改 A1–A8 门禁/角色链/质量阈值语义；不新增 agent 角色/节点/边；不改主写作图 `build_writing_graph` 与快速通道的角色、门禁与短稿行为；不把长稿分段做成新工作流或新表/新 schema/新服务/新端口/新框架/新依赖。
- 不真实调用模型（全部替身/离线测试，不访问网络/模型服务）、不重启服务、不改 NAS/配置/版本/发布、不提交 git、不推送；不动 W-04 幂等/租约、W-08 版本/正文、W-10 幂等、W-11 constraints、W-12 角色模型、W-13 闭环门禁语义。
- 不把主写作任务（task=write）的生成稿长文纳入本次分段改造；不顺手修复审计外问题（只报告主代理）。

## 5. 验收命令

1. 先红（修复前运行）：`cd /Users/kevin/知识中枢/kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_writing_long_draft.py -q`，输出保存 `test-red.txt`，须明确失败。
2. 定向绿：上述 + `tests/product/test_writing_tasks.py tests/product/test_writing_parallel_review_model.py tests/product/test_writing_review_closure.py tests/product/test_writing_constraints_contract.py`（保存 `targeted-green.txt`）。
3. 写作核心契约回归：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py`（保存 `writing-regression.txt`，与 W-13 基线对比）。
4. ruff 变更 Python 文件：`cd /Users/kevin/知识中枢/kb-next && UV_NO_SYNC=1 .venv/bin/ruff check src/langbot/pkg/product/writing.py src/langbot/pkg/product/writing_long_draft.py src/langbot/pkg/product/writing_prep.py src/langbot/pkg/workflow/agents.py tests/product/test_writing_long_draft.py tests/product/test_writing_tasks.py`（保存 `ruff.txt`）。
5. 全量门：`cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`（保存 `full-check.txt`，期望 exit 0，W-13 基线 1319+103）。
6. 若改模板/提示词，另跑现有 prompt 契约/工作流静态检查并保存证据。

## 6. 计划外 / 待确认

- 计划外/待确认：无（不新增审计项；实施中若发现范围外问题，只写入最终报告交主代理登记 `docs/ISSUES.md`，不顺手修）。
- 已知范围边界（本步内如实记录残余）：`task=write` 主写作图与快速通道不改为分段（本次只针对原稿任务路径）；A2 方案角色与后续任务上下文中的原稿仅提供明确标注的预览（完整原稿由 A4/A7/A5/A6/A8 分段处理）；若实施中出现需新增 schema/提示词或调整超出本卡的改动，先停下向主代理报告，不擅自扩范围。
- API 允许输入 100000 字；本步保证 prepare/case 全文落盘与返回、任务路径分段读取与校验不再受 24000 硬截及模板 100000 字符预算限制；其余主写作流程既有限制只记录不扩改。
