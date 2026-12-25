# W-32 / S-541 证据说明：待确认清单收齐未闭环项，版式失败明确不可交付

范围：仅 **W-32 / S-541**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`3df2796c`（W-31 / S-540，`sync-055`），工作区干净。
- 根因：`_pending_md` 只列无依据标记/起草门禁/未能修改清单项/版式问题，没接 ultimate final `items`/`warns`、全部 audit 差异行；产品 `_pack_pass` 还把 `revise_res.skipped` 写成 `[]`。`pack.pack` 记录 `format_audit`，但 `_pack_pass` 不看 pass=False，仍 `status=delivered` 并输出“已通过…并完成交付”。

## 修法

- 核心 `pack._pending_md` 新增 `final_res`（由 `pack(..., final_res=...)` 传入）：
  - 收集 final `items` 中 verdict 非 pass/通过/空，或 severity 为 warning/low/medium/中/低 的项目，列名称/结论/说明；再补 final `warns`（字符串或对象，且按名称去重）。
  - 列出全部 `audit_result.rows` 的合规差异（严重程度、原文、问题、建议）；不再只写“N 条差异”而清单无具体行。
  - 保留原本的未支持标记、起草门禁、未能自动修改、漏写章节、版式问题/通过；`revise_res.skipped` 真实传入不再固定 []。
  - 只有确实没有任何项时才写“本轮未发现需要人工确认的疑点”；无问题时“终审警告/合规差异（”不出现（测试断言）。
- `pack.pack` 新增 record `delivery_blocked = format_audit.pass is False`；原 `format_audit`/`fallback_warnings`/真实格式键保留。
- 产品 `_pack_pass`：
  - 传入最终轮 `case.finals[round].items/warns` 与真实 `revisions...skipped`。
  - 版式 `format_audit.pass is False` 时，summary 改为“不可交付：公文版式自动校验未通过（问题列表）。当前文件仅供核对，不是定稿。”；不再输出“已通过起草、初审、详审、终审门禁并完成交付。”
  - `case.status='not_passed'`、`failure_stage='format'`、`delivery_blocked=True`，记录 `format_audit`/warnings；文件仍注册供核对，不谎称定稿。
- 未改终审门禁/`all_pass`/闭环算法；未改 W-31 格式回退键、W-13 高风险闭环。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行 `tests/kb_core/test_format_fallback.py` + `tests/product/test_writing_format_fallback.py` → **4 failed, 3 passed**，exit 1；待确认清单漏 final warns/audit rows、无问题时旧行为、产品未向 pack 传 final/skipped、版式失败仍正常交付为先红。
- `targeted-green.txt`：上述两文件 → **7 passed**，exit 0（含原 W-31 的 3 个回退键测试 + W-32 新增 4 个）。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **341 passed, 14 warnings**，exit 0。
- `ruff.txt`：变更的 2 个源文件 + 2 个测试文件 → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1381 passed + 168 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1380+166，本项新增 3 个用例即 1381+168）。

## 行为边界

- 无问题时清单仍以“本轮未发现需要人工确认的疑点”收尾；存在 final warn/中低风险 item、final warns 或任何 audit 差异行时会在清单逐条列出，不再误报“无”。
- 版式失败（含公文回退 Markdown 时 `_format_audit` 返回失败）不再被正常定稿掩盖：summary 以“不可交付”开头，case 状态 not_passed、failure_stage=format、delivery_blocked=True；交付文件仅作核对件。正常版式通过与通用文种（无 format_audit）保持原 delivered 与正常 summary。
- 未改终审通过/失败/复签规则、W-31 回退键与标签、W-13 闭环判定；未改真实服务/NAS/配置/版本/发布。
- 计划外发现：无新增待修。

## 工作区核对

改动仅 `kb-next/src/kb_core/writing/pack.py`、`kb-next/src/langbot/pkg/product/writing.py`、`kb-next/tests/kb_core/test_format_fallback.py`、`kb-next/tests/product/test_writing_format_fallback.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
