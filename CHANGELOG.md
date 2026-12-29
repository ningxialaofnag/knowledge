# 变更记录

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号是 `主.次.修订`。2026-12-21 合并定版后为 **1.0.0**；2026-12-25 整座个人版知识中枢升级为 **2.0.0**；0.0.x 是合并前历史。

## [Unreleased]

> 口径说明（2026-12-27）：此前若干版本备注结尾写的“A-01/A-03/A-06/A-07/A-09/A-12/A-13 仍待用户”为 2026-12-23 用户验收前旧口径；这些项及 WPS 版 `A-10` 已在 `docs/ISSUES.md` 关闭，不应再列为待办。当前 `A-10` 仅指 Windows 专项，与已关闭的 WPS A-10 不是同一项。


计划中，没定日期：

- Windows 10 客户端桌面、Windows 11 x64 原生客户端桌面、原生 ARM64/32 位与商业杀毒/SmartScreen 验收（本机 Parallels 的 Windows 11 ARM64 21H2 + x64 模拟环境已验证安装、官方升级、卸载、桌面窗口与标准用户日常链路；2026-12-27 GitHub 托管 Windows Server 2022 x64 已用 2.0.72 正式 ZIP 验证管理员与标准用户全新安装、真实 PaddleOCR、四服务与 x64 上的 WebView2 桌面壳（窗口、10 个导航页、单实例、关闭停四服务），并验过 2.0.72 官方卸载器（管理员与临时标准非管理员用户 `kbci` 下均 rc=0（0.4 s），四服务全停、HKCU Run 启动项移除、约 8.4 s / 31.4 s 后程序目录删除，知识根（含标记文件与嵌套文件）与指针保留、四端口全关）；同一 25H2 客户端镜像上又验过官方 `安装知识中枢.cmd` 与 `启动知识中枢.cmd` 双击入口（`py -3.12` 分支：安装 rc=0（538 s）、postcheck 七项全 true，启动出真实窗口与四服务，WM_CLOSE 后 10.8 s 全停）；同一 25H2 客户端镜像上又补验 PATH `python` 回退分支（管理员 `runneradmin` 与临时标准非管理员用户 `kbci` 各一次：`py -3.12` 探测返回非零后 `.cmd` 选 `python` → 3.12.10 win-amd64，安装 rc=0（626.4 s / 765.9 s）、postcheck 七项全 true，启动出真实窗口与四服务，WM_CLOSE 后 10.5 s / 10.2 s 全停）；第三方开源引擎 ClamAV 1.5.5 对同一正式 ZIP 与解压目录扫描感染 0；Windows Defender 已对 2.0.69 ZIP 扫描 0 威胁；GitHub 托管 Windows 11 Enterprise ARM64 客户端桌面 25H2 的 Prism x64 模拟（AVX/AVX2）也已验正式 ZIP 全新安装、真实 PaddleOCR 与四服务；2026-12-28 在同一 Windows 11 ARM64 客户端桌面 25H2 镜像补验：带互联网标记（ZoneId=3）的官方 `.cmd` 入口弹 `Open File - Security Warning`（Unknown Publisher，取消不运行），官方 32 位 embeddable Python 3.12.10 被安装预检以 rc=1 拒绝（32 位不受支持）；同一 Windows 11 ARM64 客户端桌面 25H2 镜像的 WebView2 桌面壳也已验（真实窗口、10 个导航页、控制台 0 异常、单实例、关闭后四服务全停）；同一镜像上标准非管理员用户 `kbci`（`is_admin=false`）全新安装、真实 PaddleOCR 与四服务也已验；同一标准用户下的 WebView2 桌面壳也已验（真实窗口、10 个导航页、控制台 0 异常、单实例、关闭后四服务全停）；同一 25H2 客户端镜像上还验过 2.0.72 官方卸载器：`卸载知识中枢.cmd --yes --remove-program` rc=0（1.0 s），四服务全停、HKCU Run 启动项移除、约 11 s 后程序目录删除，知识根、其中文件与指针保留）；同一镜像上临时标准非管理员用户 `kbci`（`is_admin=false`）下也验过该官方卸载器：rc=0（1.0 s），四服务全停、HKCU Run 启动项移除、约 38 s 后程序目录删除，知识根、其中文件与指针保留）
- `.pptx` 正文过短被误判为解析失败（当前阈值 30 字，PPT 正文常常更短）
- 从目录清单里移除某个来源后，它已入库的文档怎么处理（现在只是标记“来源不存在”）
- 安装器配置页的多目录交互，需要真机再点一遍

## [2.1.0] - 2026-12-29

### 新增

- **外文文献全文对照翻译（S-741）**：文档管理 → 外部采集详情里，外文条目默认显示中文标题与中文译述；新增「翻译全文（中英对照）」：下载 arXiv PDF → PyMuPDF4LLM 分段 → 分批调用模型翻译，段落级中英对照，页面提供「中文全文 / 中英对照 / 英文原文」三态。
  - token 控制：自动跳过 References / Acknowledgments / 纯公式占位段；每篇默认最多 60000 字符（`KB_FULLTEXT_MAX_CHARS`）；每批英文约 4200 字符；每批成功即落盘、失败/中断可断点续译；不会对存量文献自动整库重译。
  - 新采集外文文献自动入队（`KB_FULLTEXT_AUTO=1` 默认开，每次最多 10 篇 `KB_FULLTEXT_AUTO_LIMIT`；后台线程随应用进程消费，不阻塞采集）。
  - 中文全文按 `kind=zh_full` 写入所在外部库的检索切片；知识页/证据仍只取原文。
- **文档管理外部采集默认中文**：列表中文标题优先、英文原标题作副题；详情默认「中文译述 + 要点 + 术语」，英文原文折叠；已全文翻译时显示三态切换、翻译进度与「继续翻译全文」。
- **语义检索纳入外部采集四库**：`/api/search` 合并行业标准 / 学术文献 / 法律法规 / 技术规范（含中文译述与全文切片），中文提问可以命中英文论文；旧壳结果卡可直接打开中文详情；外部结果按与内部一致的相似度口径排序、同文档去重。
- 工具：`tools/ui/docs_check.py` 适配 2.0.99 后的文档管理内嵌组件，并新增学术文献中文译述/全文三态断言。

## [2.0.99] - 2026-12-29

### 改动

- **单一用户界面收口（S-740）**：只保留飞牛上一直在用的旧壳（`templates/main.html`：含 Wiki知识 / 对话记录 / 运行环境）；删除独立新壳入口 `/`、侧栏、顶部栏与重复页面（知识概览 / 知识页 / 知识图谱 / 评估优化 / 智能写作 / 入口暂缓），`kb-next` 产品页只保留旧壳内嵌的文档、上传、设置三块组件（`/agent-settings`、`/writing`）。
- **三处改动并入旧壳**：① 左侧「语义检索」位置换成「上传文章」，上传页作为组件内嵌；② 语义检索并入知识图谱页顶部「知识图谱 / 语义检索」二级切换；③ 知识图谱保留 S-738/S-739 版式。
- **跨页导航**：文档组件内「知识页」按钮改为调用主壳 Wiki 页；「上传到此」「查看目录」「WPS设置」统一由主壳切页，不再在 iframe 内套第二层页面。
- **清理**：删除 `templates/` 下 18 个未入库旧备份，`dist/` 只保留 2.0.93 一套安装包（FPK/DMG/Windows ZIP/SHA256）与用户手册，其余 72 个旧产物移除；`config.py` 版本统一为 2.0.99。
- **回归与工具**：新增 `kb-next/tests/product/test_single_shell.py` 静态回归；`tools/ui` 的菜单/页面口径回到旧壳 9 项，删除新壳专用的 `upload_nav_check.py`。

## [2.0.98] - 2026-12-29

### 修复

- S-739：知识图谱页嵌入桌面版改为等比铺满内容区，修复 S-738 后仍然存在的顶部空白带、底部「全图/巡航/同步」被切、左栏文字堆叠。
  - `fitStage()` 在嵌入桌面（>900px）改为 cover 等比铺满：不再为了完整放下 1440×900 而在上下各留 100+px 空白；1334×1032 窗口下舞台由 1032×645 变为铺满 1032×866。
  - `layoutEmbedStage()` 按可见边缘重新换算内部导航、面包屑、底部按钮位置；左栏最小宽度 176→196px，图框用满剩余高度，右栏默认按内容收口（`max-height` 封顶，详情/检索变长时内部滚动）。
  - 嵌入桌面左栏说明压成两段短句；提示语缩短并 `word-break: keep-all`，不再在词中断行；面包屑去掉与下方 eyebrow 重复的「L1 · 真实关系」。
  - 右栏默认面板收紧分节间距，1280×800 下默认内容一屏完整显示不截断；窗口尺寸变化时同步重置关系图与总览/文档星团镜头（`STAR.cam`），按新图框重新适应。
  - `tools/ui/nebula_check.py` 新增铺满无留白、图框用满高度、内部导航/面包屑在图框上方、底部按钮不被切、左栏说明与控制卡完整在视口内等断言（`KB_NEBULA_DEBUG=1` 可打印内部几何）。

### 验证

- 隔离 dev 18765（真实 835 节点 / 2,202 条关系副本）：`tools/ui/nebula_check.py --shots` 全尺寸（1440×900 / 1280×800 / 1334×1032 / 1024×768 / 900×500 / 768×1024 / 390×844 / 320×568 / 844×390 / 1024×400）→ **242 项全过，`== NEBULA: OK ==`**。
- `tools/ui/audit.py --pages nebula` 全 profile → `== FAIL: 0 ==`。
- 截图与日志见 `docs/evidence/S-739-20261229/`。

## [2.0.97] - 2026-12-29

### 修复

- S-738：知识图谱页重排，解决「整页被缩得很小、右侧栏压成窄条、内容半句截断、节点线挤成一团」。
  - 默认只画可读子图（实测 148 节点 / 300 条关系，优先关联最多的节点并保留少量最近新增），不再是 835 节点 / 2,202 条关系全摊；其余节点经搜索、点邻居或「显示更多节点」查看（手机端默认 90 节点 / 150 线），`REL.nodes/links` 仍保留完整抽样供检索/邻居/展开使用。
  - 默认适应全图、不再自动巡航扎进高倍局部（手动「巡航」保留；手机端保留既有自动巡航）；标签按缩放分级显示（约 6 / 10 / 14 / 20 / 30 个），放大后按视口内节点动态取标签。
  - 右侧关系面板按真实 CSS 像素自适应宽度（272~336px，不再随 1440 设计稿等比缩成约 250px）；默认只留简短统计 + 节点类型图例 + 关系类型 + 「显示更多节点」，去掉长说明，面板内容一屏内完整显示不截断；点节点后再展直接关系与相关文档，详情/搜索可滚动。
  - 面板、左栏、内部导航（总览/图谱/文档/对话）、观测侧栏的字体和间距用 `--ui-scale` 反比例放大，落到屏幕上是正常可读字号（正文约 12~13px，标题 20px）；内嵌舞台的图框/左栏/右栏位置按视口与舞台居中留白动态计算，修正 1334×900 等窗口下内部导航与图卡顶部重叠。
  - `tools/ui/nebula_check.py` 同步：clip-path 改为动态校验，新增默认子图上限、右栏宽度、字号、默认面板不截断、默认不自动巡航、显示更多会扩充子图等断言。

### 验证

- 用真实图谱数据副本（835 节点 / 2,202 条关系，全库 1,443 / 6,354）在隔离 dev 18765：`tools/ui/nebula_check.py --sizes 1440x900,1270x825,390x844 --main-only` → `== NEBULA: OK ==`；1440 全量（含标签 LOD、总览/文档/对话星图、减少动效）→ `== NEBULA: OK ==`。
- `tools/ui/audit.py --quick --pages nebula,upload,docs` → `== FAIL: 0 ==`；`audit.py --profiles 1440x900,1334x900,1270x825 --pages nebula` → `== FAIL: 0 ==`。
- 截图与日志见 `docs/evidence/S-738-20261229/`。

## [2.0.96] - 2026-12-29

### 新增

- S-737：左侧母菜单原「语义检索」位置改为「上传文章」，新增独立上传页（目标目录与「更改上传文件夹」弹窗、选择文件、上传整个文件夹、拖拽区、上传进度面板，传完「查看目录」直接跳到文档管理）；复用原文档管理里的上传整块，上传完成后文件进文档库并可检索。
- 语义检索（检索 + 问答）并入知识图谱页，做成「知识图谱 / 语义检索」二级切换；左侧母菜单「知识图谱」选中态保持不变，切换时顶栏标题同步为「知识图谱」或「语义检索」。知识概览页「语义检索」快捷按钮和旧 `?page=search` 链接都落到 `?page=nebula&tab=search` 并保留 URL 归一；知识图谱仍默认显示星图 iframe。

### 验证

- 新增 `tools/ui/upload_nav_check.py`（隔离 dev 18765）：真实选文件上传成功并在文档库查到、完成后跳文档管理；图谱页二级切换、语义检索可用、知识概览快捷入口、旧 `?page=search` 兼容、390 手机与无控制台报错 —— 全部通过 `== UPLOAD-NAV: OK ==`。
- `tools/ui/audit.py --quick --pages upload,docs` → `== FAIL: 0 ==`；`tools/ui/docs_check.py` → `== DOCS: OK ==`；`audit.py --profiles 1440x900,1024x768,390x844 --pages nebula` 的 iframe 尺寸/越界检查通过（dev 数据副本图谱节点为 0，`live=False` 是该副本无图数据，不是页面布局问题）。证据见 `docs/evidence/S-737-20261229/`。

## [2.0.95] - 2026-12-29

### 修复

- 按用户 2026-12-29 验收 S-736 的反馈调整文档管理「外部采集」二级分栏：四个分类按钮由三行内容（名称/说明/篇数）压成 32px 高的单行紧凑按钮（名称 + 篇数胶囊，说明改为悬停提示），明显低于上方主分区页签；选中「外部采集」时页签下沿与下方按钮框无缝连成一体（去掉 12px 间距、页签底部圆角与边框、按钮框顶部圆角），四个按钮像从「外部采集」页签垂下来的子项。手机端保持 2×2 紧凑布局。同步把 docs.css 资源版本改为 `20261229a` 防旧缓存，并在 `tools/ui/docs_check.py` 增加「二级按钮比主分区页签矮一截」「按钮框与外部采集页签连成一体」两条断言。

### 验证

- 隔离 dev 实例（18765，数据副本）：`tools/ui/docs_check.py` `== DOCS: OK ==`（含新增两条断言）；`tools/ui/audit.py --quick --pages docs` `== FAIL: 0 ==`。截图证据更新在 `docs/evidence/S-736-20261229/`。

## [2.0.94] - 2026-12-29

### 修复

- 文档管理页签由「文章管理 / 目录管理 / WPS文档 / 上传文章」改为「文章管理 / 目录管理 / WPS文档 / 外部采集」：「上传文章」入口移出文档管理（后续按 S-737 移到左侧母菜单），上传的 `/api/fs/upload` 接口与已上传文件保留不动。新的「外部采集」按行业标准、学术文献、法律法规、技术规范四个二级分栏只读查看采集回来的文档、篇数、标准号/发布方/实施日期/状态，并可点「查看原文」在页内读入库正文或打开来源页。
- 新壳后端新增只读接口 `GET /api/extlib/docs|stats|doc`（`kb-next/src/langbot/pkg/product/web_user/routes_extlib.py`，复用 `extlib.store.list_docs/stats/doc_detail`，读失败返回 503 可读错误）；网关只对带 `X-KB-Shell: 1` 的新壳请求放行 `/api/extlib/*`，旧站外部采集页（含采集/审核/删除）不受影响。文档管理里文章/目录的空状态与页脚文案不再指向已移除的「上传文章」页签。同步更新 `tools/ui/docs_check.py`、`docs_embed_check.py`、`capture_release_screenshots.py` 的断言与文案。

### 验证

- `kb-next/tests/product/test_extlib_docs_routes.py` + `test_gateway.py`：12 passed。
- 隔离 dev 实例（18765，数据副本，四库 std 53 / lit 20 / law 38 / spec 23 篇）：`tools/ui/docs_check.py` `== DOCS: OK ==`；`tools/ui/audit.py --quick --pages docs` `== FAIL: 0 ==`。证据 `docs/evidence/S-736-20261229/`。

## [2.0.93] - 2026-12-29

### 修复

- 2.0.92 的对话去重没生效，而且每次整理都会在 `DSH/2026/` 里新增一个 `(2)(3)(4)(5)`：① `organizer` 从台账里给同一 `(origin_id, session)` 选旧副本时按最后一行取，那行还指向 2.0.89 已迁走的 `整理库/对话记录/dsh/2026/…md`（目录早没了），于是 `old_exists=False`，每次都当成新文件写到唯一名；② 台账 `_index()` 按 `doc_id` 索引，同一内容的多个副本只看得见最后一条，按台账去重扫不到磁盘上的其他副本。现在选旧副本时：优先复用已存在的规范文件名那份，其次用指向仍存在文件的台账行，都没有才给新名字；整理结束再按整理副本头部的会话号（`会话：`<sid>``）扫一遍 `整理库/对话记录`，属于本次激活会话、却不在本次激活路径里的受管副本一律清掉（没有会话头的 PDF 转写不动）。`tests/test_organizer.py` 新增“旧台账指向不存在的目录时复用规范副本不新增 (2)”等断言，35 项全过。

### 验证

- `tests/test_organizer.py`：35 passed, 0 failed（含重复副本只留一份、空目录清理、旧台账指向不存在目录时不新增 (2)）。
- 飞牛实盘（2.0.92 部署 + 同步发现）：`DSH/2026/` 里 6 个会话重复副本不减反增，6 个会话各多一个 `(5)`/`(3)`；2.0.93 部署后复测见证据。

## [2.0.92] - 2026-12-29

### 修复

- 2.0.90/2.0.91 统一来源软件名后，同一会话在旧版（来源行里来源软件名不同、sha 各不同）会留下多份台账副本：飞牛实盘 `DSH/2026/` 里 6 个会话共多出 6 份内容完全相同的 `(2)(3)(4)` 副本，空的 `dsh/kevin/node/test/test2/2025` 目录也没删。现在 `organizer.organize_conversations()` 对同一 `(origin_id, session)` 优先沿用规范文件名那份，写完后把其余受管副本一并清掉；整理结束清掉 `整理库/对话记录` 下清完留下的空目录。

### 验证

- `tests/test_organizer.py`：34 passed, 0 failed（新增“同一会话重复台账副本只留规范文件名一份”“整理后空软件目录被清掉”）。
- `tests/test_organizer_manage.py`、`tests/test_conv_labels.py`、`tests/test_conv_sources.py` 回归。
- 飞牛实盘（2.0.91 已部署并强制同步）：豆包归 `豆包/` 23 份、WorkBuddy 2 份、DSH 14 份；剩 `2026/`、`未标日期/` 各 1 份是 WPS 收藏助手来的 PDF 转写 `.pdf.md`（非会话副本，另记 ISSUES）。

## [2.0.91] - 2026-12-29

### 修复

- 2.0.90 的对话分类目录修正有两处漏掉：① `organizer` 遇到内容 sha 与台账相同就 `skipped`，但没比较旧副本路径与新目标目录——旧年份目录里的豆包/WorkBuddy 副本正文没变（来源行本来就叫豆包/WorkBuddy），于是被跳过、一直留在 `整理库/对话记录/2026/` 没迁进软件目录；② `dsh_conv_sync.backfill_app_labels()` 只在解析出非空软件名时才写 `app_label`，2.0.89 已写进按天归档的 `bucket`/`test`/`kevin` 等假软件名清不掉。现在 organizer 的跳过条件加上“旧路径 == 新路径”，路径不同则照常写到新目录并删旧副本；回填时对“会话路径明确不是软件（返回空串）”的会话删除旧 `app_label`。飞牛 2.0.90 实盘重新强制同步后仍有 `2025/`、`2026/` 年份目录（26 份）与 5 个空的假软件目录，即此问题；2.0.91 部署后重新整理迁净。

### 验证

- `tests/test_organizer.py`：32 passed, 0 failed（新增“旧年份目录副本重新整理时迁入软件目录”）。
- `tests/test_conv_labels.py`：51 passed, 0 failed（新增“回填来源软件时清掉旧版写错的假软件名”）。
- `tests/test_organizer_manage.py`：35 passed, 0 failed；`tests/test_conv_sources.py`：ALL PASS。


## [2.0.90] - 2026-12-29

### 修复

- 对话记录归档没完全按来源软件分文件夹：2.0.88 只给 DSH 会话按工作目录写 `app_label`，豆包和 WorkBuddy 会话仍留在 `整理库/对话记录/<年份>/`，和 `2026` 年文件夹混在一起；DSH 在临时目录（`/tmp`、`/private/tmp`）、家目录根或隐藏目录里的会话还会生成 `test`、`kevin`、`dsh` 之类的假软件目录；会话副本的来源行会把软件名写两遍（`本机 Mac · DSH · 文砚 · 文砚`）。现在 `organizer.organize_conversations()` 给没有 `app_label` 的会话按来源分组（豆包→`豆包/`，小蜜/WorkBuddy/总线→`WorkBuddy/`，DSH 识别不出→`DSH/`，未知→`其他/`），`dsh_conv_sync.app_label_from_session_path()` 对临时目录/家目录根/隐藏目录返回空串，来源行已有软件名时不重复追加；`conv_sources.classify()` 把 `workbuddy:` 前缀也归到 WorkBuddy。旧年份目录里的副本重新整理时自动迁入对应软件目录并删除旧副本。

### 验证

- `tests/test_organizer.py`：31 passed, 0 failed（新增 DSH 来源软件目录、认不出归 DSH、来源行不重复软件名）。
- `tests/test_organizer_manage.py`：35 passed, 0 failed；`tests/test_conv_labels.py`：50 passed, 0 failed；`tests/test_conv_sources.py`：ALL PASS。
- 飞牛实盘（2.0.89 迁移后）旧年份目录只剩豆包/WorkBuddy 会话，重新整理后迁入 `豆包/`、`WorkBuddy/`（见 release-2.0.90 证据）。


## [2.0.89] - 2026-12-29

### 修复

- 2.0.88 的分类目录迁移没有自动触发、也不带索引同步：`extlib/kbdirs.py` 的旧布局迁移函数只有测试在调，采集入口没调用；而且直接移动 2400 多份文件后，向量库、知识页、图谱与下架名单里仍记着 `外部采集/<类>/<来源>/<文件>` 的旧路径，检索会命中一堆“来源不存在”的旧来源。现在 `migrate_legacy_layout()` 返回 `moves`（旧相对路径→新相对路径）与 `deduped_old`，迁移后按 `fileops._retag` 把向量库来源、知识页、编译/入库状态、图谱节点与下架名单同步到新路径（重复副本的旧来源直接删除）；`collector.run()` 在每轮采集前检查到旧 `我的文档/外部采集/` 目录就自动迁移并同步索引，单条同步失败只记日志，不丢文件、不挡采集。

### 验证

- `tests/test_extlib.py` 251 项全过（新增断言：迁移返回旧→新路径映射）。
- 旧对话副本迁移手工验证：先无来源软件整理到 `整理库/对话记录/2026/`，补 `app_label` 后再整理，副本移到 `看谱软件/2026/`，旧副本删除、只留一份。


## [2.0.88] - 2026-12-29

### 修复

- 文档管理和系统设置混在一起：2.0.81 把「入库进度与资料目录」塞进文档管理「上传文章」页签，和系统设置 → 资料目录重复。现在入库进度、暂停/恢复/立即检查移回「系统设置 → 资料目录」，文档管理只保留「文章管理 / 目录管理 / WPS文档 / 上传文章」；资料目录与工作目录的提示也改为指向系统设置，不再有两套入口。
- 外部采集分类目录又深又乱：2.0.87 落盘为 `我的文档/外部采集/<类别>/<来源>/<标题>__<sha8>.ext`。现在直接按类别建文件夹：`学术文献/`、`技术规范/`、`行业标准/`、`法律法规/`、`政策/`、`制度/`（法律法规库按标题性质再分到后三个），文件名去掉 `__哈希` 后缀；旧布局一键迁移，不丢文件，来源台账并入新分类目录。
- 对话记录没按来源软件分：DSH 会话原来只标成「DSH」。现在从 DSH 会话的工作目录解析来源软件（看谱软件、知识中枢、Apple Music（Aria Music Server）、文砚 等），写入 `app_label` 并显示在会话来源里；整理库对话副本按 `整理库/对话记录/<软件>/<年份>/` 分文件夹，旧副本自动迁入。

### 验证

- `tests/test_extlib.py` 250 项全过（含新增分类目录、法律三分类、旧布局迁移）。
- `tests/test_organizer.py` 28/0、`tests/test_organizer_manage.py` 35/0、`tests/test_conv_labels.py` 50/0、`tests/test_conv_sources.py` 全过。
- 旧壳与新壳 inline JS 经 `node --check` 语法检查全过。


## [2.0.87] - 2026-12-29

### 修复

- 外部采集「立即采集」采得极少：知识库卡片走 `/api/libraries/refresh`，代码里写死 `limit_per_source=3`（每个源最多 3 条），完全无视设置里的「每源每次」；另外国标接口只取第 1 页 20 条（「电力」实测 total=629）、arXiv 只取 50 条且写死含通用 "cyber security" 查询、GitHub 只取 8 个仓库×3 篇。现在：立即采集与定时都按各库「每源每次」执行，**默认 0=不限**（有新的相关的都采，已入库跳过）；国标接口按 pageNumber 翻页取全；arXiv 用知识库领域关键词构造查询并翻页；GitHub 取到 15 仓×5 篇；静态列表页不再被 3/20 截断。
- 外部采集默认定时不对：原来缺省是「每周日 01:00」，用户要求默认「每 24 小时采集一次」，且设置页「系统设置 → 采集设置 → 定时与频率」可改。`DEFAULT_SCHEDULE` 改为 `freq='interval', interval_hours=24`；旧默认状态（无 settings_rev、每源 20 条、每周日 01:00、旧默认关键词含办法/条例/规定/技术规范等文体词）自动迁移为不限 + 每 24 小时 + 领域词，用户明确改过的其它值保持。
- 外部采集相关性太松：默认关键词里混入「办法/条例/规定/意见/决定」等文体词，导致环保、医疗、前端组件库等不相关条目也被采进标准/法规/规范库。默认词只留电力/能源/电网/储能/新能源/安全/数据安全/网络安全/工控/数字化等知识库领域词（学术库用英文领域词）；未单独填「必须包含」时把「采什么（关键词）」也作为相关性条件过滤（英文不区分大小写）——中文站点看标题（避免页脚“国家能源局”链接误放行环保/医疗文件），arXiv/GitHub 允许看摘要/正文。新增 `extlib/kbdirs.py`：采集内容同步进知识库目录 `我的文档/外部采集/<行业标准|学术文献|法律法规|技术规范>/<来源>/`（硬链接优先、失败复制），每个分类目录建 `_来源台账.json` 记录标题、来源 URL、发布机构与采集时间；主入库扫描后也进入主知识库。没有归档原件的条目（国标元数据 / arXiv 摘要）生成带标题/来源 URL/发布机构/采集时间的正文 `.txt` 放进同一分类目录；已有旧条目可 `mirror_existing()` 补同步。归档原件目录 `外部采集/files/<库>/<源>/` 保持不变。

### 验证

- `tests/test_extlib.py` **240 项全过**（新增：默认 24 小时、旧状态迁移、每源 0=不限、全部相关入库、不相关过滤、显式上限、知识库分类目录创建/幂等/来源台账）；`test_extlib_kpage.py` 67 项、`test_extlib_zh.py` 77 项、`test_web_ext.py` 30 项全过。
- `tests/test_legacy_formats.py` 97 项、`tests/test_ocr_backend.py` 9 项全过；`py_compile` 通过。
- 飞牛 2.0.87 实测：设置接口返回 `schedule.freq=interval / interval_hours=24 / next_run=2026-12-30T12:39`，四库 `max_per_source=0`（不限），关键词已迁移为领域词（law 无「办法/条例/规定」）。点知识库卡片「立即采集」法规库：`fetched=67, ingested=64, skipped=3, filtered=0, failed=0`，law 文档 6 → 70 条，清理 3 条旧的不相关法规后为 67 条；`我的文档/外部采集/` 下四个中文分类目录已建出，64 份原件同步进 `法律法规/<来源中文名>/`；随后清理 7 条不相关旧条目（前端库 2、环保/医疗 5，含整理库副本 7 份），补同步元数据/摘要条目后四类目录共 83 份，与外部库 83 条一致（行业标准 7 / 学术文献 3 / 法律法规 67 / 技术规范 6）。

## [2.0.86] - 2026-12-29

### 修复

- 支持类型文档入库/编译有遗漏：上传白名单与目录/索引都认 `.xls`、`.ppt`、`.htm`，但自动入库 `bulk_ingest.EXTS`、夜间编译 `night_worker.collect_docs`、快速编译 `fast_compile.EXTS`、`doc_pipeline.EXTS` 都漏了这三种扩展名。飞牛 `我的文档` 实盘 4017 个支持类型文件中 `bulk_ingest` 只扫到 3911 个，漏 106 个（`.xls` 98 + `.ppt` 8）。
- 同步补齐所有扩展名清单：`kb_core.stats.CANDIDATE_EXTS`（进度条 total 的来源，此前仍显示 3911）、`insights.CANDIDATE_EXTS`、`upload_handler.ALLOWED_EXTS`、`docindex.EXTS`、`fileops.ALLOWED_EXTS`、`dirsync.DOC_EXTS`、`knowledge_types.KNOWLEDGE_EXTS`，以及 `kb_core/knowledge/ingest_progress.py` 的编译估算口径；`TEXT_EXTS` 加入 `.htm`。
- 补齐三种格式的正文抽取：旧版 `.xls`（OLE2）用 `xlrd` 读单元格；旧版 `.ppt`（OLE2）用已有 `olefile` 读 `PowerPoint Document` 流里的 `TextCharsAtom`（UTF-16LE）与 `TextBytesAtom`（GBK/ANSI），并过滤母版占位文字；`.htm` 与 `.html` 同样去 script/style 与标签。入库（`bulk_ingest.extract_text`）、编译与知识页（`doc_pipeline.convert_to_md`）、快速编译（`fast_compile.read_text`）统一生效，不引入新依赖、不开子进程。

### 验证

- 新增 `tests/test_legacy_formats.py` **97 项全过**（`bulk_ingest`/`doc_pipeline`/`fast_compile`/`night_worker`、上传白名单、`insights`/`knowledge_types`/`docindex`/`fileops`、`kb_core` 统计与目录同步/文档列表的扩展名清单一致，`.htm` 去标签，旧 `.ppt` UTF-16LE/GBK 与占位词过滤）；`tests/test_ocr_backend.py` 9 项全过；`py_compile` 通过。
- 飞牛 aarch64 真实文件实测（部署前用 `/tmp` 副本加载新模块）：`.xls` 5562 / 22458 字（`bulk_ingest`）与 5149 字（`doc_pipeline.convert_to_md`）；`.ppt` 544 字与 `convert_to_md` 574 字；96 个 `.xls` + 8 个 `.ppt` 全部可解析。部署后 `bulk_ingest` `[scan] workdocs 文件总数` 由 3911 变为 **4017**，106 个文件进入待入库队列。

## [2.0.85] - 2026-12-29

### 修复

- 飞牛应用中心版（FPK）装的扫描版 PDF 永远不入库：服务端依赖 `deploy/requirements-server.txt` 没有 OCR 组件，venv 里无 `paddle`，扫描件一进 OCR 队列就报 `No module named 'paddle'`，状态停在 `engine_error`（2.0.84 飞牛实测 21 份扫描件长期排队）。按架构补齐依赖：Linux x86_64 保持 `paddlepaddle==3.3.1 + paddleocr==3.8.0`；Linux aarch64 用 `rapidocr-onnxruntime==1.4.4`（复用 `onnxruntime`）。
- 飞牛 ARM64 上 Paddle 3.x 推理会 SIGSEGV：实测 `paddlepaddle==3.2.2` 加载检测模型即 `SaveOrLoadPirParameters` 段错误，`3.1.1` 模型能加载但 `predict` 时 SIGSEGV。新增 `ocr_engine.ocr_backend()` 按平台分派：macOS→Vision，Linux aarch64/arm64→RapidOCR(ONNX)，其余→PaddleOCR（`KB_OCR_BACKEND` 可覆盖）；`_RapidOCRAdapter` 把 RapidOCR 结果适配成 `rec_texts` 结构；`bulk_ingest.configure_paddle()` 在 RapidOCR 后端跳过 paddle 导入。

### 验证

- 新增 `tests/test_ocr_backend.py` 9 项全过（平台分派、覆盖开关、适配器、空结果）；`py_compile ocr_engine.py bulk_ingest.py` 通过。
- 飞牛 aarch64（venv Python 3.11.2）实测：安装 `rapidocr-onnxruntime==1.4.4` 后卸载会崩的 paddle；正式 `ocr_engine.get_ocr()` 返回 `_RapidOCRAdapter`，加载 0.2s、单页识别 0.6s、输出 399 字；原 OCR 队列 21 份扫描件全部成功入库、失败 0。

## [2.0.84] - 2026-12-29

### 修复

- 文档管理 → 上传文章：用户选择的「上传目标文件夹」此前只保存在本次页面内存里，刷新或重新打开文档管理页后又回到「文档库」，看起来像设置没生效。现在用 localStorage 记住目标（`kb.uploadTarget`），刷新/重开后仍显示并使用上次选择的文件夹；标签统一显示为「文档库 / 目标路径」。
- 上传整个文件夹的确认框增加「支持的文档共 X GB」统计，配合「支持 X 个 / 已跳过 Y 个」提示，方便大批量上传前判断体量；不支持类型的过滤规则不变。

### 验证

- 飞牛 2.0.84 实测：文档管理页含 `kb.uploadTarget`、`upTargetLabel` 新逻辑；经 `/api/fs/upload` 指定 `dir=办公文件同步` 上传 txt，回读落盘路径为 `办公文件同步/<文件名>`，随后删除测试文件。

## [2.0.83] - 2026-12-29

### 修复

- 对话同步入库遗漏：`dsh_conv_sync.py` 的 `chunk_and_ingest` 只放行 `dsh:` / `bus` / `xiaomi`，豆包会话虽然被同步并归档到 `原件库/对话/豆包导入`，但 `doubao:` 会话一条都没进向量库（飞牛实测：416 天 / 13560 条豆包消息，库内 0 块；DSH 3069 块）。小蜜/WorkBuddy 会话则被写进 `对话/dsh/` 前缀，与写作取素材的 `对话/xiaomi` 点名来源不一致。
- 修法：豆包会话纳入切块入库，来源前缀 `对话/豆包`；小蜜/WorkBuddy 与 bus 改为 `对话/xiaomi`；DSH 保持 `对话/dsh`；启动时自动摘除旧 `对话/dsh/...#xm*`、`...#bus-*` 块并按正确前缀重灌，幂等不重复。

### 验证

- 新增 `tests/test_conv_ingest_sources.py`：dsh / 豆包 / 小蜜三类均写入且前缀正确、旧前缀清理、重复运行 0 新增，全部通过。
- `py_compile dsh_conv_sync.py` 通过。

## [2.0.82] - 2026-12-29

### 修复

- 文件夹/多文件/拖拽上传把压缩包、图片、音视频、可执行文件、临时文件等不支持的文件也整批上传。现在前端三条上传入口统一按知识库支持的文档类型过滤（`.doc/.docx/.pdf/.ppt/.pptx/.xls/.xlsx/.wps/.md/.markdown/.txt/.csv/.html/.htm`），跳过的不上传并提示数量；单文件选择器加 `accept` 白名单；后端 `docupload.save_upload_stream` 增加同名白名单强制校验，绕过前端直传也会被拒，不落盘、不产生历史。
- `docs/下载.md` 随 2.0.81 发行版更新（下载表指向 2.0.81 三平台包）。

### 验证

- `kb-next/tests/kb_core/test_upload_history.py` 4 passed（含新增 `test_upload_rejects_unsupported_file_types`：zip/jpg/exe/rtf/json/py/.DS_Store 全部被拒且不落盘，docx/pdf/pptx/xlsx/md/txt/wps 正常保存）。
- `py_compile` 通过。

## [2.0.81] - 2026-12-29

### 修复

- 飞牛应用中心版（FPK）安装/升级后只有开机自启与对话同步两条 cron，自动入库、知识编译、知识页、旧格式重灌、资料目录同步、网页采集、附件同步、向量库合并全部没登记；旧守护脚本写死 `./venv/bin/python` 与相对 `data/`/`logs/`，应用中心布局（代码在 @appcenter、venv/数据在 @appdata）下即使登记也会静默失败。新增 `deploy/cron_task.sh` 统一入口，`deploy/cron.sh --services start,sync,pipeline --env-file …` 登记全套任务（安装与升级回调都登记）；`env.sh` 与 `kb_ingest_daemon.sh`、`kb_kpage_daemon.sh`、`kb_reingest_daemon.sh`、`kb.sh`、`night_run.sh` 改为按 `KB_VENV/KB_DATA_DIR/KB_LOG_DIR` 取路径。
- 统一知识存储根目录（`KB_KNOWLEDGE_ROOT`）下，旧 env 仍把 `KB_SOURCES_DIR/KB_DATA_DIR` 指向 @appdata，导致 WPS 云文档同步写到 `@appdata/sources/workdocs/WPSDCS`，而「文档管理」与入库流水线看的是 `知识中枢资料/原件库/我的文档`，同步文件永远不入库。`env.sh` 与产品 settings 改为与 `config.py`/`kb_core.config` 同一口径（系统数据/原件库/导出），WPS 同步目标改到 `原件库/我的文档/WPSDCS`；升级时把已同步文件、manifest 与授权状态一起迁移。
- 「文档管理 → 入库进度」新增入库控制条：显示暂停/运行状态，提供暂停入库、恢复入库、立即检查入库按钮（`GET /api/ingest/control`、`POST /api/ingest/pause|resume|kick`），复用既有 `.maintenance` 标记与入库守护，不新增常驻进程/端口。
- 更新检查把飞牛应用中心版误判为 macOS/Windows 安装包（archive）模式，错误开放应用内升级并可能用 Gitee 源码归档覆盖 @appcenter 程序。现在应用中心版明确不支持应用内自升级，提示通过应用中心更新 FPK。
- 版本与发行版漂移：本地代码 2.0.80、README 仍写 2.0.72、Gitee/GitHub 只有 v2.0.77 标签与发行版。本版统一到 2.0.81 并发布三平台包；`kb_release.py --check-docs` 增加对 README「当前版本 / Current version」的检查。

### 新增

- `deploy/cron_task.sh`：裸机版/应用中心版共用的 cron 任务入口（ingest / compile / kpage / reingest / dirsync / collect / extlib / wbfiles / compact）。
- 文档管理页的入库控制（暂停 / 恢复 / 立即检查）与 `/api/ingest/*` 控制接口。

