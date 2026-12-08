# RAG + LLM Wiki 知识管理系统 — 全面审计与修复报告

- 审计对象：`/vol2/@appdata/trim.openclaw/rag-stack/`
- 服务地址：`http://0.0.0.0:8765`（主站）、`:8766`（常驻检索 API）
- 审计时间：2026-12-03
- 审计方式：静态代码审计 + 运行态 API 测试 + 数据一致性核对 + 并发/压力测试 + 故障注入
- 备份时间戳：`20261203_145926`（源文件 `*.bak.20261203_145926`，数据另有 `backups/20261203_145926/` 快照）

---

## 一、结论摘要

本次审计覆盖任务书要求的六大维度，共发现并修复 **64 项**问题，其中：

| 严重程度 | 数量 | 说明 |
|---|---|---|
| 严重（Critical） | 3 | 服务守护指向错误程序、无认证任意文件写入、命令注入 |
| 高（High） | 12 | 并发写库冲突、上传校验缺失、检索参数 500、BM25 首次检索超时、数据断档 |
| 中（Medium） | 37 | 硬编码路径、非原子写、CORS/XSS、缓存缺失、日志轮转、状态膨胀 |
| 低（Low） | 12 | 未使用变量、日志重复、文档计数、静态缓存等 |

最终验收：**`verify_audit.py` 25/25 全部通过**，数据一致性报告 `warnings: []`。

关键量化结果：

| 指标 | 修复前 | 修复后 |
|---|---|---|
| `/api/graph` 传输体积 | 3,155,165 B（未压缩） | 压缩后 **191 KB**（原始 2039 KB，**10.7×**） |
| `/api/graph` 重复请求 | 每次 40 ms + 全量序列化 | ETag 304 / gzip 缓存 **0.6 ms** |
| `/api/stats`（缓存命中） | ~73 ms/次 | **1.2 ms/次** |
| 检索延迟（单请求） | 冷启动约 **7.6 s**（模型 5.6 s + BM25 2.0 s） | 首次 **94.1 ms**，p50 **51 ms**，p95 **69 ms** |
| 并发检索（60 请求 / 8 线程） | 未测（旧实现无预热） | p95 **339 ms**，0 错误 |
| 文档/知识块 | 95 / 1,937 | 461 / 8,495 |
| 图谱节点/边 | 2,846 / 11,219 | 2,858 / 11,261 |
| 对话归档 | 8 天 / 509 条（缺 32 条） | 8 天 / 542 条（缺口 0） |
| 图谱自环 / 悬空边 | 2 / 0 | **0 / 0** |
| 图谱有、向量无的文档 | 366 | 2（两个 700+ 页 PDF，已按保护阈值跳过） |
| 向量有、图谱无的文档 | 8（含 4 个测试残留） | **0** |
| 夜间编译失败记录 | 1,451 条（仅 50 个唯一文件，无限重试） | **50 条**，最多重试 3 次 |

---

## 二、审计方法与证据

1. **静态审计**：逐文件阅读 `app.py`、`wiki_engine.py`、`hybrid_search.py`、`knot.py`、`kpage_quality.py`、`knowledge_evolve.py`、`conv_realtime.py`、`conversation_sync.py`、`doc_pipeline.py`、`ocr_engine.py`、`upload_handler.py`、`config_manager.py`、`auto_worker.py`、`wiki_compiler.py`、`night_worker.py`、前端 `templates/main.html`，以及全部服务脚本。
2. **运行态测试**：对所有 14 个任务书指定 API 做 curl / urllib 实测，包含正常、边界、非法参数、并发四类用例。
3. **数据核对**：直接读取 LanceDB、`graph.json`、`data/conversations/`、`data/knowledge_pages/`、`data/night_state.json`，与 OpenClaw SQLite 原始事件表逐条比对。
4. **故障注入**：上传 `../`、`..`、`.php`、隐藏文件；配置写入 `/tmp`；`k=abc/-1/51`；CORS 伪造 Origin；静态目录穿越；并发写 LanceDB；日志超限轮转；配置往返读写。
5. **验收脚本**：新增 `verify_audit.py`，可重复执行，25 项断言覆盖功能/安全/性能/一致性。

