# 知识中枢 · kb-next 交接单

更新时间：**2026-12-19 21:41**（产品版本 0.1.0-dev.1；第 11 步通过，标签 `handoff-lead-20261219-2141`）

## 当前状态

- **第 11 步通过（清退 LangBot MCP 服务端/客户端/界面/配置）**：删除 `pkg/api/mcp/**`、`api/http/service/mcp.py`、`api/http/controller/groups/resources/mcp.py`、`provider/tools/loaders/mcp.py`、`mcp_stdio.py`、`mcp_policy.py`、`loaders/constants.py`；`HTTPController` 不再构造 `MCPMount`、不包装 ASGI、不启 session manager；`Application`/`build_app` 不再构造 `mcp_service`；`ToolManager` 不再构造/调用 `mcp_tool_loader`。
- **工具与配置入口清退**：`get_all_tools`/目录/执行路径无 `source=mcp`；Runner 的 `mcp-resources`、`mcp-resource-agent-read-enabled` 与 MCP 资源选择器、扩展偏好、Pipeline 配置、插件能力表、application operations、operation docs、旧 HTTP 组（system/extensions/plugins/resources/tools/llms.txt/assistant_pages）、旧操作审计映射、legacy Agent 迁移与 pipeline migration 均已清 MCP；`templates/config.yaml` 的 `mcp:` 段与 9 个语言包 27 个 MCP 键已删除；真实 boot 实例配置无 `mcp`。
- **真实 boot 验收**：`/mcp`、`/mcp/`、`/api/v1/mcp/servers`、`/api/v1/mcp/servers/test` 均 404，路由表 MCP 规则 0；`mcp_service`/`mcp_tool_loader`/`mcp_mount` 均未构造；application operations 无 `mcp.*`；插件能力表无 `mcp`；`/llms.txt` 无 MCP 文案。
- **产品知识能力保留且同进程硬耦合**：`src/kb_core/**`、`product/knowledge.py`、26 个 Host 工具全部保留；Host 工具直接 import `kb_core.tools.registry` 同进程执行，产品知识服务直接调用 `kb_core`，不经过 MCP、HTTP 自调用、插件运行时或 8766；真实 boot 中 `kb_search('网络安全等级保护', top_k=3)` 返回 3 条真实来源。
- `./scripts/check.sh` exit 0：**619 passed + 53 passed**；ruff、compileall、`check_no_flask`（69）、`check_no_cloud`（85）全过。`tools/check_routes.py` exit 0（产品 13 条路由，无 `/api/v1`、`/mcp`、`/admin`、`/home/knowledge`）；`tools/smoke_step11.py` **13/13**；`tools/smoke_step10.py` 10/10；`tools/smoke_webchat.py` 29/29。
- 证据在 `docs/evidence/step-11/`；第 11 步独立复核最终 **pass**（首轮 1 medium + 2 low 全部关闭），见 `docs/evidence/step-11/review.md`。问题台账见 `docs/ISSUES.md`（S-260–S-264）。
- 旧 `rag-stack` 0.0.109 仍在生产运行；本步未改旧业务代码/数据/服务/入口，未打 fpk，未推镜像。

## 本步交付（第 11 步）

| 项 | 结果 |
|---|---|
| 服务端/客户端删除 | `pkg/api/mcp/**`、MCP controller group、`api/http/service/mcp.py`、`mcp.py`/`mcp_stdio.py`/`mcp_policy.py`、`loaders/constants.py` 删除；`HTTPController`/`Application`/`build_app`/`ToolManager` 去 MCP 接线。 |
| 工具/工作流 | `ToolManager` 全部目录/执行/冻结来源路径无 `source=mcp`；`workflow_usage` 的 tool source 白名单去掉 `mcp`；旧冻结 MCP 来源按无效身份拒绝，不会 KeyError。 |
| 配置/权限/UI/文档 | Runner 安全字段/资源选择器、`config_schema`、`extension_preferences`、Pipeline 配置与迁移、插件能力表、`service_operations`、`operation_docs`、旧 HTTP 组、旧操作审计、助手页面、模板 `config.yaml`、i18n 均无 MCP 入口；旧插件 `mcp` capability 被过滤。 |
| 旧数据兼容 | 旧 `mcp_servers` 表与 alembic 迁移保留（不删旧表）；`extension_preferences` 与旧 Agent 迁移显式 `pop` 旧 MCP 键；旧插件声明的 `mcp` capability 不再授予。 |
| 保留与登记 | 旧表/迁移、上游 LocalAgent 参考副本、assistant 文档、SDK MCP 兼容边界、旧遥测（第 12 步）、迁移兼容与第三方库说明、`pyproject` 的 `mcp` 依赖，全部登记在 `docs/BRAND-EXTERNAL-LIST.md` 第 8 节。 |
| 测试/证据 | 新增 `tests/product/test_step11_retirement.py`（9 项）、`tools/smoke_step11.py`（13 项）；重跑 `check.sh`、`check_routes`、`smoke_webchat`、`smoke_step10`；证据见 `docs/evidence/step-11/`。 |