### 验证

- `bash -n` 8 个 shell 脚本通过；`py_compile` 通过；`kb-next` 的 WPS/资料目录路由测试 24 passed；`tests/test_update_engine.py` 11 passed、`test_archive_update.py` 24 passed、`test_self_update.py` 5 passed（三个文件需分别运行，`test_cron_watch.py` 的全局 open mock 会污染同进程后续用例，属既有问题）。
- 模拟 `KB_KNOWLEDGE_ROOT` 校验：`kb_data_dir=/…/系统数据`、`kb_sources_dir=/…/原件库`、`workdocs=/…/原件库/我的文档`；WPS 同步目标一致。
- 飞牛实机部署验证结果见 `docs/evidence/release-2.0.81-20261229/`。

## [2.0.80] - 2026-12-29

### 修复

- 飞牛 FPK 安装后只有 `@reboot` 开机自启，没有对话记录周期同步，设置页的「自动同步 / 每 N 分钟」在 NAS 上不会自动生效。新增 `deploy/conv_sync_cron.sh`（读取 `/var/apps/kb-agent/etc/kb-agent.env`，设置包内 HOME/缓存，按现有 `dsh_conv_sync.py` 的自动门控执行），并让 FPK 的 `_cron_install` 登记 `--services start,sync` 的每分钟 cron（脚本自己按设置每 30 分钟真正同步一轮）；升级回调也补登记，老安装升级后即生效。

### 验证

- `bash -n` 通过；飞牛实机 2.0.79 同步完成：新增 6347 条、索引 3020 块（528.9s），内存稳定，DSH/WorkBuddy/豆包均已归档。

## [2.0.79] - 2026-12-29

### 修复

- 飞牛 NAS 同步 DSH 会话时同步进程被系统 OOM 杀掉。根因是 `dsh_conv_sync.py` 用 `subprocess.run(['zstd','-dc',...], capture_output=True)` 把整个会话一次性解压进内存；本地单会话压缩后最大可达 397MB，8GB 内存的 NAS 直接触发 OOM。改为 `Popen` 逐行流式解压，只保留解析后的消息，内存不再随原文件体积线性放大；保留 `read_session_events` 兼容接口。

### 验证

- 合成 12 万条事件的会话流式读取 0.86s、进程峰值约 167MB；`py_compile` 通过。
- 飞牛实机上同步进程不再被 OOM 杀掉，DSH/WorkBuddy/豆包会话后续按增量入库。

## [2.0.78] - 2026-12-29

### 修复

- 飞牛 FPK 安装后桌面不出现「知识中枢」图标、手机飞牛 App 也看不到应用。应用中心只在解包后的 `target/ui/config`（即 `app.tgz` 内）注册入口；此前 `ui/` 只放在 FPK 外层，`app_service`/`app_open`/`app_shortcut` 全为空。现改为把 `ui/config` 与图标随 `kb/` 一起打进 `app.tgz`，FPK 外层继续保留以兼容旧版；manifest 补 `desktop_applaunchname=kb-agent.main`、去掉 `install_type=root`，入口去掉会干扰注册的空 `desc`/`port`/`control` 字段。打包时新增悬空软链检查与 `ui/config`、`ui/images/icon_256.png` 存在性检查。
- 飞牛包用户的 `/home/<user>` 可能不存在，导致安装期 `pip`/`uv` 与运行期缓存写 `$HOME/.cache` 失败。安装/升级脚本与 `run.sh` 统一把 `HOME`、pip/uv 缓存与 `TMPDIR` 指到包自己的可写数据目录。
- 安装预检不再要求已移除的旧 `agent/` 目录，避免 2.x 精简包被误判为缺少载荷。

### 验证

- 飞牛 FNOS 实机重装 `kb-agent_2.0.78_all.fpk`：`app_service` 1 行（`kb-agent.main`，网关 `/app/kb-agent`）、`app_open` 1 行、`app_shortcut` 1 行（`desktop`）；应用启动后 `/api/about` 返回 `2.0.78`，`/api/health` 正常。

## [2.0.77] - 2026-12-28

### 修复

- **智能写作：提示词说了“细节不要问”，模型首轮仍追问地点/议题（S-724）**：2.0.76 升级后线上复测同一句明确通知请求（「写一份明天上午9点开全体会议的会议通知，发给全体员工，约300字。」），访谈官仍输出 Q1 会议议题、Q2 会议地点，会话停在 `interviewing / mode=standard`；提示词已是新版（20261228-4、含「会议地点、议题、联系人、落款」规则），模型不遵守。改为后端确定性闸门：首轮访谈、任务为写正文、`min_rounds == 0`（默认）、原请求非空白且去掉空白后 ≥12 字或带附件时，若模型返回 `ready=false`（要提问），后端直接忽略追问：`ready=true`、清空 `frontier`、删掉刚追加的助手追问消息、`mode=quick`，按现有 `brief`（缺口留在 `open_questions`）进入轻量确认卡。过短的模糊请求（如「写个通知」「帮我写一下」）仍允许先澄清；用户显式配置 `prep_min_rounds > 0` 时仍按配置问。
- 同轮把 `test_quick_mode_is_not_used_after_interview_asked_questions` 的输入改成 4 字模糊请求，保持“问过一轮后不再走轻量”的契约；新增 `test_actionable_first_request_overrides_model_questions_to_quick` 与 `test_short_vague_request_can_still_ask_questions`。

### 说明

- 2.0.76 已发布并本机升级（20:08:38 完成），线上首轮已能看到 `mode=quick`；2.0.77 是同一问题的后端兜底，不依赖模型配合。

## [2.0.76] - 2026-12-28

### 修复

- **智能写作：轻量通道确认后又跑 96 秒并在终审失败（S-723）**：2.0.75 复测「写一份300字全体会议通知」：首轮访谈 13.25s 直接出确认卡（模式 quick、无提问、跳过方案/证据，符合预期），但点确认后走的是既有「快写图」，仍依次跑起草 14s、强制自检 5s、终审 17.5s、修订 36s、二次自检 5s、二次终审 18s，合计 96.7s 且最终未通过。终审失败原因：① 快写图不跑 A5/A6，但 2.0.75 的快写图仍按 profile（notice 不是 promo）判断 `fast=False`，终审判「缺少 A5/A6 审校记录」两条 blocker；② 通知档案要求 ≥480 字、时限/联系人必含，而用户明确约 300 字；③ 自检给无依据句加 `【无检索依据…】` 标记、草稿保留 `【小节】` 标记，终审判内部标记入正文。
- **修法**：新增 `build_quick_writing_graph` / `validate_writing_quick_skeleton`（`QUICK_WRITING_NODE_TYPES`）：轻量通道改为「准备 → 起草 → 轻量门禁 → 打包交付」，不跑强制自检、A5/A6、终审和修订；`_graph_for_run(quick=True)` 返回轻量图；`writing_pipeline.begin_writing(quick=True)` 把 initial/detailed/revise/final 标为 skipped，`apply_prep_result` 按 mode=quick 把 plan/evidence 标 skipped；`gate_draft_case` 对 quick 用例：按原始草稿解析章节（保留章节信息），清理 `【小节】` 前缀与 `【无检索依据…】` 标记，写一份确定的 `finals[1].all_pass=true`、空审校记录与空审计，使 `pack_case` 可直接打包。`webchat` 把 quick 传给图选择与流水线。

### 说明

- 轻量通道适用范围仍限：访谈首轮 `ready=true` + `mode=quick` + 不提问 + 写正文任务；其余请求走既有完整链/快写图，不受影响。
- 2.0.75 的模型能力配置修复（`func_call`+`reasoning`）与访谈提问收紧已在本机生效，2.0.76 保留。

## [2.0.75] - 2026-12-28

### 修复

- **智能写作：工具其实一直没传给模型，智能体不可能查库（S-722）**：线上实测 `monitoring_tool_calls` 有 `kb_conv_search`/`kb_search` 调用记录，但 2.0.74 升级后首轮访谈仍把工具调用以原始 DSML 文本吐出来（`<｜｜DSML｜｜...>`），并且 `count_tokens` 日志 `tools=0`。根因是生产两条模型 `deepseek-flash`、`deepseek-v4-pro` 的 `abilities` 为 `[]`，native host 的 `func_call` 门控把所有工具置空（`host_api.py` `effective_funcs = ... if "func_call" in abilities else []`），模型只能凭提示词里的工具名硬编。已通过产品模型设置接口（`PUT /api/product/settings/models/llm/<uuid>`，带 `X-KB-Shell: 1`）为两条模型启用 `func_call` 与 `reasoning` 能力并落库；启用后复测：`monitoring_tool_calls` 出现 `profile_get`、`kb_conv_search`（两次）、`kb_search`，全部 success，模型不再输出原始 DSML。思考档位默认仍为 `provider_default`，未擅自关闭。
- **智能写作：能直接写的请求仍为会议地点/议题停下来问两句（S-720 补充）**：2.0.74 的提示词只在“查不到且会写偏”时问，模型仍把会议地点/议题当作阻断项。`writing_interview.md` 规则 2 收紧为：只有核心任务本身（写什么/给谁看/文种/基于哪份材料）无法确定才提问；地点、议题、联系人、落款、字号、篇幅等可用合理默认或“待确认”占位的细节不要提问，写进 `open_questions` 让用户在确认卡里改。`PREP_AGENT_VERSION` 升到 `20261228-4` 并登记 `20261228-3` 指纹，升级后自动替换三只写前智能体提示词。

### 说明

- 2.0.74 已发布并本机升级；2.0.75 为提示词收紧与模型能力配置修复（后者是生产模型配置数据改动，不随包迁移到其它安装；其它安装若模型未勾选“函数调用”，需要在「设置 → 模型」勾选后智能体才能用工具）。

## [2.0.74] - 2026-12-28

### 修复

- **智能写作：简单/明确的需求不再被强制问三轮（S-720）**：`DEFAULT_MIN_ROUNDS` 从 1 改为 0，`prep_min_rounds` 设置默认值与下限改为 0/0，`_round_policy` 下限放宽到 0；访谈提示词改为“先查再问，能直接写就不问”，只有查不到且会写偏的阻断问题才问，最多 1 轮、1~2 个问题。首轮模型判断信息已够时直接进入成文准备，不再触发后端“再确认一下”。
- **智能写作：明确请求走轻量通道，不再每次跑完整长流程（S-720）**：访谈首轮 `ready=true` 且 `mode=quick`、仍是写正文任务时，跳过方案官与证据官的两次模型调用，用文种配置生成最小确认卡；确认后写入 `mode`，`writing.py` 选择已有快写图（起草 → 终审，最多一轮定点修订），不再走 A5/A6 初审详审与 A7 修订；未走轻量通道的请求仍走完整链。轻量通道没有证据官时把用户本次诉求作为素材，修复“无依据就不会生成定稿”。
- **智能写作：智能体不知道知识库里有什么、找不到对话记录（S-721）**：新增 `kb_core/library_overview.py`，按真实目录生成 30 秒缓存的【知识库概览】（分类目录、已入库规模、原始对话归档覆盖日期与最近两天豆包/DSH/巴比条数、来源名词与检索顺序），注入写前访谈/方案/证据与对话助手提示词；新增只读工具 `kb_conv_search`（按来源/日期/关键词检索 `对话记录/YYYY-MM-DD.json` 原始归档，支持 digest/snippets）并加入写前访谈、证据官、写作角色与对话助手工具白名单。访谈/证据/对话提示词明确：豆包、DSH、巴比的聊天在知识库里，先查 `kb_conv_search`/`kb_search`，查不到再说缺哪段，不得声称“没有权限访问豆包”或让用户粘贴已有记录。`PREP_AGENT_VERSION` 升到 `20261228-3` 并登记旧提示词指纹，升级后自动迁移三只写前智能体的提示词与工具白名单。

### 说明

- **S-719（等待时长）部分缓解**：轻量通道把写前从“访谈→路由→方案+证据→确认→A1–A8”压到“一次访谈判断 → 确认卡 → 起草+终审”；标准流程与模型默认思考档位本次未改（模型实体 `abilities=[]` 导致关闭思考不生效的问题仍待处理）。需实测后再决定是否调整思考默认值。

## [2.0.73] - 2026-12-28

### 修复

- **智能写作：自动技能（推荐）模式下点「确认并开始写作」没反应（S-716）**：前端自动模式固定发 `skills: []`（表示不手工指定），后端确认分支把空列表当成「与当前确认方案技能不一致」拒绝确认；2026-12-28 18:28:24/28/29 三次点击均在 0.12–0.14 秒内返回错误事件，方案一直停在 `awaiting_confirm`。现在只有手工指定了技能才对照方案校验，自动模式按方案已确认的技能开始写作；新增回归测试（旧逻辑失败、修复后通过）。
- **智能写作：浅色主题下确认条与方案区看不清（S-717）**：确认条沿用了深色主题的 `rgba(255,255,255,.08)` 按钮底与浅金描边，浅色主题下几乎看不见；主按钮还是深字压深蓝底。改为浅色主题的实底卡片、可见描边与白字主按钮，并更新样式缓存版本。
- **智能写作：确认前缺一个看得见的修改入口（S-718）**：「继续修改」只把焦点放回输入框，用户看不出能怎么改。确认条新增「修改方案」按钮，展开可直接填写的修改说明并提交，助手据此重出方案。

### 说明

- 写作等待时长（S-719，已登记，未改代码）：2026-12-28 18:24–18:27 实测三轮 14.5s / 8.1s / 38.0s；模型输出里 60%–70% 是不可见的思考 token（如 2896 输出中 1992 推理），第三轮还串了「路由 → 方案+证据」3 次模型调用。可在「设置 → 模型 → 思考档位」关闭思考后验证效果。

## [2.0.72] - 2026-12-27

### 修复

- **Windows 安装器误接受原生 ARM64 Python（S-711，低）**：Windows 11 ARM64 上用原生 ARM64 Python 3.12.10（`win-arm64`、64 位）运行 2.0.71 安装器，`python_problem` 为空，入口把 Python 判为可用；真正安装会在加载仅 win_amd64 的二进制依赖时失败。根因：S-667 只检查版本与位数，ARM64 Python 同为 64 位；并且 Windows ARM64 的 x64 模拟层中 `platform.machine()` 对 AMD64 Python 也返回 ARM64，不能据此判断。修法：`windows/setup.py` 改用 `sysconfig.get_platform()` 校验解释器构建平台，只接受 `win-amd64`；拒绝原生 ARM64 Python 时明确说明当前平台与 x64 安装指引；`inspect_install()` 输出 `python_platform`。

### 验证

- 真实 Windows 11 ARM64 主机 + python.org 官方 `python-3.12.10-embed-arm64.zip`（10,413,299 B，SHA-256 `3065efc3…5532`）：2.0.71 的 `python_problem=""`；候选修复后 `python_platform=win-arm64`，明确拒绝，不再显示 Python 通过。
- 新增 `kb-next/tests/product/test_windows_setup_python_arch_s711.py` **3 条**：旧 HEAD 新回归 **3 failed**，修复后新回归与相邻安装器测试 **21 passed**；macOS 全 31 个 `test_windows*.py` **127 passed**；修复前真实 Windows 2.0.71 安装副本 30 个 `test_windows*.py` **123 passed / 1 skipped**。证据 `docs/evidence/audit-20261227/s711-windows-arm64-python-arch/`。
- 完整门禁 `kb-next/scripts/check.sh` **1652 + 182 passed**；`kb_ver.sh --check` ✓ 2.0.72。
- 2.0.72 三平台包已发布至 GitHub（release **499353703**）与 Gitee（**1524297**）；Mac 官方升级 op `20261227-170035-21fc83` 与 Windows 官方升级 op `20261227-170138-661e06` 均 done。Windows 升级后的正式安装副本用同一 ARM64 Python 自检：`python_platform=win-arm64`、`python_problem` 明确拒绝；31 个 `test_windows*.py` **126 passed / 1 skipped**。两安装副本 34 个关键文件 SHA 全匹，证据 `docs/evidence/release-2.0.72-20261227/README.md`。

### 发布说明

- 2.0.72 只补 Windows 安装器的解释器架构预检；2.0.71 的多实例 Plugin Runtime 端口回退、2.0.70 的单块精确检索等修复保留。不宣称原生 ARM64 平台受支持；本机 Parallels 的 Windows 11 ARM64 21H2 x64 模拟层无 AVX。发布后在 GitHub 托管 Windows Server 2022 x64（AVX/AVX2、Python 3.12.10 win-amd64）用正式 ZIP 补验：管理员与临时标准非管理员用户各自从空知识根全新安装通过，真实 PaddleOCR 将仅图像 PDF 识别为 1 块并可精确检索，四服务健康。同一 x64 镜像上正式 ZIP 的 WebView2 桌面壳随后也验过：真实 pywebview 窗口、10 个导航页点击、0 控制台异常、第二次启动退出 0 只保留一个窗口、WM_CLOSE 后四服务端口全停。随后用第三方开源引擎 ClamAV 1.5.5（签名库经 freshclam 更新）扫描同一正式 ZIP（单包 176.46 MiB）与解压后 3869 个文件（121.38 MiB），**感染 0**（`scan_zip` / `scan_extracted` 均为 `infected_files=0`）。另在 GitHub 托管 Windows 11 Enterprise ARM64 客户端桌面（25H2，Prism x64 模拟，AVX/AVX2、官方 x64 Python 3.12.10）用同一正式 ZIP 全新安装：`--check` 七项全 true，真实 PaddleOCR 把仅图像 PDF（文本层 0 字）识别为 1 块，81.8 s 入库并经网关精确检索命中，四服务 200。Windows 10 客户端桌面、Windows 11 x64 原生客户端桌面、商业杀毒/SmartScreen 与原生 ARM64/32 位仍未验收，A-10 不关闭。证据 `docs/evidence/audit-20261227/a10-windows-x64-ci-20261227/`、`docs/evidence/audit-20261227/a10-windows-x64-gui-20261227/`、`docs/evidence/audit-20261227/a10-windows-x64-clamav-20261227/` 与 `docs/evidence/audit-20261227/a10-windows-11-arm-client-20261227/`。

## [2.0.71] - 2026-12-27

### 修复

- **同机两个实例并发时，第二个 Plugin Runtime 调试端口冲突（S-710，高）**：Windows 上主用户 `kevin` 与临时标准非管理员用户 `kbqa` 同时运行，服务端口由 `windows/kbctl.py` 自动错开为 8766/8767/8770/8771 与 8768/8769/8772/8773；但 `kbqa` 的 Plugin Runtime 子进程仍默认监听 `0.0.0.0:5401`，与主用户冲突后反复退出（日志「标准输出流意外关闭」），Host 工具全部不可见（`tools=0`）。智能写作先报无可用模型，配置模型后又把模型输出的 DSML 工具调用标记当正文显示。根因：`kb-next/src/langbot/pkg/plugin/connector.py::_managed_runtime_debug_port()` 只读取 `display_plugin_debug_url` 的端口，不检查同机另一 Core 是否占用；而且 Windows 在 `0.0.0.0:5401` 被占用时仍可能允许绑定 `127.0.0.1:5401`，不能用回环探测判断。修法：按 Runtime 实际监听的 `0.0.0.0` 探测配置端口，被占时向后（到 65535 后回绕）找空闲端口，更新内存中的调试 URL 并 warning；只影响 Core 管理的 stdio Runtime 启动路径，不持久改配置、不改 876x 服务端口、不另起服务。

### 验证

- 新增 `kb-next/tests/product/test_plugin_runtime_debug_port_s710.py` **4 条**：修复前 HEAD `aea6230f2` 的临时 worktree **4 failed**，修复后 **4 passed**（覆盖回退、首选空闲不改、按 `0.0.0.0` 检测绑定占用、传递通配地址）。
- 真实 Windows 11 ARM64 + x64 模拟层（无 AVX）的标准非管理员临时用户 `kbqa`（`ELEVATED=False`、独立知识根 `C:\Users\kbqa\kb-root-fullflow`，不接触 kevin 的 `C:\kb-root60`）走通：真实 WebView2 上传 1,438 B 文本 → 约 46s 内 1 篇/1 块自动入库 → 网页/API 精确与语义检索 → 页面点击编译（19 节点/30 边）→ 质量 100 的知识页（6 条原文证据）→ Wiki → 模型问答。主用户 5401 被占时，覆盖候选 connector 并只重启 kbqa 四服务，日志显示 **using 5402**、Runtime 监听 5402 归属 kbqa、`count_tokens … tools=33`；问答正确给出松风八号、22:30、二号楼三层值班室、603，来源 `kbqa-fullflow-2070.txt`，页面错误 `[]`。证据 `docs/evidence/audit-20261227/a10-win-standard-user-fullflow-20261227/`。
- 完整门禁 `kb-next/scripts/check.sh` **1649 + 182 passed**（hv `kb-check-2071-s710`，85s / 0.90GB / rc0，`28-full-check-2071-raw.txt`）；`kb_ver.sh --check` ✓ 2.0.71。
- 临时账号、隔离知识根、任务和临时口令已删除；主用户 5401 与 8766/8767/8770/8771 四服务仍健康，`/api/about`=2.0.70（升级前）。

### 发布说明

- 2.0.71 修复同一台 Windows 上多个 Core 实例并发时第二个实例的 Plugin Runtime 端口冲突；2.0.70 的 S-709 修复保留。仍是 Windows 11 ARM64 的 x64 模拟层（无 AVX）且标准用户验收是已安装程序+本地测试配置，不是标准用户全新安装；真正 x86-64/Windows 10、原生 ARM64/32 位、真实 PaddleOCR 与第三方杀毒未验收。

## [2.0.70] - 2026-12-27

### 修复

- **单块知识库的精确关键词仍搜不到（S-709，高）**：新建空知识库后只上传 1 篇 230 字文本（1 块，已完成入库），网页与 `/api/search` 搜原文精确词「青松九号」仍返回 0 条；长句向量检索能命中同一块，放宽阈值能召回但 `exact=false`、`kw_score=0`。根因：单块语料 `N=1` 时 BM25 的所有 IDF 均为负，`hybrid_search.py` / `kb-next/src/kb_core/retrieval.py` 只保留 `scores[i] > 0` 的 keyword 候选，且只在 keyword 候选上计算 `exact`，最后还要求 `kw_score>0`，于是精确字面命中完全没有入口（S-707 只覆盖了正 BM25 低于阈值）。修法：向量候选和 BM25 候选都独立检测原文精确命中；负 BM25 候选若含查询原文也保留；精确命中不再依赖 `kw_score>0`（仍由 `query_is_meaningful` 拦截单字/虚词）；两份检索源同步。

### 验证

- 新增 `kb-next/tests/kb_core/test_retrieval_qa.py::test_single_chunk_negative_bm25_exact_match_s709` 与根测试 `tests/test_search_relevance.py::test_single_chunk_negative_bm25_exact`；旧 HEAD `ac283060c` 上 kb-next 回归 **1 failed**、根测试 4 项 FAILED；修后 kb-next 该文件 **11 passed**、根测试全过。
- 标准非管理员 Windows 用户 `kbqa` 的独立空知识根经真实 WebView2 上传 1 篇/1 块（T+36s 自动入库）：修复前「青松九号」0 条，覆盖两份修复文件重启后网页 1 条「原文命中」、API `exact=true`、`kw_score=-0.55`、`vec_score=0.0133`；原主用户专属词「蓝鲸七号」仍 0 条（知识根隔离）；页面错误 `[]`。证据 `docs/evidence/audit-20261227/s709-standard-user-single-chunk-exact/`、`a10-win-standard-user-20261227/`。
- 完整门禁 `kb-next/scripts/check.sh` **1645 + 182 passed**（hv `kb-check-2070-s709`，84s / 0.90GB / rc0；`docs/evidence/audit-20261227/s709-standard-user-single-chunk-exact/full-check-postbump-raw.txt`）；`ruff`、`compileall` 通过。测试账号、隔离知识根与临时脚本已清理，主 Windows 实例已恢复四服务 200。

### 发布说明

- 2.0.70 修复单块/极小知识库的精确字面检索；仍为 Windows 11 ARM64+x64 模拟层（无 AVX）的迭代验证，真正 x86-64/Windows 10、原生 ARM64/32 位、真实 PaddleOCR 与第三方杀毒未验收。

## [2.0.69] - 2026-12-27

### 修复

- **小知识库的精确短关键词搜不到（S-707，高）**：Windows 2.0.68 的真实 10 篇测试库中，网页与 `/api/search` 搜「蓝鲸七号」「每周五」「6677」都返回 0 条，而原文块明确含这些词；放宽阈值后可见块为 `exact=True`，但 `vec_score` 为负、`kw_score` 只有 0.96–1.91。根因：`hybrid_search.py` / `kb-next/src/kb_core/retrieval.py` 在给 exact 加 0.05 分之前先用 `MIN_BM25=8` / `MIN_VEC_SIM=0.2` 过滤，小库 BM25 达不到 8，短词向量分又为负，精确命中的块被提前丢掉；字面命中另要求查询至少 3 字，两字词「蓝鲸」「七号」也被漏。修法：`exact=True` 且 `kw_score>0` 的融合结果跳过相关性门槛；精确字面命中最小长度 3→2（单字/常见虚词仍由 `query_is_meaningful` 拦截）；两份检索源同步。
- **证据摘录截掉命中词（S-708，中）**：S-707 修复后「蓝鲸七号」已返回 1 条「原文命中」，但网页只显示正文前 600 字；该词在 698 字原文末尾，用户仍看不到为何命中。修法：`templates/main.html` 新增 `_searchExcerpt`，按第一个命中位置向前约 35%、向后约 65% 取约 600 字并加省略号，再交给高亮；无命中时保持原行为。

### 验证

- 新增 `test_retrieval_qa.py` 小库精确短词回归与 `test_search_excerpt_s708.py` 摘录契约回归；旧 HEAD 两条各 **1 failed** → 修后 **10 passed / 1 passed**；完整 `kb-next/scripts/check.sh` **1645 + 181 passed**（hv `kb-check-2069-s707-s708b`，110s / 0.95GB / rc0）。
- Windows 11 ARM64 + x64 模拟层（无 AVX）的真实 WebView2：上传新 DOCX 约 56 秒自动入库、点击编译约 44 秒 `compiled=true`、生成同名知识页 quality 100/100、进入 Wiki 可见 6 条原文证据、智能写作引用该文档正确回答「蓝鲸七号」；修复后网页对短词返回并高亮命中，长句检索仍保持正常结果。

### 发布说明

- 2.0.69 修复短关键词精确命中与证据摘录可见性；Windows 11 ARM64 的 x64 模拟层验收不等于真正 x86-64 / Windows 10 / 有 AVX 的真实 PaddleOCR 验收，A-10 不关闭。

## [2.0.68] - 2026-12-27

### 修复

- **知识根模式下智能写作模型设置投影写错目录（S-705，高）**：Windows 真实 2.0.67 上切换智能写作默认模型（deepseek-flash → deepseek-v4-pro → 恢复），只改了程序目录 `data/config/system.json` 的 `ai.model`；旧知识维护 worker 实际读取的知识根 `系统数据/config` 没有更新，根下 `system.json` 甚至不存在；同一路径逻辑也影响 macOS 知识根模式。根因：S-616 之后旧 worker 跟随 `KB_DATA_DIR/config`，而 `legacy_projection` 仍从 `KB_ROOT`/当前目录拼 `<legacy>/data/config`；产品设置的 `apply_to_env()` 把 `KB_ROOT` 设为程序根。修法：不传 `legacy_root` 时投影目录改从 `KB_DATA_DIR`（兼容 `KB_DATA_ROOT` / `RAG_DATA_DIR`，未设时保留旧回退）取 `config`；显式 `legacy_root` 的脚本/迁移语义不变，加密辅助函数改接收配置目录。新增 `test_step12b_projection_data_root.py`。
- **Windows 卸载器导入安装器时自造 data，导致 `--remove-program` 永远自拦（S-706，高）**：2.0.67 在只删掉了程序目录 `data` 的隔离副本上再跑 `--remove-program`，卸载器又生成 `data/home`、`data/paddle-cache` 并拒绝整删；根因是 `uninstall.py` 为取路径 `from windows import setup`，而 `setup.py` 顶层导入 `paddle_boot`，其模块级 `ensure()` 在尚无 `RAG_DATA_DIR` 的卸载/安装入口把缓存写进程序目录，随后被旧 `data/` 安全规则拦截。修法：新增轻量 `windows/install_paths.py`（只 import `kbctl`），卸载器与开机启动改用它，不再导入安装器；`setup.py` 导入 `paddle_boot` 时临时跳过模块级 `ensure()`（保留 `runtime_problem()`/`paddle_boot` 属性），正常服务与 OCR 入口仍执行 `ensure()`；Windows 源码 ZIP 必需清单纳入新模块。新增 `test_windows_uninstall_no_setup_s706.py`。

### 发布说明

- 2.0.68 同时修复上述两个 Windows/知识根问题，并保留 2.0.67 的多格式知识页与 Windows ZIP 精简修复。2.0.68 仍是供用户实测的迭代版，不是正式版。

### 工程验证

- S-705 旧 HEAD 回归 **1 failed**（实际写到 `repo/data/config`）→ 修后 **1 passed**；S-706 旧 HEAD **1 failed**（`--remove-program` 报旧布局 data）→ 修后 **1 passed**。两变动合计后完整 `kb-next/scripts/check.sh`（hv `kb-check-2068-s705-s706`）**1644 + 180 passed**（57.24s + 1.47s；hv 61s / 0.87GB / rc0）。
- 真实 Windows 11 ARM64 + x64 模拟层（无 AVX，安装根 `C:\kb60\知识中枢-2.0.60`，测试知识根 `C:\kb-root60`）：修复前产品默认模型改变只更新程序 `data/config`；修复候选覆盖重启后，根 `系统数据/config/models.json` 与 `system.json` 随之更新，旧 worker `/api/config` 的 `ai.model` 由 deepseek-flash→deepseek-v4-pro→deepseek-flash，产品设置恢复原值。
- 同 VM：隔离副本删除任何测试数据目录、覆盖 S-706 候选后，`--remove-program` 不再生成 `data`/`models` 缓存，12.8 秒内删除 3.28GB 程序副本；原安装、原知识根和指针保留。正式 2.0.68 包构建/双站发布与升级后实测见 `docs/evidence/release-2.0.68-20261227/`。

## [2.0.67] - 2026-12-27

### 修复

- **Windows 源码 ZIP 带上开发证据，超过 Gitee 附件上限（S-704，发布阻塞）**：2.0.66 发布时 Windows ZIP 106,174,947 B，大于 Gitee 单附件 100 MiB（104,857,600 B）；Gitee 拒收 Windows zip，只上传了 DMG/FPK，下载页缺 Gitee Windows 包。ZIP 内有 3,997 条 `docs/evidence`（未压缩 69.74 MiB、压缩后 48.66 MiB），而 FPK/DMG 一直排除该目录。修法：`.gitattributes` 增加 `/docs/evidence export-ignore`，让 `git archive` 生成的 Windows 包不带开发证据；新增 `test_release_packages_exclude_evidence_s704.py` 用真实 `git archive` 断言 0 条 evidence 且保留用户文档。重建后的 Windows ZIP 约 51.7 MiB（54.2 MB），Gitee/GitHub 三包发布完整。

### 发布说明

- 2.0.67 包含 2.0.66 的 S-701–S-703（Windows 多格式知识页链路：csv/html/markdown、数字文本 PDF、xlsx XML 实体）及本版 S-704 打包修复。2.0.66 因 Gitee Windows 附件被拒收而未完成三站发布，仅 GitHub 拿到三包；2.0.66 的 release 与 tag 由 2.0.67 发布流程清理。2.0.67 是完整三平台发布版，但仍属供用户实测的迭代版，不是正式版。

### 工程验证

- 旧 HEAD 属性下 `git archive` 含 `docs/evidence` 3,996 条、总 8,465；工作树新属性下 evidence **0 条**、总 4,468；新回归 `test_release_packages_exclude_evidence_s704.py` 1 passed。
- 2.0.66 的 S-701–S-703 完整门禁 **1641 + 180 passed**（hv `kb-check-2066-pre`，71s / 0.87GB / rc0）；真实 Windows 11 ARM64 + x64 模拟层上传 5 类格式后知识页 8 页全部 quality 100、搜索 5/5、Wiki 8 页。2.0.67 打包改动另行全量门禁与真实三包发布回读，详见 `docs/evidence/release-2.0.67-20261227/`。
- 边界不变：Windows 11 ARM64 + x64 模拟层无 AVX；真正 x86-64/Windows 10、原生 ARM64/32 位、真实 PaddleOCR 与普通交互用户完整流程未验收，**A-10 不关闭**；S-698 仅登记；NAS/Hnas 未动。

## [2.0.66] - 2026-12-27

### 修复

- **csv/html 已入库可检索却不生成知识页（S-701）**：Windows 2.0.65 真实 GUI 上传 `csv`、`html` 自动向量入库成功，点「生成知识页 50」却只新增 xlsx/pptx 两页。根因：`knot.py` 的候选扩展名仍漏 `.markdown/.csv/.html`，`to_text` 也没有 csv/html 直读分支（S-700 只修了 fast_compile/night_worker）。修法：候选扩展名补齐；`.markdown/.csv` 直接读，html 去 script/style 与标签。修复后真实 Windows 知识页 4→8，CSV/HTML 均生成页面且质量 100。
- **数字文本 PDF 在无 markitdown 时被送去 OCR（S-702）**：Windows 2.0.65 的数字文本 PDF 已入库可检索并 `compiled=true`，但「生成知识页 50」因 `No module named 'markitdown'` 落到无 AVX 不可用的 PaddleOCR，最终内容不足。根因：`doc_pipeline.convert_to_md` 对 PDF 只先试 MinerU/markitdown，缺失时直接 OCR，没有先用已装的 PyMuPDF 抽文本层。修法：新增 `_pdf_direct_text` 并在 OCR 前使用；真实 Windows 上同一 PDF 文本 0→188 字符，生成页面质量 100。
- **xlsx 直读文本残留 XML 数字实体，知识页证据质量 0（S-703）**：Windows 实测 `knot.to_text(xlsx)` 返回 `&#26426;...` 实体串，页面 quality 0、5 条证据全部原文未找到。根因：`doc_pipeline._ooxml_direct_text` / `_salvage_ooxml_text` 去掉标签后未 `html.unescape`，openpyxl 的 sharedStrings.xml 用数字实体写中文。修法：两条 OOXML 直读路径统一反转义；同一文件读回 1041→194 字符正常中文，重新生成的页面质量 100。

### 工程验证

- 真实 Windows 11 ARM64 + x64 模拟层（无 AVX）2.0.65 安装副本：通过真实 WebView2 GUI 上传 xlsx、pptx、数字 PDF、csv、html（另有 1 个 73 字短 CSV 按设计内容过短），全部自动入库成功（12–34s），编译后 `compiled=true` 8/9、9 篇均 `ingested=true`；真实模型生成知识页后 8 页全部 quality 100，真实搜索页 5/5，Wiki 8 页；无 console/page 错误。
- 新增回归 3 条：修复前 **3 failed** → 修复后 **3 passed**；完整 `kb-next/scripts/check.sh`（hv `kb-check-2066-pre`）**1641 passed + 180 passed**（66.95s + 2.17s；hv 71s / 0.87GB / rc=0，`docs/evidence/audit-20261227/full-check-2066-pre-raw.log`）。`ruff`、`py_compile`、`git diff --check` 通过。
- 证据：`docs/evidence/audit-20261227/windows-vm-test-20261227/s701-windows-multiformat-kpages.md` 及同目录 `scripts/`、`s701-*` 日志/截图/样本。
- 边界不变：仍是 Windows 11 ARM64 上的 x64 模拟环境，真正 x86-64/Windows 10、原生 ARM64/32 位、真实 PaddleOCR 与普通交互用户完整流程未验收，**A-10 不关闭**；S-698 仅登记；NAS/Hnas 未动，A-01/A-03/A-06/A-07/A-09/A-12/A-13 仍待用户。

## [2.0.65] - 2026-12-27

### 修复

- **Windows 新壳上传后没有自动向量入库（S-699）**：2.0.64 在 Windows 11 ARM64 + x64 模拟环境实测，文档管理上传后清单停在「待处理」；手动编译后变成「已抽取知识，待补向量索引」（`compiled=true`、`ingested=false`），语义检索永远查不到。根因：新壳 `/api/fs/upload` 直接写 workdocs，只写 `.compile_kick`；Mac/Linux 有 cron 的 `kb_ingest_daemon → bulk_ingest.py`，Windows 没有 cron，四服务里没有替代者。修法：`docupload.trigger_compile()` 同时写 `.ingest_kick`；`app.py` 在 Windows 启动进程内监视线程，用既有 `bulk_ingest.py` 入库（单线程、CPU 水位 65；无 AVX 时 `--no-ocr` 保留扫描件队列），成功且无新上传时清信号，失败/运行中有新上传则保留。实测新上传 `.md` 自动变成 `completed` / `ingested=true`，随后搜索命中。
- **md、txt、csv、html 不进快速/夜间编译（S-700）**：上传 `.txt` 后清单为 `pending`，系统设置「编译文档」日志却是「待处理=0」；手动 `bulk_ingest` 后仍 `compiled=false`。根因：`fast_compile.EXTS` 与 `night_worker.collect_docs()` 的扩展名列表都漏掉 `.md/.markdown/.txt/.csv/.html`（`compile_one` 其实已有 md/txt 分支），且 `fast_compile.read_text` 对文本依赖未安装的 markitdown。修法：两个候选收集器纳入这些文本格式；`fast_compile.read_text` 与 `night_worker.compile_one` 用 UTF-8 直读 md/markdown/txt/csv，html 去掉 script/style 与标签。实测 `fast_compile` 将 `待处理=2` 的 `.txt` + `.md` 经真实模型抽取成功 2 篇，图谱节点 19→36、边 30→84。

### 工程验证

- 候选修复先覆盖到 Windows 11 ARM64 + x64 模拟层（Python 3.12.10 AMD64，无 AVX）的 2.0.64 安装副本，再在同一 VM 用真实 WebView2 GUI 验证：配置真实 DeepSeek 模型并对话；真实上传 docx/txt/md；修复前后对比快编与自动入库；真实模型生成 3 张知识页（质量 100）；语义检索命中新文档；无 console/page 错误。原始记录与截图见 `docs/evidence/audit-20261227/windows-vm-test-20261227/s699-s700-windows-daily-gui.md`。
- 新回归 6 条：旧 HEAD 临时 worktree **6 failed**，修复后 **6 passed**；相关定向回归 **26 passed**；`ruff` 通过；完整 `kb-next/scripts/check.sh`（hv `kb-check-2065-pre`）**1638 passed + 180 passed**（61.09s + 1.82s；hv 68s / 1.03GB / rc=0，`docs/evidence/audit-20261227/full-check-2065-pre-raw.log`）。
- 本轮仍是 Windows 11 ARM64 上的 x64 模拟环境；真正 x86-64、Windows 10、原生 ARM64/32 位、真实 PaddleOCR 与完整日常 GUI 未验收，**A-10 仍未关闭**；S-698 旧 `doctor.py` 仍只登记。NAS/Hnas 未动；A-01/A-03/A-06/A-07/A-09/A-12/A-13 仍待用户。