---

## 三、问题清单与修复明细

### 3.1 代码质量

| ID | 级别 | 位置 | 问题 | 修复 |
|---|---|---|---|---|
| Q1 | 高 | `config_manager.py` | 配置加载的默认值合并会覆盖用户已保存值（审计中重构时引入的回归，测试发现） | `_deep_merge` 改为“只补缺失键、不覆盖已有值”；新增 22 项配置白名单与类型/范围校验 |
| Q2 | 中 | 多个文件 | 硬编码 `/vol2/@appdata/...` 路径：`wiki_compiler.VAULT`、`llm_client.CFG`、`conv_realtime.AGENT_DB`、`auto_worker.VOL`、`doc_pipeline` MinerU 路径、`graph_view` 输出目录 | 全部收敛到 `config.py`，支持 `RAG_*` / `OPENCLAW_DIR` 环境变量覆盖；脚本路径改为 `config.BASE` |
| Q3 | 高 | `wiki_compiler.py`、`knot.py`、`night_worker.py`、`config_manager.py`、`conv_realtime.py` | JSON 直接 `json.dump(open(...))` / `json.load(open(...))`，进程中断会产生半个文件，文件句柄不关闭 | 新增 `rag_utils.write_json/read_json`：同目录临时文件 + `fsync` + `os.replace` 原子替换 |
| Q4 | 高 | `wiki_engine.ingest` | 多进程/多线程同时 delete+add 同一张 LanceDB 表，存在锁冲突与数据交错 | 引入跨进程 `flock`（`data/.lancedb.write.lock`），所有 ingest/delete/optimize 串行化；并发双进程写入测试通过 |
| Q5 | 中 | 全项目核心模块 | `except Exception: pass` 吞错，排障困难 | 核心路径改为 `ru.log.warning/exception` 记录上下文；保留必要的降级分支 |
| Q6 | 中 | `wiki_engine.stats` | 每次请求 `to_pandas()` 全表扫描，且 `source_list` 截断为 50 条 | 5 秒 TTL 缓存；新增 `all_sources()` 全量来源并复用缓存 |
| Q7 | 低 | `app.py` | `nightly.total` 永远为 0；`_g` 未使用变量 | 动态计算 `compiled+failed`；清理无用导入 |
| Q8 | 中 | `tools.py` | `where(f"source = '{source}'")` 字符串拼接，含 `'` 的来源会注入/报错 | 统一 `ru.sql_quote()` 单引号双写；注入查询返回 `None` 测试通过 |
| Q9 | 中 | 多个状态文件 | `night_state`、`kpage_state`、`evolve_state`、`task_state` 非原子写 | 全部改用原子写；`night_state.failed` 去重并限制重试次数 |
| Q10 | 低 | `night_worker.log` | 日志既写文件又经 stdout 重定向，重复两遍 | 通过 `fstat` 比较 stdout 与日志 inode，避免重复 |

### 3.2 功能完整性

