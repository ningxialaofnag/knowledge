# 知识中枢 · kb-next 交接单

更新时间：**2026-12-20 12:35**（产品版本 0.1.0-dev.1；第 17A/17B 设置六节独立复核 **pass** 并收尾；下一步第 18 步扩展中心）

## 当前状态

- **用户变更（优先）**：旧智能体整体停用；**不做旧微信 `token.json` 登录态迁移**，新版重新扫码；文件管理（第三步）按用户要求暂缓；知识图谱保持深色、只迁移数据接入，不做样式改版。
- **环境（2026-12-20）**：原六块 8T 盘组成的 `/vol1` 因 sdd/ata5 ICRC/Scsi parity 报错与整机挂死，已由用户关机拔除；现系统、`/vol2`、开发与生产 `8765` 都在 sdb 单盘上，`/vol1` 不存在。开发不要引用 `/vol1`，重载测试一次只开一类。
- **第 16 步用户壳落地**：Quart 产品壳提供智能写作、知识概览、语义检索、只读文档库、知识页读数、深色知识星图、评估优化（基础口径）、系统设置六个知识节；旧 `/agent` 302 到 `/writing`；`/admin/`、`/api/v1`、`/mcp`、`/api/im/*`、`/api/update/*` 继续 404。
- **用户壳包**：新增 `src/langbot/pkg/product/web_user/`（shell/knowledge/graph/materials 路由 + prefix/template 工具）。模板与静态资源在 `src/langbot/templates_user/`、`src/langbot/static_user/`；星图复用旧 `universe` 深色页，写作页复用旧 `agent.html` 并移除技能导入入口。
- **产品入口（手册 3.3）**：`main.py` 先装配 `KB_*`/`LANGBOT_DATA_ROOT`/`API__HOST/PORT`，再调用 `langbot.__main__.main()`；完整 boot 在 `BuildAppStage` 注册同一套用户壳。开发启动门禁只检查核心运行时依赖（可选渠道依赖不拖垮主站）。
- **知识能力**：`KnowledgeService` 新增 `overview()`/`inventory()`/`kpages()`/`graph()`，用户壳检索/问答/文档/知识页/主题/图谱统计走同一线程池；不启 8766、不调用 MCP、无 HTTP 自调用。
- **第 17 步设置六节（已复核 pass）**：系统设置新增“智能体”六节——模型、对话助手、渠道、流程与角色、插件与 Skill、权限与出站；模型/渠道复用第 13/15 步产品 API，对话助手新增固定 chat Agent 读写/测试，流程角色复用固定五步骨架，权限复用 policy；设置写操作加 local-service 审计；扩展安装/启停/角色挂接留第 18 步，不假称可安装。
- **复核修复（已复验）**：独立复核 `needs_revision` 的 B1/B2/H1/H2 与 M1–M7、L1–L5 已修：写作页消费 `text`/`role_progress`；前缀只留服务端改写；写作分支读会话资料；移除聊天页技能选择/导入；`/api/config` 读也白名单；docx 无 mammoth 降级；上传上限 30MB；完整 boot 补 product/status/about/404/安全头/关 CORS；未知 `?page=` 显式暂缓页；设置补“采集与同步”说明。证据 `docs/evidence/step-16-rework/`，台账 S-322–S-337。
- **设置知识节**：`product/knowledge_settings.py` 读写 `data/config/system.json` 里的知识侧白名单字段；拒绝 `ai.model`、模型密钥等智能体字段；模型/渠道/流程/扩展六节留到第 17/18 步。
- **路由地图**：`docs/ROUTE-MAP.md` 覆盖旧站 197 个路径+方法行，逐条写明保留/替换/删除/迁入设置/暂缓；`docs/legacy-routes.json` 是机器清单，`scripts/map_routes.py` 可重建。**71 条暂缓**（文件管理第三步、目录同步、外部采集、旧对话同步、运行环境、旧知识管理页等），不是隐藏 404。
- **旧系统**：`rag-stack` 0.0.109 仍运行，未改业务代码/数据/服务；8765/8767 仍在；生产入口切换、飞牛桌面另机验收、关直连 8765、停旧智能体/旧桥归第 20 步用户确认。未打 fpk、未推镜像。

