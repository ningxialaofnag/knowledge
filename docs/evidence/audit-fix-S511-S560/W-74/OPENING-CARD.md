# W-74 开工卡 / S-586：旧站其它模块默认模型仍是已不可用的旧名

- 时间：2026-12-26（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `e6f3ef79`（2.0.6 发布收尾后）；版本 2.0.6；工作区干净。
- 依据：ISSUES **S-586**（低，W-73 时登记）；用户指令「继续按当前任务和既定计划往下做，不要停、不要等用户确认……遇到需要用户决定的事，先做完自己能做且不越界的部分，把待决点写清楚留待用户回复」。
- 只改：`config_manager.py`（`DEFAULT['ai']['model']`）、`llm_client.py`（`_openclaw_provider()` 无模型时兜底）、`conv_graph.py`、`fast_compile.py`、`night_worker.py`（2 处）、`insights.py`、`knot.py` 的默认模型字符串；新增 `tests/test_old_station_model_defaults.py`。
- 不改：`kb-next` 与其历史夹具/迁移逻辑、历史证据、W-73 已改的 `model_manager.py` 与旧壳模板、已保存的数据配置（`data/config/*`）、`tools/classify/p1_probe.py` 说明性注释、`insights.py` 历史实测注释；不升版本、不打包、不发布、不动生产与 NAS。

## 现状（只读复核，W-73 证据 `remaining-old-model-refs.txt` 仍成立）

| 文件 | 位置 | 旧默认 |
|---|---|---|
| `config_manager.py` | 32 | `'model': 'deepseek-v4-flash'`（DEFAULT `ai.model`） |
| `conv_graph.py` | 147 | `cm.get('ai.model', 'deepseek-v4-flash')` |
| `fast_compile.py` | 78 | `model='deepseek-v4-flash'` |
| `night_worker.py` | 335、350 | `cm.get('ai.model', 'deepseek-v4-flash')` |
| `llm_client.py` | 63 | `'model': model or 'deepseek-v4-flash'` |
| `insights.py` | 740 | `cm.get('ai.model', 'deepseek-v4-flash')` |
| `knot.py` | 88 | `cm.get('ai.model', 'deepseek-v4-flash')` |

当前 DeepSeek API 可用模型（本机 2.0.6 生产 `/api/chat/models`）= `deepseek-flash`（默认）/ `deepseek-v4-pro`。

## 最小修法

把上表 8 处代码里的默认字符串 `'deepseek-v4-flash'` 改为 `'deepseek-flash'`（不改调用结构、不改 `config_manager` 校验/SPEC）。说明性注释（`tools/classify/p1_probe.py:77`、`insights.py:765` 历史实测）保持原样。

## 验收

- 先红：新增回归（`DEFAULT['ai']['model']` 为当前默认；7 个旧站模块的字符串字面量不再含旧名且含 `deepseek-flash`；`llm_client._openclaw_provider()` 无模型时兜底为 `deepseek-flash`、显式传模型仍原样保留）在旧代码下失败。
- 修后：新增回归全过；根相关测试（`tests/test_old_station_model_presets.py`、`tests/test_config_env_1212.py`、`tests/test_conv_graph.py`、`tests/test_insights_archives.py`）不回归；`kb-next/scripts/check.sh` 全量通过；`git diff --check`；`secret_scan` 工作区/`--rev HEAD` 干净。
