# 知识中枢全量代码审计（2026-12-22）

> 审计性质：**只读**。审计期间未修改产品代码、配置、服务；只新增本记录。
> 审计对象：`/vol2/@appdata/trim.knowledgehub/rag-stack`（旧站 + `kb-next` 全量移植）。
> 基线：HEAD `db90037`，版本 **1.3.0**（`v1.3.0` 标签）。
> 方法：仓库卫生、旧站 Python、kb-next 核心、前端/集成、LangBot 移植五个只读子审计，加主审计的运行时/版本核对；所有测试都在临时数据根或只读生产快照上执行。

## 0. 结论速览

- **四个服务 active**：`kb-next`、`kb-next-gw`、`kb-api`、`kb-app-legacy`；生产 `/api/about` 均为 **1.3.0**。
- **kb-next 静态与测试通过**：251 个文件编译通过，`ruff` 通过，边界/云/路由门禁通过；`tests/product + tests/native_agent` **828 passed**，`tests/kb_core + tests/legacy` **73 passed**，合计 **901 passed**。
- **旧站静态门禁通过**：`tools/pycheck.py` 202 个文件无语法错误、无未定义名字；但旧测试有 **5 项失败**，旧壳 UI 巡检有 **2 组过时断言**（见 §2.4/§3）。
- **发现 1 个阻断级安全缺陷、2 个阻断级功能/数据缺陷、12 个高/中优先缺陷**，另有若干需求缺口、低优先缺陷和垃圾文件；详见下文。
- **WPS 首轮同步已于 10:23:37 完成**：处理 4058 个文件，新增 632、未变 572、跳过 2850、失败 4，WPSDCS 当前 713 个文件约 47MB；后续按 10 分钟增量。知识库本轮工作已按用户要求暂告一段落，本审计不改变它。
- **台账**：缺陷见 `docs/audit/2026-12-22-bug-ledger.md`，清理见 `docs/audit/2026-12-22-garbage-ledger.md`，非功能见 `docs/audit/2026-12-22-nonfunctional-audit.md`。
- **非功能补充**：新增 A-50（大文档只保留前 70 块，今日 100 篇截断告警）与 A-51（WPS 首轮 4 个失败文件）。
- **隔离验证补充**：A-52 旧报告 `PHASE3_REPORT.md:128` 含真实 API key（交接记录指出，未读取/未打印）；G-08 移除验证通过但需同步 `THIRD-PARTY-NOTICES.md`；G-09 暂缓。首次清理命令被安全规则 `find.delete-git-metadata` 拦截，未删除任何文件；已建回退 tag 与备份 tar。详见 `docs/audit/2026-12-22-garbage-ledger.md` §5。
- **版本口径**：代码实际是 **1.3.0**，不是 1.5；仓库中没有 1.4/1.5 的发布记录，WPS 同步上线后未升版、CHANGELOG 也没有对应条目。是否升 1.5、何时升，见 §2.5 V-01。

## 1. 垃圾与文件卫生（G 系列）

已验证、删除风险低（等待用户确认后清理；本轮未删除）：

| 编号 | 路径 | 体积/数量 | 判定 |
|---|---|---:|---|
| G-01 | 仓库内 `__pycache__`、`*.pyc`（不含 venv/data/sources） | 168 目录 / 1500 文件 / 25.5MB | 可再生成，高置信垃圾 |
| G-02 | `agent/`、`channels/`、`writing_v2/`、`doc_templates/`、`wiki/`、`kb-next-dev/` 等空目录 | 0 字节 | 旧智能体/旧构建残留 |
| G-03 | `.ruff_cache/`、`kb-next/.ruff_cache/`、`kb-next/src/langbot/pkg/agent/native/localagent/.ruff_cache/`、`kb-next/.pytest_cache/`、`kb-next/src/knowledgehub.egg-info/` | 约 204KB | 可再生成 |
| G-04 | `docs/tools/md2docx.py.bak` | 12.7KB | 手工备份，已被 `*.bak*` 忽略 |
| G-05 | `docs/evidence/release-integrity/clean-install/__pycache__/` | 34KB | 证据目录里唯一的编译缓存 |
| G-06 | `kb-next/docs/shots/` | 61 文件 / 9.4MB | 巡检生成物，未被跟踪文档引用 |
| G-07 | `static/knowledgehub.fpk`、`static/知识中枢.fpk`、`qr_login.png`、`static/qr_login.png` | 约 702KB | 2026-12-05 的旧包/过期登录二维码，无当前引用 |
| G-08 | `static/graphology-core.js`、`static/cosmos.js`、`static/graphology.min.js`、`static/sigma.min.js` | 4 个已跟踪文件 | 全仓无引用；`graphology-core.js` 是 48 字节的 `Not found` 占位，`node --check` 失败 |
| G-09 | 根目录旧报告：`AUDIT_REPORT.md`、`AUDIT_TASK.md`、`IMPROVEMENT_REPORT.md`、`PHASE2_REPORT.md`、`PHASE3_REPORT.md`、`VERIFY_REPORT.md`、`SYSTEM.md`、`TASK_INGEST.md`、`TASK_KB_TOOL.md`、`TASK_PHASE2.md`、`WRITING_FLOW.md` | 11 文件 / 112.6KB | 已跟踪；引用旧路径和已移除模块，不在打包范围内；删除后 git 历史仍保留 |
| G-10 | `.agent-teams/archive/knowledgehub-step5/team.json`、`step6/team.json`、`.agent-teams/retired-members.json` | 约 195KB | 已跟踪的旧团队归档，无产品/文档引用 |
| G-11 | `docs/README` 引用的 `docs/知识中枢-用户手册.pdf` 不存在；`dist/用户手册.pdf` 仍是 12-05 的旧版 | — | **只记录**：`docs/README` 链接失效；`dist/用户手册.pdf` 比 `docs/用户手册.md`（12-21）旧。保留 PDF 直到决定重新生成或改链接 |
| G-12 | `docs/migration-review-v5.md` 与 `docs/迁移方案_评审与修订_v5.md` | 2 文件 / 33.7KB | sha256 相同；两个文档都已从 README 链接，删除前需同步改链接 |

