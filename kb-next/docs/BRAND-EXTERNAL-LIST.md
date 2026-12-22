# 品牌与外链清单（第 2 步基线）

扫描范围：本仓库 `src/langbot/` 与 `sdk/` 的文本文件，共 1960 个文件、18,498,476 字节。机器结果：`docs/evidence/step-2/upstream-refs.json`。复跑：

```bash
.venv/bin/python tools/scan_upstream_refs.py
```

## 1. 品牌/云服务/市场/遥测计数

| 项 | 出现次数 | 文件数 |
|---|---:|---:|
| `LangBot`（品牌写法） | 4812 | 603 |
| `langbot`（标识符/域名） | 5377 | 1108 |
| `langbot.app` | 634 | 257 |
| `space.langbot.app` | 253 | 182 |
| `api.langbot.cloud` | 4 | 4 |
| `github.com/langbot-app` | 96 | 55 |
| `market` / `marketplace` | 579 | 138 |
| `telemetry` | 351 | 69 |

主要来源是 LangBot 自带文档目录（`src/langbot/pkg/api/http/service/assistant_skill_catalog/langbot-docs/`）、插件/市场代码、遥测代码和平台适配注释。这些是第 10–12 步的清理对象；第 2 步只做清单和默认值断开，不提前删功能。

## 2. 外部主机（按出现次数前 15）

| 主机 | 次数 | 文件数 | 备注 |
|---|---:|---:|---|
| langbot.app | 345 | 217 | 文档与安装提示；品牌/外链清理 |
| space.langbot.app | 251 | 182 | 云、市场、OAuth、遥测；第 12 步清退 |
| github.com | 140 | 75 | 上游仓库/插件来源；扩展中心第 18 步按需保留 |
| www.w3.org | 65 | 51 | SVG 命名空间，不是外链 |
| 127.0.0.1 | 53 | 29 | 本机地址 |
| localhost | 51 | 39 | 本机地址 |
| cloud | 39 | 3 | 测试用主机名（`sdk/tests/cli/test_login.py` 等） |
| example.com | 34 | 18 | 测试样例 |
| api.openai.com | 19 | 18 | 模型供应商示例 |
| api.dify.ai | 18 | 17 | 文档样例 |
| api.deepseek.com | 17 | 17 | 模型供应商/文档 |
| api.coze.cn / api.coze.com | 17 / 15 | 17 / 15 | 文档样例 |
| developers.line.biz | 16 | 13 | 平台文档 |
| dify-nginx | 15 | 15 | 文档样例 |

完整机器清单（前 60 个主机，含出现文件示例）见 JSON。`api.langbot.cloud` 的 4 处为：

- `src/langbot/pkg/persistence/mgr.py:1635`（默认值，运行时路径）
- `src/langbot/pkg/render/client.py:27`（默认值，运行时路径）
- `src/langbot/pkg/provider/modelmgr/requesters/spacechatcmpl.yaml:18`（云模型 requester）
- `.../assistant_skill_catalog/.../deploy/settings.txt`（文档）

`space.langbot.app` 在 `space.py`、`groups/plugins.py`、`groups/system.py`、`knowledge/migration.py` 等处仍有代码默认回退；这些控制器在本步未挂载，配置模板也已置空，但代码回退仍须在第 12 步删除。

## 3. 本步已经断开的默认值

`src/langbot/templates/config.yaml`（本仓库修改）：

- `space.url`、`space.models_gateway_api_url`、`space.oauth_authorize_url` 置空；
- `space.disable_models_service` / `disable_release_check` / `disable_telemetry` 置 `true`；
- `space.execution_trace: 'off'`；
- `plugin.enable_marketplace: false`；
- `plugin.github_mirror.enabled: false`。

该配置模板仅作为后续 LangBot boot 的默认生成物；当前最小开发核心不加载它，所以没有实际云请求。

## 4. 管理端与 `/admin`

- 本步**未导入** `web/`，不构建 LangBot React；最小核心无 `/admin` 路由。开发手册 v1.2 的第 2 步交付也明确“不导入/不构建 React 控制台”，与方案 D7 一致。
- 上游 HTTP 控制器的主页逻辑与 `/mcp`、LangBot `/api/v1/*` 均未挂载；V1 测试对 `/admin`、`/admin/`、`/admin/agents`、`/api/v1/*`、`/mcp` 断言 404。
- 第 17 步按 v1.2 的“自研固定表单六节”实现设置，不恢复 LangBot React。