## [2.0.64] - 2026-12-27

### 修复

- **旧站模型配置在 Windows 与 `RAG_LLM_CONFIG` 下路径分叉（S-695）**：`_seed_deepseek()` 读 `config.LLM_CONFIG`（默认 `...\config\models.json`），而 `load()/save()` 用 `model_manager.CFG`（`...\config/models.json`）；Windows 下同一文件出现两种写法，`apiKeyRef` 与 `configFile` 不一致，设置 `RAG_LLM_CONFIG` 时种子读取与 load/save 甚至会指向两个文件。根因：`CFG` 单独拼接而没有复用 `config.LLM_CONFIG`。修法：`CFG = config.LLM_CONFIG`；新增 `test_model_manager_config_path_s695.py`，子进程设 `RAG_LLM_CONFIG` 后断言种子与 load/save 同一路径。HEAD 旧码 worktree 先红 1 failed，修后 macOS 相关 42 passed。
- **Windows 自更新依赖清单路径为混合分隔符（S-696）**：`_requirements_path()` 返回 `app\deploy/requirements-windows.txt`，与 `Path` 对象的原生反斜杠路径不相等。根因：`_requirements_rel()` 的正斜杠没有在拼路径后 `normpath`。修法：主清单与 `requirements-server.txt` 回退统一 `os.path.normpath(os.path.join(...))`，只规范分隔符，不改变清单选择。
- **Windows 专项回归在真实 Windows 上跑不通（S-697，测试）**：2.0.63 的 28 个 `test_windows*.py` 在 Windows 11 ARM64 + x64 模拟环境实测 **12 failed / 106 passed / 1 skipped**。除 S-695/S-696 两项产品问题外，另外 10 个失败来自测试为 POSIX 模拟留下的假定：`#!/bin/sh` 假 Python 不可执行、测试环境缺 `SYSTEMROOT` 使假服务 socket 报 10106、删除并不存在的 `os.sysconf`、patch 不存在的 `asyncio.start_unix_server`、Windows `TextIOWrapper` 输出 CRLF、s657 测试未加 SDK 源路径。修法：改用 monkeypatch 返回 `CompletedProcess`、保留系统目录变量、`hasattr` 守卫、`raising=False`、换行归一、补 `kb-next/sdk/src`。**不改产品断言目标**。

### 工程验证

- 真实 Windows 11 **ARM64 + x64 模拟环境**（Python 3.12.10 AMD64、agent-venv + pytest 9.2.0）：同一台 VM 上用 `git archive HEAD` 2.0.63 基线跑 28 个 Windows 平台回归 = **12 failed / 106 passed / 1 skipped**（18.33s）；覆盖修复后跑原 28 个 + S-695 新回归共 29 个文件 = **119 passed / 1 skipped**（30.51s，skip 为 `skipif(sys.platform == 'win32')` 的非 Windows 分支，预期）。原始日志与分类见 `docs/evidence/audit-20261227/windows-vm-test-20261227/s695-s696-real-windows-tests.md`、`...-baseline.txt`、`...-after.txt`。
- 真实 Windows 逐模块导入根目录 96 个与 `kb-core` 79 个生产模块共 175 个：**174 导入 OK，1 失败**；唯一失败为旧站 Linux cron `doctor.py`（顶层调用 Unix `ps`），Windows UI/四服务不导入它；登记 S-698，未把它写成支持。证据 `s695-production-import-smoke.json`。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-2064-prebump`）：**1632 passed + 180 passed**（72.17s + 2.05s；hv 77s / 0.96GB / rc=0，`docs/evidence/audit-20261227/full-check-2064-prebump-raw.log`）。`ruff` All checks passed；`kb_ver.sh --check` ✓ 2.0.64；`git diff --check` 无输出。
- 用户 10:45 重新启动 VM 后读回：四服务 8766/8767/8770/8771 全 200，`/api/about`=2.0.63 / `3ab27bdf8a97`，`/api/health` ok、`/api/update/status` up_to_date，WebView2 窗口 PID 5396 / 标题「知识中枢」；确认之前是 Parallels 暂停，并非升级后服务起不来。原始输出 `windows-vm-test-20261227/s694-vm-restart-recheck.txt`。

### 发布与本机升级

- 发布 tag `v2.0.64`（annotated `32ecc97c…`，peeled `92ffc33c7`）；GitHub 发行版 **499120404** / Gitee **1522557**，三包：FPK 87,583,826 B `00fcccdb…`、DMG 52,578,013 B `77b4f714…`、Windows zip 101,581,448 B `79f8fb9c…`；Gitee 三附件逐个完整下载回读 SHA-256 全匹配，GitHub API digest 全匹配；两站/本地均只留 v2.0.64，旧 v2.0.63 发行版与 tag 已清。
- 本机官方自升级操作 **`20261227-111107-061a9b`** done（2.0.63→2.0.64，11:11:07–11:12:20，hv 79s）；`/api/about`=2.0.64 / `92ffc33c7e36`、health ok、up_to_date/can_apply=false、docs 239 / chunks 28,558 / nodes 1,443 / edges 6,354 / compiled 237 / kpages 299；安装副本关键文件与主线 SHA 一致。
- **Windows 11 ARM64 + x64 模拟环境**经同一官方接口由 2.0.63 升级 2.0.64：操作 **`20261227-111250-e0aa95`** 11:12:50→11:15:52 done；`/api/about`=2.0.64 / `92ffc33…`、health ok、四服务全 200、WebView2 窗口仍在、python 进程无可见控制台；升级后的安装副本 29 个平台测试文件 **119 passed / 1 skipped**（36.96s）。
- `dist/` 只留 2.0.64 三包+`.sha256`+用户手册；旧 2.0.63 三包、`deploy/.build`、`mac/installer/.build` 与本次升级备份 `20261227-111107-061a9b` 已清。完整证据 `docs/evidence/release-2.0.64-20261227/README.md`。
- 边界不变：真正 x86-64 Windows、Windows 10、原生 ARM64/32 位、真实 x64 PaddleOCR 与配置模型后的完整日常 GUI 仍未验收，**A-10 不关闭**；S-698（旧站 `doctor.py` CLI 不能在 Windows 运行，非 UI/四服务路径）仅登记未修；NAS/Hnas 未动，A-01/A-03/A-06/A-07/A-09/A-12/A-13 仍待用户。

## [2.0.63] - 2026-12-27

### 修复

- **Windows 上 BM25 索引重建失败（S-691）**：Windows 用 mmap 加载旧索引后会继续占用 `.npy`；后台定时重建或子进程 `bm25_build.py` 调 `save()` 时，`os.replace()` 覆盖旧文件被 Windows 拒绝（`PermissionError: [WinError 5] 拒绝访问` / `PermissionError(13)`），搜索只能停在使用旧索引。根因：`bm25_fast.load()` 无条件 `np.load(..., mmap_mode='r')`，而 Windows 不允许替换仍被内存映射的文件（POSIX 允许）。修法：新增 `_load_mmap_mode()`，Windows 索引数组整块读入内存并释放文件句柄，POSIX 保持 mmap；根 `bm25_fast.py` 与 `kb-next/src/kb_core/bm25.py` 同步。Windows 11 ARM64 + x64 模拟环境、Python 3.12.10 AMD64、numpy 2.3.5 实测：旧码 `load_type=memmap`、`REBUILD_SAVE=FAIL PermissionError(13)`；修复版 `load_type=ndarray`、`REBUILD_SAVE=OK`（`docs/evidence/audit-20261227/s691-bm25-windows-mmap-raw.txt`）。新增 `test_bm25_windows_mmap_s691.py`；完整门禁 **1627 + 180 passed**（74s / 1.04GB，`docs/evidence/audit-20261227/full-check-2063-s691-raw.log`）。

### 工程验证

- 完整 `kb-next/scripts/check.sh`（hv `kb-check-2063b`）：**1627 passed + 180 passed**（70.96s + 2.96s；hv 77s / 0.95GB / rc=0，`docs/evidence/audit-20261227/full-check-2063b-raw.log`）。`kb_ver.sh --check` ✓ 2.0.63；`kb_release.py --check-docs` ✓；`deploy/check_release_integrity.sh . source` OK；`secret_scan.sh` 阻断 0 / 提示 2。
- Windows 11 ARM64 + x64 模拟环境（Python 3.12.10 AMD64，numpy 2.3.5）实际文件锁对照：HEAD 旧码加载为 `memmap`，同目录重存 `PermissionError(13)`；修复版加载为 `ndarray`，`REBUILD_SAVE=OK`。这是库级真机验证，不是 Windows 完整应用/GUI 复验。
- 三包回读：FPK app 3327 条目 private=0、amr=0；Windows zip 8261 条目 private=0；DMG payload 2975 文件 private=0。三包内 `bm25_fast.py` 与 `kb-next/src/kb_core/bm25.py` SHA-256 均与主线一致（`docs/evidence/release-2.0.63-20261227/package-audit.txt`）。

### 发布与本机升级

- 发布 tag `v2.0.63`（annotated `31f96d76…`，peeled `64d7eab76`）；Gitee 发行版 **1522213** / GitHub **499062636**，三包：FPK 87,575,718 B `3d8600ec…`、DMG 51,967,343 B `92622d6e…`、Windows zip 101,507,690 B `bc73a76c…`；两站/本地均只留 v2.0.63，旧 v2.0.62 发行版与 tag 已清。
- 本机官方自升级操作 **`20261227-094131-b5bb8c`** done（2.0.62→2.0.63，09:41:31–09:42:41），`/api/about`=2.0.63 / `64d7eab76`、health ok、up_to_date/can_apply=false、nodes 1443 / edges 6354 / docs 239 / compiled 237 / kpages 299；安装副本 `bm25_fast.py`、`kb-next/src/kb_core/bm25.py` 与主线 SHA 一致，三处 KBShell 均 `28a575ce…`。`dist/` 只留 2.0.63 三包，旧包、两个构建 `.build` 与升级备份已清。证据 `docs/evidence/release-2.0.63-20261227/README.md`。
- 边界不变：本轮 Windows 只验证索引库级文件锁与加载，未重新完成 2.0.63 Windows 全套安装/GUI；真正 x86-64 Windows、Windows 10、原生 ARM64/32 位、真实 x64 PaddleOCR 与完整日常 GUI 仍未验收，**A-10 不关闭**；NAS/Hnas 未动。

## [2.0.62] - 2026-12-27

### 修复

- **空库知识图谱把生产快照当全库总数（S-688）**：Windows 2.0.61 空知识根打开「知识图谱 → 关系图谱」，页面显示「图中 0 个节点 / 0 条关系；全库 31,612 个节点 / 163,122 条关系」，而 `/api/nebula/meta` 实际为 `total_nodes=0,total_edges=0`。根因：kb-next 与旧站两份 `universe.js` 用 `total_nodes || 31612` / `total_edges || 163122` 兜底，把合法的 0 当成缺省。修法：桌面+手机共 6 处改为缺失或 0 时显示 0；新增 `test_nebula_empty_totals_s688.py`（旧码 1 failed → 修后 1 passed）。Windows 当前用户覆盖修复文件并清缓存后，图谱显示「全库 0 个节点 / 0 条关系」（`s688-nebula-after.png`）。
- **Windows 运行环境页把无 AVX 的 PaddleOCR 报成缺包（S-689）**：2.0.61 升级后 `/env` 显示「体检发现异常 / 依赖库 缺 1 个 / 缺：paddle」，实际 paddle 与 paddleocr 已安装、其它 26 个依赖可导入，真正原因是该 Windows 11 ARM64 模拟层不提供 AVX。根因：`env_web._native_check()` 用同一个 import 探针统计全部依赖，没有复用 `paddle_boot.runtime_problem()` 的 AVX 预检。修法：新增 `_paddle_runtime_problem()`；无 AVX 时不计入依赖缺失，输出 `ocr={ok:false,problem}` 并令 `ready=false`；`templates/env.html` 增加「扫描件 OCR」卡片显示真实原因。新增 `test_windows_env_ocr_s689.py` 3 条（既有 S-666 3 条同时通过）。覆盖后 `/env` 显示「依赖库 26 / 26 就绪」「扫描件 OCR 不可用 + 当前 Windows 环境（ARM64）不提供 AVX…」（`s689-env-after.png`）。

- **发行包夹带本机 dsh 运行目录（S-690，发布前拦截）**：核对 2.0.62 载荷时发现 FPK（2.0.61 与候选 2.0.62 均核对）带有开发机 dsh 私有运行目录：规则文件、Wiki 缓存及 3 个入站语音 .amr；DMG 的 rsync 排除清单只覆盖过其中一部分，Windows 的 `git archive` 也带出已跟踪的私有文件。根因：FPK/DMG 的排除模式只针对一个子目录，没有覆盖全部本机 dsh 目录；Windows 构建只检查 `.git` 与 data/venv。修法：FPK/DMG 排除 `.[d]sh*`；根 `.gitattributes` 对本机 dsh 目录设 `export-ignore`；Windows 构建在打包前拒绝此类路径；新增 S-690 回归 2 条。修复前 FPK 含 10 个私有条目（3 个 .amr）、Windows zip 含 6 个隐藏条目；修复后重建三包回读均为 0 个。2.0.62 发布将清理并替换含同样目录的 2.0.61 发行版。

### 工程验证

- 新增 `test_nebula_empty_totals_s688.py` 1 条、`test_windows_env_ocr_s689.py` 3 条、`test_release_packages_no_local_dsh_s690.py` 2 条；完整 `kb-next/scripts/check.sh`（hv `kb-check-2062b`）：**1626 passed + 180 passed**（65.59s + 2.01s；hv 71s / 1.03GB；rc=0，`docs/evidence/audit-20261227/full-check-2062b-raw.log`）。
- **Windows 11 ARM64 + x64 模拟当前用户实测**：干净 VM 用 2.0.60 发布包（94,173,807 B，SHA-256 `f7155ed8…`）首装退出 0；正式更新接口 2.0.60→2.0.61 用时 204s，`/api/about`=2.0.61 / `ba008a674`，四服务健康且无可见 python 控制台窗；关闭窗口四端口全停，重开恢复。真实 WebView2 壳内访问六个页面，上传 384B 中文名 txt 显示 1/1 完成、`/api/fs/all`（带 `X-KB-Shell:1`）读到 pending（VM 未配置模型，未验证搜索/编译）；覆盖 S-688/S-689 候选文件后复跑同流程，0 个 console/pageerror、图谱 0/0、环境页 OCR 原因正确。证据 `docs/evidence/audit-20261227/windows-vm-test-20261227/s688-s689-windows-upgrade-gui.md`。
- **发布与本机/Windows 升级**：Gitee 发行版 1522134 / GitHub 499040912，三包为 FPK 87,574,212 B `b1094880…`、DMG 53,703,837 B `40c5a661…`、Windows zip 101,468,731 B `7fe30295…`；旧 v2.0.61 发行版与 tag 已清理。本机官方自升级 `20261227-091244-fce827` done（2.0.61→2.0.62，09:13:54），`/api/about`=2.0.62 / `c63866104`、health ok、up_to_date；Windows 11 ARM64 VM 2.0.61→2.0.62 官方升级 118s done、安装副本 SHA 与主线一致。生产 quick UI 审计 48 项 FAIL:0（139s / 0.85GB，`ui-audit-20261227/`）；`dist/` 只留 2.0.62 三包，旧包/build/升级备份已清。证据 `release-2.0.62-20261227/README.md`。
- **边界不变**：Windows 11 ARM64 的 x64 模拟层，不等于真正 x86-64 Windows / Windows 10 / 原生 ARM64 / 32 位；真实 x64 PaddleOCR、完整日常 GUI（配模型、编译、知识页、检索、聊天）仍未验收，**A-10 不关闭**；NAS/Hnas 未动；A-01/A-03/A-06/A-07/A-09/A-12/A-13 仍待用户。

## [2.0.61] - 2026-12-27

### 更正

- **Windows 实测环境误标（S-685）**：此前 2.0.54–2.0.60 的所有“Windows 11 x64 实机”记录，实际来自 **Windows 11 ARM64 主机上的 x64 模拟环境**（`Win32_OperatingSystem.OSArchitecture=ARM 64 位`、CPU=Apple Silicon ARMv8、CPUID=ARMv8；Python 3.12.10 AMD64 在模拟层运行）。真正 x86-64 Windows、Windows 10、原生 ARM64/32 位仍未验收。证据：`docs/evidence/audit-20261227/windows-vm-test-20261227/s685-architecture.txt`。

### 修复

- **Windows 真实 PaddleOCR 失败后把 app 服务带崩（S-686）**：该 x64 模拟层 `IsProcessorFeaturePresent(AVX)=False`，PaddlePaddle 3.3.1 的 `libpaddle.pyd` DLL 初始化失败（WinError 1114）→ `NameError: libpaddle`；旧安装器只 `find_spec`，`--check` 全 ✓，但上传无文字层扫描 PDF 后 OCR 返回 0 字、app 8770 进程消失、8766 `/api/about` 502、`kbctl status` 退出 1。修法：新增 `paddle_boot.runtime_problem()`；`ocr_engine.get_ocr()` 在导入 Paddle 前抛可读错误；`windows/setup.py` 新增真实 import 的 `paddle_ocr_problem()`，`inspect_install()/--check` 显示并计入“扫描件 OCR ✗”，`install()` 提前拒绝无 AVX 环境。覆盖后同一扫描 PDF 上传 0.4s 返回、app 不再崩溃、status 0、`/api/about` 200；`setup.py --check` 退出 1 并显示 AVX 原因。新增 7 条回归，Windows 相关 **119 passed**。
- **Windows 四个后台服务各弹一个可见控制台黑窗（S-687）**：`DETACHED_PROCESS` 经 venv 的 `python.exe` launcher 转发给基解释器后仍会新建控制台；覆盖 `CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP` 后子进程 `GetConsoleWindow()` 从 133100 变 0。根与 `kb_core` 的 `detached_process_kwargs()` 同步修正；Windows 覆盖实测 `kbctl start` 四服务健康、所有 `python.exe` `MainWindowHandle=0`；WM_CLOSE 关闭窗口四端口全停，`windows\启动知识中枢.cmd` 重开后四服务与窗口恢复且无黑窗。

### 工程验证

- 新增 `kb-next/tests/product/test_windows_ocr_avx_s686.py` 7 条；`pytest -q tests/product -k windows` = **119 passed**。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-2061`）：**1620 passed + 180 passed**（74.60s + 2.12s；hv 86s / 0.82GB / 98% 单核；rc=0，`docs/evidence/audit-20261227/full-check-2061-raw.log`）。
- **边界不变**：Windows 11 ARM64 + x64 模拟层上的结果，不等于真正 x64 Windows/Windows 10/原生 ARM64/32 位；真实 OCR 在真正 x64 上仍未取得结果，A-10 未关闭；NAS/Hnas 未动，A-01/A-03/A-06/A-07/A-09/A-12/A-13 仍待用户。

## [2.0.60] - 2026-12-27

### 新增

- **Windows 原生桌面窗口壳（S-680，代码层；A-10 未关闭）**：新增 `windows/kbshell.py`，用 `pywebview` + Edge WebView2 打开独立窗口，不再只是一次性打开默认浏览器。它复用 `windows/kbctl.py` 的知识根、端口和四服务契约：窗口前先启动服务，关闭窗口默认停四服务（`--keep-running` 可保留）；同一知识根只开一个壳，重复启动唤起已有窗口。缺 WebView2 或窗口创建失败时回退浏览器并提示，日志写 `<知识根>\日志\shell.log`。`启动知识中枢.cmd` 改用 `pythonw.exe` 运行窗口壳；安装器启动服务后优先开窗口壳、失败回退浏览器；`deploy/requirements-windows.txt` 增加 `pywebview==6.2.1`，Windows 源码包及第三方许可说明同步；`--check` 可只检查 WebView2/pywebview。

### 修复

- **Windows 8765 被其它程序占用时安装/启动失败（S-681，Windows 11 当前用户实机发现）**：11 上 `BaiduPinyin.exe` 占着 `0.0.0.0:8765`，`setup.py` 装完依赖与模型后在网关启动处返回 1，`gateway.log` 是 `WinError 10013`。修法：`windows/kbctl.py` 新增 `choose_free_ports()` / `prepare_ports()` / `load_ports()`：`start/restart` 在没有显式 `KB_*/RAG_*` 端口时从默认端口起找空闲端口（如 HTTP 8766、legacy 8770、API 8767、agent 8771），把选择写入 `%APPDATA%\知识中枢\服务端口.json`；仍有本应用服务运行时沿用旧端口，`status/stop/logs`、shell、setup、uninstall 统一读回同一份，显式端口设置仍优先。实机 overlay 后四服务健康 `status=0`、shell 显示 8766 的界面；`--keep-running` 与关闭停服务均已验证。
- **Windows `.cmd` 用 LF-only 换行导致当前用户双击启动失败（S-682，Windows 11 实机发现）**：同一条启动命令在 `启动知识中枢.cmd` 为 LF 时没有窗口（PowerShell 调用时出现 `'et'`/`'st'` 命令错误）；同一路径改成 CRLF 后 `Start-Process` 可打开真实 WebView2 窗口。修法：6 个 `windows/*.cmd` 全部 CRLF，新增 `.gitattributes` 的 `*.cmd text eol=crlf`（`git archive` 按 CRLF 产出）与 CRLF 回归。
- **Windows 中文程序目录卸载后清理脚本删不掉（S-683，Windows 11 当前用户实机发现）**：默认安装到 `C:\kb60\知识中枢-2.0.60` 后 `uninstall.py --yes --remove-program` 退出 0，25 秒后程序目录仍在。根因：退出后清理由 `DETACHED_PROCESS` 的 cmd 执行，脚本以 UTF-8 写中文目标路径；实测即使加 `chcp 65001` 仍读不回该路径（独立缓冲的清理进程不能依赖控制台代码页）。修法：清理脚本只含 ASCII，目标路径由 `CreateProcessW` 的 Unicode 环境变量 `KBK_UNINSTALL_TARGET_<n>` 传入；`cleanup_batch_text`/`schedule_cleanup` 与回归同步。实机 overlay 后同一卸载命令 21 秒内删除程序目录（父目录只留我们另放的测试 zip）。
- **Windows 安装器明明装好却误判缺 WebView2、只开浏览器（S-684，Windows 11 当前用户首装发现）**：`setup.py` 是系统 Python 3.12 在执行，却直接 `from windows import kbshell` 调 `webview2_problem()`；系统 Python 没装 pywebview，于是报 `No module named 'webview'` 并跳过 window 壳（此时旧站 venv 已装好 pywebview）。修法：新增 `setup.check_shell_problem()`，用旧站 venv 的 python 子进程执行 `windows/kbshell.py --check`，不再在系统 Python 里 import 壳；新增 3 条回归。实机覆盖修复版 setup.py 重跑：setup 退出 0，`pythonw` 窗口出现（PID 9872，hwnd 68590），最终安装首屏截图见 `final-install-shell-focused.png`。

### 工程验证

- Windows 相关 `test_windows_*.py`：**109 passed**（8.20s）；覆盖 S-680 窗口壳 9 条、S-681 动态端口 6 条、S-682 CRLF 1 条、S-683 清理脚本 1 条、S-684 安装器壳探测 3 条及既有 Windows 回归。
- 完整 `kb-next/scripts/check.sh`：S-680 代码树（hv `kb-check-shell-s680`）**1602 passed + 180 passed**；2.0.60 版本树（`kb-check-2060`）1602+180；S-681/S-682 后（hv `kb-check-2060b`）**1609 passed + 180 passed**；S-683 后（hv `kb-check-2060c`）1610+180；S-684 后（hv `kb-check-2060d`）**1613 passed + 180 passed**（117.42s + 2.83s；hv 126s / 0.82GB；rc=0，`full-check-2060d-raw.log`）。
- **Windows 11 10.0.22000 ARM64（x64 模拟）当前用户会话实测（`kevinfang4787\kevin`，console session 1）**：`kbshell --check` 返回 `KB_SHELL_CHECK_OK`；窗口标题「知识中枢」、WebView2 进程存在、界面显示在自定义端口 8766；第二次启动 PID 10132 退出 0、原窗口保留；关闭窗口后四服务全停（`status` 退出 1，仅剩输入法的 8765）；`--keep-running` 关闭后四服务保持（`status` 退出 0）再手工停止；CRLF 的 `.cmd` 通过 `Start-Process` 实际打开窗口。证据在 `docs/evidence/audit-20261227/windows-vm-test-20261227/`。
- **卸载清理实机（S-683）**：覆盖带 S-683 的 uninstall.py 后，`uninstall.py --yes --remove-program` 退出 0、21 秒内删掉 `C:\kb60\知识中枢-2.0.60`；测试知识根 `C:\kb-root60` 与指针由测试脚本清理（S-679 的“不删知识根/指针”契约保留）。
- `uv pip compile --python-platform windows --python-version 3.12` 解析通过：`pywebview==6.2.1`、`pythonnet==3.2.1`、`clr-loader==0.3.1`、`cffi==2.1.1` 等均能解析。
- 2.0.59 真实生产 `--quick` UI 审计 8 页 × 6 档 **48 项全部 ok，FAIL: 0**（`docs/evidence/ui-audit-20261226/ui-audit-quick-2.0.59.log`）。

## [2.0.59] - 2026-12-27

### 修复

- **Windows 卸载器退出后清理批处理卡住（S-679，Windows 11 实机复现）**：2.0.58 的 `windows\卸载知识中枢.cmd --yes` 输出「已安排退出后删除 runtime」后，8 秒/90 秒后 `runtime\` 与 `--remove-program` 的程序目录仍在：退出后清理的 .cmd 用 `tasklist /FI "PID eq <pid>" | find <pid>` 轮询父进程，父进程退出后循环仍不结束（手动 `rmdir` 即时成功）。修法：`cleanup_batch_text()` 去掉 tasklist/标签/变量循环，固定 `ping` 等约 3 秒后对每个目标线性最多 4 次 `if exist ... rmdir /s /q`；保留先删深目录再删程序目录与自删。`test_windows_uninstall_s670.py` 同步改为无 tasklist/find、固定等待、4 次 rmdir 的契约。复测：实机 `--remove-program` 15 秒内删除 `C:\kbinst\kbapp`，`C:\kb-root` 与指针保留。

### 工程验证

- Windows 相关 `test_windows_*.py`：**89 passed**（8.00s，`docs/evidence/audit-20261227/windows-vm-test-20261227/windows-regressions-2.0.59.txt`）。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-after-s679`）：**1593 passed + 180 passed**（65.88s + 1.98s；rc=0，`docs/evidence/audit-20261227/full-check-s679-raw.log`）。
- 2.0.58 正式包在 Windows 11 的官方升级 **2.0.54→2.0.58 成功**（`windows-vm-test-20261227/update-wait-2.0.58.txt`，operation state=done，version=2.0.58）；S-679 修复后的 `--remove-program` 实机删除程序目录并保留知识根（`uninstall-remove-program-fixed.txt`）。
- Windows 11 实机仍为 SYSTEM、非交互桌面；A-10 未关闭（无原生桌面壳，Windows 10/ARM64/32 位、OCR 等未验收）。

## [2.0.58] - 2026-12-27

### 修复

- **Windows 升级重启被误套 mac 的 RAG_API_PORT 导致与 agent 端口冲突（S-678，Windows 11 实机复现）**：2.0.54→2.0.57 的官方 apply 通过下载、解压、pycheck、替换文件后，restarting 仍失败：`windows/kbctl.py` 报「四个本地端口不能相同：api=8771、agent=8771」；回滚同样失败。根因是 Windows 全仓 zip 含 `mac/kbctl` 与 `mac/env.mac.sh`，旧 `self_update._restart_env()` 的 `_is_mac_base()` 误判 macOS，把 `RAG_API_PORT` 设为 `verify_url` 端口 8770+1=8771，覆盖已有 8766 并与 agent 8771 冲突；旧 worker 无法被新包替换。修法：`_restart_env()` 在 `os.name=='nt'` 时返回 None；`windows/kbctl.py` 对被旧 worker 传入的 `RAG_API_PORT==agent` 冲突值回退默认 API 端口 8766（其它冲突仍报错）；新增 2 条回归。

### 工程验证

- Windows 相关 `test_windows_*.py`：**89 passed**（6.03s，`docs/evidence/audit-20261227/windows-vm-test-20261227/windows-regressions-2.0.58.txt`）。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-after-s678`）：**1593 passed + 180 passed**（61.69s + 1.70s；rc=0，`docs/evidence/audit-20261227/full-check-s678-raw.log`）。
- Windows 11 2.0.54→2.0.58 官方升级/卸载实机结果见 `docs/evidence/release-2.0.58-20261227/README.md`。
- Windows 11 实机仍为 SYSTEM、非交互桌面；A-10 未关闭（无原生桌面壳，Windows 10/ARM64/32 位、OCR 等未验收）。

## [2.0.57] - 2026-12-27

### 修复

- **旧版 Windows 升级 worker 无法解码新版 kbctl 的 UTF-8 中文输出（S-677）**：S-676 修的是 2.0.56 的 worker；但 2.0.54/2.0.55 用户点击官方升级时仍运行旧 worker（`subprocess.run(text=True)` 未指定 encoding，按 GBK 解码），新包替换后的 `windows/kbctl.py` 强制 UTF-8 输出会使其 `UnicodeDecodeError`。修法：`windows/console.py` 新增 `use_compatible_stdio()`（保留当前编码、仅 errors='replace'），`kbctl.py` 的 main 改用它；setup/autostart/uninstall 仍用 `use_utf8_stdio`。旧 worker 得到 GBK 可解输出，新 worker 由 `_base_env()` 的 `PYTHONUTF8=1` 得到 UTF-8；新增 1 条 GBK 兼容回归。

### 工程验证

- Windows 相关 `test_windows_*.py`：**87 passed**（5.84s，`docs/evidence/audit-20261227/windows-vm-test-20261227/windows-regressions-2.0.57.txt`）。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-after-s677`）：**1591 passed + 180 passed**（62.20s + 1.64s；rc=0，`docs/evidence/audit-20261227/full-check-s677-raw.log`）。
- Windows 11 2.0.54→2.0.57 官方升级/卸载结果见 `docs/evidence/release-2.0.57-20261227/README.md`。
- Windows 11 实机仍为 SYSTEM、非交互桌面；A-10 未关闭（无原生桌面壳，Windows 10/ARM64/32 位、OCR 等未验收）。

## [2.0.56] - 2026-12-27

### 修复

- **Windows 官方自动升级在重启服务时因 GBK 解码失败（S-676，Windows 11 实机复现）**：2.0.54→2.0.55 的官方 `apply` 下载、解压、pycheck、替换程序文件都成功，到 restarting 阶段失败并回滚：`deploy/self_update._run()` 以 `subprocess.run(capture_output=True, text=True)` 读取 `windows/kbctl.py restart` 的 UTF-8 中文输出，但中文 Windows 没指定 `encoding` 时按 GBK 解码 → `UnicodeDecodeError: 'gbk' codec can't decode byte 0xac`；回滚重启也因同一原因失败。修法：`self_update._base_env()` 设 `PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8`；`deploy/self_update.py` 与 `update_engine.py` 的 8 处 `text=True` subprocess 调用都加 `encoding='utf-8', errors='replace'`；新增 `test_windows_update_encoding_s676.py` 3 条。

### 工程验证

- Windows 相关测试与全量门禁结果待本轮执行；Windows 11 2.0.54→2.0.55 官方升级失败记录在 `docs/evidence/audit-20261227/windows-vm-test-20261227/update-*.json*`。
- 正式 2.0.56 包的 Windows 11 官方升级与卸载结果见 `docs/evidence/release-2.0.56-20261227/README.md`。
- Windows 11 实机仍为 SYSTEM、非交互桌面；A-10 未关闭（无原生桌面壳，Windows 10/ARM64/32 位、OCR 等未验收）。

## [2.0.55] - 2026-12-27

### 修复

- **Windows 卸载器停止服务时输出乱码（S-675，Windows 11 实机发现）**：`uninstall.py --yes --keep-runtime` 功能成功，但子进程 `python -c` 只导入 `windows.kbctl` 并直接调 `stop()`，绕过了 `main()` 里的 `use_utf8_stdio()`；停止日志用 GBK 写出、父进程按 UTF-8 解码，出现「ֹͣ gateway」等乱码。现在 `_stop_services_code()` 在子进程开头导入并调用 `use_utf8_stdio()`；`test_windows_uninstall_s670.py` 增 1 条契约测试（10 条）。

### 工程验证

- Windows 相关测试 `test_windows_*.py`：**83 passed**（4.96s，`docs/evidence/audit-20261227/windows-vm-test-20261227/windows-regressions-2.0.55.txt`）。
- 完整 `kb-next/scripts/check.sh`（hv `kb-check-after-s675`）：**1587 passed + 180 passed**（60.23s + 2.35s；rc=0，`docs/evidence/audit-20261227/full-check-s675-raw.log`）。
- Windows 11 实机：2.0.54 → 2.0.55 正式包自动升级、卸载（含 `runtime\` 删除与知识根保留）结果见 `docs/evidence/release-2.0.55-20261227/README.md`。
- Windows 11 实机仍为 SYSTEM、非交互桌面；A-10 未关闭（无原生桌面壳，Windows 10/ARM64/32 位、OCR 等未验收）。

## [2.0.54] - 2026-12-27

### 新增

- **Windows 当前用户登录启动（S-669，代码层；A-10 未关闭）**：新增 `windows/autostart.py` 与 `windows/开机启动.cmd`，只读写当前用户 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 的「知识中枢」值，用 `pythonw.exe` 直接调 `windows/kbctl.py start`；安装器新增 `--autostart` / `--no-autostart`，默认不改已有启动项。关闭时只删本程序的值。
- **Windows 卸载器与安全删除边界（S-670，代码层；A-10 未关闭）**：新增 `windows/uninstall.py` 与 `windows/卸载知识中枢.cmd`。默认停四服务、移除登录启动项、删 `runtime\`；`--keep-runtime` 保留运行环境；`--remove-program` 需显式，先核对知识中枢程序标记，并拒绝知识根位于程序目录内或存在旧 `data/ sources/` 数据的目录。异步清理用临时 `.cmd` 等本进程退出后重试 rmdir；知识根、应用级指针和用户其它文件始终保留。

### 修复

- **Windows 重定向输出因 GBK 崩溃（S-671，Windows 11 实机复现）**：中文 Windows 的 stdout 被管道/重定向时，`setup.py --check` 打印 ✓ 等字符会 `UnicodeEncodeError: 'gbk' codec can't encode character '\u2713'`。新增 `windows/console.py::use_utf8_stdio()`，在 setup/kbctl/autostart/uninstall 的 main 输出前把 stdout/stderr 重新配置为 UTF-8（errors=replace）；六个 Windows `.cmd` 设置 `PYTHONUTF8=1`；Windows 源码包必需清单加 `console.py`。

- **Windows 11 实机：开机启动脚本直接运行找不到安装根（S-674）**：`autostart.py` 的 sys.path 只在 `_setup_module()` 里加入安装根，`main()` 更早导入 `windows.console`（S-671）时脚本目录在 `sys.path[0]` 导致 `ModuleNotFoundError: No module named 'windows'`，双击 `开机启动.cmd` 同样失败。现在导入本地模块前先插入 `BASE`；新增 1 条子进程回归，实机 `--status/--on/--off` 已通过。
- **Windows 11 实机首装暴露的两处安装自检问题（S-672 / S-673）**：装好 ONNX Runtime 后重跑安装器，`make_encoder` 成功返回但 `if v` 对多元素 numpy 数组报 `ValueError`（S-672）；而全新 Windows 缺 Microsoft Visual C++ 2015–2022 x64 运行库时，`import onnxruntime` 的 DLL 加载失败被 `find_spec` 掩盖，只报「向量模型自检失败」（S-673）。修法：自检脚本改用 `len(v)`；新增 `onnxruntime_problem()` 实际导入，失败时给出微软 `vc_redist.x64.exe` 链接与「重跑复用 venv/模型」说明；安装流程在下载模型前检查，`--check` 同样显示并使 `ok=false`。

### 工程验证

- 定点回归：S-669 4 条 + S-670 9 条 + S-671 3 条，与既有 Windows 安装/控制相邻测试合计 **27 passed**（S-671 并入后 30 passed）；S-672 2 条 + S-673 4 条 + S-674 1 条；最终 `kb-next/tests/product/test_windows_*.py` **82 passed**（4.96s，`docs/evidence/audit-20261227/windows-vm-test-20261227/windows-regressions.txt`）；ruff、`py_compile` 通过。
- S-669/S-670 后完整 `kb-next/scripts/check.sh`（hv `kb-check-after-s669-s670`，03:55:02 起）：**1576 passed + 180 passed**（63.16s + 1.99s；hv 71s / 0.82GB / 98% 单核，rc=0），原始日志 `docs/evidence/audit-20261227/full-check-s669-s670-raw.log`；S-671 后完整门禁（hv `kb-check-after-s669-s670-s671`，04:10:53 起）：**1579 passed + 180 passed**（75.97s + 2.21s；hv 83s / 0.82GB / 98%，rc=0），原始日志 `docs/evidence/audit-20261227/full-check-s671-raw.log`。
- S-672/S-673/S-674 后完整门禁（hv `kb-check-after-s672-s674`，04:18:59 起）：**1586 passed + 180 passed**（59.59s + 1.68s；hv 64s / 0.79GB / 99%，rc=0），原始日志 `docs/evidence/audit-20261227/full-check-s672-s674-raw.log`。
- Windows 11 ARM64（x64 模拟层） 实机（Parallels，中文 Windows 11 10.0.22000）：旧 2.0.53 包在新系统缺 VC++ 运行库时先复现 S-673，安装微软 `vc_redist.x64.exe` 后复现 S-672（编码成功但 `if v` 报数组真值错误）；修后 `setup.py --check` 全项 ✓、`KB_ENCODER_OK 2 512`、`KB_AGENT_IMPORT_OK`。合入 S-671–S-674 的 2.0.54 源码在实机四服务全部健康（api/app/agent/gateway）、`kbctl status` rc=0、`/api/about` 200 / 2.0.54、根页面 HTTP 200；`autostart.py --status/--on/--off` 对真实 HKCU Run 读写通过。详见 `docs/evidence/audit-20261227/windows-vm-test-20261227/`。
- **A-10 仍未关闭**：仍无 Windows 桌面壳，也未完成整套 Windows 10/11 用户日常验收；NAS/Hnas 未动；A-01/A-03/A-06/A-07/A-09/A-12/A-13 留给用户。

