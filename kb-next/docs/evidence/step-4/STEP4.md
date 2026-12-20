# 第 4 步验收 · 知识内核同进程与线程化

日期：2026-12-19 16:09（Asia/Shanghai）
基准：`docs/施工计划-第二步智能体改版.md` v1.2、开发手册 v1.2 第 5.5/5.6 节

## 结论

**通过。** 产品核心 `create_app()` 启动即初始化 `kb_core`，`app.kb` 提供
`search()/answer()/stats()`；所有同步知识调用进入有界线程池（默认 4）。
检索、问答、统计、取原文都直接读本地 LanceDB / BM25 / 图谱文件，不启动
8766，不调用 `/mcp`，不向 8765/8766 发 HTTP 请求。

## 验收项与证据

| # | 验收 | 结果 | 证据 |
|---|---|---|---|
| 1 | 产品核心启动后 `ap.kb.search()/answer()` 直接返回 | `/healthz` `knowledge_ready=true`；`app.kb.search()` 返回 5 条；`app.kb.answer()` 返回 8 条证据 | `smoke.json`、`core-http.txt`、`core-healthz.json` |
| 2 | 停掉 8766 后检索/问答仍可用 | `kb-api.service` inactive、8766 无监听、curl 拒绝连接；产品 `/api/search`、`/api/ask`、`/api/search/stats` 仍 200 | `8766-stopped.txt`、`8766-stopped-*.json` |
| 3 | 一次知识调用不向 127.0.0.1:8765/8766 发请求 | 真实冒烟拦截 `socket.socket.connect`：0 次尝试；单测 `kb_search` 工具 0 次 | `smoke.json` 末项；`tests/product/test_knowledge_service.py` |
| 4 | 用测试数据根跑真实查询，检查来源/片段 | 查询「网络安全等级保护」命中 5 条；首条来源为旧库《2022河北新能源康保风电场网络安全等级保护测评审批及备案申请表.docx》；`/api/get` 取到 1200 字 | `smoke.json`、`core-search.json`、`core-get.json` |
| 5 | `check_no_flask.py`、`check_no_cloud.py` 通过 | 69 个 `kb_core` 文件 0 违规；77 个产品面文件无云/市场域名，首屏无上游品牌 | `check.txt` |
| 6 | 回归 | `./scripts/check.sh`：product/native 31 passed、kb_core/legacy 51 passed、ruff 全绿、两项边界扫描通过 | `check.txt` |

## 实现落点

- `src/langbot/pkg/product/knowledge.py`：`KnowledgeService`，有界
  `ThreadPoolExecutor(max_workers=4)`；`search_ex()/search()/get()/answer()/
  search_stats()/stats()` 全部经 `run_in_executor`；关闭时先 `shutdown`
  线程池，再调用 `kb_core.resources.release()`。
- `src/langbot/pkg/product/app.py`：启动即创建/启动服务并挂到 `app.kb` 与
  `app.extensions['kb']`；新增 `/api/search`、`/api/search/stats`、`/api/get`、
  `/api/ask`、`/api/knowledge/stats`；`/api/product/status` 的
  `capabilities.knowledge=true`；`after_serving` 关闭服务。
- `src/langbot/pkg/product/entry.py`：先 `settings.apply_to_env()`，再导入产品
  app，保证 `kb_core.config` 首次导入时拿到正确路径。
- `src/langbot/pkg/core/stages/build_app.py`：`BuildAppStage` 早期初始化
  `ap.kb`；`src/langbot/pkg/core/app.py` 在 `shutdown()` 关闭它，供第 6 步同进程
  Runner 复用。
- `src/kb_core/resources.py`：退出时丢弃 BM25 内存索引、查询缓存、查询编码器与
  当前线程 LanceDB 连接引用。
- `tools/check_no_cloud.py`：第 4 步先锁定运行中的产品面；完整导入图/管理端/
  云模型/市场入口的扫描在第 12 步扩展。

## 实测暴露并当场修复的缺陷

1. **S-183** `kb_core/wiki_engine.py` 的函数内延迟导入仍是旧名
   `from embed_onnx import OnnxEncoder`；无 torch 的 kb-next venv 走 ONNX 分支会
   `ModuleNotFoundError`。修法：抽取脚本增加延迟导入重写并重跑；
   `tests/kb_core/test_import_boundaries.py` 用假编码器走通
   `get_model()` 的 ONNX 分支。
2. **S-184** `tokenizers` 自动解析到 1.0.0，API 移除
   `enable_truncation/encode_batch`，真实查询报
   `AttributeError: 'tokenizers.Tokenizer' object has no attribute 'enable_truncation'`。
   修法：kb-next 依赖钉 `tokenizers>=0.20,<1.0`（`uv.lock` 0.23.3）；真查询恢复。

## 边界与未做

- **模型调用未注入**：`kb_core.model_port` 仍为空，`/api/ask` 走抽取式降级
  （`mode=extractive`），不冒充 LLM 综合；第 13 步接 LangBot 模型桥后恢复。
- `/api/ask` 第 4 步只做知识问答，不接写作分流与资料提供区；第 7 步接入。
- 真实检索用的是旧数据根的**副本**
  `/vol2/@appdata/trim.knowledgehub/kb-next-dev/step-4-kb-root`；旧
  `rag-stack/data` 未改。嵌入模型仍只读复用旧仓库 `models/`，未复制进 kb-next。
- 旧 8766 只在验收窗口临时停掉并已恢复（`kb-api active`、`/health ok`）；旧
  8765 仍为 0.0.109、`status=ok`；旧仓库仍 `cf97146`、工作区干净。
- `BuildAppStage` 的 `ap.kb` 在最小产品入口（`main.py`）走 LangBot boot 时才会
  实际执行；第 6 步接入原生 Runner 时按此复用。
- 未打 fpk、未推镜像、未改旧业务代码/数据/服务/入口。
