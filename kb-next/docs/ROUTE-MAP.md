# 旧系统路由去向地图（第 16 步最终版）

> 基线：rag-stack 0.0.109；数据源：`docs/legacy-routes.json`（第 1 步机器清单，197 条路径+方法行）。
> 本文件由 `scripts/map_routes.py` 生成；第 16 步的「保留/替换/删除/迁入设置/暂缓」以本仓库当前代码为准。

## 1. 口径

- 旧 store 主站共 **197 个路径+方法行**（app.py 125 装饰器/126 行 + 注册蓝图 71 装饰器；另有旧 8766 的 5 条检索 API，随 8766 退役）。
- 当前（1.3.0）落地的是 **用户壳 + 文档管理 + 目录同步**：首页、知识概览、语义检索、文章/目录/上传三分区的文档管理、深色知识星图、智能写作 `/writing`、知识设置六节。
- **文件管理与目录同步已落地**：`/api/fs/*`、`/api/docs/*`、`/api/reprocess`、`/api/dirsync*` 保留；外部采集库（`/api/extlib`、`/extlib`）、旧对话同步（`/api/conv/sync`）、运行环境页（`/env`）当前未挂载（404），对应旧路径仍标「暂缓」。
- 旧智能体管理入口（模型服务/技能库/手机与配对）按计划移除；模型/渠道/流程/扩展六节已接入系统设置，不保留旧后台。
- A-07 按「只替换 RAG」口径恢复了 LangBot 原生控制面：完整 boot 挂载 `/mcp`、`/api/v1`、`/admin`、`/llms.txt`；最小产品壳不挂 `/api/v1` 与 `/mcp`。旧 `/api/im/*`、`/api/update/*` 仍删除。

## 2. 汇总

| 处置 | 数量 |
|---|---:|
| 保留 | 95 |
| 保留（基础版） | 1 |
| 保留（空汇总） | 1 |
| 替换 | 14 |
| 删除 | 22 |
| 迁入设置 | 12 |
| 暂缓 | 52 |
| **合计** | **197** |

## 3. 全量路由

