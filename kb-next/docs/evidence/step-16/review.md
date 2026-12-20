# 第 16 步独立复核

复核者：`step16-verifier`（只读复核；复核对象 `cabf977`，当前 HEAD；除本文件外未改仓库文件、未提交、未触碰生产 `rag-stack` 的数据或服务）。

依据：`docs/开发手册-知识中枢重大改版-v1.2-评审稿.md` 12.1、`docs/施工计划-第二步智能体改版.md`（v1.9），以及用户已明确的边界（文件管理第三步暂缓；知识图谱保持深色、只迁数据接入；旧智能体/旧微信登录态不迁移）。

## 结论

**VERDICT: needs_revision**（2 blocker / 2 high / 7 medium / 5 low）。

作者的构建数字基本属实：定向 40 passed、`smoke_step16` 33/33、`check.sh` 711+54、UI matrix/audit 60 页 FAIL:0，`main.py` 完整 boot 可启动且 `/healthz` 200；`ROUTE-MAP` 的 197 行与机器清单/实际路由一致，服务端没有 catch-all。但 `/writing` 的两个核心契约（写作 SSE 事件、资料区）和 `X-Forwarded-Prefix` 子路径均有可复现的功能缺陷，不能按现状验收第 16 步。

| 编号 | 级别 | 是否阻塞 | 摘要 |
|---|---|---|---|
| B1 | blocker | 是 | `/writing` 前端丢弃 `text` 与 `role_progress` 事件，写作请求的最终稿正文/五步进度不显示 |
| B2 | blocker | 是 | `X-Forwarded-Prefix` 下 `/writing` 与 `/nebula/universe/` 的 API 被双重加前缀，全部 404 |
| H1 | high | 是 | 写作分支不读取会话资料区（`kb_core.materials`），资料面板对写作请求无效 |
| H2 | high | 否 | 技能选择发送的 `skill` 被后端忽略；旧技能导入 UI/JS 与死链残留 |
| M1 | medium | 否 | `GET /api/config` 回传整份 `system.json`（含 `ai.model` 等非白名单字段） |
| M2 | medium | 否 | 保留的 `/api/nebula/doc/view` 的 docx 预览因缺 `mammoth` 依赖必然 500 |
| M3 | medium | 否 | 资料区上传上限写 20MB，但完整 boot 的 Quart 全局上限是 10MB |
| M4 | medium | 否 | 完整 boot 丢失 `/api/product/status`、`/api/about` 的 third_party/commit 等最小壳契约 |
| M5 | medium | 否 | 完整 boot 启用 `CORS: *` 且少了旧壳的安全响应头 |
| M6 | medium | 否 | 系统设置缺“采集/目录同步”节；部分“暂缓”范围超出用户明确决定，需确认 |
| M7 | medium | 否 | 客户端 `go()` 把未知 `?page=` 静默落到 dashboard；暂缓页不是显式 404/提示 |
| L1 | low | 否 | 最小壳 `/api/search` 参数/响应与完整壳不一致；最小壳重复注册 POST `/api/ask` |
| L2 | low | 否 | `pyproject.toml` 包数据未声明 `templates_user/**`、`static_user/**` |
| L3 | low | 否 | 若干测试断言是空断言，未覆盖上述 B1/B2/M1 |
| L4 | low | 否 | 其他一致性/健壮性问题（`--host` 被强制覆盖、stale 文案、配置写无锁、异常泄漏） |
| L5 | low | 否 | 暂缓清单与 12.1 保留清单的对照说明（非阻塞） |

## 发现明细

### B1（blocker，阻塞）`/writing` 丢弃 `text` 与 `role_progress` SSE 事件