## 5. 后续清理对照

| 步 | 动作 |
|---|---|
| 10 | 删 LangBot 自带 RAG/知识库入口与页面 |
| 11 | 删 MCP 服务端/客户端/路由/配置 |
| 12 | 删 Space/Cloud/遥测/更新/市场/云模型代码，白牌替换品牌/链接/favicon；品牌扫描通过 |
| 17 | 自研设置六节；不引入 LangBot React |

## 6. 产品自有代码

`grep -RInE "LangBot|langbot\\.app|space\\.langbot|api\\.langbot" src/langbot/pkg/product gateway main.py tests` 的命中仅为许可署名（`/api/about`）、版本来源常量、测试断言与文档；没有云服务域名。第二组扫描 `space.langbot.app|api.langbot.cloud|cloud.langbot.app|langbot.cloud` 在产品自有代码/网关/入口/测试中 **0 命中**。证据：`docs/evidence/step-2/product-brand-grep.txt`。

## 7. 第 10 步清退后的允许残留（2026-12-19）

第 10 步已删除 `pkg/rag`、`pkg/vector`、`api/http/controller/groups/knowledge`、`api/http/service/knowledge.py`；知识库页面/路由、Agent/Pipeline/Workflow 的 knowledge 字段、KnowledgeEngine 权限与调用、embedding/rerank 的 Agent 配置与产品 API 路由、知识库相关 application operations 均已移除；`/api/v1/knowledge*` 与 `/home/knowledge` 在真实 boot 中 404。

按手册 10.1，下列命中允许保留并在本文件登记；它们不是产品运行入口：

| 类别 | 路径 | 保留原因 |
|---|---|---|
| 旧表/迁移夹具 | `src/langbot/pkg/entity/persistence/rag.py`、`entity/persistence/monitoring.py`、`entity/persistence/pipeline.py`、`persistence/alembic/versions/**`、`persistence/mgr.py`、`persistence/tenant_uow.py` | 手册明确“不要删除旧 DB 表”，新库从新迁移建；这些只是旧表模型/迁移历史，没有路由或 UI 入口 |
| 上游开发参考 | `src/langbot/pkg/agent/native/localagent/**`（含 `pkg/rag.py`、tests、readme） | LocalAgent 0.2.22 上游源码副本，供 manifest/测试参考；产品运行时走 `src/langbot/pkg/agent/native/`，不构建、不发布这份参考副本。**2026-12-22 A-38 已移除旧源码副本，只保留 `manifest.yaml` 与 `components/runner/default.yaml`** |
| 上游帮助文档参考 | `src/langbot/pkg/api/http/service/assistant_skill_catalog/**` | LangBot 自带助手文档，不属于产品帮助入口；产品不挂载 `/api/v1`，第 12/17 步随旧助手/旧 API 一并清理 |
| 第 11 步范围（已在第 11 步删除） | `api/http/service/mcp.py`、`api/application/service_operations.py` 中的 `MCPService` 行、`api/mcp/declarative.py`、`core/app.py` 的 `mcp_service` 字段、`core/stages/build_app.py` 的 `MCPService` 构造 | 第 10 步时保留；第 11 步已删除 MCP 服务端/客户端/路由/配置入口 |
| 第三方协议字段 | `src/langbot/libs/weknora_api/client.py` 的 `knowledge-base-ids` | WeKnora 外部 API 的协议字段，不是 LangBot 自带 RAG |
| 旧遥测/旧 API | `pkg/telemetry/resources.py`、`pkg/operation_trace/service.py`、`pkg/storage/artifacts.py`、`pkg/api/http/service/workspace_limits.py`、`templates/config.yaml` 的 `max_knowledge_bases`、`pkg/api/http/service/monitoring.py` 的内部 embedding 记录方法、`entity/persistence/monitoring.py` 的旧表列、`pkg/api/http/service/maintenance.py` 的 `_monitoring_counts`（旧表计数） | 旧 admin/云额度/遥测路径未挂到产品面；云/遥测清退在第 12 步。旧 `/api/v1/monitoring/embedding-calls` 路由与 `monitoring.embedding_calls` 操作已在本步删除，服务内部方法、旧表列与旧 maintenance 计数留作迁移历史 |
| 旧模型后端/配置 | `core/app.py`/`core/stages/build_app.py` 的 embedding/rerank 模型服务实例、`api/http/service/model.py` 的 `EmbeddingModelsService`/`RerankModelsService`、`api/http/service/provider.py` 的模型计数、`agent/runner/context_builder.py` 的 rerank 过滤、`templates/config.yaml` 的 `vdb`（chroma/seekdb/milvus/pgvector/valkey） | 这些后端已无产品路由、无 Agent 配置选择器、无 Host/插件 capability；LLM 模型路由保留。旧模型服务与 vdb 配置归第 12/13 步清理 |
| 旧助手文案/映射 | `pkg/api/http/service/assistant_disclosure.py` 的 knowledge 页面/操作文案与 `knowledge.base.create` URL 映射 | 旧 LangBot 助手 API 未挂载，operation 已删；随旧助手/旧 API 在第 12/17 步清理 |
| 产品自有知识服务 | `src/langbot/pkg/product/knowledge.py`、`src/kb_core/**` | 这是替代 LangBot RAG 的产品同进程知识服务，按手册保留 |