## [2.0.53] - 2026-12-27

### 修复

- **Windows 安装自检同时校验 Python 3.12 与 64 位（S-667，代码层；A-10 未关闭）**：`windows/setup.py` 新增 `python_problem()`；实际安装与 `setup.py --check` 使用同一判断。32 位 Python 3.12 旧版也能通过版本字符串检查并显示 ✓，但 `requirements-windows.txt` 只有 win_amd64 轮子，要到 pip 安装才失败；现在入口直接说明需要 64 位，`inspect_install()` 的 `ok` 不再为错版本返回 true。新增 3 条回归。
- **Windows `kbctl status` 在服务异常时返回非零（S-668，代码层；A-10 未关闭）**：`windows/kbctl.py status` 以前只要知识根无错就返回 0，四服务全停/不健康时「查看状态.cmd」因只在非零时 `pause` 而一闪而过。现在任一服务不健康或未运行返回 1，窗口会停住展示「未运行 / 进程在但不健康」。

### 工程验证

- 定点回归：新增 `test_windows_setup_python_s667.py` 3 条 + `test_windows_kbctl_s661.py` 生命周期补 1 条断言；新组合 12 passed。旧源码 worktree 上 S-667 3 failed、S-668 lifecycle 1 failed，修复后全过。
- 完整 `kb-next/scripts/check.sh`（hv，03:25:08 起）：**1563 passed + 180 passed**（72.96s + 2.74s；hv 80s / 0.79GB / 97% 单核，rc=0），证据 `docs/evidence/audit-20261227/full-check-s667-s668-raw.log`。
- 仅 Windows 安装器自检与状态退出码的代码层修复；没有在 Windows 实机运行，未改桌面壳/卸载器/开机启动，**A-10 仍未关闭**。

## [2.0.52] - 2026-12-27

### 修复

- **Windows 自升级重启不再误杀更新 worker（S-664，代码层；A-10 未关闭）**：`windows/kbctl.py` 的 `_stop_one` 会 terminate app 的全部子孙，Windows 上 `DETACHED_PROCESS` 不改变父子关系 → 自升级调用链 `app → self_update worker → kbctl` 的 worker 与 kbctl 自己被一起杀掉，升级停在重启中。新增 `_caller_guard()` 保护 kbctl 自身与全部祖先 pid，只停止 guard 之外的子孙；等待退出改为 0.05–0.2s 短轮询 `is_running()/status()`，已退出或僵尸立即跳出。新增真实进程树回归 `test_windows_kbctl_worker_tree_s664.py`（旧代码失败、修后 passed）。
- **Windows 首装不再跳过新智能体依赖（S-665，代码层；A-10 未关闭）**：首次安装只用 `find_spec('langbot')` 判断智能体依赖，而 `_agent_env()` 把 `kb-next/src` 加入 PYTHONPATH，本地源码总能被找到 → 误判已装、跳过 `deploy/requirements-agent.txt`。`windows/setup.py` 新增 `AGENT_BASE_MODULES`（quart/hypercorn/litellm/aiocqhttp/pydantic/sqlalchemy 等 12 个第三方包）与 `agent_deps_missing()`，安装决策、安装后自检、`--check` 共用；新增 `test_windows_setup_agent_probe_s665.py` 2 条真实全新 venv 回归（旧代码 2 failed）。
- **Windows 环境页不再声称没有 Windows 版（S-666，代码层；A-10 未关闭）**：2.0.51 已有 Windows 首次安装器，但 `/env` 在 Windows 仍返回 `mode=unsupported`、页面写「知识中枢没有 Windows 版」，Windows venv 探针也没有 PaddleOCR。现 Windows 返回只读 `managed`，`start` 指向 `windows\安装知识中枢.cmd`，页面文案按 Windows 首次安装器说明；venv 用 `Scripts/python.exe` 或 `sys.prefix`，并额外检查 paddle/paddleocr。新增 `test_windows_env_page_s666.py` 3 passed。

### 工程验证

- 本轮定点回归 26 passed（1.88s，含既有 Windows 安装/控制器回归）；完整 `kb-next/scripts/check.sh` **1560 + 180 passed**（66.03s + 2.08s，hv 71s / 0.87GB / 100% 单核，rc=0），证据 `docs/evidence/audit-20261227/full-check-s664-s666.log`、`s664-s666-windows.md`。
- **仍未实机**：没有 Windows 实机，安装、`kbctl restart` 升级重启、pip 安装、PaddleOCR 首次模型下载与识别、环境页真实渲染均未验收；无 Windows 桌面壳/卸载器/开机启动；ARM64/32 位不支持，A-10 不关闭。NAS/Hnas 未动；A-01/A-03/A-06/A-07/A-09/A-12/A-13 留给用户。

## [2.0.51] - 2026-12-27

### 新增

- **Windows 首次安装器与启动入口（S-662，代码层/安装器；A-10 未关闭）**：新增 `windows/setup.py`、`windows/安装知识中枢.cmd`、`windows/启动知识中枢.cmd`、`windows/停止知识中枢.cmd`、`windows/查看状态.cmd` 与 `deploy/requirements-windows.txt`。首次安装先选知识根（写 `%APPDATA%\知识中枢\知识存储位置.txt`），建 `runtime/venv` 与 `runtime/agent-venv`，装旧站（ONNX 编码器 + PaddleOCR）与新智能体依赖，下载并 SHA-256 校验 ONNX / tokenizer，实际跑编码与 `import langbot` 自检，再调 `windows/kbctl.py start` 打开 8765；不依赖 bash/git/管理员，重复运行跳过已完成步骤。
- 新增 `kb-next/tests/product/test_windows_setup_s662.py` 11 条回归：路径与知识根指针、拒绝静默换根、只读预检、错误哈希、依赖清单与模型 SHA 契约、`.cmd` 不调用 bash、自动升级的 Windows 清单/`Scripts/python.exe` 与 Windows 源码包识别。

### 修复

- **Windows 自动升级选错依赖清单/解释器（S-663，代码层；A-10 未关闭）**：`deploy/self_update.py` 在 `os.name == 'nt'` 时比较/安装 `deploy/requirements-windows.txt`（旧版没有该清单时按依赖变更处理，回滚旧版没有时退回 `requirements-server.txt`），`_agent_python()` 按平台查找 `Scripts/python.exe`；`update_engine` 与 self_update 用 `windows/kbctl.py + windows/setup.py` 识别无 `.git` 的 Windows 源码安装包为 archive 更新目标。

### 工程验证

- `test_windows_setup_s662.py` **11 passed**（0.06s）；`uv pip compile --python-platform windows --python-version 3.12` 对旧站 **110** 包 / 新智能体 **182** 包均 rc=0；安装器的下载函数真实下载并校验 tokenizer 439,125 B / ONNX 94,851,877 B，SHA 与 `mac/install.sh` 一致。
- 根 `tests/test_self_update.py` **5 passed**（18.3s）、`tests/test_archive_update.py` **24 passed**、`tests/test_update_engine.py` **11 passed**；完整 `kb-next/scripts/check.sh` **1554 + 180 passed**（63.03s + 2.01s；hv 68s / 0.81GB / 99%），证据 `docs/evidence/audit-20261227/full-check-s662.log`。
- 追加用 `windows/kbctl.py` 在临时根/端口上拉起四个**真实**服务（api/app/agent/gateway）实测 6.7s 全健康，`/api/about` 200/2.0.50、`status` rc=0、`stop` 后四探针全 False（`docs/evidence/audit-20261227/s661-real-services-hv.log`）。
- **仍未实机**：没有 Windows 实机、桌面壳、卸载器、开机启动；Windows 上的安装/升级重启/文件权限/Paddle OCR、ARM64/32 位均未验收。A-10 不关闭，NAS/Hnas 未动；A-01/A-03/A-06/A-07/A-09/A-12/A-13 留给用户。

## [2.0.50] - 2026-12-27

### 新增

- **Windows 本地服务控制器与自动升级重启入口（S-661，代码层）**：新增 `windows/kbctl.py`，用当前 Python 启动/停止/重启/查看旧站、检索 API、新产品与混合网关四个本地服务，提供 `start`、`stop`、`restart`、`status`、`logs`。读现有知识根指针（不新建缺失知识根、不回落写程序目录），清掉本机代理，输出到 `<知识根>/日志` 或 `logs/`，用端口 `/health` 判就绪，pid 文件与命令行双重核对后才允许停止。
- **自动升级在 Windows 上不再找 bash**：`deploy/self_update.py::_restart_cmd()` 在 `os.name == 'nt'` 时优先返回 `[sys.executable, windows/kbctl.py, restart]`，即使源码树同时带有 `mac/kbctl` 也不会误判成 macOS 去调 bash；没有 Windows 控制器时给出明确错误。
- 新增 `kb-next/tests/product/test_windows_kbctl_s661.py` 9 条回归：知识根/运行时 Python 映射、四服务契约、无效知识根拒绝且不建空目录、端口校验、指针优先级、脱离控制台且无 shell、在 macOS 上用四个假本地服务实跑启动→健康→停止，以及自动升级 Windows 重启入口在带 mac 文件的源码树上仍选择 Windows 控制器。

### 工程验证

- `test_windows_kbctl_s661.py` **9 passed**（含四个假本地服务真实子进程 start → healthy → status → stop）；`tests.test_self_update` **5 passed**（18.0s）；新代码 ruff 与 py_compile 通过。
- 完整 `kb-next/scripts/check.sh`：**1543 passed + 180 passed**（61.37s + 2.56s；hv 68s，峰值 0.85GB，rc=0），证据 `docs/evidence/audit-20261227/full-check-s661.log`。
- 仍为代码层与模拟验证：本版**没有** Windows 安装包、桌面壳、安装器、实机验收，也没有改变 A-10 的边界；NAS/Hnas 未动。

## [2.0.49] - 2026-12-27

### 修复

- **Windows Box 原生文件工具路径误判（S-657）**：Box 里的 read/glob/grep 脚本原用 `path.startswith(allowed_root + '/')` 做前缀判断，Windows 反斜杠路径会连合法工作区文件一起拒绝。改用 Box 环境 `os.path.abspath` + `normcase` + `os.sep` 的 `_kb_path_allowed`，同时保持 POSIX 语义与 `..` 越界拒绝。
- **Windows 后台任务与升级进程启动失败（S-658，代码层）**：app 的任务/刷新、目录同步与更新器向 Popen 传 `start_new_session=True`，Windows 上没有 setsid，会直接抛 ValueError。新增 `rag_utils.detached_process_kwargs()`：POSIX 仍用 `start_new_session`，Windows 改用 `DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP`；8 处调用统一使用，kb-next 的 `rag_utils` 由抽取脚本同步。
- **无 /proc 或 os.statvfs 的平台稳定性采样崩溃（S-659）**：`stability._pid_of` 直接读 `/proc`，Windows/macOS 采样会失败；Windows 也没有 `os.statvfs`。没有 `/proc` 时返回 None，由 pid 文件加跨平台 `pid_alive` 兜底；磁盘空闲改用 `shutil.disk_usage`。
- **完整 check.sh 门禁被既有测试 lint 拦住（S-660，测试）**：S-653 回归测试的局部 import 缺少排序空行，ruff I001 使 check.sh 在测试前退出。只调整该测试的 import 分组，断言不变。

### 工程验证

- S-657 新增 3 条、S-658 新增 4 条、S-659 新增 2 条回归全部通过；S-658 的 Windows 分支用模拟 `_IS_WINDOWS` 与假 Popen 验证无 `start_new_session`、有 `creationflags`。
- 完整 `kb-next/scripts/check.sh`：**1534+180 passed**（61.9s + 2.1s，峰值 0.66GB），ruff/compileall/测试全部通过，证据 `docs/evidence/audit-20261227/full-check-s657-s659.log`。
- 仍为代码层与模拟验证，**没有 Windows 安装包/桌面壳/真机**；A-10 不关闭，NAS/Hnas 未动。

## [2.0.48] - 2026-12-27

### 修复

- **Windows 无上传信号时夜间自动编译（S-656，中，代码层）**：2.0.47 只解决了上传信号触发；如果已有文档积压、夜里没有新上传，Windows 没有 `night_run.sh`/cron 调度器，仍不会自动编译。现 app 的编译信号线程每轮在 Windows 调用 `windows_compile_tick()`：已有 `.compile_kick` 时照常消费；没有信号、`enable_night` 打开、当前在设置窗口内，且 `night_state.json` 显示有积压或尚无状态时，自动写 `night-schedule` 信号并用 `sys.executable` 跑 Python worker 处理；白天、关闭开关或 `backlog=0` 不自动起。**代码层模拟验证，Windows 安装包/桌面壳/实机仍待验收，A-10 未关闭。**

### 工程验证

- 新增 `test_windows_night_schedule_s656.py` 4 条：无信号夜间自动写调度并运行 Python worker、批次沿用 `doc_batch`；`backlog=0`/白天不自动启动；关闭开关不自动启动；已有上传信号优先消费。旧代码临时 worktree 4 failed → 修后 4 passed。
- 连同 S-646/S-647/S-649–S-654 相邻 Windows 回归共 21 passed；全量门禁 **1525+180 passed**（66.3s+2.1s / 0.81GB，`docs/evidence/audit-20261227/full-check-s656.log`）。
- 未做 Windows 实机；无上传时依赖 `night_state.json` 判断积压，Windows 安装包/壳与真机仍需验收。


## [2.0.47] - 2026-12-27

### 修复

- **Windows 上传后的自动编译不依赖 /bin/bash（S-653，中，代码层）**：`upload_handler.kick_compile()` 在 Windows 只写 `.compile_kick` 信号并返回，不再尝试执行 `night_run.sh`；`app.py` 的编译信号线程在 Windows 自动启用，看到信号后用 `sys.executable` 直接运行 `night_worker.py`（不使用 shell）。夜间窗口、`enable_night` 开关与批次大小沿用设置：开关打开时只在窗口内编译，关闭时只补上传触发的轻量批；每批完成后状态未前进（例如另一个 worker 持有锁）则保留信号、下一轮再试。**仍是代码层与模拟验证：Windows 安装包/桌面壳、无上传时的夜间调度、self_update 的 Windows 重启入口未验收，A-10 未关闭。**

### 工程验证

- 新增 `test_windows_compile_kick_s653.py` 5 条：Windows 上传只写信号、不调用 `/bin/bash`；模拟 Windows 时命令为 `sys.executable + night_worker.py + 批大小 + 分钟`；夜间/关闭开关/窗口外分别进入 night/kick/wait 分支；窗口外保留信号，完成且 backlog=0 才清信号；app 在 Windows 自动启动该线程并保留 POSIX 的 bash 路径。旧代码临时 worktree 5 failed → 修后 5 passed。
- 全量门禁 **1521+180 passed**（64s / 0.81GB，`docs/evidence/audit-20261227/full-check-s653.log`）；`py_compile`、`git diff --check` 通过。
- 未做 Windows 实机；真实 Windows 线程、路径、安装包与更新重启仍需 Windows 机器验收。


## [2.0.46] - 2026-12-27

### 修复

- **Windows 文本默认编码（S-646，低）**：逐文件复核生产源码 31 个文件、66 处文本 `open()` 未指定编码；Windows 非中文代码页下，稳定性 JSONL、编译/批处理进度、界面审计与分类 JSON、模型配置读取等可能在写入或读回中文时抛 `UnicodeEncodeError`/`UnicodeDecodeError`。全部补 `encoding='utf-8'`；锁/pid 仍可照常加锁。`kb-next` 的 `bm25_build.py` 按抽取脚本重抽，`dirsync.py`、SDK `pkgmgr.py`、LangBot `alembic_runner.py` 同步。
- **Windows 跨盘符路径兜底（S-647，低，代码层部分修复）**：程序在 C:、知识根在 D: 时 `os.path.relpath` 会抛 `ValueError`。为 `conv_sync.status().state_file`、`model_manager` 的 `apiKeyRef`/`configFile`、`night_worker.prune_failed_set()` 的 compiled 比对、`bulk_ingest.rel_of()`、`fast_compile.apply_one()` 的图谱 source path、`wb_files_sync` 的 INDEX 展示补绝对路径回退（6 个文件/7 处）；已有目录边界拒绝不放宽。**Windows 安装包/桌面壳、S-653 的 bash 编译触发、Windows updater 重启入口仍未做，A-10 未关闭，不宣称 Windows 实机可用。**

### 工程验证

- 新增 `test_windows_utf8_s646.py` 2 条：静态门禁扫描生产源码文本 `open()` 必须显式 encoding；ASCII 默认编码下读回中文 `stability` 样本。先红 2 failed（66 处 + `UnicodeDecodeError`）→ 修后 2 passed。
- 新增 `test_windows_paths_s647.py` 4 条：模拟跨盘符 `relpath` 抛 `ValueError`，旧代码 4 failed → 修后 4 passed。
- 全量门禁 **1516+180 passed**（`full-check-s647.log`，71s / 0.82GB）；证据 `docs/evidence/audit-20261227/s646-utf8.md`、`s647-windows-paths.md`。
- 这是代码层 + 默认编码模拟验证，不等于 Windows 实机验收；A-10 仍待 Windows 机器、安装包与真机回归。

## [2.0.45] - 2026-12-27

### 修复

- **知识编译进度进行中的 total 不再越算越大（S-655，中）**：2.0.44 升级后 night_worker 自动编译时，`state['backlog']` 只在批开始时算一次，`compiled` 每完成一篇就增加，`ingest_progress._compile_state` 的 `total = compiled + backlog + dead` 随之从 238 涨到 252、255…，UI 显示成 `8/238 → 25/255`（实际总量不变）。现在 `night_worker` 每成功编译一篇（含重复并入同一节点）即时把 backlog 减 1；失败到 MAX_ATTEMPTS 也即时扣减；批开始时仍按候选重算，批结束后的数值一致。只改 `night_worker.py`，不改用户设置/自动编译行为。

### 工程验证

- 修改点：`night_worker.py` 成功分支 `state['backlog'] = max(0, int(...) - 1)`；失败到 `MAX_ATTEMPTS` 同样扣减；`py_compile night_worker.py` OK。
- 生产读回（2.0.45 升级后）：自动编译运行时 `compiled + backlog` 保持稳定（见 `docs/evidence/release-2.0.45-20261227/`），不再随每篇成功而增大 total。
- 当前版本后续文档同步到 2.0.45。

## [2.0.44] - 2026-12-27

### 修复

- **Mac 上传后的自动知识编译链恢复（S-648，高）**：生产 `系统数据/.compile_kick` 从 12-26 18:20 滞留到 12-27 00:20 无人消费；`night_run.sh` 依赖 macOS 没有的 `flock` 命令、`stat -c` 和安装版不存在的 `data/`、`./venv`，`mac/kbctl` 也不拉起它。现在 `night_run.sh` 平台化：解释器用 `KB_PY`/`runtime/venv` 回退、数据与日志取环境变量或 config、`mkdir` 锁目录 + pid 检查、Python 取 mtime、`/sys` 读温度条件化；`app.py` 新增 `_compile_kick_loop`（仅 `mac/env.mac.sh` 的 `KB_COMPILE_KICK_WATCH=1` 启用，随 app 退出），消费上传写入的 `.compile_kick` 并启动 `night_run.sh`；NAS 仍走 cron，不重复。发布后首次启动会按用户已设的 `enable_night` 调度开始编译积压。
- **知识编译进度不再假 100%（S-641，高）**：`fast_compile` 只写 `compiled` 不写 `backlog`，旧 `ingest_progress._compile_state` 把缺省 backlog 当 0，生产 `7/7（100%）已全部编完`，实际 `compiled=7`、候选 222。现在 fast_compile 开始/每 15 篇/结束都写 backlog 与 dead；`_compile_state(inv)` 对旧 state 缺 backlog 时从 `insights.inventory()` 的 docs 按 fast_compile 同口径推导；生产只读复算 `7/229 = 3.06%`。
- **同内容重复文件不再永远「待处理」（S-642，中）**：生产 `pending=2` 的两篇（`4-成交通知书.pdf`、`合同…(2).docx`）与已入库文件 SHA-256 完全相同，是 `bulk_ingest` 的 `[dup]` 跳过项。`insights.inventory` 现在只对原本 pending 的文件用 `content_guard` 找同大小同 SHA 的已入库文件，标 `completed` + `duplicate_of` + 说明，不重复索引、不移动原件；生产只读复算 pending 2→0、completed 239。
- **Windows 关键导入/探活/锁兼容（S-639、S-640、S-650，高）**：`rag_utils` 新增跨平台 `lock_fd/unlock_fd`（POSIX `flock`／Windows `msvcrt`）与 `pid_alive`（Windows `psutil.pid_exists`，不再用会 `TerminateProcess` 的 `os.kill(pid,0)`；POSIX 保留 `/proc` 僵尸与 `waitpid` 回收）；根与 kb-next 的 `fcntl`、`os.kill(pid,0)` 调用全部替换（含 `conv_sync`/`dsh_conv_sync`/`upload_handler`/`doctor`/`organizer`/`bm25_build`/`dirsync`/`insights`/`ingest_progress`/`storage_relocate`/`self_update`）；`bulk_ingest` 删除两行未使用的 `os.sysconf` 顶层常量；`_find_ingest_procs` 无 `/proc` 时用 `psutil.process_iter` 补齐。
- **Windows 网关、上传、OCR 与路径（S-645、S-649、S-651、S-652、S-643、S-644、S-654）**：Windows 上 `kb_gateway` 跳过 `asyncio.start_unix_server`、改用 `KB_GATEWAY_TCP_HOST/PORT`；`ProductFileService` 目录 fsync 打不开就跳过；`dirsync._process_inbox` 捕获 `os.nice` 的 `AttributeError`；OCR 仅在有 `SIGALRM/alarm` 时装硬闹钟，Windows 走每页时间检查；`api_libraries_refresh` 跨盘符不在 `commonpath` 抛 500；`dirsync` worker 的 roots 用 `os.pathsep`；`safe_filename` 在 Windows 净化 `<>:"|?*`/尾部点空格/设备保留名；KOOK 删除 `/tmp` 调试写文件。`kb-next` 抽取副本已同步重抽（并修 `extract_kb_core.py` 的 `BASE=config.KB_ROOT` 后处理回归）。
- **QQ 语音去噪修复手册入库**：新增 `docs/DSH-QQ语音去噪补丁-修复手册.md`，便于其他对话窗口复现 S-636 的修复与看护。

### 工程验证

- 新增回归 18 条全部通过：S-639/S-640 Windows 无 fcntl 导入、无 os.kill 探活、文件名净化、dirsync pathsep（5）；S-641 编译进度（2）；S-642 重复 pending（1）；S-645 OCR 无 SIGALRM（1）；S-650–S-654（6）；既有僵尸 PID（3）。
- 全量门禁 `kb-next/scripts/check.sh`：**1510 passed + 180 passed**（64s，峰值 0.74GB，CPU 99%，rc=0）；此前 `1495+180`，本轮新增 15 条产品测试。
- 只在只读生产数据上复算：compile `7/229=3.06%`、backlog 222；inventory `pending 0 / completed 239`；未改生产数据、未批量手工编译（发布后 `night_run` 会按既有设置自动跑）。
- 屏蔽 `fcntl` 模拟 Windows：旧代码 `rag_utils/organizer/bm25_build` 均 `ModuleNotFoundError`，修复后根 3 模块 + kb-next 4 模块 `import OK`，`import app` OK；临时知识根 `night_run.sh` 实测 `KICK→IDLE→清 marker/锁 rc=0`。
- 说明：Windows 仍是**代码层 + 模拟验证**，无 Windows 实机/安装包（A-10 未关闭）；`/api/ingest/progress` 的 8765 实际读回要等本机升级后确认。

## [2.0.43] - 2026-12-26

### 修复

- **生成知识页不再让 0 字节文件占候选名额（S-632，低）**：`knot.py::main()` 按扩展名收集候选时未检查文件大小，工作目录里的 `0000test.txt`（0 B）按路径排序在前，`gen_kpages limit=3` 被它占掉一个名额，失败后自动计满 2 次重试、后续永远跳过。现在与 `fast_compile.candidates()` 一致：`os.path.getsize(p) == 0` 或取大小抛 `OSError` 的候选直接跳过，不占 `limit`、不写失败记录。新增 `kb-next/tests/product/test_knot_zero_byte_candidates.py`：真实跑 `knot.main()`（临时目录 + 假 `gen_page`，不调模型）确认只有非空文件被生成。
- **写作 UI 文档契约测试跟随 A-14 图册改名（S-637，低，测试）**：A-14 把 `docs/界面一览-2.0.0.md` 改名为 `界面一览-2.0.42.md` 后，`test_writing_ui_alignment.py` 仍写死旧文件名，全量门禁 1 failed（FileNotFoundError）。改为在 `docs/界面一览-*.md` 中取最新一份（当前 2.0.42），不再随图册改名失效。

### 工程验证

- 先红：旧 `knot.py` 下 S-632 新测试 1 failed（0 字节文件进了候选并被调用）；修后 1 passed；`py_compile knot.py` OK。
- 先红：全量门禁第一轮 1 failed / 1494 passed（`test_writing_ui_alignment.py` 读取已改名的旧图册路径）；改 glob 后目标测试与 S-632 测试 3 passed。
- 全量门禁 `kb-next/scripts/check.sh`：**1495 passed + 180 passed**（83s，峰值 0.79GB，CPU 96%，rc=0）。

## [2.0.42] - 2026-12-26

### 修复

- **「编译文档」成功一次后再点就被 409 挡住（S-634，高）**：2.0.41 真实编译 1 篇成功（22:16:51「完成 成功1 失败0 节点43 边92」）后，再 `POST /api/run_task {"task":"compile_docs","limit":1}` → `{"error":"任务 compile_docs 正在运行 (PID 17039)","ok":false}`，`/api/task_status` 也报 `alive:true`；实际 `ps -o stat` 是 `17039 15920 Z <defunct>`，父进程 15920 正是 app.py。根因：`api_run_task` 用 `subprocess.Popen` 起任务后从不 `wait()`，子进程退出成僵尸，`os.kill(pid, 0)` 对僵尸仍成功 → 判活为真 → 409，得重启 App 才恢复。修法：`_pid_alive()` 先 `kill(0)` 确认存在，再 `os.waitpid(pid, os.WNOHANG)` 回收本进程已退出的子进程并判 False（非本进程子进程 `ChildProcessError` 仍按存在处理）；`api_run_task` 的 409 门与 `/api/task_status`、`/api/settings/status` 的 alive/running 统一改用它。新增 `kb-next/tests/product/test_task_pid_alive_zombie.py` 3 条（真实子进程僵尸被回收 / 运行中子进程与自身为真 / `api_run_task` 不再用裸 `os.kill`）。

### 工程验证

- 先红：旧 `app.py` 下 2 failed（僵尸仍被判活、`api_run_task` 未用 `_pid_alive`）→ 修后 3 passed；`ruff` clean；`py_compile app.py` OK。
- 全量门禁 `kb-next/scripts/check.sh`：**1494 passed + 180 passed**（65s，峰值 0.78GB，CPU 99%，rc=0）。
- 2.0.41 生产复核（修复前基线）：一次 `compile_docs` 后成为僵尸 17039 → 第二次 409；`docs/evidence/compile-real-20261226/s634-zombie-409.txt`。2.0.42 升级后生产复核：连续两次 `compile_docs` 都成功（见 `docs/evidence/release-2.0.42-20261226/`）。

## [2.0.41] - 2026-12-26

### 修复

- **星云底稿不随编译刷新（S-633 续；2.0.40 没修到网关实际走的路径）**：2.0.40 真实编译 3 篇成功后 `/api/stats` 立刻显示 38 节点 / 87 边，但 `GET 8765 /api/nebula/meta` 连续 10 次（22:06:33–43）仍是 16/25；等到 22:09:40（距 22:06:18 缓存建立已超过 180 秒）才在后台重算变成 38/87。排查：`agent.log` 有 400+ 条 `/api/nebula/meta` 请求、旧站 `app.log` 自升级后没有——8765 网关把 `/api/nebula/*` 路由给新智能体（8768），用的是 `kb-next/src/langbot/pkg/product/web_user/nebula_data.py` 这份副本（2.0.40 只改了根目录旧站副本）；而且它的 `legacy_graph.get_graph()` 还有一层 10 秒时间窗缓存，后台重算若撞进窗口会把旧图当成新底稿。2.0.41 在 kb-next 副本补上同一 `_graph_key()` / `_stale(age)` 判断，并让 `legacy_graph.get_graph()` 的缓存键包含 graph.json 的 (mtime_ns, size)——文件被编译子进程改写即重读，10 秒窗口只在文件没变时生效。新增 `kb-next/tests/product/test_nebula_cache_kbnext.py` 2 条。
- 2.0.40 的根目录旧站副本修复保留：直连 8767 的 `/api/nebula/meta` 实测首次调用后约 2 秒即从 16/25 变 38/87。

### 工程验证

- 新增 `test_nebula_cache_kbnext.py` 2 条先红后绿（旧代码：无 `_graph_key` / `legacy_graph` 10 秒窗内不重读）。
- 2.0.40 生产真实编译：`compile_docs` limit=3 → 成功 3 失败 0（含 1 篇 xlsx OOXML，S-631 真修好）→ 节点 38 边 87。
- 全量门禁与生产复核（2.0.41 升级后：编译 1 篇 → 8765 `/api/nebula/meta` 应在 30 秒轮询窗口内变新数，不再等 180 秒）见 `docs/evidence/compile-real-20261226/`、`docs/evidence/release-2.0.41-20261226/`。

## [2.0.40] - 2026-12-26

### 修复

- **快速编译对 OOXML 文档读不出正文（S-631，高）**：2.0.39 真实跑通首篇 PDF（16 节点 / 25 边）后发现：生产运行环境没装 `markitdown`（`deploy/requirements-server.txt` 说明它不在最小依赖里），而 `fast_compile.read_text` 的非 PDF 分支只试 `from markitdown import MarkItDown`，导入失败就返回空串，`extract()` 报「内容过短」。按后缀统计剩余 228 个候选：docx 174、pdf 42、xlsx 7、pptx 5——**186 个 OOXML 文档全都会失败**。现在非 PDF（以及 PDF 文本层不足时）改调 `doc_pipeline.convert_to_md(path, allow_ocr=False)`：它先试 markitdown，缺失/为空时直读 OOXML 部件；`allow_ocr=False` 保持快速编译「跳过扫描件 OCR」的原意。生产同型 probe：xlsx 457 字符 / docx 368 字符（修前均为 0）。新增 `kb-next/tests/product/test_fast_compile_readtext.py` 2 条（stub 路由 + 真实 docx 屏蔽 markitdown）。
- **编译子进程写图后星云底稿最长 3 分钟不刷新（S-633，中；本版只修了旧站根目录副本，网关实际走 kb-next 副本，2.0.41 补全）**：实测 21:50:59 `graph.json` 写完，21:53:24 `/api/nebula/meta` 仍是 `total_nodes=0`，等 `GRAPH_TTL=180s` 过期并触发后台重算后才变 16/25。原因是 `nebula_data.invalidate()` 只清调用进程的 `_cache['ts']`，而 `fast_compile.py` / `night_worker.py` 是独立子进程，碰不到常驻 app 进程；`payload()/payload_js()` 只看 age。新增 `_graph_key()`（graph.json 的 mtime_ns + size）与 `_stale(age)`：每次取底稿时文件键变了就按过期处理（旧底稿先发、后台重算）。新增 `kb-next/tests/product/test_nebula_cache_graph_change.py` 2 条。
- **只登记未修（低）**：`gen_kpages` 候选不过滤 0 字节文件（`0000test.txt` 0 B 排在首位），首次 `limit=3` 验证浪费 1 个名额报「内容不足」，之后状态自动计满不再重试；见 S-632。不影响有正文文档生成知识页（同轮 2 篇成功、质量 100/100）。

### 工程验证

- 新增测试先红后绿：修前 `test_fast_compile_readtext.py` 2 failed、`test_nebula_cache_graph_change.py` 2 failed（共 4 failed）→ 修后 4 passed；`ruff` 两个新测试文件 clean。
- 全量门禁 `kb-next/scripts/check.sh`：**1489 passed + 180 passed**（70s，峰值 0.81GB，CPU 99%，rc=0）。
- 2.0.39 真实产出基线（2.0.40 发布前）：`compile_docs` limit=1 → 「成功1 失败0 节点16 边25」；`gen_kpages` limit=3 → 2 篇知识页（质量 100/100），`/api/kpages` total=2；`/api/stats` kpages=2、nodes=16、edges=25。证据 `docs/evidence/compile-real-20261226/`。

## [2.0.39] - 2026-12-26

### 修复

- **「编译文档」永远编译 0 篇（S-630）**：`fast_compile.py::candidates()` 中 `if p in done ... out.append(p)` 被错误地缩进到 `except OSError:` 里面；而 `except` 分支第一行就是 `continue`，所以每次正常取到文件大小后都会跳过追加，候选列表恒为空。结果界面“编译文档 30/更新知识库”和 `/api/run_task compile_docs` 不报错、却一篇都不送模型编译；知识页 `kpages=0`，图谱 `nodes=0/edges=0`，nebula 页面一直空。
- 修复：把去重/已尝试次数过滤与 `out.append(p)` 恢复到 `for` 循环主体；新增 `test_fast_compile_candidates.py`（先红 1 failed → 修后 1 passed）覆盖非空文件入选、0 字节跳过、已编译跳过、失败 3 次跳过、非文档后缀跳过、按文件大小排序。
- 修复后只读核对生产知识根：**候选 229 篇**（修前函数恒为 0）；从最小 2,846 B 的 PDF 开始，预计首次批量会先编这些文本型小文档。

### 工程验证

- `tests/product/test_fast_compile_candidates.py` 先红 `assert [] == [small.docx, medium.pdf]` → 修后 1 passed；ruff clean；待 2.0.39 全量门禁与发布实测见 `docs/evidence/release-2.0.39-20261226/`。

## [2.0.38] - 2026-12-26

### 修复

- **输入框内层方框对 WebKit 旧缓存兜底（S-629 继续）**：2.0.37 的 Chromium 巡检虽已 10/10，但真实桌面 WKWebView 在 2.0.37 仍显示内层方框。应用请求日志显示：用户机在 2.0.36 访问过 `/writing`，WebKit 把旧站返回的 `a11y.css?v=20261226a` 留在 NetworkCache；2.0.37 启动后新 HTML 仍引用同一 URL，浏览器没有重新向服务器取 a11y.css（21:29:56 的启动日志只有 `/writing` 与两个已改路由的 CSS，没有 a11y 请求；直到 21:30:55 新启动才重新取到 2750B 新文件）。
- 修复：把 `writing.html` 的六份样式缓存号统一升到 `?v=20261226b`，强制绕过旧 URL 缓存；同时在页面内联一条 `#box > #input:focus/focus-visible { outline:none!important; outline-offset:0!important; box-shadow:none!important }` 的兜底 `<style>`，即使外部 `a11y.css` 仍是旧站旧文件也不影响输入框；`check_writing_composer.py` 新增 `embed-1440-stale-a11y` 回归，故意把外部 a11y.css 替换成旧站 2087 字节旧文件验证内联兜底。
- 2.0.37 的网关静态路由修复保留；2.0.38 只追加“绕过 WKWebView 旧缓存”的兜底，不改输入/发送/技能/模型选择逻辑。

### 工程验证

- stale-a11y 回归在 2.0.37 生产先红：`PASS embed-1440 / PASS standalone-1440 / FAIL embed-1440-stale-a11y（outline=solid/2px offset=2px）`，见 `docs/evidence/release-2.0.38-20261226/red-stale.log`。

## [2.0.37] - 2026-12-26

### 修复

- **补齐 `/writing` 的静态样式路由，让 2.0.36 的输入框焦点修复真正生效**：2.0.36 只改了 kb-next 的 `a11y.css`，但网关只把 `agent-premium.css` 与 `agent-round2.css` 转给新产品，其余 `/writing` 样式（`cosmos-agent.css`、`agent-light.css`、`agent-embed.css`、`a11y.css`）仍被旧站 2087 字节的旧文件接管，所以页面聚焦时依然出现 `outline=solid/2px offset=2px`。
- 现把 `/writing` 实际引用的 6 个样式表全部路由到 kb-next（新增 4 条路由；旧站未使用的 4 个样式与 kb-next 内容一致，a11y 合并了 `#side:not(.side)` 修复），并新增网关回归：解析 `writing.html` 的所有样式表引用，任何一个未路由都会失败。
- 2.0.36 的焦点修复本身保留：`#box > #input` 不再画方形 outline，只留外层圆角蓝色焦点环。

### 工程验证

- 网关新增回归：修复前 `missing = ['static/cosmos-agent.css', 'static/ui-v2/agent-light.css', 'static/ui-v2/agent-embed.css', 'static/ui-v2/a11y.css']` → 1 failed；修后 1 passed（`gateway-red.txt` / `gateway-green.txt`）。
- 2.0.37 生产实测：8765 的 `a11y.css` 含新规则（2750 字节、`has_rule=2`）；`check_writing_composer.py` **10/10 PASS**，全部 `outline-style=none`、`outline-width=0px`、`boxFocusRing=true`；`tools/ui/audit.py --quick --pages agent,settings` 6 档 **FAIL:0**；完整门禁 **1484+180 passed**（65s/0.81GB）。截图见 `docs/evidence/writing-focus-composer-20261226/green/composer-1440.png`，发布与本机升级见 `docs/evidence/release-2.0.37-20261226/`。

## [2.0.36] - 2026-12-26

### 修复

- **智能写作输入框不再“方框套圆框”（用户 2026-12-26 反馈）**：输入框外层已经是带金色/深蓝焦点环的圆角卡片，但 `a11y.css` 的全局 `:focus-visible` 又给内部 `textarea` 画了 2px 方形轮廓，聚焦时看起来是一个方框套在圆框里。现在只保留圆角输入卡自己的 `:focus-within` 焦点环，内部输入框不画方形描边，焦点仍然清晰可见；缓存号同步更新为 `20261226a`。
- `check_writing_composer.py` 新增焦点样式回归：分别测量 `#input` 聚焦时的 `outline` 和 `#box` 的 focus ring，并把 1440 嵌入页的截图改为真实聚焦态。修复前实测内层 `outline=solid/2px offset=2px` → 失败；修复后应为 `none/0px`、外框蓝环仍存在。

### 工程验证

- 详见 `docs/evidence/writing-focus-composer-20261226/` 与 `docs/evidence/release-2.0.36-20261226/`。
- 注意：该版只更新了 kb-next 自身静态文件，网关仍把 `a11y.css` 交给旧站，生产未生效；由 2.0.37 补齐静态路由后真正修复。

## [2.0.35] - 2026-12-26

### 修复

