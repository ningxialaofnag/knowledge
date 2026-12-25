# W-17 / S-524 证据说明：标准号按基础号+年代号核对，建议使用规范编号

范围：仅 **W-17 / S-524**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`e0179c8c`（W-16 / S-523，`sync-055`），工作区干净。
- 根因：`_check_superseded` 用包含年代号的完整 `std_no` 做现行标准键，又用 `key + 年代` 判断正文是否带年代，等于要求 `GB/T 22239—2019—年份`；建议还把 `impl_date` 当版本号。`_check_unverifiable_std` 的旧版建议使用去空格的拼接编号。

## 修法

- `_check_superseded`：
  - 现行标准按基础号（`_std_base`）建索引，同基础号有多个现行素材时保留年代较新的记录。
  - 正文标准号拆出基础号+年代号；基础号命中且**正文缺年代**才提示高风险“未标注年代号”，建议 `补全年代号，并改用现行有效版本 <素材 std_no 原样规范编号>`，不再用 `impl_date`。
  - 正文已写年代时不在此处报；是否旧版交给 `_check_unverifiable_std` 对照素材版本统一判断，避免同一致命问题重复两行。
- `_check_unverifiable_std`：
  - 按基础号收集素材中出现的所有年代及其规范标准编号；优先保留素材 `std_no` 原样形式。
  - 正文年代低于素材最新版时，规范原文与修改建议使用规范编号（如 `GB/T 22239—2019`），不再是 `impl_date` 或去空格拼接；同样不再附加“注明实施日期”的错误建议。
- 保留：素材未检索到该标准、年代久远建议核实等既有提示不变。

## 先红后绿

- `test-red.txt`：在隔离旧 HEAD 工作树（未污染主线）运行新测试 → **4 failed**，exit 1；暴露正确带年代被报缺年代、缺年代建议使用 `impl_date`、旧版建议非规范编号/重复提示等。
- `targeted-green.txt`：`tests/kb_core/test_std_version_audit.py tests/kb_core/test_writing_core.py` → **11 passed**，exit 0。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **307 passed, 14 warnings**，exit 0。
- `ruff.txt`：`ruff check src/kb_core/writing/audit.py tests/kb_core/test_std_version_audit.py` → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1346 passed + 118 passed**，compileall/ruff/no_flask/no_flask/no_cloud 全过，**exit 0**（上一项 1346+114，本项新增 4 个用例即 1346+118）。

## 行为边界

- `GB/T 22239—2019` 与素材现行版同基础号同年代：不产生高风险或“未标注年代号”提示。
- 正文只写 `GB/T 22239`：高风险缺年代 1 条，建议规范编号 `GB/T 22239—2019`，不含 `impl_date`。
- 正文写 `GB/T 22239—2008`、素材现行 `GB/T 22239—2019`：只产生 1 条旧版高风险建议，建议编号为素材的 `GB/T 22239—2019`，不再重复报“缺年代”。
- 同一句/同一段同时有正确和缺年代标准时只报缺年代那条；无新增依赖/配置/服务。
- 计划外发现：无。

## 工作区核对

改动仅 `kb-next/src/kb_core/writing/audit.py`、新增 `kb-next/tests/kb_core/test_std_version_audit.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
