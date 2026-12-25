# W-70 开工卡 / S-584：模型配置改成大号选择式（全部内置适配器 + 只填 Key/地址）

- 时间：2026-12-26 07:17（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `628d5ceb`；版本 2.0.4；工作区干净。
- 依据：用户 2026-12-26 07:16 点名：「模型配置的这个页面要改…选择式的…市面上 99% 以上的通用模型都要支持，OpenAI、Anthropic、本地 Ollama 等…就是个选择，然后输入 API Key 和端口…太麻烦容易出错，看也看不清，入口那么小…参照 DS 的模型配置」。ISSUES **S-584**。第 2 条（写作输入框右侧模型设置点不动）另开 W-71 / S-585。
- 本轮只改产品设置页的「模型」面板与其产品设置 API：
  - 后端：`kb-next/src/langbot/pkg/product/models.py`（新增只读 `provider_catalog()`）、`.../settings/models_api.py`（新增 `GET /api/product/settings/models/provider-catalog`）。
  - 前端：`kb-next/src/langbot/templates_user/main.html`（重排 `agent_model` 面板结构 + 作用域 CSS）、`kb-next/src/langbot/static_user/ui-v2/settings-agent.js`（目录下拉、大号表单、扫描/导入/默认模型流程）。
  - 测试：`kb-next/tests/product/test_model_scan_import.py`（目录端点/映射/界面结构回归）。
- 不改：LangBot provider/requester 实现与协议、模型桥、旧站投影、写作文本框、数据/生产配置/服务/版本；不发布不推送（发布另按流程）。

## 现状（07:16 生产实拍）

- 模型设置页是旧壳「系统设置 → 模型」里的产品 iframe（`/agent-settings?embed=1&only=agent#agent_model`，宽度约 912）。当前显示：Provider 列表 + 折叠的「添加/编辑 Provider」（只有 5 个硬编码预设，Anthropic/Ollama 要手填 Requester）+ 可用模型 + 模型列表 + 旧 worker 投影 + 手工添加模型，全是 11–12px 小字、小按钮，主路径「连服务商 → 取模型 → 选默认」要翻 3 张卡和 2 个折叠。
- LangBot 自带 `ap.model_mgr.get_available_requesters_info('llm')` 能列出全部内置 LLM 适配器（约 35 个：OpenAI、Anthropic、Gemini、DeepSeek、阿里云百炼、Kimi、智谱、豆包、硅基流动、OpenRouter、Groq、Mistral、xAI、Ollama、LM Studio、Rapid-MLX、New API 等），每个带中文 label 和默认 `base_url`。产品层未暴露该目录，前端只硬编码 5 个。

## 设计（本轮实施）

1. 后端 `ProductModelService.provider_catalog()`：从 `model_mgr.get_available_requesters_info('llm')` 取全部条目；只回 `{name, label, base_url, description, local, popular, order}`；排除需要登录的 `openai-codex`；常用（DeepSeek/OpenAI/Anthropic/Gemini/百炼/Kimi/智谱/豆包/硅基流动/OpenRouter/Ollama/LM Studio）排前，其余按 label 排后。`GET /api/product/settings/models/provider-catalog` 返回 `{ok, providers}`；读取失败时 503 并给出可降级信息（前端保留兜底目录）。
2. 前端重排成清晰的大号单列：
   - **选择模型服务**：大号 `<select>`（按「常用服务商 / 其他服务商」分组，含全部内置适配器 + 「自定义（OpenAI 兼容）」）；选完自动带出显示名、接口类型、默认地址；「API Key」大输入框（本地模型可留空）；「接口地址 / 端口」大输入框（默认展开，本地改成 `http://127.0.0.1:11434` 之类）；「显示名称 / 接口类型」收进「高级设置」；保存按钮叫「保存并读取可用模型」，保存后自动扫描并显示可选模型。所有控件高度 ≥ 44px、正文 ≥ 15–16px，输入框整行宽。
   - **已添加的服务商**：保留已有 provider 列表与编辑/删除（大一点的行）。
   - **选择模型**：扫描结果做成大号勾选行（模型名 + 能力/上下文），「添加所选模型」，已添加置灰；下方「我的模型」列出现有模型（测试/设为默认/删除），默认模型下拉大号显眼。
   - **手动添加模型**（读不到列表时用）与**旧 worker 投影**：手动添加收进底部折叠；旧 worker 投影不再在页面展示（后端投影不变）。
3. 不动的部分：所有既有 API 路径、保存/删除/测试/默认/思考档位行为、`agentModelFunc` 等手工模型字段、审核/权限语义。

## 验收

- 新增 pytest：目录端点映射（全量、常用排序、本地标记、排除 codex、label 兜底）、页面/脚本包含新控件与调用（`agentProvPreset` 由目录填充、三字段大输入、旧 worker 投影卡不再存在）。
- 定向 pytest → 全量 `kb-next/scripts/check.sh` → `node --check settings-agent.js` → `secret_scan` → `git diff --check`。
- 隔离实例（空数据 + 假 OpenAI 兼容服务）实跑：打开设置页，服务商下拉能看到 Anthropic/Ollama/LM Studio 等；选 DeepSeek 自动带出地址；选 Ollama 自动带出 `http://127.0.0.1:11434` 且 Key 可留空；保存后自动列出模型 → 勾选添加 → 默认模型自动带出；控制台 0 错误；UI 审计（`kb-next/tools/ui/audit.py`）`FAIL: 0`。
- 真实验证（发布后）：生产 2.0.5 的 `/agent-settings?embed=1&only=agent#agent_model` 实拍 + 真实 DeepSeek `scan-models` 仍返回两个已添加模型。
- 不启动/重启生产、不发布；发布随后按 2.0.5 流程另做。