## 本步验证（复核修复后，2026-12-20 11:15）

- `tools/smoke_step16.py`：真实 LangBot boot + Quart test client，**44/44 checks pass**（`docs/evidence/step-16-rework/smoke_step16.json`）。
- 定向（test_step16_user_shell + test_dev_core + test_webchat）**36 passed**；覆盖写作事件、前缀、写作资料区、配置白名单、docx 降级、上传上限、安全头/404/产品契约。
- `./scripts/check.sh` EXIT=0：**715 passed + 54 passed**（`docs/evidence/step-16-rework/check.log`）。
- UI 巡检：`matrix.py` 与 `audit.py` 覆盖 320/390/768/1024/1440 × 14 个页面，**各 70 项 `FAIL: 0`**；审计注入 `text`/`role_progress` 事件并断言可见，含 `settings-dirsync` 与“入口暂缓”页；证据在 `docs/evidence/step-16-rework/`。
- 真实网关：临时 unix socket 网关（prefix `/app/trim.knowledgehub`，上游 dev 18765）下 `/writing` 返回 `/app/trim.knowledgehub/api/chat/stream`、`/api/chat/session` 200、`universe.js` 返回同前缀 API，无双重前缀。
- 产品入口真实启动：`main.py --profile dev --port 18766`、`kbp.sh up` 均健康；`/admin/`、`/api/v1` 404。生产 `8765` 仍是旧 `rag-stack 0.0.109`，本步未切换。
- 独立复核：首轮 `docs/evidence/step-16/review.md` 为 needs_revision；第 2 轮 `docs/evidence/step-16/review-2.md` 为 **pass**（4 low 已收尾或记录）。

## 第 17 步验证（设置六节，独立复核 pass + 收尾）

- `tools/smoke_settings.py`：真实 boot 临时根，**28/28 checks pass**（`docs/evidence/step-17b/smoke.json`）：schema/策略/模型 provider（密钥不回显）/模型/默认模型/对话助手读写与校验/渠道与入站/流程角色读写与还原/扩展只读清单/`/admin/` 与 `/api/v1` 404。
- 定向回归：`test_step13_models.py`、`test_step15_channels.py`、`test_step12b_settings.py` 共 **39 passed**。
- `./scripts/check.sh` EXIT=0：**715 passed + 54 passed**（`docs/evidence/step-17b/check.log`）。
- UI：`matrix.py` 与 `audit.py` 覆盖 320/390/768/1024/1440 × 20 页（含六个智能体节），**各 100 项 `FAIL: 0`**（`docs/evidence/step-17b/`）。
- 浏览器交互：dev 根临时创建 Provider/模型后能保存/清理；保存/还原对话助手提示词；5 个写作角色可读写；12 个已装 Skill 可见；权限与出站保存成功；console error 0。
- 独立复核 **pass**（`docs/evidence/step-17b/review.md`：blocker 0 / high 0 / medium 2 / low 5）；7 项收尾已修（M1 补 8 项单测进 check.sh、M2 扩展 schema 改只读、L1–L5），台账 S-344–S-350。收尾复验：smoke 28/28、check **723+54** EXIT=0、UI 各 100 项 FAIL:0、`/runs` 200、未知字段 PUT 400、hashchange 通过。
- 仍未做：第 18 步扩展中心真实安装/启停/角色挂接；真实微信扫码与生产切换仍归第 20 步。

## 本步交付