需要用户决定（都在运行/证据目录，不能按普通垃圾处理）：

| 编号 | 路径 | 体积 | 情况 |
|---|---|---:|---|
| D-01 | `backups/` | 202MB，11 个目录 | **当前回退副本约 45MB**（docs-switch、graph-pre/0400/gateway、picker、docs-three）建议保留；**1.1 时代历史副本约 157MB**（code-switch、1.1-pre、langbot-full、slack、release-1.2）可另行确认后删。几个备份里的 `langbot.db` sha256 不同，不是重复文件；删掉会失去 1.1 时代数据库快照 |
| D-02 | `shots/` | 51MB，300 文件 | 巡检生成物；`docs/shots` 是软链；文档里 35 个唯一引用只有 3 个还实际存在。可重新生成，但删除会让文档引用失效 |
| D-03 | 旧日志（`logs/night.log.1/.2`、2026-12-20 前 119 个日志、`logs/dsh/`、`logs/opt_test_*`） | 约 36MB | 运行目录，当前日志/pid/lock 必须保留；旧日志可删，但需确认 |
| D-04 | `.dsh-wiki-rag/logs/` | 约 160KB | 受保护路径，无法读取内容；归属/用途待确认 |
| D-05 | `docs/会话存档/` | 12MB | 原始会话证据，按此前口径保留 |

必须保留（容易误删）：

- 运行数据：`sources/` 9.7G、`venv/` 8.2G、`kb-next/.venv/` 1.5G、`data/` 1.3G、`models/` 453M、`inbox/` 32M、`exports` 软链、当前 `logs/` 活动日志。
- 证据链：`docs/evidence/`、`kb-next/docs/evidence/`（756 个文件，24MB）、`docs/screenshots/`、`docs/design/`、`docs/mac/`、`docs/donate/`。
- 用户交付物：`docs/*.docx|pdf`、`dist/用户手册.pdf`、`docs/会话存档/`。
- 许可：`LICENSE`、`kb-next/LICENSE`、`LICENSES/`、`THIRD-PARTY-NOTICES.md`。
- 证据完整性风险：`kb-next/docs/evidence/step-23/slack-quick-setup-20261221/` 下 `check.log`、`slack-setup-1440.png`、`slack-setup-390.png` 目前未跟踪且被 `.gitignore` 忽略；建议后续 `git add -f`，不要删除。
- `inbox/对话/豆包/*.bak.*`（26 个，259KB）是用户内容，不是仓库垃圾。

## 2. 缺陷清单（A 系列）

### 2.1 P0 阻断（建议最先修）