- 位置：`src/langbot/templates_user/agent.html:1006-1092`（`handleEvent`）；`src/langbot/pkg/product/writing.py:2258`（`role_progress`）、`:2280`（`text`）；`src/langbot/pkg/product/webchat.py:1539`（写作分支转发 `text`）。
- 现象：写作分支的最终稿以 `{type:'text', text:...}` 发出，五步进度以 `{type:'role_progress', role, label, state, round, ...}` 发出；`agent.html` 只处理 `text_delta`、`progress` 等，既没有 `case 'text'`，也没有 `role_progress`，也没有 default 兜底。用户点击首屏“写制度/规范”示例卡（`ProductRouter` 实测会判为 `writing`）并发送后，聊天区只出现用户消息（可能加文件卡），最终稿正文不显示；起草→初审→详审→终审→交付/修订的状态和“未通过”也不显示。
- 根因：前端从旧 `agent.html` 复制了事件消费，但第 8 步产品写作流的事件类型是 `text` 而非 `text_delta`，并新增了 `role_progress`；第 16 步只迁了模板，没有补齐 12.1 要求的事件展示。后端测试（`tests/product/test_webchat.py:374-406`）只断言事件发出，不覆盖浏览器消费。
- 修复要求：`handleEvent` 增加 `text`（写入/替换当前 AI 气泡，保留 `_raw` 语义）和 `role_progress`（角色、轮次、started/completed/failed，`failed` 标“未通过”）；补前端契约测试（可对 `handleEvent` 做 DOM 单测，或在 Playwright 中注入事件断言可见文本）。
- 是否阻塞：**是**。这是 12.1“智能写作页”和“增加 role_progress 的可选展示和未通过状态”的明确要求，直接导致主写作路径对用户不可见。

### B2（blocker，阻塞）`X-Forwarded-Prefix` 下写作页/星图 API 双重加前缀

- 位置：`src/langbot/pkg/product/web_user/prefix.py:12-40`（服务端把 HTML/JS/CSS 中的 `'/api/` 等替换成 `'/前缀/api/`）；`src/langbot/templates_user/agent.html:738-742`（`B = location.pathname` 去掉 `/writing`，`API = p => B + p`）；`src/langbot/static_user/universe/universe.js:116-126`（`appBase()` 从 `location.pathname` 取前缀，`apiGet` 拼接）。
- 现象（实测）：临时起 `main.py` 后，带 `X-Forwarded-Prefix: /kb` 请求 `/writing`，返回 HTML 内已是 `API('/kb/api/chat/stream')`；带同一头请求 `/nebula/universe/universe.js`，返回 `'/kb/api/nebula/meta'`。而按网关真实行为（`gateway/kb_gateway.py:80-100` 去掉请求前缀并补头，浏览器地址栏仍是 `/app/trim.knowledgehub/writing` 或 `/kb/writing`），页面运行时 `B`/`appBase()` 也为 `/kb`，最终请求 `/kb/kb/api/...` 全部 404。只有主壳 `main.html` 没有运行时 B，能正常工作。
- 根因：旧代码已经同时带有“服务端改写”和“前端按 `location.pathname` 拼前缀”两套机制；迁移时两套都保留在 `agent.html`/`universe.js`，在真实子路径入口叠加成双前缀。现有测试只对 `/` 测 `X-Forwarded-Prefix`（`tests/product/test_step16_user_shell.py:215-223`；`tools/smoke_step16.py` 也只有 `/`），没有覆盖 `/writing` 和星图 JS；`test_gateway.py` 只测 `/api/version` 与 `/admin`。
- 修复要求：只保留一套前缀来源（推荐服务端改写统一负责，去掉 `agent.html` 的 `B`/`API` 双拼和 `universe.js` 的 `appBase()` API 拼接；页面内 `/?page=` 这类根路径则一并由服务端或统一 base 处理）；补 `/writing`、`/nebula/universe/universe.js` 的前缀测试，并在网关后真实跑一次页面。
- 是否阻塞：**是**。12.1 明确要求“经飞牛入口时静态/API/设置页路径正确”，且这是两个核心页面的全部 API 调用路径；即使另机验收安排在第 20 步，代码契约属于本步的 `prefix.py` 交付。

### H1（high，阻塞）写作分支不读取会话资料区（`kb_core.materials`）

