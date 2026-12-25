# W-15 / S-528 证据说明：跨年显式 ISO 日期区间与反序拒绝

范围：仅 **W-15 / S-528**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`694a6c94`（W-14 / S-516，`sync-055`），工作区干净。
- 根因：`timefocus._RANGE_ISO` 未捕获第二段显式年份，构造截止日时始终套用起始年；当截止日早于起始日时又把 `until` 改成 `since`，跨年区间被压成同一天。
- 修法：`_RANGE_ISO` 捕获第二段可选显式年份；有年份时按第二段年份构造截止日；起止日反序或任一段为非法日期时直接返回 `None`，不静默改成单日，也不落入其他模糊规则猜测日期。
- 改动：`kb-next/src/kb_core/writing/timefocus.py`；新增 `kb-next/tests/kb_core/test_timefocus.py`（4 个用例）。
- 覆盖：跨年标准横线区间、中文年月日分隔、反序显式跨年/同年、截止段省略年份且反序、同一年正常区间、非法日期。

## 先红后绿

- `test-red.txt`：修复前 4 个用例中 **3 failed, 1 passed**，exit 1；跨年截止日被改成 `2026-12-30`，反序显式区间被压成同日。
- `targeted-green.txt`：`tests/kb_core/test_timefocus.py tests/kb_core/test_writing_core.py` → **11 passed**，exit 0。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **306 passed, 14 warnings**，exit 0。
- `ruff.txt`：`ruff check src/kb_core/writing/timefocus.py tests/kb_core/test_timefocus.py` → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1345 passed + 107 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项核心为 103，本项新增 4 个用例后为 107）。

## 行为与边界

- `detect('2026-12-30 至 2027-01-02')` 返回 `since=2026-12-30, until=2027-01-02`，label 保留完整区间。
- `detect('2027-01-02 至 2026-12-30')`、同年反序、截止段省略年份的反序均返回 `None`（不限制检索日期），不会静默压成一天。
- 未改变 W-16 的时间窗严格性、补料标注和检索策略；未改其他时间表达。
- 计划外发现：无。

## 工作区核对

改动仅上述源码、测试与本证据目录；`git diff --check` 通过；按任务清单更新台账、HANDOFF 与检查清单后单条提交。
