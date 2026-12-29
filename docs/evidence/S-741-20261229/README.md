# S-741 工程记录（2026-12-29）：外文文献中文译述上界面、全文中英对照、语义检索纳入外部采集

## 背景

用户指出：下载的学术文献都是英文的，希望「下载后自动翻译成中文，或中英对照」，并且
「检索的时候检索不出来也不行」；还要求先做 A（已有中文译述上界面），同时倾向全文翻译，
但关注 token 消耗。

排查发现两个实情：
1. `extlib.zh` 的中文译述（中文标题/300-600 字摘要/要点/术语）其实早已在采集时生成，
   飞牛 939 篇学术文献最近 500 篇均有 `zh_title` 与中文切片；但文档管理 → 外部采集的
   列表只显示英文标题、详情只显示英文原文（中文只显示在旧站 `/extlib` 页）。
2. `/api/search` 只检索私有 `documents` 表，**完全没有检索四张外部采集表**
   （`ext_std/ext_lit/ext_law/ext_spec`），所以中文提问找不到英文论文——这是真缺口。
3. arXiv 采集此前只存标题 + 摘要（约 1000 字），不下载 PDF，因此「全文翻译」还需先补全文获取。

## 改了什么

- **新增 `extlib/fulltext.py`**：外文文献全文获取 + 分段中英对照。
  - 按 `source_url`（arXiv abs / PDF 直链）下载 PDF，用 PyMuPDF4LLM 抽 markdown 后按空行切块，
    合并成 900~1600 字的翻译段；没有 4LLM 时退回 PyMuPDF 纯文本。
  - 自动跳过 `References / Bibliography / Acknowledgments` 之后的段落、纯公式/表格占位段、
    超过每篇上限的段落（保留原文，不送模型）。
  - 逐段保存 `fulltext/<doc_id>.json`（en + zh 一一对应）；分批调模型（每批英文约 4200 字，
    整篇带摘要译述的术语表统一译名）；每批成功即落盘，失败/中断可续译；重复翻译替换
    `kind=zh_full` 切片、不堆叠。
  - 中文全文按 `kind=zh_full` 追加到所在外部库的 LanceDB 表，中文提问可检索到；全文原文
    不塞进向量表，避免无谓的向量存储与编码开销。
  - token 控制：单篇上限 `KB_FULLTEXT_MAX_CHARS`（默认 60000 字符）、批大小
    `KB_FULLTEXT_BATCH_CHARS`（默认 4200）、自动队列每次 `KB_FULLTEXT_AUTO_LIMIT`（默认 10 篇）。
  - 后台单线程队列（随旧站 web 进程）；`/api/extlib/run` 手动采集完成后自动处理队列，
    app.py 启动一个轻量监视线程（60 秒检查队列，随 app 退出）覆盖定时采集入库的待翻译文献。
- **`extlib/collector.py`**：外文条目入库成功后登记全文翻译队列（只写 pending，不阻塞采集）。
- **`extlib/store.py`**：`doc_detail` 区分摘要原文 / 译述 / 全文；`add_chunks` 选原文块做模板时
  排除 `zh/zh_full/full`；`list_docs` 增加 `has_fulltext`，`has_zh` 同时认 `zh_full`。
- **`web_ext.py` / `kb-next/.../routes_extlib.py`**：新增 `GET/POST /api/extlib/fulltext`；
  `/api/extlib/doc` 附带 `fulltext` 状态；`kb-next` 路由保持一致。
- **`kb-next/src/langbot/templates_user/main.html` + `static_user/ui-v2/docs.css`**（文档管理页）：
  - 列表：中文标题优先，英文原标题作副题；标「中文全文 / 中文」。
  - 详情：默认显示中文标题 + 中文译述（摘要）+ 要点 + 术语，英文原文折叠；
    已全文翻译时显示「中文全文 / 中英对照 / 英文原文」三态、跳过段落提示、翻译进度、
    「继续翻译全文」按钮；未翻译的外文条目显示「翻译全文（中英对照）」按钮与 token 提示。
- **`app.py` `/api/search`**：合并四个外部采集库的语义检索结果
  （`_extlib_search_results` + `_merge_search_results`）；外部 cosine 换算为与内部
  `vec_score` 同口径（`1 - sqrt(2-2cos)`）后统一排序；与内部相同的相似度阈值（默认 0.20，
  可被 `min_sim` 覆盖），查询原句精确命中保留；同一文档只留最相关一条；结果带
  `extlib/cat/doc_id/title/zh_title` 等字段。
- **`templates/main.html`（旧壳语义检索）**：外部结果卡片按钮显示「打开中文详情」，
  点击后请求 `/api/extlib/doc` + `/api/extlib/fulltext`，直接展示中文译述与中文全文（或原文片段）。
- **`tools/ui/docs_check.py`**：S-740 后文档管理是旧壳内嵌组件（iframe），把打开地址改为组件页
  `/agent-settings?embed=1&page=docs`；新增学术文献中文译述/全文三态断言。

## 本机隔离预览验证（18875，数据为 1.0G 知识根副本；本机 8765 与飞牛未参与）

- **中文检索**：
  - `AI 电力系统教育 个性化学习` → 第 1 条为
    `外部采集/学术文献/AI时代的电力系统教育：交互式个性化学习平台`（kind=zh）。
  - `大语言模型训练负荷 频率振荡` → 第 1 条为对应学术文献（中文译述切片）；
    原先门槛过松引入的无法律噪声已按与内部一致的 `vec_score ≥ 0.20` 过滤掉。
  - 翻译后检索中文全文短语 → 命中 `kind=zh_full` 切片。
