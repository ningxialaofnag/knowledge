# 变更记录

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号是 `主.次.修订`，目前还在 0.0.x —— 意思是接口还会变，别当稳定协议用。

## [Unreleased]

已改但没发版：

- README 补上技术路线：说明它是 **RAG + LLM Wiki 双层**（原文层出证据、结论层出知识页），
  而不是单纯的「LLM wiki」；同时写清入库/检索/沉淀/交付四条链的具体做法、参数和边界。
- README 补「支持的环境」：飞牛 fnOS（fpk / Docker / 源码，长期在跑）、macOS 13+（DMG / 源码）、
  Linux（Docker / install.sh）、Windows（规划中），并给出实测的 CPU/内存/磁盘要求。
- 新增 [docs/faq.md](docs/faq.md)：按症状查的常见问题（搜不到、Office 进不来、OCR 排队、
  模型连不上、端口占用、内存涨、知识页没生成、备份升级、怎么彻底删）。

计划中，没定日期：

- Windows 安装包（壳和安装器都还没有 Windows 版）
- `.pptx` 正文过短被误判为解析失败（当前阈值 30 字，PPT 正文常常更短）
- 从目录清单里移除某个来源后，它已入库的文档怎么处理（现在只是标记“来源不存在”）
- 安装器配置页的多目录交互，需要真机再点一遍

## [0.0.70] - 2026-12-15

### 修复

- **并发把 `/api/stats` 打成热点**：向量来源统计 5 秒过期且没有 single-flight，
  文档清单并发冷启动每个线程各扫一遍；现在 `wiki.stats` 15 秒缓存 + single-flight，
  `inventory()` 在 RLock 内只算一次；图谱汇总 10 秒缓存并被设置页/体检复用；
  首页统计轮询 3 秒 → 10 秒（B7）。
- **首屏一次发 20 个 API**：页面启动时无条件拉 dashboard/ingest/libraries/agent 四组数据；
  现在只先拉导航必需的 `/api/stats`，其余数据由落到的页面按需加载；前端相同 GET
  在飞时复用同一个 Promise（B7）。
- **请求失败显示 0**：首页 KPI 初值从写死的 0 改「—」，`/api/stats` 失败时显示
  「统计暂不可用」+ 自动重试，不再把等待/失败伪装成 0（B7）。
- **`/api/about` 列了却 404 的 `/api/version`**：补上极简版本接口（B7）。

### 新增

- 

## [0.0.69] - 2026-12-15

### 修复

- **「上次同步」永远停在 12-13**：只有页面按钮写 `data/conv_sync.json`，cron/自动轮从不写；
  现在每轮实际同步结束都写 `_run.now` 与 `_run.dsh`，并记 `conv_auto_state`
  的 `last_run/last_attempt`；状态接口新增 `data_updated`（按对话文件 mtime 算），
  页面显示真实的上次同步/数据更新时间（B6）。
- **自动同步开关是假的**：cron 固定 */10 跑 DSH、豆包、巴比，关掉 `conversation.auto_sync`
  或改间隔都不生效；现在三路统一到 `dsh_conv_sync.py` 一轮（DSH/总线/WorkBuddy/巴比/豆包），
  cron 每分钟起一次、脚本先看开关与 `sync_interval_min` 再决定跑不跑；关闭后自动轮不进同步；
  删除豆包/巴比各自固定的 10 分钟 cron（B6）。
- **锁占用时点「立即同步」报成功**：`dsh_conv_sync` 被 cron 占锁时退出 2；一键同步先探测
  `.dsh_conv_sync.lock`，返回 409/忙碌，不再显示「新增 0 条」成功（B6）。
- **顶栏「实时同步」只表示服务可达**：改为「服务正常」，数据是否新看对话页的
  「上次同步 / 数据已更新到」；首页速率无变化时写「暂无新增」（B6）。
- **设置效果说明**：`auto_sync` / `sync_interval_min` 的消费者改为
  `dsh_conv_sync._auto_gate`（并保留 auto_worker 兼容） （B6）。

### 新增

- 

## [0.0.68] - 2026-12-15

### 修复