- 位置：`src/langbot/pkg/product/webchat.py:1210-1219`（chat 分支用 `conversation['material_sid']` 读 `kb_materials.context_block`）；`:1174-1184`、`:1485`（writing 分支只传请求体里的 `materials`）；`src/langbot/templates_user/agent.html:1580`（请求体只有 `session_id/text/attachments/skill`，没有 `materials`）；`src/langbot/pkg/product/writing.py:1438-1446`（只把 `payload['materials']` 和 attachments 归一化）。
- 现象：用户通过写作页“素材”面板添加的资料落在 `kb_core.materials`（会话 sid）；进入 chat 分支时会被读入 prompt，但进入 writing 分支时 `_stream_writing` 没有按 `conversation['material_sid']` 读取，前端也不发送 `materials`，因此写作请求完全看不到这些资料。12.1 明确要求“旧资料区 `rag_pm_sid` 的问答资料仍兼容”，第 16 步产物把“素材”面板作为写作页核心卖点，但只在 chat 分支生效。
- 根因：`_stream_writing` 沿用第 8 步的 `materials` 显式入参，没有像 `_stream_chat` 一样补上会话资料读取；前端与后端对“资料从哪来”的契约不一致。
- 修复要求：在 `_stream_writing` 内按 `conversation.get('material_sid') or conversation['uuid']` 读取 `kb_materials.context_block`/`as_evidence`，与 `materials`/`attachments` 合并进写作请求；或将前端改为传会话资料列表。顺便补一条测试：给会话加资料→走 writing 分支→断言写作运行器收到 `materials` 非空。
- 是否阻塞：**是**（写作页资料区是 12.1 迁移项；对写作请求完全失效）。

### H2（high，不阻塞）技能选择无效；旧技能导入 UI/JS 与死链残留

- 位置：`src/langbot/templates_user/agent.html:1580`（发送 `skill: curSkill`）；`src/langbot/pkg/product/webchat.py:1114-1127`（`stream_events` 无 `skill` 参数）、`:1210`（总是 `_skill_context(text)` 自动匹配）；`src/langbot/templates_user/agent.html:694-730`、`:1267-1309`（旧“导入 / 安装技能”面板与 `importSkillPack/importSkillUrl`，调用已不存在的 `/api/skills/import`、`/api/skills/import_url`）；`:589`（“外部采集库”链接），`:1719`（`settings#dirsync` 死链）。
- 现象：技能面板仍可点、选中后界面显示“本轮指定技能：X”，但后端不读取 `skill`，实际仍按文本自动匹配；旧 `rag-stack/agent/web.py:140,160` 是接受 `skill` 的。旧导入面板的按钮已不可达（没有 `data-act="help"` 触发器），但 DOM 仍在、JS 仍在调 404 接口；`/?page=extlib` 在 `main.html` 的 `PAGES` 中不存在，会落到 dashboard。技能空态文案还写“技能安装与管理工作在扩展中心接入”。
- 根因：模板从旧 `agent.html` 裁剪时只移除了入口按钮，未清理对应 DOM/JS；产品 `stream_events` 没有承接旧的显式 skill 参数，页面也没有改成只读/跳设置。
- 修复要求：二选一——后端支持显式 skill 并在 chat/writing 分支使用；或按 12.1 将技能按钮改为只读/跳转到“设置→智能体”，删除选择与导入相关 DOM/JS/死链。清理“扩展中心”“模型服务”等已不存在的指引。
- 是否阻塞：否（核心页面可用），但属于 12.1 明确要求的“不再提供在聊天页改流程/技能入口”，建议随本轮一起修。

### M1（medium，不阻塞）`GET /api/config` 回传整份旧 `system.json`

- 位置：`src/langbot/pkg/product/knowledge_settings.py:154-184`（`_merge` 把旧文件全部键并入默认值）、`:209-210`（`public_config` 直接 `deepcopy(load())`）；`src/langbot/pkg/product/web_user/routes_shell.py:268-270`。
- 现象：写路径有白名单（`SPEC` 只放行知识侧字段，拒绝 `ai.model`），但读路径把 `system.json` 里的所有键原样返回：旧的 `ai.model`、`upload.inbox_dir`/`upload.doc_dir`（绝对路径）、以及任何历史遗留键都会出现在 `/api/config` 响应中。作者 README 声称“只允许知识侧白名单字段，不含 `ai.model`/模型密钥”，实际只保证了写入。若 `system.json` 被历史工具写入其它敏感字段，也会一并回传。
- 根因：`load()` 只做了“默认值+原文件”的浅合并，没有按 `SPEC`/白名单做读过滤；测试只覆盖 POST 拒绝（`tests/product/test_step16_user_shell.py:201-211`），未覆盖 GET。
- 修复要求：`public_config` 仅返回 `DEFAULT` + `SPEC` 对应的知识侧字段（以及 `_saved_at` 等明示字段）；丢弃 `ai.model` 和其它未知键；如有需要，将 `ai.model` 作为只读投影单独、显式返回。补 GET 过滤测试。
- 是否阻塞：否。

### M2（medium，不阻塞）保留的 docx 预览因缺 `mammoth` 不可用

