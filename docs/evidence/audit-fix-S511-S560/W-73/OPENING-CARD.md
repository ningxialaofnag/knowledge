# W-73 开工卡 / S-580：旧站 DeepSeek 预设与默认模型仍是过期清单

- 时间：2026-12-26（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `a5c06a27`（W-72 后）；版本 2.0.5；工作区干净。
- 依据：ISSUES **S-580**（低，W-66 时登记）；用户指令「继续按当前任务和既定计划往下做，不要停、不要等用户确认」。
- 只改：`model_manager.py`（`PRESETS['deepseek']['models']`、`test_provider()` 的 deepseek 兜底默认模型）、`templates/main.html`（旧壳模型默认值 / 旧模型下拉兼容表 / 模型列表占位符）、新增 `tests/test_old_station_model_presets.py`。
- 不改：产品设置页（W-66/W-70 已改的新模型页）、`/api/models*` 接口语义、`kb-next` 迁移逻辑与其夹具（`deepseek-v4-flash` 作为历史配置值保留）、数据/版本/生产。

## 现状

- `model_manager.PRESETS['deepseek']['models'] = ['deepseek-v4-flash', 'deepseek-chat', 'deepseek-reasoner']`，与当前 DeepSeek API 实际返回（用户本机已配置并可用的 `deepseek-flash` / `deepseek-v4-pro`）不一致。
- `templates/main.html` 有多处旧默认 `'deepseek-v4-flash'`、旧 `legacy={deepseek:[...]}` 清单、表单占位符旧模型名。
- 影响旧站（8770/旧壳）的模型配置与模型下拉：会带出已经不可用的旧模型名。产品设置页（新模型配置）不受影响。

## 最小修法

1. `PRESETS['deepseek']['models']` → `['deepseek-flash', 'deepseek-v4-pro']`。
2. `test_provider()` 里 typ=='deepseek' 且无可用模型时的兜底 `model` → `'deepseek-flash'`。
3. `templates/main.html`：默认值 `'deepseek-v4-flash'` → `'deepseek-flash'`；旧兼容表 `legacy.deepseek` 改为 `['deepseek-flash','deepseek-v4-pro']`（当前选择仍由 `if(cur&&!models.includes(cur))models.unshift(cur)` 保留）；模型列表占位符改为 `deepseek-flash, deepseek-v4-pro`。

## 验收

- 先红：新增 3 条回归（预设清单=当前模型；模板无旧模型名；无模型时 `test_provider` deepseek 兜底=deepseek-flash，用打桩 `_http` 不联网）在旧代码下失败。
- 修后：新增回归全过；根相关测试（`tests/test_archive_update.py`、`test_self_update.py`、`test_update_engine.py`）不回归；`kb-next/scripts/check.sh` 全量通过；`git diff --check`；`secret_scan` 工作区/`--rev HEAD` 干净。