- **同一句对话导两遍**：WorkBuddy 本机 JSONL 与旧 md 两条路径各导一次，datetime 一个
  naive、一个 aware，seq 不同，按 `(session, seq)` 去重挡不住；2026-12-14 巴比 486 条
  实际只有 244 条唯一（按内容口径含标题/分隔线/图片标记差异）。现在 `_entry()` 统一
  本地 aware 时间，seq 用「毫秒时间 + 角色 + 归一化正文」生成，`merge_days` 按内容身份
  去重（B5）。
- **历史重复清理**：新增 `conv_dedupe.py`（先 dry-run，再 `--apply`）；全库 19,117 条中
  去掉 585 条重复（9 天；2026-12-14 为 242 条），剩 18,532 条唯一；唯一消息 585 条
  均仍在，备份 `data/conv_dedupe_20261215_132908.json`（B5）。
- **重复导入回归**：去重后再跑 `conv_babi_sync.py`（两条路径都执行）新增 0 条，
  `conv_dedupe.py` 扫描重复 0（B5）。

### 新增

- 

## [0.0.67] - 2026-12-15

### 修复

- **异常 0 与筛选 85 对不上**：`/api/docs?status=failed` 以前拿 night_state 的 basename
  匹配，设置页说异常 0、这里筛出 85 条；状态筛选改为和 `insights.inventory()` 同一份
  路径状态，异常/已完成/处理中/待处理四档都与文档管理一致（B4）。
- **可搜的文本文件不在文档清单**：`.md/.txt/.csv/.html` 能检索、文档管理里却没有；
  文档清单现在纳入这些文本资料（5,547 → 5,818），但对话/素材库自己的标记页仍归各自库，
  归档里的真附件继续按有效资料判定（B4）。
- **一致性报告口径过时**：报告按 `WORKDOCS_DIR` 单目录 + basename 对账，现改为
  docroots 多目录 + 相对路径；新增对话/素材来源、缺文件、图谱覆盖数，`vector_only_docs`
  从 341 归零，可作为回归基线（B4）。
- **7 个旧向量来源文件已不在盘上**：按「明确下架」处理，向量记录删除，3 张关联知识页
  移到 `data/knowledge_pages/_orphan_20261215_131844/`；night_state 里 2 条旧失败路径、
  3 条旧编译路径同时清掉（摘要见 `data/reconcile_orphans_20261215_131844.json`）（B4）。

### 新增

- 

## [0.0.66] - 2026-12-15

### 修复

- **私有文档库把对话/素材/生成页也当文档**：`/api/libraries` 私有库从 10,099 改为有效资料 5,547；
  私有库的知识块/页面只算本库来源（81,304 块 / 5,612 页），卡片显示「知识页 5,517/5,547」（B2b）。
- **知识页覆盖率两套算法**：`/api/docs` 以前按 basename 算出 5,960；统一用
  `insights.inventory()` 的相对路径口径 5,517/5,547，设置/评估/文档页三处一致（B2b）。
- **`/api/stats.docs` 用向量来源数冒充文档数**：改为有效资料 5,547，索引来源另给
  `index_sources` 10,190；`/api/health` 同步口径，星云总览「来源」仍取 10,190；
  文档管理打开后侧栏计数不再跳回 10,190（B2b）。

### 新增

- 

## [0.0.65] - 2026-12-15

### 修复

- **fpk 默认包装到空机后首搜起不来**：默认包只带 ONNX（`WITH_WEIGHTS=0`），但
  `RAG_QUERY_ENCODER` 未设置，代码默认走 torch → 加载不到权重就失败。新装 env 现在
  固定写入 `RAG_QUERY_ENCODER=onnx`；升级只补缺失项，用户自己设的值不动（B3）。
- **fpk 升级后 `/api/about` 仍显示旧版本**：升级现在用打包时写入的
  `KB_PKG_VERSION` 同步 env 的 `KB_VERSION`，其他数据/Key/路径原样保留（B3）。
- **fpk 新装附件配额仍是旧默认 100MB**：新装写 1024MB；升级时只有值仍是旧默认 100
  的才升到 1024，用户改过的值不动（B3）。
