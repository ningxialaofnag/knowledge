# 旧系统路由去向地图（第 1 步初稿）

> 生成日期：2026-12-19　｜　基线：rag-stack 0.0.109（app.py + 实际注册蓝图）
> 本表是**第 1 步初稿**，不是第 16 步的最终迁移清单。第 16 步迁移前必须重新生成并逐条复核。
> 机器可读清单：`docs/evidence/step-01/routes.json`；生成器：`kb-next-step0/tools/route_map.py`。

## 1. 口径与数量（方案核对的第一个差异）

v1.2 手册与施工计划写作「旧 app.py 的 125 个路由」。实测：

- `app.py` 内 `@app.*` 路由装饰器：**125** 个（与手册的 125 相同）；按路径+方法展开是 **126** 行（`/api/ingest/trigger` 同时挂 GET/POST 两个方法）；
- 另在 `app.py` 注册的蓝图：**71** 个路由装饰器（71 行；每个一条方法），其中 `agent/web.py` 25、`extlib/web_ext.py` 20、`mobile_pair.py` 7、`conv_sync.py` 5、`mcp_http.py` 5、`env_web.py` 5、`update_web.py` 4；
- 因此旧 8765 主站实际是 **196** 个路由装饰器 / **197** 个路径+方法行，不是 125 个；`/agent` 与 `/api/chat/*` 本身就在蓝图中，不在 `app.py` 的 125 个里；
- 旧 8766 `api_server.py` 另有 **5** 条独立检索 API；不在主站路由表内，随 8766 退役；
- `graph_server.py` / `unified_server.py` 在本基线未运行，不列入 8765 主站路由。

**处置汇总（主站 197 个路径+方法行）：**

| 处置 | 数量 | 含义 |
|---|---:|---|
| 保留 | 100 | 路径/功能进入新产品用户壳或新服务；内部可能换实现 |
| 替换 | 14 | 旧功能由新对话/写作/产品 API 实现，旧路径不承诺保留 |
| 迁入设置 | 62 | 旧入口不再独立存在，功能归入系统设置·智能体/知识设置 |
| 删除 | 21 | 按计划清退，不进入新产品 |

**按模块（装饰器 / 路径+方法行）：** `app.py` 125/126；`agent/web.py` 25/25；`mobile_pair.py` 7/7；`conv_sync.py` 5/5；`update_web.py` 4/4；`mcp_http.py` 5/5；`web_ext.py` 20/20；`env_web.py` 5/5

## 2. 全量路由（197 个路径+方法行）

新位置缩写：`product/web_user/...` = `src/langbot/pkg/product/web_user/...`（开发手册 12.1 的新建目录）；`routes_agent.py` 为第 7/16 步拟新增，名称在动工前复核。