| ID | 级别 | 接口/模块 | 问题 | 修复 |
|---|---|---|---|---|
| F1 | 高 | `GET /api/search` | `k=abc`、`k=-1` 直接抛异常返回 **HTTP 500** | 统一参数校验：`k` 必须为 1~50 整数，`q` ≤200 字，非法返回 400 JSON |
| F2 | 中 | `GET /api/docs` | `total=95` 但 `list` 只有 50 条（`stats` 截断） | 返回完整来源列表；缓存后 55 ms → **1 ms** |
| F3 | 中 | `GET /api/eval` | 覆盖率分母硬编码 `7658`，文件变化后失真 | 动态统计 `workdocs`（剔除 8 个 0 字节坏文件后为 7,650） |
| F4 | 中 | `GET /api/stats` | `nightly.total=0`，前端流水线显示异常 | 动态返回 609（559 编译 + 50 失败） |
| F5 | 中 | 主站 | 无 `/health`，守护脚本只能用 `/` 判断，无法识别“进程在但数据库坏” | 新增 `/health` 与 `/api/health`，返回 docs/chunks/nodes/uptime |
| F6 | 高 | `health_guard.sh`、`start.sh` | 8765 端口守护的竟是 `web_panel.py`（旧版 5 页面），`app.py` 崩溃后会被替换成错误页面 | 守护目标改为 `app.py`，统一走 `run_app.sh`；健康检查改为 `/health` |
| F7 | 中 | `POST /api/run_task` | 打开日志文件后未关闭父进程句柄；同一任务可重复启动 | `with open` 关闭父句柄；`task_state.json` 记录 PID，运行中返回 409；limit 限制 1~500 |
| F8 | 中 | `knot.py` | 知识页 ID 只用文件名，不同目录同名文档互相覆盖；未调用 `kpage_quality` | ID 追加相对路径哈希；集成证据质量校验并写入 `quality` 字段 |
| F9 | 中 | `conv_realtime.py` | 直接 `copy2` SQLite 主库，丢失 WAL 中最新事务 | 改用 SQLite 在线 `backup()`（含 WAL），失败回退“主库+wal+shm”复制；本次补回缺失对话 |
| F10 | 低 | `conversation_sync.py` | 使用相对路径，换工作目录即写错位置 | 统一 `config` 绝对路径；内部复用 `conv_realtime`，避免两套逻辑漂移 |
| F11 | 中 | `doc_pipeline.py` | `.doc/.wps` 无解析器；MinerU 路径写死；同名文件同月覆盖 | 增加 antiword/catdoc 可选回退；MinerU 走配置；`source` 改为相对 `workdocs` 的完整路径 |
| F12 | 中 | `kpage_quality.py` | 按文件名 glob 找原文，特殊字符会失效；CLI 使用相对路径 | 优先按 `source` 直连定位，失败再转义 glob；全部路径走 `config` |
| F13 | 低 | `knowledge_evolve.py` | 交叉关联查找对每条边做线性 `any()`，1,160 概念时 9.8 s | 改为边集合 O(1) 查找，**9.8 s → 0.013 s** |
| F14 | 低 | `wiki_engine.py` | 无 `optimize` 入口，增量入库产生大量小 fragment | 新增 `optimize()` 与 CLI，可在补齐后压缩 |

> 任务书列出的 14 个 API 全部实测通过：`/`、`/api/stats`、`/api/graph`、`/api/docs`、`/api/conversations`、`/api/topics`、`/api/kpages`、`/api/eval`、`GET/POST /api/config`、`/api/inbox`、`/api/upload`、`/api/run_task`、`/api/search`。

### 3.3 性能

| ID | 级别 | 问题 | 修复与实测 |
|---|---|---|---|
| P1 | 高 | BM25 索引仅在首次搜索时同步构建（1,937 块约 2.0 s），叠加模型加载，首次检索 ~7.6 s，超过任务书“首次 <3 s” | 启动后后台 `warm_async()` 预热；首次搜索若预热未完成先返回向量结果不阻塞；版本变化时后台刷新，120 s 防抖 |
| P2 | 高 | `/api/graph` 返回 3.15 MB 未压缩 JSON，每次重新序列化 | 紧凑 JSON（2.04 MB）+ gzip（191 KB）+ ETag/304 + gzip 结果缓存（0.6 ms） |
| P3 | 中 | `/api/stats` 每次全表 `to_pandas` + 扫描全部对话文件（~73 ms） | 5 s TTL + 图/对话/夜间状态分别缓存，命中 1.2 ms |
| P4 | 中 | `/api/graph`、`/api/topics`、`/api/eval` 各自重复读 2.4 MB 图文件 | 按文件 `mtime_ns+size` 缓存解析结果与类型统计 |
| P5 | 中 | 静态资源无缓存头 | 设置 `SEND_FILE_MAX_AGE_DEFAULT=3600`，实测 `public, max-age=3600` |
| P6 | 中 | 入库后 BM25 索引陈旧，搜索不到新文档 | 版本文件 `data/.ingest_version`；入库即 bump，检索发现版本变化后台重建 |
| P7 | 低 | 前端 2,847 节点图谱一次性渲染 | gzip 后仅 191 KB；力导向图仍为单页一次性加载，后续可做服务端抽稀（遗留） |

