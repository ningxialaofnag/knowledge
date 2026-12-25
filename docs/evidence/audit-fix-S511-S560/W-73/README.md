# W-73 / S-580：旧站 DeepSeek 预设与默认模型从过期清单改为当前可用模型

- 时间：2026-12-26 07:47–07:52（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `a5c06a27`（W-72 后）；版本 2.0.5（未升版本）。
- 依据：ISSUES **S-580**（低，W-66 时登记）；开工卡 [OPENING-CARD.md](OPENING-CARD.md)。
- 只改：`model_manager.py`、`templates/main.html`、新增 `tests/test_old_station_model_presets.py`；另登记 **S-586**（旧站其它模块默认模型仍写旧名，只登记不修）与台账文案。
- 不改：产品设置页（W-66/W-70 已改）、`/api/models*` 接口语义、`kb-next` 迁移逻辑与历史夹具（`deepseek-v4-flash` 作为历史迁移输入值保留）、数据/版本/生产。

## 1. 根因与修法

- 根因：`model_manager.PRESETS['deepseek']['models']` 仍列 `deepseek-v4-flash / deepseek-chat / deepseek-reasoner`（与当前 DeepSeek API 实际返回的 `deepseek-flash / deepseek-v4-pro` 不一致）；`templates/main.html` 多处默认值/旧兼容表/占位符还是旧名；`test_provider()` 的 deepseek 兜底默认模型也是旧名。
- 修法（最小）：
  - `PRESETS['deepseek']['models']` → `['deepseek-flash', 'deepseek-v4-pro']`；
  - `test_provider()` 无模型时 deepseek 兜底 `model` → `deepseek-flash`；`_seed_deepseek()` 初始模型与 `active_provider()` 的默认 `ai.model` 同步改为当前名（同为 `model_manager.py` 的旧站默认值）；
  - `templates/main.html` 7 处 `deepseek-v4-flash` → `deepseek-flash`；`legacy={deepseek:[…]}` 旧兼容表 → `['deepseek-flash','deepseek-v4-pro']`（原选择仍由下一行 `if(cur&&!models.includes(cur))models.unshift(cur)` 保留）；模型列表占位符 → `deepseek-flash, deepseek-v4-pro`。

## 2. 证据（本目录）

- [red-before.txt](red-before.txt)：旧代码下新增 `tests/test_old_station_model_presets.py` → **FAILED (failures=3)**（预设仍是旧清单；模板仍含旧名；`test_provider` 兜底 model 仍为 `deepseek-v4-flash`）。
- [targeted-tests.txt](targeted-tests.txt)：修后同上测试 → **3 passed, EXIT=0**（`test_provider` 用打桩 `_http`，不联网、不写配置）。
- [related-tests.txt](related-tests.txt)：`tests/test_archive_update.py` **10 passed**、`test_self_update.py` **3 passed**、`test_update_engine.py` **10 passed**。
- [full-check.txt](full-check.txt)：`kb-next/scripts/check.sh` → **1461 passed + 173 passed, EXIT=0**。
- [secret-scan-worktree.txt](secret-scan-worktree.txt) / [secret-scan-revHEAD.txt](secret-scan-revHEAD.txt)：工作区与 `--rev HEAD` 均 `[secret] ✓ 干净`，rc=0；`git diff --check` rc=0。
- [remaining-old-model-refs.txt](remaining-old-model-refs.txt)：旧站其它模块（`config_manager.py` / `llm_client.py` / `conv_graph.py` / `fast_compile.py` / `night_worker.py` / `insights.py` / `knot.py`）仍有 `deepseek-v4-flash` 兜底默认，**只在 ISSUES 登记 S-586（低，未修）**，不在本条顺手修。

## 3. 边界

- 本轮只在主仓改代码/测试/文档并提交；**未升版本、未打包、未发布、未改生产**（当前发布仍 2.0.5）。
- 旧站未配置模型时的历史兜底值只覆盖了 `model_manager.py`（预设/种子/默认回退）与旧壳模板；其它模块的兜底见 S-586，未动。