| 项 | 结果 |
|---|---|
| 用户壳 | `web_user/routes_shell.py`、`routes_knowledge.py`、`routes_graph.py`、`routes_materials.py`；`templates_user/main.html`、`agent.html`；`static_user/**` |
| 产品入口 | `product/entry.py` 调完整 LangBot boot；`core/stages/build_app.py` 注册用户壳；`core/bootutils/deps.py` 只门禁核心依赖 |
| 知识设置 | `product/knowledge_settings.py`；`/api/config` GET/POST；`/api/settings/status` |
| 设置六节 | `product/settings/{chat_agent,workflow,extensions}_api.py`、`audit.py`、`templates_user/main.html`、`static_user/ui-v2/settings-agent.js`；智能体六节与写审计 |
| 知识服务 | `KnowledgeService.overview()/inventory()/kpages()/graph()`；`routes_knowledge.py` 检索/问答/文档/知识页/主题/评估 |
| 星图 | 旧 `universe` 静态页 + `nebula_data`/`nebula_tree`/`nebula_layout` 适配 `kb_core`；`/api/nebula*` |
| 写作页 | `/writing`（旧 `/agent` 302）；旧 `agent.html` 去掉技能导入；资料区兼容 `/api/agent/materials*` |
| 路由地图 | `docs/ROUTE-MAP.md`（197 行）、`docs/legacy-routes.json`、`scripts/map_routes.py` |
| 测试/巡检 | `tests/product/test_step16_user_shell.py`、`tools/smoke_step16.py`、`tools/ui/{matrix,audit}.py`、`docs/evidence/step-16/` |
| 缺陷台账 | S-313–S-350（第 16 步复核、第 17A/17B 设置六节与复核收尾） |

## 已知 / 偏差（不藏）

- **文件管理第三步**：按用户要求暂缓；文档库只读，上传/目录树/新建改名移动删除/查重/入库触发未迁入（见 `ROUTE-MAP` 中“暂缓”逐条）。
- **其他暂缓**：目录同步、外部采集、旧对话记录同步、运行环境页、完整评估器与图谱节点详情未迁入；本步只做用户壳核心与基础评估口径，不冒充完整知识管理后台。
- **飞牛入口**：本步验证了网关代码与前缀改写；实际从另一台电脑经飞牛桌面访问、关直连 8765、systemd/网关生产单元按计划在用户确认后的第 20 步执行。
- **第 17 步**：智能体六节（模型/对话助手/渠道/流程与角色/插件与 Skill/权限与出站）已接入并通过独立复核；旧模型/技能写/手机配对入口已移除。
- **真实微信扫码与收发**：仍在第 20 步切换窗口。
- **检索模型路径**：本步不会复制/生成向量模型；真实检索需要 `KB_ONNX_MODEL` / `KB_MODEL_PATH` 指向只读模型文件（当前在旧仓库 `rag-stack/models/` 下）。未设置时 `/api/search` 会诚实返回 503（UI 巡检会报 console error），设置后 200；生产切换时在部署配置里补齐。
- **独立复核**：第 16 步第 2 轮 **pass**（0 blocker/0 high/0 medium/4 low，见 `docs/evidence/step-16/review-2.md`）。第 17A/17B **pass**（0 blocker/0 high/2 medium/5 low，见 `docs/evidence/step-17b/review.md`）；2 medium/5 low 已收尾，见 S-344–S-350。
- **第 17 步已知边界**：扩展中心真实安装/升级/启停/角色挂接在第 18 步；设置页扩展节只读已装清单；插件运行时在 dev 默认关闭，UI 如实提示。
- **硬件**：sdd/ata5 已随六块 8T 盘拔除；当前无 `/vol1`。若后续要恢复大容量数据盘，另起维护窗口，不与开发验收混跑。

## 下一步

进入 **第 18 步：扩展中心**（内置核心扩展 + 静态目录 + GitHub/Gitee Release + 本地 `.lbpkg` 安装/升级/启停/卸载/角色挂接；许可/兼容/权限检查；坏包/缺许可/不兼容被拒；无市场后台）。证据存 `docs/evidence/step-18/`，完成后独立复核。
