# W-66 / S-579：模型服务配置改为「选服务商 + 填 Key + 勾模型」

- 时间：2026-12-26 06:27–06:40（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `8982ad60`；版本 2.0.1（未升版本）。
- 依据：用户 06:14–06:26 在产品设置里卡在模型配置（「太麻烦了，那个就输入个 api key 就完了嘛，对吧？剩下的就是选嘛。它为什么要填那么多东西」），随后指示「继续按当前任务和既定计划往下做，不要停、不要等用户确认」；ISSUES **S-579**（低，界面未修/配置已绕过）。开工卡见 [OPENING-CARD.md](OPENING-CARD.md)。
- 本条只改产品设置界面与产品设置 API；**不改** LangBot provider/requester 契约、模型桥、旧站投影、任何生产配置/数据/服务/端口/版本；未推送、未打包、未发布、未动 NAS。本机生产 2.0.1 在 8765–8771 运行，本轮从未访问/启停它。

## 1. 现象与根因（与 S-579 一致）

- 设置页「添加 / 编辑 Provider」要求手填名称、Requester（内部标识如 `deepseek-chat-completions`）、Base URL、API Key 四项；保存后模型列表仍为空，还要在「添加模型」里再手填 API 的模型 ID（`deepseek-flash` 等）并设置默认模型。
- 用户按直觉只填 API Key 保存后，`GET /api/product/settings/models/llm` 仍为 `[]`、默认模型为空 → 写作抛「默认写作流程尚未配置模型」。
- LangBot 自带能力其实齐备：`requesters/litellmchat.py::scan_models()`（`GET {base_url}/models`）与 `api/http/service/provider.py::scan_provider_models()`（过滤 LLM、标注 `already_added`）；产品层没有把它接到设置页。

## 2. 改了什么（4 个源文件 + 1 个新测试）

| 文件 | 改动 |
|---|---|
| `kb-next/src/langbot/pkg/product/models.py` | `ProductModelService` 新增 `scan_provider_models(provider_uuid)`：调用 LangBot 自带扫描，只回白名单字段 `name/abilities/context_length/already_added/display_name`（不回 `debug`/密钥/上游原文）。新增 `import_provider_models(provider_uuid, names)`：重新扫描一次，只创建「扫描返回 + 尚未添加 + 本次勾选」的 LLM 模型（带 abilities/context_length/`reasoning_config=provider_default`）；无默认模型时把第一个新建的设为默认，已有默认不覆盖；未知/已添加名称跳过，空名单/全部不可添加报错。 |
| `kb-next/src/langbot/pkg/product/settings/models_api.py` | 新增两个产品路由：`GET /api/product/settings/models/providers/<uuid>/scan-models`（返回 `{ok, models}`；缺 provider 404 `model_not_found`；扫描失败 400 `model_scan_failed`，中文提示检查 API Key/接口地址/网络，不泄漏上游细节；未知异常 502）与 `POST /api/product/settings/models/providers/<uuid>/import-models`（`{names:[...]}` → `{ok, created, skipped, default_model_uuid, set_default}`；非法入参 400，缺 provider 404）。审计只记动作 + 字段名 `names`。 |
| `kb-next/src/langbot/templates_user/main.html` | Provider 表单改为：顶部「服务商」下拉（DeepSeek 默认 / OpenAI / 阿里云百炼 / Kimi / 自定义 OpenAI 兼容）→「API Key」→ 折叠的「高级设置（名称、接口类型、接口地址）」。新增「可用模型」卡片（自动列出、勾选、「添加所选模型」）。原「添加模型」手工入口保留。 |
| `kb-next/src/langbot/static_user/ui-v2/settings-agent.js` | 新增 `MODEL_PRESETS`、`agentApplyPreset()`（选服务商自动带出名称/Requester/Base URL；初载与「清空」默认 DeepSeek；自定义展开高级设置并改用 OpenAI 兼容默认值）、`agentScanModels()`、`renderAgentScan()`、`agentImportScanned()`。保存 Provider 后自动扫描并列出模型（已添加的置灰）；添加后自动重载模型列表、重新扫描；原来没有默认模型时第一个自动成为默认。编辑 Provider 时按 requester+base_url 反认预设并打开表单。 |
| `kb-next/tests/product/test_model_scan_import.py`（新） | 7 条回归：扫描白名单字段/不泄漏 debug 与密钥；缺 provider 404；扫描失败中文 400；导入只建勾选的新模型且首建自动默认；已有默认不被覆盖且空名单/已添加/未知 400；导入缺 provider 404；界面模板/脚本含预设与扫描/导入调用。 |

正常路径现在只剩三步：**选服务商 → 粘贴 API Key → 保存**（模型自动列出，勾选后一键添加；默认模型自动带出，也可再改）。自定义/扫描不支持的 provider 仍可在「高级设置」「添加模型」手工填写；扫描失败不阻断 Provider 保存，并在页面提示原因。

## 3. 先红后绿与证据