- **macOS DMG 不再带悬空符号链接，并用严格签名验收（S-628）**：2.0.34 安装器普通 `codesign --verify` 通过，但 `codesign --verify --strict` 报 `No such file or directory`；载荷里 `docs/shots -> ../shots` 指向未打入包的开发截图目录。打包排除 `docs/shots`，打包前扫描并拒绝任何悬空链接；安装器签名后与挂载 DMG 后都执行 `codesign --verify --strict`，不再用普通验签兜底。

### 工程验证

- 新增 `kb-next/tests/product/test_dmg_build_contract.py` 3 条：先红 3 failed，修后 3 passed；`bash -n mac/installer/build.sh` 通过。
- 2.0.34 原包复现 `strict_rc=1 / 普通 verify rc=0 / payload 仅 docs/shots 悬空`；2.0.35 新 DMG 挂载后 **strict_rc=0、normal_rc=0、dangling=[]、docs/shots 不存在**。安装器与 payload 版本均 2.0.35，payload 启动壳 SHA-256 `cbb2474b…`；49.3 MB DMG 在 2.0.34→2.0.35 官方自升级中成功，新壳退出/重开正常。
- 完整门禁 **1482 passed + 180 passed**（`full-check-hv.log`，74s / 0.88 GB / 96% CPU）；`tools/pycheck.py` 清理后 335 文件 OK。发布物与远端旧标签/旧发行版清理记录见 `docs/evidence/release-2.0.35-20261226/README.md`。

## [2.0.34] - 2026-12-26

### 修复

- **升级日志与旧 API PID 不再回写程序目录 `logs/`（S-616 残留）**：2.0.33 升级后仍会在程序目录看到旧 API 写的 `logs/api.pid`、旧更新器写的 `logs/update.log`，导致 `storage/status` 继续显示 `legacy_present=true`。现在 `update_engine` 拉起升级子进程的 stdout/stderr 与 `self_update` 的日志读写统一走知识根日志目录：有知识根时读指针写到 `<根>/日志/update.log`，未配置知识根的旧安装才回落到程序目录 `logs/`。从 2.0.33 升到本版的这最后一次由旧更新器执行，可能仍会短暂写一份旧位置的 `update.log`；本机已在升级后将该旧目录整体移到知识根的迁移备份中并验证不再重建。

### 工程验证

- `tests/test_archive_update.py` **24/0**（新增：带知识根指针的归档升级只写 `<根>/日志/update.log`，程序目录不产生 `logs/update.log`）；`tests/test_update_engine.py` **11/0**（新增：有指针时日志目录为 `<根>/日志`，无指针回落 `base/logs`）；其余 S-627 回归不变。
- `UV_NO_SYNC=1 hv kb-full-check-2034 bash kb-next/scripts/check.sh`：**1479 passed + 180 passed**，rc=0，耗时 58s，峰值内存 0.83GB；`tools/pycheck.py` OK（588 个文件）；`bash deploy/check_release_integrity.sh . source/mac`、`git diff --check` 均通过。

## [2.0.33] - 2026-12-26

### 修复

- **桌面壳现在也随归档自升级更新（S-627）**：此前归档自升级只改 `~/Applications/知识中枢.app` 的 Info.plist 版本号和图标，壳二进制仍是旧版；从 2.0.24 之前升级上来的机器会出现版本号显示新、退出后服务仍留在后台的情况。现在预编译的通用壳 `mac/KBShell` 随源码归档分发，升级预检先验证 Mach-O，替换前把旧 app 可执行文件备份到本次升级目录，再用同目录临时文件 + fsync + `os.replace` 原子替换，随后原子写 Info.plist、刷新图标；原 bundle 有签名目录时最后重新 ad-hoc 签名并校验。新版启动失败会自动回滚旧壳与旧 Info.plist。旧版 2.0.32 更新器不会调用新逻辑，因此新版本启动时还会对账已安装 app 的壳体，下一次重新打开 App 即运行新壳。
- **API 的 PID 文件跟随知识根（S-616 残留）**：已配置知识根后，API 以前仍往程序目录相对 `logs/api.pid` 写文件，导致 `storage/status` 一直报 `legacy_present=true`；现在写到 `config.LOG_DIR`（未配置知识根的旧安装仍是程序目录 `logs`），不再在程序目录重建旧日志目录。

### 工程验证

- `tests/test_archive_update.py` **23/0**（归档带壳成功替换与备份、失败回滚旧壳/旧 plist、坏壳预检拒绝、无壳旧归档兼容、启动对账及非本产品/非 Support 目录跳过、签名 bundle 重签）；`tests/test_update_engine.py` **10/0**。
- `deploy/tests/test_release_integrity.sh` **22 passed, 0 failed**；`tests/test_storage_root.py` **40/0**；`tools/pycheck.py` OK（587 个文件）；`bash deploy/check_release_integrity.sh . source/mac` OK；`git diff --check` clean。
- `UV_NO_SYNC=1 hv kb-full-check-2033 bash kb-next/scripts/check.sh`：**1479 passed + 180 passed**，rc=0，耗时 102s，峰值内存 0.88GB，峰值 CPU 97%（单核算 100%）。

## [2.0.32] - 2026-12-26

### 新增

- **整理库现在可以直接浏览和调整（S-626，审计 A-20）**：在「系统设置 → 资料目录 → 整理库」卡片或「文档管理」页右上角的「整理库：浏览 · 重试 · 改分类」按钮打开。可按状态、固定大类和关键词筛选，分页查看整理副本、原件路径、分类依据和可撤销步数；不必先按路径去文件夹找。整理库只操作台账管理的副本，`原件库/` 里的原件不动，对话整理副本仍只在「对话记录」里改名/备注。
- **待确认可重试、分错可手动归类并撤销**：待确认项可单条重试或「重试全部待确认」，仍拿不准的继续留在待确认，不硬塞大类；普通文档可从固定 9 大类中重新选择，重名不同内容自动加 `(2)` 不覆盖；每次手动归类或重试成功都会记下上一版分类和位置，可一次撤销一步，最多保留 20 步。台账继续只追加，分类/位置/撤销与文件移动在同一个文件锁内完成；路径越出 `整理库`、文件与台账哈希不符、原位置已有文件等情况都会拒绝操作。

### 工程验证

- 新增 `tests/test_organizer_manage.py` **35/0**：列表/统计/筛选、手动归类、重名不覆盖、待确认单条与批量重试、逐级撤销、对话副本只读、越界路径拒绝、HTTP 接口参数校验。
- 邻近回归 `tests/test_organizer.py` **28/0**、`tests/test_conv_labels.py` **50/0**、`tests/test_storage_root.py` **39/0**、`tests/test_storage_migrate.py` **26/0**；`kb-next/scripts/check.sh` **1479 + 180 passed**。
- 隔离实例真实 `app.py`（临时知识根、空库）`tools/ui/audit.py --quick --pages settings` 6 档 **FAIL:0**，32s、峰值 0.99 GB；候选页面实际包含整理库卡片与操作脚本，整理接口对生产台账的只读统计与分页过滤在本次升级前未写入任何数据。
- 发布与生产：提交 `d05fd961`、tag `v2.0.32`；GitHub release 498269319、Gitee 1519204（仅当前版本）；本机官方自升级操作 `20261226-180642-40d4fb` done（2.0.31→2.0.32），`/api/about`=2.0.32 / d05fd961、`up_to_date`；生产设置+文档页巡检 12 项 **FAIL:0**、`settings_check.py` 107 ok / SETTINGS: OK；只读整理库摘要 479 总 / 396 done / 83 pending / 92 对话 / 0 可撤销，巡检前后一致，未在生产执行重试/归类/撤销。证据 `docs/evidence/release-2.0.32-20261226/README.md`。

## [2.0.31] - 2026-12-26

### 新增

- **知识存储根目录可以整体搬到新盘/新文件夹（S-625，审计 A-19）**：设置 → 资料目录 → 知识存储根目录卡片新增「整体迁移到新盘/新文件夹…」。先选一个空文件夹（支持本机、移动硬盘、U盘），页面会核对是否为空、剩余空间并统计文件数和大小；确认开始后软件暂停写入（含后台提取），完整复制原文件、整理库、索引、配置、对话、日志和备份，逐文件 SHA-256 校验，只把已知配置/状态文件里的旧根路径改到新根（不改知识正文、历史迁移清单和索引），原子切换应用指针并自动重启；复制校验时页面会短暂断开并自动重连。旧根完整保留不删；复制失败不改旧根，新根启动失败自动切回旧根并恢复服务。

### 修复

- **迁移期间不会再被重新启动或边写边复制**：`mac/kbctl` 新增 `quiesce`，先停掉旧站、API、新智能体、网关和 `kbctl ingest` 拉起的后台提取；迁移进程存活时外部 `start/restart/ingest` 明确拒绝，迁移进程已退出时不会一直挡住启动；重启环境会清掉从旧进程继承的根路径，确保新进程按新指针读数据。

### 验证

- `tests/test_storage_relocate.py` **37/0**（空目标/程序目录/缺挂载父目录拒绝、完整复制、旧根与历史清单/正文不动、配置与 YAML/清单路径改写、符号链接、pid/套接字跳过、旧指针不一致拒绝、成功/回滚/复制失败三种任务状态）。
- `tests/test_storage_relocate_e2e.py` **11/0**（真实接口 → 独立进程 → 停服/复制/切指针/重启 → 页面同一路径重连，隔离最小服务和假 kbctl，不碰生产端口与真实知识根）。
- `tests/test_storage_relocate_kbctl.py` **3/0**（迁移中拒绝外部启动、放行命令可用、`quiesce` 停掉后台提取）；既有 `test_storage_root.py` 39/0、`test_storage_migrate.py` 26/0；`kb-next/scripts/check.sh` **1479 + 180 passed**。
- 生产 2.0.31 升级后（操作 `20261226-174603-1d58d7`）：`/api/storage/status` 根 `/Users/kevin/知识中枢资料` 可用，`/api/storage/relocate/status` 返回 `supported=true`；只读预检 24570 文件 / 1,408,229,081 B、空间足且未创建目标；设置页快速巡检 6 档 **FAIL:0**、`settings_check.py` **107 ok / SETTINGS: OK**；未实际搬动生产根，旧数据保留。

## [2.0.30] - 2026-12-26

### 修复

- **2.0.29 升级后生产仍残留 1 条重复消息（S-622 补漏）**：2.0.27 已经把那条旧消息补成 `origin_id=wb-local`，所以 2.0.29 的“只对没有来源的旧消息补来源”检测不到它；两条同 `(session, seq, origin_id)` 的记录都还在。现在回填重跑时先对**所有已带来源的消息**按 `(session, seq, origin_id)` 查重，只去掉多余副本，再处理无来源旧消息；回填规则版本升到 3，已升级 2.0.29 的安装仍会重跑一次。`tests/test_conv_labels.py` **50/0**（测试改为两条都已带同一 origin 的重复副本，模拟 2.0.27 后的真实状态）。修补后首次全量同步：把重复的旧副本去掉，唯一消息与原件不动，整理库只留一份会话副本；之后不重复扫描。

## [2.0.29] - 2026-12-26

### 修复

- **2.0.28 的去重补漏对已升级到 2.0.27 并完成过一次回填的安装不会重跑（S-622 补漏）**：2.0.27 已把来源映射签名写入状态；2.0.28 只按签名判断是否扫描，因此签名未变时不会执行新的“补来源后去重”逻辑，生产上那条重复旧副本仍在。现在回填状态增加规则版本号；规则版本较旧时，即使来源映射签名相同也重跑一次。升级后首次 WorkBuddy 同步会去掉与同一来源现有消息重复的旧副本、清理被取代的旧整理副本，并写入新版本号；之后签名与版本都相同才跳过扫描。`tests/test_conv_labels.py` **50/0**（模拟 2.0.27 状态：签名相同但版本较旧，仍会去重）。

## [2.0.28] - 2026-12-26

### 修复

- **旧 WorkBuddy 导出消息补上来源后会与同一条本机消息重复（S-622 补漏）**：2.0.27 生产实测把旧“历史归档”消息补为 `wb-local` 后，有 1 条正文只差标题前缀、`session+seq+来源` 相同的旧副本与新记录并存。现在补来源时先按 `(session, seq, 目标来源)` 查重：已有同一来源消息则只去掉旧副本，不删任何唯一消息；唯一的旧消息仍只补来源字段。整理库这边也会清掉已被真实来源分组取代的旧“历史归档”Markdown 副本，仍无法判断来源或来源已删除的副本继续保留，原件不动。`tests/test_conv_labels.py` **50/0**（新增补来源去重与旧整理副本清理断言）。

## [2.0.27] - 2026-12-26

### 修复

- **2.0.26 上线后发现同一条旧 WorkBuddy 会话会显示成“历史归档”和“本机”两张卡（S-622 补漏）**：旧 md 导出路径导入的消息没有来源字段，正文与新的 JSONL 消息不完全相同的那一两条无法按内容身份合并补齐，于是同一 session 同时出现 `wb-legacy` 与 `wb-local` 两个分组。现在 WorkBuddy 导出后再按“当前选中的 WorkBuddy 数据根里，该 session 是否只属于一个来源”给旧消息补来源身份；有两台设备的同前缀会话无法判断时不猜，仍保留“历史归档”。映射签名写入状态文件，签名不变不重复扫描；只补字段，不新增或删除消息。`tests/test_conv_labels.py` 47/0。

## [2.0.26] - 2026-12-26

### 新增

- **多个 WorkBuddy / 多个 DSH 的会话可改名、加备注并标明来源（S-622）**：一个知识中枢可同时汇总本机 WorkBuddy 老版、WorkBuddy AI 新版、本机 DSH，以及多个跨设备来源。每条新同步的会话消息现在带有稳定的来源身份；在「对话记录」某一天的消息上方会列出当天的各个会话及来源（如“WorkBuddy 老版（这台 Mac）”“NAS 的 DSH”），点一下即可改显示名或加备注，留空保存恢复默认名称。自定义名和备注保存在知识存储根内的 `系统数据/config/conversation_labels.json`，按 `(来源, 会话)` 记住；重复同步、增量消息不会丢改名，多台设备恰好有同名会话也不会互相覆盖。整理库里的对话 Markdown 副本会跟着使用自定义名和备注；只改知识中枢自己的显示与整理副本，不改原件、不改远端文件、不回写 WorkBuddy/DSH。此前已归档、无法判断设备的旧消息仍标为“历史归档”，能唯一对应到当前本机/跨设备来源的会补上来源；无法判断的不会猜测。

## [2.0.25] - 2026-12-26

### 修复

- **设置页 320px 横向溢出（S-616 回归）**：对话同步的新「跨设备来源」及本机 WorkBuddy 路径是长绝对路径，窄屏下把 `convsync` 分节撑宽到 344px；给 `.cs-line` 加 `overflow-wrap:anywhere`，路径可断行。`settings_check` 17 节 × 5 档巡检恢复通过。
- **迁移后配置里残留旧绝对路径**：`storage_migrate.py` 复制校验后同步改写 `系统数据` 下配置/状态 JSON（`conv_sync.json` 豆包导入目录、`doubao_sync_state.json` dest、旧 `system.json` 上传目录等）中指向旧知识位置的路径到新根，避免进程已用新根而旧状态文件仍把读写引回旧目录；不改索引、runtime 或外部只读来源。

## [2.0.24] - 2026-12-26

### 新增

- **统一知识存储根目录（S-616）**：安装/首次配置先选“知识存储目录”并强调其重要性，保存后才显示模型配置；根目录统一包含 `原件库/`、`整理库/`、`外部采集/`、`对话记录/`、`系统数据/`、`收件箱/`、`导出/`、`日志/`。`mac/env.mac.sh` 用 `KB_KNOWLEDGE_ROOT` 统一派生旧站/新智能体/采集/日志/导出/agent 的全部路径；根不存在或不可写时拒绝启动，不回落写程序目录。设置页只读显示知识存储根目录和各实际路径。
- **复制迁移旧数据（S-616）**：新增 `storage_migrate.py` 与安装器“复制迁移旧数据”入口；只复制不移动、不删除旧数据，逐文件 SHA-256 校验通过才写指针；目标已有不同内容就中止不覆盖；不迁运行时、模型、更新缓存。
- **入库即整理（S-617）**：新增 `organizer.py`，入库成功后自动在 `整理库/<固定大类>/<YYYY>/` 写可浏览副本；固定大类为方案报告/标准规范/政策法规/学术文献/技术资料/会议纪要/项目资料/对话记录/其他，低置信度或读不出正文进 `待确认/<原因>/`；同 SHA-256 只留一份，同名不同内容加 `(2)`，原件不动；台账 `系统数据/整理/manifest.jsonl`；对话归档同时生成可读 Markdown。上传/目录同步入库、外部采集入库、对话同步后均触发。
- **只复制认识的知识文件（S-621）**：`knowledge_types.py` 固定 docx/doc/wps/pdf/pptx/xlsx/md/markdown/txt/csv/html/htm；迁移、目录同步、整理统一使用；压缩包、INI、程序文件、音视频、图片、缓存等不复制/不整理（索引/配置/对话 JSON/采集台账等系统数据按系统类迁移）。
- **WorkBuddy 本机版本/目录选择（S-620）**：安装器和设置页列出检测到的老版 `~/.workbuddy`、新版 `~/.workbuddy-ai` 等本机数据根，默认勾选，用户确认后只同步选中的目录；可保存空选择；不接云端 API，云端“云电脑”任务不冒充可同步。
- **跨设备对话来源（S-623）**：NAS/另一台电脑上的 WorkBuddy、DSH 可在「对话记录 → 跨设备来源」配置为“共享盘挂载目录”或“SSH 只读拉取”；拉回副本放 `系统数据/远程同步/<来源>/`，本地与远程来源合并入库，离线保留上次副本并显示失败原因；SSH 不存密码、使用系统 ssh/密钥/agent，不在远端起服务或端口；豆包继续走账号登录后的服务端同步。

### 文档

- 更新统一存储方案与样目录为“固定大类 + 年份”，补跨设备同步设计；登记多 WorkBuddy/多 DSH 的会话改名/备注需求为 S-622（后续做）。

## [2.0.23] - 2026-12-26

### 新增

- **WorkBuddy 对话实时同步（S-618）**：以前 Mac 上没有定时调度，WorkBuddy 的会话文件只在点「立即同步全部」时才读；用户要求“必须实时同步过来”。现在知识中枢应用进程内起一个轻量监听线程：同时自动发现老版 WorkBuddy 的 `~/.workbuddy/projects/*.jsonl` 与新版 WorkBuddy AI 的 `~/.workbuddy-ai/projects/*.jsonl`（设置页「高级」手动指定目录时只读指定目录），每 2 秒检查文件集合/大小/修改时间，变化稳定 1.5 秒后调用 `dsh_conv_sync.py --wb-only --live` 只导出并入库 WorkBuddy；应用关闭线程退出，不新开端口或常驻服务。与手动/其他同步共用单实例锁，锁被占用时保留待同步状态稍后重试；遵守「对话自动同步」开关；不做时只读文件状态，不加载模型。界面在「对话记录」页显示 WorkBuddy 实时同步状态、上次失败原因和正在同步标记；新增 `tests/test_wb_live_sync.py` 15/0（双数据根导出、防抖只触发一次、成功后记指纹/pending=false、独立 `--wb-only` 命令、界面文案）；仍修复对话记录页残留的“系统设置 → 渠道 → 微信”旧文案为「系统设置 → 机器人渠道 → 微信机器人」。`mac/env.mac.sh` 默认开启 `KB_WORKBUDDY_LIVE=1`；NAS 不设该变量时不自动启动监听，避免与现有 cron 叠加。

## [2.0.22] - 2026-12-26

### 修改

- **“微信渠道”仍会被误当成个人微信聊天记录同步（S-613）**：S-611 已把「对话记录」页的微信来源标为「未支持」，但设置里的入口还叫「渠道」，按钮只写「微信扫码登录」，用户还是会把它当成个人微信消息同步。现在新旧主壳统一改名为「机器人渠道」；新壳页头写明“不是聊天记录同步”，页面顶部直接说明扫码只能让机器人在微信里收发消息、问答，**不会读取、导出或同步个人微信聊天记录**，已误登录的机器人可在下方停用。登录按钮改为「登录微信机器人（不读聊天记录）」，二维码等待、登录成功、空状态和平台说明同步写清边界；后端平台目录、渠道说明、扫码错误文案、内置扩展名称与描述也一并更正。`tests/test_conv_sync_simplify.py` 35/0、`test_step15_channels.py` 26 passed；全量门禁 **1479 + 180 passed**。

## [2.0.21] - 2026-12-26

### 修复

- **豆包官方网页登录成功后，知识中枢桌面壳意外退出（S-615）**：2.0.20 的官方网页登录已验证可以成功（用户手机完成验证后，本机服务保存了「老方」的登录态；14:08–14:09 首次真实同步完成 **18 个会话 / 13,005 条消息 / 40 份 Markdown**，用时 56.1 秒）。但登录成功后的回调里壳会 `close()` 并释放第二个内置网页窗口，现场随即发生主进程 `EXC_BAD_ACCESS` 崩溃（macOS 崩溃报告 `知识中枢-2026-12-26-140729.ips`，崩溃在 `NSApplication` 主循环的 autorelease 池）；之前页面巡检时 WebContent 重启后也出现过同类主进程 autorelease 崩溃（`140330`、`140452`），与 2.0.20 用 `WKUserContentController` 注入页面标记有关。2.0.21 修法：① 移除 `WKUserContentController` 注入，只在主页面加载完成后设置 `window.__KB_NATIVE_SHELL__` 标记；② 豆包官方网页窗口不再 `close()`/释放，登录成功或用户点关闭时只 `orderOut` 隐藏并保留到应用退出；③ 登录保存成功后不再由 native 回调 `evaluateJavaScript` 或关闭窗口，主页面自己的 1.5 秒状态轮询会读取 `done` 并关闭登录弹窗；④ 主窗口导航失败/标题处理只作用于主 WebView，忽略豆包网页窗口。`tests/test_doubao_sync.py` 92/0；桌面壳契约测试 6/6；Swift typecheck rc=0；全量门禁见 `docs/evidence/release-2.0.21-20261226/`。

## [2.0.20] - 2026-12-26

### 修复

- **豆包扫码确认遇到 2046 账号安全验证时被当成失败，反复要求重新扫码（S-614）**：用户用手机抖音/豆包 App 扫码并确认后，豆包返回 `error_code=2046`（「为保证账号安全，暂不支持此操作」）；旧代码把它当普通错误立即中止并提示“请重新获取二维码”，用户再扫仍会撞上同一风控，登录走进死循环。2046 实际是豆包对新设备要求的**账号安全二次验证**，官方登录页会保留同一个二维码 token 继续等待。现在：① `check_qrconnect` 返回 2046 时进入 `verify_required` 状态、不中断轮询，给用户最多 5 分钟在官方页面或手机 App 完成安全验证；验证通过后同一 token 继续到 `scanned/confirmed` 并保存登录态。② **macOS 桌面壳**的“登录豆包”窗口新增「用豆包官方网页登录（可完成安全验证）」：在同一个知识中枢应用内打开豆包官方网页，用户可正常完成豆包官方验证；壳只把 `doubao.com` 域的登录 Cookie 交给本机服务（0600 保存，不下发前端、不写日志），随后自动关闭该窗口并刷新登录状态。③ 浏览器版没有桌面内嵌网页窗口，不显示这个入口；遇到 2046 时提示在手机抖音 App 按提示完成验证并继续等待，不再误报“登录确认失败”。`tests/test_doubao_sync.py` **92/0**；新增桌面壳契约回归，`kb-next/scripts/check.sh` **1478 + 180 passed**。真实账号的 2046 官方验证仍需用户在生产 2.0.20 上现场完成。

## [2.0.19] - 2026-12-26

### 修改

- **WorkBuddy 同步范围按官方机制写清（S-612）**：用户问多台电脑、一个手机时怎么同步 WorkBuddy。官方文档确认只有**云电脑任务**跨设备；普通**这台电脑任务**留在本机，手机只能查看云电脑任务或连接某台已授权电脑，不能把其他离线电脑的历史都取出来。其他电脑上的旧记录需在那台电脑仍可打开 WorkBuddy 时，通过官方「设置 → 数据与安全 → 电脑数据迁移」导入这台电脑，再回来同步；旧电脑已不可用时官方也无法找回其本地任务。知识中枢当前读取的是这台 Mac 的 `~/.workbuddy/projects/*.jsonl`（本机实测 4 个会话、33 条消息），界面已改名为「WorkBuddy（这台电脑）」并加迁移指引；没有假装“登录一次就同步全部”，未抓私有接口。`tests/test_conv_sync_simplify.py` 31/0。

## [2.0.18] - 2026-12-26

### 修复

- **豆包手机扫码后点确认却一直停在「已扫码」（S-610）**：用户用手机豆包 App 扫码并点登录后，桌面端二维码不关闭也不显示已登录。原因是登录请求缺少豆包网页版的全套配套参数（`device_platform=web`、`account_sdk_source=web`、`multi_login=1`、每次刷新的 `ts` 等），手机确认后官方可能返回 `2156 服务繁忙` 而没有状态；旧轮询把非 0 错误一律当作“继续等”，而且忽略了二维码约 60 秒的有效期。现在先访问 `/chat/` 落地设备 Cookie，再用与网页版一致的参数获取和轮询二维码；`2156/2157` 提示“正在确认登录”并继续等，其它错误立即显示错误码，二维码到期立即提示过期并隐藏旧码；登录提示改为“手机抖音或豆包 App 扫码”。`tests/test_doubao_sync.py` 76/0；真实手机确认仍需用户复测。
- **微信渠道被误当成个人微信聊天记录同步（S-611）**：用户扫码后发现登录的是微信机器人，不是自己的微信消息。现在对话记录同步页把微信明确标为「未支持」，撤掉「去渠道连接」按钮和错误说明；渠道里的微信仍可用于和机器人聊天，但不会读取/导出个人微信聊天记录。个人微信没有官方历史消息开放接口，本次不采用破解本地数据库的第三方方案。`tests/test_conv_sync_simplify.py` 26/0。

## [2.0.17] - 2026-12-26

### 修复

- **取消豆包登录后状态偶尔仍显示「等待扫描」（S-609 补漏）**：用户立即关闭登录二维码时，已在飞的扫码状态请求晚一步返回，会把刚设好的 `idle` 覆盖回 `waiting_scan`。现在取消/重新登录会立即作废旧轮询代次，轮询线程在每次网络请求返回后、保存登录态前都复核代次与停止标记；已用“卡在扫码请求中途再取消”的回归复现并验证。2.0.16 首次上线的应用内豆包登录同步功能不变；本版更新该测试后 `tests/test_doubao_sync.py` **67 项全过**。

## [2.0.16] - 2026-12-26

### 新增

- **豆包同步改为在知识中枢里登录，不再依赖电脑版豆包或 Downloads 外部守护（S-609）**：在「系统设置 → 对话记录 → 豆包聊天记录」点「登录豆包」，用手机抖音扫码确认（豆包账号通用）；电脑上不用安装豆包。登录后自己选「同步到哪儿」：知识中枢的「对话记录」（默认，可在对话记录页查看）或本机文件夹（含移动硬盘/U盘）；同步时间可选仅手动、每 N 分钟或每天固定时间（仅在知识中枢运行期间）。首次完整同步、之后只补新消息，重复点不会重复计数；目标文件夹不可写或拔盘时本轮直接失败，已导出的文件和缓存保留，接回后重试继续。登录 Cookie 只保存在本机数据目录（0600），不上传第三方、不写日志；旧的「选择豆包导出的文件…」主入口已移除（旧后端接口保留兼容）。豆包网页登录态过期时需在设置里重新扫码。
- **豆包长会话分块与消息时间精度**：会话消息不超过 800 条写一份 Markdown；更大的会话历史按月（单月超过 4000 条再按 3000 条）分块，之后的新消息按天写入；消息时间精确到秒，避免同一分钟里相同内容的不同消息在入库时被当成重复（本机实测 13005 条全保留）。

## [2.0.15] - 2026-12-26

### 修复

- **豆包实时导出的会话文件被漏识别（S-607）**：本机已有的豆包同步守护会按会话标题命名 `.md`（文件名里不一定有“豆包”），旧导入器只认文件名带“豆包”的导出，61 个实时文件里有 17 个被漏掉。现在会识别正文以「会话 ID: 数字」开头的实时导出，来源计数也按真正可解析的文件算；本机 61 个文件可解析为 18 个会话、12,998 条消息。同步守护和上传地址在本机另行修复，**不在安装包内**，换机或不带这套守护时仍只能按豆包导出文件同步。
- **工作目录在程序目录外时，上传目录每次读取都被判非法（S-605）**：S-589 已允许把工作目录选到任意本机目录或移动盘，但 `validate_upload_dir` 还要求上传目录必须在程序目录内；用户选定的 `/Users/kevin/知识库文档` 因此被静默回退，并在日志里反复打印“配置目录非法”。现在放行程序目录及当前工作目录内的上传目录，继续拒绝模板、配置、代码、数据目录和两个允许范围之外的路径；新增 4 条回归，原有的 14 条安全边界也全部通过。
- **系统设置界面巡检没有三层降载，且本机找不到 Chromium（S-606 / 审计 A-17）**：`tools/ui/settings_check.py` 原来默认启动未关闭 GPU、未冻结动画、未限制 rAF 的 Chromium，在没装系统 Chromium / Google Chrome 的 Mac 上一启动就报“executable doesn't exist”。现在沿用根 `audit.py` 的三层降载（`KB_AUDIT_GPU=1` 可关），并自动查找 Playwright 的 headless shell；本机 5 档 **107 项全部通过，耗时 26s、峰值内存 0.53GB、峰值 CPU 55%**。
- **逐功能审计说明书的旧口径（S-608，仅文档）**：§1.2 还写 Mac 由应用内后台线程调度（S-600 已删除、只手动同步），§2 还写分类设置无旧壳入口（A-02 已修）；同步改正，并把 S-605/S-606 补进 A-17/A-18。未改产品逻辑。

## [2.0.14] - 2026-12-26

### 修复

- **同步复制到一半断开时，半截文件可能被当成完整文档入库（S-601）**：目录同步之前直接写收件箱里的最终文件名；复制中途遇到拔盘、磁盘满或 I/O 错误时，半截 PDF/Word 可能残留，同一轮只要前面有成功文件就会触发入库，把损坏或不完整的文档搬进工作目录。现在先复制到收件箱里的隐藏临时文件 `.kbpart-*.tmp`，完整写完才原子改名成正式文件名；失败就清理临时文件，入库扫描不会看到半成品。
- **资料目录页仍写“自动复制/按频率自动扫/等自动重试”（S-602）**：2.0.13 已改成只手动同步，但旧主壳资料目录卡片的标题、说明和入口提示还残留 S-600 之前的自动口径。全部改为“点「立即同步」才复制”，并明确重新接上硬盘后也是再点「立即同步」继续。
- **两个设置入口都能改同一个工作目录（S-603 / 审计 A-08）**：新产品壳的“目录与存储”页还放着第二套“更换工作目录”按钮，且与主界面叫法不同。现在统一叫「资料目录」；新产品壳该页只说明并跳到主界面唯一的「系统设置 → 资料目录」修改入口，文档管理页仍可添加资料目录。
- **对话记录同步设置太啰嗦、选目录难懂（S-604）**：`系统设置 → 对话记录` 改成「立即同步全部」一个主按钮。DeepSeek Harness / WorkBuddy 能自动找到就直接显示“已找到，不用设置”；微信只提示去「渠道」连接，不再让用户填目录；豆包改成选择导出的 `.md` 文件（可多选），后端自动保存到专用导入目录并立即同步。原路径输入、自动找、保存、只同步这个全部收进可展开的「高级」。同时修复默认目录只选第一个存在空目录导致下载目录里的豆包导出永远找不到，以及「立即同步全部」不把已保存的豆包/WorkBuddy 路径传给后台的问题。

## [2.0.13] - 2026-12-26

### 修复

- **2.0.12 的“只手动同步”补漏（S-600）**：2.0.12 把 `KB_DIRSYNC_IN_APP` 默认改成 0 还不够——自升级由旧 app 进程拉起新版启动器时，旧环境里的 1 会被继承，自动同步线程仍会启动。本版直接删除 `app.py` 的目录自动同步线程启动（NAS 仍走系统 cron 的 CLI），`mac/env.mac.sh` 强制 `export KB_DIRSYNC_IN_APP=0`。保存目录仍只登记、不复制，点「立即同步」才复制。

## [2.0.12] - 2026-12-26

### 修复

- **资料目录只在点「立即同步」时才复制（S-600）**：添加或编辑目录后不再自动开始同步；移除“多久检查一次/每小时”的自动频率选项，卡片直接标“仅手动同步”。Mac 应用内定时调度默认关闭（`KB_DIRSYNC_IN_APP=0`），NAS 的系统 cron 不受影响。
- **更换工作目录后上传/同步仍写到旧目录（S-599）**：`data/config/system.json` 里出厂时保存的旧 `upload.doc_dir` 会压过新工作目录；现在切换工作目录时同步更新它，旧状态在重启后也会自动跟随。复制失败、写设置失败都会保持原工作目录不变。

## [2.0.11] - 2026-12-26

### 修复

- **桌面壳里「保存并复制资料」等确认按钮点了没反应（S-598）**：macOS 桌面壳的 WKWebView 没有处理网页原生 `confirm()`/`alert()`，页面调用后没有可见弹窗，更换工作目录的保存流程停在确认步骤，服务端收不到请求。旧壳/新壳的确认操作统一改为页面内 `kbConfirm`（取消/确定，浏览器与桌面壳一致）；写作页上传与素材提示改为页面内 `kbNotice`；桌面壳源码补齐 WKUIDelegate 的 alert/confirm/prompt 处理，重新打出的 DMG 也会原生显示。

## [2.0.10] - 2026-12-26

### 修复

- **从旧版直接自升级后 macOS 读图 OCR 依赖没有补齐（S-597）**：2.0.7→2.0.9 这类跨过 2.0.8 的自升级由旧版升级器执行，旧版 `self_update.py` 不认识新增的 PyObjC 依赖；升级完成后新版启动器 `mac/kbctl` 在启动新智能体前检查 `Vision`/`Quartz`，缺失时按 `deploy/requirements-agent.txt` 依次用清华、阿里、PyPI 镜像补装。正常已装依赖的环境只做一次导入探针，不下载也不装包；补装失败只告警、不阻断其它功能启动。2.0.8 已发布并包含完整 OCR 修复与自升级依赖同步，2.0.9 已发布，本版补齐旧版直达升级的最后一段。

## [2.0.9] - 2026-12-26

### 新增 / 改进

- **资料目录不再绑死 NAS `/vol2`（S-589）**：本机、移动硬盘、U 盘、网络盘都能选；旧壳与新产品壳各自只留一个资料目录入口，可选择「复制入库」或「只读引用」。
- **工作目录可见、可更换（S-589）**：先完整复制到新位置，成功后才保存并提示重启生效；旧目录保留不删；复制失败不改当前设置；界面显示来源文档数/体积估算、已复制数量/大小/已用时间与预计剩余时间，并说明复制完成后还要解析、建块、建索引才能检索。
- **拔盘与同步中断保护（S-589）**：移动硬盘/U盘断开、空挂载点或复制中掉盘时标记离线并保留清单与已复制文件，不把空目录当用户删除；重连后按原频率继续。
- **Mac 自动同步调度（S-591）**：应用进程内后台线程按来源频率调用同一把文件锁执行到点同步；退出随应用关闭，不新增端口/常驻服务，NAS 仍用原 cron。
- **启动提速（S-590）**：并行启动 API、旧站、新智能体后再起网关；隔离端口同条件实测 **10.98s → 6.31s**（约 42.5%）。
- **旧壳系统设置补上「分类设置」入口（S-593 / 审计 A-02）**：旧主壳「系统设置 → 知识生产 → 分类设置」可打开同一套分类界面，不用手输 URL。
- **工作目录不可用时全局提醒（S-594 / 审计 A-11）**：旧壳每 60 秒读取状态；目录断开/不可写显示红色横幅、断开原因、重试与去资料目录设置；新目录待重启显示黄色提示；恢复后自动隐藏。
- **界面巡检默认降载（S-592 / S-595）**：新旧壳两份 `audit.py` 默认关 GPU 合成、冻结 CSS 动画并把 `requestAnimationFrame` 限制到约 2 帧/秒；旧壳设置页巡检峰值 CPU 118%，产品壳实测由 641% 降到 86%。
- **文档对齐现状（S-596）**：用户手册与逐功能审计注明当前旧主壳与新产品壳并存、旧入口仍可能可见；手册标题不再停在 2.0.0。

### 已知问题 / 待用户决定

- 主入口保留旧单页壳还是统一新产品壳（审计 A-01 / A-03 / A-06），旧网络采集、旧对话记录、旧「文件上传」的去留；决定前不删入口与数据。
- Windows 安装包/完整验证尚未做（A-10）；真实 WPS、真实模型成稿、真实外部渠道与真实数据验收未在本轮断言（A-13）。本轮界面巡检只覆盖旧壳设置页 1440x900/390x844 与首页拔盘横幅的隔离验证，不冒称全量 UI 全绿。

## [2.0.8] - 2026-12-26

### 改进 / 修复

- macOS 读图 OCR 完整修复（S-194）：为新智能体补齐 PyObjC Vision / Quartz 依赖；DMG 与 FPK 的启动路径都加入安装根目录，读图实现可以找到；macOS 安装器依赖自检同时检查 Vision / Quartz。修复后截图、照片、扫描版 PDF 走 OCR 时不再缺苹果识字组件。
- macOS 应用内自升级同步新智能体的依赖（S-588）：升级前后 `deploy/requirements-agent.txt` 有变化时，安装包归档模式与 git 源码模式都会用新智能体自己的 `runtime/agent-venv` 安装新增依赖，安装失败按已有升级回滚路径处理；因此从旧版直接升级到本版后，不需要重装应用也能补上 OCR 依赖。

## [2.0.7] - 2026-12-26

### 改进 / 修复

- 旧站其它模块（`config_manager`、`llm_client`、`conv_graph`、`fast_compile`、`night_worker`、`insights`、`knot`）的兜底默认模型从已不可用的 `deepseek-v4-flash` 改为当前默认 `deepseek-flash`；配置显式指定或调用时传入的模型仍原样生效，历史注释、`kb-next` 历史夹具与已保存的数据配置不变（W-74 / S-586）。

### 已知问题

- 暂无代码层面未修项；公开历史处置（S-566 B）、旧历史明文密码（S-573）、其它部署历史清洗（S-561）仍待用户决定，不影响本版使用。

## [2.0.6] - 2026-12-26

### 改进 / 修复