**A-01【Blocker·安全】旧站 `/api/docs/delete` 反斜杠路径穿越，`delete_files=true` 可删工作目录外任意文件/目录**
- 位置：`app.py:2266、2285、2315、2328、2380`；根因在 `docroots.py:177、184`。
- 根因：校验用 `rel.startswith('/') or '..' in rel.split('/')`，只按正斜杠切分；反斜杠路径 `..\\..\\x` 能通过。`docroots.abs_of` 随后把 `\` 统一成 `/` 再拼接，`os.remove`/`shutil.rmtree` 实际执行越界路径。目录分支还会递归删除。
- 证据：`docroots.abs_of('..\\..\\..\\tmp')` 解析到工作目录外；`docroots.is_extra` 为 False；静态复现未实际调用删除请求。
- 修法：在 `docroots` 增加统一校验/安全解析，拒绝反斜杠、拒绝任何 `..` 段，`realpath` 后必须落在主目录或对应附加来源内；`/api/docs/delete`、`/api/reprocess` 等入口全部改用它。
- 验证：临时 workdocs + 外部文件/目录，POST 反斜杠路径 + `delete_files=true` 必须 400 且外部文件仍在；对目录同理；正常路径删除仍通过。

**A-02【Blocker·功能】LangBot 24/35 个渠道适配器的运行平台键与配置/白名单平台键不一致**
- 位置：`kb-next/src/langbot/pkg/platform/botmgr.py:2956、2583`（运行时用 `type(adapter).__name__`）；`kb-next/src/langbot/pkg/product/channels.py:97-119、187-192、395-414、1050、1454-1456`（产品用 manifest ID 归一化）；`webchat.py:567`、`settings-agent.js:911`。
- 现象：UI/配置以 `telegram-omni` 等 manifest ID 存白名单，入站消息到达时平台是 `TelegramAdapter`，`normalize_platform` 得到 `telegramadapter`，gate 判 `not_in_allowlist`。已复现：`TelegramAdapter -> telegramadapter`，`telegram-omni -> telegram-omni`。受影响包括 Telegram、Discord、Slack、LINE、KOOK、WhatsApp、Zalo、OneBot、Matrix 等；微信/QQ/企业微信/钉钉/飞书因已有别名表仍正常。
- 修法：运行时平台标识统一成适配器 manifest 的稳定 ID（或建立覆盖全部适配器的映射并把白名单/owner_sender_id/gate 三处统一到一个函数）。建议优先改 `MessageContext.platform` 的来源，而不是逐个补类别名。
- 验证：遍历全部 35 个 manifest 断言 `normalize_platform(runtime_class) == normalize_platform(manifest_id)`；用 `telegram-omni` + `TelegramAdapter` 跑 `gate_decision` 必须 allowed；真实入站消息走通。

**A-03【High·数据/可靠性】WPS 同步中途落盘的 manifest 会丢掉尚未处理的全部文件**
- 位置：`kb-next/src/langbot/pkg/product/wps_sync.py:1082-1087`、`1067-1069`、`1093-1095`。
- 根因：每处理 5 个文件就把 `self._manifest["files"] = new_files` 写盘，而 `new_files` 只包含已处理项。遇到授权/限流异常或进程中断，磁盘上的 manifest 缺了未处理文件；下一轮把这些未变文件都当新增重下，失败重试时间戳也会丢。
- 修法：检查点必须保留未处理旧条目（`{fid: old for fid in old_files if fid not in new_files} | new_files`），或只在完整成功结束后写最终清单；删除计数只能在完整扫描后更新。
- 验证：假 CLI 20 个文件，第 7 个抛限流，断言 manifest 仍保留全部 20 条且下一轮不会重读未变文件；补回归测试。

### 2.2 P1 高优先（安全性/正确性/需求缺口）

**A-04【High】上传上限不一致：Flask 200MB 拦在 1GB 单文件之前**
- 位置：`rag_utils.py:280`（`RAG_MAX_UPLOAD_MB` 默认 200）、`config.py:102、110`（`MAX_UPLOAD_MB=200`、`MAX_FILE_MB=1024`）、`upload_handler.py:113`、`deploy/.env.example:27`。
- 现象：200MB~1GB 单文件、多文件总大小大于 200MB 的文件夹上传会先被 Flask 413 拒绝，绕过了业务层“单文件 1GB”的口径。
- 修法：统一从配置取上限，`MAX_CONTENT_LENGTH` 至少不小于 `MAX_FILE_MB`，并明确多文件总量策略；同步文档/安装器注释。验证：断言 `MAX_CONTENT_LENGTH >= MAX_FILE_MB`；201MB 假流不再提前 413。

**A-05【High·需求缺口】插件/ Runner 的知识 API 在核心侧被删，SDK 仍然对外承诺**
- 位置：核心 `kb-next/src/langbot/pkg/plugin/handler.py:1116-2312` 已无 `RETRIEVE_KNOWLEDGE` 等 action；SDK 仍暴露在 `sdk/src/langbot_plugin/entities/io/actions/enums.py:81-101`、`langbot_api.py:668、689、887、907`、`runner/resources.py:453、608、626`、`external_tools.py:614-625`；`api/application/execution.py` 已无对应 operation；`plugin_capabilities.py:17-31` 无知识/MCP 能力。
- 现象：上游 v4.12.3 插件调用 `ctx.retrieve_knowledge(...)`、`list_knowledge_bases()`、嵌入/重排 API 或 `langbot_retrieve_knowledge` 工具，会得到 unknown-action/失败；用户要求“只替换自带知识库/RAG”，不能以删除插件 API 代替。
- 修法：把 `retrieve_knowledge*` 路由到知识中枢 `kb_core` 检索；`list_knowledge_bases` 返回知识中枢描述或明确不支持；嵌入/重排要么实现，要么明确下线并同步 SDK/能力声明。补 action 注册、能力授权与验证。

**A-06【High·需求缺口】LangBot workflow 的 `knowledge` 节点被移除，没有知识中枢替代**
- 位置：`kb-next/src/langbot/pkg/workflow/graph.py:31、164`（CATALOG 无 `knowledge`）、`steps.py:21-31、119-197`（无 dispatch）、`flow.py:25`（重试列表无 `knowledge`）；上游实现见 `langbot-research/LangBot/src/langbot/pkg/workflow/steps.py:168-181`。
- 现象：已有/导入的 `type: knowledge` workflow 校验失败或无法执行；目前只能用通用 `tool` 节点手动替换，不是透明移植。
- 修法：重新引入 shape 兼容的 `knowledge` 节点，背后调用 `kb_core` 混合检索，返回上游兼容的 `{chunks,text}`；或提供显式迁移把旧节点改为调用 `kb_search` 的 tool 节点，并补迁移测试。

**A-07【High·需求缺口】LangBot 的非 RAG 后台能力被移除，和“唯一替换 RAG”的最新口径冲突**
- 证据：`kb-next/src/langbot/pkg/api/http/controller/main.py:1-36` 只剩产品健康/路由；`pkg/api/mcp/**`、`pkg/cloud/**`、`pkg/api/http/controller/groups/**`、`space.py`、`space_share.py`、`assistant_skill_catalog/**` 缺失；`templates/config.yaml:290` `enable_marketplace: false`；`plugin_capabilities.py` 无 MCP。`test_step10_retirement.py` 记录了早期“清退 RAG+MCP+cloud+marketplace+旧 admin”的设计。
- 现象：`/api/v1/*`、MCP、`/admin`、marketplace、云/Space 集成、助手技能目录等 LangBot 原生后台面不提供。按 2026-12-21 17:50 用户“保留全部后台能力，只换 RAG”的要求，这是未对齐项。
- 修法：由用户确认按最新口径恢复，还是逐项确认这些能力作为例外退役；不能一边说“全量移植”一边保留早期清退。恢复项需做与知识中枢的对接点验证，不复测上游成熟能力本身。

**A-08【Medium】缺少非 RAG 运行依赖：`beautifulsoup4` 与 `pynacl`**
- 位置：`kb-next/src/langbot/pkg/utils/web_page.py:57` 懒加载 `bs4`；`api/application/web_operations.py:17、219、290` 暴露 web 操作；`pyproject.toml` 未声明 `beautifulsoup4`、`pynacl`；两个生产 venv 均不可导入。上游 `pyproject.toml` 两者都在。
- 影响：LangBot `web.fetch` 等能力会 `ModuleNotFoundError: bs4`；Discord 语音缺少 PyNaCl。属于“非 RAG 能力被遗漏”。
- 修法：加入依赖并做干净环境验证；若决定禁用相关能力，要显式下线并同步 UI/文档。

**A-09【Medium·安全】WPS 写接口缺少与更新接口同级的写操作防护**
- 位置：`kb-next/src/langbot/pkg/product/web_user/routes_wps.py:56、79、99、113`。
- 现象：`POST /api/wps/sync`、`auth/start`、`auth/cancel` 无 `Origin`/`Referer`/`X-Requested-With` 校验；跨站简单表单 POST 可触发同步或启动/取消授权子进程。旧的 `update_web.py` 至少有 `X-Requested-With: kb-update` 守卫（前端 `settings-wps.js` 已发送 `X-KB-Shell`，后端未使用）。
- 修法：统一写守卫（`X-Requested-With` 或同源 Origin），前端 `api()` 补头；WPS 设置/授权/同步补齐设置审计日志；回归无头/错 Origin 403、正确头 200。

**A-10【Medium】WPS 目标路径冲突时可能覆盖另一份文档的本地文件**
- 位置：`kb-next/src/langbot/pkg/product/wps_sync.py:853-872、899-907、1047-1051、922`。
- 根因：`claimed` 只按本轮排序重建，没从旧 manifest 目标和已存在磁盘目标起算；`_move_old_target` 用 `os.replace` 静默覆盖，写入也直接覆盖目标。两个远端同名/改名为已占用路径时会互相串文件。
- 修法：`claimed` 先并入旧 manifest 目标与磁盘目标；写/移动前发现占用时选唯一后缀或让该文件失败并计数，绝不覆盖。验证同名两份、顺/逆序、改名碰撞，断言各自内容不丢。

**A-11【Medium】企业微信自建应用与智能机器人共用 `wecom` 平台键**
- 位置：`kb-next/src/langbot/pkg/product/channels.py:107-111`（`wecombot`/`wecombot-omni -> wecom`）对比 `:61-76`、`:133-144`（目录与 setup 把 `wecom`、`wecombot` 分开）。
- 影响：`wecom-omni` 与 `wecombot-omni` 共用一个入站白名单键，一个平台允许的人可能在另一个平台也被放行；`public_channel`/`list_channels` 返回的平台键与目录不一致。
- 修法：`wecombot` 归到独立平台键（或明确统一目录/白名单），保证允许列表隔离。

**A-12【Medium】`kb_core.wiki_engine.optimize()` 恒失败：`compact_db` 未移植**
- 位置：`kb-next/src/kb_core/wiki_engine.py:381`；`kb-next/src/kb_core/tools/` 无 `compact_db.py`，根仓库 `tools/compact_db.py` 仍在。
- 现象：`optimize()` 捕获 `ModuleNotFoundError` 返回 `{'ok': False}`，CLI/维护调用无法合并 LanceDB 小碎片、无法清理旧版本，长期膨胀风险（注释记载过 4.4GB/8926 fragments）。
- 修法：把 `compact_db.py` 移植到 `kb_core/tools` 并更新提取脚本，或删除死路径改走现有 worker 工具；验证导入成功 + 临时库 `optimize()`。

**A-13【Medium】网关无法转发 chunked 请求体；502 响应的 Content-Length 少 1**
- 位置：`kb-next/gateway/kb_gateway.py:193-196、203-225、231`。
- 现象 A：请求带 `Transfer-Encoding: chunked` 且无 `Content-Length` 时，网关不读 body 却保留 `Transfer-Encoding` 头，上游会等待/误解析。现象 B：502 写 `Content-Length: 22`，实际 body `knowledgehub-502-bad-gw` 是 **23 字节**。
- 修法：解码 chunked 或拒绝并剥离 `Transfer-Encoding`；502 长度由 body 计算。测 chunked POST 与 502 头/体一致。

**A-14【Medium】实时备份不是一致快照（SQLite/WAL + manifest 时序不一致）**
- 位置：`scripts/backup.sh:48`（直接 tar 活动目录）、`:52-81`（第二次活动遍历生成 manifest）。
- 现象：应用写入时 `payload.tar.gz` 与 `manifest.json` 可能对应同一文件的不同版本，`restore.sh` 校验会失败或恢复出混合状态；直接拷 `langbot.db` + `-wal` 可能拿到不一致 SQLite。
- 修法：暂停服务或用 SQLite 在线备份/`VACUUM INTO`；从解包后的固定内容生成 manifest，或对每文件只读一次。验证：写入并发下备份，恢复哈希全过且 `PRAGMA integrity_check` 正常。

**A-15【Medium·需求缺口/权限】扩展安装白名单拒绝 `Page`、`KnowledgeEngine`、`Parser` 组件**
- 位置：`kb-next/src/langbot/pkg/product/extensions.py:59`（只允许 `Command/EventListener/Tool/Webhook/Runner`）、`:669-671`。
- 现象：声明 `Page`（非 RAG）或 `KnowledgeEngine`/`Parser`（LangBot 知识/RAG 插件机制）的 `.lbpkg` 安装被拒，错误 `extension_component_rejected`。与“保留全部插件”口径不符。
- 修法：先确认 `Page` 是否支持插件页面；`KnowledgeEngine`/`Parser` 映射到知识中枢或经用户确认退役；至少让 SDK 声明与产品校验一致。

### 2.3 P2 中/低优先（可靠、配置、UI 主路径）

| 编号 | 位置 | 问题/根因 | 修复方向/验证 |
|---|---|---|---|
| A-16 | `kb-next/templates_user/main.html:147、663-664、753-754`；`settings-agent.js:801、824、873-895` | `.btn{display:inline-flex}` 覆盖 UA 的 `[hidden]{display:none}`；WPS 授权按钮初始/失败时可能可见，`#agentQrLink` 隐藏后仍显示空按钮，`#agentQrImg` 内联 `display:block` 留下空框 | 全域 `[hidden]{display:none!important}` 或针对 `.btn[hidden]`；启动新授权清 `href`；验证计算样式 |
| A-17 | `kb-next/static_user/ui-v2/settings-wps.js:183-197` | WPS 状态轮询只在成功路径 `schedulePolling`；一次网络失败/5xx 后永久停止；`loading` 无超时 | catch 里按上一状态退避重试；`api()` 加超时；验证先失败后成功的自动请求 |
| A-18 | `config_manager.py:7、10-13、204-209`；`upload_handler.py:26-39` | `CFG`/`DEFAULT` 写死 `BASE/...`，忽略 `RAG_DATA_DIR`/`RAG_SOURCES_DIR`/`RAG_INBOX_DIR`；测试/换目录部署会写到仓库默认目录 | 改用 `config.*`；验证临时环境变量下 `cm.load()`、`uh._inbox()`/`_docdir()`、`CM.CFG` 全部跟随 |
| A-19 | `wb_files_sync.py:78-80`；`conv_sync.py:50、461`；`app.py:1855`；`nebula_tree.py:22-23`；`rag_utils.py:11` | 其他模块仍硬编码 `BASE/data`、`BASE/sources`、日志目录，与 `config` 环境覆盖不一致 | 统一改为 `config.*`；临时根写入/读取路径检查 |
| A-20 | `upload_handler.py:368-412`（关键 392-406） | `pending_count()==0` 到 `finally` 清 `_q_running` 之间新上传看到 `True`，返回 coalesced 但旧 worker 已退出，文件滞留收件箱 | 锁内清标记后立刻复查，非空重新启动；并发单测注入尾部文件 |
| A-21 | `config.py:180-187` | 先 `abspath('')` 得到 cwd，空串/空白能通过，`set_output_dir('')` 把交付目录写到仓库根 | 先校验 `strip()` 非空再展开；monkeypatch 临时文件验证空/空白抛错 |
| A-22 | `config_manager.py:98-102`；`upload_handler.py:26-31、210-219` | `upload.inbox_dir`/`doc_dir` 只校验在 BASE 下，可设成 `templates` 等代码目录；触发入库可能搬运模板 | 拒绝 BASE 根、代码/模板/配置目录和重叠目录；apply_patch 单测 |
| A-23 | `app.py:1881-1908`；`reprocess_one.py:43-51` | `/api/reprocess` 同样用 `split('/')` 校验，反斜杠绕过会返回 `ok:true`，子进程再按路径不存在失败 | 与 A-01 共用校验；返回 400；测试反斜杠输入 |
| A-24 | `kb-next/tests/conftest.py:17-29` | 仅当 `KB_TEST_ROOT` 未设置时才派生全部 `KB_*`；外部预设 `KB_TEST_ROOT` 会让 `KB_ROOT/KB_DATA_DIR` 留默认值，测试可能打到仓库/生产路径 | 始终从 `KB_TEST_ROOT` 派生全部根并覆盖；用仅设 `KB_TEST_ROOT` 跑全套 |
| A-25 | `kb-next/src/langbot/pkg/product/webchat.py:815、393-408` | 复用已有会话时直接返回 `existing`，未走 `_public_session`，会把 `meta.writing_prep`（brief/plan/evidence）暴露给客户端，而列表/历史/SSE 都过滤了 | 返回 `_public_session(existing) or existing`；测试 POST 复用会话无 `writing_prep` |
| A-26 | `kb-next/src/langbot/pkg/product/webchat.py:1920-1934` | `run_end` 永远 `status='completed'`，实际 `outcome='failed'` 时只 pipeline 事件标失败 | 按 `outcome` 发 `failed/error`；模拟 pack 失败断言 SSE |
| A-27 | `kb-next/src/langbot/pkg/product/web_user/routes_wps.py:61-63`；`wps_sync.py:415`；`webchat.py` retrieval | `bool("false")==True`，字符串形式的布尔设置无法关闭 WPS/检索 | 只接受真 bool，或显式解析 `"true"/"false"` 并拒绝非法；单测 |
| A-28 | `kb-next/src/kb_core/knowledge/docupload.py:137-141` | 每次同名不同内容上传留下 `原名.old.<时间戳>`，无清理上限；`fileops._disk_only` 会当可见归档列出，长期膨胀 | 存到有上限的隐藏目录或保留最近 N 份；重复上传不无限增长；测试 |

### 2.4 P3 低优先/清理（本轮只记录，可后置）

| 编号 | 位置 | 问题 | 建议 |
|---|---|---|---|
| A-29 | `settings-wps.js:173-176` | 轮询刷新会覆盖用户未保存的复选框/间隔输入（输入框仅获焦时保护） | 加 dirty 标记或仅首次/保存后回填；轮询只改状态文本 |
| A-30 | `settings-wps.js:95-99、199-231、246-255` | 保存/立即同步/取消在请求中不禁用；`unavailable` 时“连接 WPS”仍可点 | 加 pending 状态与按钮禁用；慢响应测试 |
| A-31 | `settings-wps.js:142、150-152` | `last_status`/时间字段未统一 `esc` 就进 `innerHTML` | 全部转义或 `textContent`；注入桩测试 |
| A-32 | `settings-agent.js:61-62、370-371、513、948`；`templates_user/main.html:2646`；旧壳 `templates/main.html:4443、4692` | `esc()` 用于内联 `onclick` 的 JS 字符串上下文；HTML 实体会先解码，含引号 ID 可注入 | 改 `data-*` + 事件委托或 `jarg()`（已有）；测试引号/反斜杠 |
| A-33 | `kb-next/templates_user/writing.html:1417` | `textContent` 上再 `esc()`，文本含 `<`/`&` 显示实体 | 去掉 `esc()`；SSE 文本测试 |
| A-34 | `deploy/accept.sh:190`；`deploy/fpk/payload/run.sh:234-235`；`deploy/uninstall.sh:40`；`deploy/upgrade.sh:48`；`tools/diag.py:143、157-178` | 仍引用已删除的 `channels/`、`data/agent`、8767 端口；`diag` 会恒报旧通道异常 | 删除/改为指向 kb-next 入口；`grep channels/` |
| A-35 | 旧测试：`tests/test_search_relevance.py`、`tests/test_t42_stability.py`、`tests/test_health_fast.py`、`tests/test_number_consistency.py` | 5 项失败均为过时/时变断言：`_resultSim→_resultMatch`；空检索引导文案变化；t42 CLI 用固定 2026-12-05 数据但 CLI 取真实当前时间；health 期望 `docs==7865` 但现返回 `docs=6552`、`index_sources=7865`；number_consistency 受实时库/60s 缓存影响（91284 vs 91359 等） | 先确认产品意图（空检索是否要恢复提示/相似度组件），再更新测试；t42 冻结时间或用当前数据；health 改断言 `index_sources`；number 对比同一快照或禁缓存 |
| A-36 | `tools/ui/shell_check.py`（S-456）、`tools/ui/theme_check.py`（S-449） | 旧壳 `/agent` 断言 1 项失败；theme_check 有 8 项旧页面/旧菜单/旧 iframe 假设失败 | 更新到当前网关 `/writing` 与 1.3 壳；单独一轮 UI 巡检 |
| A-37 | `builtin/extensions.json:60、69`；`kb-next/docs/UPSTREAM.md:12、36`；`sdk/SOURCE.json:4-5` | 内置技能描述写 11+1，实际 12+1；UPSTREAM 写产品 0.0.111（实际 1.3.0）；SDK SOURCE 0.7.24 vs 0.7.36；内置扩展仍 `0.1.0-dev.1` | 更新记录/版本口径；版本一致性检查 |
| A-38 | `pkg/agent/native/localagent/`、`descriptor.py:35`、`tests/conftest.py:9-14` | LocalAgent 都是已删 RAG 的旧副本，且被注入测试 `sys.path`；生产当前走 ported native 模块，但存在误导入/误审计风险 | 只保留 manifest 参考，其余归档/删除；移除测试 sys.path；`grep` 验证 |
| A-39 | `templates/config.yaml:98、203-215`；`entity/persistence/rag.py`；若干 migrations；`maintenance.py:19、156、367-375` | 移除 RAG 后残留知识库 schema/config/维护路径；当前不崩，但会生成死配置 | 标注为迁移历史，清理未用配置/路径；不直接删生产表；新数据根启动检查 |
| A-40 | `docs/ROUTE-MAP.md`、`scripts/map_routes.py`、`tools/check_routes.py` | 路由地图把已存在的 `/api/fs/*`、`/api/dirsync*` 标为 deferred；`check_routes` 只枚举最小 app，不覆盖完整 boot | 刷新路由清单；扩展门禁或改文档 |
| A-41 | `kb-next/src/kb_core/skills.py:396-431` | `install_url` 拉任意 http/https 并跟随重定向，无内网 IP 白名单（当前无 HTTP 路由调用，属潜在 SSRF） | 加协议/地址/重定向校验；当前先记录 |
| A-42 | `settings-wps.js:100-109`；`routes_wps.py` | 授权链接未做前端 `https:` 白名单，未加 `rel="noopener noreferrer"`；WPS 写操作未写设置审计（开发手册 4.6） | 前端校验并加 rel；写操作接设置审计 |
| A-43 | `docs/README` / `docs/知识中枢-用户手册.pdf` / `dist/用户手册.pdf` | README 指向不存在的 PDF；dist PDF 旧于 Markdown | 重新生成或改链接；不要先删 dist PDF |
| A-44 | `wps_sync.py:763-792、827` | 分页无重复 `next_page_token` 防死循环；共享盘子目录用根 `drive_id` 可能列失败（依赖 CLI 语义，待实测） | 加重复 token 保护；按实测修正 drive_id |
| A-45 | `settings/store.py:133-166`、`channels.py:382-479` | 设置/允许列表读-改-写无锁，并发写可能互相覆盖（单用户概率低） | 文件锁或串行写；并发测试 |
| A-46 | `webchat.py:330-343` + `stream_events`/`_stream_writing` | 同一会话并发 SSE 各持旧 `pipeline` 副本，可能覆盖进度 | 服务端以存储为准/合并写；并发测试 |
| A-47 | `webchat.py:815` 等 | 见 A-25；此处只记录已有 S-424（`spec.py:119、153` 同步调用异步模型端口，`coroutine was never awaited`，规格细化不生效） | 属已登记未修；按用户口径本轮不动，后续纳入修复 |
| A-48 | `kb-next` 打包元数据 | `pyproject.toml:85-100` 只包含部分包数据，未包含顶层 `builtin/`、`LICENSES/`、`THIRD-PARTY-NOTICES.md`；源码 `PYTHONPATH` 运行看不出来，wheel 安装可能缺技能/许可 | 构建 wheel 并安装验证；补 package-data |
| A-49 | `extensions.py` | 安装插件要求 SPDX license，目录只有 2 个；与“全部插件”口径可能冲突 | 用户确认插件准入政策；至少 UI 明确说明 |

### 2.5 待用户确认的需求/范围点

1. **V-01 版本**：实际 1.3.0；是否在本次审计/清理/修复后升 **1.5.0**？WPS 同步应写入 CHANGELOG；若 1.5 是用户口径，需要在完成后统一版本源、CHANGELOG 和标签。
2. **V-02 LangBot 非 RAG 后台**（A-07）：按 2026-12-21 17:50 口径恢复（MCP、`/api/v1`、`/admin`、marketplace、cloud/Space 等），还是确认这些作为例外退役？
3. **V-03 插件知识 API 与 workflow `knowledge` 节点**（A-05/A-06）：是补知识中枢适配层（推荐，按“只替换 RAG”），还是接受这些能力下线并同步 SDK/能力声明？
4. **V-04 扩展组件**（A-15）：`Page` 是否支持；`KnowledgeEngine`/`Parser` 走知识中枢映射还是退役？
5. **V-05 垃圾保留**：`backups/` 1.1 时代 157MB 是否删除；`shots/` 51MB 是否删除/重建；旧日志 36MB 是否删除；D-04 `.dsh-wiki-rag/logs/` 归属。
6. **V-06 PDF**：`dist/用户手册.pdf` 重新生成还是保留旧版并修 README 链接。

### 2.6 隔离验证补充（2026-12-22 10:47）

- A-52（严重，安全/凭据）：`PHASE3_REPORT.md:128` 含真实 API key（见 `docs/交接-审计智能体-2026-12-08晚.md:44`）；文件仍被 git 跟踪，未读取/未打印；需轮换 key、脱敏并评估历史清理。
- G-08 的 4 个旧 JS 在隔离 worktree 移除后 `pycheck` 202 OK、剩余 19 个 JS 语法全过；但 `THIRD-PARTY-NOTICES.md` 仍列 sigma/graphology/cosmos，正式清理前必须同步改许可清单。
- G-09 旧报告在隔离 worktree 移走后 `pycheck` 通过，但引用检查发现 A-52 及构建/文档文件名引用，暂缓。
- 主工作区首次清理命令被 CC Safety Net 以 `find.delete-git-metadata` 拦截（命令中含 `.git` 的 prune 保护），未执行、未删除；未绕过、未重试；需用户允许后执行。

## 3. 已确认的既有问题（本轮审计复核，不重复计入新缺陷）

- **S-456**：旧壳 `tools/ui/shell_check.py` 有 1 项 `/agent` 旧断言失败（网关已重定向 `/writing`）。
- **S-449**：`tools/ui/theme_check.py` 有 8 项旧页面/旧菜单/旧 iframe 假设失败，需随新壳更新。
- **S-424**：`kb_core/writing/spec.py` 同步调用模型端口，异步端口未 await，规格细化不生效。
- **Q-127**：应用中心安装包无 `.git`，自动升级不可用；当前渠道边界。
- 旧站既有已知失败：`test_search_relevance` 2、`test_t42_stability` 1、`test_health_fast` 1（另 `test_number_consistency` 在实时库上 1 项，见 A-35）。

## 4. 审计范围/工具/环境证据

- 仓库：3377 个已跟踪文件，约 73.8MB；`.git` 145MB；工作区 `git status` 干净。
- 旧站：`PYTHONDONTWRITEBYTECODE=1 ./venv/bin/python tools/pycheck.py` → `OK：202 个文件，无语法错误、无未定义名字`。
- kb-next：`.venv/bin/ruff check --no-cache ...` 全部通过；`compileall` 目标端口径 251 文件内存编译 0 错；`tools/check_no_flask.py`、`tools/check_no_cloud.py`、`tools/check_routes.py` 通过。
- kb-next 测试：`tests/product tests/native_agent` 828 passed；`tests/kb_core tests/legacy` 73 passed（临时根、`-p no:cacheprovider`）。
- JS：已跟踪 `.js/.mjs` 23 个，22 个 `node --check` 通过；仅 `static/graphology-core.js` 为 48 字节占位而失败。
- 运行：四服务 active；生产 `/api/about` 均 1.3.0；WPS 首轮同步 10:23:37 完成，4 个文件失败待下轮重试。
- 只读约束：未修改产品/配置/服务；未启动浏览器巡检；测试只在临时数据根/只读生产快照运行。

## 5. 修复与清理计划（建议）

1. **先等用户确认 V-01~V-06**（尤其是版本、LangBot 范围、备份/截图保留）。
2. **先清确定无风险垃圾**：G-01~G-09（G-10~G-12、D-01~D-04 待用户确认）；按类别单独提交，删前复核路径和 `git status`，不动数据/证据/许可。
3. **按 P0 顺序逐项修**：A-01 → A-02 → A-03。每项：写最小回归测试/复现 → 修 → 跑定向测试 + 相关门禁 + `pycheck`/ruff/巡检 → 提交（含现象/根因/修法/证据）→ 再下一项。
4. **P1 正确性与安全**：A-04、A-08~A-15、A-18~A-22；需求缺口 A-05~A-07、A-15 按 V-02~V-04 的结论排期。
5. **P2/P3**：A-16、A-17、A-23~A-49；A-50/A-51 非功能补充项；A-35/A-36 测试过时项与产品意图确认后一起收口。
6. **最后**：按 V-01 升版本、写 CHANGELOG、更新 HANDOFF/ISSUES 与证据，打 tag。未得到确认前不重启生产、不推镜像、不打 FPK。

> 本记录只列审计发现，不代表已修复。所有缺陷在修复提交中按“现象/根因/修法/证据”另记 `docs/ISSUES.md`。