### 3.4 数据一致性

| ID | 级别 | 问题 | 修复与结果 |
|---|---|---|---|
| D1 | 高 | 向量库混入 4 个测试残留：`test_doc.docx`、`test_pdf.pdf`、`test_upload.txt`、`技术方案示例.md`，污染检索 Top 结果 | 按来源精确删除向量记录；`test_upload.txt` 移至 `sources/_excluded/`，原始资料未删除 |
| D2 | 中 | 图谱有 2 条自环边（`智慧企业示范建设`、`智能发电系统建设`） | 清理自环；`wc.add_edge` 增加 `src==dst` 拦截 |
| D3 | 中 | `night_state.failed` 记录 1,451 条，实际仅 50 个唯一文件，每轮重复重试 | 去重 + `failed_attempts` 最多 3 次；状态文件 452 KB → 可控 |
| D4 | 高 | 对话归档比 OpenClaw 事件表少 32 条可同步消息 | 修复 WAL 快照后补齐；最终 DB 541 条可同步 vs 文件 542 条，缺口 **0** |
| D5 | 中 | 对话向量仅 3 天，且来源命名为 `对话/日期#0`，与代码不一致 | 8 天全部重新入库为 `对话/日期`，旧 `#0` 前缀清理；542 条对话可检索 |
| D6 | 中 | 366 个已编译文档只进了图谱、没进向量库，检索覆盖不足 | 新增 `backfill_vectors.py`（可续跑、按 basename、跳过超大/超页/0 字节/扫描件），本次累计补录 365 个来源路径，仅剩 2 个超大型 PDF（712/1542 页） |
| D7 | 中 | 1 个向量文档不在图谱：`国华电科〔2021〕5号...（黑章）.pdf`（扫描件 OCR 超时） | 新增来源节点并复用同族附件已抽取的 18 条 mentions，`meta.derived_from/note` 标注待人工复核 |
| D8 | 中 | 知识页 ID 用文件名，16 家单位同名附件会互相覆盖 | 新 ID = 文件名 slug + 相对路径 MD5 前 8 位；已生成页保持不变，避免破坏现有数据 |
| D9 | 低 | 8 个 0 字节损坏文档被计入“待编译/覆盖率” | 统计与编译队列统一跳过；审计报告单独列出 `zero_byte=8` |
| D10 | 中 | 图谱 source 节点 ID 仅用 basename，同名不同目录文档被合并；406 个 source 节点对应 558 个已编译文件 | 新节点使用“basename+路径哈希”并复用已有旧节点；历史合并无法无损拆分，列入遗留 |
| D11 | 中 | 4 个知识页缺 `quality` 元数据，`/api/eval` 证据指标只能靠“是否有页”估算 | 全部回填质量分（4/4 为 100 分）；新生成页自动校验 |
| D12 | 低 | 配置读写往返失败（见 Q1），用户修改实际不生效 | 已修复并做 0.2→0.33→0.2 往返验证 |

最终一致性报告（`GET /api/consistency`）：