- **`build_fpk.sh` 不带 `--version` 会打出 1.0.0 假版本**：默认改为读
  `config.py` 的当前版本（B3）。

## [0.0.64] - 2026-12-15

### 修复

- **首页/侧栏的文档数与真实资料数不一致**：侧栏「文档管理」和首页 KPI 取的是 LanceDB
  来源数（含对话来源，10.2k），设置页/评估页取有效资料数（5,547）；首页还因此错算出
  「4,638 未入库」。现统一用户可见的文档数用有效资料，未入库只统计
  `pending+processing`（B2a）。
- **`/nebula/nexus` 星云总览写死假数字**：页面固定显示「17,795 节点 · 102,036 关系」
  「9,674 文档 / 10.2 万条关系」。新增 `GET /api/nebula/meta`，页面改为读取真实
  total_nodes/total_edges/docs；数字读不到时显示「统计暂不可用」，不再显示旧值。

## [0.0.63] - 2026-12-15

### 修复

- **新机器装完 Office/PDF 解析不可用**：`deploy/requirements-server.txt` 之前没有
  `python-docx / openpyxl / python-pptx / mammoth / pymupdf / olefile / xlrd /
  pdfplumber / pypdf / reportlab / qrcode / psutil`。在 Linux/Docker/fpk 上安装会显示
  成功，但 Word/Excel/PPT/PDF 入库、预览、导出、Agent 读 PDF、手机配对二维码全部失败。
  现补齐两份安装清单（服务端 + macOS），并把 `env_web.py` / `mac/install.sh` 的依赖探针
  同步到同一套模块；新加 `tests/test_requirements_closure.py` 防止再漏。

## [0.0.62] - 2026-12-13

合流 1.18 对 S-132 的改动（页顶一键同步、巴比滞后从 13 分钟降到 3 分钟），与主线的入口修复
合成一版；1.4 与 1.18 都跟这一版。

### 新增

- **「对话记录」页顶一个「⟳ 立即同步」按钮**（S-132）：以前只有「系统设置 → 对话记录同步」
  里每个来源一张卡才有同步入口，用户在「对话记录」页面上找不到，以为没同步。现在进去就能
  看到「上次同步：…」和按钮，点一下跑完 DSH 会话 + 总线 + WorkBuddy 导出 + 切块入库
  （共用一次模型加载，6~20 秒），完成后自动刷新列表。

### 修复

- **WorkBuddy（巴比）的内容最多晚 13 分钟才进库**（S-132）：导出脚本 `wb_conv_export.py`
  原来单独挂在 cron（每 10 分钟），DSH 同步每 3 分钟一轮 —— 两边不同步，看起来就像
  「刚才聊的没进知识中枢」。现在 `dsh_conv_sync.py` 每轮先导一次 WorkBuddy（幂等，
  seq 是内容哈希），cron 那条留着也不重复计数。
- **设置页「WorkBuddy（巴比）」卡片显示「目录在，但里面是空的」**（S-132）：它还在看旧机的
  `sources/workdocs/对话/xiaomi/*.md`，而新机的会话在 WorkBuddy 自己的
  `.workbuddy/projects/*.jsonl`。现在卡片按真正的源计数，「立即同步」也跑导出器。
- **巴比的同步入口统一到 `conv_babi_sync.py`**（S-132）：先导本机会话，旧版 md 目录还有
  合法文件时顺带导（幂等）；设置页不再直接指旧导入器。
- `wb_conv_export.py` 并入主线，`WB_HOME` 依次探测 `APPS_ROOT/workbuddy/.workbuddy`、
  `<vol>/@appdata/workbuddy/.workbuddy`、`~/.workbuddy`，跑完写
  `data/wb_conv_state.json`；`deploy/reanchor.py` 补 `*/10 conv_babi_sync.py --quiet`，
  新装的机器也有这条。

## [0.0.61] - 2026-12-13

### 修复：设置页里「WorkBuddy 的对话记录同步不了」其实是入口指错（S-132）

- **现象**：1.4 上「系统设置 → 09 对话记录同步」，「WorkBuddy（巴比 / 小蜜）」一栏显示
  「目录在，但里面是空的」，点「立即同步」报 0 个文件；用户看到的是「WorkBuddy 和知识中枢
  的对话记录不能同步」。