清退后 `grep -RInE 'knowledge_base|KnowledgeEngine|/api/v1/knowledge|/api/v1/knowledge/engines|RAGRuntimeService|MCPService' src/langbot gateway` 共 279 行，`gateway` 0 行；其中 `localagent/**` 36 行、`assistant_skill_catalog/**` 73 行，其余 170 行全部属于上表类别（旧表/迁移、第 11 步 MCP、第三方协议、旧遥测/旧 API、旧模型后端）。产品的 `/api/v1`、`/mcp`、`/admin`、`/home/knowledge` 均 404。

## 8. 第 11 步清退后的允许残留（2026-12-19）

第 11 步已删除 MCP 服务端与客户端：`pkg/api/mcp/**`、`api/http/service/mcp.py`、`api/http/controller/groups/resources/mcp.py`、`provider/tools/loaders/mcp.py`、`mcp_stdio.py`、`mcp_policy.py`、`loaders/constants.py`；`HTTPController` 不再构造 `MCPMount`，`ToolManager` 不再构造/调用 `mcp_tool_loader`，`Application` 不再构造 `mcp_service`。真实 boot 中 `/mcp`、`/mcp/`、`/api/v1/mcp/*` 均 404，且路由表无 MCP 规则。

Agent/Pipeline/插件侧同时清退：`mcp-resources`/`mcp-resource-agent-read-enabled`/`mcp_servers`/`mcp_resources`/`enable_all_mcp_servers` 不再被 Runner、Pipeline 配置、扩展偏好或迁移入口写入；插件能力表、`service_operations`、`operation_docs`、`system`/`extensions`/`plugins`/`resources`/`llms.txt`、旧操作审计映射与助手页面入口均无 MCP。旧数据里的 MCP 键由 `extension_preferences` 显式丢弃，旧 Agent 迁移在迁移时 `pop`。SDK 中的 MCP 代码按手册 10.2 第 5 条保留但不启用、不进入产品 UI/配置，单独登记在本节。

按手册 10.2，下列命中允许保留：

