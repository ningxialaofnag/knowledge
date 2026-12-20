# 第 10 步证据：清退 LangBot 自带 RAG/知识库/embedding/rerank

日期：2026-12-19。真实 boot 均使用 `/tmp` 临时数据根，知识根只读复用 step-4 dev 根；未写旧 `rag-stack` 生产数据。

## 复跑命令

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next

# 1) 真实 LangBot boot：knowledge 路由 404、服务未构造、LocalAgent 无 RAG 字段、26 工具与真实 kb_search
.venv/bin/python tools/smoke_step10.py --json --out docs/evidence/step-10/runtime.json

# 2) V2 路由检查（产品面不挂 /api/v1、/mcp、/admin、/home/knowledge）
.venv/bin/python tools/check_routes.py | tee docs/evidence/step-10/check-routes.txt

# 3) 第 7 步 Web 路由/SSE 回归
.venv/bin/python tools/smoke_webchat.py --json > docs/evidence/step-10/webchat.json

# 4) 全量检查（含 26 Host 工具、kb_core 检索/问答、native agent）
./scripts/check.sh | tee docs/evidence/step-10/check.txt
```

## 结果

| 证据 | 结果 |
|---|---|
| [runtime.json](runtime.json) | 真实 boot + 临时根；`retired_routes_404=true`（`/api/v1/knowledge`、`/engines`、`/bases`、`/files`、`/home/knowledge` 全 404）；`no_knowledge_route_rules=true`；`embedding_rerank_routes_removed=true`；`llm_model_route_kept=true`；`retired_services_not_constructed=true`（无 `rag_mgr`/`rag_runtime_service`/`knowledge_service`/`vector_db_mgr`）；`localagent_no_rag_fields=true`；`localagent_no_kb_permission=true`；`localagent_no_rerank_permission=true`；`host_tools_26=true`；`kb_search_works=true`。**10 项全 true**。 |
| [check-routes.txt](check-routes.txt) | 产品路由 13 条，无 `/api/v1`、`/mcp`、`/admin` 与知识库入口；禁用路径均 404。 |
| [check.txt](check.txt) | `./scripts/check.sh` exit 0：**610 passed + 53 passed**；ruff、compileall、check_no_flask、check_no_cloud 全过。 |
| [webchat.json](webchat.json) | 第 7 步路线/SSE 回归 **29/29** 全 true；chat 与 writing 分流未回归。 |
| `BRAND-EXTERNAL-LIST.md` 第 7 节 | 扫描允许的旧表/迁移夹具、上游 LocalAgent 参考副本、LangBot 助手文档、第 11 步 MCP、WeKnora 外部字段、旧遥测/旧 API 与产品自有 kb_core 已登记。 |

## 验收项对照

- **RAG/知识库入口删除**：`pkg/rag`、`pkg/vector`、`api/http/controller/groups/knowledge`、`api/http/service/knowledge.py` 已删除；`HTTPController` 不再 import/scan knowledge group；`api/application` 的知识库与 embedding/rerank 共享操作、插件权限 `knowledge.*`、Hooks 权限已删除。
- **Agent/Pipeline/Workflow 去知识库字段**：LocalAgent manifest 不再有 `knowledge-bases`/`retrieval-top-k`/`rerank-model`/`rerank-top-k` 与 `knowledge_bases`/`rerank` 权限；`config_schema` 不再识别知识库/重排选择器；ResourceBuilder/SessionRegistry/RunJournal/Preproc/Orchestrator/WorkflowBuilder/LegacyMigration 已清掉知识库槽位；产品写作工作流与已提交 `builtin/workflows/writing.json` 无 knowledge 字段。
- **workflow knowledge 节点**：`workflow/graph.py` 的 CATALOG、`steps.py` 的 API_STEPS/执行分支、`guide.py` 的节点说明、`workflow_catalog` 的相关 execution 项均已删除。
- **embedding/rerank 入口**：Agent 配置与权限无 embedding/rerank 选择；provider `/api/v1/provider/models/embedding`、`/rerank` 路由、application 对应 operation 与文档已删；LLM 模型路由保留。监控/遥测里的旧 `knowledge_base_id` 字段已从运行时参数与导出中删除，旧 DB 列保留作迁移历史。
- **产品知识能力保留**：`kb_core` 独立检索/问答/统计、`product/knowledge.py`、26 个 Host 工具未删；真实 `kb_search` 在真实 boot 中返回 3 条来源。
- **边界**：旧 0.0.109 生产未动；未打 fpk、未推镜像；第 11 步 MCP 服务端/客户端仍保留（`/mcp` 仍挂载于核心 HTTP，产品面未挂），按施工顺序下一清理。

## 独立复核

待独立复核结果补记到 `review.md`。