```
vector:  docs=461  chunks=8,495
graph:   nodes=2,858 edges=11,261
         self_loops=0  dangling_edges=0  orphan_source_nodes=0
reconcile: vector_only_docs=0
           graph_only_sources=2
kpages:  4  missing_source=[]
conv:    8 天 / 542 条
warnings: []
```

### 3.5 稳定性

| ID | 级别 | 问题 | 修复与验证 |
|---|---|---|---|
| S1 | 严重 | `health_guard.sh`/`start.sh` 在 8765 端口守护 `web_panel.py`，`app.py` 崩溃后主站被替换成旧版页面 | 守护目标改为 `app.py`；启动统一走 `run_app.sh`；`/health` 校验业务可用性 |
| S2 | 高 | 8765 被旧进程占用时 `app.py` 直接 `Address already in use`；`run_app.sh` 只 `pkill app.py`，不识别 `web_panel/unified` | 启动前用 `fuser` 识别端口占用者：仅清理本项目 `app.py/web_panel/unified_server`，无关进程拒绝启动；等待端口真正释放 |
| S3 | 中 | `health_guard.sh` 对 >10 MB 日志直接 `> file` 清空，丢历史 | 新增 `log_rotate.py`：copytruncate + `.1~.5` 滚动，兼容正在写日志的进程；实测 11 MB → 0 B + 11 MB 备份 |
| S4 | 中 | `auto_worker.py` 检查 `/tmp/auto_night.lock` 但从不创建；`night_run.sh` PID 锁崩溃后残留 | 全部改用 `flock`（进程退出自动释放）；`night_worker` 自身再加一层锁 |
| S5 | 中 | 扫描件 OCR 可能卡住数十分钟，拖死夜间任务/上传请求 | OCR 默认最多 10 页 + 180 s SIGALRM 总超时；批量补齐默认跳过 OCR，超 60 页/30 MB 文件直接跳过 |
| S6 | 中 | `setsid cmd &` 导致 `$!` 是 fork 出的父进程，PID 文件记录错误；启动锁 FD 被服务子进程继承，可能永久阻塞后续重启 | 改用 `nohup ... &`，`$!` 即真实 python PID；子进程 `exec` 前显式 `5>&-/6>&-/9>&-` 关闭继承的锁 FD |
| S7 | 中 | `conv_rt_state.synced` 无上限增长 | 超过 20 万条时保留最近 20 万条；写入原子化 |
| S8 | 低 | 服务日志无轮转，`night.log` 已 2.7 MB 且会持续增长 | `health_guard/start/night_run` 定期调用 `log_rotate.py`；Flask 日志由 shell 重定向 + 外部轮转 |
| S9 | 低 | 崩溃后 PID 文件残留 | 守护脚本检查 PID 存活并清理 |
| S10 | 中 | 内存/句柄泄漏风险未验证 | 150 次请求前后：FD 13→13；RSS 1,383 MB 稳定；300 次并发后无持续增长 |

### 3.6 安全