- **根因**：这一栏还挂着旧版 `conv_import_xiaomi.py`（读 sync-chats.cjs 导出的 md），
  而 WorkBuddy 2.176 起会话落在 `.workbuddy/projects/*.jsonl`；真正在跑的
  `wb_conv_export.py` 只存在于 1.4，主线没有、cron 模板也没有。
- **改法**：`wb_conv_export.py` 并入主线并自动探测目录；新增 `conv_babi_sync.py` 统一入口；
  设置页「巴比」改查 `projects/*.jsonl`。

## [0.0.60] - 2026-12-14

### 新增

- **MCP 支持两种 HTTP 传输**（S-131）：`POST /mcp` 走 Streamable HTTP（2025-03-26），
  另补旧的 HTTP+SSE（2024-11-05）——`GET /sse` 先发 `event: endpoint` 指明投递地址
  `/messages?session_id=…`，`POST /messages` 收 JSON-RPC 后立即回 202 空体，
  响应从那条 SSE 流推回。这样「只讲 SSE 的自定义客户端」也能连。
- `deploy/tests/mcp_http_smoke.py`：一条命令跑完两种传输共 18 项检查，
  路由或握手一退化就红（打包前跑一次，别再让「装一次丢一次」重演）。

### 修复

- **MCP 在公网主线上根本不存在**：`mcp_http.py` 只在 1.4 那台机器的私有分支里，
  主线 `app.py` 没有 `import mcp_http` / `register_blueprint`，所以任何从主线出的包
  都没有 `/mcp` 路由，客户端一律 `SSE error: Non-200 status code (404)`；
  0.0.57「代码原地覆盖」升级又把 1.4 上的挂载块整段盖掉——文件还在、没人挂载。
  本次把 `mcp_http.py` 与挂载块一起并入主线，并给挂载块注明「这段不能丢」。
- `GET /mcp` 在没有 `Accept: text/event-stream` 时回 **405 + Allow**（原来 404）：
  404 会让客户端以为路径写错，是 2026-12-13 那次误判的直接原因。
- **打包不再允许缺 MCP 的包出出去**：`deploy/build_fpk.sh` 打完必查载荷里
  `app.py` 含 `build_blueprint`、载荷里有 `mcp_http.py`，少一样就 `exit 1` 不出包。

### 验证

- `./venv/bin/python deploy/tests/mcp_http_smoke.py http://127.0.0.1:8765` → 18/18 通过。
- `deploy/build_fpk.sh` 三种场景实测：缺挂载块 exit 1、缺 `mcp_http.py` exit 1、
  两样都在 exit 0。


## [0.0.59] - 2026-12-13

### 修复

- **飞牛 NAS 上「运行环境」页全是假警报**：这一页本来是给 macOS 版做的安装器前端
  （调 `mac/install.sh` 补装 Python/依赖/模型），却无条件挂在左侧菜单上。它拿 mac 的
  尺子量 Linux：①「Python 运行时」只认包里自带的 `runtime/python/bin/python3`，
  而 NAS 用安装包建的 venv，于是写"未安装，需要下载 23MB"；②依赖清单里塞了 macOS
  专属的 `Vision`（pyobjc OCR 框架），Linux 上必然缺，于是写"环境不完整 / 缺依赖"；
  ③「服务状态」硬编码 `macOS `，Linux 上显示成 `macOS  · x86_64`；④"一键安装"按钮
  点下去只会回一句"这个页面只对 macOS 版有效"。
  实测 1.4 上真实状态是：venv 在、13 个依赖全部可导入、ONNX 模型在位、服务在跑——
  页面说的和事实完全相反。
  修法：后端 `env_web.py` 按 `sys.platform` 分三种形态——macOS 保持安装器；
  Linux 改为**只读体检**（直接问本机 venv：能不能跑、13 个库能不能 import、
  ONNX 文件在不在，不下载不写盘，也不调那个按 macOS 写死的 install.sh）；
  Windows 直说没有发行版。前端按形态切换文案、按钮、区块；左侧菜单项只有 macOS
  才显示（NAS 上环境由应用安装包维护，重装走应用中心，摆一个点不动的入口比没有更糟）。

