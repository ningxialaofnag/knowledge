# W-30 / S-539 证据说明：合规核查 XLSX 不可信文本强制字符串单元格

范围：仅 **W-30 / S-539**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`88bd7794`（W-29 / S-538，`sync-055`），工作区干净。
- 根因：`xlsx_write.build_workbook` 直接 `ws.append(cells)`；openpyxl 会把以 `=` 开头的字符串写成公式（`data_type='f'`），合规核查表的 `原文片段/规范原文/不符合点/修改建议/来源库` 来自模型或素材，可含 `=HYPERLINK(...)` 等公式注入，打开 XLSX 时被当公式/外链。

## 修法

- `xlsx_write`：
  - 新增 `_force_text_cell`：字符串强制 `data_type='s'`；危险首字符（`= + - @` 以及 `\t/\r`）额外 `quotePrefix=True`，单元格内容保持原样（不加可见引号、不丢字符）。
  - `build_workbook(..., force_text=False)` 与 `xlsx_write(..., force_text=False)` 为显式可选边界：`force_text=True` 时表头列名与全部数据行的字符串单元格均强制文本；数值 int/float 不转字符串、仍按数值单元格写入；默认 `force_text=False` 保留工具原有公式支持（显式信任调用方可用）。
  - 对齐判断改为 `c.data_type=='f'` 才按公式右对齐；强制文本的 `=` 开头字符串按普通文本左对齐/换行。
- `pack._xlsx`（合规核查表生成）调用 `xlsx_write(..., force_text=True)`，审计行里的原文/问题原文/来源库等多方不可信文本全部按文本单元格入库。
- 未改工具 schema 或默认行为（LLM 现有 `xlsx_write` 仍可按原契约生成公式；仅核查表打包路径强制文本）；未改 docx/csv 回退逻辑。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行新测试 → **2 failed, 1 passed**，exit 1；`force_text=True` 的 `=表头/ HYPERLINK/ + / - / @` 仍是公式或核查表打包后 `data_type='f'` 两项先红；默认信任公式旧行为已通过（保留守护）。
- `targeted-green.txt`：`tests/kb_core/test_xlsx_formula_safe.py` → **3 passed**，exit 0。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **337 passed, 14 warnings**，exit 0。
- `ruff.txt`：`ruff check src/kb_core/tools/xlsx_write.py src/kb_core/writing/pack.py tests/kb_core/test_xlsx_formula_safe.py` → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1377 passed + 165 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1377+162，本项新增 3 个用例即 1377+165）。

## 行为边界

- 核查表内所有字符串（含表头、`原文片段`、`规范原文`、`不符合问题`、`修改建议`、`来源库`、严重程度等）均 `data_type='s'`，重新用 `load_workbook(data_only=False)` 读回内容完全一致（测试断言）；`=HYPERLINK`/`+SUM`/`-1+1`/`@cmd`/`00123` 都按文本，正常数值 123/45.6 仍为数值。
- 通用 `xlsx_write` 默认仍支持显式信任公式（`=SUM(...)` 回读 `data_type='f'`）；合规核查表打包通过 `force_text=True` 不走公式解释。不要用它来执行任何不可信公式。
- 未改 docx/xlsx 失败回退（W-31）、CSV 回退、W-29/28 逻辑；未新增加密/沙箱，纯单元格类型安全修复。
- 计划外发现：无。

## 工作区核对

改动仅 `kb-next/src/kb_core/tools/xlsx_write.py`、`kb-next/src/kb_core/writing/pack.py`、新增 `kb-next/tests/kb_core/test_xlsx_formula_safe.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