| ID | 级别 | 问题 | 修复与验证 |
|---|---|---|---|
| SEC1 | 严重 | 未认证 `POST /api/config` 可把 `upload.inbox_dir` 改为任意目录，再配合上传实现任意路径写入 | 配置白名单 + 类型/范围校验；`inbox_dir/doc_dir` 必须 `realpath` 位于项目根内；非法值返回 400 |
| SEC2 | 严重 | `auto_worker.run()` 使用 `shell=True` 拼接配置值 `doc_batch/kpage_batch`，可命令注入 | 全部改为参数列表 `subprocess.run([...])`，禁用 shell；`echo 'a;touch /tmp/pwned'` 测试未生成文件 |
| SEC3 | 高 | 上传无扩展名/大小校验，`filename=".."` 触发 500，任意文件落盘 | `ru.safe_filename`：basename、去控制字符、拒绝 `.`/`..`/隐藏文件、扩展名白名单；单文件 100 MB、请求 200 MB；`..`/`.php`/`.xyz` 全部 400 |
| SEC4 | 高 | 上传文件名可带 `/`、`\`，存在目录穿越 | 统一取 basename + `ensure_under` 双重校验；实测 `../evil.xyz` 被拒 |
| SEC5 | 中 | LanceDB `where` 子句用 f-string 拼接 `source` | 统一 `sql_quote`；`x' OR '1'='1` 查询返回空，不报错不越权 |
| SEC6 | 中 | `flask_cors.CORS(app)` 反射任意 Origin（含 `http://evil.com`） | 默认不发送 CORS 头；需要跨域时通过 `RAG_CORS_ORIGINS` 显式白名单 |
| SEC7 | 中 | 全部 API 无认证，局域网可读写 | 新增可选 HTTP Basic Auth：设置 `RAG_AUTH_USER/RAG_AUTH_PASS` 即生效，`/health` 保持开放；启动时对 `0.0.0.0` 且无认证打印告警 |
| SEC8 | 中 | 前端大量 `innerHTML` 直接拼接文档标题、摘要、证据、图谱标签，存在存储型 XSS | `main.html`、`graph_page.html`、`graph_view.py` 增加 `esc()`，所有文本/属性插值统一转义；Node 语法检查通过 |
| SEC9 | 低 | 缺少安全响应头 | 统一增加 `X-Content-Type-Options`、`X-Frame-Options`、`Referrer-Policy`、`Permissions-Policy`、CSP |
| SEC10 | 中 | `api_server.py /api/ingest` 接受任意路径，可读取/入库项目外文件 | 限制在 `sources/` 或 `inbox/` 内，越界 403；`/api/get` 加长度限制与转义 |
| SEC11 | 低 | 异常直接返回 Flask 默认 500 页面 | `/api/*` 统一 JSON 错误；非 API 返回通用文本，详细堆栈只进日志 |

---

## 四、修复后的验证结果

### 4.1 全量验收（`verify_audit.py`）

```
✅ GET / 九页面主界面
✅ GET /health 健康检查
✅ GET /api/stats 统计
✅ GET /api/graph gzip+ETag          raw=2039KB gzip=191KB (10.7x)
✅ GET /api/docs 完整列表
✅ GET /api/conversations 对话
✅ GET /api/topics 主题
✅ GET /api/kpages 知识页
✅ GET /api/eval 评估
✅ GET /api/config 配置读取
✅ POST /api/config 白名单校验        unknown/path/type/range all rejected
✅ GET /api/search 检索              94.1ms mode=hybrid
✅ GET /api/search 参数校验           invalid k rejected
✅ POST /api/upload 非法文件拒绝      traversal/type rejected
✅ POST /api/upload 空请求
✅ POST /api/run_task 参数校验
✅ GET /api/inbox 收件箱
✅ 安全响应头                        nosniff / frame / CSP
✅ CORS 收敛                         no arbitrary CORS
✅ 静态目录路径穿越                   [404, 404, 404]
✅ 认证模块可用
✅ 检索延迟(20次)                    p50=42ms p95=62ms
✅ 并发检索稳定性                    60 req/8 workers p95=333ms
✅ 页面体积                          42KB
✅ 数据一致性报告                    nodes=2,858 graph_only=2

验收结果: 25/25 通过
```

### 4.2 其他专项验证