## 本步实测修掉的缺陷

- **S-260**：删除 MCP 服务/加载器后，pipeline 扩展偏好、插件 handler、marketplace 的 MCP 安装、space-share 的 MCP 分享、云目录投影、system/extensions/plugins/llms.txt、旧操作审计与旧迁移仍引用已删对象或保留 MCP 入口。已按依赖顺序清掉全部调用面与入口；真实 boot 无 `/mcp`、无 MCP 操作/能力。
- **S-261**：旧插件 manifest 仍可声明 `mcp` capability，直接索引能力表会 KeyError 或让旧授权继续生效。`expand_declaration` 过滤已下线能力，`installation_context` 用 `.get()`，`list_tools` 只认已知能力，`validate_grant_change` 拒绝新增 `mcp`。
- **S-262**：旧 Pipeline/Runner 配置仍带 MCP 字段，扩展偏好原样保留且 legacy Agent 迁移会重新写入。已从默认值、normalizer、Pipeline 配置、legacy 迁移与 pipeline migration 中清掉，迁移时显式 `pop`。
- **S-263（复核 F-1/F-2）**：模板 `config.yaml` 仍保留生效的 `mcp:` 段/注释，9 个语言包各留 3 个 MCP key。已删除并加断言；模板与语言包 0 命中，真实 boot 实例配置无 `mcp`。
- **S-264（复核 F-3/F-4）**：BRAND 第 8 节与扫描证据未区分 `.py`/非 `.py` 残留，`review.md` 缺失。已改为 `.py` 109 行、全文件 433 行（assistant_skill_catalog 309 行/109 文件、localagent 全文件 24 行），并补写复核记录。

## 当前已知 / 偏差

- 产品入口仍只挂 13 条产品路由；LangBot `/api/v1` 不挂载。核心 boot 仍会加载旧 HTTP 控制器，但 MCP 路由与操作已全部删除，`/mcp` 与 `/api/v1/mcp/*` 404。
- 旧 DB 表（含 `mcp_servers` 与 MCP 资源偏好迁移）未删；按手册只清入口，迁移历史保留，BRAND 第 8 节登记。
- SDK 的 `sdk/src/langbot_plugin/**` MCP 桥接代码保留（386 行 MCP 命中），按手册 10.2 第 5 条不启用、不出现在产品 UI/配置；SDK 清理单独登记，不与主链混提交。`pyproject.toml`/`uv.lock` 的 `mcp` 依赖暂保留以兼容该边界。
- 旧遥测（`pkg/telemetry/**` 18 行 MCP 命中）与云/市场/品牌清理留待第 12 步；`native/localagent/**` 上游参考副本与 `assistant_skill_catalog/**` 文档仍含 MCP 字样，产品不构建、不发布。
- 旧 `rag-stack` 0.0.109 生产未动；知识维护 worker 继续由旧 cron 运行（手册 10.0 范围边界）；未打 fpk、未推镜像。

## 下一步

**第 12 步：清退 Space/Cloud/遥测/更新/市场/云模型并白牌（与 12B 一起 G4）** —— 按手册 10.3 切断 Space/Cloud 登录与账号、市场、遥测、survey、版本更新、默认云模型网关；删除/停用 `pkg/cloud`、`pkg/telemetry`、`pkg/survey`、市场升级与更新检查；移除旧遥测里残留的 MCP 字段与市场 MCP 入口（本步已删市场 MCP 安装主路径）；完成品牌/链接/页面替换、出站观察与路由清单。保留 `src/kb_core/**` 同进程知识服务、26 个 Host 工具与许可页的 LangBot 署名。
