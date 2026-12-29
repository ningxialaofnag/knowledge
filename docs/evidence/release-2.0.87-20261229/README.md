# 2.0.87 工程记录（2026-12-29）：外部采集不限条数 / 默认 24 小时 / 相关性 / 知识库分类目录

## 现象（用户反馈）

- 点「立即采集」，四个外部库合计只有 13 条左右；来源里“应该有很多”，实际采得极少。
- 「系统设置 → 采集设置 → 定时与频率」默认是“每周日 01:00”，不是用户要求的默认 24 小时一次。
- 不相关内容混进库：`std` 里有 `roylee0704/react-flexbox-grid`、`moumen-soliman/uitripled` 前端组件库；`law` 有《消耗臭氧层物质进出口管理办法》《新化学物质环境管理登记办法》；`spec` 有《医疗机构水污染物排放标准》《非道路移动机械环保信息公开技术规范》。
- 采集内容只在 `外部采集/files/<库英文key>/<源>/` 归档和 `整理库` 自动分类里，知识库目录（`我的文档`）下没有按采集库建立的分类目录。

## 根因

1. 知识库卡片「立即采集」走 `/api/libraries/refresh`，`app.py` 的 `LIB_REFRESH` 写死 `limit_per_source=3`，把“每源每次”设置完全忽略；定时采集默认 20 也低于期望。
2. `extlib/config.py` `DEFAULT_SCHEDULE` 为 `weekly`（周日 01:00）；`templates/extlib.html`、`templates/main.html` 的默认常量同样是 weekly。
3. 各源限制过死：国标接口只取 `pageNumber=1` 且 `pageSize<=20`（实测「电力」total=629）；arXiv `max_results<=50` 且查询写死包含通用 “cyber security”；GitHub 8 个仓库 × 3 篇；静态列表页（能源局法规 93 锚点、生态环境部法规 223 锚点、标准发布 181 锚点）只取 `limit` 条。
4. 默认关键词含「办法 / 条例 / 规定 / 意见 / 决定」等文体词，任何法规都会命中；`relevance_reject` 只在 `must_include` 有值时过滤，默认不设防。
5. 采集成品只调 `organizer.organize_file` 写 `整理库`，没有在 `我的文档` 下按采集库分类建目录。

## 修法

- `extlib/config.py`：`DEFAULT_SCHEDULE = interval/24h`；`DEFAULT_CAT_SETTINGS.max_per_source = 0`（0=不限）；`DEFAULT_KEYWORDS` 只保留电力/能源/电网/储能/新能源/安全/数据安全/网络安全/工控/数字化等领域词（学术库用英文领域词）；`_merge_state` 旧状态迁移（`settings_rev<2`：旧默认每周日 01:00 → 每 24 小时、旧默认每源 20 → 0、旧默认关键词 → 新领域词；用户自定值不动），保存后写 `settings_rev=2`；`relevance_reject` 英文不区分大小写。
- `extlib/collector.py`：`limit_per_source=None` 时按各库设置（0=不限，采集源给 1000 安全上限防站点异常无限翻页）；未填 `must_include` 时把「采什么（关键词）」当作相关性条件（中文站点按标题判，arXiv/GitHub 可看摘要/正文，避免页脚“国家能源局”链接把环保/医疗文件误放行）；run 开始时建知识库分类目录；入库/归档后 `kbdirs.mirror_file` 同步知识库目录。
- `extlib/sources.py`：国标接口按 `pageNumber` 翻页直到 `total` 取尽（上限 200 页/词）；arXiv 用领域关键词拼查询并翻页（每页 50，最多 20 页）；GitHub 扩到 15 仓 × 5 篇、`per_page=8`；静态列表页在 limit 很大时取完当页所有命中的链接。
- `app.py`：`LIB_REFRESH` 去掉 `limit_per_source=3`，改为 `c.run(trigger="manual", categories=[...])`，跟随设置。
- `web_ext.py`：设置接口允许 `max_per_source` 0..100000；fallback schedule 改 interval/24h。
- `extlib/kbdirs.py`（新增）：`我的文档/外部采集/<行业标准|学术文献|法律法规|技术规范>/<来源显示名>/<原归档文件名>`，硬链接优先、失败复制；每类 `_来源台账.json` 记录标题、source_url、发布机构、归档时间；没有归档原件的元数据/摘要条目生成 `<标题>__<sha8>.txt`（正文含标题、来源 URL、发布机构、发布日期、采集时间）放进同一分类目录；`mirror_existing()` 可把已有归档与库内条目补同步进知识库目录（跳过不相关、按来源 URL 去重）。
- 前端：`templates/main.html`、`templates/extlib.html` 默认定时改 interval/24h，每源每次输入允许 0..100000 并提示 0=不限。