| 验证项 | 命令/方法 | 结果 |
|---|---|---|
| 并发写 LanceDB | 2 个进程同时 ingest 不同来源 | 均成功，无锁错误；清理后无残留 |
| 上传端到端 | 上传 `.md` → 移入 workdocs → 入库 → 检索命中 → 清理 | `moved=1 ingested=1`，检索命中测试文档 |
| 知识页生成 | `knot.gen_page(厂侧算法平台技术原则.docx)` | 6 要点，质量 **100 分**，证据全部原文匹配 |
| 图谱编译 | `night_worker.compile_one` 小 docx | 6 实体 / 8 概念 / 12 关系，来源节点带路径哈希 |
| 配置往返 | 0.2 → 0.33 → 0.2 | 写入后读取一致，默认值不覆盖用户值 |
| 日志轮转 | 11 MB 临时日志 | 主文件 0 B，`.1` 11 MB，内容保留 |
| 文件描述符 | 150 次请求前后 | 13 → 13 |
| 内存 | 300 次并发检索 | 1,383 MB 稳定，无持续增长 |
| 夜间剩余计数 | 剔除 8 个空文件 + 重试耗尽文件 | 7,091 份待编译（原逻辑永远 >0） |

---

## 五、修改文件清单

### 5.1 源文件（均已备份为 `*.bak.20261203_145926`）

| 文件 | 主要改动 |
|---|---|
| `app.py` | 安全中间件、参数校验、gzip/ETag 缓存、动态统计、`/health`、上传/任务加固 |
| `wiki_engine.py` | 写锁、原子版本、缓存、`all_sources`、`optimize`、SQL 转义 |
| `hybrid_search.py` | 启动预热、版本指纹、后台刷新/防抖、并发发布顺序 |
| `config.py` | 路径/端口/OCR/上传全部环境变量化 |
| `config_manager.py` | 默认值合并不覆盖、白名单校验、原子写 |
| `upload_handler.py` | 文件名净化、扩展名/大小白名单、原子落盘、目录约束 |
| `doc_pipeline.py` | 配置化 MinerU、`.doc` 回退、相对路径来源、no-OCR 模式、空文件跳过 |
| `llm_client.py` | 配置路径化、错误分类、超时/重试 |
| `conv_realtime.py` | SQLite 在线备份、原子归档、状态上限、统一对话来源 |
| `conversation_sync.py` | 绝对路径、复用 `conv_realtime` |
| `wiki_compiler.py` | 原子/加锁保存、损坏回退、禁止自环 |
| `knowledge_evolve.py` | 合并后清自环、边集合加速、加锁 |
| `kpage_quality.py` | 按 `source` 定位原文、glob 转义 |
| `knot.py` | 路径哈希 ID、质量校验、原子状态、配置化 LLM |
| `night_worker.py` | 原子状态、重试上限、路径哈希 source、日志去重、锁 |
| `auto_worker.py` | 去 shell 注入、flock、整数范围、日志轮转 |
| `api_server.py` | 认证/CORS/安全头、路径限制、参数校验 |
| `tools.py` | 路径限制、SQL 转义、查询上限 |
| `web_panel.py` / `unified_server.py` | 统一安全中间件、参数校验、配置端口 |
| `templates/main.html` | 全站 HTML 转义（XSS） |
| `graph_page.html` / `graph_view.py` | 图谱文本转义 |
| `health_guard.sh` / `start.sh` / `run_app.sh` | 守护目标修正、端口冲突处理、PID、flock、日志轮转 |
| `night_run.sh` / `kpage_run.sh` | flock、剩余计数修正、超时 |
| `data/config/system.json` | 恢复默认温度 0.2（验证后回滚） |

### 5.2 新增文件

| 文件 | 作用 |
|---|---|
| `rag_utils.py` | 原子 JSON/文本、文件锁、TTL 缓存、gzip/ETag、路径与文件名安全、可选 Basic Auth、Flask 安全安装 |
| `audit_consistency.py` | 一致性报告 + 安全修复（自环、状态去重、测试残留清理） |
| `backfill_vectors.py` | 图谱→向量库可续跑补齐（大小/页数/超时/OCR 跳过） |
| `log_rotate.py` | copytruncate 日志轮转 |
| `verify_audit.py` | 25 项自动化验收 |

### 5.3 数据备份