- 位置：`src/langbot/pkg/product/web_user/doc_preview.py:39-40`（`import mammoth`）；`pyproject.toml:8-57` 依赖列表无 `mammoth`；`src/langbot/pkg/product/web_user/routes_graph.py:200-215` 调用预览。
- 现象：`ROUTE-MAP` 第 18 行把 `/api/nebula/doc/view` 标为**保留**，但用仓库 `.venv` 实测 `doc_preview.render(<docx>)` 直接 `ModuleNotFoundError: No module named 'mammoth'`，`/api/nebula/doc/view` 对 docx 返回 500 页面（“转换失败：No module named 'mammoth'”）。旧 `rag-stack` 的 venv 有这个包，kb-next 没有。
- 根因：迁移 `doc_preview` 时只加了 `openpyxl`、`markdown`、`python-docx`，漏了 docx→HTML 的 `mammoth`；验收没有点开 docx 预览。
- 修复要求：在 `pyproject.toml`/`uv.lock` 加入 `mammoth`（或提供纯 python-docx 的降级渲染），并加一条 docx 预览测试。
- 是否阻塞：否（但“保留”路由实际不可用，属于 ROUTE-MAP 口径问题）。

### M3（medium，不阻塞）资料区上传声称 20MB，实际全局上限 10MB

- 位置：`src/langbot/pkg/api/http/controller/main.py:17,70`（`MAX_FILE_SIZE = 10MB`，`MAX_CONTENT_LENGTH = MAX_FILE_SIZE`）；`src/langbot/pkg/product/web_user/routes_materials.py:20,114`（20MB 检查）；`src/langbot/templates_user/agent.html:683`（界面“单份 20MB”）。
- 现象：完整 boot 下 Quart 在进入路由前就以 10MB 拒绝请求，返回 `File size exceeds 10MB limit...` 英文 400；`routes_materials` 的 20MB 分支永远不会到达。`/api/chat/upload` 同样受 10MB 影响（其内部还另有 30MB 常量）。旧 `rag-stack` 的全局上限是 `RAG_MAX_UPLOAD_MB` 默认 200MB，20MB 资料区可正常上传。
- 根因：直接沿用了 LangBot `HTTPController` 的全局 10MB 配置，没有为产品上传路由调整；界面、路由、框架三层断言不一致。
- 修复要求：统一上限（如产品 20MB/30MB 或资料区 20MB），为该路由设置足够 `max_content_length`，并统一中文错误；界面/测试跟随同一常量。
- 是否阻塞：否。

### M4（medium，不阻塞）完整 boot 丢产品基础接口/字段，和最小壳不一致

- 位置：`src/langbot/pkg/product/app.py:145-166`（`/api/product/status`，仅 `create_app` 注册）、`:133-143`（`/api/about` 含 `third_party` LangBot 署名与 `commit`）；`src/langbot/pkg/product/web_user/routes_shell.py:119-145`（完整 boot 的 `/api/about` 无 `third_party`、无 `commit`；`/api/version` 无 `commit/profile/edition`）。
- 现象：`main.py` 切到完整 boot 后，真实产品路由表（实测 114 条）没有 `/api/product/status`；`/api/about` 不再返回第三方清单/LangBot 署名，`/api/version` 字段缩水。`/admin/` 等未知路径的 404 也从最小壳的 JSON 变成 Quart 默认 HTML（完整 boot 未注册产品 404 handler）。
- 根因：`create_app` 和 `BuildAppStage` 是两套宿主，用户壳只补了部分接口；第 2 步验收过的 `/api/product/status` 与许可署名没有在完整 boot 补挂。
- 修复要求：把 `/api/product/status`、404 JSON、`/api/about` 的 `third_party/commit` 等补到完整 boot 的共享注册里（或明确废弃并在文档/测试中同步），避免两套壳契约分叉。
- 是否阻塞：否（V1 曾验收 `product/status` 和 `/api/about` 许可信息，建议恢复）。

### M5（medium，不阻塞）完整 boot 的跨域/安全响应头回归