| # | 来源 | 旧路径 | 方法 | 类型 | 功能组 | 处置 | 新处理位置 | 备注 |
|---:|---|---|---|---|---|---|---|---|
| 1 | app.py:326 | `/` | GET | 页面 | 外壳/健康 | 保留 | product/web_user/routes_shell.py | 用户壳首页 |
| 2 | app.py:339 | `/neural` | GET | 页面 | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 神经图总览；深色图谱样式调整暂缓 |
| 3 | app.py:349 | `/api/neural` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱数据接口；深色图谱保持 |
| 4 | app.py:363 | `/nebula` | GET | 页面 | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱页；mock 保留 302，样式调整暂缓 |
| 5 | app.py:377 | `/nebula/universe/` | GET | 页面 | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱页；mock 保留 302，样式调整暂缓 |
| 6 | app.py:391 | `/nebula/universe/<path:fn>` | GET | 资源 | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 星图静态资源 |
| 7 | app.py:400 | `/nebula/mock` | GET | 页面 | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱页；mock 保留 302，样式调整暂缓 |
| 8 | app.py:414 | `/nebula/nexus` | GET | 页面 | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱页；mock 保留 302，样式调整暂缓 |
| 9 | app.py:455 | `/api/nebula.js` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱数据接口；深色图谱保持 |
| 10 | app.py:477 | `/api/nebula` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱数据接口；深色图谱保持 |
| 11 | app.py:491 | `/api/nebula/meta` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱数据接口；深色图谱保持 |
| 12 | app.py:510 | `/api/nebula/search` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱数据接口；深色图谱保持 |
| 13 | app.py:526 | `/api/nebula/tree` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱数据接口；深色图谱保持 |
| 14 | app.py:544 | `/api/nebula/list` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱数据接口；深色图谱保持 |
| 15 | app.py:567 | `/api/nebula/doc` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱数据接口；深色图谱保持 |
| 16 | app.py:581 | `/api/nebula/detail` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱数据接口；深色图谱保持 |
| 17 | app.py:600 | `/api/nebula/entity` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱数据接口；深色图谱保持 |
| 18 | app.py:612 | `/api/nebula/doc/view` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱数据接口；深色图谱保持 |
| 19 | app.py:656 | `/nebula/data/tree.json` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 旧星云数据接口兼容别名 |
| 20 | app.py:661 | `/nebula/data/list` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 旧星云数据接口兼容别名 |
| 21 | app.py:666 | `/nebula/data/detail` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 旧星云数据接口兼容别名 |
| 22 | app.py:671 | `/nebula/data/entity` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 旧星云数据接口兼容别名 |
| 23 | app.py:676 | `/nebula/data/graph.json` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 旧星云数据接口兼容别名 |
| 24 | app.py:681 | `/nebula/data/doc` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 旧星云数据接口兼容别名 |
| 25 | app.py:686 | `/nebula/data/view` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 旧星云数据接口兼容别名 |
| 26 | app.py:691 | `/nebula/data/relations.json` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 旧星云数据接口兼容别名 |
| 27 | app.py:698 | `/nebula/tree` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 旧星云页面接口兼容别名 |
| 28 | app.py:703 | `/nebula/list` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 旧星云页面接口兼容别名 |
| 29 | app.py:708 | `/nebula/detail` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 旧星云页面接口兼容别名 |
| 30 | app.py:713 | `/nebula/entity` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 旧星云页面接口兼容别名 |
| 31 | app.py:718 | `/nebula/graph` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 旧星云页面接口兼容别名 |
| 32 | app.py:723 | `/nebula/doc` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 旧星云页面接口兼容别名 |
| 33 | app.py:728 | `/nebula/view` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 旧星云页面接口兼容别名 |
| 34 | app.py:733 | `/api/nebula/relations` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱数据接口；深色图谱保持 |
| 35 | app.py:744 | `/manifest.webmanifest` | GET | 资源 | 外壳/健康 | 保留 | product/web_user/routes_shell.py | 静态/PWA/打赏资源 |
| 36 | app.py:821 | `/health` | GET | API | 外壳/健康 | 保留 | product/web_user/routes_shell.py | 健康检查；新产品同时提供 /healthz |
| 37 | app.py:821 | `/api/health` | GET | API | 外壳/健康 | 保留 | product/web_user/routes_shell.py | 健康检查；新产品同时提供 /healthz |
| 38 | app.py:867 | `/api/about` | GET | API | 外壳/健康 | 保留 | product/web_user/routes_shell.py | 版本/版权接口 |
| 39 | app.py:887 | `/api/version` | GET | API | 外壳/健康 | 保留 | product/web_user/routes_shell.py | 版本/版权接口 |
| 40 | app.py:899 | `/api/stats` | GET | API | 外壳/健康 | 保留 | product/web_user/routes_shell.py | 知识概览统计 |
| 41 | app.py:904 | `/api/graph` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱数据接口 |
| 42 | app.py:922 | `/api/writing/run` | POST | API | 智能体对话 | 替换 | product/web_user/routes_agent.py（拟新增） | 新产品写作 Workflow / 交付记录 API |
| 43 | app.py:965 | `/api/writing/last` | GET | API | 智能体对话 | 替换 | product/web_user/routes_agent.py（拟新增） | 新产品写作 Workflow / 交付记录 API |
| 44 | app.py:971 | `/api/writing/runs/<run_id>` | GET | API | 智能体对话 | 替换 | product/web_user/routes_agent.py（拟新增） | 新产品写作 Workflow / 交付记录 API |
| 45 | app.py:996 | `/api/dl` | GET | API | 文档/文件 | 替换 | product/web_user/routes_files.py | ArtifactService 统一下载/预览；SSE file 事件带 artifact_id |
| 46 | app.py:1030 | `/api/out` | GET | API | 文档/文件 | 替换 | product/web_user/routes_files.py | ArtifactService 统一下载/预览；SSE file 事件带 artifact_id |
| 47 | app.py:1277 | `/api/ask_result` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识问答保留；写作意图按第 7 步走新对话/写作路由 |
| 48 | app.py:1294 | `/api/ask` | POST | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识问答保留；写作意图按第 7 步走新对话/写作路由 |
| 49 | app.py:1366 | `/api/agent/materials` | GET | API | 材料/写作 | 保留 | product/web_user/routes_materials.py | 资料/素材/成稿库；旧路径兼容，内部换新资料服务 |
| 50 | app.py:1376 | `/api/agent/materials/text` | POST | API | 材料/写作 | 保留 | product/web_user/routes_materials.py | 资料/素材/成稿库；旧路径兼容，内部换新资料服务 |
| 51 | app.py:1398 | `/api/agent/materials/upload` | POST | API | 材料/写作 | 保留 | product/web_user/routes_materials.py | 资料/素材/成稿库；旧路径兼容，内部换新资料服务 |
| 52 | app.py:1422 | `/api/agent/materials/remove` | POST | API | 材料/写作 | 保留 | product/web_user/routes_materials.py | 资料/素材/成稿库；旧路径兼容，内部换新资料服务 |
| 53 | app.py:1434 | `/api/agent/materials/toggle` | POST | API | 材料/写作 | 保留 | product/web_user/routes_materials.py | 资料/素材/成稿库；旧路径兼容，内部换新资料服务 |
| 54 | app.py:1446 | `/api/agent/materials/clear` | POST | API | 材料/写作 | 保留 | product/web_user/routes_materials.py | 资料/素材/成稿库；旧路径兼容，内部换新资料服务 |
| 55 | app.py:1456 | `/api/agent/materials/archive` | GET | API | 材料/写作 | 保留 | product/web_user/routes_materials.py | 资料/素材/成稿库；旧路径兼容，内部换新资料服务 |
| 56 | app.py:1468 | `/api/agent/materials/archive/add` | POST | API | 材料/写作 | 保留 | product/web_user/routes_materials.py | 资料/素材/成稿库；旧路径兼容，内部换新资料服务 |
| 57 | app.py:1487 | `/api/agent/materials/archive/remove` | POST | API | 材料/写作 | 保留 | product/web_user/routes_materials.py | 资料/素材/成稿库；旧路径兼容，内部换新资料服务 |
| 58 | app.py:1501 | `/api/worklib/docs` | GET | API | 材料/写作 | 保留 | product/web_user/routes_materials.py | 资料/素材/成稿库；旧路径兼容，内部换新资料服务 |
| 59 | app.py:1514 | `/api/worklib/doc` | GET | API | 材料/写作 | 保留 | product/web_user/routes_materials.py | 资料/素材/成稿库；旧路径兼容，内部换新资料服务 |
| 60 | app.py:1534 | `/api/agent/workflow` | GET | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·流程与角色：展示固定骨架 |
| 61 | app.py:1547 | `/api/agent/workflows` | GET | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·流程与角色：读取固定角色配置 |
| 62 | app.py:1557 | `/api/agent/workflows/save` | POST | API | 智能体对话 | 删除 | — | 不做通用 Workflow 编辑器/任意流程；固定骨架由种子提供 |
| 63 | app.py:1571 | `/api/agent/workflows/delete` | POST | API | 智能体对话 | 删除 | — | 不做通用 Workflow 编辑器/任意流程；固定骨架由种子提供 |
| 64 | app.py:1585 | `/api/agent/workflows/reset` | POST | API | 智能体对话 | 删除 | — | 不做通用 Workflow 编辑器/任意流程；固定骨架由种子提供 |
| 65 | app.py:1598 | `/api/materials` | POST | API | 材料/写作 | 保留 | product/web_user/routes_materials.py | 资料/素材/成稿库；旧路径兼容，内部换新资料服务 |
| 66 | app.py:1635 | `/api/materials/docx` | POST | API | 材料/写作 | 保留 | product/web_user/routes_materials.py | 资料/素材/成稿库；旧路径兼容，内部换新资料服务 |
| 67 | app.py:1665 | `/api/search` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识检索/问答/知识页/对话记录 |
| 68 | app.py:1749 | `/api/get` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 文档全文读取；外部 Agent/MCP 集成入口按新 API 复核 |
| 69 | app.py:1772 | `/api/search/stats` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识检索/问答/知识页/对话记录 |
| 70 | app.py:1784 | `/api/docs` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识检索/问答/知识页/对话记录 |
| 71 | app.py:1843 | `/api/conversations` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识检索/问答/知识页/对话记录 |
| 72 | app.py:1851 | `/api/topics` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识检索/问答/知识页/对话记录 |
| 73 | app.py:1880 | `/api/kpages` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识检索/问答/知识页/对话记录 |
| 74 | app.py:1920 | `/api/kpages/<path:page_id>` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识检索/问答/知识页/对话记录 |
| 75 | app.py:1932 | `/api/eval` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识检索/问答/知识页/对话记录 |
| 76 | app.py:1959 | `/api/upload` | POST | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 文件/上传/入库；旧 worker 继续，新产品经单一入口 |
| 77 | app.py:1997 | `/api/fs/list` | GET | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 文件/上传/入库；旧 worker 继续，新产品经单一入口 |
| 78 | app.py:2027 | `/api/fs/queue` | GET | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 文件/上传/入库；旧 worker 继续，新产品经单一入口 |
| 79 | app.py:2038 | `/api/fs/tree` | GET | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 文件/上传/入库；旧 worker 继续，新产品经单一入口 |
| 80 | app.py:2049 | `/api/fs/upload` | POST | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 文件/上传/入库；旧 worker 继续，新产品经单一入口 |
| 81 | app.py:2110 | `/api/fs/dupes` | GET | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 文件/上传/入库；旧 worker 继续，新产品经单一入口 |
| 82 | app.py:2132 | `/api/docs/reindex` | POST | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 旧知识维护操作；worker 保留，路由只做产品壳入口 |
| 83 | app.py:2189 | `/api/fs/mkdir` | POST | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 文件/上传/入库；旧 worker 继续，新产品经单一入口 |
| 84 | app.py:2238 | `/api/fs/rename` | POST | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 文件/上传/入库；旧 worker 继续，新产品经单一入口 |
| 85 | app.py:2250 | `/api/fs/move` | POST | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 文件/上传/入库；旧 worker 继续，新产品经单一入口 |
| 86 | app.py:2269 | `/api/ingest/status` | GET | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 文件/上传/入库；旧 worker 继续，新产品经单一入口 |
| 87 | app.py:2275 | `/api/ingest/progress` | GET | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 文件/上传/入库；旧 worker 继续，新产品经单一入口 |
| 88 | app.py:2288 | `/api/ingest/trigger` | GET | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 文件/上传/入库；旧 worker 继续，新产品经单一入口 |
| 89 | app.py:2288 | `/api/ingest/trigger` | POST | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 文件/上传/入库；旧 worker 继续，新产品经单一入口 |
| 90 | app.py:2301 | `/api/inbox` | GET | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 旧知识维护操作；worker 保留，路由只做产品壳入口 |
| 91 | app.py:2311 | `/api/dirsync` | GET | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·目录同步；旧 dirsync worker 保留 |
| 92 | app.py:2317 | `/api/dirsync/browse` | GET | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·目录同步；旧 dirsync worker 保留 |
| 93 | app.py:2329 | `/api/dirsync/add` | POST | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·目录同步；旧 dirsync worker 保留 |
| 94 | app.py:2350 | `/api/dirsync/update` | POST | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·目录同步；旧 dirsync worker 保留 |
| 95 | app.py:2363 | `/api/dirsync/remove` | POST | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·目录同步；旧 dirsync worker 保留 |
| 96 | app.py:2374 | `/api/dirsync/scan` | POST | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·目录同步；旧 dirsync worker 保留 |
| 97 | app.py:2389 | `/api/dirsync/status` | GET | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·目录同步；旧 dirsync worker 保留 |
| 98 | app.py:2395 | `/api/config` | GET | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·知识参数；单一真值按字段矩阵 |
| 99 | app.py:2401 | `/api/config` | POST | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·知识参数；单一真值按字段矩阵 |
| 100 | app.py:2419 | `/api/doc_inventory` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识检索/问答/知识页/对话记录 |
| 101 | app.py:2429 | `/api/doc_inventory/refresh` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识检索/问答/知识页/对话记录 |
| 102 | app.py:2435 | `/api/graph/node` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱数据接口 |
| 103 | app.py:2435 | `/api/graph/node/<path:node_id>` | GET | API | 知识图谱 | 保留 | product/web_user/routes_knowledge.py | 图谱数据接口 |
| 104 | app.py:2446 | `/api/agent/ask` | POST | API | 智能体对话 | 替换 | product/web_user/routes_agent.py（拟新增） | 旧非流式智能体问答；新对话走 /api/chat/stream + 意图路由 |
| 105 | app.py:2483 | `/api/settings/status` | GET | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·关于/诊断；体检汇总 |
| 106 | app.py:2519 | `/api/model/status` | GET | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·模型；模型服务/密钥/测试迁入智能体设置 |
| 107 | app.py:2528 | `/api/models` | GET | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·模型；模型服务/密钥/测试迁入智能体设置 |
| 108 | app.py:2539 | `/api/models` | POST | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·模型；模型服务/密钥/测试迁入智能体设置 |
| 109 | app.py:2560 | `/api/models/<path:provider_id>` | DELETE | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·模型；模型服务/密钥/测试迁入智能体设置 |
| 110 | app.py:2578 | `/api/models/test` | POST | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·模型；模型服务/密钥/测试迁入智能体设置 |
| 111 | app.py:2600 | `/api/conversations/<day>` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识检索/问答/知识页/对话记录 |
| 112 | app.py:2611 | `/convfile/<path:rel>` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识检索/问答/知识页/对话记录 |
| 113 | app.py:2627 | `/api/task_status` | GET | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 旧知识维护操作；worker 保留，路由只做产品壳入口 |
| 114 | app.py:2644 | `/api/reprocess` | POST | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 旧知识维护操作；worker 保留，路由只做产品壳入口 |
| 115 | app.py:2681 | `/api/run_task` | POST | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 旧知识维护操作；worker 保留，路由只做产品壳入口 |
| 116 | app.py:2890 | `/api/libraries` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识检索/问答/知识页/对话记录 |
| 117 | app.py:2940 | `/api/libraries/refresh` | POST | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识检索/问答/知识页/对话记录 |
| 118 | app.py:2999 | `/api/library/ext_doc` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识检索/问答/知识页/对话记录 |
| 119 | app.py:3029 | `/api/docs/delete` | POST | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 旧知识维护操作；worker 保留，路由只做产品壳入口 |
| 120 | app.py:3180 | `/api/docs/unlisted` | GET | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 旧知识维护操作；worker 保留，路由只做产品壳入口 |
| 121 | app.py:3191 | `/api/docs/restore` | POST | API | 文档/文件 | 保留 | product/web_user/routes_files.py | 旧知识维护操作；worker 保留，路由只做产品壳入口 |
| 122 | app.py:3212 | `/api/consistency` | GET | API | 知识检索/问答 | 保留 | product/web_user/routes_knowledge.py | 知识检索/问答/知识页/对话记录 |
| 123 | app.py:3251 | `/favicon.ico` | GET | 资源 | 外壳/健康 | 保留 | product/web_user/routes_shell.py | 静态/PWA/打赏资源 |
| 124 | app.py:3258 | `/api/system/doctor` | GET | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·关于/诊断；体检汇总 |
| 125 | app.py:3270 | `/donate/<path:fn>` | GET | 资源 | 外壳/健康 | 保留 | product/web_user/routes_shell.py | 静态/PWA/打赏资源 |
| 126 | app.py:3278 | `/static/<path:fn>` | GET | 资源 | 外壳/健康 | 保留 | product/web_user/routes_shell.py | 静态/PWA/打赏资源 |
| 127 | agent/web.py:71 | `/agent` | GET | 页面 | 智能体对话 | 替换 | product/web_user/routes_shell.py | 新 /writing；旧 /agent 302 到新入口 |
| 128 | agent/web.py:81 | `/api/chat/session` | POST | API | 智能体对话 | 替换 | product/web_user/routes_agent.py（拟新增） | 第 7 步新对话入口（/api/chat/* 新实现） |
| 129 | agent/web.py:98 | `/api/chat/quota` | GET | API | 智能体对话 | 替换 | product/web_user/routes_agent.py（拟新增） | 第 7 步新对话入口（/api/chat/* 新实现） |
| 130 | agent/web.py:108 | `/api/chat/sessions` | GET | API | 智能体对话 | 替换 | product/web_user/routes_agent.py（拟新增） | 第 7 步新对话入口（/api/chat/* 新实现） |
| 131 | agent/web.py:121 | `/api/chat/history` | GET | API | 智能体对话 | 替换 | product/web_user/routes_agent.py（拟新增） | 第 7 步新对话入口（/api/chat/* 新实现） |
| 132 | agent/web.py:134 | `/api/chat/stream` | POST | API | 智能体对话 | 替换 | product/web_user/routes_agent.py（拟新增） | 第 7 步新对话入口（/api/chat/* 新实现） |
| 133 | agent/web.py:198 | `/api/skills` | GET | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·插件与 Skill；旧聊天页写入口取消 |
| 134 | agent/web.py:215 | `/api/skills/get` | GET | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·插件与 Skill；旧聊天页写入口取消 |
| 135 | agent/web.py:225 | `/api/skills/toggle` | POST | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·插件与 Skill；旧聊天页写入口取消 |
| 136 | agent/web.py:241 | `/api/skills/save` | POST | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·插件与 Skill；旧聊天页写入口取消 |
| 137 | agent/web.py:265 | `/api/skills/delete` | POST | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·插件与 Skill；旧聊天页写入口取消 |
| 138 | agent/web.py:284 | `/api/skills/import` | POST | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·插件与 Skill；旧聊天页写入口取消 |
| 139 | agent/web.py:319 | `/api/skills/import_url` | POST | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·插件与 Skill；旧聊天页写入口取消 |
| 140 | agent/web.py:337 | `/api/skills/from_doc` | POST | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·插件与 Skill；旧聊天页写入口取消 |
| 141 | agent/web.py:357 | `/api/skills/job` | GET | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·插件与 Skill；旧聊天页写入口取消 |
| 142 | agent/web.py:367 | `/api/skills/file` | GET | API | 系统设置 | 迁入设置 | product/web_user/routes_settings.py | 设置·插件与 Skill；旧聊天页写入口取消 |
| 143 | agent/web.py:378 | `/api/chat/upload` | POST | API | 智能体对话 | 替换 | product/web_user/routes_agent.py（拟新增） | 第 7 步新对话入口（/api/chat/* 新实现） |
| 144 | agent/web.py:428 | `/api/agent/materials/adopt` | POST | API | 材料/写作 | 保留 | product/web_user/routes_materials.py | 保留路径，内部换新资料服务 |
| 145 | agent/web.py:479 | `/api/im/inbound` | POST | API | 渠道 | 删除 | — | 第 15 步新渠道入站替代；旧 Node 通道不再走此口 |
| 146 | agent/web.py:517 | `/api/im/events` | GET | API | 渠道 | 删除 | — | 第 15 步新渠道入站替代；旧 Node 通道不再走此口 |
| 147 | agent/web.py:546 | `/api/im/ack` | POST | API | 渠道 | 删除 | — | 第 15 步新渠道入站替代；旧 Node 通道不再走此口 |
| 148 | agent/web.py:563 | `/api/im/pending` | GET | API | 渠道 | 删除 | — | 第 15 步新渠道入站替代；旧 Node 通道不再走此口 |
| 149 | agent/web.py:577 | `/api/im/runs` | GET | API | 渠道 | 删除 | — | 第 15 步新渠道入站替代；旧 Node 通道不再走此口 |
| 150 | agent/web.py:590 | `/api/im/health` | GET | API | 渠道 | 删除 | — | 第 15 步新渠道入站替代；旧 Node 通道不再走此口 |
| 151 | agent/web.py:615 | `/api/chat/file` | GET | API | 智能体对话 | 替换 | product/web_user/routes_agent.py（拟新增） | 第 7 步新对话入口（/api/chat/* 新实现） |
| 152 | mobile_pair.py:445 | `/api/mobile/channels` | GET | API | 渠道 | 迁入设置 | product/web_user/routes_settings.py | 设置·智能体·渠道；旧扫码配对改新渠道页 |
| 153 | mobile_pair.py:466 | `/api/mobile/wechat/pair` | POST | API | 渠道 | 迁入设置 | product/web_user/routes_settings.py | 设置·智能体·渠道；旧扫码配对改新渠道页 |
| 154 | mobile_pair.py:476 | `/api/mobile/wechat/status` | GET | API | 渠道 | 迁入设置 | product/web_user/routes_settings.py | 设置·智能体·渠道；旧扫码配对改新渠道页 |
| 155 | mobile_pair.py:481 | `/api/mobile/wechat/logout` | POST | API | 渠道 | 迁入设置 | product/web_user/routes_settings.py | 设置·智能体·渠道；旧扫码配对改新渠道页 |
| 156 | mobile_pair.py:493 | `/api/mobile/qr` | GET | API | 渠道 | 迁入设置 | product/web_user/routes_settings.py | 只保留微信/飞书/企微配码；LAN 直连二维码删除 |
| 157 | mobile_pair.py:539 | `/api/mobile/channel/switch` | POST | API | 渠道 | 迁入设置 | product/web_user/routes_settings.py | 设置·智能体·渠道；旧扫码配对改新渠道页 |
| 158 | mobile_pair.py:562 | `/api/mobile/config` | POST | API | 渠道 | 迁入设置 | product/web_user/routes_settings.py | 设置·智能体·渠道；旧扫码配对改新渠道页 |
| 159 | conv_sync.py:481 | `/api/conv/sync/status` | GET | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 对话记录同步设置；旧 dsh_conv_sync worker 保留 |
| 160 | conv_sync.py:491 | `/api/conv/sync/detect` | POST | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 对话记录同步设置；旧 dsh_conv_sync worker 保留 |
| 161 | conv_sync.py:510 | `/api/conv/sync/save` | POST | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 对话记录同步设置；旧 dsh_conv_sync worker 保留 |
| 162 | conv_sync.py:533 | `/api/conv/sync/now` | POST | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 对话记录同步设置；旧 dsh_conv_sync worker 保留 |
| 163 | conv_sync.py:539 | `/api/conv/sync/run` | POST | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 对话记录同步设置；旧 dsh_conv_sync worker 保留 |
| 164 | update_web.py:36 | `/api/update/status` | GET | API | 更新 | 删除 | — | 第 12 步清退更新/云端入口；新产品不自带网页更新 |
| 165 | update_web.py:45 | `/api/update/check` | POST | API | 更新 | 删除 | — | 第 12 步清退更新/云端入口；新产品不自带网页更新 |
| 166 | update_web.py:57 | `/api/update/apply` | POST | API | 更新 | 删除 | — | 第 12 步清退更新/云端入口；新产品不自带网页更新 |
| 167 | update_web.py:74 | `/api/update/settings` | POST | API | 更新 | 删除 | — | 第 12 步清退更新/云端入口；新产品不自带网页更新 |
| 168 | mcp_http.py:249 | `/mcp` | POST | API | MCP | 删除 | — | 第 11 步清退 MCP 服务端/客户端 |
| 169 | mcp_http.py:266 | `/mcp` | GET | API | MCP | 删除 | — | 第 11 步清退 MCP 服务端/客户端 |
| 170 | mcp_http.py:278 | `/mcp` | DELETE | API | MCP | 删除 | — | 第 11 步清退 MCP 服务端/客户端 |
| 171 | mcp_http.py:284 | `/sse` | GET | API | MCP | 删除 | — | 第 11 步清退 MCP 服务端/客户端 |
| 172 | mcp_http.py:289 | `/messages` | POST | API | MCP | 删除 | — | 第 11 步清退 MCP 服务端/客户端 |
| 173 | web_ext.py:251 | `/api/extlib/stats` | GET | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 174 | web_ext.py:261 | `/api/extlib/docs` | GET | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 175 | web_ext.py:293 | `/api/extlib/toggle` | POST | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 176 | web_ext.py:319 | `/api/extlib/schedule` | GET | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 177 | web_ext.py:330 | `/api/extlib/schedule` | POST | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 178 | web_ext.py:395 | `/api/extlib/settings` | GET | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 179 | web_ext.py:433 | `/api/extlib/settings` | POST | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 180 | web_ext.py:492 | `/api/extlib/files` | GET | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 181 | web_ext.py:508 | `/api/extlib/files_clean` | POST | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 182 | web_ext.py:519 | `/api/extlib/run` | POST | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 183 | web_ext.py:571 | `/api/extlib/run_status` | GET | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 184 | web_ext.py:579 | `/api/extlib/runs` | GET | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 185 | web_ext.py:589 | `/api/extlib/delete` | POST | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 186 | web_ext.py:602 | `/api/extlib/approve` | POST | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 187 | web_ext.py:628 | `/api/extlib/kpage_state` | GET | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 188 | web_ext.py:637 | `/api/extlib/kpage` | POST | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 189 | web_ext.py:699 | `/api/extlib/kpage_delete` | POST | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 190 | web_ext.py:712 | `/api/extlib/doc` | GET | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 191 | web_ext.py:725 | `/api/extlib/translate` | POST | API | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 采集 worker 仍留在旧仓库；接口归设置·采集 |
| 192 | web_ext.py:779 | `/extlib` | GET | 页面 | 采集/同步 | 迁入设置 | product/web_user/routes_settings.py | 旧外部采集库页迁入系统设置·采集 |
| 193 | env_web.py:293 | `/env` | GET | 页面 | 运行环境 | 迁入设置 | product/web_user/routes_settings.py | 并入系统设置·关于/诊断（只读） |
| 194 | env_web.py:297 | `/api/env/status` | GET | API | 运行环境 | 迁入设置 | product/web_user/routes_settings.py | 只读运行环境诊断 |
| 195 | env_web.py:306 | `/api/env/install` | POST | API | 运行环境 | 删除 | — | 运行环境由安装包/部署维护，网页安装入口取消 |
| 196 | env_web.py:313 | `/api/env/stop` | POST | API | 运行环境 | 删除 | — | 运行环境由安装包/部署维护，网页安装入口取消 |
| 197 | env_web.py:318 | `/api/env/log` | GET | API | 运行环境 | 删除 | — | 运行环境由安装包/部署维护，网页安装入口取消 |

## 3. 8766 旧检索 API（5 条，随独立服务退役）

| # | 旧路径 | 方法 | 类型 | 处置 | 新处理位置 | 备注 |
|---:|---|---|---|---|---|---|
| 1 | `/health` | GET | API | 删除 | —（新产品 /healthz） | 第 4/20 步停 8766；旧独立检索 API 不再保留 |
| 2 | `/api/search` | GET | API | 删除 | —（新 kb_core / 产品 API） | 第 4/20 步停 8766；检索能力同进程化 |
| 3 | `/api/ingest` | POST | API | 删除 | —（新 kb_core / 产品 API） | 第 4/20 步停 8766；检索能力同进程化 |
| 4 | `/api/get` | GET | API | 删除 | —（新 kb_core / 产品 API） | 第 4/20 步停 8766；检索能力同进程化 |
| 5 | `/api/stats` | GET | API | 删除 | —（新 kb_core / 产品 API） | 第 4/20 步停 8766；检索能力同进程化 |

## 4. 第 16 步前必须复核的初稿假设

1. **数量口径**：最终迁移清单按 196 条主站路由（125 app.py + 71 蓝图）复核；v1.2 的「125」只覆盖 `app.py`，蓝图路由不能漏。
2. **蓝图路由的归属**：`/agent`、`/api/chat/*`、`/api/skills*`、`/api/im/*`、`/api/mobile/*`、`/api/conv/sync/*`、`/api/extlib/*`、`/api/env/*`、`/api/update/*`、`/mcp` 必须逐条进表，不能用 125 条的表替代。
3. **路由文件命名**：`routes_agent.py` 等拟新增文件名、以及 `routes_settings.py` 承载的设置 API，以第 16 步实际实现为准；若改名，必须回写本表。
4. **保留/替换边界**：`/api/extlib/*`、`/api/conv/sync/*`、`/api/mobile/*` 是「功能迁入设置」还是「旧路径保留为兼容 API」，第 16 步按新版设置页的调用方式定稿；本初稿一律先标迁入设置。
5. **旧 worker 边界**：`/api/ingest/*`、`/api/run_task`、`/api/task_status`、`/api/reprocess`、`/api/dirsync/*`、`/api/extlib/*` 背后的旧 worker 保留在旧仓库；第 10/20 步不得误停。
6. **`/api/get`、`/api/ask` 等知识 API**：保留为产品知识 API；但新对话/写作须走第 7 步意图路由，不得让用户以为旧 `/api/agent/ask` 仍是唯一入口。

## 5. 出口检查

- 全量路径+方法行 = 197；装饰器 = 196（app.py 125 + 蓝图 71）；8766 = 5。
- 每一行都有：旧路径、方法、类型、功能组、处置、新处理位置、备注。
- 无未分类路由（生成器对未知路径直接抛错）。