| 类别 | 路径 | 保留原因 |
|---|---|---|
| 旧表/迁移历史 | `entity/persistence/mcp.py`、`entity/persistence/monitoring.py`（tool_source 注释）、`persistence/mgr.py`、`tenant_uow.py`、`heartbeat.py`、`databases/sqlite.py`、`persistence/alembic/versions/**`（含 mcp 表与 MCP 偏好迁移）、`plugin/tombstone.py` | 不删除旧 DB 表与迁移历史；这些只是旧数据模型/计数，没有路由、UI 或配置入口 |
| 上游开发参考 | `src/langbot/pkg/agent/native/localagent/**`（`.py` 9 行；全文件 24 行，含 `manifest.yaml` 的 `mcp.*` 操作/能力声明） | LocalAgent 上游源码副本，产品运行不构建、不发布；`descriptor.py` 实际加载的 `components/runner/default.yaml` 0 命中。**2026-12-22 A-38 已移除旧源码副本，只保留两个 manifest 文件** |
| 上游助手文档 | `src/langbot/pkg/api/http/service/assistant_skill_catalog/**`（非 `.py` 309 行/109 文件，`.py` 0 行，如 `SKILL.md` 的 `enable_all_mcp_servers` 与 `mcp-server.txt`） | 旧助手文档，仅旧 assistant API 使用，产品未挂载 `/api/v1`；随第 12/17 步清退 |
| SDK MCP 兼容边界 | `sdk/src/langbot_plugin/api/agent_tools/mcp_*.py`、`asset_gateway.py`、`entities/permissions.py` 的 `mcp` 能力字面量、`proxies/workspace_domains.py` 的 MCP 操作代理、`box/client.py`（共 386 行 MCP 命中） | 手册 10.2 第 5 条：第三方运行时 SDK 先不启用、不出现在产品 UI/配置；SDK 清理单独登记，不混入主链 |
| 旧遥测（第 12 步） | `pkg/telemetry/features.py`、`resources.py`、`trace.py`、`usage.py`（18 行） | 云/遥测清退在第 12 步；无产品入口 |
| 旧数据清理/迁移兼容 | `pipeline/extension_preferences.py` 的 retired 键 pop、`api/http/service/pipeline_migration.py` 的 retired 键 pop、`api/application/plugin_permissions.py` 对旧 `mcp` 能力的过滤、`provider/modelmgr/requesters/litellmchat.py` 的 `_skip_mcp_handler`（litellm 自身可选 MCP handler） | 用于清理旧数据或隔离第三方库内部行为，不提供 MCP 入口 |
| 产品说明文字 | `product/app.py`（3 行）、`product/knowledge.py`、`product/files.py` 中“不挂载/不调用 /mcp/MCP”的说明（5 行） | 说明性文案，不是路由、配置或工具 |
| 依赖声明 | `pyproject.toml`/`uv.lock` 的 `mcp` 包 | 当前 `src/langbot` 已无 `import mcp`；保留以兼容 SDK MCP 边界，SDK 清理时一并评估 |

清退后 `grep -RInE 'MCPMount|MCPService|mcp_service|mcp_tool_loader|api/mcp|/mcp' src/langbot gateway --include='*.py'` 仅 4 行，均为注释/说明文案（`telemetry/trace.py` 注释与 `product/app.py`、`product/knowledge.py` 的“不挂载 /mcp”说明）；`gateway` 0 行。`src/langbot/**/*.py` 的 `mcp` 命中 109 行，分类为：迁移历史 54、旧遥测 18、旧表计数 14、上游 LocalAgent 参考 `.py` 9、产品说明 5、迁移兼容/第三方库/旧说明 9。把非 `.py` 文档也算上，`src/langbot/**` 全文件命中 433 行：`assistant_skill_catalog/**` 309 行/109 文件、`localagent/**` 24 行、其余 100 行均属上述允许类别。`templates/config.yaml` 的 `mcp:` 段与 `i18n/locales/*.json` 的 27 个 MCP 键已删除。

## 9. 第 12 步清退后的允许残留（2026-12-19）

第 12 步已删除 `pkg/cloud/**`、`pkg/survey/**`、`pkg/api/http/controller/groups/**`、`api/http/controller/group.py`、`llms_txt.py`、`social_preview.py`、`api/http/service/space.py`、`space_share.py`、`assistant_skill_catalog/**`、`plugin/marketplace_upgrade.py`、`box/admission.py`、`provider/modelmgr/requesters/spacechatcmpl.yaml` 与 `space.webp`。`pkg/telemetry` 已改名为 `pkg/execution_trace`，外发 `TelemetryManager` 与 `heartbeat.py` 删除；`Application`/`BuildAppStage` 不再构造 Space/Cloud/Survey/遥测管理器，旧 `/api/v1`、`/llms.txt`、`/mcp`、`/admin` 不再注册。`LocalDeployment`（`mode=local`，单工作区）替代云 bootstrap；旧数据库不删表/迁移。

**实际扫描（2026-12-19）：**