- 位置：`src/langbot/pkg/api/http/controller/main.py:67`（`quart_cors.cors(self.quart_app, allow_origin='*')`）；旧壳 `rag-stack/rag_utils.py:275-352` 有 `CSP`、`X-Frame-Options SAMEORIGIN`、`X-Content-Type-Options`、`Referrer-Policy`、`Permissions-Policy`，且 CORS 只在 `RAG_CORS_ORIGINS` 配置时开启。
- 现象：完整 boot 暴露的产品 API（检索/问答/资料/配置/设置写接口）允许任意 Origin 跨域读取；旧壳的安全头全部没有。当前只绑 `127.0.0.1`（实测 `enforce_safe_baseline` 强制），所以不等于公网暴露，但同机浏览器上的恶意页面可跨域访问本机产品 API，且页面可被任意站点 frame。
- 根因：直接复用 LangBot 上游 Quart 控制器，未把旧产品的安全中间件迁过来。
- 修复要求：产品路由层加回安全响应头（至少 `X-Content-Type-Options`、`Referrer-Policy`、`X-Frame-Options`/CSP 按飞牛同源入口评估）；CORS 改白名单或关闭（同源页面不需要 `*`）。
- 是否阻塞：否（建议生产切换前关闭）。

### M6（medium，不阻塞）系统设置“采集/目录同步”节缺失；“暂缓”范围需用户确认

- 位置：`src/langbot/templates_user/main.html:369-373`（只有 `general/gen/graph/task/about` 五节）；`docs/开发手册-知识中枢重大改版-v1.2-评审稿.md:1359,1385` 12.1 要求“系统设置：保留知识/生成/自动任务/采集/关于等节”，12.2 写“对应的知识/调度设置保留在 `gen`/`task`/`dirsync` 等节”；`docs/ROUTE-MAP.md` 中 71 条暂缓含 7 条 dirsync、20 条 extlib、5 条 conv sync、5 条 env、18 条文件管理相关及旧知识管理页/图谱节点详情等。
- 现象：用户只明确“文件管理（第三步）暂缓”，作者把目录同步、外部采集、旧对话同步、运行环境、旧知识管理页、完整评估器、图谱节点详情也一并标暂缓；其中“采集/dirsync 设置节”是 12.1/12.2 明写要保留的知识设置，新壳 UI 与 `/api/dirsync*` 都不可用。这些不是 catch-all 吞掉（见 M7/验证），但属于范围扩张。
- 根因：作者在 `施工计划 v1.9` 中自行把这些列入暂缓，施工文档没有给出用户对这些项的明确确认。
- 修复要求：请 lead/用户确认“文件管理”是否覆盖目录同步/外部采集/旧对话同步/运行环境；若不覆盖，应至少保留 `dirsync` 知识设置节（可只读/提示后续接入），并在 ROUTE-MAP 标明确认来源。
- 是否阻塞：否（但作为独立判断，不能把作者的“暂缓”口径直接当作已获用户同意）。

### M7（medium，不阻塞）客户端把未知 `?page=` 静默吞成 dashboard

- 位置：`src/langbot/templates_user/main.html:485`（`if (!PAGES[page]) page = 'dash'`）、`:797`（初始化同样兜底）；`src/langbot/templates_user/agent.html:589`（`/?page=extlib`）、`:1719`（`/?page=settings#dirsync`）。
- 现象：服务端没有 catch-all（见验证），但旧页面地址如 `?page=extlib`、`?page=conv`、`?page=dirsync` 会被客户端静默显示为知识概览；写作页仍摆着“外部采集库”链接，点击后落到 dashboard，用户无法知道该功能是暂缓而非故障。
- 根因：为了让 `/?page=...` 直接打开对应视图，`go()` 对未知页面做了默认分支，没有为暂缓页面提供显式状态。
- 修复要求：暂缓/未知页显式展示“该入口第 X 步接入/暂缓”提示或返回 404；删除模板中不再可用的链接（`?page=extlib`、`settings#dirsync` 等）。
- 是否阻塞：否（但正是“暂缓被隐式 catch-all 吞掉”的风险点）。

### L1（low，不阻塞）最小壳/完整壳接口契约细节不一致

- `src/langbot/pkg/product/web_user/routes_knowledge.py:39-81` 的 `/api/search` 只支持 `q/k/slim/max_text`；最小壳 `app.py` 的 `/api/search` 还支持 `min_sim/min_bm25/nocache`、返回 `index_size` 与 `X-KB-Cache`。完整 boot 下旧调用者的这些参数会被静默忽略。
- `routes_knowledge.py:124` 用 `has_rule(app, '/api/ask')` 默认方法 GET 判断，最小壳已注册 POST 时仍会再注册一条 POST `/api/ask`（实测最小壳路由表出现两条 POST `/api/ask`）；应传 `method='POST'`。
- 建议把 `/api/search` 参数与响应统一到 `KnowledgeService` 的一条实现。

