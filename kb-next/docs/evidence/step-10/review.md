# 第 10 步独立复核记录

- 复核专员：`step10-verifier`（独立子代理，只读，未改文件、未提交、未打 tag）
- 基线：`fa78cab`（第 9 步通过）
- 结论：**verdict = pass**（无 blocker/high/medium；首轮 5 条 low 全部关闭）

## 首轮复核（2026-12-19 21:16–21:18）

通过项：真实 boot 正常；`/api/v1/knowledge*` 与 `/home/knowledge` 404；产品 13 条路由无 `/api/v1`、`/mcp`、`/admin`、`/home/knowledge`；26 Host 工具与真实 `kb_search` 可用；`./scripts/check.sh` 610+53、`check_routes`、`smoke_step10`、`smoke_webchat` 均 exit 0；26 个工具与真实查询未回退；未改 `src/kb_core`；旧 `0.0.109` 生产未动。

首轮 5 条 low 及关闭情况：

| # | 发现 | 处理 | 复核 |
|---|---|---|---|
| F-1 | BRAND 第 7 节「第 11 步范围」未逐条列出 `core/app.py` 的 `mcp_service` 字段与 `build_app.py` 的 `MCPService` 构造 | 已补入 BRAND 第 7 节 | 关闭 |
| F-2 | 旧 `/api/v1/monitoring/embedding-calls` 路由、`monitoring.embedding_calls`/export 操作与文档仍在，属于旧 API 未挂载残留 | 已删除路由、export 分支、application 操作、operation doc 与 MCP declarative 映射；服务内部方法与旧表列登记为迁移历史 | 关闭 |
| F-3 | embedding/rerank 模型后端、`vdb` 配置、`assistant_disclosure` 死映射未登记 | 已在 BRAND 第 7 节新增「旧模型后端/配置」与「旧助手文案/映射」两行；`maintenance._monitoring_counts` 也补入旧表行 | 关闭 |
| F-4 | `test_g2_smoke`/`test_run_assembly`/`test_workspace_tools` 仍保留 `knowledge_bases`/`rag_mgr` 旧夹具 | 已清理，测试仍全过 | 关闭 |
| F-5 | `runtime.json` 生成早于最后一次源码修改 9 秒 | 最后代码修改后重跑 smoke、check、webchat；证据时间戳均晚于源码 | 关闭 |

## 聚焦复验（2026-12-19 21:22 左右）

复核专员只读复验并独立重跑：

- `./scripts/check.sh` → exit 0：**610 passed + 53 passed**；ruff、compileall、check_no_flask（69 文件）、check_no_cloud（85 文件）通过。
- `tools/check_routes.py` → exit 0：产品 13 条路由，禁用路径全 404。
- `tools/smoke_step10.py` → exit 0：10/10 true，`RESULT PASS`。
- `tools/smoke_webchat.py` → exit 0：29/29 true。

**最终 verdict：pass。** 非阻断备注（`maintenance._monitoring_counts` 读旧表）已补登记到 `docs/BRAND-EXTERNAL-LIST.md` 第 7 节。
