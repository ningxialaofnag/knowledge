# S-624：豆包导入测试的数据目录隔离（只改测试）

日期：2026-12-26。状态：**已修**。生产版本仍 2.0.30 / `91c37d76`；本项只改测试，未改产品代码、依赖、配置、服务或生产数据，未发版。

## 现象与根因

2.0.25 把豆包导入的源目录改为统一知识根下的 `config.SOURCES_DIR`；`conv_import_doubao.src_root()` 优先取 `KB_DOUBAO_DIR`，否则取 `config.SOURCES_DIR`。`tests/test_conv_sources.py` 仍只把旧的 `imp.BASE` 指到临时目录、`config.CONV_DIR` 指到临时目录，没有隔离源目录，于是扫描的是正式空的 `sources`，样例找不到，6 项断言失败。产品实际导入正常。

## 修法（只改 `tests/test_conv_sources.py`）

- 临时建 `<tmp>/sources`，同时设置 `config.SOURCES_DIR` 与该进程环境 `KB_DOUBAO_DIR` 到该临时目录；开始导入前断言 `imp.src_root() == tmp_sources`。
- `finally` 恢复 `config.CONV_DIR`、`config.SOURCES_DIR` 与原 `KB_DOUBAO_DIR`（原本没有则删除环境变量）。
- 去掉旧的 `imp.BASE` 覆盖；测试仍只用临时目录，不读写正式归档。

## 验证

- 修复前：`./venv/bin/python tests/test_conv_sources.py` → 6 项失败（`files=0`），其余断言通过。
- 修复后：`./venv/bin/python tests/test_conv_sources.py` → `ALL PASS`，rc=0（含新增“导入源目录已隔离到临时目录”断言）。
- 同批定向回归（全部 rc=0）：`test_conv_sources`、`test_conv_labels`（50/0）、`test_conv_dedupe`、`test_conv_auto`、`test_conv_sync_lock`、`test_conv_sync_simplify`（35/0）、`test_remote_sources`（15/0）、`test_workbuddy_sources`（8/0）、`test_organizer`（28/0）。完整输出见 [tests.log](tests.log)。
- `git diff --check` 通过；没有生产写入/配置变更。

## 边界

本次没有重跑全量 `kb-next/scripts/check.sh` 或界面审计（无产品改动；2.0.30 发布证据仍为 1479+180 passed、7 页快速界面 `FAIL:0`，见 `docs/evidence/release-2.0.30-20261226/`）。
