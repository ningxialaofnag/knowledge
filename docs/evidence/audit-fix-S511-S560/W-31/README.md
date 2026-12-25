# W-31 / S-540 证据说明：文档生成失败回退时使用真实格式键与醒目提示

范围：仅 **W-31 / S-540**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`808477c7`（W-30 / S-539，`sync-055`），工作区干净。
- 根因：`pack._docx`/`_xlsx` 失败分别回退 `.md`/`.csv`，但 `pack.pack` 的 outputs 固定键仍是 `docx`/`audit_xlsx`；产品 `_pack_pass`、`_pack_fail` 与任务修改/润色 `_pack_task_changed` 也按 Word/Excel 键注册与调用，summary 仍说“定稿/Word/Excel 成功”，UI 标签按错误键显示。

## 修法

- 核心 `pack.pack`：
  - 按真实扩展名分配 outputs 键：`.docx`→`docx`，否则 `docx_fallback_md`；`.xlsx`→`audit_xlsx`，否则 `audit_xlsx_fallback_csv`。
  - 记录 `fallback_warnings`：明确“Word 生成失败：当前是 Markdown 回退稿（docx_fallback_md），不是 Word 定稿”“Excel 生成失败：当前是 CSV 回退核查表（audit_xlsx_fallback_csv），不是 Excel 文件”。
- 产品 `writing.py`：
  - `_pack_pass` 只注册 outputs 中真实存在的 docx/docx_fallback_md 与 audit_xlsx/audit_xlsx_fallback_csv 键；summary 追加 `注意（格式回退）：...`；`case['format_fallback_warnings']` 留痕。
  - `_pack_task_changed`（修改/润色）：docx 实际为 `.md` 回退时键改为 `revised_docx_fallback_md` / `polished_docx_fallback_md`（不再注册 `revised_docx`/`polished_docx`），summary 醒目提示非 Word，保存 warnings。
  - `_pack_fail`：核查表回退 CSV 时键为 `audit_xlsx_fallback_csv`，summary 同样醒目提示。
  - 正常 `.docx`/`.xlsx` 路径保持原键（docx/audit_xlsx/revised_docx/polished_docx），原 summary 前文不变。
- 标签：`labels.py` 与 `writing_pipeline.DELIVERABLE_LABELS` 新增四个回退键的中文标签（明确 Markdown/CSV 回退；Word/Excel 生成失败）。
- 未改 `_docx`/`_xlsx` 回退生成逻辑、文件内容与上游流程；未改 W-32 版式/疑点清单、W-30 XLSX 单元格安全。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行新增 `tests/kb_core/test_format_fallback.py` + `tests/product/test_writing_format_fallback.py` → **4 failed**，exit 1；核心 outputs 仍挂 docx/audit_xlsx、主流程仍注册旧键/无格式提示、任务修改/润色两个参数化用例仍注册 Word 键并称完成。
- `targeted-green.txt`：上述新增测试 → **4 passed**，exit 0。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **340 passed, 14 warnings**，exit 0。
- `ruff.txt`：变更的 4 个源文件 + 2 个新测试文件 → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1380 passed + 166 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1377+165，本项新增 4 个用例即 1380+166）。

## 行为边界

- 回退路径：交付物不含假的 `docx`/`audit_xlsx`/`revised_docx`/`polished_docx` 键；真实键与文件扩展 `.md`/`.csv` 一致，kind 由 `_register_file` 按扩展名给出，标签明确非 Word/Excel，summary 明显提示“不是 Word/Excel 文件”。旧文件/正文内容不丢。
- 正常路径：docx/xlsx 生成成功仍使用原键与原标签，原 summary 正常；修改/润色成功路径原测试通过；失败稿路径同样按真实 CSV 键提示。
- 未改错误/失败判定与正常门禁；未改 W-30 XLSX 单元格安全、W-29 rewrite 原稿边界、W-28 pipeline。
- 计划外发现：无新增待修。

## 工作区核对

改动仅 `kb-next/src/kb_core/writing/pack.py`、`kb-next/src/langbot/pkg/product/writing.py`、`kb-next/src/langbot/pkg/product/labels.py`、`kb-next/src/langbot/pkg/product/writing_pipeline.py`、新增两个测试文件与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