### L2（low，不阻塞）打包数据未包含用户壳资源

- `pyproject.toml:74-94` 的 `package-data` 只有 `templates/**` 等，没有 `templates_user/**`、`static_user/**`；当前是 editable 安装所以可用，一旦做非 editable wheel/fpk，用户壳模板与 31 个静态文件会缺失。生产若继续 editable 运行可暂缓，但建议补包数据并加安装后冒烟。

### L3（low，不阻塞）测试断言存在空断言/覆盖缺口

- `tests/product/test_step16_user_shell.py:118-120` 断言 `data-sec="model/skills/mobile"` 不存在，但新模板使用 `data-set`，这些断言即使旧节存在也恒真。
- `test_prefix_rewrite_and_static` 只测 `/` 的 HTML，`smoke_step16` 的前缀检查也只有 `/`；没有覆盖 B2。
- `test_knowledge_config_whitelist` 只测 POST 拒绝，未测 GET 过滤（M1）。
- UI `writing_no_import` 只查精确文本“导入技能？”，无法发现隐藏的“导入 / 安装技能”面板（H2）；没有模拟 `text`/`role_progress` 事件（B1）。

### L4（low，不阻塞）其他一致性与健壮性

- `src/langbot/pkg/product/entry.py:17-21,42-43`：`--host` 虽可传，但 `load_config` 的 `enforce_safe_baseline` 强制 `api.host=127.0.0.1`，CLI 帮助与实际行为不一致（安全上更严格，但应说明）。
- 根 `main.py:1-7` 文档仍写“第 2 步只启动最小开发核心…第 6 步后再改”，已过期。
- `agent.html:998` `ensureSession` 发 `{channel:'web'}`，后端只认 `source`（默认恰好是 `web`），属于偶然生效的字段错位。
- `knowledge_settings.save` 无锁，两个并发 POST `/api/config` 可能后写覆盖先写；单用户影响低。
- 多个路由把 `str(exc)[:160]` 直接返回前端，可能带出内部路径/异常细节；本地单用户可接受，但建议统一错误码+日志、不回显异常文本。
- `prefix.py` 对所有 HTML/JS/CSS 做字符串替换，文档预览正文 `/api/nebula/doc/view`、`/api/nebula.js` 数据若含 `'/api/`/`"/api/` 字样会被改写；建议只在 URL 属性/JS 字符串字面量上下文改写，或改为运行时注入一次 base。
- `agent.html` 首屏 readiness 仍写“设置 → 模型服务（填 API Key，先点测试连接）”，但该节已移除，链接落到 `settings#general`。

### L5（low，不阻塞）暂缓清单与 12.1 保留清单对照

服务端 71 条暂缓均为显式未注册（无 catch-all），其中：
- 文件管理相关（上传/目录树/新建改名移动删除/查重/入库触发等）——用户明确暂缓，**不阻塞**；
- 目录同步、外部采集、旧对话同步、运行环境、旧知识管理页、图谱节点详情、完整评估器——不在 12.1 的“保留”清单主体内（`采集`/`dirsync` 设置节除外，见 M6），作者的暂缓口径可接受但需 lead/用户确认；
- 明确标注的“保留（空汇总）/（空清单占位）/（基础版）”路由确实只是占位（`/api/conversations`、`/api/docs/unlisted`、`/api/eval`），没有伪装成完整功能；`/donate/<path:fn>` 因静态目录无 `donate/` 实际恒 404（表里已注明“资源缺失时 404”）。

## 复核验证（实际执行）

均在临时根/临时端口下复跑，未触碰生产 `rag-stack` 的数据/服务：

1. 定向测试：
   `.venv/bin/python -m pytest tests/product/test_step16_user_shell.py tests/product/test_webchat.py tests/product/test_knowledge_api.py tests/product/test_step12b_settings.py -q` → **40 passed**（与证据一致）。