- 系统更新（macOS 安装包版）成功后自动清理更早的程序备份：`data/update/backups/` 只保留最近 2 个操作号备份（本次操作备份始终受保护）；失败/回滚路径不清理任何备份，安装期备份与无法识别名称的目录不动（W-72 / S-583）。
- 旧站模型设置预设与默认模型更新为当前可用模型 `deepseek-flash` / `deepseek-v4-pro`：不再带出旧名 `deepseek-v4-flash / deepseek-chat / deepseek-reasoner`；旧站模板默认值与无模型时的测试兜底模型同步改为 `deepseek-flash`（W-73 / S-580）。

### 已知问题

- 旧站其它模块（config_manager、llm_client 等）的兜底默认模型仍是 `deepseek-v4-flash`（S-586，低；产品设置页不受影响）。

## [2.0.5] - 2026-12-26

### 改进 / 修复

- 模型配置页改成大号「选择式」：服务商下拉内置全部 40 个 LangBot LLM 适配器（DeepSeek、OpenAI、Anthropic、Gemini、通义千问、Kimi、智谱、豆包、硅基流动、OpenRouter、Ollama、LM Studio 等 + 自定义），选中即自动带出接口类型与默认地址；只填 API Key（本地模型免 Key）和接口地址/端口，保存后自动读取可选模型，勾选即可添加并设默认；显示名称/接口类型/手工添加收进折叠，旧 worker 投影不再展示，输入框加大到 50px/16px（W-70 / S-584）。
- 写作输入框右侧的「模型设置」由小文本链接改为 34px 高带齿轮图标的明显按钮，窄屏不再隐藏（只隐藏文字）；点击通过 KB_ROOT 正确跳到设置 → 模型；模型列表读取失败时下拉不再变灰禁用（W-71 / S-585）。

### 已知问题

- 旧站模型设置预设里的 DeepSeek 模型清单仍是旧名（S-580；产品设置页不受影响）。
- 反复升级后 `data/update/backups/` 会累积占用磁盘（S-583）。

## [2.0.4] - 2026-12-26

### 修复

- 重启前静态检查跳过安装版 `runtime` 目录（运行时 venv 与第三方依赖），不再把第三方 Python 2 兼容文件误判为语法错误；2.0.2/2.0.3 的「系统更新」在替换程序文件后因此失败并回滚的问题修复（W-69 / S-582）。

### 已知问题

- 旧站模型设置预设里的 DeepSeek 模型清单仍是旧名（S-580；产品设置页不受影响）。

## [2.0.3] - 2026-12-26

### 修复

- 系统更新检查对注释标签改取 peeled 提交：2.0.2 手动安装后同版本仍被误报「有新版 2.0.2 可升级」的问题修复（W-68 / S-581）。

### 已知问题

- 旧站模型设置预设里的 DeepSeek 模型清单仍是旧名（S-580；产品设置页不受影响）。

## [2.0.2] - 2026-12-26

### 修复

- 模型设置只需「选服务商 + 填 API Key + 保存」：Provider 表单默认选 DeepSeek，自动带出名称/接口类型/地址（名称、Requester、Base URL 收进折叠的「高级设置」）；保存后自动读取服务商可用模型，勾选即导入，原先没有默认模型时自动把第一个设为默认；自定义服务商与手动添加模型保留（W-66 / S-579）。
- macOS 安装包版「系统更新」的归档升级不再被程序目录里的悬空符号链接（如 `docs/shots -> ../shots`）卡住：备份/复制清单只收普通文件，升级按流程完成，data/runtime 不动（W-67 / S-578）。

### 已知问题

- 旧站模型设置预设里的 DeepSeek 模型清单仍是旧名（S-580；产品设置页不受影响）。

## [2.0.1] - 2026-12-26

### 修复

**写作主链路与换包一致性**

- 确认前或写后切换技能包（如公文→论文）时，旧的方案/证据/确认卡/产物一并失效并按新包重算，确认卡与实际运行同源；换包后历史不再把旧版产物当当前下载；写后改为审校/修订/润色必须有真实旧稿，不再把请求句当原稿（W-07、W-28、W-29、W-47、W-48、W-51、W-52）。
- 只有确认卡或实际输入变化才切换技能集合（顺序不同不再误触发）；多任务技能包不再取第一个任务覆盖任务类型；访谈历史与轮次上限对齐（W-46、W-48、W-49、W-51）。

**写作状态、恢复与幂等**

- 成稿前失败回到确认卡，不把确认卡当正文归档；写入状态带租约，崩溃/重启/超时可对账恢复，支持取消；请求幂等键让双击、并发、重试只推进一次访谈；旧运行收尾与迟到消息绑定当前运行，不再串写（W-08、W-09、W-10、W-53）。
- 新对话切断旧流并清附件；切换历史失败不预先改会话号；方案失败后前端退出等待、显示错误可重试；断流恢复按真实状态匹配（W-35、W-37、W-38、W-39）。
- 模型/检索/自检失败不再被当作“正常无命中”或“检查通过”；自检分块覆盖全文，坏 JSON 与通过分离，未知严重度按阻断处理（W-20、W-21、W-23、W-24、W-25、W-26、W-32）。

**约束、审校与事实核查**

- 确认前写下的字数、口径、禁止项、时限进入方案、证据、写手与确认卡；本次运行的模型选择贯通后续审校；A5/A6 高强度问题经改稿后逐条闭环，未闭环不交付；长原稿不再 24000 字硬截，结构/数字/差异按全文核对（W-11、W-12、W-13、W-14、W-22）。
- 逐句依据检查、数字按指标跨全部素材句核对、无依据占比口径统一并接入终审；正确标准年代不再误报；跨年 ISO 日期区间正确解析，反序拒绝，时间窗默认严格并显著标注区间外补料（W-15、W-16、W-17、W-18、W-19、W-24）。

**技能安装与目录**

- URL 安装固定已校验 IP（含每跳重定向）防 DNS rebinding；zip 上传与 URL 走同一套安全/许可/脚本/凭据/预算/路径校验；安装来源 URL 落库/审计/响应统一去掉 query 与 fragment（W-01、W-02、W-03）。
- 包内 LICENSE 可识别 SPDX 或如实记录“未识别”；技能排除项（excludes）经安装、目录、组合生效；`skills=null` 保留手工选择、`[]` 才回自动；目录缓存为空时重载真实目录或显式报错；不再把内置种子当成全部目录（W-27、W-33、W-34、W-45）。

**交付与数据边界**

- 合规核查导出 XLSX 时，不可信文本强制文本单元格，不把 `=` 开头内容写成公式；docx/xlsx 失败回退 md/csv 时按真实格式键命名并醒目提示；导出先写唯一临时文件再原子发布（W-30、W-31、W-43）。
- 会话元数据统一单写者；损坏的 `meta_json` 显式告警并拒绝覆盖原值；审计日志按 workspace/instance 隔离并迁移旧行；工具调用审计带上 case_id（W-04、W-05、W-42、W-44）。

**界面、文档与巡检**

- 技能/写作页面留在嵌入壳内（不再 `target=_top` 跳出）；旧六步流水线归档为不可达、只保留现行 A1–A8 与快速通道；检索“发给智能写作”承诺收回、确认卡来源显示、技能目录刷新与失效链接清理逐项对齐（W-36、W-40、W-41、W-50）。
- 2.0 写作 UI 巡检迁到真实 DOM 并纳入门禁（W-40）。
- 旧壳巡检 `tools/ui/shell_check.py` 同步当前壳：9 个入口（含 Wiki知识、对话记录）、当前项独立滑块 `#navIndicator`、系统设置 16 分节、正文 iframe `/agent?embed=1`、390 抽屉宽 300px（W-63 / S-456）；旧主题巡检 `tools/ui/theme_check.py` 同步当前壳：智能写作 iframe `/agent?embed=1` 经网关内部改写、hover 7 项名单、选中态改验 `#navIndicator.show` 对齐、390 文档在嵌入帧 `/agent-settings?embed=1&page=docs` 内点目录树（W-65 / S-449）。

**安全与公开仓库**

- 当前公开树 4 处内网部署地址改为文档保留地址 `192.0.2.18`；仓库敏感扫描的内网 IP 规则不再按路径整体豁免，改为按行内容占位标记放行，并补回归（W-55 / S-567）。
- 仓库敏感扫描新增「正文凭据（账号/值）」规则、占位豁免收窄到命中片段本身（W-58 / S-574）；发布/下载页脚本的仓库根改为跟随脚本位置（W-57 / S-569、S-570）；GitHub 推送脚本的 HTTPS 兜底 `gitc()` 自递归崩溃修复（W-59 / S-572）。
- 公开历史中旧地址、旧凭据仍保留（S-566 B / S-573 待决，未重写、未换密码）。
- 仓库敏感扫描其余 BLOCK 规则的占位豁免收窄到行内容（W-60 / S-575）；SDK e2b 上传发布测试在 macOS `/tmp` 符号链接下的误报修复（只改测试桩，W-61 / S-576）；GitHub 推送脚本新增显式 `--force`（默认仍不强推、未使用，W-62 / S-571）。

### 升级说明

- 本版为 `2.0.0` 的修复修订：不新增服务、端口或数据表；审计日志新增字段并迁移旧行（W-44）。
- 仓库 `git` 提交图（commit-graph 派生缓存）在维护中损坏已重建，`git fsck --full` 恢复 0 错误（W-64 / S-483 复核、S-577；不影响程序运行）。
- 历史技能来源 URL 提供显式前进清洗入口（默认干跑，`--apply` 才写，带备份与审计，可按次回滚）；升级本身不自动改写历史数据（W-54）。
- 测试与门禁（W-65 后，主仓 `9874137a`）：`check.sh` **1451 + 173 passed，rc=0**；隔离实例真浏览器 UI 巡检 **100 页 / FAIL 0**、写作输入条 **10/10**（W-55 之后复跑）、旧壳巡检 `shell_check.py` **55 ok / 0 FAIL**（W-63）、旧主题巡检 `theme_check.py` **137 ok / 0 FAIL**（W-65）；敏感扫描工作区与 `--rev HEAD` 均 **阻断 0 / 提示 2**；版本与发版完整性检查通过。
- 2.0.1 全输入构建演练（04:33，隔离副本）：升版 + README 三处后 `check.sh` **1433 + 173 passed**、完整性 OK；FPK **87,520,462 字节 / 3269 文件**、DMG **57,155,101 字节 / 安装器 2.0.1**，均 rc=0（证据 [release-full-input-rehearsal-20261226.txt](release-full-input-rehearsal-20261226.txt)）。

## [2.0.0] - 2026-12-25

### 新增

- 写作技能自动路由与组合：按“文体 × 领域 × 任务”从目录选 1 个文体包、0~1 个领域包、1 个任务包；给出中文理由、置信度与来源（规则快路径/模型/回退/用户），确认卡可改、确认后冻结，写前可直改、写后可切换重写或按原方案保留。
- 技能资产补齐：13 个既有种子补全任务/领域等元数据；既有写作文种包补齐样例，新增小说、诗歌 2 个文种包；新增写作、修改、审校、润色 4 个任务包与计算机、安全环保、法律财务、电力能源、工程管理 5 个领域包；10 个写作文种包与 5 个领域包各带样例，核心包共 **23 个内置 + 1 个迁入用户技能**。
- 技能获取与验收：对话/设置按名称搜索候选，展示来源、许可、更新时间与简介，确认后按 URL 安装；外部包统一做目录体检、样例、许可、脚本、凭据、路径与大小校验，不可信包不自动安装、脚本不自动执行；支持中文命名、改名与旧名别名。
- 写作四类任务：修改、审校、审校后修订、润色；审校清单由文体基线项与领域专业项组成，按领域包范围检索，缺工具/缺插件给出可操作入口。
- 多技能注入：一次注入文体/领域/任务包，带注入预算、安全边界、运行前目录/revision 快照与写前状态恢复；插件工具可挂写作角色。
- 体验改版：新增“对外介绍/宣传介绍”文种与客户视角五节（是什么、解决什么问题、能带来什么、怎么做到、怎么开始），专属 Word 版式；简单写作走快速通道，正式公文仍走 A1–A8。
- 写作页与设置：多技能候选/确认卡、写前访谈默认 1 轮（最多 3 轮）、压缩的写前助手文字与确认卡、按推荐收尾、修改/审校/润色入口、缺能力提示与技能管理入口。

### 改进

- 写前需求固化 `need_brief`/`task_type`，兼容旧 brief、旧会话与刷新恢复；A1 改口后当轮确定性收尾。
- 同一对外介绍需求对照：确认前用户输入 4 → **2** 条、写前助手文字 5,766 → **947** 字、确认→成稿 160 → **69.4** 秒（390 手机 **76.3** 秒），成稿 1,398 字、客户五节、0 处内部节。
- 版本源统一：`config.py`、kb-next/pyproject、产品/LangBot/kb_core 版本文件、uv.lock、egg-info、内置扩展清单、`UPSTREAM.md` 与 CHANGELOG 全部对齐 **2.0.0**；`test_version_records.py` 纳入校验。

### 修复

- UX/U5 回归修复：改口后多问一轮（S-477）、自然量词“写一个/写一篇……介绍”被当聊天（S-478）、快速通道终审失败后缺一轮修订复核（S-479）、手机完成态顶栏溢出（S-480）。
- 外部技能：Web 对话候选被 `event_reply` 吞掉（S-506）、卸载后重装残留元数据（S-505）、新增种子缺 kbx 索引导致改名/启停失败（S-508）。
- 版本/巡检：内置扩展与 `UPSTREAM.md` 版本漂移（S-474）；2.0 巡检脚本与现行页面选择器不一致（S-507）；并发负载下历史星图就绪偶发超时已复跑确认（S-509，非产品缺陷）。
- 写作链路在真实材料验收中修复 15 项问题（S-490～S-504），含旧 Workflow 第二轮输入迁移、领域包工具误计数、无固定档案文种的门禁、论文/规范体裁回填、arXiv 编号数字误报等；正式公文 A1–A8 节点、角色、门禁与两轮上限未改。

### 说明

- 保留现有数据、现有 22 条技能元数据与 A1–A8 正式公文主链路；未新增服务、端口或数据表。
- 2026-12-25 生产已切到 2.0.0：`kb-next` 由既有每日重启于 06:00 加载，旧站 07:34 重启对齐；T6-3 验证核心、旧站、局域网与飞牛设备入口均为 2.0.0，数据完整性与回退点见 `docs/evidence/kb2/P6/T6-3/`。未推镜像、未打正式包。

### 2.0.0 公开发行（2026-12-25）

- **统一发布源**：从 NAS 生产分支 `personal-1.6.6`（`2a65324b`）取回全部 122 个提交，主线合并提交 `fab32df2`；NAS 生产未改。版本记录、内置扩展、`UPSTREAM.md` 与 CHANGELOG 统一为 **2.0.0**。
- **文档与截图**：README / README.en / 文档中心 / FAQ / 安装说明 / 用户手册 / 说明书 / 技术架构全部更新为 2.0.0；在隔离 2.0.0 演示实例重截 **33 张**本机实拍截图（`desktop page errors: []`），新增写作页技能选择器、24 条技能列表、分类设置与手机写作页；重建用户手册、说明书、技术架构 PDF/DOCX。
- **安装包**：`dist/kb-agent_2.0.0_all.fpk`（约 84 MB，含嵌入模型与内置手册）与 `dist/知识中枢-2.0.0-macOS.dmg`（约 55 MB，x86_64+arm64 通用安装器）；两包由 `v2.0.0` 标签构建。最终字节数、SHA-256、本机实装与公开下载验收见 `docs/HANDOFF.md`、`docs/evidence/install-2.0.0/`。
- **验证**：`kb-next/scripts/check.sh` **1185 + 103 passed**；根仓 unittest 18 项、requirements_closure 95/0、number_consistency、audit_1212、pycheck、版本一致与发版完整性全部通过。
- **公开发行**：Gitee / GitHub 只保留当前 `v2.0.0` 发行版，旧 `v1.6.6` 发行版安装包清理，Git 标签与历史保留（实际发布结果见 HANDOFF）。

## [1.6.6] - 2026-12-23

### 修复

- 文档管理（旧壳嵌入文档页）四个分区统一顶到底：文章管理、目录管理、WPS文档、上传文章切过去后都吃满视口，卡片底部只留 8px。WPS 列表改为卡片内滚动、表头与底部统计固定可见；上传页把剩余高度给上传区，内容超出时页面内部滚动；目录树与目录列表同步铺满。`docs.css` 把贴底规则扩到全部 `.docs-pane`，并用 `.kb-next` 限定只作用于新文档页、避免影响旧壳外壳；查询串升到 `20261223d`。`docs_embed_check.py` 改为按旧壳实际 iframe 尺寸检查四个分区（S-472）。

### 1.6.6 公开发行（2026-12-23）

- **统一发布源**：从 NAS `master`（`090e8116`，已收口并上线 1.6.6）取回 1.6.3~1.6.6 的全部提交，以合并提交 `28a3b58b` 合入主线；版本记录、内置扩展与 `UPSTREAM.md` 同步为 1.6.6。未修改 NAS 生产。
- **本版重点**：文档管理四个分区（文章管理、目录管理、WPS文档、上传文章）统一铺满视口、卡片底部只留 8px；WPS 列表在卡片内滚动并固定底部统计，上传页内部滚动，目录树与目录列表同步铺满。体检脚本修正旧 worker 路径误报；夜间编译把正文过短文档转入永久跳过，清理死信与孤立来源，自动存档心跳不再被误判为过期。1.6.2 的 WPS 云文档接入、分类设置与全面审计 B-01~B-29 继续保留。
- **验证**：`kb-next/scripts/check.sh` 本机 **908 passed + 99 passed**；根仓 unittest 18 项、`requirements_closure` 95/0、`number_consistency`、`audit_1212` 全部通过；`pycheck` 通过；`deploy/check_release_integrity.sh "$PWD" source` 与 `kb_ver.sh --check` 通过（统一 **1.6.6**）。隔离 1.6.6 演示实例重截 33 张页面图（`desktop page errors: []`），另更新 3 张 1.6.6 安装器/空库首屏图，共 **36 张**；README / README.en / 文档中心 / FAQ / 安装说明 / 用户手册 / 说明书 / 技术架构全部改写并重建 PDF、DOCX；旧图册保留为历史链接。
- **安装包（tag `v1.6.6` = `adb895ce76bdc1aedeb7032771342d04fc055d2e`）**：
  - `dist/kb-agent_1.6.6_all.fpk`：**98,300,560 字节**，SHA-256 `3fa070f59f34ba466a7f13ec178e872496c080e36598b7d750288591e34128f3`；`./deploy/build_fpk.sh` rc=0，manifest=1.6.6、service_port=8765，载荷 3,427 文件。
  - `dist/知识中枢-1.6.6-macOS.dmg`：**67,975,930 字节**，SHA-256 `37a904d70b74d55aa24dae33c00fa15c1520d90f44a808c08909c9fdf2e019c3`；`./mac/installer/build.sh` rc=0，`hdiutil verify` checksum VALID，x86_64+arm64 通用安装器 ad-hoc 签名自检通过。
- **本机实装验收**：最终 DMG 原生安装替换 → 六项已就绪 → 首次配置 → 启动；`~/Applications/知识中枢.app` Info=1.6.6，`.kb-release.json`=`version 1.6.6 / tag v1.6.6 / commit adb895ce…`；四组件 8765/8766/8767/8768 正常，8765/8767 `/api/version` 与 8768 `/api/product/status` 均报 1.6.6；真实 Chromium 七入口全部 200、console/pageerror/4xx/5xx 为 0；`/api/v1` 200、`/llms.txt` 200、`/admin` 302、`/mcp` 401；`/api/v1/system/info` 为 oss + marketplace=true + version v1.6.6；`/api/classify/status` 与 `/api/wps/status` 200；安装后 agent-venv 十个关键依赖可导入。证据见 `docs/evidence/install-1.6.6/`。
- **公开发行**：`python3 scripts/kb_release.py` rc=0；GitHub `v1.6.6` id=`494064134`（两附件 uploaded，字节数与 digest 同本地）、Gitee `v1.6.6` id=`1499182`（两附件字节数同本地）；两站旧 `v1.6.2` 发行版已清理（GitHub id=`493761084`、Gitee id=`1497632`），Git 标签与源码历史保留；4 个公开安装包链接实测可下载且总字节数正确。`docs/下载.md` 由脚本生成当前 1.6.6，`kb_download_page.py --check`、`kb_release.py --check-docs` 通过。NAS 生产不改不重启。
- **边界**：本机复用既有 Python/虚拟环境/模型，不是空白 Mac 从零下载；本机为空库且未安装 `kdocs-cli`、无 WPS 授权；未做真实 WPS 云同步、真实模型成稿、真实外部渠道入站/回复或 Space/市场交易验收。

## [1.6.5] - 2026-12-23

### 修复

- 文档管理（旧壳嵌入文档页）：文章列表卡片不再在底部留约 70px 空白。旧壳 `.content` 的 52px 底部内边距改为 0（保留顶部/左右留白），嵌入页底部只留 8px，卡片底边贴近视口；1024 外宽下内嵌页宽 761~900 也启用剩余高度链路，不再留 64px。`docs.css` 查询串升到 `20261223c`；新增 `tools/ui/docs_embed_check.py` 回归检查（S-471）。

## [1.6.4] - 2026-12-23

### 修复

- 正文过短文档不再长期占死信：夜间编译试满次数后转入 `short_skipped` 永久跳过（保留向量检索，源文件内容变化才重试）；清理 6 篇空/测试文件及其索引，`dead_report.py` 与 doctor 的夜间编译死信告警消失（S-468）。
- 清理 1 条 WPS 旧文件名残留的向量来源并重建 BM25；`kb_orphans.py` 复查向量库/知识页/图谱/BM25 均 0 孤立；已下架名单中的测试残留一并清空（S-469）。
- doctor 版本库告警识别自动存档心跳：`data/.kb_snapshot.lock` 90 分钟内更新视为存档 cron 在跑，干净仓库超过 3 小时无提交不再误报；工作区脏时仍按原规则提示（S-470）。

## [1.6.3] - 2026-12-23

### 修复

- 体检脚本 `kb-next/scripts/doctor.py`：kb-next 并入 rag-stack 同仓后旧 worker 根路径误写成 `ROOT.parent/"rag-stack"`，导致 `--brief` 误报「旧 worker 体检 未执行: FileNotFoundError」「旧 worker 心跳 未找到 .conv_sync.heartbeat」；改为默认 `ROOT.parent`（仍可用 `KB_LEGACY_ROOT` 覆盖），两条误报消失，旧 worker 心跳恢复为 OK（S-467）。

## [1.6.2] - 2026-12-23

### 修复

- 知识图谱页（旧壳经网关/局域网入口）：`body.graph-page` 不再把 `.app/.main` 整块刷成深色，顶栏透出深色底变灰的问题消失；顶栏与其它页同为浅色渐变，只有星图/关系图区域保持深色。
- 图谱页左栏收窄到 280 设计宽，图谱说明字号放大（12/10px 按舞台比例补偿）；顶部场景控制（重播/暂停/减少动效/观测侧栏/数据来源）收进左栏竖排控制卡，不再横跨图框与右面板，左栏下半截留白明显减少；控制卡位置在 620px 以上视口由 JS 按当前左栏实际底部动态计算。
- `embed-light.css`/`universe.js` 查询串升到 `20261223a`；旧壳 `content-light.css` 查询串升到 `20261223a`；`tools/ui/nebula_check.py` 增加左栏控制卡不重叠、左栏宽度、旧壳顶栏浅色断言。

### 1.6.2 公开发行（2026-12-23）

- **统一发布源**：从 NAS `master`（`aba8cf7d`，已收口并上线 1.6.2）取回，以 `git merge --no-ff nas-import` 合入 **60 个提交**（合并提交 `e615a654`），包含 1.5.1~1.6.2 的 WPS 文档入口与同步可靠性修复、分类设置、全面审计 B-01~B-29、文档列表铺满视口、知识图谱四档固定图框与左栏重排、知识概览首屏重排、侧栏主入口/选中态区分。合并冲突 4 文件：`docs/README.md` 保留主线完整导航并同步 1.6.2；内置扩展 `extensions.json` 与 `UPSTREAM.md` 版本取 1.6.2；`test_gateway.py` 保留 X-KB-Shell 写保护测试。未修改 NAS 生产。
- **本版重点**：WPS 云端文字现在有完整的后台授权/定时增量同步 → `WPSDCS` → 文档管理「WPS文档」入口 → 同一入库/检索/知识页/图谱流水线；目录列举失败不再误删清册、失败或空正文保留旧文件、重名不重复覆盖、中文长文件名按字节截断。新增「分类设置」（快速聚类 / AI 精分、草稿改名/恢复、应用、回滚、体检）；文档管理列表按剩余视口铺满，图谱四档固定图框、左栏控制卡与浅色顶栏，知识概览首屏重排、侧栏区分主入口与选中态。
- **验证**：`kb-next/scripts/check.sh` 本机 **908 passed + 99 passed，EXIT=0**；根仓 18 tests OK、`requirements_closure` **95 通过 / 0 失败**、`pycheck` **225 文件 OK**；版本源一致 1.6.2；`deploy/check_release_integrity.sh` source OK；`secret_scan` 阻断 0。隔离 1.6.2 演示库重截 **33 张页面图**（`desktop page errors: []`），另有 3 张 1.6.2 安装器/空库首屏，图册 `docs/界面一览-1.6.2.md` 共 **36 张**；README / README.en / 文档中心 / 用户手册 / 产品说明书 / 技术架构 / FAQ / 安装说明已改写并同步 WPS、分类与界面变化，重建用户手册/说明书/技术架构 PDF 与 DOCX。
- **安装包（tag `v1.6.2` = `0a82d57a82cdd303c7fa0997ba962c9aa6a8cdbc`）**：
  - `dist/kb-agent_1.6.2_all.fpk`：**98,291,869 字节**，SHA-256 `a8848ba26a8b5d52cf150ae8ee3363f335e3758f43f93dc11763b3a7bcf32940`；`./deploy/build_fpk.sh` rc=0，manifest=1.6.2、service_port=8765，载荷 3,403 文件。
  - `dist/知识中枢-1.6.2-macOS.dmg`：**66,870,360 字节**，SHA-256 `9c53a7708cbca98bfbf6f21f53bda20101b921e32fe2d216d17f37b18d65a8d5`；`./mac/installer/build.sh` rc=0，`hdiutil verify` CRC 有效，x86_64+arm64 通用安装器签名自检通过。
- **本机实装验收**：最终 DMG 原生安装替换 → 六项已就绪 → 首次配置 → 启动；`~/Applications/知识中枢.app` Info=1.6.2，`.kb-release.json`=`version 1.6.2 / tag v1.6.2 / commit 0a82d57a…`；四组件 8765/8766/8767/8768 正常，8765 `/api/version`、8767 `/api/version`、8768 `/api/product/status` 均 1.6.2；浏览器检查 7 个入口全部 200、console/pageerror/4xx/5xx 为 0；`/api/v1` 200、`/llms.txt` 200、`/admin` 302、`/mcp` 401；`/api/v1/system/info` 为 oss + marketplace=true；`/api/classify/status` 200、`/api/wps/status` 200；安装后 agent-venv 10 类渠道/依赖可导入。证据见 `docs/evidence/install-1.6.2/`。
- **边界**：演示机未安装 `kdocs-cli`、没有 WPS 授权，截图如实显示「组件未安装」和空 WPS 文档列表；未做真实 WPS 云同步、真实外部渠道入站、真实模型成稿或 Space/市场交易验收。新增分类设置是手动一键分类，自动目录/规则机制、关系层与夜批自动重分类未包含在本版。NAS 生产不改不重启。

## [1.6.1] - 2026-12-23

### 修复

- 文档管理「文章管理」页：内容框改为按剩余视口铺满，桌面端不再用 `100dvh-392px` 猜高度，页面滚到底后卡片下方大片留白消失；页头压缩为标题+单行说明，1024 宽度下分区标题不再占两行。
- 修复 1280/1024 宽度下被隐藏列（类型/大小/时间）的 0 宽单元格把行高从 65px 撑到 92px 的问题；状态筛单行横滑、不被压缩折行，1024/1440 首屏可见文章行数明显增加。
- `tools/ui/docs_check.py` 增加 1440/1024 的「内容框到底、行高、首屏行数」断言；`docs.css` 资源查询串升到 20261223a。

## [1.6.0] - 2026-12-23

### 修复

- 审计 B-01~B-29：清理 kb-next check.sh 范围内全部 ruff 错误；新增 1.6.0 版本收口并把内置扩展/UPSTREAM 记录从 1.3.0 同步到 1.6.0；移除 docs/README 失效的镜像链接。
- 测试隔离与数据：上传测试不再向生产知识库写假文档并清理 2 条孤儿向量来源；pytest 固定 LANGBOT_DATA_ROOT；稳定性用例掉线窗口跨午夜不再假失败；无 FPK 时安装包用例跳过。
- 旧站：文档管理状态筛选列出待解析的 pending 文件；对话记录失败自动重试、增加重试按钮与并发序号保护；主题巡检对齐 1.5.2+ 深夜蓝选中态。
- 夜间编译：失败名单改为只按已编译成功摘除，12 篇 short 文档累计 3 次后进入死信，不再每 20 秒空转。
- WPS 同步：目录列举失败不再当远端删除；失败/空正文保留旧 target 不生成重复副本；中文长文件名按 UTF-8 字节截断；页面显示实际可达的 webhook 前缀。
- 分类设置：回滚历史可连续往返；后台写草稿加锁；apply 锁内校验版本并防双击；残留 running 识别为中断；批量改名全有或全无；摘要加载按来源下推前 5 块。
- 安全与 LangBot 对接：网关为 /api/product 写接口强制 X-KB-Shell；新壳文档上传解除 30MB 全局请求上限；/mcp 暴露 6 个知识库只读工具；下线无映射的插件知识向量/解析器能力与组件；配置全局 API Key 并保留 config 密钥；扩展许可改为 SPDX 白名单；渠道白名单展示复用别名回退。

## [1.5.4] - 2026-12-23

### 界面

- 知识图谱四档（总览 / 图谱 / 文档 / 对话）共用同一块固定图框：1440×900 设计坐标下固定在 344,150、730×580，居中略偏上；切换页签时只有框内星图/关系/文档内容移动，黑框位置、大小、圆角不再变化。
- 图框黑色改由固定底色承载（.space 背景 + 固定 clip-path），不再跟随相机缩放的画布变形；标题/说明统一放到左侧信息列（三档同一左/上位置），右侧信息列固定为关系详情（图谱/对话）或观测侧栏（总览/文档），图框不被面板遮挡。
- 同步放大文档星团相机的左右留边，避免文档卡片贴边被裁；更新 nebula_check.py 为固定图框断言，并新增四档图框一致校验。

## [1.5.3] - 2026-12-22

### 界面

- 知识概览首屏再平衡：把「系统体检」移到标题右侧，右上不再留大片空白；「入库进度」深色卡改为通栏横向两栏（左列标题+百分比、右列进度与编译状态），高度从 288px 压到 156px，下面四格数字上移约 136px、首屏可见知识资产与主题卡。
- 768px 及以上采用「标题+体检并排 / 入库卡通栏」，手机仍按「标题 → 入库 → 体检」叠放；320–1920 共 13 档宽度无横向溢出。
- 同步更新 tools/ui/dash_check.py：断言改为新布局（标题与体检并排、入库卡通栏压扁、768/1024 两栏），并等待知识编译行数据就绪。

## [1.5.2] - 2026-12-22

### 界面

- 左侧菜单区分「入口」与「当前页」：智能写作主入口改为浅蓝并带流动光效与呼吸阴影，始终表示可点；其余菜单只有当前选中项是深藏青色，点击后深色滑块跟随切换，一次只亮一个。旧站与 kb-next 两套外壳同步调整，并尊重系统「减少动态效果」设置。
- 同步更新 tools/ui/shell_check.py：选中态断言改为深色选中，设置分区标签按当前 14 个（含 WPS、分类设置）校验。

## [1.5.1] - 2026-12-22

### 新增

- 文档管理新增「WPS文档」分区（位于目录管理与上传文章之间）：只有后台启用 WPS 云文档同步后才显示，未启用时隐藏；显示同步连接/自动同步/上次同步状态，支持立即同步、跳转 WPS 同步设置、打开使用说明，并列出 WPSDCS 目录下同步回来的文档（可搜索、加载更多）。
- 修复文章表在固定布局下隐藏列仍占走自动列宽导致表尾留白（1440/1024 曾留 270/351px）。

## [1.5.0] - 2026-12-22

### 审计缺陷修复（2026-12-22 审计，A-02~A-51、Q-127）

- **安全与数据完整性**：A-01/A-23 文档删除与重处理改用 `safe_abs`，拒绝反斜杠/越界路径；A-04 上传请求上限 4096MB、单文件 1024MB 统一（低配自动夹紧）；A-50 长文档入库默认不再截断到 70 块，生产已重索引剩余 0 篇；A-51 WPS 首轮 `.docm`/`.rtf` 改标 skipped、`.doc` 回退 plain、PDF 抽取失败标 skipped；A-28 上传旧版本移入隐藏 `.upload-history/`（每目标保留 5 份），旧 `.old.*` 从列表隐藏。
- **LangBot / 渠道 / 扩展**：A-02/A-11 平台键与白名单归一（35 个适配器 0 失配，wecombot 与 wecom 隔离）；A-05/A-06 插件与工作流 knowledge 能力接回 `kb_core` 检索；A-07 恢复 MCP、40+ 个 `/api/v1` 控制组、`/admin`、marketplace、cloud/Space 与网关转发（唯一替换自带 RAG）；A-15 扩展允许 SDK 8 类组件；A-41 技能下载 URL 校验公网地址并逐跳校验重定向；A-49 补插件 SPDX 许可政策并统一目录/API/页面/README 口径；A-37 校正版本记录与内置技能/扩展口径；A-38 移除旧 LocalAgent 源码副本与测试 sys.path 注入；A-39 清理 RAG 残留配置（保留旧表/迁移）；A-48 wheel 补齐 `builtin/`、`LICENSES/`、`THIRD-PARTY-NOTICES.md`；A-08 声明并安装 `beautifulsoup4` / `pynacl`。
- **WPS 同步与设置**：A-03 检查点保留未处理条目与 `failed_ts`（限流后不再丢文件）；A-10 目标路径冲突/改名不再覆盖；A-09 四个写接口统一写守卫并落设置审计；A-27 字符串布尔严格解析（`"false"` 真正关闭，非法值 400）；A-42 授权链接仅放行 https 并加 `rel="noopener noreferrer"`；A-44 分页重复 `next_page_token` 终止并修正共享盘子目录 `drive_id`。
- **界面与前端**：A-16 `[hidden]` 显示修复（WPS 按钮/二维码）；A-17 轮询失败指数退避与 10s 超时；A-29 轮询不覆盖未保存表单；A-30 请求中禁用按钮、unavailable 禁用连接；A-31 状态/时间字段转义；A-32 内联事件参数改 `data-*`/`jarg`；A-33 写作进度文本去重复转义；A-36 旧壳巡检脚本更新到 1.3 壳并修手机菜单不可见与写作 iframe 底色；S-459 文章表长文件名不再撑破操作列。
- **后端与运维**：A-13 网关解码 chunked 请求体、502 长度按实际 body；A-14 备份 SQLite 在线备份 + 归档/manifest 同源；A-12 移植 `compact_db` 并修复 `optimize()`；A-18~A-22 旧站配置/路径跟随 `RAG_*`、上传目录拒绝代码/配置目录、空输出目录不再落 cwd；A-20 入库尾部窗口不再丢上传；A-24 测试根始终由 `KB_TEST_ROOT` 派生；A-25/A-26/A-46 会话对外过滤 `writing_prep`、`run_end` 按 outcome 报状态、并发 SSE 以存储为准合并写；A-47 规格细化正确 await 模型端口（S-424）；A-45 设置/白名单读写加锁；A-35 更新四个旧测试 5 项过时断言；A-34 deploy/diag 移除已删旧通道引用；A-40 刷新路由地图并让门禁核对；A-43 重建用户手册 PDF 并补 README 链接；Q-127 新增 `docs/升级渠道与边界.md`，写明应用中心包无 `.git` 不自升级与可用入口。

### 验收

- 用户 2026-12-22 19:45 回复「我只能验收通过」，A-02~A-51、Q-127 共 50 项统一验收关闭（见 `docs/audit/2026-12-22-bug-ledger.md`）。
- 收口前全量回归：kb-next `tests/product + tests/native_agent` **882 passed**、`tests/kb_core + tests/legacy` **99 passed**，compileall/ruff/no_flask/no_cloud 通过；旧站 `pycheck` **223 个文件 OK**、26 个相关脚本 25 个 rc=0（`test_t39` 2 项为 `dist/` 无 FPK 的预期环境失败）；界面 `tools/ui/audit.py` 全量 **`== FAIL: 0 ==`**。证据 `docs/evidence/audit-fix-20261222/acceptance-sweep-20261222-1935.txt`。

### 1.5.0 公开发行（2026-12-22）

- **统一发布源**：NAS `master` 于 `a6528e29` 收口并上线 1.5.0；主线以 `git merge --no-ff nas-import`（合并提交 `92014dc8`）合入 63 个提交，保留 macOS 安装包版自升级说明与浅色桌面壳，采用 NAS 的 1.5.0 配置。合并只含已验收的审计修复，未修改 NAS 生产。
- **本版功能**：审计 A-02~A-51、Q-127 共 50 项修复收口；安全与数据完整性、WPS 同步、设置与写作并发、插件/工作流知识能力、网关转发、备份与上传边界均更新；恢复 LangBot 原生 MCP、40+ 个 `/api/v1` 控制组、市场与云/Space 接线，仍只把自带知识库/RAG 换成知识中枢。1.3.0 的文档管理三入口、知识图谱四视图、WPS 文字同步、35 个原生适配器与中文界面保留。
- **文档与截图全量更新**：README / README.en / docs/README / 用户手册 / 产品说明书 / 技术架构 / FAQ / 安装说明和 35 张当前界面截图按 1.5.0 重做；`docs/界面一览-1.5.0.md` 为当前图册，旧的 1.3.0 链接保留迁移提示。
- **验证**：本机 `kb-next/scripts/check.sh` **882 passed + 99 passed，EXIT=0**（含 macOS 临时传输根和版本记录适配）；根测试 18 项通过；`tools/pycheck.py` **225 文件 OK**；`deploy/check_release_integrity.sh` source OK。
- **安装器依赖闭环**：按合入后的 `kb-next/uv.lock` 重新导出 `deploy/requirements-agent.txt`，补齐 `beautifulsoup4`、`pynacl` 与 35 个原生渠道运行库；macOS 依赖探针同步检查这些组件，旧 1.3.0 安装升级时会重装缺失依赖，不再把旧环境误判为已齐全。
- **安装包**：`kb-agent_1.5.0_all.fpk` **97,588,971 字节**，SHA-256 `17f8cec51615f9ad8738f00cda783d497084e2ba094d91b10724bdbdea09b530`；`知识中枢-1.5.0-macOS.dmg` **63,986,518 字节**，SHA-256 `eaefca2733f5a4276c9718456fba48ccd880709a2f42e63e647498c662ff5fe7`。本机原生安装、启动、依赖补齐与浏览器验收证据见 `docs/evidence/install-1.5.0/`；Gitee/GitHub 只保留 v1.5.0（Git 标签与历史保留）。
- **边界**：WPS 同步需要本机 `kdocs-cli` 与有效授权；真实外部渠道需要平台凭据与回调；LangBot 原生 Space / 市场 / 遥测属可选外部能力，未做真实云端交易验收；本机演示库截图不含生产库私人内容。

