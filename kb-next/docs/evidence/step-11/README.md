# 第 11 步证据：清退 LangBot MCP 服务端/客户端/界面/配置

日期：2026-12-19。真实 boot 均使用 `/tmp` 临时数据根，知识根只读复用 step-4 dev 根；未写旧 `rag-stack` 生产数据。

## 复跑命令

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next

# 1) 真实 LangBot boot：/mcp 与 /api/v1/mcp/* 404、服务/加载器未构造、无 MCP 操作与能力
.venv/bin/python tools/smoke_step11.py --json --out docs/evidence/step-11/runtime.json

# 2) V2 产品路由检查（产品面不挂 /api/v1、/mcp、/admin、/home/knowledge）
.venv/bin/python tools/check_routes.py > docs/evidence/step-11/check-routes.txt

# 3) 第 7 步 Web 路由/SSE 回归
.venv/bin/python tools/smoke_webchat.py --json

# 4) 第 10 步清退回归（确认未回退）
.venv/bin/python tools/smoke_step10.py --json

# 5) 全量检查（含第 11 步 9 项新增回归）
./scripts/check.sh | tee docs/evidence/step-11/check.txt

# 6) 静态扫描与分类
# 命令与结果见 mcp-scan.txt
```

## 结果

| 证据 | 结果 |
|---|---|
| [runtime.json](runtime.json) | 真实 boot + 临时根；`/mcp`、`/mcp/`、`/api/v1/mcp/servers`、`/api/v1/mcp/servers/test` 均 404；路由表无 MCP 规则；`mcp_service`、`mcp_tool_loader`、`mcp_mount` 均未构造；实例配置无 `mcp`；application operations 无 `mcp.*`；插件能力表无 `mcp`；`/llms.txt` 无 MCP 文案；LocalAgent 配置无 MCP；26 个 Host 工具保留；真实 `kb_search` 返回 3 条来源。**13 项全 true**。 |
| [check-routes.txt](check-routes.txt) | 产品路由 13 条，无 `/api/v1`、`/mcp`、`/admin` 与知识库入口；禁用路径均 404（exit 0）。 |
| [check.txt](check.txt) | `./scripts/check.sh` exit 0：**619 passed + 53 passed**；ruff、compileall、`check_no_flask`、`check_no_cloud` 全过。 |
| [webchat.json](webchat.json) | 第 7 步路线/SSE 回归 **29/29** 全 true；chat 与 writing 分流未回归。 |
| [mcp-scan.txt](mcp-scan.txt) | 删除路径全部 absent；`MCPMount|MCPService|mcp_service|mcp_tool_loader|api/mcp|/mcp` 在 `src/langbot` 仅 4 行说明文字、`gateway` 0 行；`.py` 109 行、全文件 433 行 `mcp` 命中全部归入 BRAND 第 8 节允许类别；`templates/config.yaml` 与 `i18n/locales` 已 0 命中。 |
| 第 10 步复查 | `smoke_step10.py` exit 0，10/10。 |

## 验收项对照

- **服务端/客户端删除**：`pkg/api/mcp/**`、`api/http/service/mcp.py`、`api/http/controller/groups/resources/mcp.py`、`provider/tools/loaders/mcp.py`、`mcp_stdio.py`、`mcp_policy.py`、`loaders/constants.py` 已删除。
- **HTTP 接线**：`HTTPController` 不再 import/构造 `MCPMount`、不包装 ASGI、不启 session manager；`Application`/`build_app` 不再构造 `mcp_service`。
- **工具链**：`ToolManager` 不再构造/调用 `mcp_tool_loader`；`get_all_tools`、目录与执行路径均无 `source=mcp`；`workflow_usage` 的 tool source 白名单去掉 `mcp`。
- **配置/权限/UI/文档入口**：Runner 安全字段/资源选择器、`config_schema`、`extension_preferences`、Pipeline 配置与迁移、插件能力表（`TOOL_SOURCE_CAPABILITIES`/`CAPABILITY_PERMISSIONS`/`COMPATIBILITY_DEFAULT_GRANTS`/`DANGEROUS_CAPABILITIES`/`CAPABILITY_ACTIONS`）、`service_operations`、`operation_docs`、旧 HTTP 组（system/extensions/plugins/resources/tools/llms.txt/assistant_pages）、旧操作审计映射、旧 Agent 迁移均无 MCP 入口；`templates/config.yaml` 的 `mcp:` 段与 9 个语言包中的 27 个 MCP 键已删除，真实 boot 的实例配置无 `mcp`。
- **旧数据兼容**：旧 `mcp_servers` 表、alembic 迁移、旧 `pipeline` 默认字段与旧 Agent 迁移中已废弃的 MCP 键保留/丢弃；`extension_preferences` 与旧 Agent 迁移显式 `pop` 这些键，旧插件声明的 `mcp` capability 在 `expand_declaration` 中被过滤，不再授予或触发 `KeyError`。
- **SDK 边界**：`sdk/` 中 MCP 桥接代码按手册 10.2 第 5 条保留，产品未启用、无产品 UI/配置入口；登记在 BRAND 第 8 节，SDK 清理单独登记。
- **产品知识能力保留（硬耦合）**：`src/kb_core/**`、`pkg/product/knowledge.py`、26 个 Host 工具保留；Host 工具在 `provider/tools/loaders/host.py` 直接 import `kb_core.tools.registry` 同进程执行，产品知识服务直接调用 `kb_core`，不经过 MCP、HTTP 自调用、插件运行时或 8766；真实 boot 中 `kb_search('网络安全等级保护', top_k=3)` 返回 3 条来源。
- **边界**：旧 `rag-stack` 0.0.109 生产未动；未打 fpk、未推镜像；旧 DB 表保留，无入口；云/遥测/市场/品牌清理留待第 12 步。

## 独立复核

独立复核专员 `step11-verifier` 两轮只读复核，最终 **verdict = pass**；首轮 1 个 medium（模板 config.yaml 仍含生效的 `mcp:` 段）与 2 个 low（语言包 MCP 键、BRAND/扫描计数口径）已关闭。记录见 [review.md](review.md)。
