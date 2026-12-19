# 知识中枢 · kb-next 交接单

更新时间：**2026-12-19 15:58**（产品版本 0.1.0-dev.1）

## 当前状态

- **第 3 步 V3 通过**：`kb_core` 已从旧 `rag-stack` 抽离，纯知识内核无 Flask/Quart/LangBot（68 个 `.py`，其中 54 个为映射生成文件）；26 个内置工具注册齐全。
- V3：`tests/kb_core tests/legacy` **50 passed**；`tools/check_no_flask.py` 扫描 68 个文件 **0 违规**；`./scripts/check.sh` 全绿（product/native 16 + kb_core/legacy 50）。
- 第 2 步仍成立：`kb-next` 可启动；LangBot v4.12.3 源/SDK/LocalAgent/许可已导入；`/admin`、`/api/v1/knowledge*`、`/mcp` 仍未挂载。
- 旧 `rag-stack` 0.0.109 仍在生产运行（`/api/health status=ok`）；本步未改旧业务代码/数据/服务/入口，未打 fpk，未推镜像。

## 本步交付（第 3 步）

| 项 | 结果 |
|---|---|
| 抽取范围 | 检索（hybrid_search/BM25/embedding/wiki_engine）、问答、统计、写作门禁/规格/路由/修订/打包、资料、Skills、Profile、Delivery、知识读取、26 个工具 |
| 入口/适配 | `kb_core/config.py`（`CODE_ROOT`/`KB_ROOT`/`KB_DATA_ROOT`/`KB_OUTPUT_ROOT` 分离）、`model_port.py`（注入式同步模型端口）、`stats.py`、`ingest.py`、`workflow_config.py`（只读旧 ask 配置） |
| 模型端口 | `llm_client.*` 调用点全部改到 `kb_core.model_port.*`；不再读旧 `models.json`、不 import `model_manager`/`config_manager` |
| 资料归口 | `materials.add_file` 只接收 `artifact_id` + 解析文本，不复制上传文件字节；缺少 `artifact_id` 直接拒绝（旧 bytes 入口已移除） |
| Codemod | `scripts/extract_kb_core.py` 可重复执行；自动改导入/`config` 属性/路径/模型端口，末尾跑 `ruff --fix` |
| 边界扫描 | `tools/check_no_flask.py`：AST 查 Flask/Quart/LangBot/旧模型管理器导入，另查 8765/8766/`/mcp` 自调用字符串 |
| V3 | `docs/evidence/step-3/v3.txt`：50 passed；`boundary.txt`：68 文件 0 违规；`tools.txt`：26 个工具名；`check-sh.txt`：V1 全绿 |
| 旧版 | `docs/evidence/step-3/old-state.txt`：0.0.109 `status=ok`，旧仓库 `cf97146`、工作区干净 |

## 当前已知 / 偏差

- 旧后台解析/向量化 worker 不在第 3 步迁移范围（手册 5.3/10.0）；`kb_ingest` 只写入知识收件箱并登记待入库，工具回执如实说明 worker 尚未迁入。第 4/5 步接产品后台任务时再补。
- 11 个内置 Skill、用户 Skill、8 套模板、规则与写 profile 的原文件迁移属于第 9 步；本步只建立读取接口与 `builtin/` 目标路径（`skill_list`/`doc_template_*` 在未迁文件前为空）。
- 旧嵌入模型文件（`rag-stack/models/`）未复制进 kb-next。第 4 步做真实检索联调前，把 `KB_MODEL_PATH`/`KB_ONNX_MODEL` 指向实际模型目录；旧仓库模型可先只读复用，索引不迁移/不重算。
- 外部采集库 `extlib` 不在第 3 步清单；`writing.route` 在 extlib 不存在时按旧逻辑降级为仅内部库，不编造。
- 旧 `/api/v1/*`、`/mcp` 仍只是"未挂载"，不是已清退；第 10/11 步在替代能力验证后再删除 LangBot 自带实现。

## 下一步

**第 4 步**：`kb_core` 同进程初始化；`KnowledgeService` 线程化（统一 `asyncio.to_thread`/有界池）；检索、问答、统计不启 8766 或 MCP；停 8766 后仍可用；补无 8765/8766 自调用断言。详细验收以 `docs/施工计划-第二步智能体改版.md` 与手册 v1.2 第 5 章为准。