- **`missing_deps` 一直返回空**：`mac/install.sh` 里用
  `__import__("importlib").util.find_spec(...)`，而 `import importlib` 不会自动加载
  `importlib.util`，抛 `AttributeError` 被 `2>/dev/null` 吞掉，输出空串。后果是 macOS
  上体检真缺依赖时，页面显示的是"缺：虚拟环境未创建"（模板里的兜底文案），而不是
  到底缺哪几个。改成 `import importlib, importlib.util` 并直接调用。

- **有 venv 却说"Python 未安装"**：开发机/已有环境只装了 venv、没有独立运行时，
  页面一律报"未安装 + 需要下载 23MB"。改成：venv 可用时说"Python（现成 venv）"
  并给路径，不再引导用户重复下载。

### 验证

- 1.4 上 `./venv/bin/python -c "import flask, lancedb, onnxruntime, fitz ..."`：
  13 个依赖全部可导入（仅 `Vision` 缺，那是 macOS 专用，NAS 本来就不用）。
- 页面 DOM 实测（headless Chromium）：Linux 形态 `data-mode="managed"`，按钮只剩
  「重新检查」，日志/下载来源区隐藏，显示 `Python 3.11.2`、`13 / 13 就绪`、
  `Linux · x86_64`、徽标「环境就绪」；macOS 形态 `data-mode="installer"`，
  六个按钮、日志区、原说明文案全部保留。

## [0.0.58] - 2026-12-13

### 修复

- **飞牛应用中心装完桌面图标点不开**：`ui/config` 里用了 `{display_name}`/`{port}`/`{url-path}`
  模板占位符，应用中心对第三方包不做替换，入口表里存的是字面 `{display_name}` 和 `/{url-path}`。
  改成写死的 `/app/kb-agent/`（与 WorkBuddy 同一个反代机制），图标标题、入口 URL 都能用。
- **入口 CGI 指向不存在的路径**：`ui/index.cgi` 写死 `/var/apps/kb-agent/target/static`，
  真机安装目录是 `/vol1` 或 `/vol2`，且 `static/` 下没有 index.html。改成反代到本机 8765。
- **安装日志在装失败时消失**：`install_callback` 把日志写进 `TRIM_TEMP_LOGFILE`（临时目录），
  安装失败时随 `@apptemp` 一起删。固定写 `/tmp/kb-agent-install.log`，失败可查。
- **端口被占仍照装**：manifest 的 `checkport=false` 改成 `true`，8765 被占时安装阶段就报错，
  而不是装完起不来。

### 新增

- 安装前检查（`_preflight`）：Python 必须是 3.10-3.12、venv 可用、磁盘至少 8GB；
  不满足时在安装阶段明确报出原因，不浪费 10 分钟装依赖。

## [0.0.57] - 2026-12-13

0.0.56 之后的两件用户可见改动先发过一次（没有单独编号），本版补上编号与记录，
把「每次改动都推一个修订号」这条定死——版本号和代码对不上，等于没有版本号。

### 新增

- **打赏入口**：设置 → 关于 → 「❤ 自愿打赏」弹窗，出微信 / 支付宝两张收款码，
  写清「100 元起、留联系方式、回一封感谢信、钱用在哪」。**首页不显示**，只有主动点开才看得到；
  同一张图给 README 用，避免界面和仓库两份漂移。
- **README 联系方式与有偿服务**：补微信 / 邮箱，写明个人可代搭建、企业可做知识中枢的研发与交付，
  收费事宜直接联系作者。
- `scripts/kb_ver.sh`：改版本号只跑这一条——改 `config.py`、在 CHANGELOG 顶部插入空条目、
  自检版本一致性，省得每次手改三处。

### 变更

- **左下角版权行改成链接**：点开新窗口到 <https://gitee.com/pcmsc/knowledge>。
  平时仍是灰字，悬停变亮 + 虚线下划线；主站与外部采集库、智能写作、知识神经图、星云图四处页脚一起改。
- `AGENTS.md` 第 8 节补发版规矩：一台机器一条主线、NAS 只拉取、**每次改动都递增修订号并写 CHANGELOG**。

