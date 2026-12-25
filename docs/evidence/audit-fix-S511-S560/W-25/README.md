# W-25 / S-531 证据说明：模型自检分块覆盖全文，失败/坏 JSON 与通过分离

范围：仅 **W-25 / S-531**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型（全部模型 HTTP/runner 为替身）。

- 开工 HEAD：`183f4051`（W-24 / S-530，`sync-055`），工作区干净。
- 根因：`audit._llm_rows` 将 `materials_block[:7000]` 与 `text[:7000]` 截断，且 `_materials_block` 每素材默认只取前900/800字；异常直接 `return []`；`_json_array` 对坏 JSON 也返回 `[]`，调用方无法区分“模型说没有问题”与“模型失败/返回不可解析”；产品 `_model_audit_rows` 同样 `text[:7000]` 且异常返回 `[]`，只有有行才写 `model_checked=True`。

## 修法

- `audit` 核心：
  - `SELFCHECK_CHUNK_CHARS=7000`、`_chunk_ranges` 生成连续无损字符区间。
  - `_selfcheck_plan`：草稿按7000字分块；素材用每份完整 `text` 重建 `_materials_block`（不再每份只取前800/900字），将整个素材块按7000字分块；对每个“草稿块×素材块”生成带片段编号/字符区间标注的严格 JSON 审计提示。提示成对覆盖全部草稿与素材，不丢尾。
  - `_json_array_checked` 区分合法 JSON 数组（含空 `[]`）与非法/坏 JSON；`_json_array` 兼容旧调用（失败仍返回空列表，但内部报告知道失败）。
  - `_llm_rows_report` 逐对调用模型，记录 `attempts`、成功的 `(text_index,material_index)`、失败/坏 JSON 的 error（含草稿/素材区间）；`_model_report_fields` 输出 `model_checked`（仅所有计划调用成功且无错误时为 True）、`model_status`（checked/partial/failed/skipped）、`model_attempts`、`model_successes`、`model_errors`、`model_coverage`（text_chars/ranges/covered_text_ranges/covered_text_chars/material_* /planned_calls/successful_calls/failed_calls/truncated）；`audit.audit` 返回这些字段；`use_llm=False`/无素材明确 skipped、checked=False。
  - `_llm_rows` 保留旧签名并可选 `report`，同步核心/旧调用兼容；不再 `rows[:20]` 丢尾部模型问题。
- 产品层：
  - `_model_audit_rows(..., report=None)` 用同一 `_selfcheck_plan` 逐草稿块×素材块异步调用；坏 JSON/异常按区间写 `model_errors`，成功才记 pair；不再 `text[:7000]` 或异常静默 `[]`；支持模型返回合法 `[]`（success、rows 空但 model_checked True）。
  - `selfcheck_case` 将 report 合并进 `case.audit`；摘要新增“模型自检：已覆盖全文/部分覆盖/失败/未执行（尝试 N 次，成功 N 次，错误 N 条，草稿覆盖 X/Y 字）”；返回 `model_checked/model_status/model_attempts/model_errors/model_coverage`；确定性 audit/rows/un grounded 仍保留，模型失败不阻断确定性检查但不再显示为已检查。
- 模型初始 `llm_model`/上下文获取失败也写一条 `model_errors` 并 `model_checked=False`、status=failed。
- 未改 W-20 `_model_row`/严重度/强制遗漏；未改 `_json_array` 的旧调用返回语义，仅新增区分入口（严格根对象/回显解析留 W-26）。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行两个新测试文件 → **6 failed**，exit 1；长草稿尾部未审、长素材尾部未审、模型异常/坏 JSON 不可区分、产品未分块/无报告六项先红。
- `targeted-green.txt`：`tests/kb_core/test_selfcheck_coverage.py tests/product/test_writing_selfcheck_coverage.py` → **6 passed**，exit 0。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **313 passed, 14 warnings**，exit 0。
- `ruff.txt`：变更的 2 个源文件 + 2 个测试文件 → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1352 passed + 160 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1350+156，本项新增 6 个用例即 1352+160）。

## 行为边界

- 覆盖按字符区间计算，草稿块×素材块全成功才把该草稿区间标为 covered；某 pair 失败/坏 JSON 时 `model_checked=False`，status partial/failed，`model_coverage.truncated=True`，不伪称通过。
- 模型失败/坏 JSON 只使模型自检不计通过并显式告警；不阻断确定性 audit/gate（避免模型抖动阻断已有确定性结论），但 `model_checked`/`model_status`/summary/audit 不显示成“检查通过”。
- 每个素材完整文本进入自检；素材块/草稿块都按7000字符上限调用，长输入调用次数最多为 ceil(草稿字数/7000) × ceil(素材块字数/7000)，较此前多但覆盖完整；未加并发/新服务/新依赖。
- `_json_array_checked` 仍为“找到可解析数组”的旧宽容解析，W-26 再按严格根对象/回显噪声/严重度契约处理；本步不声称解决 W-26。
- 计划外发现：无。

## 工作区核对

改动仅 `kb-next/src/kb_core/writing/audit.py`、`kb-next/src/langbot/pkg/product/writing.py`、2 个新测试文件与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