2. 真实 boot 冒烟：`.venv/bin/python tools/smoke_step16.py --json` → **pass=true，33/33 checks**，临时 root 启动约 11s（与证据一致）。
3. 全量检查：`./scripts/check.sh` → **EXIT=0，711 passed + 54 passed**（与证据一致）。
4. 产品入口启动（临时环境，端口 18766）：
   `KB_PROFILE=dev KB_ROOT=... KB_OUTPUT_DIR=... LANGBOT_DATA_ROOT=... KB_MODEL_PATH=... KB_ONNX_MODEL=... .venv/bin/python main.py --profile dev --port 18766 --host 127.0.0.1`
   → `/healthz` 200（含 `knowledge_ready:true`）；`/`、`/writing` 200；`/agent` 302 → writing；`/admin/`、`/api/v1`、`/mcp`、`/api/update/status`、`/api/im/health`、`/api/skills/import`、`/api/models`、`/api/mobile/status`、`/api/writing/run` 均 404；`/api/search`、`/api/docs`、`/api/kpages`、`/api/eval`、`/api/nebula/meta`、`/static/ui-v2/shell.css`、`/nebula/universe/` 均 200。
5. ROUTE-MAP 对账：临时 boot 的真实路由表与 `docs/legacy-routes.json`/`docs/ROUTE-MAP.md` 比对——197 行齐全；全部“保留”路径（含 converter 路由）存在；全部“暂缓/删除/迁入设置”路径**未注册**（`NONKEEP PRESENT 0`）；无 catch-all 路由；`scripts/map_routes.py --out /tmp/...` 与仓库 `ROUTE-MAP.md` `diff` 为空（0 差异）。
6. 前缀实测（见 B2 复现）：`curl -H 'X-Forwarded-Prefix: /kb' /writing` 得到 `API('/kb/api/chat/stream')`；`/nebula/universe/universe.js` 得到 `'/kb/api/nebula/meta'`。说明只在 `/` 测试会漏掉。
7. docx 预览：`.venv/bin/python -c "doc_preview.render(docx)"` → `ModuleNotFoundError: No module named 'mammoth'`；`importlib.util.find_spec('mammoth')` 为 False。
8. UI 巡检：临时空知识根启动 18766，用 `rag-stack/venv/bin/python tools/ui/matrix.py --url http://127.0.0.1:18766/ --out /tmp/kb16-ui-matrix`、`audit.py ... --out /tmp/kb16-ui-audit` → **各 60 项 FAIL:0**（与证据一致；说明页面布局在多端成立，但上述事件/前缀缺陷不在其检查范围内）。
9. 工作区：`git status --short` 仅新增本 `review.md`；生产 8765/8767 未操作；未 commit。
   - 复核过程副作用说明：一次临时脚本未调用 `prepare_root`，误用默认数据根在 `kb-next/data/`（已 `.gitignore`）生成了 `config.yaml`/SQLite/migration-backups 等运行时文件，未触碰 `rag-stack` 生产数据，也不在 git 变更中。

## 对被复核声明的核对

- “main.py 已改为完整 LangBot boot；BuildAppStage 注册 Quad 用户壳；新增 web_user 包；/agent 302 /writing；旧 /admin、/api/v1、/mcp、/api/im、/api/update 仍 404”：**属实**（实测）。
- “用户壳含智能写作、知识概览、语义检索、只读文档库、知识页、深色星图、评估（基础）、知识设置五节；文件管理后续”：页面/接口存在，**属实**；深色星图样式未改、数据经 `legacy_graph → kb_core.knowledge.wiki_compiler/kb_core.stats`，未引入 Flask/8766/8767/MCP/第二个后台（全仓 grep 无命中）。
- “197 条旧路由逐条写入 ROUTE-MAP，71 条暂缓”：**属实**；服务端未被 catch-all 吞掉；但客户端 `?page=` 有隐式兜底（M7）。
- “smoke 33/33；定向 40 passed；check.sh 711+54；UI matrix 60 项 FAIL:0、UI audit 60 页 FAIL:0；kbp.sh 和 main.py 启动 /healthz 200”：**数字复跑一致**（`kbp.sh` 未在本复核重启服务，改用等价临时环境 `main.py` 启动验证；作者证据文件中的 `kbp-start.txt` 记录存在）。
- “没有旧技能导入入口”“技能只读”“资料区一致”：**部分属实**——导入按钮不可达但 DOM/JS 残留且技能选择无效，资料区在写作分支不生效（H1/H2）。

## 是否建议进入第 17 步

**不建议。** 先修复 B1（写作事件消费）、B2（单前缀来源）、H1（写作分支读取会话资料），并处理 H2/M1/M2/M3 后再复核；第 17 步的智能体六节不应在这些基础契约未闭合时开工。
