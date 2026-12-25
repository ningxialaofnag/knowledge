# W-70 / S-584：模型配置改成大号选择式（全部内置适配器 + 只填 Key/地址）

- 时间：2026-12-26 07:17–07:27（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `628d5ceb`；版本 2.0.4（未升版本）。
- 依据：用户 2026-12-26 07:16 点名：「模型配置的这个页面要改…选择式的…市面上 99% 以上的通用模型都要支持，OpenAI、Anthropic、本地 Ollama 等…就是个选择，然后输入 API Key 和端口…太麻烦容易出错，看也看不清，入口那么小…参照 DS 的模型配置」。ISSUES **S-584**。开工卡 [OPENING-CARD.md](OPENING-CARD.md)。
- 本轮只改产品设置「模型」面板与产品设置 API（旧壳只同步了一行标题文案）；不改 LangBot/provider 协议、模型桥、旧站投影、写作文本框、数据/生产/版本。未发布不推送。

## 1. 改了什么

| 文件 | 改动 |
|---|---|
| `kb-next/src/langbot/pkg/product/models.py` | `ProductModelService.provider_catalog()`：从 LangBot 自带 `model_mgr.get_available_requesters_info('llm')` 取**全部 40 个**内置 LLM 适配器；只回 `{name,label,base_url,description,local,popular,order}`；排除需要网页登录的 `openai-codex`；常用 12 家排前（DeepSeek/OpenAI/Anthropic/Gemini/百炼/Kimi 国内站/智谱/豆包/硅基流动/OpenRouter/Ollama/LM Studio），其余按中文名排后；`local` 依据默认地址（127.0.0.1/localhost/0.0.0.0/[::1]）或本地适配器名。 |
| `.../settings/models_api.py` | 新增 `GET /api/product/settings/models/provider-catalog` → `{ok:true, providers:[...]}`；失败 503 `model_catalog_failed`（日志留痕，不泄漏内部细节）。 |
| `kb-next/src/langbot/templates_user/main.html` | 重排 `agent_model` 面板为大号单列：**选择模型服务**（大号服务商下拉 + 大号 API Key + 大号「接口地址 / 端口」+「保存并读取可用模型」）→ **已添加的服务商** → **选择模型**（大号勾选行 +「添加所选模型」）→ **我的模型**（默认模型大号下拉 + 模型行 + 折叠的手工添加）；显示名称/接口类型收进「高级设置」；删除页面上的「旧 worker 投影」卡片（后端投影不变）；加作用域 CSS：输入框 50px 高 / 16px 字、按钮 44px 高、模型勾选行 20px 复选框。 |
| `.../static_user/ui-v2/settings-agent.js` | 删除 5 家硬编码 `MODEL_PRESETS`；新增 `FALLBACK_CATALOG`（接口失败兜底）与 `renderProviderPresets()`（常用 / 更多（全部内置适配器）/ 自定义 分组）；`agentApplyPreset` 自动带出名称/接口类型/默认地址并提示本地免 Key；Ollama 默认 `http://127.0.0.1:11434`、Anthropic 默认 `https://api.anthropic.com`；保存后留在刚保存的服务商上（表单/摘要/模型列表一致），自动扫描并显示读取结果数；移除 `renderProjection`。 |
| `kb-next/tests/product/test_model_scan_import.py` | 新增 2 条目录端点回归（字段/排序/本地标记/排除 codex/无 manager 返回空）；更新界面结构回归（新控件、目录 API、Anthropic/Ollama 兜底、旧投影不存在、大号输入样式）。 |
| `templates/main.html`（旧壳） | 仅一行标题说明：`智能写作使用的模型 · Provider · 默认模型 · 旧 worker 投影` → `选服务商、填 API Key 或地址，勾选要用的模型并设默认`。 |

## 2. 证据（全部在本目录）

- [full-check.txt](full-check.txt)：修复前基线 `check.sh` 1458+173；改后 `kb-next/scripts/check.sh` → **1460 passed + 173 passed，EXIT=0**（+2 目录测试）。
- 定向：`test_model_scan_import.py + test_step17_settings.py + test_step16_user_shell.py` → **27 passed**；`ruff check` 改动三文件 → `All checks passed!`；`node --check settings-agent.js` OK；`git diff --check` OK。
- 隔离实例（空数据根，gateway 18865 / api 18866 / legacy 18870 / 产品 18871；假 OpenAI 兼容服务 19879）实跑：
  - `GET .../provider-catalog` → **40 个**适配器；含 `anthropic-messages`、`ollama-chat`、`lmstudio-chat-completions`、`openai-chat-completions`、`deepseek-chat-completions`，不含 `openai-codex`。
  - 浏览器（Chromium 1208，1440×900，Playwright）见 [ui-flow.txt](ui-flow.txt)：下拉 41 个 option = 常用 12 + 更多 28 + 自定义 1；`#agentProvPreset`/`#agentProvKey`/`#agentProvBase` 实测 **高 50px、字 16px、宽 1134px**；选 **Anthropic** → 地址 `https://api.anthropic.com`、接口类型 `anthropic-messages`、名称 `Anthropic`；选 **Ollama** → 地址 `http://127.0.0.1:11434`、Key 占位「本地模型不需要 Key，可留空」；自定义填 Stub 地址/测试 Key → 保存 → 自动读取 2 个模型（都勾选）→「添加所选模型」→ 两个模型入列、`stub-chat-a` 自动默认、扫描行置灰「已添加」、摘要「已配置 Stub 模型服务 · 2 个模型 · 默认 stub-chat-a」；**控制台 0 错误**。截图 [ui-flow-1-scan.png](ui-flow-1-scan.png)、[ui-flow-2-imported.png](ui-flow-2-imported.png)；脚本 [ui-flow-script.py](ui-flow-script.py)、[stub_models.py](stub_models.py)。
  - UI 审计（`kb-next/tools/ui/audit.py --quick --pages settings-agent_model`）：390×844 / 1024×768 / 1440×900 全 PASS，**`== FAIL: 0 ==`**，rc=0（[ui-audit-agent-model-final.txt](ui-audit-agent-model-final.txt)；中间一次同结果 [ui-audit-agent-model.txt](ui-audit-agent-model.txt)）。
  - 收尾：隔离实例 `mac/kbctl stop`，18865/18866/18870/18871 监听 0；假服务结束 19879 监听 0；临时根已删（`test -e` = no）。**生产 8765–8771 从未启停/访问写接口**，生产仍 2.0.4 / cbcd177f。
- 范围说明：本轮为工作区改动；**2.0.5 已发布并升级本机生产**（发布记录 `docs/evidence/release-2.0.5-20261226/README.md`），生产 2.0.5 实测界面即新布局。S-584 状态：已修（2.0.5 已发布并升级）。

## 3. 残留/说明

- 40 个适配器中包含少数国内/聚合/自建网关（302.AI、PPIO、New API、LiteLLM 等）同样在「更多服务商」里可选；每个适配器的默认地址来自 LangBot 自带 YAML，选择后仍可改「接口地址 / 端口」。本地服务（Ollama、LM Studio、Rapid-MLX）不要求 Key；云端未填 Key 保存后扫描会给出明确失败信息，可再补 Key。
- 「手动添加模型」折叠保留，供扫描不支持或服务商 `/models` 不可用时使用；模型列表仍可测试 / 设为默认 / 删除 / 调思考档位。
- 旧 worker 投影仍由后端单向生成（`ProductModelSync` 未动），只是不再把这行技术信息放到模型设置页；别的设置页未动。
- 未动 W-71 / S-585（写作输入框右侧模型设置入口），紧接着做。
