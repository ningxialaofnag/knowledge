# W-26 / S-532 证据说明：忽略回显根对象/数组，严重度别名归一与未知 fail-closed

范围：仅 **W-26 / S-532**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`9caa0a59`（W-25 / S-531，`sync-055`），工作区干净。
- 根因：产品 `_parse_json_object` 从每个 `{` 位置取第一个可解析 dict，模型正文回显的旧 JSON 会先被当成答复；`_json_array_checked` 取首个可解析数组（且 `\[.*\]` 贪婪）；`_severity` 对 `critical/P0/严重` 或缺失/未知都默认 `medium`，`review_gate` 仅 blocker/high 阻断，可能静默放行严重问题。

## 修法

- `_parse_json_object`（产品）：
  - 先找最后一条 fenced ` ```json ... ``` ` 块并严格 `json.loads` 根对象；fenced 中若有回答，优先于散落回显文本。
  - 整段文本本身就是合法根对象时直接采用。
  - 否则扫描完整顶层 JSON 对象（成功解码后跳过整个对象，不把其内部嵌套/回显碎片当候选），取**最后一个**完整对象（最终答复通常在最后）；嵌套/先出现的回显不再优先。
  - 根值不是 dict 的返回 None，保持原根对象契约。
- `_json_array_checked`（核心 `audit`）：采用同样策略：最后 fenced JSON 数组/整段数组/最后完整顶层数组；坏 JSON/非数组返回明确错误，不再让回显旧数组优先。
- `_severity`（产品评审）：
  - `中/medium/moderate/P1` → medium；`低/low/minor/P2/P3` → low；
  - `高/high/高风险` → high；`blocker/阻断/critical/P0/严重/严重问题` → blocker；
  - 缺失、空串或任何未知等级 → `blocker`（fail-closed：`review_gate` 将其当高风险阻断，不降 medium、不静默放行）。
  - 保留 `blocker/high/medium/low` 旧格式与 `高/中/低` 中文旧格式。
- 未改 `_model_row`/W-20 自检行严重度（已按 W-20 契约），未改 W-25 分块与失败报告字段。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行两个新测试文件 → **10 failed, 9 passed**，exit 1；回显对象/数组被优先取、critical/P0/严重被降 medium、未知/缺失被 medium 共十项先红。
- `targeted-green.txt`：`tests/kb_core/test_json_array_strict.py tests/product/test_writing_json_strict.py` → **19 passed**，exit 0。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **330 passed, 14 warnings**，exit 0。
- `ruff.txt`：变更的 2 个源文件 + 2 个测试文件 → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1369 passed + 162 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1352+160，本项新增 19 个用例即 1369+162）。

## 行为边界

- 根对象/数组优先最后 fenced 或最后完整顶层对象，仍允许现有 fenced JSON + 说明文字、纯 JSON、以及有噪声但最后给出合法答案的旧格式；不是对每个任意嵌套 JSON 的全面语法验证。
- 未知/缺失严重度映射为 blocker（fail-closed），不算解析错误但仍然阻断；`critical/P0/严重` 映射 blocker 而不再 medium。`P1` 为 medium、`P2/P3` 为 low，保持等级契约。
- 未改 W-20 模型行 `critical/P0/严重` → 高；未改 W-25 自检数组解析之外的覆盖逻辑；都继续通过。
- 计划外发现：无。

## 工作区核对

改动仅 `kb-next/src/langbot/pkg/product/writing.py`、`kb-next/src/kb_core/writing/audit.py`、2 个新测试文件与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
