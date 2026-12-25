# W-19 / S-520 证据说明：按指标跨全部相关素材句核对数字

范围：仅 **W-19 / S-520**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`21bf475b`（W-18 / S-519，`sync-055`），工作区干净。
- 根因：`_check_numbers` 先找最相似的**单条**素材句，把这个单句的全部数字当“全集”；草稿合并两个正确事实（经费500万元+工期30天）时，第二个数字在第一条素材句找不到就被报高风险。

## 修法

- 新增 `_metric_clusters`/`_metric_number_parts`：
  - 先按 `，,；;。！？` 和换行分句，把每个数字归到同分句里最近的指标词（`经费`/`预算`/`工期`等；紧邻的“经费预算”作为同簇，二者都绑定该数字）。
  - 全篇素材按指标汇总所有相关分句中的数字，形成 `mat_by_metric`：同一指标跨多条素材句时取并集，不再只取最相似单句。
  - 无指标分句的数字记为 `unassigned`，用全部素材数字集合核对；不再有“相似度门槛才查数字”。
- `_check_numbers` 重写：
  - 草稿每个数字按指标到 `mat_by_metric[metric]` 对该指标全部相关素材值；不在并集即列异常。交换两项指标值（经费写30、工期写500）双方都查不到，仍报高风险。
  - 无指标数字在全部素材数字查无时列中风险；所有素材都没有的编造指标值仍可报；来源库仍为内部私有库。
  - `不符合点` 列出冲突的数值与对应指标/素材值，严重度：有指标冲突为高，仅无指标数字查无为中。
- 保留 arXiv 编号等既有引用剥离规则（W-18 已收紧路径/URL）；未改标准号/依据覆盖逻辑。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行新测试 → **3 failed, 2 passed**，exit 1；合并正确事实、同指标跨多条素材句、全素材非指标数字三项先红。
- `targeted-green.txt`：`tests/kb_core/test_number_metrics.py tests/kb_core/test_writing_core.py` → **12 passed**，exit 0。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **308 passed, 14 warnings**，exit 0。
- `ruff.txt`：`ruff check src/kb_core/writing/audit.py tests/kb_core/test_number_metrics.py` → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1347 passed + 128 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1347+123，本项新增 5 个用例即 1347+128）。

## 行为边界

- 指标归属是分句级确定性启发式：同分句多个指标用最近词簇绑定；没有指标的数字按全部素材数字查；极复杂多重并列/转折句可能归错指标，宁可提示人工核对，不静默改成正确。
- 同一指标允许值取所有相关素材句的并集，因此用同指标另一个正确素材值不会被误杀；用未出现的数字仍高风险。
- 未改 W-20 模型严重度、W-24 占比口径、W-18 依据词覆盖、W-17 标准号审计。
- 计划外发现：`_metric_hit` 旧辅助函数保留但已无调用（未删除，避免扩大改动）；无新增依赖/配置/服务。

## 工作区核对

改动仅 `kb-next/src/kb_core/writing/audit.py`、新增 `kb-next/tests/kb_core/test_number_metrics.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
