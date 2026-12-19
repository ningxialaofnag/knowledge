# 知识中枢 · kb-next 交接单

更新时间：**2026-12-19 21:30**（产品版本 0.1.0-dev.1；第 10 步通过，标签 `handoff-lead-20261219-2130`）

## 当前状态

- **第 10 步通过（清退 LangBot 自带 RAG / 知识库 / embedding / rerank 入口）**：`pkg/rag`、`pkg/vector`、`api/http/controller/groups/knowledge`、`api/http/service/knowledge.py` 已删除；知识库 controller/service、application 的 knowledge/vector/parser/embedding/rerank 共享操作、Plugin Runtime 的 RAG/parser 调用与权限、NativeHostAPI 的 `retrieve_knowledge`/`invoke_rerank`、embedding/rerank 模型路由均已清退。
- **Agent/Pipeline/Workflow 去知识库字段**：LocalAgent manifest/config 与权限不再有 `knowledge-bases`/`retrieval-top-k`/`rerank-*`/`knowledge_bases`；`config_schema` 不再识别知识库/重排选择器；ResourceBuilder/SessionRegistry/RunJournal/Preproc/Orchestrator/WorkflowBuilder/LegacyMigration 去掉知识库槽位；`workflow` 的 `knowledge` 节点、`guide.py` 说明、`workflow_catalog` 相关项均已删除；`builtin/workflows/writing.json` 不带旧字段。
- **产品知识能力保留**：`kb_core` 独立检索/问答/统计、`product/knowledge.py`、26 个 Host 工具全部保留；真实 boot 中 `kb_search('网络安全等级保护', top_k=3)` 返回 3 条真实来源。
- `./scripts/check.sh` exit 0：**610 passed + 53 passed**；ruff、compileall、`check_no_flask`、`check_no_cloud` 全过。`tools/check_routes.py` exit 0（产品 13 条路由，无 `/api/v1`、`/mcp`、`/admin`、`/home/knowledge`，禁用路径均 404）；`tools/smoke_step10.py` 10/10；`tools/smoke_webchat.py` 29/29。
- 证据在 `docs/evidence/step-10/`；第 10 步独立复核结论见 `docs/evidence/step-10/review.md`。问题台账见 `docs/ISSUES.md`（S-252–S-254 及复核收口项）。
- 旧 `rag-stack` 0.0.109 仍在生产运行；本步未改旧业务代码/数据/服务/入口，未打 fpk，未推镜像。

## 本步交付（第 10 步）

| 项 | 结果 |
|---|---|
| 引擎删除 | `pkg/rag`、`pkg/vector` 整体删除；`core/app.py`、`build_app.py` 不再构造 `rag_mgr`/`rag_runtime_service`/`knowledge_service`/`vector_db_mgr`；旧表模型与 alembic 迁移保留（手册要求不删旧 DB 表）。 |
| 路由/API 清退 | 删除 knowledge controller group 与 service；`/api/v1/knowledge*`、`/home/knowledge` 真实 boot 404；删除 application 的 knowledge/vector/parser/embedding/rerank 操作与文档、`knowledge.*` 插件权限、embedding/rerank provider 模型路由；LLM 模型路由保留。 |
| Agent/Pipeline/Workflow | LocalAgent manifest/descriptor/config_schema、ResourceBuilder/SessionRegistry/RunJournal、Preproc/Orchestrator、WorkflowBuilder/Workflow graph/steps/guide、legacy config migration 去知识库字段；`pipeline.configure_local_agent` 明确 pop 旧 RAG 字段；产品 chat/writing 不再写空 `knowledge-bases`。 |
| 保留与登记 | 旧 DB 表/迁移、上游 LocalAgent 参考副本、LangBot 助手文档、第 11 步 MCPService 接线、WeKnora 外部字段、旧遥测/旧 API、旧 embedding/rerank 后端与 vdb 配置等允许残留，全部登记在 `docs/BRAND-EXTERNAL-LIST.md` 第 7 节。 |
| 测试/证据 | 新增 `tests/product/test_step10_retirement.py`（5 项）、`tools/check_routes.py`、`tools/smoke_step10.py`；重跑 `check.sh`、`smoke_webchat`；证据见 `docs/evidence/step-10/`。 |

## 本步实测修掉的缺陷

- **S-252**：清退后 LocalAgent/Pipeline/产品写作仍会写空 `knowledge-bases`（历史 Runner 还带 retrieval/rerank 字段），旧 Chat 迁移会把已清退字段带入新 Runner。已从 manifest、构造点、已提交写作工作流与 legacy 迁移中移除，`configure_local_agent` 显式 pop。
- **S-253**：删除引擎后，Plugin Runtime 的 vector/parser/knowledge 回调、NativeHostAPI 的知识库/重排方法、application 的 embedding/rerank 操作与模型路由仍指向已删服务。已删除调用面与权限；LLM 模型路由保留。
- **S-254**：旧监控/遥测仍带 `knowledge_base_id` 过滤与字段。已从 embedding 调用记录的运行时参数、导出与服务接口删除；旧 DB 列保留，旧 API 路由按 BRAND 第 7 节登记。
- 独立复核 5 条 low（F-1–F-5）已收口：补 BRAND 登记、删除旧监控 embedding-calls 路由/操作、登记旧模型后端/vdb/旧助手/旧测试夹具、清理陈旧测试夹具、在最后代码修改后重跑 smoke 证据。

## 当前已知 / 偏差

- 产品入口仍只挂 13 条产品路由；LangBot `/api/v1` 不挂载。核心 boot 仍会加载旧 HTTP 控制器，但知识库路由已全部删除，`/api/v1/knowledge*` 404。
- embedding/rerank 模型后端服务仍被 `build_app` 构造，模型管理内部类仍在，但已无产品路由、无 Agent 配置选择器、无 Host/插件 capability；按 BRAND 第 7 节留待第 12/13 步清理。LLM 模型管理保留。
- 旧 DB 表（`knowledge_bases`/`knowledge_base_files`/`knowledge_base_chunks`/`langbot_vectors` 及监控 embedding 表）未删；按手册只清入口，迁移历史保留。
- `native/localagent/**` 上游参考副本与 `assistant_skill_catalog/**` 文档仍含上游 knowledge 字样；产品运行不构建、不发布，已登记。SDK 的 `knowledge_retrieval`/`knowledge_bases` 契约字段保留，插件运行时默认禁用，待第 11 步与 SDK MCP 清理同口径评估。
- 第 11 步 MCP 服务端/客户端/`/mcp` 仍存在；`/mcp` 仅核心 HTTP 会挂载，产品入口不挂。按施工顺序下一步清退。
- 旧 `rag-stack` 0.0.109 生产未动；知识维护 worker 继续由旧 cron 运行（手册 10.0 范围边界）；未打 fpk、未推镜像。

## 下一步

**第 11 步：清退 LangBot MCP 服务端、客户端、界面与配置** —— 删除/停用 `MCPMount` 与 `/mcp` 端点、`pkg/api/mcp/`、资源 MCP 路由、MCP client loader 与 MCP 工具/权限/配置入口；`workflow tool` 不再有 `source=mcp`；保留产品 `kb_core` 资料/检索能力与 26 个 Host 工具。验收以 `docs/施工计划-第二步智能体改版.md` 与手册 v1.2 第 10.2 节为准。