- [red-before.txt](red-before.txt)：基线 HEAD `8982ad60` 加新测试 → **7 failed**，rc=1（路由不存在 / UI 缺控件）。
- [green-targeted.txt](green-targeted.txt)：修后定向 → **7 passed**，rc=0。
- [targeted-related.txt](targeted-related.txt)：新测试 + `test_step17_settings.py` + `test_step16_user_shell.py` → **25 passed**，rc=0。
- [full-check.txt](full-check.txt)：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1458 passed + 173 passed，EXIT=0**（W-65 时 1451 + 173，本步 +7）。
- `ruff check src/langbot/pkg/product/models.py src/langbot/pkg/product/settings/models_api.py tests/product/test_model_scan_import.py` → `All checks passed!`；`node --check src/langbot/static_user/ui-v2/settings-agent.js` → OK；`git diff --check` → rc=0。
- [secret-scan-worktree.txt](secret-scan-worktree.txt)：`./scripts/secret_scan.sh` → **阻断项=0 提示项=2，rc=0**（提交后补 `--rev HEAD`）。

### 3.1 隔离实例实跑（非生产）

- 在 `/private/tmp/kb-s579-20261226` 空数据根上 `mac/kbctl start` 起隔离实例：gateway 18865 / api 18866 / legacy 18870 / kb-next 产品 18871（`/api/about` 提交 `8982ad60`）；另起本地假 OpenAI 兼容服务 `127.0.0.1:19878`（`GET /v1/models` 返回 `stub-chat-a`、`stub-chat-b`，只接受测试 Key）。脚本留档：[stub_models.py](stub_models.py)、[ui-flow-script.py](ui-flow-script.py)。
- 浏览器（Playwright / Chromium 1208、1440×900）实跑结果见 [ui-flow.txt](ui-flow.txt)：
  - 初载：`preset=deepseek`、`name=DeepSeek`、`requester=deepseek-chat-completions`、`base=https://api.deepseek.com`、高级设置折叠、状态「已选择 DeepSeek，填 API Key 后保存即可」。
  - 切自定义：自动清掉预设的名称/地址，`requester=openai-chat-completions`，高级设置展开。
  - 填名称/地址/测试 Key 保存 → 自动扫描出 2 个模型（都勾选、可操作）→ 点「添加所选模型」→ 模型列表出现两个模型、`stub-chat-a` 标「默认」且默认下拉为它、扫描区两行置灰「已添加」、状态「已添加 2 个模型，并设为默认」、**控制台 0 错误**。截图见 [ui-flow-1-scan.png](ui-flow-1-scan.png)、[ui-flow-2-imported.png](ui-flow-2-imported.png)。
- UI 审计（`kb-next/tools/ui/audit.py`）：
  - 最终代码单页三档：[ui-audit-agent-model-final.txt](ui-audit-agent-model-final.txt) → 390×844 / 1024×768 / 1440×900 全 PASS，**`== FAIL: 0 ==`，rc=0**。
  - 全页面 quick：首次 [ui-audit-quick.txt](ui-audit-quick.txt) 为 `FAIL: 2`（仅 `settings-agent_flow` 在 390/1024 两档 `Page.goto ... networkidle` 45 秒超时，与本条改动页面无关、服务端日志无 500）；单页重跑 [ui-audit-flow-retry.txt](ui-audit-flow-retry.txt) 两档 PASS、`FAIL: 0`；完整 quick 重跑 [ui-audit-quick-rerun.txt](ui-audit-quick-rerun.txt) → **58 页面全 PASS，`== FAIL: 0 ==`，rc=0**（重跑时在最终文案微调前，随后又复跑 agent_model 单页 3 档 PASS）。判定为 Playwright `networkidle` 偶发超时，非产品缺陷；留档如上。
- 收尾：`mac/kbctl stop` 停隔离实例，18865/18866/18870/18871 监听 0；假服务进程结束、19878 监听 0；临时根（含只读技能夹具）已 `chmod -R u+w` 后删除，剩余 0。**生产 8765–8771 从未启动/停止/重启**（本轮未触碰）。

## 4. 边界与遗留

- 未改任何生产配置/数据；本机 2.0.1 已通过产品 API 配好的 DeepSeek（provider `8718a750…`、模型 `deepseek-flash`/`deepseek-v4-pro`、默认 `deepseek-flash`）保持原样。
- 未升版本、未打包、未推送任何镜像、未发布；修复只在本地工作区并随本条提交进入 `sync-055`。要把界面改动送到已安装的 2.0.1，需要按发布流程出下一个修订版（是否/何时发布仍按既定规则）。
- 预设只列了 DeepSeek / OpenAI / 阿里云百炼 / Kimi 四家常见服务商 + 自定义；其它厂商走自定义。扫描依赖服务商 `GET /models` 的 OpenAI 兼容实现，不支持的会显示失败并保留手工添加。
- 模型导入不调用模型测试、不改其它 provider/角色/对话助手配置；默认模型只在原先为空时自动设，已有默认值不动。