### 修复

- 打赏二维码没进仓库（`.gitignore` 里 `*.png` 把它一并挡掉），NAS 上 `/donate/wechat.png` 404。
  改为在 `.gitignore` 里给 `docs/donate/` 开白。

### 发版（首次出安装包）

- **安装包只带程序**：fpk 载荷里剔除内部台账（`AUDIT_*`/`TASK_*`/`PHASE*_REPORT`/`VERIFY_REPORT`/
  `IMPROVEMENT_REPORT`、交接与交付说明、`复制说明-*`）和 11MB 原始会话存档；同时补排除
  `_nas-deploy/`、`.dsh-wiki-rag/`、`node_modules/`。载荷 546 个文件 / 113MB（其中嵌入模型 91MB），
  fpk 约 80MB —— 在 Gitee 发行版单文件 100MB 限制内。
- **飞牛包不带 Node 运行时**：靠应用中心的 `nodejs_v22`，README 与安装说明写清先装它；
  Python 依赖仍由安装脚本装到 `var/venv`（默认清华源，失败转官方源）。
- **恢复默认署名 `方志宁`**：`config.py` 的 `OWNER` 默认值（2026-12-12「开源不留署名」那次不再适用）。
  安装器「显示简介」、页脚版权行、关于页、Office 文档属性都从这一处取，macOS 与飞牛两个包署名一致。
- 安装说明里的微信号**没配就整行不印**（此前会印成「微信 　有问题直接加微信」）。
- `deploy/build_fpk.sh`：`sed -i` 兼容 BSD/macOS 与 GNU/Linux，打包装甲在 Mac 或 NAS 上都能跑。

## [0.0.56] - 2026-12-13

一次**两条并行开发线的合并**：0.0.52 之后，NAS 上继续做外部采集与系统设置（0.0.53→0.0.55），
Mac 上同时做 macOS 原生版（安装器、壳、平台适配）。两边都从 0.0.51 分叉，本版合成一棵树。

### 合并进来的（来自 NAS 线 0.0.52~0.0.55）

- **外部采集增量同步**：按「库 / 源」把采回的原件归档到 `data/extlib/files/<库>/<源>/`，
  `manifest.json` 记 URL → 文件 / 哈希 / ETag / 版本链；复查期内直接读归档（0 请求），
  到期发 `If-None-Match`，304 只刷时间戳，哈希变了才写新版；同内容跨源用硬链接只占一份盘。
- **采集条件用户可编辑**：每库可自己加网站（≤10 个），并可设相关性四条件
  （必须包含 / 不要包含 / 正文最少字数 / 只看最近 N 天）。
- **系统设置按数据流重排**：左侧分项（概览 → 内容来源 → 知识生产 → 运行与接入 → 关于），
  右侧一次只显示一节；每节只留一句说明，低频项收进「高级」折叠。
- **目录同步**（新）：可挂多条 NAS 目录，各带独立开关 / 递归 / 频率；
  清单增量先比大小与改时，变了才算哈希；新文件进 `收件箱/<名字>/<相对路径>` 后交给既有入库流程。
- **文件上传可选文件夹**（`webkitdirectory`），保留相对层级。
- **关于页新增「系统简介」**：定位与目标 / 技术分层 / 检索·关联·复用三件事。

### 合并进来的（来自 macOS 线）

- **macOS 原生版**：DMG 安装器 + 应用壳，安装 → 配置 → 启动一条链；原文件目录可加多个；
  保存目录即在后台开始提取。
- **平台适配**：`plat.py` 收口 `/proc`、`/sys` 等 Linux 专属读取；`mac/kbctl` 替代 flock / ss / fuser；
  扫描件 OCR 改用系统 Vision；桌面版去掉 torch，2.2G → 1.0G。
- **运行环境页**（`/env`）：Python / 依赖 / 向量模型的实际状态，缺哪块点一下补装。

### 开源配套

- **LICENSE 改为 MIT**（原为「保留所有权利」）；`/api/about` 与关于页显示许可，`KB_LICENSE` 可改。
- 补 `CONTRIBUTING.md`、`CODE_OF_CONDUCT.md`、`SECURITY.md`、`THIRD-PARTY-NOTICES.md`、
  `.gitee/` 的 issue / PR 模板、`scripts/gitee.sh`（推送前自检）、`scripts/secret_scan.sh`。
