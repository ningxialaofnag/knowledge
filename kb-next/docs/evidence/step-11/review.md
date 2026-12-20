# 第 11 步独立复核记录

- 复核专员：`step11-verifier`（独立子代理，只读，未改文件、未提交、未打 tag、未重启服务；测试只用 `/tmp` 临时根）
- 基线：`e92825f`（第 10 步通过）+ 第 11 步工作区改动
- 最终结论：**verdict = pass**（首轮 1 个 medium、2 个 low 全部关闭；无 blocker/high）

## 首轮复核

通过项：

- `./scripts/check.sh` exit 0：**618 passed + 53 passed**；ruff All checks passed；`check_no_flask` 69 个文件；`check_no_cloud` 85 个文件。
- `tools/smoke_step11.py --json` exit 0：**12/12**；`/mcp`、`/mcp/`、`/api/v1/mcp/servers`、`/api/v1/mcp/servers/test` 均 404；路由表 MCP 规则 0；`mcp_service`/`mcp_tool_loader`/`mcp_mount` 均未构造；application operations 无 `mcp.*`；插件能力表无 `mcp`；Host 工具 26 个；真实 `kb_search` 返回 3 条来源。
- `tools/check_routes.py` exit 0：产品路由 13 条；另实测产品面 `/docs`、`/llms.txt`、`/api/v1/assistant`、`/api/v1/system/info` 均 404。
- `tools/smoke_webchat.py` exit 0：**29/29**；`tools/smoke_step10.py` exit 0：**10/10**。
- 7 个 MCP 删除路径全部 absent；`MCPMount|MCPService|mcp_service|mcp_tool_loader|api/mcp|/mcp` 在 `src/langbot` 仅 4 行注释/说明，`gateway` 0 行。
- 插件旧 `mcp` capability 在 `expand_declaration` 被 `_known_capabilities` 过滤（实测 `['mcp','sandbox'] → ['sandbox']`），旧 grant 走确认/保存清理，不触发 `KeyError`；`validate_grant_change` 将新增 `mcp` 判为 `invalid_input`。
- 产品知识能力未被误删、且为同进程硬耦合：未触碰 `src/kb_core/**` 与 `pkg/product/knowledge.py`；`host.py` 直接 import `kb_core.tools.registry`；产品知识服务直接调用 `kb_core`，不经过 MCP/HTTP 自调用/插件运行时/8766；26 工具与真实 `kb_search` 通过。
- SDK MCP 按手册 10.2 第 5 条保留（`sdk/src/**` 386 行 MCP 命中），`src/langbot` 无产品 import/路由/配置入口；无 `web/` 前端纳入。
- 证据时间戳晚于源码最后修改（当时仅 BRAND 文档更新）。

首轮发现及关闭情况：

| # | 级别 | 发现 | 处理 | 复核 |
|---|---|---|---|---|
| F-1 | medium | `src/langbot/templates/config.yaml` 仍保留生效的 `mcp:` 段及 MCP 注释；该模板会被播种为新 `data/config.yaml`。 | 删除 `mcp:` 配置段与该文件全部 MCP 文案；`smoke_step11.py` 新增 `instance_config_no_mcp`；`test_step11_retirement.py` 新增模板/语言包断言。 | 关闭（模板 0 命中、真实 boot 配置无 `mcp`） |
| F-2 | low | 9 个 `i18n/locales/*.json` 各 3 个 MCP key 未删。 | 删除 27 个 key，9 个 JSON 全部可解析；`grep -i mcp src/langbot/pkg/i18n/locales` 0 行。 | 关闭 |
| F-3 | low | BRAND 第 8 节与 `mcp-scan.txt` 计数/分类与当前树不完全一致（非 `.py` 的上游文档未计入；产品说明/迁移兼容分项口径未写清）。 | 明确区分 `.py` 109 行与全文件 433 行；补 `assistant_skill_catalog/**` 309 行/109 文件、`localagent/**` 全文件 24 行；分项改为 54/18/14/9/5/9；扫描文件补“迁移兼容/第三方库/旧说明 9”行。 | 关闭（复核脚本重新归类一致） |
| F-4 | low | `docs/evidence/step-11/review.md` 缺失。 | 本文件补写；README 更新为复核结论。 | 关闭 |

## 聚焦复验（修复后，独立重跑）

- `grep -i mcp src/langbot/templates` **0**；`grep -i mcp src/langbot/pkg/i18n/locales` **0**；9 个语言包 JSON 可解析，diff 恰为每文件删 3 行。
- `./scripts/check.sh` exit 0：**619 passed + 53 passed**；ruff / compileall / `check_no_flask`（69）/ `check_no_cloud`（85）通过。
- `tools/smoke_step11.py --json` exit 0：**13/13**（含 `instance_config_no_mcp=true`）；`/mcp` 等 4 条仍 404。
- `tools/check_routes.py` exit 0：产品路由 13 条；`tools/smoke_webchat.py` **29/29**；`tools/smoke_step10.py` **10/10**。
- 计数复核：`src/langbot` `.py` 109 行（迁移 54、遥测 18、旧表 14、localagent 9、产品说明 5、迁移兼容/第三方 9）；全文件 433 行（`.py` 109 + assistant_skill_catalog 309/109 文件 + localagent 非 `.py` 15）；7 个删除路径 absent；`MCPMount|...|/mcp` 4 行说明、`gateway` 0 行。

**最终 verdict：pass。**

## 未验证 / 边界说明

- 未检查或改动生产 `rag-stack` / 旧 0.0.109；旧 Flask `/mcp` 按手册 10.2.6 在第 20 步随旧 Flask 停止。
- 未做真实旧版插件（manifest 声明 `mcp` capability）在插件运行时中的端到端安装/升级测试；仅按代码路径与单测验证不会 `KeyError`，且能力会被过滤。
- 未构建 LangBot React 前端（仓库无 `web/`），仅确认无上游前端纳入产品。