## 验证

- 本地回归：`tests/test_extlib.py` **240 项全过**（含新增：默认 24 小时 + 旧状态迁移、每源 0=不限且相关全部入库、不相关 1 条被过滤、显式上限 2 生效、知识库 4 个中文分类目录创建、重复同步幂等、来源台账记录 URL/标题/发布机构）；`test_extlib_kpage.py` 67 项、`test_extlib_zh.py` 77 项、`test_web_ext.py` 30 项全过；`tests/test_legacy_formats.py` 97 项、`tests/test_ocr_backend.py` 9 项全过；`py_compile` 通过。
- 飞牛 2.0.87 实机验证：`/api/extlib/settings` 返回 schedule `{freq: interval, interval_hours: 24}`、`next_run=2026-12-30T12:39`；四库 `max_per_source=0`；关键词迁移为新领域词（law 无 办法/条例/规定）。通过 `/api/libraries/refresh`（用户点的知识库卡片「立即采集」）触发 law：extlib 日志 `run=20261229_125440_162bdb trigger=manual categories=law limit=None`，`fetched=67 ingested=64 skipped=3 filtered=0 failed=0`；`/api/extlib/stats` law docs 6 → 70。`我的文档/外部采集/` 建出 行业标准/学术文献/法律法规/技术规范 四个目录，`法律法规/` 下同步 64 份原件（另有 `_来源台账.json`）。

## 收尾实测与发行状态（2026-12-29 13:00–13:20）

- **采集设置**：飞牛 `/api/extlib/settings` 的 schedule 已是 `interval/24h`（`next_run` 2026-12-30T12:39），四库 `max_per_source=0`，默认关键词迁移为领域词；kb-agent 的 crontab 有 `*/10 * * * * ... deploy/cron_task.sh extlib`（`extlib.collector --if-due --trigger cron`）。手动跑 `--if-due` 返回 `{"ok": true, "skipped": true, "reason": "未到点"}`，不会重复采集。
- **法规库立即采集**：通过 `/api/libraries/refresh` 触发 `law`，`fetched=67 ingested=64 skipped=3 failed=0`；清理 3 条旧不相关法规后 `law=67`。
- **存量清理**：清理旧不相关条目共 7 条（含 `整理库` 副本 7 份）。
- **知识库目录同步**：补同步后 `我的文档/外部采集/` 四类目录共 83 份，与外部库 83 条一致（行业标准 7 / 学术文献 3 / 法律法规 67 / 技术规范 6）；每类有 `_来源台账.json`（不入库）。
- **主入库**：`bulk_ingest` 扫描总数 4017 → 4100（新增 83 份外部采集文件；`.txt/.html/.htm` 在 `EXTS` 中，`docroots.walk()` 递归 `我的文档`）。
- **失败清单核对**（`failed_docs.json` 截至 13:45 共 10 条）：8 条解析结果过短（6 个无文字层图片型 docx、1 个图片型 pptx、1 个 22 字 txt）＋ 1 个扩展名 `.xls`、实际为 xlsx 容器的文件（`知识资料-去重/桌面文件/招标信息数据.xls`，xlrd 报 `Excel xlsx file; not supported`）＋ 1 个加密 `.xls`（`知识资料-去重/方志宁/个税/附件1：-方志宁.xls`，`Workbook is encrypted`）；**无外部采集条目失败**。按铁律未扩范围修改解析器，登记为 `docs/ISSUES.md` S-734。
- **主检索抽检**（13:38）：`GET /api/search?q=煤层气勘探开发行动计划&k=10` 返回 10 条，其中 9 条 source 为 `外部采集/法律法规/国家能源局/国家能源局关于印发煤层气勘探开发行动计划的通知__a6f8c9e5.html`（另 1 条为原知识资料），原文片段命中「煤层气勘探开发行动计划」；证实采集内容经分类目录进主入库后可被主检索召回。
- **入库进行中**：13:45 时 `total=5103`（较 4100 多出 1003，因期间有新文件被扫描进来），`running=true`；13:38 前 `completed=3450` 左右，队列仍在继续，需以之后 `/api/ingest/progress` 为准。
- **发行**：GitHub 与 Gitee v2.0.87 三平台包齐全（GitHub 3 个附件；Gitee 5 个附件含源码归档），旧版 v2.0.85 发行版已清理；`docs/下载.md` 自动生成到 2.0.87 且 `--check` 通过；Gitee / GitHub `main` 一致。
- **文档**：修复 HANDOFF 中 4 处字面 `\n\n` 挤行（恢复为独立段落）；HANDOFF 2.0.87 条目补失败清单核对结论。

