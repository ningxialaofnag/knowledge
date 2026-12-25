# W-16 / S-523 证据说明：时间窗默认严格、补料显著标注、清单真话、结构化日期优先

范围：仅 **W-16 / S-523**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`03824baa`（W-15 / S-528，`sync-055`），工作区干净。
- 根因：`_apply_time_window` 在区间内不足时自动用区间外材料补足，对话无命中时直接 `nearest` 取区间外材料；`_materials_block` 和产品 `_brief` 不展示 `out_of_window`；`pack._materials_md` 对 conv 固定写“未使用区间外素材”；`_date_of` 先读路径/标题，忽略结构化 `date`/`impl_date`。

## 修法

- `router._date_of`：依次优先结构化 `date`、`impl_date`（完整日期或年月），再回退来源路径、标题中的日期。
- `router._apply_time_window`：默认 `min_keep=0`，严格只保留有日期且落在区间内的素材；用户提交的待审原文保留但不计入区间命中；无日期素材默认不用并记 `undated_dropped`。只有显式 `min_keep` 才用区间外最近日期补足，逐条打 `out_of_window=True`；记录 `in_window`/`submitted`/`topped_up`/`dropped`/`outside_total`/`undated_dropped`/`fallback`。
- `router.route`：`time_window + 对话来源` 分支默认不再调用 `nearest()`；区间内无命中则返回空素材（可带用户提交原文）、`no_match=True`、`fallback=False`。仅 `time_window.min_keep>0` 显式要求时才允许区间外补料，并保留标记与 `fallback=True`。
- `draft._materials_block`：区间外补料标题加 `【区间外补料｜不得当作所选时间窗内的事实】`，让起草/审校模型实际看到。
- `langbot.pkg.product.writing._brief`：写手主提示中的区间外材料同样带 `【区间外补料｜不得当作所选时间窗内的事实】`，随 A1–A8 共用 brief 生效。
- `pack._materials_md`：删除 conv 固定“未使用区间外素材”的反事实声明；分别如实呈现“区间内取样”“区间外补料 N 条（已在模型提示和本清单标注，不得当作时间窗内事实）”“区间内未取到可用素材”；通用路径区分区间内命中、用户提交、区间外补足、剔除区间外、无日期未使用；每条区间外材料标题显著标注。

## 先红后绿

- `test-red.txt`：在隔离的旧 HEAD 工作树（未污染主线工作区）运行两个新测试文件 → **8 failed**，exit 1；分别暴露结构化日期被路径日期覆盖、默认补区间外、补料进入提示无标记、清单反事实声明、conv 无命中默认回退等。
- `targeted-green.txt`：`tests/kb_core/test_time_window.py tests/product/test_writing_time_window_prompt.py` → **8 passed**，exit 0。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **307 passed, 14 warnings**，exit 0。
- `ruff.txt`：变更的 4 个 Python 源文件 + 2 个新测试文件 → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1346 passed + 114 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1345+107，本项新增 8 个用例即 1346+114）。

## 行为边界

- 默认时间窗只使用“有日期且在 since..until 内”的检索素材；用户提交待审原文保留。无日期材料不猜测、不默认放行。
- 补料不是默认能力：仅显式 `min_keep>0` 才补，补入材料在核心提示、产品写手 brief、素材清单均显著标注；常规路径不再出现“未使用区间外素材”的固定声明。
- 对话定向取料在区间内无记录时不再偷偷回退最近日期；无命中，提示模型/产品按无素材处理。`support_text` 在无命中/补料分支仍按区间内全文传出。
- 未改 W-15 日期解析、外部标准年代审核（W-17）、质量门禁阈值、检索后端与依赖/配置。
- 计划外发现：无。

## 工作区核对

改动仅 4 个源文件、2 个新测试文件与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