## [1.3.0] - 2026-12-22

### 知识图谱

- **浅色外壳 + 深色图卡**：总览、图谱、文档/文档星团统一为浅色页面与同一张深色图卡；顶栏、标签、标题说明、右侧面板、观测侧栏和手机列表浅色，只有星图/关系图区域保留深色；独立打开 `/nebula/universe/` 仍保持原深空页。
- **关系有方向、点节点多向联动**：关系图绘制有向箭头，点/搜节点进入只含直接邻居的聚焦网络，右侧按「它指向 / 指向它 / 双向关联」分组，关系类型可筛选，「全图」还原整张网络和筛选。
- **缩放、平移与自动巡航**：总览/图谱/文档都有 `− / 100% / + / 适应` 和「巡航」入口；支持滚轮、按钮、桌面拖拽、手机单指平移/双指捏合；放大后按视口和度数增加标签（LOD）；首次进入自动巡航（全图 → 3 个不同类型枢纽 → 全图，约 31 秒一轮），拖动/滚轮/触摸/点节点/缩放/筛选等立即接管；暂停、减少动效、系统 `prefers-reduced-motion` 均会停止或拒绝巡航。
- **所有调页签都生效**：总览、文档星团也不只是深色静态画面，切入即自动巡航；手机上三张图的图下工具条都可见；「对话」页签保留对话类型筛选并在筛选内巡航。
- **修复回切卡镜（S-454）**：关系图自动巡航到 215% 后切到总览/文档再切回，之前会留在 215% 且巡航不再启动；现在进入任一视图重置相机，回关系图恢复 100% 并重新巡航。该问题由用户 07:05 复核反馈后复现、修复并补自动断言。
- **真实入口**：`kb-next-gw` 将 `/nebula`、`/nebula/*`、`/api/nebula*` 交给新核心；LAN 与飞牛子路径入口都加载新版关系图，而不是旧 `static/universe`。

### 验收与验证

- 用户 2026-12-22 验收通过图谱改版，并在确认面板选择按 **1.2 → 1.3** 收口。
- 核心直连：`nebula_check` **217 ok / 0 FAIL**；`graph_touch_check` **20 ok / 0 FAIL**。
- 真实 LAN 入口：星图专测 **36 ok**、主巡检 3 档 **79 ok**、触控 **20 ok**，全部 0 FAIL。
- 全量 `audit.py` **17 档 × 8 页 FAIL: 0**；`check.sh` **820 + 73 passed**；`pycheck` **202 文件 OK**。
- 生产四个服务 active，App Center running；核心/旧站/LAN `/api/about` 均为 **1.3.0**。

### 说明

- 版本收口不新增功能；`1.3.0` 对应图谱代码 `c7e2c9f`，本版只同步版本源与 CHANGELOG。
- 未推 Gitee/GitHub 镜像，未打 FPK/正式包；安装包由发布环节负责。
- 图谱验证证据：`kb-next/docs/evidence/step-26/`、`kb-next/docs/evidence/step-26/all-views/`；台账 S-448–S-454。

### 1.3.0 公开发行（2026-12-22）

- **统一发布源**：Mac 发布线从 NAS 合入 1.1.0–1.3.0 及之后已提交的更新（98 个提交，合并提交 `272f1ae3`），保留 macOS 1.0.1 的浅色窗口与网关样式修复；`config.py`、`kb-next` 版本源、`uv.lock` 与 CHANGELOG 统一到 **1.3.0**。
- **本版功能**：文章管理 / 目录管理 / 上传文章三入口；知识图谱浅色外壳 + 深色图卡、四视图、有向关系、聚焦/方向分组/关系筛选、缩放/平移/双指/适应/自动巡航/LOD/减少动效；WPS 云文档文字持续同步；LangBot 原生 35 个适配器目录、Slack 快速配置、插件 Webhook、渠道平台键修复；技能/角色/工具中文界面；系统设置 16 个分节。
- **安全与数据修复（随 1.3.0 公开源合入，NAS 侧待验收状态不改成已验收）**：文档删除/重处理安全路径解析、WPS 检查点与大文件不截断、上传请求上限统一、WPS 写守卫、路径冲突不覆盖、chunked 网关请求与 502 长度、渠道平台键/白名单隔离、索引碎片整理等；详见 `docs/audit/2026-12-22-bug-ledger.md`。
- **文档与截图全量重做**：README / README.en / docs/README / 用户手册 / 产品说明书 / 技术架构 / FAQ / 安装说明按 1.3.0 更新；35 张真实界面截图全部重新截取（1.3.0 本机演示库，2026-12-22），完整图册 `docs/界面一览-1.3.0.md`。
- **安装包**：`kb-agent_1.3.0_all.fpk`（95,139,119 字节；SHA-256 `4234bb2a999b0e87549a21a4dc8de03989d6c91f90185ca80fd63e40e6e116bb`）与 `知识中枢-1.3.0-macOS.dmg`（61,830,954 字节；SHA-256 `fc81b065fe0ef681cbb40fd06cd724dc4a25b419c149a6c758b8966a24b128a3`）；本机安装、启动与浏览器验收证据见 `docs/evidence/install-1.3.0/`。两站发行版只保留 v1.3.0，旧 v1.0.1 安装包清理（Git 标签与历史保留）。
- **边界**：1.3.0 发布不改变 NAS 生产；后续 1.5.0 由 NAS 完成剩余审计修复后另行同步发布。WPS 同步需要本机 `kdocs-cli` 和有效授权；真实外部渠道需要平台凭据；本机演示库截图不包含生产库私人内容。

## [1.2.0] - 2026-12-22

### 文档管理

- **文章、目录、上传三个独立入口**：顶部改为「文章管理 / 目录管理 / 上传文章」。文章管理负责查找、改名、移动、删除、下架恢复与重处理；目录管理负责新建、改名、移动、删除空目录；上传目标、选择文件、上传整个文件夹、拖拽区和入库来源面板移到上传页，文章页/目录页不再混入上传控件。外层菜单名仍为「文档管理」，内层「文章管理」是不同层级概念。
- **上传目标和来源明确**：上传目标可切换目录/根目录；上传整个文件夹时可选择保留或铺开文件夹名；支持 NAS 目录来源（新增/编辑/删除/浏览/扫描/真实入库进度）和对话助手资料文件夹；移动、新建、改名都写明落点。页面与接口不写死内网/本机地址，远程入口经同源和 `X-Forwarded-Prefix` 工作。
- **远程入口与生产切换**：旧站「文档管理」改为同源 iframe 加载新壳文档页；新壳文档接口以 `X-KB-Shell: 1` 与旧站设置页区分；保留旧文件管理器和回退备份。

### 修复

- **S-443 / S-444**：文档页行内操作按钮与来源面板内联按钮缺少事件委托/未挂 `window`，点击无反应；已统一委托并挂载，目录/文章/来源操作可用。
- **S-445**：手机上传进度面板遮住删除确认弹窗；弹窗 z-index 提到上传面板之上。
- **S-446**：文章、目录、上传混在一起；拆成三个入口并清掉重复控件。
- **S-447**：慢网下旧 `/api/fs/list` 响应会把已关闭的上传目标/移动目录弹窗重新顶开，移动确认也可能按旧目录执行；新增 `modalReq` 序号丢弃过期响应、目标立即显示中文路径、加载中禁用确认，并加 5 项慢网断言。
- 上传目标/移动目录中文路径不再双重编码；页面统一称「对话助手」。

### 验收与验证

- 用户 2026-12-22 验收通过文档管理，并确认按既定顺序收口 **1.2 → 1.3**。
- 生产 `docs_check.py` **63 项 ok / DOCS: OK**；全量 `audit.py` **17 档 × 8 页 FAIL: 0**；`check.sh` **820 + 73 passed**；`pycheck` **202 文件 OK**；四个服务 active。
- 验证证据：`kb-next/docs/evidence/step-24/`、`kb-next/docs/evidence/step-26/all-views/`、`docs/ISSUES.md` S-443–S-447。

### 说明

- 文章正文仍不可编辑；解析/OCR/向量入库/知识编译继续由旧 worker 负责，不新建队列或服务。
- 本轮只做版本收口与回归，不新增功能、不推镜像、不打 FPK/正式包；安装包由发布环节负责。

## [1.1.0] - 2026-12-21

### 新增

- **技能、插件、角色显示全部中文**：新增 `labels.py` 统一提供工具、角色、运行/写作状态、失败阶段、交付物、技能来源与类型、插件组件的中文显示名；`/api/skills`、`/api/product/settings/workflow`、`/api/product/settings/extensions`、`/api/product/settings/chat-agent` 增加 `*_label`/`tool_labels` 等只读字段，底层英文 ID、保存值与提示词中的工具名保持不变。设置页的角色卡、对话助手工具、技能/插件列表与写作页的工具调用、角色进度、输出类型改为中文显示；内置技能“写作需求访谈（Grill Me）”改为“写作需求访谈”，扩展目录与插件显示名改中文（内部 ID 不变）。
- **恢复 LangBot 原生多渠道接入**：渠道目录改为 QQ `qqofficial-omni`、企业微信自建应用 `wecom-omni`、企业微信智能机器人 `wecombot-omni`、钉钉 `dingtalk-omni`、飞书 `lark-omni`；按适配器 manifest 动态生成配置表单（必填、默认值、条件显示、下拉/开关），通过 LangBot `bot_service` 创建、更新、启停并绑定产品路由 Workflow；密钥不回显、留空保留原值，启用失败自动回滚为停用。微信 iLink 扫码与单轮询者保护原样保留。
- **运行时依赖补齐**：新增 `lark-oapi`、`dingtalk-stream`、`pycryptodome`，开发 venv 已安装并验证五个原生适配器可导入；`websockets` 按 `lark-oapi` 约束降到 15.x。

### 说明

- **无公网回调的边界**：QQ、钉钉、飞书默认 WebSocket/Stream 长连接；企业微信自建应用只支持 Webhook，本机未挂载 `/bots/<uuid>` 公网回调入口，1.1 只能保存配置并在页面如实提示；企业微信智能机器人默认长连接，作为无公网时的企业微信选项。QQ/钉钉/飞书/企业微信真实凭据由用户提供后再做真实入站与回复验收，不伪造成功。
- **验证**：`kb-next/scripts/check.sh` 789 + 62 passed，EXIT=0；ruff、compileall、check_no_flask、check_no_cloud 通过；新增渠道目录、密钥保护、必填校验、启用回滚测试；`node --check` 通过。`deploy/check_release_integrity.sh . source` OK；发布门禁 18 passed。
- **生产上线（2026-12-21 15:51）**：用户确认四组件范围后，生产 venv 安装 `lark-oapi 1.9.0`/`dingtalk-stream 0.24.3`/`pycryptodome 4.8.0`/`websockets 15.0.1`，重启 `kb-next`/`kb-next-gw`/`kb-app-legacy`/`kb-api`；四组件 `/api/about` 均为 **1.1.0**，原微信渠道保持 `running`；`/api/product/settings/channels` 返回 6 个平台且依赖错误为空。备份与完整证据见 `kb-next/docs/evidence/step-23/production-1.1/`。
- **UI 巡检**：`audit.py --quick` 末行 `== FAIL: 0 ==`；`audit.py` 全量 17 档 × 8 页末行 `== FAIL: 0 ==`；`matrix.py` 五宽度 × 八页 + 12 个设置页签末行 `== 有问题的页面/视口: 0 ==`。同时修复巡检脚本对旧菜单/旧 iframe/旧设置分节的过期引用（S-434/S-435）。

## [1.0.1] - 2026-12-21

### 修复

- **macOS DMG 安装验收修复（S-459）**：`知识中枢-1.0.0-macOS.dmg` 在本机实际安装启动后，主站和 `/writing` 经 8765 网关请求 `static/ui-v2/agent-round2.css` 被转给旧站，返回 HTML 404，浏览器因严格 MIME 拒绝加载并退回旧样式。网关白名单补上该资源，补回归测试；重新构建 **1.0.1** 两包并复测。
- **macOS 原生顶部栏统一为浅色（S-460）**：用户实测指出标题栏仍是旧版黑条，与浅色界面割裂。桌面壳 `AppShell` 改为浅色 `aqua` 外观、透明标题栏、暖白底 `#F8F6F2`；启动/权限/错误提示页同步为浅色；发版完整性门禁禁止 `darkAqua` 回退。
- **安装验收记录**：本机从已发布 1.0.0 DMG 的安装器完成安装（保留原配置与数据），生成 `知识中枢.app` 1.0.0；同时暴露并复现 S-459。修复版 1.0.1 经 DMG 安装、启动、真实浏览器与接口复测后发布。

### 安装包

- `kb-agent_1.0.1_all.fpk`：90,322,322 字节；SHA-256 `e91d5e44a45c209ab6f93e8f0e639a5ca6cefc29895ee5ab882f2a419c51b458`。
- `知识中枢-1.0.1-macOS.dmg`：61,655,155 字节；SHA-256 `f4454ac9c78891e394361864793b3e3b742c93858451e43701f170f15a26c37c`。
- 构建源与标签 `v1.0.1` = `83750b47a38837a9997ce66f3bbcb77d379d9175`；本地安装与浏览器验收见 `docs/evidence/install-1.0.1/`。


## [1.0.0] - 2026-12-21

### 合并定版

- **一个完整版本**：旧版知识中枢（旧站/API）、智能体 `kb-next/`、混合网关并入同一条发布线；生产旧站、KB API、智能体与网关统一对外 **1.0.0**。用户 2026-12-21 确认：合并后的生产版就是标准 1.0，后续在 1.0.0 基础上迭代，不再使用 0.0.x 口径。
- **生产切路径**：生产 `kb-next`/`kb-next-gw` 切到 `rag-stack/kb-next` 合并源码并重启（提交 `0ea5309`）；旧站 `kb-app-legacy`、`kb-api` 同步到同一版本号。
- **版本工具统一**：`scripts/kb_ver.sh` 现在同时更新并校验旧站 `config.py`、`kb-next` 的 `pyproject.toml`/`PRODUCT_VERSION`/包版本/`uv.lock`/`knowledgehub.egg-info`、CHANGELOG 顶部；不再只改单个版本源，避免“旧站 1.0、智能体 0.0”式漂移。

### 公开发行

- 由 Mac 发布线从 NAS 1.0.0 取回合并，生成 `kb-agent_1.0.0_all.fpk` 与 `知识中枢-1.0.0-macOS.dmg`；Gitee 与 GitHub 只保留 `v1.0.0` 两个包，旧版发行版与安装包清理（Git 标签、源码历史与 CHANGELOG 保留）。
- 构建源 `efeb2040`（`v1.0.0` 标签）：`kb-agent_1.0.0_all.fpk` 90,320,117 字节 SHA-256 `9b57610e840111ad9d5736408b61c44ce9661012a0f8f031c3be0a55a8102e05`；`知识中枢-1.0.0-macOS.dmg` 60,903,920 字节 SHA-256 `215dd83773fb88baf30e640656a24809349f6b4e7d38317de9722efa97680132`。

### 智能写作第二轮

- **真实成稿 5/5**：通知、请示、报告、工作方案、会议纪要在生产真实模型链路全部终审通过，每份 5 个交付物；通知/请示/报告/会议纪要版式自动校验通过，工作方案普通版式由 A8 通过。
- **界面与流水线**：写作页 8 角色流水线、当前步/完成态/未通过态、5 个交付物清单与历史回放；62 项浏览器巡检（6 态 × 5 宽度 × 独立/嵌入 + 2 条真实发送路径）通过，`audit --quick` FAIL 0。
- **缺陷修复**：S-421 确认按钮时机、S-422 并发双审运行时、S-423 终审失败不假通过、S-425 数据根测试夹具、S-428 写前提示词越权定表格/替换技术路线/内部口径；`check.sh` 781+62 EXIT=0。

### 文档与说明

- README 补上技术路线：**RAG + LLM Wiki 双层**（原文层出证据、结论层出知识页），以及入库/检索/沉淀/交付四条链。
- README 补「支持的环境」：飞牛 fnOS（fpk / Docker / 源码，长期在跑）、macOS 13+（DMG / 源码）、Linux（Docker / install.sh）、Windows（规划中），并给出实测的 CPU/内存/磁盘要求。
- 新增 [docs/faq.md](docs/faq.md)：按症状查的常见问题（搜不到、Office 进不来、OCR 排队、模型连不上、端口占用、内存涨、知识页没生成、备份升级、怎么彻底删）。

### 下一步

- **文档管理**：用户明确这是下一项最重要的工作，在 1.0.0 基础上开展。

### 已知非阻断

- 5 份成稿有若干 A8 `warn`（如通知约 589/800 字、方案约 1500/1000 字；部分部门名称、依据文号、春节假期假设待核），没有 fail、没有编造；详见 `kb-next/docs/evidence/step-22/production-22c/README.md`。
- 隔离开发环境的模型偶发 500（S-426）未定位；生产直连不受影响。安装包由发布环节在合并定版后重打，旧版发行包清理。

## [0.0.113] - 2026-12-21

### 智能写作第二轮（并入 NAS 侧 0.0.111 之后的 22 个提交）

- 22A：标题/文件名兜底修复（S-415）——任务原话带“发给各生产单位：…”时不再把补充从句拼进标题，全角冒号不再截断输出路径。
- 22B：A5/A6 并发盲审，工作流升级 v3（`product.writing.review.parallel`），两路并发、输入互不引用对方结论。
- 22D/22F：写作页 8 角色流水线、当前步/剩余/完成态、失败态、5 个输出物下载与历史回放；六态 × 五档宽度的 62 项页面检查通过（console error 0）。
- S-421 / S-422 / S-423 / S-425 修复：确认按钮只在 `awaiting_confirm` 出现；并发双审补齐 Workflow runtime；终审未通过不再显示“全部完成”；数据根冒烟不再依赖外部 dev 目录。
- 22C 真实成稿 5 类中完成 1 类（通知）；其余 4 类在 NAS 隔离 dev 环境模型请求间歇 500，登记为 S-426 待后续处理。

### 清理

- 删除旧智能体（`agent/`、`writing_v2/`、`channels/`、旧技能与写作模板、旧路由与旧测试），写作统一走 `kb-next`；旧站页面、知识库、模型与数据保留。
- 删除过程截图 558 张、构建缓存与无关文件；`docs/HANDOFF.md` 记录清理清单与体积变化。
- `tools/pycheck.py` 只检查旧站代码，kb-next 由自己的 `scripts/check.sh` 检查。

### 发版

- 两站发行版改为**保留最新两个版本**（当前主线 + 上一版）；`scripts/kb_release.py` 只在当前版两包齐全后清理更旧的发行版，`scripts/kb_download_page.py` 生成“最新版 + 上一版”两张表。
- 下载页、README / README.en / docs/README 与 `docs/下载.md` 的保留策略说明同步改为“保留最新两个版本”。

## [0.0.112] - 2026-12-21

### 安装与升级修复

- **DMG 覆盖升级后版本标记仍停留在旧版**：安装器复制了新程序并刷新了启动器，
  但没写 `.kb-release.json`，导致 `/api/version` 的 commit 仍是旧值，更新检查还会把
  同版本误判为“有更新”。现在构建把该版本标签的提交号编入安装器；安装/升级/重建
  启动器时原子写入版本、tag、commit 与安装时间。
- **macOS 旧站依赖漏掉 scipy**：`nebula_layout` 导入 `scipy` 失败，图谱坐标预计算退回
  较慢的前端布局。旧站依赖清单、`mac/install.sh` 探针、`env_web` 探针和依赖闭合测试
  均已补齐 scipy（macOS Python 3.12 用 1.18.1；服务端按 Python 版本用 1.18.1 / 1.15.3）。
- **真实本机升级验收（0.0.109 → 0.0.111 时发现）**：DMG 安装向导六项全部就绪；四组件启动，
  `/api/about` 为 0.0.111；主页、`/writing`、`/agent-settings` 六个设置节全部 200 且无浏览器报错。
  由这次升级实测发现上述两个问题，0.0.112 修复并重新验证。

## [0.0.111] - 2026-12-21

### 发版完整性

- **替代 0.0.110 的历史边界**：0.0.110 已作为阶段快照公开发布，但六个“智能写作”设置节依赖只存在于新智能体的路由，旧 FPK/macOS 打包只带旧仓；单独安装后设置页 404。本版取代 0.0.110，作为可独立安装的完整版本。
- **同一发布源**：`kb-next` 以保留全部 git 历史的方式并入 `rag-stack/kb-next/`；旧站、新智能体与混合网关由同一启动器管理，统一安装/启停/健康检查。
- **完整性门禁**：打包前后检查旧站设置依赖、新智能体 `/agent-settings` 路由、网关与启动项，缺件拒绝出包；版本四处不一致、或 FPK/macOS 启动器未拉起智能体/混合网关时同样拒绝出包（正反例 18/18）。
- **干净安装页面**：安装/启动补齐 `sources/workdocs`，修复空数据根打开文档管理页报 `400` 的问题；旧站页面巡检从 `/` 覆盖知识概览、文档管理、Wiki 知识、知识图谱、对话记录，console/pageerror/HTTP>=400 均为 0。
- **干净安装受控写作**：隔离数据根 + 本机模型桩跑通写前 3 角色与执行 5 角色，产出 5 个文件，逐个下载 HTTP 200 且 SHA-256 一致（28/28 检查）；这是受控桩，不是真实模型成稿质量验收。
- **已知边界（本轮不修）**：标题/文件名结构兜底问题 S-415 在受控写作中复现（任务补充从句 + 全角冒号使打包取路径失败），属第二轮 S-377，第二轮继续暂停；真实模型生稿、FPK/macOS 安装器实机与用户验收仍待完成。
- **可移植路径**：新智能体生产 profile 不再写死 NAS 的 `/vol2/1000/…` 输出目录和数据根；与旧站共用输出目录解析。
- **版本规则（用户 2026-12-21 定）**：完成发版完整性修复后对外版本为 `0.0.111`；完成智能写作第二轮完善后升至 `0.0.112`。正式包必须完成干净安装验收后才能发布。
- **打包端收口**：修正 macOS 网关完整性门禁与载荷排除规则（不再误删新智能体的 `runtime`、平台 `sources` 模块，也不再打入本地 `.venv` 或开发证据）；修复 macOS 测试的路径/符号链接及私有样例依赖；公开前将 NAS 内网地址改为文档保留地址、模板默认口令改为占位符。
- **本版验证**：根仓 `tools/pycheck.py` OK 616 文件；新智能体 `check.sh` 762 passed + 56 passed + 1 skipped（缺少未入库的旧验收样例）；全新隔离目录安装 macOS 版自检通过，四组件启动，`/`、`/api/about`、`/api/conversations`、`/api/stats`、`/writing`、`/agent-settings`、`/api/chat/models` 全 200；六个“智能写作”设置节真实浏览器加载通过且无控制台错误；停止后四端口释放。FPK 载荷与门禁检查通过；未在飞牛真机重装。

### 安装包

- `kb-agent_0.0.111_all.fpk`（91,148,247 字节）SHA-256：`1c9fa1d3527b2a7e1686ad1804f556195cb79ff5ffe0513ae500db683c8690f3`
- `知识中枢-0.0.111-macOS.dmg`（62,638,043 字节）SHA-256：`4ba0945abfd8f3f22eae5efd46defa1a398f44814c5c8554906bd0a4f021016c`

## [0.0.110] - 2026-12-20

### 智能写作

- **系统设置接入智能写作六节**：旧站系统设置新增“智能写作”分组——模型、对话助手、渠道、流程与角色、插件与 Skill、权限与出站。旧“模型服务 / 技能库 / 手机与配对”可见入口移除；旧知识生成、图谱、自动任务、目录同步、文件上传、网络采集与对话记录等设置保留。
- 六节内嵌新智能体 `/agent-settings?embed=1&only=agent#<节>`；新壳导航、顶栏、设置标签在嵌入态隐藏；旧站“保存全部”不再回写 `ai.model`，旧 worker 模型由新智能体模型设置的单向投影负责。
- 写作页“管理模型”和 `/?page=settings#agent_model` 深链均落到同一“模型”分节。
- 验证（NAS 混合入口，含 kb-next）：kb-next check 747+57；旧站 settings_check 5 档全 ok；旧站 audit settings FAIL:0；六节 iframe 6/6 且 console 0 error；旧对话记录与 DSH 数据未动。
- **独立安装版边界（2026-12-21 发布补记）**：按用户确认，先把当前 `rag-stack` 0.0.110 原样冻结为公开版本，完整新智能体（独立仓库 `kb-next`）留待下一版本。公共 fpk / DMG 只含本仓库，不含 `kb-next`；因此独立安装后六节“智能写作”设置没有 `/agent-settings` 后端、会返回 404。隔离实例复验：`tools/pycheck.py` → OK 616 个文件；`tools/ui/settings_check.py` → FAIL 5（五个宽度均报这组 404）。这是本快照的已知边界，不写成全部验收通过。

### 安装包

- `kb-agent_0.0.110_all.fpk`（81,733,452 字节）SHA-256：`d096491a6e5178bd2754344ccdef9a4f5710d322dc12367eb20be784d65b71bc`
- `知识中枢-0.0.110-macOS.dmg`（34,264,646 字节）SHA-256：`125713bcf833b9c553308f1492244a165337047cf2d4b761f56520f8144375f8`

## [0.0.109] - 2026-12-19

### 界面

- **顶栏不再常驻压着功能区，左侧二级菜单恢复「点一下开、再点一下收」。**
  用户验收 0.0.108 后指出两处最大遗憾：右侧固定顶栏像 Web 页面外挂的一条，
  一直顶在内容上、和纸面衔接生硬；对话记录/系统设置的分项菜单只能展开，再点收不回。
  - 顶栏在非图谱页去掉独立底色与硬分隔，融进纸面；内容向下滚动（含对话消息、
    知识页正文等内层列表）时整条收起，给功能区腾出高度，向上滚回顶部时再出现；
    切页时强制回到显示态。图谱页保持原有深色逻辑，不改知识图谱。
  - 对话记录：已在本页时再点一次，二级来源收起；不在本页时点一次仍进入该页并展开。
    系统设置的二级分项在桌面和手机都按同一「点开/收起」规则，抽屉本身不关。
  - 补测试：`shell_check` 增加设置二次收起、顶栏下滚收起/回顶恢复、对话二级菜单
    展开/收起 4 条断言；`test_mobile_ui` 的源码约定更新为「可展开可收起、不自动关抽屉」。

## [0.0.108] - 2026-12-19

### 界面

- **P6 数据收口：真实对话趋势、文档状态与弱文字可读性。** 按用户转来的修订版
  提示词（已在 0.0.107 色彩基础上收口）：保持 Flask/Jinja + 原生 CSS/JS，不引入
  框架/构建链，不造业务字段，只使用现有接口的真实数据。
  - 知识概览新增通栏「对话归档趋势」：从 `/api/conversations` 取真实归档天数，
    补齐最近 14 个自然日，用 CSS 柱图呈现；右侧给出 14 天合计、最新一日、单日
    峰值；每根柱子带原生 tooltip，空库/接口失败都有空态；卡片右上「查看对话 →」。
  - 流水线卡顶部明确写「文档状态 · 共 N 份」，四类「已完成 / 处理中 / 待处理 /
    异常」来自 `/api/stats.doc_status` 的真实计数（原「失败」统一为「异常」）。
    资产、流水线、趋势卡补右侧动作；`topic-more` 的悬停/焦点从暖米改为浅蓝。
  - 弱文字 token `--lt-ink-3/4`、`--p6-ink-3`、agent 的 `--lt-ink-3/4` 统一加深为
    `#5C6B7A/#5F7080`，外壳的导航分组/计数、搜索占位、面包屑、侧栏时钟、页脚同步；
    主要弱文字 token 对纸底/卡底的对比度达到 WCAG AA 的 4.5:1 基准；焦点环保持
    `#2C5F8A`。
  - 没有新增 npm 依赖、框架或构建步骤；图标、图表继续走现有 SVG/CSS 体系。

## [0.0.107] - 2026-12-19

### 界面

- **P6 色彩第二版：白/黑对比降下来，蓝做主导。** 用户反馈 0.0.106 的大深色块接近黑色，
  和纸白对比太跳；参考 Apple HIG 的分层背景、低对比分隔、语义蓝，以及 Fluent 2 的
  中性描边 + 钢蓝品牌色，做了一轮系统调色：
  - 深色焦点卡从近黑改为中钢蓝（`#416E95 → #2A4A68`）；侧栏主入口、当前项滑块、
    主按钮、头像和 KPI 主数字改用同源蓝；暖金退为页面标题重点词、少量小线条和
    图表里的点晴色，不再承担大块表面。
  - 页面纸 `#F4F2ED`、卡面 `#FFFDFA`、主墨 `#202D3A`、线 `#E3E5E6`；卡面加蓝灰
    细边，页标题下加蓝金双色细线，深色卡加低对比细线纹理，搜索/说明卡改冷蓝渐变。
  - 深卡辅助文字与「进图谱（知识编译）」行的对比度提高；焦点环由深金改为
    可访问钢蓝 `#2C5F8A`（对暖纸约 5.9:1），`a11y_check.py` 基准同步。
  - 同步调整文档/设置/检索/Wiki/对话/智能写作的选中态、悬停态、气泡与分隔线；
    改过的 CSS 查询串统一推到 `20261219d`。

## [0.0.106] - 2026-12-19

### 新增

- **界面精修 P6：从「换色」转到主内容区重排。** 依据重新逐帧观看的参考视频，把
  「看得清重点、每次操作有反馈」落到知识中枢：
  - 外壳：侧栏 >1180 可收起为 76px 图标栏并记忆；当前页选中项使用深夜蓝滑块；
    顶栏统一为面包屑 + 搜索/跳转（⌘K）+ 服务状态 + 刷新 + 本地工作区头像；顶栏时钟移入侧栏。
  - 主内容：知识概览、语义检索、文档、Wiki、对话、评估、设置补上编辑式大标题与导语；
    知识概览入库卡、Wiki 首页、评估综合分、智能写作主入口使用深夜蓝焦点卡；深色只用于
    少数焦点，知识图谱整体仍为深色。
  - 图形：资产构成改环形图；评估综合分改暖白圆章 + 深色焦点块；主题知识密度默认显示
    6 项、可展开 Top 10；最近文档/对话合并为时间轴卡；检索空态改三步引导。
  - 交互：文档列表桌面端悬停/键盘聚焦才显示行内操作，移动/删除勾选后才出现；卡片与
    按钮增加悬停/按压反馈；文档操作、KPI、设置任务、检索输入与智能写作输入条统一
    线性 SVG 图标。
- 新增 `static/ui-v2/premium.css`、`static/ui-v2/agent-premium.css` 与
  `docs/PLAN-界面精修.md`；设计文档追加第 5 节「P6 精修补充」。

### 修复

- 智能写作 iframe 被新增的通用 `.content` padding 套上 14px，320 宽时内嵌视口只有
  292px，侧栏抽屉被判出屏；通用内容 padding 规则排除 `body.agent-page`，iframe 恢复满幅。
- 设置页不再自动展开侧栏 12 项子菜单，避免与页内「本页分节」重复；再次点击系统设置
  仍可按需展开。
- 设置卡的浅色 token 由 `#FFFEFB` / `#1F252D` 收紧为 `#FFFDFA` / `#1B2430`，相关断言同步更新。

## [0.0.105] - 2026-12-19

### 新增

- **P5 可访问性收尾层**：新增 `static/ui-v2/a11y.css`（主站 / 智能写作 / 外部采集库 /
  运行环境最后加载）。焦点统一为深金 2px（对暖纸底 4.19:1）；≤900 按钮、标签页、
  列表入口、下拉与输入框最小 44px（复选框 / 单选框除外）；关闭的移动端侧栏
  `visibility:hidden`，不再被 Tab 扫到。
- **键盘路径**：主站与智能写作侧栏打开时焦点进入第一项，关闭 / Esc 后归还菜单按钮；
  主站弹窗、快速跳转与智能写作素材 / 技能抽屉关闭后归还触发入口；主站弹窗与智能写作
  抽屉补对话框语义、关闭按钮名称与素材抽屉焦点。
- **验收脚本**：新增 `tools/ui/a11y_check.py`（115 项，覆盖 390 / 320 全页与 iframe、
  主站 / 智能写作键盘路径、焦点对比、可读名称、触控 44px、对话框语义）。
  `tools/ui/theme_check.py` 追加在隐藏弹层 / 抽屉打开后检查深色残留（6 组）。

### 修复

- 浅色页面上的焦点描边仍是旧深色主题的浅金，几乎不可见；手机顶栏图标、部分按钮与
  输入框只有 27–40px；关闭的移动端侧栏仍可被 Tab 进入。
- 主站弹窗、智能写作素材 / 技能抽屉缺 `role=dialog` / `aria-modal` 与关闭后焦点归还；
  文档列表的全选、目录行、文件行复选框没有可读名称。

### 验收

完整 `audit.py` 17 档 `FAIL: 0`；`matrix.py --widths 320,390,768,1024,1440` 0 问题；
`a11y_check.py` 115/0、`theme_check.py` 164/0、`shell_check.py` 53/0、
`nebula_check.py` 175/0；smoke 29/0、ext 32/0 与相关视觉/移动/首次使用/库/对话回归全过；
`pycheck` 597 文件 OK；最终截图 `shots/ui-v2/p5/final-*`（45 张）。

## [0.0.104] - 2026-12-19

### 新增

- **知识图谱外壳巡检**：新增 `tools/ui/nebula_check.py`（175 项断言，覆盖 1440 / 1280 /
  1024 / 900 / 768 / 390 / 320，以及 844×390 横屏手机、1024×400 矮桌面）。校验
  iframe 顶边接顶栏、底边贴视口、宽度占满内容区，外壳浅色与图谱深色，嵌入模式，
  桌面关系面板 / 观测侧栏 / 手机星图，以及主站菜单进入图谱不整页跳走。

### 修复

- **横屏 / 矮屏的图谱 iframe 被裁边**：`844×390` 与 `1024×400` 打开主站「知识图谱」时，
  iframe 底边分别比视口多出 8px / 16px，底部内容被裁掉。旧规则把矮屏顶栏当 46px，
  但浅色外壳的顶栏实际为手机 54px、桌面 62px。现已删除 46px 例外，iframe 高度只跟随
  实际顶栏；图谱内部保持不变。

## [0.0.103] - 2026-12-19

### 新增

- **系统设置页内分节导航**：>900 桌面用粘顶的「本页分节」左栏（总览 / 内容来源 / 知识生产 /
  运行与接入 4 组 12 节）与右侧设置内容组成双栏；≤900 改为粘顶横向分节条，触控高度
  44px，当前节自动滚到横条中间。12 个分节、全部原有设置项、默认值、工具条与保存/重载/
  采集/技能/目录/对话等动作保持不变。
- **验收脚本**：新增 `tools/ui/settings_check.py`（107 项断言，覆盖
  1440 / 1024 / 768 / 390 / 320；含分节齐全、双栏、粘顶、横条横滑、44px、点击切换、
  逐节无横溢、当前设置值与接口对账、原控件/动作对账）。

### 修复

- 手机模型服务卡标题「服务商」被卡片头部子元素的 `flex-basis:100%` 挤成竖排；
  768 卡片标题与副标题互相挤压。现只让卡片头部直接子标题换行，h3 内计数保持同行。

## [0.0.102] - 2026-12-19

界面改版 P4-T3–P4-T5 合入主线（来自 NAS 14 个提交；NAS 内部分批 0.0.100–0.0.102 统一以 0.0.102 公开发行）。

### 界面改版 P4-T3：Wiki知识浅色总览与手机目录抽屉

### 新增

- **Wiki知识浅色总览**：首页改为浅色总览头图，7 套库按「内部知识 / 外部采集」分组，
  显示库数、页面与知识块合计；库内 901px 以上保持两栏，正文限宽约 740px，标题用衬线层级；
  900px 以下正文全宽，目录改侧滑抽屉（遮罩、关闭按钮、Esc、选页自动收起）。
- **验收脚本**：新增 `tools/ui/wiki_check.py`（46 项断言，覆盖 1440 / 1024 / 390 / 320）。

### 修复

- **私有文档库页面目录口径**：知识页列表曾混入对话归档与素材/成稿页，目录 6,174 篇与库统计
  5,854 篇不一致；`/api/kpages` 增加可选 `scope=private`，Wiki 私有库改用该口径，
  不带 scope 的老调用保持原样。
- 补齐「素材与成稿」库的副标题；目录与分类计数统一千分位；手机库内按钮、目录开关与
  目录关闭按钮的触控高度统一到 44px。

### 界面改版 P4-T4：对话记录浅色档案页与长消息框内滚动

### 新增

- **对话记录浅色档案页**：新增归档摘要头（归档消息、有记录日期、对话来源）、来源筛选条、
  按月份分组的日期列表与右侧阅读栏；桌面阅读宽度 760px，正文与目录各自滚动；
  手机摘要头收成同步栏，来源胶囊单行横滑，日期行、来源胶囊与同步按钮触控高 44px。
- **验收脚本**：新增 `tools/ui/conv_check.py`（49 项断言，覆盖
  1440 / 1024 / 768 / 390 / 320）。

### 修复

- 日期列表从 407 天平铺改为 23 个月份分组，月标题吸顶，来源筛选后保持分组；
- 单条长消息增加高度上限（桌面 380px，手机 280–300px），在消息框内部滚动并显示
  「长消息 · 可在框内滚动阅读」，不再只靠外层消息区滚动；
- 修复对话来源圆点的非法 CSS 值（`var(--yellow)color:`），来源与日期计数统一千分位。

### 界面改版 P4-T5：评估优化摘要与可展开明细

### 新增

- **评估摘要与可展开明细**：评估页顶部合并为一张摘要卡（综合分、七维色阶、
  知识页覆盖 / 风险 / 异常 / 缺知识页），下方用原生 details 折叠七维指标明细、
  知识库事实与检索抽样、问题用例定位；风险默认展开。分数环、色阶、指标条与
  问题计数共用同一套四档颜色和等宽数字。
- **验收脚本**：新增 `tools/ui/eval_check.py`（133 项断言，覆盖
  1440 / 1024 / 768 / 390 / 320；含摘要统计、同色同字级、默认折叠、点击展开收起、
  重新计算真实刷新与 44px 触控）。

### 修复

