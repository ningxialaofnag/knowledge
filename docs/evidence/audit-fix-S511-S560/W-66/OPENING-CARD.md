# W-66 开工卡 / S-579：模型服务配置改成「选服务商 + 填 Key + 勾模型」

- 时间：2026-12-26 06:27（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `8982ad60`；版本 2.0.1；工作区干净。
- 依据：用户 06:14–06:26 在产品设置里卡在模型配置（「太麻烦了，那个就输入个 API key 就完了嘛，对吧？剩下的就是选嘛。它为什么要填那么多东西」）；用户随后指示「继续按当前任务和既定计划往下做，不要停、不要等用户确认」。ISSUES **S-579**（低，界面未修/配置已绕过）登记了同一问题；W-65 已闭环，本项续排为 W-66。
- 本轮只修 S-579 的产品设置界面与产品设置 API：不改 LangBot provider/requester 契约、不改模型桥、不改旧站投影、不改任何模型数据（本机生产已配好的 DeepSeek 配置不动）。

## 现象（基线核实）

- `kb-next/src/langbot/templates_user/main.html` 的「添加 / 编辑 Provider」要求手填 4 项：名称、Requester（需知道内部标识如 `deepseek-chat-completions`）、Base URL、API Key；保存后模型列表仍为空。
- 「添加模型」还要求再选 Provider、手填「模型名称」（必须是 API 的模型 ID，如 `deepseek-flash`），并勾能力/思考档位；名称/档案带不出。
- 结果：用户按直觉「只填 API Key」保存后，`GET /api/product/settings/models/llm` 仍为 `[]`、无默认模型，写作报「默认写作流程尚未配置模型」。06:26 已用产品 API 绕过配置，界面与预设未改（S-579）。
- LangBot 自带 provider 模型发现能力已经在：`kb-next/src/langbot/pkg/provider/modelmgr/requesters/litellmchat.py::scan_models`（GET `{base_url}/models`，带 `api_key`）；`kb-next/src/langbot/pkg/api/http/service/provider.py::scan_provider_models` 已按 provider 过滤并标注 `already_added`；产品层没有把它接到设置页。

## 最小修法（待实施）

1. **产品层扫描/导入**（`kb-next/src/langbot/pkg/product/models.py`、`.../settings/models_api.py`）：
   - `ProductModelService.scan_provider_models(provider_uuid)`：用 `provider_service.scan_provider_models(context, uuid, 'llm')`，只回 `name/abilities/context_length/already_added/display_name`，不回 `debug`、密钥。
   - `ProductModelService.import_provider_models(provider_uuid, names)`：重新扫描一次，只创建「本次扫描返回、尚未添加、用户勾选」的模型（provider_uuid + name + abilities + context_length + `reasoning_config=provider_default`）；若当前无默认模型，把第一个新建的设为默认；返回 `created/skipped/default_model_uuid/set_default`。未知/已添加的名称跳过，全部不可添加则明确报错。
   - 新路由：`GET /api/product/settings/models/providers/<uuid>/scan-models`、`POST /api/product/settings/models/providers/<uuid>/import-models`；缺 provider 404，扫描失败 400（提示检查 API Key/接口地址/网络，不泄漏上游细节）。
2. **设置页**（`main.html`、`static_user/ui-v2/settings-agent.js`）：
   - Provider 表单顶部加「服务商」下拉（DeepSeek / OpenAI / 阿里云百炼 / Kimi / 自定义）；选常见服务商自动填名称、Requester、Base URL，名称/类型/地址收进「高级设置」折叠；默认选 DeepSeek。正常路径只剩：选服务商 → 填 API Key → 保存。编辑时按 requester+base_url 反认预设，认不出按自定义并展开高级设置。
   - 保存 Provider 后自动调用 scan 接口，列出可用模型（已添加的置灰），勾选后一键「添加所选模型」；添加后自动回到模型列表，若原先没有默认模型则第一个自动成为默认。加载时模型为空也可点「重新读取可用模型」。
   - 保留原「添加模型」手工入口（自定义/扫描不支持的 provider 兜底）。

## 回归计划（先红后绿）

- 新增 `kb-next/tests/product/test_model_scan_import.py`：扫描只回白名单字段、不带 debug/密钥；缺 provider 404；扫描失败 400 且提示中文；导入只创建勾选的新模型（abilities/context_length/reasoning_config 正确）、跳过已添加/未知；无默认时自动设默认且保留既有默认；空名单/全部不可添加 400；界面脚本含预设与两个新接口调用、模板含新控件。
- 定向 pytest → `node --check settings-agent.js` → 全量 `kb-next/scripts/check.sh` → `./scripts/secret_scan.sh`；全量通过后按流程一条一提交（`kbc.sh`），更新 ISSUES S-579 与 HANDOFF。
- 不启动/重启生产服务、不改生产数据/配置/版本、不推送/打包/访问 NAS。可选的隔离实测（空库实例 + 假 OpenAI 兼容服务）另记；不接触生产 8765–8771。
