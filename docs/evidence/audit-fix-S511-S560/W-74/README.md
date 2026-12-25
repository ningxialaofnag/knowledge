# W-74 / S-586：旧站其它模块默认模型改为当前 `deepseek-flash`

- 时间：2026-12-26（Asia/Shanghai）；分支 `sync-055`；基线 `e6f3ef79`（2.0.6 发布收尾）；工作区开工前干净。
- 依据：ISSUES **S-586**（低）；开工卡 [OPENING-CARD.md](OPENING-CARD.md)；用户指令「继续按当前任务和既定计划往下做……遇到需要用户决定的事，先做完自己能做且不越界的部分」。
- 上一项：W-73 / S-580（旧站预设与模型配置入口，随 **2.0.6** 发布）。本项只补「其它模块兜底默认值」，不动产品设置页、旧站预设/模板（W-73 已改）、`kb-next` 与其历史夹具。

## 改了什么（8 处代码，1 处 1 行）

| 文件 | 位置 | 改动 |
|---|---|---|
| `config_manager.py` | 32 | `DEFAULT['ai']['model']`：`deepseek-v4-flash` → `deepseek-flash` |
| `conv_graph.py` | 147 | `cm.get('ai.model', 'deepseek-v4-flash')` → 兜底 `deepseek-flash` |
| `fast_compile.py` | 78 | `llm_client.chat(..., model='deepseek-v4-flash')` → `deepseek-flash` |
| `night_worker.py` | 335、350 | 两处 `cm.get('ai.model', ...)` 兜底 → `deepseek-flash` |
| `llm_client.py` | 63 | `_openclaw_provider()` 无模型时 `model or 'deepseek-v4-flash'` → `'deepseek-flash'` |
| `insights.py` | 740 | `cm.get('ai.model', ...)` 兜底 → `deepseek-flash`（765 行历史实测注释保留旧名，不动） |
| `knot.py` | 88 | `cm.get('ai.model', ...)` 兜底 → `deepseek-flash` |

- 不改：`tools/classify/p1_probe.py:77` 说明性注释、`insights.py:765` 历史实测注释、`kb-next` 迁移夹具/历史证据（`deepseek-v4-flash` 作为历史配置值保留）、已保存的 `data/config/*`（本机 `system.json` 里的 `ai.model` 不动）、模型调用结构/`config_manager` 校验规则。
- 当前可用模型（2.0.6 生产 `/api/chat/models`）：`deepseek-flash`（默认）、`deepseek-v4-pro`。
- 新回归：`tests/test_old_station_model_defaults.py` 3 条（DEFAULT 默认值；7 个旧站模块**字符串字面量**不含旧名且含 `deepseek-flash`——用 `tokenize` 只看 STRING，注释不算；`llm_client._openclaw_provider()` 不传模型兜底为 `deepseek-flash`、显式传 `deepseek-v4-pro` 原样保留；临时 JSON + 占位 key，不联网）。

## 证据

- 先红：`./venv/bin/python tests/test_old_station_model_defaults.py -v` → **3 failed / 0 passed，rc=1**（[red-before.txt](red-before.txt)）。
- 修后：同命令 → **3 passed，rc=0**（[green.txt](green.txt)）。
- 相关旧站测试（[related-tests.txt](related-tests.txt)）：`test_old_station_model_presets` 3 OK；`test_old_station_model_defaults` 3 OK；`test_config_env_1212` ALL PASS；`test_conv_graph` 23 passed / 0 failed；`test_insights_archives` OK — 全部 rc=0。
- 全量 `UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1461 passed + 173 passed，rc=0**（[full-check.txt](full-check.txt)）。
- 敏感扫描：工作区、`--rev HEAD` 均 **阻断 0 / 提示 2，rc=0**（[secret-scan-worktree.txt](secret-scan-worktree.txt)、[secret-scan-revHEAD.txt](secret-scan-revHEAD.txt)）。
- `git diff --check` rc=0（9 文件 9 行增删：上表 8 处 + `docs/ISSUES.md` 状态一行）。

## 边界

- 未升版本、未打包、未发布、未改生产（仍 2.0.6 / 1badefe0）；未动 NAS；未改待用户决定项 S-566 B / S-573 / S-561。
- 下一步：随下一修订版发布（W-74 令 `check.sh` 计数不变，根测试不在 kb-next 计数内）。