| # | 来源 | 旧路径 | 方法 | 类型 | 处置 | 新处理位置 | 说明 |
|---:|---|---|---|---|---|---|---|
| 1 | app.py | `/` | GET | 页面 | **保留** | `product/web_user/routes_shell.py` | 用户壳首页（Quart） |
| 2 | app.py | `/neural` | GET | 页面 | **替换** | `/nebula/universe/（302）` | 旧神经图下线 |
| 3 | app.py | `/api/neural` | GET | API | **暂缓** | `—` | 旧神经图数据接口；深色星图走 /api/nebula |
| 4 | app.py | `/nebula` | GET | 页面 | **保留** | `/nebula/universe/（302）` | 保留深色知识星图 |
| 5 | app.py | `/nebula/universe/` | GET | 页面 | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 6 | app.py | `/nebula/universe/<path:fn>` | GET | 资源 | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 7 | app.py | `/nebula/mock` | GET | 页面 | **替换** | `/nebula/universe/（302）` | 旧样张下线 |
| 8 | app.py | `/nebula/nexus` | GET | 页面 | **替换** | `/nebula/universe/（302）` | 旧云图下线 |
| 9 | app.py | `/api/nebula.js` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 10 | app.py | `/api/nebula` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 11 | app.py | `/api/nebula/meta` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 12 | app.py | `/api/nebula/search` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 13 | app.py | `/api/nebula/tree` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 14 | app.py | `/api/nebula/list` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 15 | app.py | `/api/nebula/doc` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 16 | app.py | `/api/nebula/detail` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 17 | app.py | `/api/nebula/entity` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 18 | app.py | `/api/nebula/doc/view` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 19 | app.py | `/nebula/data/tree.json` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 20 | app.py | `/nebula/data/list` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 21 | app.py | `/nebula/data/detail` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 22 | app.py | `/nebula/data/entity` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 23 | app.py | `/nebula/data/graph.json` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 24 | app.py | `/nebula/data/doc` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 25 | app.py | `/nebula/data/view` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 26 | app.py | `/nebula/data/relations.json` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 27 | app.py | `/nebula/tree` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 28 | app.py | `/nebula/list` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 29 | app.py | `/nebula/detail` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 30 | app.py | `/nebula/entity` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 31 | app.py | `/nebula/graph` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 32 | app.py | `/nebula/doc` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 33 | app.py | `/nebula/view` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 34 | app.py | `/api/nebula/relations` | GET | API | **保留** | `routes_graph.py` | 深色星图/星云数据（旧 universe 页面） |
| 35 | app.py | `/manifest.webmanifest` | GET | 资源 | **保留** | `routes_shell.py` | PWA 清单 |
| 36 | app.py | `/health` | GET | API | **保留** | `routes_shell.py` | 健康检查 |
| 37 | app.py | `/api/health` | GET | API | **保留** | `routes_shell.py` | 健康检查 |
| 38 | app.py | `/api/about` | GET | API | **保留** | `routes_shell.py` | 版本/版权 |
| 39 | app.py | `/api/version` | GET | API | **保留** | `routes_shell.py` | 版本 |
| 40 | app.py | `/api/stats` | GET | API | **保留** | `routes_shell.py` | 概览兼容字段 |
| 41 | app.py | `/api/graph` | GET | API | **保留** | `routes_knowledge.py` | 图谱数据 |
| 42 | app.py | `/api/writing/run` | POST | API | **替换** | `/api/chat/stream（写作分支）` | 写作 Workflow v2 |
| 43 | app.py | `/api/writing/last` | GET | API | **替换** | `/api/chat/sessions + 会话历史` | 旧同步报告接口不保留 |
| 44 | app.py | `/api/writing/runs/<run_id>` | GET | API | **替换** | `会话历史/运行记录` | 旧运行目录不保留 |
| 45 | app.py | `/api/dl` | GET | API | **替换** | `/api/chat/file` | 交付物下载走统一 artifact |
| 46 | app.py | `/api/out` | GET | API | **替换** | `/api/chat/file` | 不再保留旧运行目录预览 |
| 47 | app.py | `/api/ask_result` | GET | API | **替换** | `/api/ask` | 问答改为直接返回 |
| 48 | app.py | `/api/ask` | POST | API | **保留** | `routes_knowledge.py` | 基于证据问答 |
| 49 | app.py | `/api/agent/materials` | GET | API | **保留** | `routes_materials.py` | 资料区列表 |
| 50 | app.py | `/api/agent/materials/text` | POST | API | **保留** | `routes_materials.py` | 资料区文本 |
| 51 | app.py | `/api/agent/materials/upload` | POST | API | **保留** | `routes_materials.py` | 资料区上传 |
| 52 | app.py | `/api/agent/materials/remove` | POST | API | **保留** | `routes_materials.py` | 资料区移除 |
| 53 | app.py | `/api/agent/materials/toggle` | POST | API | **保留** | `routes_materials.py` | 资料区启停 |
| 54 | app.py | `/api/agent/materials/clear` | POST | API | **保留** | `routes_materials.py` | 资料区清空 |
| 55 | app.py | `/api/agent/materials/archive` | GET | API | **保留** | `routes_materials.py` | 资料档案 |
| 56 | app.py | `/api/agent/materials/archive/add` | POST | API | **保留** | `routes_materials.py` | 资料档案挂回 |
| 57 | app.py | `/api/agent/materials/archive/remove` | POST | API | **保留** | `routes_materials.py` | 资料档案移除 |
| 58 | app.py | `/api/worklib/docs` | GET | API | **暂缓** | `—` | 旧成稿/资料库入口不作为本步用户壳 |
| 59 | app.py | `/api/worklib/doc` | GET | API | **暂缓** | `—` | 旧成稿/资料库入口不作为本步用户壳 |
| 60 | app.py | `/api/agent/workflow` | GET | API | **替换** | `/api/writing/roles（第8步已接入）` | 固定写作角色只读 |
| 61 | app.py | `/api/agent/workflows` | GET | API | **替换** | `/api/writing/roles` | 固定写作角色只读 |
| 62 | app.py | `/api/agent/workflows/save` | POST | API | **删除** | `—` | 不做通用 Workflow 编辑器 |
| 63 | app.py | `/api/agent/workflows/delete` | POST | API | **删除** | `—` | 不做通用 Workflow 编辑器 |
| 64 | app.py | `/api/agent/workflows/reset` | POST | API | **删除** | `—` | 不做通用 Workflow 编辑器 |
| 65 | app.py | `/api/materials` | POST | API | **暂缓** | `—` | 旧成稿/资料库入口不作为本步用户壳 |
| 66 | app.py | `/api/materials/docx` | POST | API | **暂缓** | `—` | 旧成稿/资料库入口不作为本步用户壳 |
| 67 | app.py | `/api/search` | GET | API | **保留** | `routes_knowledge.py` | 知识检索 |
| 68 | app.py | `/api/get` | GET | API | **保留** | `routes_knowledge.py` | 取原文 |
| 69 | app.py | `/api/search/stats` | GET | API | **保留** | `routes_knowledge.py` | 检索统计 |
| 70 | app.py | `/api/docs` | GET | API | **保留** | `routes_knowledge.py` | 文档清单（只读） |
| 71 | app.py | `/api/conversations` | GET | API | **保留（空汇总）** | `routes_knowledge.py` | 旧对话归档未迁入 |
| 72 | app.py | `/api/topics` | GET | API | **保留** | `routes_knowledge.py` | 主题概念 |
| 73 | app.py | `/api/kpages` | GET | API | **保留** | `routes_knowledge.py` | 知识页列表 |
| 74 | app.py | `/api/kpages/<path:page_id>` | GET | API | **保留** | `routes_knowledge.py` | 知识页详情 |
| 75 | app.py | `/api/eval` | GET | API | **保留（基础版）** | `routes_knowledge.py` | 质量指标；完整评估器后续 |
| 76 | app.py | `/api/upload` | POST | API | **暂缓** | `—` | 旧文件接口未挂载（文档管理已改走 /api/fs/* 与 /api/docs/*） |
| 77 | app.py | `/api/fs/list` | GET | API | **保留** | `routes_docs.py` | 文档管理文件列表 |
| 78 | app.py | `/api/fs/queue` | GET | API | **保留** | `routes_docs.py` | 上传/入库队列 |
| 79 | app.py | `/api/fs/tree` | GET | API | **保留** | `routes_docs.py` | 目录树 |
| 80 | app.py | `/api/fs/upload` | POST | API | **保留** | `routes_docs.py` | 上传文章 |
| 81 | app.py | `/api/fs/dupes` | GET | API | **保留** | `routes_docs.py` | 按内容查重 |
| 82 | app.py | `/api/docs/reindex` | POST | API | **保留** | `routes_docs.py` | 重新入库 |
| 83 | app.py | `/api/fs/mkdir` | POST | API | **保留** | `routes_docs.py` | 新建目录 |
| 84 | app.py | `/api/fs/rename` | POST | API | **保留** | `routes_docs.py` | 重命名目录/文章 |
| 85 | app.py | `/api/fs/move` | POST | API | **保留** | `routes_docs.py` | 移动目录/文章 |
| 86 | app.py | `/api/ingest/status` | GET | API | **替换** | `/api/ingest/progress` | 状态只读化 |
| 87 | app.py | `/api/ingest/progress` | GET | API | **保留** | `routes_shell.py` | 入库进度兼容 |
| 88 | app.py | `/api/ingest/trigger` | GET | API | **暂缓** | `—` | 旧文件接口未挂载（文档管理已改走 /api/fs/* 与 /api/docs/*） |
| 89 | app.py | `/api/ingest/trigger` | POST | API | **暂缓** | `—` | 旧文件接口未挂载（文档管理已改走 /api/fs/* 与 /api/docs/*） |
| 90 | app.py | `/api/inbox` | GET | API | **暂缓** | `—` | 旧文件接口未挂载（文档管理已改走 /api/fs/* 与 /api/docs/*） |
| 91 | app.py | `/api/dirsync` | GET | API | **保留** | `routes_dirsync.py` | 目录同步列表 |
| 92 | app.py | `/api/dirsync/browse` | GET | API | **保留** | `routes_dirsync.py` | 目录浏览 |
| 93 | app.py | `/api/dirsync/add` | POST | API | **保留** | `routes_dirsync.py` | 添加同步目录 |
| 94 | app.py | `/api/dirsync/update` | POST | API | **保留** | `routes_dirsync.py` | 更新同步目录 |
| 95 | app.py | `/api/dirsync/remove` | POST | API | **保留** | `routes_dirsync.py` | 移除同步目录 |
| 96 | app.py | `/api/dirsync/scan` | POST | API | **保留** | `routes_dirsync.py` | 手动扫描 |
| 97 | app.py | `/api/dirsync/status` | GET | API | **保留** | `routes_dirsync.py` | 同步状态 |
| 98 | app.py | `/api/config` | GET | API | **保留** | `routes_shell.py + knowledge_settings.py` | 知识参数读写（白名单） |
| 99 | app.py | `/api/config` | POST | API | **保留** | `routes_shell.py + knowledge_settings.py` | 知识参数保存（无模型密钥） |
| 100 | app.py | `/api/doc_inventory` | GET | API | **保留** | `routes_knowledge.py` | 文档清单与业务域 |
| 101 | app.py | `/api/doc_inventory/refresh` | GET | API | **暂缓** | `—` | 知识维护/图谱节点详情后续接入 |
| 102 | app.py | `/api/graph/node` | GET | API | **暂缓** | `—` | 知识维护/图谱节点详情后续接入 |
| 103 | app.py | `/api/graph/node/<path:node_id>` | GET | API | **暂缓** | `—` | 知识维护/图谱节点详情后续接入 |
| 104 | app.py | `/api/agent/ask` | POST | API | **替换** | `/api/ask` | 问答走产品知识接口 |
| 105 | app.py | `/api/settings/status` | GET | API | **保留** | `routes_shell.py` | 知识运行状态 |
| 106 | app.py | `/api/model/status` | GET | API | **保留** | `routes_shell.py` | 默认模型配置探针 |
| 107 | app.py | `/api/models` | GET | API | **迁入设置** | `product/settings/models_api.py（第17步页面）` | 模型服务统一走产品设置 |
| 108 | app.py | `/api/models` | POST | API | **迁入设置** | `product/settings/models_api.py（第17步页面）` | 模型服务统一走产品设置 |
| 109 | app.py | `/api/models/<path:provider_id>` | DELETE | API | **迁入设置** | `product/settings/models_api.py（第17步页面）` | 模型服务统一走产品设置 |
| 110 | app.py | `/api/models/test` | POST | API | **迁入设置** | `product/settings/models_api.py（第17步页面）` | 模型服务统一走产品设置 |
| 111 | app.py | `/api/conversations/<day>` | GET | API | **暂缓** | `—` | 旧知识管理页相关接口不在本步 |
| 112 | app.py | `/convfile/<path:rel>` | GET | API | **暂缓** | `—` | 旧知识管理页相关接口不在本步 |
| 113 | app.py | `/api/task_status` | GET | API | **暂缓** | `—` | 旧文件接口未挂载（文档管理已改走 /api/fs/* 与 /api/docs/*） |
| 114 | app.py | `/api/reprocess` | POST | API | **保留** | `routes_docs.py` | 重新处理文档 |
| 115 | app.py | `/api/run_task` | POST | API | **暂缓** | `—` | 旧文件接口未挂载（文档管理已改走 /api/fs/* 与 /api/docs/*） |
| 116 | app.py | `/api/libraries` | GET | API | **暂缓** | `—` | 旧知识管理页相关接口不在本步 |
| 117 | app.py | `/api/libraries/refresh` | POST | API | **暂缓** | `—` | 旧知识管理页相关接口不在本步 |
| 118 | app.py | `/api/library/ext_doc` | GET | API | **暂缓** | `—` | 旧知识管理页相关接口不在本步 |
| 119 | app.py | `/api/docs/delete` | POST | API | **保留** | `routes_docs.py` | 下架/删除文档 |
| 120 | app.py | `/api/docs/unlisted` | GET | API | **保留** | `routes_docs.py` | 已下架文档清单 |
| 121 | app.py | `/api/docs/restore` | POST | API | **保留** | `routes_docs.py` | 恢复已下架文档 |
| 122 | app.py | `/api/consistency` | GET | API | **暂缓** | `—` | 旧知识管理页相关接口不在本步 |
| 123 | app.py | `/favicon.ico` | GET | 资源 | **保留** | `routes_shell.py` | 图标 |
| 124 | app.py | `/api/system/doctor` | GET | API | **暂缓** | `—` | 运行诊断在后续步骤接入 |
| 125 | app.py | `/donate/<path:fn>` | GET | 资源 | **保留** | `routes_shell.py` | 打赏入口（资源缺失时 404） |
| 126 | app.py | `/static/<path:fn>` | GET | 资源 | **保留** | `Quart static` | 用户壳静态资源 |
| 127 | agent/web.py | `/agent` | GET | 页面 | **替换** | `/writing（302）` | 不保留旧 agent.html 为活动页 |
| 128 | agent/web.py | `/api/chat/session` | POST | API | **保留** | `product/webchat.py` | 产品会话 |
| 129 | agent/web.py | `/api/chat/quota` | GET | API | **暂缓** | `—` | 对话配额当前未启用 |
| 130 | agent/web.py | `/api/chat/sessions` | GET | API | **保留** | `product/webchat.py` | 产品会话列表 |
| 131 | agent/web.py | `/api/chat/history` | GET | API | **保留** | `product/webchat.py` | 产品会话历史 |
| 132 | agent/web.py | `/api/chat/stream` | POST | API | **保留** | `product/webchat.py` | 产品对话/写作 SSE |
| 133 | agent/web.py | `/api/skills` | GET | API | **保留** | `routes_shell.py` | 只读技能列表 |
| 134 | agent/web.py | `/api/skills/get` | GET | API | **保留** | `routes_shell.py` | 只读技能详情 |
| 135 | agent/web.py | `/api/skills/toggle` | POST | API | **迁入设置** | `product/settings（第17/18步）` | 聊天页不再写技能 |
| 136 | agent/web.py | `/api/skills/save` | POST | API | **迁入设置** | `product/settings（第17/18步）` | 聊天页不再写技能 |
| 137 | agent/web.py | `/api/skills/delete` | POST | API | **迁入设置** | `product/settings（第17/18步）` | 聊天页不再写技能 |
| 138 | agent/web.py | `/api/skills/import` | POST | API | **迁入设置** | `product/settings（第17/18步）` | 聊天页不再写技能 |
| 139 | agent/web.py | `/api/skills/import_url` | POST | API | **迁入设置** | `product/settings（第17/18步）` | 聊天页不再写技能 |
| 140 | agent/web.py | `/api/skills/from_doc` | POST | API | **迁入设置** | `product/settings（第17/18步）` | 聊天页不再写技能 |
| 141 | agent/web.py | `/api/skills/job` | GET | API | **迁入设置** | `product/settings（第17/18步）` | 聊天页不再写技能 |
| 142 | agent/web.py | `/api/skills/file` | GET | API | **迁入设置** | `product/settings（第17/18步）` | 聊天页不再写技能 |
| 143 | agent/web.py | `/api/chat/upload` | POST | API | **保留** | `product/webchat.py` | 附件上传 |
| 144 | agent/web.py | `/api/agent/materials/adopt` | POST | API | **保留** | `routes_materials.py` | 草稿资料转正 |
| 145 | agent/web.py | `/api/im/inbound` | POST | API | **删除** | `—` | 旧 IM 通道协议，由产品渠道服务替代 |
| 146 | agent/web.py | `/api/im/events` | GET | API | **删除** | `—` | 旧 IM 通道协议，由产品渠道服务替代 |
| 147 | agent/web.py | `/api/im/ack` | POST | API | **删除** | `—` | 旧 IM 通道协议，由产品渠道服务替代 |
| 148 | agent/web.py | `/api/im/pending` | GET | API | **删除** | `—` | 旧 IM 通道协议，由产品渠道服务替代 |
| 149 | agent/web.py | `/api/im/runs` | GET | API | **删除** | `—` | 旧 IM 通道协议，由产品渠道服务替代 |
| 150 | agent/web.py | `/api/im/health` | GET | API | **删除** | `—` | 旧 IM 通道协议，由产品渠道服务替代 |
| 151 | agent/web.py | `/api/chat/file` | GET | API | **保留** | `product/webchat.py` | 附件/产物下载 |
| 152 | mobile_pair.py | `/api/mobile/channels` | GET | API | **删除** | `—` | 旧手机配对；渠道走产品设置 |
| 153 | mobile_pair.py | `/api/mobile/wechat/pair` | POST | API | **删除** | `—` | 旧手机配对；渠道走产品设置 |
| 154 | mobile_pair.py | `/api/mobile/wechat/status` | GET | API | **删除** | `—` | 旧手机配对；渠道走产品设置 |
| 155 | mobile_pair.py | `/api/mobile/wechat/logout` | POST | API | **删除** | `—` | 旧手机配对；渠道走产品设置 |
| 156 | mobile_pair.py | `/api/mobile/qr` | GET | API | **删除** | `—` | 旧手机配对；渠道走产品设置 |
| 157 | mobile_pair.py | `/api/mobile/channel/switch` | POST | API | **删除** | `—` | 旧手机配对；渠道走产品设置 |
| 158 | mobile_pair.py | `/api/mobile/config` | POST | API | **删除** | `—` | 旧手机配对；渠道走产品设置 |
| 159 | conv_sync.py | `/api/conv/sync/status` | GET | API | **暂缓** | `—` | 旧对话同步不在本步 |
| 160 | conv_sync.py | `/api/conv/sync/detect` | POST | API | **暂缓** | `—` | 旧对话同步不在本步 |
| 161 | conv_sync.py | `/api/conv/sync/save` | POST | API | **暂缓** | `—` | 旧对话同步不在本步 |
| 162 | conv_sync.py | `/api/conv/sync/now` | POST | API | **暂缓** | `—` | 旧对话同步不在本步 |
| 163 | conv_sync.py | `/api/conv/sync/run` | POST | API | **暂缓** | `—` | 旧对话同步不在本步 |
| 164 | update_web.py | `/api/update/status` | GET | API | **删除** | `—` | 第 12 步清退自动更新 |
| 165 | update_web.py | `/api/update/check` | POST | API | **删除** | `—` | 第 12 步清退自动更新 |
| 166 | update_web.py | `/api/update/apply` | POST | API | **删除** | `—` | 第 12 步清退自动更新 |
| 167 | update_web.py | `/api/update/settings` | POST | API | **删除** | `—` | 第 12 步清退自动更新 |
| 168 | mcp_http.py | `/mcp` | POST | API | **保留** | `pkg/api/mcp（A-07 恢复）` | LangBot 原生 MCP，带 API key 鉴权 |
| 169 | mcp_http.py | `/mcp` | GET | API | **保留** | `pkg/api/mcp（A-07 恢复）` | LangBot 原生 MCP，带 API key 鉴权 |
| 170 | mcp_http.py | `/mcp` | DELETE | API | **保留** | `pkg/api/mcp（A-07 恢复）` | LangBot 原生 MCP，带 API key 鉴权 |
| 171 | mcp_http.py | `/sse` | GET | API | **删除** | `—` | 旧 SSE MCP 端点在 A-07 未恢复 |
| 172 | mcp_http.py | `/messages` | POST | API | **删除** | `—` | 旧 SSE MCP 端点在 A-07 未恢复 |
| 173 | web_ext.py | `/api/extlib/stats` | GET | API | **暂缓** | `—` | 外部采集库后续接入 |
| 174 | web_ext.py | `/api/extlib/docs` | GET | API | **暂缓** | `—` | 外部采集库后续接入 |
| 175 | web_ext.py | `/api/extlib/toggle` | POST | API | **暂缓** | `—` | 外部采集库后续接入 |
| 176 | web_ext.py | `/api/extlib/schedule` | GET | API | **暂缓** | `—` | 外部采集库后续接入 |
| 177 | web_ext.py | `/api/extlib/schedule` | POST | API | **暂缓** | `—` | 外部采集库后续接入 |
| 178 | web_ext.py | `/api/extlib/settings` | GET | API | **暂缓** | `—` | 外部采集库后续接入 |
| 179 | web_ext.py | `/api/extlib/settings` | POST | API | **暂缓** | `—` | 外部采集库后续接入 |
| 180 | web_ext.py | `/api/extlib/files` | GET | API | **暂缓** | `—` | 外部采集库后续接入 |
| 181 | web_ext.py | `/api/extlib/files_clean` | POST | API | **暂缓** | `—` | 外部采集库后续接入 |
| 182 | web_ext.py | `/api/extlib/run` | POST | API | **暂缓** | `—` | 外部采集库后续接入 |
| 183 | web_ext.py | `/api/extlib/run_status` | GET | API | **暂缓** | `—` | 外部采集库后续接入 |
| 184 | web_ext.py | `/api/extlib/runs` | GET | API | **暂缓** | `—` | 外部采集库后续接入 |
| 185 | web_ext.py | `/api/extlib/delete` | POST | API | **暂缓** | `—` | 外部采集库后续接入 |
| 186 | web_ext.py | `/api/extlib/approve` | POST | API | **暂缓** | `—` | 外部采集库后续接入 |
| 187 | web_ext.py | `/api/extlib/kpage_state` | GET | API | **暂缓** | `—` | 外部采集库后续接入 |
| 188 | web_ext.py | `/api/extlib/kpage` | POST | API | **暂缓** | `—` | 外部采集库后续接入 |
| 189 | web_ext.py | `/api/extlib/kpage_delete` | POST | API | **暂缓** | `—` | 外部采集库后续接入 |
| 190 | web_ext.py | `/api/extlib/doc` | GET | API | **暂缓** | `—` | 外部采集库后续接入 |
| 191 | web_ext.py | `/api/extlib/translate` | POST | API | **暂缓** | `—` | 外部采集库后续接入 |
| 192 | web_ext.py | `/extlib` | GET | 页面 | **暂缓** | `—` | 外部采集库后续接入 |
| 193 | env_web.py | `/env` | GET | 页面 | **暂缓** | `—` | 运行环境页后续处理；当前只保留产品健康 |
| 194 | env_web.py | `/api/env/status` | GET | API | **暂缓** | `—` | 运行环境页后续处理；当前只保留产品健康 |
| 195 | env_web.py | `/api/env/install` | POST | API | **暂缓** | `—` | 运行环境页后续处理；当前只保留产品健康 |
| 196 | env_web.py | `/api/env/stop` | POST | API | **暂缓** | `—` | 运行环境页后续处理；当前只保留产品健康 |
| 197 | env_web.py | `/api/env/log` | GET | API | **暂缓** | `—` | 运行环境页后续处理；当前只保留产品健康 |

## 4. 本步实际落地清单

- `product/web_user/routes_shell.py`：`/`、`/writing`、`/agent` 302、静态、概览/设置状态、`/api/config`、只读技能。
- `product/web_user/routes_knowledge.py`：检索/问答/文档/知识页/主题/图谱/基础评估。
- `product/web_user/routes_docs.py`：文档管理 `/api/fs/*`、`/api/docs/*`、`/api/reprocess`、`/api/upload` 队列。
- `product/web_user/routes_dirsync.py`：目录同步 `/api/dirsync*`。
- `product/web_user/routes_graph.py`：`/nebula/universe/` 与 `/api/nebula*` 数据。
- `product/web_user/routes_materials.py`：`/api/agent/materials*` 兼容到 `kb_core.materials` + `ProductFileService`。
- 产品入口 `main.py` 已按手册 3.3 改为环境装配后调用 `langbot.__main__.main()`；完整 boot 注册同一套用户壳，并额外挂载 `/mcp`、`/api/v1`、`/admin`、`/llms.txt`（A-07）。

## 5. 明确差异（不藏）

- 文件管理与目录同步已落地；文章/目录/上传分区与接口在 `routes_docs.py` / `routes_dirsync.py`。
- 外部采集库、旧对话记录同步、运行环境页、完整评估器与图谱节点详情未迁入（当前 404）；对应路径已在上表逐条标记「暂缓」。
- 旧模型/技能写/手机配对入口当前 404，不冒充新设置页；智能体六节由产品设置承接。
- 完整 boot 额外挂载 `/mcp`、`/api/v1`、`/admin`、`/llms.txt`（A-07）；`tools/check_routes.py` 枚举最小产品壳并核对本表，完整 boot 由 `tools/smoke_a07_mcp.py`/`smoke_a07_backend.py` 验证。