- `grep -RInE 'space\.langbot\.app|api\.langbot\.cloud|langbot\.app|cloud\.langbot\.app|langbot\.cloud' src gateway` = **0 行**（含 `.py` 与非 `.py` 文本）；`tools/check_no_cloud.py` 扫描 1155 个 `src/gateway` 文件通过。
- `grep -RInE 'TelemetryManager|SurveyManager|MCPMount|RAGRuntimeService|(?<!work)space_service' src/langbot --include='*.py'`（最后一项用 PCRE 排除 `workspace_service`）= **0 行**。
- `grep -RIn 'disable_telemetry' src/langbot --include='*.py'` = **5 行**：`product/settings/generator.py` 两处安全默认（生成值 + 环境后强制基线）、`execution_trace/execution.py` 的本地 `_enabled` 判断、`execution_trace/usage.py` 的本地计数判断、`plugin/runtime_ops.py` 的说明文字。外发管理器已不存在，这 5 处不会产生网络请求。
- `src/langbot/**/*.py` 的 `mcp` 命中 94 行、非 `.py` 10 行，全部沿用第 8 节允许类别（旧表/迁移、LocalAgent 参考副本、迁移兼容/第三方库、产品说明）；`assistant_skill_catalog` 已删除，相关旧文档不再保留。
- 旧 `i18n` 仍含 LangBot 品牌文案；它们属于未挂载的旧 LangBot 控制台/旧错误文案，产品首屏、关于页、标题与用户壳使用“知识中枢/Knowledge Hub”。第 16/17 步随用户壳迁移统一替换或下线。

| 类别 | 路径 | 保留原因 |
|---|---|---|
| 本地执行轨迹 | `pkg/execution_trace/**`（原 `pkg/telemetry` 的 `execution.py`/`trace.py`/`resources.py`/`features.py`/`usage.py`/`platform.py`/`message_policy.py`/`identity.py`） | 只保留进程内执行身份/资源/日志观测；无 `TelemetryManager`、无 heartbeat、无 HTTP 发送；`disable_telemetry` 仍用于兼容旧配置键 |
| 旧 LangBot 助手后端 | `api/http/service/assistant*.py`、`api/application/assistant_operations.py`、`box/assistant*.py`、`assistant_disclosure.py` 等 | 旧工作区助手后端未挂载 `/api/v1`/产品 UI；帮助目录已删除；`assistant_web` 的 LangBot 文档特权地址已清空；不是产品入口 |
| 旧市场安装代码路径 | `plugin/connector.py` 的 `_download_marketplace_package`/`_marketplace_get` 等 | 市场操作不注册、无产品路由，`plugin.enable_marketplace=false`、`runtime_ops.enabled=false`；第 18 步扩展中心改走 GitHub/Gitee/Release，旧下载路径不再被调用 |
| 旧云端运维上报代码 | `plugin/runtime_ops.py` | 仅在 `deployment.mode == 'cloud'` 时启用；本产品固定 `local`，真实 boot 未构造/未上报；模板默认 `enabled: false` |
| 旧表/迁移历史 | `entity/persistence/mcp.py`、`persistence/alembic/versions/**`（含 mcp/marketplace/space 相关迁移）、旧 `model_providers` 行 | 不删除旧 DB 表；产品新库不播种 `space-chat-completions` provider；旧库/旧模型行在第 13 步迁移清理 |
| 许可与上游署名 | `LICENSES/LangBot-Apache-2.0.txt`、`LICENSES/LangBot-Plugin-SDK-Apache-2.0.txt`、`UPSTREAM.md`、`product/version.py`、`/api/about` 的 `third_party` | 手册要求保留许可页原文与版权声明；不是产品品牌入口 |
| 上游开发参考 | `src/langbot/pkg/agent/native/localagent/**`、`sdk/**` 的 MCP/旧云适配代码 | 手册 10.2 第 5 条与上游源码副本边界；产品不构建、不启用；单独登记，不与主链混提交 |
| 旧渠道帮助链接清理 | `platform/adapters/*/manifest.yaml`、`platform/sources/*.yaml` | 已删除 `help_links`/`docs` 块中全部 LangBot 链接，改为纯文本/无外链；渠道卡片不再指向上游帮助页 |
| 旧模板残留 | `templates/embed/widget.js`、`templates/config.yaml` 的 `LangBot` 注释 | 嵌入组件已改白牌（用户可见标题/页脚为知识中枢）；`config.yaml` 只有注释提及，生成器不保留云端 URL |

补充（第 12B 复核后）：未挂载旧代码中的 `LangBot Models`/`space-chat-completions` 死字符串已清理（`api/http/service/provider.py` 的旧云端保留分支、`assistant.py` 的 official 判定、`web_operations.py` 文案、`litellmchat.py` 注释）；仅 `persistence/alembic/versions/0055_pgvector_dimension_2048.py` 的旧迁移历史注释保留，属迁移历史，无运行入口。
