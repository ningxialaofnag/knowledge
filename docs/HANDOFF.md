# 知识中枢 · kb-next 交接单

更新时间：**2026-12-19 16:09**（产品版本 0.1.0-dev.1）

## 当前状态

- **第 4 步通过（知识同进程 + 线程化）**：产品核心启动即初始化 `kb_core`；
  `app.kb` 提供 `search()/answer()/stats()`，同步重活走有界线程池（默认 4）。
  检索、问答、统计、取原文直接读本地 LanceDB / BM25 / 图谱，不启 8766、不调 `/mcp`。
- 实测：`kb-api.service` 停掉、8766 无监听时，产品 `/api/search`、`/api/ask`、
  `/api/search/stats` 仍 200；冒烟拦截 `socket.socket.connect`，本地
  8765/8766 自调用 **0 次**。
- 回归：`./scripts/check.sh` 全绿 —— product/native **31 passed**、kb_core/legacy
  **51 passed**、ruff 全绿、`check_no_flask` 69 文件 0 违规、`check_no_cloud`
  77 个产品面文件 0 违规。
- 真查询（旧数据根副本，107122 块）：`网络安全等级保护` 返回 5 条，来源/片段可读，
  `/api/get` 取到 1200 字；`/api/ask` 因模型端口尚未注入走抽取式降级（第 13 步接模型）。
- 旧 `rag-stack` 0.0.109 仍在生产运行（8765 `status=ok`、8766 `health ok`、
  kb-app/kb-api/kb-gw 均 active）；旧仓库 `cf97146`、工作区干净；本步未改旧业务
  代码/数据/服务/入口，未打 fpk，未推镜像。

## 本步交付（第 4 步）

| 项 | 结果 |
|---|---|
| 产品知识服务 | `src/langbot/pkg/product/knowledge.py`：`KnowledgeService` + 有界 `ThreadPoolExecutor`；`search_ex/search/get/answer/search_stats/stats`；`aclose()` 先停池再释放 kb_core 资源 |
| 产品 API | `app.py` 新增 `/api/search`、`/api/search/stats`、`/api/get`、`/api/ask`、`/api/knowledge/stats`；`capabilities.knowledge=true`；`knowledge_ready` 进健康检查 |
| 同进程接线 | `BuildAppStage` 早于 LangBot 服务创建 `ap.kb`；`Application.shutdown()` 关闭；最小产品入口 `entry.py` 先 `settings.apply_to_env()` 再导入 app |
| 环境投影 | `ProductSettings.apply_to_env()` 写入 `KB_ROOT/KB_DATA_DIR/KB_SOURCES_DIR/KB_OUTPUT_DIR`；模型路径留给调用方（第 4 步只读复用旧 `rag-stack/models/`） |
| 资源释放 | `src/kb_core/resources.py`：退出时丢 BM25 内存索引、查询缓存、查询编码器引用与当前线程 LanceDB 连接 |
| 边界扫描 | `tools/check_no_flask.py`、`tools/check_no_cloud.py`；均加入 `scripts/check.sh` |
| 测试 | `tests/product/test_knowledge_service.py`（线程池/上限/关闭/无自调用）、`test_knowledge_api.py`（5 条 API 合同与错误口径）、kb_core 新增 ONNX 延迟导入回归 |
| 冒烟 | `tools/smoke_step4_knowledge.py`：真数据 root、直接 `app.kb.*` + HTTP、socket 自调用拦截 |
| 证据 | `docs/evidence/step-4/`：`STEP4.md`、`check.txt`、`smoke.json`、`core-http.txt`、`8766-stopped.txt`、`old-state.txt` |

## 本步实测修掉的缺陷

- **S-183**：`kb_core/wiki_engine.py` 函数内延迟导入仍是 `from embed_onnx import OnnxEncoder`；
  抽取脚本加延迟导入重写并重跑，新增假编码器回归测试。
- **S-184**：`tokenizers` 被解析到 1.0.0，API 移除 `enable_truncation/encode_batch`，真查询报错；
  已在 `pyproject.toml` 钉 `tokenizers>=0.20,<1.0`，`uv.lock` 锁到 0.23.3，真查询恢复。
  全局台账见 `rag-stack/docs/ISSUES.md`。

## 当前已知 / 偏差

- `kb_core.model_port` 仍为空；`/api/ask` 的 `mode=extractive` 是诚实降级，不是 LLM 综合。
  第 13 步注入 LangBot 模型桥后恢复。
- 第 4 步 `/api/ask` 只做知识问答；写作分流、资料提供区、`/api/ask_result` 在第 7 步接入。
- `BuildAppStage` 的 `ap.kb` 要等第 6 步产品入口切换到 LangBot boot 才实际执行；
  当前 `main.py` 仍是最小 Quart 核心。
- 真实检索使用旧数据根副本 `kb-next-dev/step-4-kb-root`；旧 `rag-stack/data` 未改。
  嵌入模型仍只读复用旧仓库 `models/`，未复制进 kb-next。
- 旧后台解析/向量化 worker 仍未迁入（第 3 步起登记）；`kb_ingest` 只落收件箱，
  回执如实说明 worker 未迁。
- 第 9 步的 11 个内置 Skill/8 套模板/规则/写 profile 原文件仍未迁；`skill_list`/
  `doc_template_*` 在文件未到前为空。`extlib` 仍不在清单，`writing.route` 降级为仅内部库。
- 旧 `/api/v1/*`、`/mcp` 仍只是未挂载，不是已清退；第 10/11 步在替代能力验证后删除。
- `check_no_cloud.py` 第 4 步只扫描产品面；第 12 步扩展到整棵导入图、管理端、云模型与市场入口。

## 下一步

**第 5 步**：接入 26 个 Host 工具；schema/结果/错误/进度口径统一；文件产物登记。
验收以 `docs/施工计划-第二步智能体改版.md` 与手册 v1.2 附录 A 为准。