## 后续手动全量采集与最终入库（2026-12-29 13:39–14:49）

- **采集运行**（`runs.json`）：std `fetched=1161/ingested=1139/skipped=6/failed=1源`（openstd 997、nea 130、github 12；sgcc 源被拦截失败）；lit arXiv `fetched=1000/ingested=936`（上限 20 页×50 条、只存摘要，耗时约 54 分钟）；spec `fetched=11/ingested=5/failed=1源`（openstd_spec 被拦截）；law 67 条全部 cached。
- **外部库最终**：`/api/extlib/stats` 统计 std 1146 / lit 939 / law 67 / spec 11（共 2163 条）；知识库目录 `我的文档/外部采集/` 共 2167 份（行业标准 1146 / 学术文献 942 / 法律法规 67 / 技术规范 12），`/api/doc_inventory` 全部 `completed`。
- **入库流程**：14:00 与 14:45 的 ingest cron 自动接续新队列（14:45 轮 118 份全部成功、状态 finished）；入库总数走到 6184，失败仍为 `failed_docs.json` 的 10 条解析异常。
- **主检索抽检**：搜「GB 1094.1-1996 电力变压器 总则」返回 6/6 来自 `外部采集/行业标准/全国标准信息公共服务平台/`；搜标准号「GB-T 25122.1-2018 轨道交通 机车车辆用电力变流器」前 3 命中外部采集目录；搜已入库 arXiv 论文完整标题「Service-Aware Hosting Capacity Assessment of Edge Data Centers」在入库结束、BM25 刷新后以 `kw=122.41` 排第 1（入库/OCR 运行期间 BM25 刷新被跳过，期间暂不可召回，属预期）。
- **口径差异（已登记 S-735，本次未改）**：入库总数 6184 时，旧站 `/api/ingest/progress` 与 `/api/docs` 显示完成 6174 / 待处理 10 / 99.84%；带 `X-KB-Shell: 1` 的新壳 `/api/ingest/progress`（kb-next `kb_core.stats.inventory`）显示完成 5640 / 待处理 544 / 91.2%。差 534 份是 `外部采集/` 下的同内容重复文件：根 `insights.inventory()` 有 S-642 判重标完成，kb-next 版本没有。离线复现两者来源集合均 11165，`kb_core.stats.inventory(force=True)`→5640/544，`insights.inventory(force=True)`→6174/10。