- 综合分与七维指标原先各用一套色档阈值（85/70/55 对 85/65/45），现统一为
  ≥85 良好、65–84 关注、45–64 待改进、<45 异常。
- 检索抽样的「距离阈值 ≤0.95」不再在分栏标题与数据行重复显示；知识库事实的
  「实时快照」只保留在折叠摘要行。

## [0.0.100] - 2026-12-19

界面改版 P1–P4 合入主线（来自 NAS 38 个提交；NAS 内部分批 0.0.94–0.0.99 统一以 0.0.100 公开发行）。

### 界面改版 P1：主站浅色外壳、3 组 9 项菜单与多端外壳

- **主站浅色外壳**：侧栏与顶栏换暖白/浅米配色；品牌、菜单、页脚检查更新与顶栏动作
  统一到设计文档 V1.0 的视觉语言，图标改为同一套线性 SVG。
- **3 组 9 项菜单**：工作台（智能写作深色主入口卡）/ 知识（6 项）/ 管理（评估优化、系统设置）；
  取消原「系统」组；`Wiki知识`、`评估优化` 文案定名；计数、二级菜单、快速跳转、运行环境判断保留。
- **多端外壳**：≥1181 完整侧栏 232px；901–1180 收成 76px 图标栏；≤900 左侧抽屉
  （min(300px,86vw)），支持关闭按钮、遮罩与 Esc；图标栏下设置分节由页内分节条补位。

### 说明

- P1 先交付新外壳与菜单；同批后续阶段把各页面内文、`/agent` 与文档管理一并接入新视觉（见下）。
- 知识图谱按要求保持深色；页面内文、接口、数据口径和部署均未改。
- 执行计划与验收矩阵见 `docs/PLAN-界面改版.md`；设计依据为 `docs/设计文档-界面改版.md` V1.0。

> 本阶段只换外壳与菜单；后续阶段（P1.5–P4）随 0.0.100 一并交付，见下。

### 界面改版 P1.5：全站浅色内容层


**新增**

- **全站浅色内容层**：主站所有非图谱页面（知识概览、语义检索、文档管理、Wiki知识、对话记录、
  评估优化、系统设置）换成暖纸底、白卡片、墨色字；弹窗、命令面板、更新面板、Toast 一并换浅色；
  知识图谱 iframe 仍保持深色。
- **外部采集库 / 运行环境**也换浅色；`/agent` 智能写作页同步换浅色（仍用原有对话侧栏）。
- **菜单状态校准**：非主入口悬停统一为轻量蓝灰洗底，不再看起来像选中；主入口 hover 去掉上移，
  与其它菜单状态保持同一套反馈语言；选中态保留暖米底 + 金色侧标。
- **自动推进**：执行计划不再逐页等待确认；每单一提交、留截图/巡检证据，直到最终验收。

**修复**

- 运行环境页在 390 宽下「下载来源」表格横向溢出 12px；加滚动容器后不再撑出文档。
- 新增 `tools/ui/theme_check.py`：主站 8 个视图 + `/agent`、`/extlib`、`/env` 的深色块/控制台/溢出断言；
  菜单 hover 一致性、知识图谱深色保持各自独立断言。

**说明**

- 本轮只改呈现与计划，不改接口、数据口径、权限和业务逻辑。

### 界面改版 P2：智能写作接入主站统一外壳


**新增**

- **智能写作接入主站统一外壳**：`/` 与 `/agent` 都落到新外壳里的智能写作（`/?page=agent`）；
  主站左侧 3 组 9 项菜单完整保留，对话区由 `/agent?embed=1` 的 iframe 承载。
- **默认落点改为智能写作**：根地址不再整页跳独立 `/agent`；`/agent` 直接访问 302 回主站外壳；
  搜索页「发给智能写作」改为切页并重载 iframe，检索片段仍会自动进入输入框。
- **写作主页「继续上次」重点卡**：用最近一条历史对话填充标题与时间，点一下直接回到原对话；
  没有历史时不显示。
- **手机端页内顶栏**：嵌入模式下提供「最近对话」与「新对话」两个入口，主站顶栏和抽屉不重复。

**修复**

- 嵌入模式隐藏智能写作自己的品牌头、顶栏和页脚入口，避免出现两套侧栏/两套导航。
- 页内会话历史栏固定 248px，不再受原独立页的「收起/图标栏」本地状态影响。

**说明**

- 知识图谱仍保持深色；对话、素材、技能、工具和文件交付能力未改。
- 巡检同步适配双视口：`audit.py`、`theme_check.py`、`matrix.py`、`shell_check.py` 都进入智能写作
  iframe 检查输入条、素材面板、会话历史栏和手机抽屉。
- 界面改版计划 P2 完成；下一步 P3 文档管理、P4 其余页面逐页、P5 收尾与最终验收。

### 界面改版 P3：文档管理响应式版式


**新增**

- **文档管理桌面定宽列表**：1440 下名称 / 大小 / 入库状态 / 更新时间 / 操作一次看全，
  不再把操作列挤出屏；1400 以下依次让出类型、大小与更新时间，名称列优先。
- **平板与手机目录抽屉**：≤1040 目录树不再隐藏，改由「目录」按钮打开抽屉
  （遮罩、Esc、选中目录都会收起）；手机端上传、查重、更新、已下架仍直接可见。
- **手机卡片列表**：≤760 列表改为名称 / 元信息 / 操作三层卡片，每行操作独立一行；
  移动、删除放在勾选后的批量条；状态筛选单排横滑并带渐隐提示。
- **验收脚本**：新增 `tools/ui/docs_check.py`（38 项断言，覆盖 1440/1024/390/320），
  `tests/test_mobile_ui.py` 的文档断言同步为抽屉 / 卡片设计。

**修复**

- 文档管理在 1440 下表格实测 1159px 而内容区只有 861px，操作列被挤出；
  ≤1040 目录树直接 `display:none`，手机只能横拖操作条找查重/删除；
  320 窄屏控制区把列表压成 0 高度。以上随本版本版式与断点调整一并修复。
- 主线复核补充：>1500 宽时文档管理的「类型」列只有 64px，「Markdown」标记溢出压到大小列；
  列宽改为 96px，1600 宽复测不再重叠、页面无横向溢出。

### 界面改版 P4-T1：知识概览浅色数据总览


**新增**

- **知识概览浅色数据总览**：顶部入库进度与系统体检在宽屏并排，随后四格数字带；
  1440 四列 / 1024 与手机两列 / 320 单列；入库百分比与知识资产总数改大字；
  资产构成图例单列满高；底部改左「知识构建流水线」、右「最近文档 / 最近对话」。
  原有指标、体检、最近列表与接口全部保留。
- **验收脚本**：新增 `tools/ui/dash_check.py`（48 项断言，覆盖
  1440 / 1280 / 1024 / 768 / 390 / 320）。

**修复**

- 知识概览流水线五条进度的颜色值多拼了一个 `color:`，实际都是非法 CSS，
  五条进度退回同一条金色渐变；改用语义类后恢复各阶段颜色。

### 界面改版 P4-T2：语义检索首焦与证据卡


**新增**

- **语义检索首焦与证据卡**：进入检索页自动聚焦搜索框；桌面左侧来源筛选
  （全部 / 私有文档 / 对话 / 素材与成稿），≤1180 折叠为「筛选」按钮，手机选择后收起；
  结果卡拆出来源类型、文件名/路径、相似度或原文命中、证据摘录（命中词高亮）与操作，
  一次返回 20 条供筛选。
- **验收脚本**：新增 `tools/ui/search_check.py`（39 项断言，覆盖
  1440 / 1024 / 390 / 320）。

**修复**

- 语义检索页去掉与顶栏重复的「语义检索」标题；范围说明改为与混合检索实际覆盖一致的
  私有文档 / 对话 / 素材与成稿；空查询、空结果和筛选无结果都有明确的下一步。

### 发版说明

- 知识图谱按要求保持深色；接口、数据口径、权限和业务逻辑未改。
- 执行计划与验收矩阵见 `docs/PLAN-界面改版.md`；设计依据为 `docs/设计文档-界面改版.md` V1.0。
- 主线复核与本轮合入证据见 `docs/HANDOFF.md` 顶部（2026-12-19 巡检条目）。

## [0.0.99] - 2026-12-18

### 新增（UI 改版样稿，未接线上）

- **桌面/全尺寸菜单样稿** `static/ui-v2/menu-sample.html`：浅色外壳，3 组 9 入口；
  工作台只放「智能写作」并做成深色主入口卡，知识概览移到知识组，统一线性图标；
  ≥1024px 侧栏，1024 自动收为图标栏，≤768 手机抽屉。
- **手机端三屏样稿** `static/ui-v2/mobile-sample.html`：390×844 的主屏 / 菜单 / 写作对话三屏；
  主屏有智能写作输入、快捷动作、深色「继续上次」重点卡与最近对话；菜单沿用 3 组 9 入口，
  屏内可滑出抽屉（遮罩、关闭按钮、Esc 均可收起）；写作对话页有通知草稿卡、3 份引用资料与操作条。
- 两份样稿都是**独立静态页面**，不接入线上菜单、接口与页面数据；现有页面一行未改。

### 验证

- NAS 侧 Playwright 截图（1440×900 / 1024×768 / 390×844）：console、pageerror 均 0，三档无横向溢出；
  实测 3 组 9 入口，手机抽屉开合全通过；`tools/ui/audit.py --quick` 末行 `== FAIL: 0 ==`。
- 主线复跑：`tools/pycheck.py`、`tools/ui/audit.py --quick`、`bash -n`；两包构建产物在本机 `dist/`。


### 新增

- 

## [0.0.98] - 2026-12-18

### 修复

- **DSH 看门狗卡死后的自动重启没有生效（NAS 实机，S-173）**：2026-12-17 21:44 起 NAS 上的
  DSH Web 进程还活着但 HTTP 不响应，`scripts/dsh_guard.sh` 连续 458 轮探活失败都没有把它拉起来。
  根因是看门狗先跑无权限的 `systemctl restart`（日志 `Interactive authentication required`），
  退回 `kill -TERM` 又被卡死的进程无视。现在改为 `sudo -n systemctl restart <unit>`；sudo 也失败
  时退回 TERM，等 10 秒仍活着再补 KILL。NAS 上 12:57 的 sudo 重启与 13:00:02 探活恢复是实机证据。
- 本次只改 `scripts/dsh_guard.sh` 与 NAS 侧的 `docs/ISSUES.md` / `docs/HANDOFF.md`；知识中枢
  主程序的界面与数据链路没有改动；另记录 DSH 卡死本身未留下错误日志（12-17 有两次 V8 fatal
  SIGSEGV），继续观察。

## [0.0.97] - 2026-12-18

### 修复

- **安装包版升级后 App 图标没补上**：0.0.96 实机升级成功（0.0.86 → 0.0.96）但
  `~/Applications/知识中枢.app/Contents/Resources/AppIcon.icns` 没写进去——`_refresh_launcher`
  只找 DMG payload 里的 `mac/AppIcon.icns`，而 Gitee 源码归档里是仓库路径
  `mac/installer/AppIcon.icns`（两处都找不到就静默跳过）。改为两处都找，找到即拷进
  launcher 的 `Contents/Resources/AppIcon.icns` 并写 `CFBundleIconFile=AppIcon`、刷新版本号；
  实机已手动补上 `AppIcon.icns` 并核对 Info.plist 为 0.0.96 / AppIcon。
- 回归新增 `LauncherRefreshTest`（6 项通过）。

### 说明

- 0.0.96 的归档解压/符号链接处理不变；0.0.97 为 0.0.94 以来第一个图标与更新都完整的版本。
- 回归：`tests/test_archive_update.py` 6 项、`tests/test_update_engine.py` 9 项、
  `tests/test_self_update.py` 3 项、`tools/pycheck.py` 通过。

## [0.0.96] - 2026-12-18

### 修复

- **安装包版自动升级拒绝 Gitee 归档里的符号链接**：0.0.95 实机升级在解压时失败
  `版本归档不允许符号链接：knowledge-v0.0.95/.cursorrules`。Gitee 源码归档会带仓库里的
  符号链接（`.cursorrules -> AGENTS.md`、`CLAUDE.md`、`docs/shots`），属于正常内容；
  改为解压时跳过链接条目（不按链接解压、也不覆盖本机已有链接），非链接文件照常铺。
  0.0.96 之前的 0.0.94/0.0.95 安装包版仍无法自升级，请用 0.0.96 的 DMG 手动装一次；
  0.0.96 起之后的版本可自动升级。

### 说明

- 用真实 v0.0.95 归档（18.1MB）在临时目录跑通解压 → pycheck（297 文件 OK）→ import app OK 预检。
- 回归：`tests/test_archive_update.py`、`tests/test_update_engine.py`、`tests/test_self_update.py`、
  `tools/pycheck.py` 全部通过。

## [0.0.95] - 2026-12-18

### 修复

- **macOS 安装包版自动升级下载归档 0.0.94 会失败**：Gitee 的 `repository/archive/<tag>.zip`
  对 Python urllib 的 UA 返回的是“下载仓库”HTML 页面而不是 zip（实机从 0.0.86 升 0.0.94 时
  日志：`Gitee 返回的不是 zip 归档（b"<!DOCTYPE html>..."）`）。改为调用系统 `curl -fsSL`
  并用 curl 的 UA 下载（实测同 URL 返回 18.1MB zip），下载后仍校验 `PK` 头/大小/内容；
  测试里的 `file://` 归档也用 curl 下载。0.0.94 是过渡版本，请用 0.0.95。
- 归档下载改为先落临时文件再读入（不再把整包读进 urllib 的 bytes 缓冲），失败重试 2 次。

### 说明

- 其余 0.0.94 的内容（archive 自动升级、App 图标、mac/kbctl 重启、commit 标记）不变。
- 回归：`tests/test_archive_update.py`、`tests/test_update_engine.py`、`tests/test_self_update.py`、
  `tools/pycheck.py` 全部通过。


## [0.0.94] - 2026-12-18

### 新增

- **macOS 安装包版（DMG 安装）支持从 Gitee 自动升级**：安装包版没有 `.git`，以前“系统更新”只会显示
  “当前不是 Git 源码安装”，用安装器装的 Mac App 一直停在旧版（实机停在 0.0.86，最新已是 0.0.93）。
  现在自动识别 macOS 安装包目录（有 `mac/kbctl`、没有 `.git`），检查 Gitee 最高 `vX.Y.Z` 标签
  （`git ls-remote`，没有 git 时走 Gitee 公开 tags API），点“立即升级”后由独立进程下载该标签的源码归档，
  临时目录 `pycheck` + `import app` 预检，备份旧程序后只替换程序文件——`data/ sources/ logs/ exports/
  runtime/ models/ venv/` 一个都不动；写 `.kb-release.json` 供 `/api/version` 的 commit 核对，随后
  `mac/kbctl restart` 并核对版本，起不来就自动把旧程序铺回去重启旧版。升级面板/自动升级开关与 git
  源码版共用。飞牛应用中心 fpk 仍是“不支持自动升级”的渠道边界。
- **Mac App 有了真正的图标**：`make_appicon.sh` 从网页同一个 `static/icon-512.png` 生成
  `mac/installer/AppIcon.icns`（入库）；安装器 App 与生成的 `~/Applications/知识中枢.app` 都带上
  `AppIcon.icns` 并写 `CFBundleIconFile=AppIcon`；安装包版自升级时也会给老安装补图标、刷新版本号。
  以前生成 App 时从未放 `.icns`，Finder/Dock 里是空白占位图标。

### 修复

- macOS 上自动升级的重启入口优先用 `mac/kbctl restart`（以前会先命中 `deploy/restart_all.sh` /
  `restart_app.sh`，那些是 NAS/Linux 的 systemd 脚本），并沿用 App 壳为本次启动挑好的
  `RAG_PORT` / `RAG_API_PORT`。
- `/api/version` 的 `commit` 字段在没有 `.git` 的安装包版上改读 `.kb-release.json`（以前恒为空）。

### 说明

- 归档升级只换代码，不含编译好的窗口外壳 `mac/KBShell`；改了 `AppShell.swift` / 安装器
  界面的版本仍需重装 DMG（本次外壳代码未变）。
- 回归：`tests/test_archive_update.py`（5 项）、`tests/test_update_engine.py`（9 项）、
  `tests/test_self_update.py`（3 项）、`tools/pycheck.py` 全部通过。

## [0.0.93] - 2026-12-16

### 新增

- **白天停止文档编译**：`night_run.sh` 的白天增量默认关闭（`KB_DAY_COMPILE=0`）。设置页的夜间窗口（默认
  18:00–08:30）内文档编译照常全速；窗口外不跑 `night_worker`，连启动前的 `compact_db` 也不做，
  新文档留到夜间窗口再进图谱。需要临时恢复旧的白天增量时设 `KB_DAY_COMPILE=1`。
- 设置页文案改为「窗口内全速，窗口外不编译」；`doctor.py` 在窗口外按「白天不编译」报告，
  不再把白天没编译当成异常。

### 说明

- 本次只停**文档编译/图谱抽取链路**；入库（上传后仍可检索）、知识页补生成、对话同步、外部采集等
  轻量守护仍按原夜间窗口分层运行。它们白天是否有活、是否也要停，需另行确认。
- 夜间窗口内仍按原主程序批大小/OCR 设置全速跑；夜间压满 8 核是既有设计，未在本版改变。

## [0.0.92] - 2026-12-16  ·  磁盘体检

### 修复

- **磁盘体检不再认死盘符**：原先写死系统盘 `sda`、数据盘 `sdb..sdg`；换 SATA 卡/线后盘符会重排，
  读写错误增量会算到错的盘上（曾出现 `sdd+5046` 的假增量）。现在按 `/` 与 `/vol1` 的挂载关系
  找系统盘和数据盘（`/vol1` 未挂载时用 `LVM2_member` 成员盘兜底），快照记录序列号/型号，
  跨快照按**序列号**对比 ICRC 增量；旧快照没有序列号时不做跨盘对比并注明。
- `/vol1` 未挂载或 btrfs 状态读不到、以及未发现数据盘时，输出多一条 WARN 提示，不再误报「全部正常」。

### 新增

- `tests/test_disk_health.py`（7 项）：钉住挂载关系识别、未挂载兜底、盘拔光为空、按序列号认盘。

## [0.0.91] - 2026-12-16

本版合集包含 NAS 内部分批 0.0.86–0.0.90（对照见 `docs/HANDOFF.md`）。

### NAS 内部分批 0.0.86

### 新增

- **知识图谱显示真实节点与关系**：`/nebula/universe/` 的 L1「图谱」改为
  `/api/nebula` 的实时关系图（1,151 个节点、4,200 条关系；全库 31,612 / 163,122），
  节点按 6 类着色、按全库关联数定大小，线按权重分档变粗；不再画手绘星座和扇形光丝。
- **点一颗星看它和谁相连**：桌面可悬停看标签、点击看右侧关系面板（全库关联、图内邻居、
  相关文档）；点邻居继续走过去；相关文档可直接在页面里阅读（docx / md / xlsx / txt）。
  支持检索全库节点、按类型高亮、拖动平移、滚轮缩放和重置视图。
- **手机关系图**：≤900px 显示关联最多的 200 个节点，节点标签可点；下方直接显示关系、
  相关文档、类型高亮和检索。点「对话」进图谱时高亮对话/想法/决策，并保留对话目录。
- **默认入口**：主站「知识图谱」打开后直接落在「图谱」；「总览」保留五团分布，
  但明确标注「这是知识分布总览，真实节点关系在「图谱」」；点「文档库」直接进文档星图。

### NAS 内部分批 0.0.87

### 新增

- **星图上的每颗星都能点出东西**：总览五团不再画手绘星座，改用 `/api/nebula` 的真实
  子图（主题=概念、文档=文档节点、数据来源=文档+实体/概念、对话=对话/想法/决策）。
  桌面悬停显示名称/类型/关联数，点击直接进入关系图谱并选中该节点；知识页团展示最新
  9 篇知识页按共享标签/同分类形成的关系，点开显示标题、摘要、标签、相关页。
- **图谱会跟着知识长**：`nebula_data._build()` 除按度数挑点外，额外纳入最近创建的
  80 个节点，并给每个新节点保底 2 条边，新文档/新概念不会永远沉在画布外。
- **实时同步**：前端每 30 秒查一次轻量 `/api/nebula/meta`；总数变化才拉完整图，对比
  新旧节点/边，新增的点和线会亮一圈，并显示「新增 N 个节点 / M 条关系 · 同步时间」。
  手机端抽样也保留最近新增节点（约 200 个以内）。
- **悬停/点击反馈增强**：桌面关系图标签按 iframe 缩放反比例放大；关系面板、提示框、
  总览标签全部按可读字号显示；总览五团名称默认可见。手机点星点/标签先在图上弹出
  节点卡（名称、类型、前 3 个邻居），不用先滚到大列表。

### NAS 内部分批 0.0.88

### 改进

- 手机关系图底部默认显示常驻提示「点任意星点 · 看名称和关系」，避免用户以为
  只有顶部四个带名字的点能点；点中任意星点后仍会即时弹节点卡。
- 手机上可显示的节点标签重新排布，空间允许时多显示几个枢纽名。

### NAS 内部分批 0.0.89

### 改进

- 关系图点选命中容错：手指点在星点旁边（手机 34px / 桌面 18px 内）也会选中最近
  节点并弹出节点卡，减少「点上去没反应」的感觉。

### NAS 内部分批 0.0.90

### 新增

- **关系带上类型**：`/api/nebula` 的连线现在带真实关系类型（提到 / 共现 / 属于 / 负责 /
  依据 / 实施 / 引用 / 包含 / 依赖 / 支撑 / 演进 / 对立 …），不再把所有线都叫「共现」。
  关系面板显示各类型数量与颜色，选中节点时每条边显示类型，邻居列表也带类型和权重。
- **真的差异更新**：前端用 `/api/nebula/meta` 的新 `sig` 判断抽样图内容变化；变化时对比
  新旧节点/边，算出新增、删除、权重变化，并在 8 秒内用不同颜色画出来：
  新节点/新边金色、权重变化青色、被删除的边/点红色淡出；状态行显示
  「节点 +N / 关系 +N / 关系 -N / 权重变化 N」。
- **LLM 修正的边能进画布**：`wiki_compiler.add_edge()` 给新边记录 created、修改时记录
  updated；`nebula_data._build()` 强制纳入最近 120 条边及两端节点（即使权重只有 1），
  不再被高权重的老边挤掉；`wiki_compiler.save_graph()` 会通知 `nebula_data.invalidate()`，
  下一轮轮询就后台重算，不用等 3 分钟 TTL。

### 改进

- 关系图画得更有层次：节点柔光、强关系流光、淡星云底光和更清晰的关系线；
  选中节点时关系按类型着色。

## [0.0.86] - 2026-12-16

### 修复

- **macOS 安装器现在真的会升级**：已装过旧版（如 0.0.51）的机器再打开新版安装器时，
  原来只要 `mac/install.sh` 还存在就直接跳过载荷展开，程序代码仍停在旧版；
  现在每次打开安装器都会把安装包里的程序文件铺到 `~/Library/Application Support/知识中枢`
  （载荷已排除 `data/ sources/ logs/ exports/ runtime/ models/ venv/`，只换代码，
  知识库、配置和运行时不动），并刷新 `~/Applications/知识中枢.app` 的启动壳和版本号。

## [0.0.85] - 2026-12-16

### 修复

- **手机星图有了文字**：总览保留五团名称与数量；聚焦档显示所选星团名称/数量，
  并把档头写成「L1 · 对话记录 · 星团引力场」；文档档在星图上方、下方标出文档库与
  项目管理、总结计划、技术方案等业务域的数量，不再只剩抽象星座。
- **「主题星系 23」口径修正**：总览曾把 `/api/topics` 截断后的 20 个热门概念当成
  「主题星系」数量显示成 20；现在改从 `/api/nebula/tree` 统计对话来源 9 + 业务主题 14
  = 23，指标、L0 标签、L1 标题和列表统一。
- 窄屏巡检新增三档焦距的文字标签断言，防止再次只剩画布。
- 空库或星系树还没构建时，主题列表回退到 `/api/topics` 的热门主题、数量用真实条数，
  不再出现「undefined」行或硬编码的 23。

## [0.0.84] - 2026-12-16

### 修复

- **手机端看不到知识星图**：≤900px 原来隐藏整个 1440×900 舞台，只给可读列表。
  现在新增一块 360×500 的手机竖屏星图画布，复用同一批星团、核心和轨道数据：
  总览显示五团绕核，点星团/标签进入聚焦，文档页显示文档星团的局部轨道；
  列表保留在星图下方。桌面舞台、实时数据口径和自动升级行为不变。

## [0.0.83] - 2026-12-16

### 调整

- **自动升级检查降频**：后台启动约 20 秒后首查一次，之后每天检查一次（24 小时）；
  页面打开或刷新不再额外触发 Gitee 检查。需要立即核对时仍可在面板里点“重新检查”；
  更新面板的检查频率文案显示为“每天自动检查”。自动安装仍默认关闭。

## [0.0.82] - 2026-12-16

### 新增

- **Gitee 自动升级**：后台读取 Gitee 远端最高版本标签 `vX.Y.Z`（不追 `main`），
  启动后约 20 秒首查、之后每 10 分钟检查（打开页面时状态超过 1 分钟也会顺手刷新）；
  **检查频率在 0.0.83 改为“启动首查 + 每天一次”，页面不再自动触发检查**；
  当前版本取自运行进程的 `config.VERSION`，
  同版本标签提交在本地前面也会提示“发现更新”。检查只 `git fetch` 到私有 ref，
  不动工作区、不动知识库数据。
- **升级入口**：桌面在左下角侧栏底部，手机在左上角顶栏；发现新版本时按钮金色呼吸点，
  检查/升级中转圈，失败红色，已是最新绿色，已升级待刷新金色。**有更新时只点一下入口
  按钮就直接拉取、预检并重启（同时显示进度面板），不用再点第二次**；面板可看当前/最新
  版本、版本说明、最近检查时间；可立即升级、重新检查，或切换“自动升级”（默认关闭：
  只提示安装，点按钮才升级；打开后才会在发现更新 10 分钟无人处理时自动安装并重启）。
- **安全升级**：执行器 `deploy/self_update.py` 在独立 `systemd-run` 单元里跑，要求
  工作区干净、本地是目标标签祖先；拉取失败先重试，仍不行就用检查阶段已取回的同提交。
  **切代码前先在临时目录预检目标版本**（`pycheck` + `import app` 冒烟），失败不碰线上；
  通过后才 `git merge --ff-only`（旧提交保留为 `refs/kb-backup/<opid>`）。只有依赖清单
  变化才装依赖；重启范围是 `deploy/restart_all.sh` 里的 kb-api / kb-app / kb-gw，
  启动失败会再试一次；成功用 `/api/version` 的版本号 + 提交号及三个服务探活验证；
  两次失败自动 `git reset --keep` 回滚代码/依赖并重启旧版。没有本地提交损失。
  自动升级失败后同目标 6 小时内不自动重试；提供自动升级开关。
- `/api/version` 与 `/api/about` 增加运行代码提交号 `commit`，供升级后核对。
- 新增设计说明 `docs/自动升级-设计.md`。

### 验证

- `tests/test_update_engine.py`：8 项通过（版本标签识别、dirty/分叉拦截、同版本发布、
  非 git 不支持、可用时间保持）。
- `tests/test_self_update.py`：3 项通过（临时 git 仓库 + 本地 `/api/version`；
  ff 成功、坏版本预检失败但不切代码/不重启、新版启动失败后回滚、Gitee 不可达时用预取标签）。
- `venv/bin/python tools/pycheck.py`：581 个文件 OK（执行器预检目标提交 291 个跟踪文件也 OK，
  并通过真实 `import app`）。
- `deploy/restart_all.sh` 实机跑通：kb-api → kb-app → kb-gw 全部 active/健康
  （2026-12-16 08:00，用时约 20 秒）。
- `tools/ui/audit.py --quick`：6 档 × 12 页 **FAIL: 0**。
- Playwright 用 mock 状态覆盖 1440×900 / 390×844 下 11 种按钮/弹窗状态及 320×568 适配，
  弹窗均在视口内、无横向溢出、无 console/pageerror；有更新时点一下入口按钮已直接发出
  `apply`（无需二次点击），自动升级开关和重新检查请求头/体正确。

### 限制

- 只支持带 Gitee 远端的 git 源码安装；应用安装包 / 应用中心版显示“自动升级不可用”。
- 不自动追 `main`，只跟着发版标签；发布仍需主线推 Gitee 标签。
- 自动升级会重启 kb-api / kb-app / kb-gw；`channels/` 里独立运行的 Node IM 通道
  不在自动重启清单内，改到通道代码时需要另行重启通道服务。

## [0.0.81] - 2026-12-15

这一轮来自 NAS 的交互/美观改版 C1–C4 与「知识宇宙」接入（NAS 内部版本 0.0.76–0.81，
均未单独公开，合并后统一以 0.0.81 发行）。

### 新增

- **知识宇宙 v2.1 接管「知识图谱」菜单**：总览 → 星团引力场 → 文档星团内部三档连续聚焦，
  嵌入主站保留左侧菜单、等比缩放；窄屏（≤900px）切到可读列表简版。页面实时读取
  `/api/stats`、`/api/topics`、`/api/doc_inventory`、`/api/conversations`、`/api/kpages?limit=9`；
  知识图谱问答接 `/api/search`，无结果如实说。
- **快速跳转（Ctrl/⌘+K）**：输入页面名直接回车跳转，输入问题在全部知识库检索原文；
  新增 `tests/test_ux_polish.py`（24 项）；交互与美观专项审计 `docs/UX-AUDIT-2026-12-15.md`。
- 星云首页右侧地图控制组：放大 / 缩小 / 重置视图。

### 调整

- **全站统一「知识星图」的深空暖金**：主站、左侧菜单、顶栏、卡片、表格、输入框、按钮、弹窗、
  办公助手、外部采集库、运行环境全部换成近黑底、暖白字、金色主按钮、发丝线玻璃卡片与
  衬线标题；旧的深蓝 / 极光紫配色从样式表清掉。
- **菜单与操作文字放大**：左侧主菜单 13.5 → 15.5px、子菜单 11.5 → 13.5px；办公助手会话
  列表 13 → 14px；外部采集 / 运行环境的标题、按钮、输入框同步放大。
- **知识星图嵌入可读性**：只把界面文字按当前等比缩放反向放大（导航约 13px、控制条约 11.5px、
  观测侧栏约 11.5px），星团、轨道、光丝、文档星体的坐标与绘制未改。
- 知识资产构成色板改暖金、草绿、赭石、玫瑰等低饱和色（语义状态色保留）；应用图标与
  PWA 主题色跟暖金主题一致。
- 星云首页重做：清晰星核与十字星芒、玻璃铭牌、三档云色；尘埃移入独立层，缩放平移
  （滚轮 / 按钮 / 1-2-3 切视图 / 0 复位 / Esc 关抽屉）；手机星云排版修整。
- 层级星链可读层级：列头玻璃胶囊计数、可点面包屑、悬停高亮链路；关系网加星核、外圈
  轨道与沿轨光点、类别全库计数、加载 spinner。
- 主站交互底座：hover/active/focus-visible/按压、页面入场与减少动效；图谱去掉重复标题、
  iframe 占满顶栏以下视口。

### 修复

- 长操作按钮锁：运行任务 / LLM 更新 / 立即采集 / 重建关联请求期间禁用并显示进行中文案；
  知识编译状态不再显示 `exit ok=0 fail=0` 调试串。
- `/api/kpages` 支持 `limit` 截断（侧栏只取最新 9 页，避免每次拉 14.7MB 全量），
  `total/all_total` 仍报真实总量；文档业务域合计补「未归类」，L2 总数不再少 56 篇。
- **macOS 设置页健康条显示「内存 undefined%」**：`insights._mem_info()` 在没有
  `/proc/meminfo` 的机器上改用 `psutil.virtual_memory()`，模板在缺少数值时不渲染该字段。
- `scripts/kb_nas_check.sh`：错误信息里的 `$NAS_REPO）` 被 bash 连同中文右括号当成变量名，
  导致真实 SSH 报错被 `unbound variable` 盖掉；改为 `${NAS_REPO}`。

## [0.0.76] - 2026-12-15

2026-12-15 全面审计（NAS 上分 13 批完成：B1 / B2a / B2b / B3–B12；审计期间内部版本号为
0.0.63–0.75，未单独公开，其中 0.0.63 与主线已发布的 0.0.63 撞号，合并后统一以 0.0.76 发布）。
审计报告、逐批验收与证据见 `docs/AUDIT-2026-12-15.md` 与 `docs/HANDOFF.md`。


### 修复

- **新机装完 Office/PDF 不可用（B1）**：服务端与 macOS 安装清单补齐 python-docx /
  openpyxl / python-pptx / mammoth / pymupdf / olefile / xlrd / pdfplumber / pypdf /
  reportlab / qrcode / psutil；`env_web.py`、`mac/install.sh` 探针同步到同一套模块；
  新增 `tests/test_requirements_closure.py` 防再漏。
- **文档数字口径混乱（B2a/B2b/B4）**：首页、侧栏、设置、/api/stats、/api/health 统一为
  「有效资料」并单列 `index_sources`；`/api/nebula/meta` 提供真实图谱计数，星云总览不再
  写死假数字；私有库不再混入对话/素材来源；知识页覆盖率统一按路径计算；异常/已完成/处理中/
  待处理四档状态用同一份路径口径；文本类资料纳入文档清单（真实库 5,547 → 5,818）。
  一致性报告改为 docroots 多目录路径对账（测试库 `vector_only_docs=341` 归零）。
- **fpk 默认包与新装（B3）**：新装 env 固定写 `RAG_QUERY_ENCODER=onnx`（默认不带 torch 权重）；
  升级用打包时的 `KB_PKG_VERSION` 同步 `KB_VERSION`，其他配置保留；附件配额新装 1024MB
  （旧默认 100 才升级）；`build_fpk.sh` 默认读 `config.py` 版本，不再打出 1.0.0。
- **对话重复入库（B5）**：统一本地 aware 时间与内容身份（毫秒时间|角色|归一化正文），两条
  导入路径不再产生两套 seq；新增 `conv_dedupe.py`（先 dry-run 再 `--apply`），NAS 实库
  19,117 → 18,532 条（去重 585 条，9 天，备份留在 `data/`）；重跑导入新增 0。
- **自动同步不透明/开关无效（B6）**：`dsh_conv_sync.py` 统一一轮同步 DSH/总线/WorkBuddy/
  巴比/豆包，按 `auto_sync` 与 `sync_interval_min` 门控；cron 改每分钟、删除各源独立
  10 分钟 cron；每轮写 `_run.now` 与 `conv_auto_state`；锁占用返回忙碌而非「新增 0 条」；
  状态接口新增 `data_updated`；顶栏改为「服务正常」。
- **并发把接口堵死/失败伪装成 0（B7）**：`wiki.stats` 15s 缓存 + single-flight；`inventory`
  RLock 内只扫一次；图谱与知识页汇总加缓存；首屏只拉 `/api/stats`，其余按页按需加载，
  在飞 GET 合并；KPI 失败显示「—/统计暂不可用」；补 `/api/version`；首页轮询 3s→10s。
- **检索结果不可信/不可操作（B8）**：单字与虚词查询直接空并说明；块内含原句时加 exact
  证据分（S-133 原句排第一）；BM25 刷新改 2 分钟启动、每 5 分钟检查；结果卡显示真实
  向量相似度；支持打开原文、定位文档、发给智能写作；检索页加示例、最近检索、空提交提示。
- **首次使用没有指路（B9）**：`/agent` 首屏显示模型/知识库/入库状态，未就绪给三步引导；
  空 Wiki 加 CTA；`?page=nexus` 直落 `/nebula/nexus`；QA 原文抽取降级明确标注
  「模型未调用 · 原文摘录」。
- **手机端不可用（B10）**：对话归档/对话库/最近预览用轻量 Markdown 渲染；消息区限高
  内部滚动；设置页手机分节条且点「系统设置」不关抽屉；文档工具条横滑、操作列粘右；
  nexus 旧壳清理。
- **视觉与文案不一致（B11）**：正文 12px 底线、次要文字提亮、手机触控 ≥40px；KPI 去
  错误红；统一「Wiki 知识库」「网络采集」命名；去彩色 emoji、用户界面 PID、旧编号；
  星云页全正常时隐藏调试行。
- **换机安装（B12）**：仓库根新增 `./install.sh` 一条命令；默认自动下载 BGE 模型
  （`--skip-model-download` 可跳过）；README 顶部给一条命令；安装文档去掉写死旧版本；
  `.gitignore` 补 `.env`。

## [0.0.63] - 2026-12-13

这一版是「1.4 交付前夜」补的两件事：让自动同步真的自己跑起来，再把对话记录的顺序摆正。
同时补齐 0.0.60~0.0.63 一直缺的安装包（macOS DMG、飞牛 fpk）。

### 修复

- **对话记录「最新在上」**：对话页、弹窗、知识库三处渲染都对消息做了倒序（`.slice().reverse()`，
  不改原数组），对话页元信息写明「· 最新在上」。此前接口按时间升序返回、前端原样输出，
  最新一条在最底下，要拖到底才看得见，容易被误认为「没同步」。服务端顺序保持不动
  （其他消费方依赖升序），只改展示层。
- **`deploy/reanchor.py` 路径探测**：原先按「BASE 往上两级」推 `APPS_ROOT`，装在
  `/vol2/apps/rag-stack`（不在 `@appdata` 下）时会推出 `/vol2`，unit 于是写成
  `HOME=/vol2/trim.dsh/home`——该目录不存在（真在 `/vol1/@appdata`）。一旦重锚并重启，
  DSH 会话目录会全断、同步全空。现改为扫 `/vol*/@appdata`、`/volume*/@appdata` 找真正
  放着 `trim.dsh` / `trim.wb` 的根；重锚也改为**保留现场调好的写法**：目录指向同一处就不
  改写，`OMP_NUM_THREADS` 沿用旧值（1.4 特意降到 2 控温，不能被改回 8）。

### 新增

- **`1.4` 定时链路补齐（S-134）**：这台机器此前从没跑过 `deploy/reanchor.py`，
  `/etc/cron.d/trim-kb` 根本不存在——所有定时任务（入库、对话同步、体检、备份、BM25、镜像）
  全都没调度，对话记录只能手点。现在生成 16 条 cron，`dsh_conv_sync.py` 与
  `conv_babi_sync.py` 各每 10 分钟一次；23:20:01 已自动跑过一轮（心跳文件为证，无人手点）。
- **安装包补齐**：`dist/知识中枢-0.0.63-macOS.dmg`（macOS 安装器）、
  `dist/kb-agent_0.0.63_all.fpk`（飞牛应用中心）。0.0.60~0.0.62 因连续赶工没打包，这次一并补上。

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
