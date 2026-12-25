# W-21 / S-522 证据说明：章节完整性只看标题行，正文不参与

范围：仅 **W-21 / S-522**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`5e1e48c2`（W-20 / S-521，`sync-055`），工作区干净。
- 根因：`_section_hits` 在 `_headings` 为空时退化为 `[全文]`，且匹配时用 `c in full`（全文子串）；`SECTION_ALIAS` 的“问题/要求/依据”等泛词因此会被正文句子命中，整节缺失也判齐。

## 修法

- `_section_hits`：
  - 删除“无标题时用全文”的回退，删除 `c in full`；只对 `_headings(text)` 识别出的正式标题行匹配。
  - 受控纯标题行：整行正好等于所需章节名或其受控同义标题（如快速稿的“是什么”“解决什么问题”）才算标题。
  - 受控标题+冒号标签：行首标签（`：`/`:` 前）是受控章节名/别名时视为章节标签，保留既有 `请示缘由：因设备老化。` 这种带内容的标题行测试契约。
  - 其他正文句子无论出现“问题/要求/依据/范围/结论/措施”等词都不参与章节判定。
  - 保留原有正式标题识别（`【小节】`、Markdown `#`、中文/阿拉伯编号）和同义标题词表，不改门禁其他项。
- `_check_sections`/`draft_gate` 均共用 `_section_hits`，因此起草门禁与审计同时修复；W-13/20 终审核查不依赖正文子串假阳性。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行新测试 → **4 failed, 1 passed**，exit 1；正文问题/要求词语假命中、纯受控标题/正文区分、草稿门禁与审计同步、其他节标题不能覆盖缺失节四项先红。
- `targeted-green.txt`：`tests/kb_core/test_section_hits.py tests/kb_core/test_writing_core.py` → **12 passed**，exit 0。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **309 passed, 14 warnings**，exit 0。
- `ruff.txt`：`ruff check src/kb_core/writing/workflows.py tests/kb_core/test_section_hits.py` → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1348 passed + 150 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1348+145，本项新增 5 个用例即 1348+150）。

## 行为边界

- 正式标题行/受控纯标题/受控标题冒号标签之外，其他无标记行一律不当作章节标题；若旧稿使用未登记的同义标题，会按缺章处理并由门禁要求补写，不能靠正文词绕门禁。
- `_HEAD_RE`/`SECTION_ALIAS` 未改；正式文种原有 `【小节】`、编号标题和同义别名回归通过。
- 未改 W-13 闭环、W-20 严重度、W-24 占比、W-18/19 规则。
- 计划外发现：无。

## 工作区核对

改动仅 `kb-next/src/kb_core/writing/workflows.py`、新增 `kb-next/tests/kb_core/test_section_hits.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