- README 重写为「解决什么问题 → 六件事目标 → 技术路线 → 七节功能」；补 MCP / HTTP API 一节。

### 修复

- 空库时知识资产显示「共 1 个、覆盖 0 类」（兜底值把「没有」写成了「有」）。
- 从没跑过体检时首屏报「体检结论读不到」，把「没体检」说成「坏了」。
- 「文件解析」进度用知识页编译数计算，文档明明解析完仍显示 0%。
- 页脚 / 关于页 / Office 属性里写死个人署名与微信，改为从 `/api/about` 取，默认留空。

### 说明

- 两条线都从 S-106 往下排台账，撞号了：NAS 线保持 S-106~S-114，macOS 线后移为 **S-117~S-125**。

## [0.0.52] - 2026-12-13

### 新增

- 原文件目录**可以加多个**：第一个是主目录（网页上传/新建都落这里），其余是只读来源——只提取，
  不改名、不删除、不搬走。路径解析统一收口到 `docroots.py`；单目录时路径与老版本完全一致，老库不用迁移。
- **保存目录即开始提取**：安装器保存后写一个交接标记，打开「知识中枢」并自己退出；
  壳先把界面显示出来，再在后台（`nice` + 2 线程 + 单实例）跑入库，关窗口也不中断。

### 修复

- macOS 版缺 Office 解析依赖（`python-docx` 等四个），Word/Excel/PPT 一份都进不来。
- 壳的两个端口各自向上找空闲端口，8765/8766 都被占时会挑到同一个端口，导致壳里显示 API 的 JSON。
  改为 `apiPort` 从 `port+1` 起挑，健康检查改用带 owner/version 的 `/api/health`。

## [0.0.51] - 2026-12-13

### 新增

- macOS **安装 → 配置 → 启动**闭环：原生安装器六步（Python / 运行环境 / 依赖 / 模型 / 自检），
  界面先配置（模型端点 + Key + 模型名，**测试通过才能保存**），再选原文件目录。
- 启动改成 **WKWebView 原生壳**：双击打开自家窗口，不再跳浏览器；自动挑空闲端口，退出即停自己起的服务。

### 修复

- 全新安装把 venv / models 装进代码目录（应落在运行时目录）。
- 受保护目录（文稿/桌面/下载）让服务进程卡死：改为壳进程先读一次目录、拿到系统授权再起服务。

## [0.0.50] - 2026-12-12

### 变更

- 左下角只保留版权行，去掉冗余信息。

## [0.0.49] - 2026-12-12

### 变更

- 署名更正为「方志宁」并加微信号；版权信息统一从 `config.py` 一处取值。

## [0.0.48] - 2026-12-12

### 新增

- 全站加版权与归属（页脚、设置页「关于与版权」、`/api/about`、`/api/health`、导出的 Word/PPT 文档属性）。

## [0.0.47] - 2026-12-12

### 修复

- 同事机同步问题（0.0.46 的内容没能完整带过去）。

## [0.0.46] - 2026-12-11

### 新增

- 对话页正文列可拖宽。

## [0.0.45] - 2026-12-11

### 新增

- 侧栏可拖宽。

## [0.0.44] - 2026-12-11

### 变更

- 去掉副标题。

## [0.0.43] - 2026-12-10

### 变更

- 两个窗口合并为一个（设置不再单开窗口）。

## [0.0.29] – [0.0.42]（2026-12-06 ~ 12-10）

这一阶段改得比较碎，按功能归并：

- 微信扫码接入、编号切换
- 手机端浮层、移动端配对
- 办公助手页、技能加载与调用（「会用技能」）
- 交付目录共享、看护清单
- 全量审计 / 审计修复（这一轮主要是清理重复代码、补测试、修静默失败）

---

更早的历史在 git 里，`git log --oneline` 能看到每条提交的现象/根因/修法/证据。
这个仓库从 2026-12-07 起强制要求提交信息写这四行，之前的不完整。