- **真实全文翻译试点**（隔离副本内，一篇 arXiv 论文，真实调用配置的模型）：
  - 文档：`Power System Education in the AI Era: An Interactive and Personalized Learning Platform`
    （`https://arxiv.org/abs/2612.20427v1`，doc_id `2a947c76cb5ff831`）。
  - 抽取 47,616 字符 → 45 段（39 段可译，6 段跳过：参考文献/公式/空段）；
    翻译 39/39 段，`state=done`，49 秒（22:03:49 → 22:04:34）。
  - 中文字符 14,770（中英比 0.31）；按经验估算约 **23,608 token/篇**
    （输入约 12,531、输出约 11,078，仅为估算，非计费口径）。
  - 若 939 篇全量串行补译：约 2200 万 token、约 12~13 小时（未执行，等用户决定是否批量）。
  - 细节见 `pilot-summary.json`。
- **界面**：
  - `tools/ui/docs_check.py`（`hv kb-docs-check-2100c`）→ **`== DOCS: OK ==`**，
    含「学术文献详情默认显示中文译述或中文全文」「已全文翻译文献提供中文全文/中英对照/英文原文三态」。
  - `tools/ui/audit.py` 全量（`hv kb-audit-full-2100`，393 秒，峰值 1.26GB）→ **`== FAIL: 0 ==`**。
    日志见 `audit-full-2100.log`、`docs-check-2100.log`；截图 `docs/shots/ui-audit/docs-ext-detail-lit-1440.png`。
- **离线/产品测试**：
  - `tests/test_extlib_fulltext.py`（新增，PDF 抽取用离线生成 PDF；LLM/网络打桩）→ 53 项全过；
  - `test_extlib_zh.py` 77 / `test_extlib.py` 251 / `test_extlib_kpage.py` 67 / `test_web_ext.py` 30；
    `test_search_relevance.py`、`test_libraries.py` 全过；
  - `kb-next` 产品回归 7 个文件 → **59 passed**。
    证据：`offline-tests.txt`、`product-tests.txt`。

## 上线同步（2026-12-29 22:20–22:24）

- **版本/仓库**：`2.1.0`；提交 `beb32ffe9`（功能+测试+证据）→ `343377972`（重建 macOS KBShell 为 2.1.0）。
  Gitee / GitHub `main` 与 tag `v2.1.0` 同步；`kb_release.py` 上传三包并清理旧发行版 `v2.0.99`
  （GitHub release 502496735 / Gitee release 1539767，两站只留 v2.1.0）。
- **安装包**（`dist/` 已删 2.0.99 旧包，只留 2.1.0 三包 + 用户手册.pdf）：
  - `kb-agent_2.1.0_all.fpk` sha256 `0c4ea8bc98d8dba7…`（包内 config `KB_VERSION 2.1.0`、含 `extlib/fulltext.py`）
  - `知识中枢-2.1.0-macOS.dmg` sha256 `527665d6f99cf4f8…`
  - `知识中枢-2.1.0-Windows-x64.zip` sha256 `2d57fa9bb333de03…`（4497 文件、含 `extlib/fulltext.py`）
- **本机 8765**：经应用内自升级 2.0.99 → **2.1.0**（commit `34337797211b`，`/api/version`、`/api/about` 2.1.0，`/api/health` ok），
  8 个页面均 200；中文查询 `AI 电力系统教育 个性化学习` 第 1 条为外部采集学术文献；app 日志确认
  「外文全文翻译队列监视线程已启动（每次最多 10 篇）」；证据 `macos-update-result.json`、`macos_update_2100.py`。
- **飞牛（LFNAS，经 2222/18765）**：备份 2.0.99 程序 → 官方 `appcenter-cli install-fpk` 与上次一样只返回
  installed、不覆盖旧代码；改为用 2.1.0 FPK 的 `app.tgz` 以 kb-agent 用户覆盖 `/vol1/@appcenter/kb-agent`，
  `KB_VERSION=2.1.0`，`appcenter-cli stop/start kb-agent`。经 18765：`/api/version`/`/api/about`=**2.1.0**，
  8 个页面 200；中文查询 `薛定谔桥 水网污染追踪` 第 1 条为
  `外部采集/学术文献/不完全信息薛定谔桥问题的近端方法及水网污染追踪应用`（kind=zh）；
  - **飞牛真实全文翻译试点**：doc `cf76fdc9b052078a`（`https://arxiv.org/abs/2604.06078v1`），
    80,570 字符 → 91 段（64 段可译/27 段跳过），22:22:04 启动 → 22:23:20 完成（约 76 秒，含下载/抽取），
    中文全文检索命中 `kind=zh_full`（exact True），列表 `has_fulltext=True`，`/api/extlib/doc` 原文摘要不变。
  - 备份 `/tmp/kb-backup-2099.tgz` 与临时 FPK/载荷在验证后已删除；飞牛 `/tmp` 无本项目残留。
- **清理**：隔离预览 18875/18876/18880/18881 已停、端口无监听，`/private/tmp/kb-preview-2100`（1.0G 副本）已删；
  本机临时载荷/构建日志已删。`dist/` 只留 2.1.0；Gitee/GitHub 只留 v2.1.0。

## 未做 / 边界

- **存量 939 篇没有自动批量补全文**：升级后只对「新采集入库的外文文献」自动入队；
  存量 939 篇的界面会显示中文译述与「翻译全文」按钮，按需点单篇；批量需用户确认（约 2200 万 token）。
- 单篇全文翻译目前仅支持 arXiv abs/PDF 直链（旧站外部采集学术文献即 arXiv）；其他网页/HTML 暂不支持。
- 全文翻译依赖 PDF 文本层（扫描件无文本层会失败并提示）；公式/图表不做版面还原，公式段保留原文。
- 未在 Windows 上实测真实全文翻译；预览实例与副本在收尾后停止/删除。
