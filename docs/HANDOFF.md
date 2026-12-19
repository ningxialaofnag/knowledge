# 知识中枢 · kb-next 交接单

更新时间：**2026-12-20 01:30**（产品版本 0.1.0-dev.1；第 16 步施工完成，待独立复核；标签提交后补）

## 当前状态

- **用户变更（优先）**：旧智能体整体停用；**不做旧微信 `token.json` 登录态迁移**，新版重新扫码；文件管理（第三步）按用户要求暂缓；知识图谱保持深色、只迁移数据接入，不做样式改版。
- **第 16 步用户壳落地**：Quart 产品壳提供智能写作、知识概览、语义检索、只读文档库、知识页读数、深色知识星图、评估优化（基础口径）、系统设置五个知识节；旧 `/agent` 302 到 `/writing`；`/admin/`、`/api/v1`、`/mcp`、`/api/im/*`、`/api/update/*` 继续 404。
- **用户壳包**：新增 `src/langbot/pkg/product/web_user/`（shell/knowledge/graph/materials 路由 + prefix/template 工具）。模板与静态资源在 `src/langbot/templates_user/`、`src/langbot/static_user/`；星图复用旧 `universe` 深色页，写作页复用旧 `agent.html` 并移除技能导入入口。
- **产品入口（手册 3.3）**：`main.py` 先装配 `KB_*`/`LANGBOT_DATA_ROOT`/`API__HOST/PORT`，再调用 `langbot.__main__.main()`；完整 boot 在 `BuildAppStage` 注册同一套用户壳。开发启动门禁只检查核心运行时依赖（可选渠道依赖不拖垮主站）。
- **知识能力**：`KnowledgeService` 新增 `overview()`/`inventory()`/`kpages()`/`graph()`，用户壳检索/问答/文档/知识页/主题/图谱统计走同一线程池；不启 8766、不调用 MCP、无 HTTP 自调用。
- **设置知识节**：`product/knowledge_settings.py` 读写 `data/config/system.json` 里的知识侧白名单字段；拒绝 `ai.model`、模型密钥等智能体字段；模型/渠道/流程/扩展六节留到第 17/18 步。
- **路由地图**：`docs/ROUTE-MAP.md` 覆盖旧站 197 个路径+方法行，逐条写明保留/替换/删除/迁入设置/暂缓；`docs/legacy-routes.json` 是机器清单，`scripts/map_routes.py` 可重建。**71 条暂缓**（文件管理第三步、目录同步、外部采集、旧对话同步、运行环境、旧知识管理页等），不是隐藏 404。
- **旧系统**：`rag-stack` 0.0.109 仍运行，未改业务代码/数据/服务；8765/8767 仍在；生产入口切换、飞牛桌面另机验收、关直连 8765、停旧智能体/旧桥归第 20 步用户确认。未打 fpk、未推镜像。

## 本步验证（施工自测）

- `tools/smoke_step16.py`：真实 LangBot boot + Quart test client，**33/33 checks pass**（见 `docs/evidence/step-16/smoke.json`）。
- 定向 `tests/product/test_step16_user_shell.py` 等 **40 passed**；用户壳单测覆盖首页/写作页/旧 agent 302/知识接口/资料区/技能只读/知识参数白名单/前缀改写/静态资源。
- `./scripts/check.sh` EXIT=0：**711 passed + 54 passed**（完整 boot 入口、用户壳、知识页/评估与 gateway 适配后最终重跑；`docs/evidence/step-16/check.txt`）。
- UI 巡检：`matrix.py` 与 `audit.py` 覆盖 320/390/768/1024/1440 × 12 个页面，**各 60 项 `FAIL: 0`**；有模型路径的 dev 服务下搜索 `503` 已排除（首次巡检仅因未设 `KB_ONNX_MODEL`）；矩阵/审计日志与 10 张关键截图在 `docs/evidence/step-16/`。
- 产品入口真实启动：`main.py --profile dev --port 18766`，`/healthz` 200、`/`、`/writing`、`/api/chat/sessions` 200；`/admin/`、`/api/v1` 404。`./scripts/kbp.sh up` 启动成功、`/`/`/api/chat/sessions` 200、`down` 正常。
- 网关：`tests/product/test_gateway.py` 通过，验证 Unix socket → 127.0.0.1、`/app/trim.knowledgehub` 前缀转发与 `/admin` 404；飞牛桌面另机验收仍在第 20 步。

## 本步交付

| 项 | 结果 |
|---|---|
| 用户壳 | `web_user/routes_shell.py`、`routes_knowledge.py`、`routes_graph.py`、`routes_materials.py`；`templates_user/main.html`、`agent.html`；`static_user/**` |
| 产品入口 | `product/entry.py` 调完整 LangBot boot；`core/stages/build_app.py` 注册用户壳；`core/bootutils/deps.py` 只门禁核心依赖 |
| 知识设置 | `product/knowledge_settings.py`；`/api/config` GET/POST；`/api/settings/status` |
| 知识服务 | `KnowledgeService.overview()/inventory()/kpages()/graph()`；`routes_knowledge.py` 检索/问答/文档/知识页/主题/评估 |
| 星图 | 旧 `universe` 静态页 + `nebula_data`/`nebula_tree`/`nebula_layout` 适配 `kb_core`；`/api/nebula*` |
| 写作页 | `/writing`（旧 `/agent` 302）；旧 `agent.html` 去掉技能导入；资料区兼容 `/api/agent/materials*` |
| 路由地图 | `docs/ROUTE-MAP.md`（197 行）、`docs/legacy-routes.json`、`scripts/map_routes.py` |
| 测试/巡检 | `tests/product/test_step16_user_shell.py`、`tools/smoke_step16.py`、`tools/ui/{matrix,audit}.py`、`docs/evidence/step-16/` |
| 缺陷台账 | S-313–S-321（入口、依赖门禁、静态、配置校验、写作页资源、侧栏样式、冒烟污染、网关/启停等待） |

## 已知 / 偏差（不藏）

- **文件管理第三步**：按用户要求暂缓；文档库只读，上传/目录树/新建改名移动删除/查重/入库触发未迁入（见 `ROUTE-MAP` 中“暂缓”逐条）。
- **其他暂缓**：目录同步、外部采集、旧对话记录同步、运行环境页、完整评估器与图谱节点详情未迁入；本步只做用户壳核心与基础评估口径，不冒充完整知识管理后台。
- **飞牛入口**：本步验证了网关代码与前缀改写；实际从另一台电脑经飞牛桌面访问、关直连 8765、systemd/网关生产单元按计划在用户确认后的第 20 步执行。
- **第 17 步**：智能体六节（模型/对话助手/渠道/流程与角色/插件与 Skill/权限与出站）尚未接；旧模型/技能写/手机配对入口已移除。
- **真实微信扫码与收发**：仍在第 20 步切换窗口。
- **检索模型路径**：本步不会复制/生成向量模型；真实检索需要 `KB_ONNX_MODEL` / `KB_MODEL_PATH` 指向只读模型文件（当前在旧仓库 `rag-stack/models/` 下）。未设置时 `/api/search` 会诚实返回 503（UI 巡检会报 console error），设置后 200；生产切换时在部署配置里补齐。
- **独立复核**：第 16 步尚未给出独立复核结论（本交接单不声称 pass）。

## 下一步

等独立复核；通过后进入 **第 17 步：管理端/系统设置六节（17A/17B）**。复核若指出缺口，先按第 16 步范围修复，不在第 17 步偷偷补。