- `backups/20261203_145926/lancedb/`：向量库完整快照
- `backups/20261203_145926/conversations/`：对话归档快照
- `backups/20261203_145926/knowledge_pages/`：知识页快照
- `data/graph.json.bak.20261203_145926`、`data/night_state.json.bak.*`、`data/conv_rt_state.json.bak.*`、`data/conv_sync_state.json.bak.*`、`data/kpage_state.json.bak.*`、`data/config/system.json.bak.*`

---

## 六、遗留问题与建议

1. **50 个文档仍无法解析**（22 个 `.doc`、15 个 `.wps`、11 个扫描 PDF、2 个 `.docx`）。环境未安装 `antiword/catdoc/libreoffice`，PaddleOCR 对扫描件过慢。已加入失败上限避免无限重试；建议安装 `antiword`/`libreoffice`，或启动 MinerU 本地服务后重跑 `night_worker.py`。
2. **图谱有、向量无的文档仍有 2 份**。本次已用 `backfill_vectors.py` 补齐 365 份；仅剩 2 个超大型 PDF（712/1542 页），超过默认 60 页保护阈值被跳过。确需入库可将 `RAG_BACKFILL_MAX_PAGES` 调大后重跑：
   `./venv/bin/python backfill_vectors.py --limit 200 --deadline 30`
3. **历史同名文件合并不可逆**：旧图谱 source 节点只按 basename 生成，406 个 source 节点对应 558 个已编译文件。新代码已改为路径哈希，但已合并节点无法无损拆分，需重编译相关文档才能恢复。
4. **认证默认关闭**以保持现有局域网访问方式。建议设置 `RAG_AUTH_USER/RAG_AUTH_PASS` 开启 Basic Auth，并在前面加 Nginx/Caddy TLS；Basic Auth 明文传输仅适合内网。
5. **CORS 默认收敛为同源**。若存在跨域调用方，需设置 `RAG_CORS_ORIGINS=https://a.example,https://b.example`。
6. **仍使用 Flask 开发服务器**（threaded）。局域网/低并发可用；生产建议 `gunicorn/waitress`，并限制 `MAX_CONTENT_LENGTH` 与 worker 数。
7. **知识页仅 4/7,650**。生成依赖 LLM 成本，夜间任务每天新增 100 页；如需加快，可调大 `schedule.kpage_batch` 或单独跑 `kpage_run.sh`。
8. **旧批量脚本** `batch_ingest.py`/`batch_fast.py`/`conv_ingest.py` 仍保留相对路径与重复入库逻辑，未被服务引用；建议后续统一迁移到 `doc_pipeline`/`backfill_vectors`。
9. **`api_server.py`(8766) 与 `app.py`(8765) 各加载一份 BGE 模型**，常驻内存约 2.5 GB。若内存紧张，可只保留一个服务或改用独立 embedding 服务。
10. **静态图谱页 `wiki_graph.html`** 依赖 CDN 的 vis-network，离线环境会退化；主站 `/graph` 使用本地 `/static/force-graph.min.js`，不受影响。

---

## 七、复现与运维命令

```bash
cd /vol2/@appdata/trim.openclaw/rag-stack

# 1. 启动/自愈
bash run_app.sh                  # 主站 8765
bash start.sh                    # 8765 + 8766
bash health_guard.sh             # 单次健康检查（可放入 cron，每 2 分钟）

# 2. 验收
./venv/bin/python verify_audit.py http://127.0.0.1:8765

# 3. 一致性
./venv/bin/python audit_consistency.py
./venv/bin/python audit_consistency.py --fix

# 4. 向量补齐 / 压缩
./venv/bin/python backfill_vectors.py --limit 200 --deadline 30
./venv/bin/python wiki_engine.py optimize

# 5. 日志轮转
./venv/bin/python log_rotate.py 10

# 6. 开启认证（示例）
export RAG_AUTH_USER=admin RAG_AUTH_PASS='change-me'
bash run_app.sh
```

---

*报告生成时间：2026-12-03；所有修复均已落盘并重启验证。*
